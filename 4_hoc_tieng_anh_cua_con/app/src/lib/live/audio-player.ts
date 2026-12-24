import type { AudioVisemeMetrics } from "../types";
import {
  createSilentVisemes,
  RealtimeVisemeTracker,
  type VoiceFormantProfile,
} from "./pcm-viseme-analyzer";
import { HybridVisemeQueue } from "./english-phoneme-viseme";
import { AUDIO_TURN_JITTER_BUFFER_SEC } from "./live-latency-config";

export const ZERO_AUDIO_METRICS: AudioVisemeMetrics = {
  amplitude: 0,
  lowEnergy: 0,
  midEnergy: 0,
  highEnergy: 0,
  plosive: 0,
  sibilant: 0,
  visemes: createSilentVisemes(),
};

interface ScheduledPcmChunk {
  startTime: number;
  endTime: number;
  sampleRate: number;
  samples: Float32Array;
}

const DEFAULT_SPEAKER_LATENCY_SEC = 0.035; // Typical OS/browser output latency fallback (35ms)
const MIN_SPEAKER_LATENCY_SEC = 0.015;
const MAX_SPEAKER_LATENCY_SEC = 0.28; // Supports wired speakers up through Bluetooth headphones (~250ms)
const VISUAL_LOOKAHEAD_SEC = 0.026; // +26ms visual co-articulation anticipation matched to single-stage 22ms dissolve
const ANALYSIS_WINDOW_SAMPLES = 512; // ~21.3ms at 24kHz
const SAME_FRAME_CACHE_MS = 5; // Deduplicates same-rAF reads without ever serving stale frames on 60/120Hz displays

export interface OutputTimestampCapableAudioContext {
  currentTime: number;
  baseLatency?: number;
  outputLatency?: number;
  getOutputTimestamp?: () => {
    contextTime?: number;
    performanceTime?: number;
  };
}

/**
 * Computes the exact AudioContext timestamp currently being presented at the physical
 * speaker/headphone DAC. Prefers hardware `AudioContext.getOutputTimestamp()` when supported,
 * falling back to `currentTime - (baseLatency + outputLatency)`.
 */
export function computeSpeakerPlaybackTimeSec(
  ctx: OutputTimestampCapableAudioContext,
  nowPerformanceMs: number
): number {
  const nowSec = ctx.currentTime;

  if (typeof ctx.getOutputTimestamp === "function") {
    try {
      const ts = ctx.getOutputTimestamp();
      if (
        typeof ts?.contextTime === "number" &&
        typeof ts?.performanceTime === "number" &&
        Number.isFinite(ts.contextTime) &&
        Number.isFinite(ts.performanceTime) &&
        ts.contextTime > 0 &&
        ts.performanceTime > 0
      ) {
        const elapsedSinceStampSec = Math.max(
          0,
          Math.min(0.15, (nowPerformanceMs - ts.performanceTime) / 1000)
        );
        const hardwareSpeakerTime = ts.contextTime + elapsedSinceStampSec;
        const minPlausible = Math.max(0, nowSec - MAX_SPEAKER_LATENCY_SEC);
        if (
          hardwareSpeakerTime >= minPlausible &&
          hardwareSpeakerTime <= nowSec + 0.005
        ) {
          return Math.min(nowSec, hardwareSpeakerTime);
        }
      }
    } catch {
      // Fall through to baseLatency + outputLatency estimation
    }
  }

  const baseLat =
    typeof ctx.baseLatency === "number" && Number.isFinite(ctx.baseLatency)
      ? ctx.baseLatency
      : 0;
  const outLat =
    typeof ctx.outputLatency === "number" && Number.isFinite(ctx.outputLatency)
      ? ctx.outputLatency
      : 0;
  const reportedLat = baseLat + outLat;
  const speakerLatencySec =
    reportedLat > 0.005
      ? Math.min(
          MAX_SPEAKER_LATENCY_SEC,
          Math.max(MIN_SPEAKER_LATENCY_SEC, reportedLat)
        )
      : DEFAULT_SPEAKER_LATENCY_SEC;

  return Math.max(0, nowSec - speakerLatencySec);
}

export class PcmAudioPlayer {
  private audioCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private dataArray: Uint8Array<ArrayBuffer> | null = null;
  private freqArray: Uint8Array<ArrayBuffer> | null = null;
  private activeSources: Set<AudioBufferSourceNode> = new Set();
  private scheduledChunks: ScheduledPcmChunk[] = [];
  private visemeTracker = new RealtimeVisemeTracker();
  private hybridQueue = new HybridVisemeQueue();
  private analysisWindow = new Float32Array(ANALYSIS_WINDOW_SAMPLES);
  private nextStartTime = 0;
  private cachedMetrics: AudioVisemeMetrics = ZERO_AUDIO_METRICS;
  private cachedMetricsAtMs = -1;
  private onSpeakingChange?: (speaking: boolean) => void;

  constructor(
    onSpeakingChange?: (speaking: boolean) => void,
    voiceProfile: VoiceFormantProfile = "neutral"
  ) {
    this.onSpeakingChange = onSpeakingChange;
    this.visemeTracker.setVoiceProfile(voiceProfile);
  }

  private ensureContext(): AudioContext {
    if (!this.audioCtx) {
      this.audioCtx = new AudioContext({ sampleRate: 24000 });
      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 256;
      this.analyser.smoothingTimeConstant = 0.55;
      this.analyser.connect(this.audioCtx.destination);
      this.dataArray = new Uint8Array(this.analyser.frequencyBinCount);
      this.freqArray = new Uint8Array(this.analyser.frequencyBinCount);
    }
    if (this.audioCtx.state === "suspended") {
      void this.audioCtx.resume();
    }
    return this.audioCtx;
  }

  warmUp(): void {
    this.ensureContext();
  }

  enqueuePcm24kBase64(base64: string): void {
    const ctx = this.ensureContext();
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }

    const int16 = new Int16Array(bytes.buffer);
    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 32768;
    }

    const buffer = ctx.createBuffer(1, float32.length, 24000);
    buffer.copyToChannel(float32, 0);

    const source = ctx.createBufferSource();
    source.buffer = buffer;
    if (this.analyser) {
      source.connect(this.analyser);
    } else {
      source.connect(ctx.destination);
    }

    const now = ctx.currentTime;
    const isFreshTurn =
      this.activeSources.size === 0 || this.nextStartTime <= now + 0.005;
    const cushionSec = isFreshTurn ? AUDIO_TURN_JITTER_BUFFER_SEC : 0.008;
    const startAt = Math.max(now + cushionSec, this.nextStartTime);
    const endAt = startAt + buffer.duration;
    this.nextStartTime = endAt;

    this.scheduledChunks.push({
      startTime: startAt,
      endTime: endAt,
      sampleRate: 24000,
      samples: float32,
    });
    // Retain 420ms of recent chunks so even high-latency Bluetooth DAC sampling never misses
    const pruneBefore = now - 0.42;
    while (
      this.scheduledChunks.length > 0 &&
      this.scheduledChunks[0].endTime < pruneBefore
    ) {
      this.scheduledChunks.shift();
    }

    const wasEmpty = this.activeSources.size === 0;
    this.activeSources.add(source);
    if (wasEmpty) {
      this.onSpeakingChange?.(true);
    }

    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this.onSpeakingChange?.(false);
      }
    };

    source.start(startAt);
  }

  pushTranscriptText(text: string): void {
    const nowMs =
      typeof performance !== "undefined" ? performance.now() : Date.now();
    this.hybridQueue.pushTranscriptText(text, nowMs);
  }

  interrupt(): void {
    for (const source of this.activeSources) {
      try {
        source.stop();
      } catch {
        // Ignore already stopped source
      }
    }
    this.activeSources.clear();
    this.scheduledChunks = [];
    this.visemeTracker.reset();
    this.hybridQueue.reset();
    this.cachedMetrics = ZERO_AUDIO_METRICS;
    this.cachedMetricsAtMs = -1;
    if (this.audioCtx) {
      this.nextStartTime = this.audioCtx.currentTime;
    }
    this.onSpeakingChange?.(false);
  }

  isSpeaking(): boolean {
    return this.activeSources.size > 0;
  }

  private sampleScheduledWindow(targetTimeSec: number): boolean {
    if (this.scheduledChunks.length === 0) return false;
    const out = this.analysisWindow;
    out.fill(0);

    let filledAny = false;
    const sampleRate = 24000;
    const windowDuration = ANALYSIS_WINDOW_SAMPLES / sampleRate;
    const winStart = targetTimeSec;
    const winEnd = winStart + windowDuration;

    for (let c = 0; c < this.scheduledChunks.length; c++) {
      const chunk = this.scheduledChunks[c];
      if (chunk.endTime <= winStart) continue;
      if (chunk.startTime >= winEnd) break;

      const overlapStart = Math.max(winStart, chunk.startTime);
      const overlapEnd = Math.min(winEnd, chunk.endTime);
      const outStartIdx = Math.max(
        0,
        Math.floor((overlapStart - winStart) * sampleRate)
      );
      const chunkStartIdx = Math.max(
        0,
        Math.floor((overlapStart - chunk.startTime) * chunk.sampleRate)
      );
      const count = Math.min(
        ANALYSIS_WINDOW_SAMPLES - outStartIdx,
        chunk.samples.length - chunkStartIdx,
        Math.ceil((overlapEnd - overlapStart) * sampleRate)
      );
      for (let i = 0; i < count; i++) {
        out[outStartIdx + i] = chunk.samples[chunkStartIdx + i];
      }
      if (count > 0) filledAny = true;
    }

    return filledAny;
  }

  getAudioMetrics(): AudioVisemeMetrics {
    if (
      !this.audioCtx ||
      !this.analyser ||
      !this.dataArray ||
      !this.freqArray ||
      this.activeSources.size === 0
    ) {
      this.visemeTracker.reset();
      this.cachedMetrics = ZERO_AUDIO_METRICS;
      this.cachedMetricsAtMs = -1;
      return ZERO_AUDIO_METRICS;
    }

    const nowMs =
      typeof performance !== "undefined" ? performance.now() : Date.now();
    // Tight 5ms memoization deduplicates same-frame reads across WebGL + Animal bounce
    // while guaranteeing fresh audio analysis on every 60Hz (16.6ms) and 120Hz (8.3ms) frame.
    if (
      this.cachedMetricsAtMs >= 0 &&
      nowMs - this.cachedMetricsAtMs < SAME_FRAME_CACHE_MS
    ) {
      return this.cachedMetrics;
    }

    // Hardware-locked speaker sync via AudioContext.getOutputTimestamp() (with latency fallback)
    const speakerSyncTime = computeSpeakerPlaybackTimeSec(this.audioCtx, nowMs);
    const lookaheadTime = speakerSyncTime + VISUAL_LOOKAHEAD_SEC;

    if (
      this.sampleScheduledWindow(lookaheadTime) ||
      this.sampleScheduledWindow(speakerSyncTime)
    ) {
      const metrics = this.visemeTracker.updateFromPcm(
        this.analysisWindow,
        24000,
        nowMs
      );
      if (metrics.visemes) {
        metrics.visemes = this.hybridQueue.blendWithAcoustic(
          metrics.visemes,
          metrics.amplitude,
          nowMs
        );
      }
      this.cachedMetrics = metrics;
      this.cachedMetricsAtMs = nowMs;
      return metrics;
    }

    this.analyser.getByteTimeDomainData(this.dataArray);
    let sumSq = 0;
    for (let i = 0; i < this.dataArray.length; i++) {
      const normalized = (this.dataArray[i] - 128) / 128;
      sumSq += normalized * normalized;
    }
    const rms = Math.sqrt(sumSq / this.dataArray.length);
    const amplitude = Math.min(1, rms * 3.8);

    this.analyser.getByteFrequencyData(this.freqArray);
    const binHz = this.audioCtx.sampleRate / this.analyser.fftSize;
    const bandAvg = (minHz: number, maxHz: number): number => {
      const start = Math.max(0, Math.floor(minHz / binHz));
      const end = Math.min(
        this.freqArray!.length - 1,
        Math.ceil(maxHz / binHz)
      );
      if (end < start) return 0;
      let total = 0;
      for (let i = start; i <= end; i++) {
        total += this.freqArray![i];
      }
      return Math.min(1, total / ((end - start + 1) * 255));
    };

    const fallbackMetrics: AudioVisemeMetrics = {
      amplitude,
      lowEnergy: bandAvg(180, 750),
      midEnergy: bandAvg(750, 2450),
      highEnergy: bandAvg(2450, 6000),
    };
    this.cachedMetrics = fallbackMetrics;
    this.cachedMetricsAtMs = nowMs;
    return fallbackMetrics;
  }

  getAmplitude(): number {
    return this.getAudioMetrics().amplitude;
  }

  dispose(): void {
    this.interrupt();
    if (this.audioCtx) {
      void this.audioCtx.close();
      this.audioCtx = null;
      this.analyser = null;
      this.dataArray = null;
      this.freqArray = null;
    }
  }
}
