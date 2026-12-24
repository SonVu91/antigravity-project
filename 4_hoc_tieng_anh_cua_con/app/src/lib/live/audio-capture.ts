import {
  LIVE_MIC_CHUNK_SAMPLES_16K,
  MIC_LEVEL_THROTTLE_MS,
} from "./live-latency-config";

export interface AudioCaptureCallbacks {
  onAudioChunk: (base64Pcm16k: string) => void;
  onMicLevel: (level: number) => void;
}

const WORKLET_CODE = `
class Pcm16kProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buffer = [];
    this._chunkSize = ${LIVE_MIC_CHUNK_SAMPLES_16K}; // 40ms at 16kHz for low-latency streaming
    this._framesSinceRms = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;
    const channel = input[0];

    // Compute RMS for UI meter
    let sumSq = 0;
    for (let i = 0; i < channel.length; i++) {
      sumSq += channel[i] * channel[i];
    }
    const rms = Math.sqrt(sumSq / channel.length);

    // Linear downsample from sampleRate to 16000Hz
    const ratio = sampleRate / 16000;
    if (ratio <= 1.01) {
      for (let i = 0; i < channel.length; i++) {
        this._buffer.push(channel[i]);
      }
    } else {
      for (let pos = 0; pos < channel.length; pos += ratio) {
        const idx = Math.floor(pos);
        this._buffer.push(channel[idx]);
      }
    }

    if (this._buffer.length >= this._chunkSize) {
      const slice = this._buffer.splice(0, this._chunkSize);
      const pcm = new Int16Array(slice.length);
      for (let i = 0; i < slice.length; i++) {
        const clamped = Math.max(-1, Math.min(1, slice[i]));
        pcm[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
      }
      this._framesSinceRms = 0;
      this.port.postMessage({ pcmBuffer: pcm.buffer, rms }, [pcm.buffer]);
    } else {
      this._framesSinceRms += 1;
      // Only post standalone RMS every ~16 quanta (~40ms) to avoid flooding main thread
      if (this._framesSinceRms >= 16) {
        this._framesSinceRms = 0;
        this.port.postMessage({ rms });
      }
    }
    return true;
  }
}
registerProcessor("pcm16k-processor", Pcm16kProcessor);
`;

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

export class MicAudioCapture {
  private audioCtx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private muted = false;
  private lastMicEmitMs = 0;

  async start(callbacks: AudioCaptureCallbacks): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });

    this.audioCtx = new AudioContext();
    if (this.audioCtx.state === "suspended") {
      await this.audioCtx.resume();
    }

    const blob = new Blob([WORKLET_CODE], { type: "application/javascript" });
    const url = URL.createObjectURL(blob);
    try {
      await this.audioCtx.audioWorklet.addModule(url);
    } finally {
      URL.revokeObjectURL(url);
    }

    const source = this.audioCtx.createMediaStreamSource(this.stream);
    this.workletNode = new AudioWorkletNode(this.audioCtx, "pcm16k-processor");
    this.workletNode.port.onmessage = (event: MessageEvent) => {
      const data = event.data as { pcmBuffer?: ArrayBuffer; rms?: number };
      if (typeof data.rms === "number") {
        const now = typeof performance !== "undefined" ? performance.now() : Date.now();
        if (now - this.lastMicEmitMs >= MIC_LEVEL_THROTTLE_MS) {
          this.lastMicEmitMs = now;
          callbacks.onMicLevel(this.muted ? 0 : Math.min(1, data.rms * 5));
        }
      }
      if (!this.muted && data.pcmBuffer) {
        callbacks.onAudioChunk(arrayBufferToBase64(data.pcmBuffer));
      }
    };

    source.connect(this.workletNode);
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
  }

  stop(): void {
    this.workletNode?.disconnect();
    this.workletNode = null;
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    if (this.audioCtx) {
      void this.audioCtx.close();
      this.audioCtx = null;
    }
  }
}
