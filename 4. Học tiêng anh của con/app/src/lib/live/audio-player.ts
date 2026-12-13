import type { AudioVisemeMetrics } from "../types";

export const ZERO_AUDIO_METRICS: AudioVisemeMetrics = {
  amplitude: 0,
  lowEnergy: 0,
  midEnergy: 0,
  highEnergy: 0,
};

export class PcmAudioPlayer {
  private audioCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private dataArray: Uint8Array<ArrayBuffer> | null = null;
  private freqArray: Uint8Array<ArrayBuffer> | null = null;
  private activeSources: Set<AudioBufferSourceNode> = new Set();
  private nextStartTime = 0;
  private onSpeakingChange?: (speaking: boolean) => void;

  constructor(onSpeakingChange?: (speaking: boolean) => void) {
    this.onSpeakingChange = onSpeakingChange;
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
    const startAt = Math.max(now + 0.01, this.nextStartTime);
    this.nextStartTime = startAt + buffer.duration;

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

  interrupt(): void {
    for (const source of this.activeSources) {
      try {
        source.stop();
      } catch {
        // Ignore already stopped source
      }
    }
    this.activeSources.clear();
    if (this.audioCtx) {
      this.nextStartTime = this.audioCtx.currentTime;
    }
    this.onSpeakingChange?.(false);
  }

  getAudioMetrics(): AudioVisemeMetrics {
    if (
      !this.audioCtx ||
      !this.analyser ||
      !this.dataArray ||
      !this.freqArray ||
      this.activeSources.size === 0
    ) {
      return ZERO_AUDIO_METRICS;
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

    return {
      amplitude,
      lowEnergy: bandAvg(180, 750),
      midEnergy: bandAvg(750, 2450),
      highEnergy: bandAvg(2450, 6000),
    };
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
