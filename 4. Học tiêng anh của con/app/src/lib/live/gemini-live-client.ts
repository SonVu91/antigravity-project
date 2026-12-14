import { MicAudioCapture } from "./audio-capture";
import { PcmAudioPlayer, ZERO_AUDIO_METRICS } from "./audio-player";
import type { VoiceFormantProfile } from "./pcm-viseme-analyzer";
import type { AudioVisemeMetrics } from "../types";

export type LiveConnectionState =
  | "idle"
  | "connecting"
  | "listening"
  | "thinking"
  | "speaking"
  | "error";

export interface GeminiLiveCallbacks {
  onStateChange: (state: LiveConnectionState) => void;
  onUserTranscript: (text: string, isFinal: boolean) => void;
  onAssistantTranscript: (text: string, isFinal: boolean) => void;
  onMicLevel: (level: number) => void;
  onError: (message: string) => void;
}

interface GeminiServerMessage {
  setupComplete?: Record<string, unknown>;
  serverContent?: {
    interrupted?: boolean;
    turnComplete?: boolean;
    inputTranscription?: { text?: string };
    outputTranscription?: { text?: string };
    modelTurn?: {
      parts?: Array<{
        text?: string;
        inlineData?: { mimeType?: string; data?: string };
      }>;
    };
  };
}

export class GeminiLiveClient {
  private ws: WebSocket | null = null;
  private capture: MicAudioCapture | null = null;
  private player: PcmAudioPlayer | null = null;
  private callbacks: GeminiLiveCallbacks;
  private currentUserText = "";
  private currentAssistantText = "";
  private isConnected = false;
  private manualDisconnect = false;

  constructor(callbacks: GeminiLiveCallbacks) {
    this.callbacks = callbacks;
  }

  async connect(params: {
    ephemeralToken: string;
    model: string;
    initialCue?: string;
    voiceProfile?: VoiceFormantProfile;
  }): Promise<void> {
    this.manualDisconnect = false;
    this.callbacks.onStateChange("connecting");

    this.player = new PcmAudioPlayer((speaking) => {
      if (!this.isConnected) return;
      this.callbacks.onStateChange(speaking ? "speaking" : "listening");
    }, params.voiceProfile ?? "neutral");
    // Unlock browser AudioContext immediately inside the user click gesture
    this.player.warmUp();

    // Start mic capture in parallel with WebSocket handshake to cut startup latency
    const micPromise = this.startMic();

    const encodedToken = encodeURIComponent(params.ephemeralToken);
    const wsUrl = `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained?access_token=${encodedToken}`;

    await new Promise<void>((resolve, reject) => {
      const ws = new WebSocket(wsUrl);
      this.ws = ws;

      ws.onopen = () => {
        const setupPayload = {
          setup: {
            model: params.model,
          },
        };
        ws.send(JSON.stringify(setupPayload));
      };

      ws.onmessage = async (event: MessageEvent) => {
        try {
          const rawText =
            event.data instanceof Blob
              ? await event.data.text()
              : String(event.data);
          const msg = JSON.parse(rawText) as GeminiServerMessage;

          if (msg.setupComplete) {
            try {
              await micPromise;
            } catch (micErr) {
              this.disconnect();
              reject(micErr);
              return;
            }
            this.isConnected = true;
            this.callbacks.onStateChange("listening");
            // Trigger friendly opening greeting or selected topic cue immediately
            this.sendTextCue(
              params.initialCue ||
                "Hello! Please greet me warmly and start our English chat."
            );
            resolve();
            return;
          }

          const content = msg.serverContent;
          if (!content) return;

          if (content.interrupted) {
            this.player?.interrupt();
            this.flushAssistantTranscript();
            this.callbacks.onStateChange("listening");
          }

          if (content.inputTranscription?.text) {
            this.currentUserText += content.inputTranscription.text;
            this.callbacks.onUserTranscript(this.currentUserText.trim(), false);
          }

          if (content.outputTranscription?.text) {
            this.flushUserTranscript();
            this.player?.pushTranscriptText(content.outputTranscription.text);
            this.currentAssistantText += content.outputTranscription.text;
            this.callbacks.onAssistantTranscript(
              this.currentAssistantText.trim(),
              false
            );
          }

          if (content.modelTurn?.parts) {
            this.flushUserTranscript();
            for (const part of content.modelTurn.parts) {
              if (part.inlineData?.data) {
                this.player?.enqueuePcm24kBase64(part.inlineData.data);
              }
            }
          }

          if (content.turnComplete) {
            this.flushUserTranscript();
            this.flushAssistantTranscript();
          }
        } catch (err) {
          console.error("Failed to parse Gemini Live message:", err);
        }
      };

      ws.onerror = () => {
        const message = "Voice connection error. Please try again.";
        this.callbacks.onError(message);
        this.callbacks.onStateChange("error");
        reject(new Error(message));
      };

      ws.onclose = () => {
        const wasUnexpected = this.isConnected && !this.manualDisconnect;
        this.isConnected = false;
        this.capture?.stop();
        this.capture = null;
        this.player?.dispose();
        this.player = null;
        this.ws = null;
        if (wasUnexpected) {
          this.flushUserTranscript();
          this.flushAssistantTranscript();
          this.callbacks.onError(
            "Voice connection was interrupted. Tap Try Again to reconnect."
          );
          this.callbacks.onStateChange("error");
        }
      };
    });
  }

  private async startMic(): Promise<void> {
    this.capture = new MicAudioCapture();
    await this.capture.start({
      onMicLevel: (lvl) => this.callbacks.onMicLevel(lvl),
      onAudioChunk: (base64Pcm16k) => {
        if (!this.isConnected || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;
        this.ws.send(
          JSON.stringify({
            realtimeInput: {
              mediaChunks: [
                {
                  mimeType: "audio/pcm;rate=16000",
                  data: base64Pcm16k,
                },
              ],
            },
          })
        );
      },
    });
  }

  private flushUserTranscript(): void {
    const clean = this.currentUserText.trim();
    if (clean) {
      this.callbacks.onUserTranscript(clean, true);
      this.currentUserText = "";
    }
  }

  private flushAssistantTranscript(): void {
    const clean = this.currentAssistantText.trim();
    if (clean) {
      this.callbacks.onAssistantTranscript(clean, true);
      this.currentAssistantText = "";
    }
  }

  sendTextCue(text: string): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.callbacks.onStateChange("thinking");
    this.ws.send(
      JSON.stringify({
        clientContent: {
          turns: [{ role: "user", parts: [{ text }] }],
          turnComplete: true,
        },
      })
    );
  }

  setMuted(muted: boolean): void {
    this.capture?.setMuted(muted);
  }

  getSpeakerAmplitude(): number {
    return this.player?.getAmplitude() ?? 0;
  }

  getSpeakerAudioMetrics(): AudioVisemeMetrics {
    return this.player?.getAudioMetrics() ?? ZERO_AUDIO_METRICS;
  }

  disconnect(): void {
    this.manualDisconnect = true;
    this.isConnected = false;
    this.flushUserTranscript();
    this.flushAssistantTranscript();
    this.capture?.stop();
    this.capture = null;
    this.player?.dispose();
    this.player = null;
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // Ignore
      }
      this.ws = null;
    }
    this.callbacks.onStateChange("idle");
  }
}
