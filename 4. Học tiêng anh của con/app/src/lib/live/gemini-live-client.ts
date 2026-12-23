import { MicAudioCapture } from "./audio-capture";
import { PcmAudioPlayer, ZERO_AUDIO_METRICS } from "./audio-player";
import {
  buildSilenceHintCue,
  ECHO_GATE_SPEECH_RMS_THRESHOLD,
  getMaxSilenceHints,
  getSilenceHintDelayMs,
  MIC_SPEECH_LEVEL_THRESHOLD,
  MIC_SPEECH_SUSTAINED_FRAMES,
  POST_SPEECH_ECHO_COOLDOWN_MS,
  THINKING_UI_DELAY_MS,
} from "./live-latency-config";
import type { VoiceFormantProfile } from "./pcm-viseme-analyzer";
import type { AgeGroup, AudioVisemeMetrics } from "../types";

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
  private latestMicLevel = 0;
  private isMuted = false;
  private userSpokeRecently = false;
  private hasAiSpokenAtLeastOnce = false;
  private aiStoppedSpeakingAtMs = 0;
  private consecutiveSpeechFrames = 0;
  private silenceHintCount = 0;
  private ageGroup: AgeGroup | undefined = undefined;
  private thinkingTimer: ReturnType<typeof setTimeout> | null = null;
  private watchdogTimer: ReturnType<typeof setTimeout> | null = null;
  private silenceHintTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(callbacks: GeminiLiveCallbacks) {
    this.callbacks = callbacks;
  }

  async connect(params: {
    ephemeralToken: string;
    model: string;
    initialCue?: string;
    voiceProfile?: VoiceFormantProfile;
    ageGroup?: AgeGroup;
  }): Promise<void> {
    this.manualDisconnect = false;
    this.ageGroup = params.ageGroup;
    this.callbacks.onStateChange("connecting");

    this.player = new PcmAudioPlayer((speaking) => {
      if (!this.isConnected) return;
      if (speaking) {
        this.hasAiSpokenAtLeastOnce = true;
        this.consecutiveSpeechFrames = 0;
        this.clearTurnTimers();
        this.clearSilenceHintTimer();
        this.userSpokeRecently = false;
        this.callbacks.onStateChange("speaking");
      } else {
        this.aiStoppedSpeakingAtMs = Date.now();
        this.consecutiveSpeechFrames = 0;
        this.callbacks.onStateChange("listening");
        if (
          this.hasAiSpokenAtLeastOnce &&
          !this.isMuted &&
          !this.userSpokeRecently
        ) {
          this.scheduleSilenceHint();
        }
      }
    }, params.voiceProfile ?? "neutral");
    // Unlock browser AudioContext immediately inside the user click gesture
    this.player.warmUp();

    // Start mic capture in parallel with WebSocket handshake to cut startup latency
    const micPromise = this.startMic();

    const encodedToken = encodeURIComponent(params.ephemeralToken);
    const wsUrl = `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained?access_token=${encodedToken}`;

    await new Promise<void>((resolve, reject) => {
      let settled = false;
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
              if (!settled) {
                settled = true;
                reject(micErr);
              }
              return;
            }
            this.isConnected = true;
            this.callbacks.onStateChange("listening");
            // Trigger friendly opening greeting or selected topic cue immediately
            this.sendTextCue(
              params.initialCue ||
                "Hello! Please greet me warmly and start our English chat."
            );
            if (!settled) {
              settled = true;
              resolve();
            }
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
            this.userSpokeRecently = true;
            this.silenceHintCount = 0;
            this.clearSilenceHintTimer();
            this.currentUserText += content.inputTranscription.text;
            this.callbacks.onUserTranscript(this.currentUserText.trim(), false);
            this.scheduleThinkingState();
          }

          if (content.outputTranscription?.text) {
            this.clearTurnTimers();
            this.userSpokeRecently = false;
            this.flushUserTranscript();
            this.player?.pushTranscriptText(content.outputTranscription.text);
            this.currentAssistantText += content.outputTranscription.text;
            this.callbacks.onAssistantTranscript(
              this.currentAssistantText.trim(),
              false
            );
          }

          if (content.modelTurn?.parts) {
            this.clearTurnTimers();
            this.userSpokeRecently = false;
            this.flushUserTranscript();
            for (const part of content.modelTurn.parts) {
              if (part.inlineData?.data) {
                this.player?.enqueuePcm24kBase64(part.inlineData.data);
              }
            }
          }

          if (content.turnComplete) {
            this.clearTurnTimers();
            this.userSpokeRecently = false;
            this.flushUserTranscript();
            this.flushAssistantTranscript();
            if (!this.player?.isSpeaking()) {
              this.callbacks.onStateChange("listening");
              if (this.hasAiSpokenAtLeastOnce && !this.isMuted) {
                this.scheduleSilenceHint();
              }
            }
          }
        } catch (err) {
          console.error("Failed to parse Gemini Live message:", err);
        }
      };

      ws.onerror = () => {
        const message = "Voice connection error. Please try again.";
        this.callbacks.onError(message);
        this.callbacks.onStateChange("error");
        if (!settled) {
          settled = true;
          reject(new Error(message));
        }
      };

      ws.onclose = (event: CloseEvent) => {
        const wasConnected = this.isConnected;
        const wasUnexpected = wasConnected && !this.manualDisconnect;
        const closedBeforeSetup = !wasConnected && !this.manualDisconnect && !settled;
        this.isConnected = false;
        this.hasAiSpokenAtLeastOnce = false;
        this.silenceHintCount = 0;
        this.clearTurnTimers();
        this.clearSilenceHintTimer();
        this.capture?.stop();
        this.capture = null;
        this.player?.dispose();
        this.player = null;
        this.ws = null;
        if (closedBeforeSetup) {
          const reason = event?.reason?.trim();
          const detail = reason
            ? `Voice setup rejected (${event.code}): ${reason}`
            : `Voice connection closed before setup completed (${event?.code ?? "unknown"}).`;
          settled = true;
          this.callbacks.onError(detail);
          this.callbacks.onStateChange("error");
          reject(new Error(detail));
        } else if (wasUnexpected) {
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
      onMicLevel: (lvl) => {
        this.latestMicLevel = lvl;
        this.callbacks.onMicLevel(lvl);
        if (this.isConnected && !this.player?.isSpeaking()) {
          const sinceAiStoppedMs = Date.now() - this.aiStoppedSpeakingAtMs;
          const inEchoCooldown =
            this.aiStoppedSpeakingAtMs > 0 &&
            sinceAiStoppedMs < POST_SPEECH_ECHO_COOLDOWN_MS;

          if (!inEchoCooldown && lvl >= MIC_SPEECH_LEVEL_THRESHOLD) {
            this.consecutiveSpeechFrames += 1;
            if (this.consecutiveSpeechFrames >= MIC_SPEECH_SUSTAINED_FRAMES) {
              this.userSpokeRecently = true;
              this.silenceHintCount = 0;
              this.clearSilenceHintTimer();
              if (this.thinkingTimer) {
                clearTimeout(this.thinkingTimer);
                this.thinkingTimer = null;
              }
            }
          } else {
            this.consecutiveSpeechFrames = 0;
            if (this.userSpokeRecently && !this.thinkingTimer) {
              this.scheduleThinkingState();
            }
          }
        }
      },
      onAudioChunk: (base64Pcm16k) => {
        if (!this.isConnected || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;
        // Echo-bleed protection: while AI speaker is active, ignore soft ambient/speaker
        // bleed so phone/laptop speakers don't falsely interrupt or stall Gemini Live.
        // Deliberate louder speech (>= threshold) still passes through for instant barge-in.
        const approxRms = this.latestMicLevel / 5;
        if (
          this.player?.isSpeaking() &&
          approxRms < ECHO_GATE_SPEECH_RMS_THRESHOLD
        ) {
          return;
        }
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

  private clearTurnTimers(): void {
    if (this.thinkingTimer) {
      clearTimeout(this.thinkingTimer);
      this.thinkingTimer = null;
    }
    if (this.watchdogTimer) {
      clearTimeout(this.watchdogTimer);
      this.watchdogTimer = null;
    }
  }

  private clearSilenceHintTimer(): void {
    if (this.silenceHintTimer) {
      clearTimeout(this.silenceHintTimer);
      this.silenceHintTimer = null;
    }
  }

  private scheduleSilenceHint(): void {
    this.clearSilenceHintTimer();
    const maxHints = getMaxSilenceHints(this.ageGroup);
    const delayMs = getSilenceHintDelayMs(this.ageGroup);
    if (
      !this.isConnected ||
      this.isMuted ||
      this.player?.isSpeaking() ||
      this.silenceHintCount >= maxHints
    ) {
      return;
    }
    this.silenceHintTimer = setTimeout(() => {
      this.silenceHintTimer = null;
      if (
        !this.isConnected ||
        this.isMuted ||
        this.player?.isSpeaking() ||
        this.userSpokeRecently
      ) {
        return;
      }
      this.silenceHintCount += 1;
      const stage = Math.min(maxHints, this.silenceHintCount);
      this.sendTextCue(buildSilenceHintCue(stage, this.ageGroup), {
        isSilenceHint: true,
      });
    }, delayMs);
  }

  private scheduleThinkingState(): void {
    if (this.thinkingTimer) {
      clearTimeout(this.thinkingTimer);
    }
    this.thinkingTimer = setTimeout(() => {
      this.thinkingTimer = null;
      if (!this.isConnected || this.player?.isSpeaking()) return;
      this.callbacks.onStateChange("thinking");
      if (this.watchdogTimer) clearTimeout(this.watchdogTimer);
      // Safety watchdog: never stay stuck on "thinking" if Gemini drops a turn
      this.watchdogTimer = setTimeout(() => {
        this.watchdogTimer = null;
        if (this.isConnected && !this.player?.isSpeaking()) {
          this.userSpokeRecently = false;
          this.callbacks.onStateChange("listening");
          this.scheduleSilenceHint();
        }
      }, 8500);
    }, THINKING_UI_DELAY_MS);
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

  sendTextCue(text: string, options?: { isSilenceHint?: boolean }): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.clearTurnTimers();
    this.clearSilenceHintTimer();
    if (!options?.isSilenceHint) {
      this.silenceHintCount = 0;
    }
    this.callbacks.onStateChange("thinking");
    this.ws.send(
      JSON.stringify({
        clientContent: {
          turns: [{ role: "user", parts: [{ text }] }],
          turnComplete: true,
        },
      })
    );
    // Safety watchdog so sendTextCue (greeting, topic, or 4s silence hint) can never hang on "thinking"
    this.watchdogTimer = setTimeout(() => {
      this.watchdogTimer = null;
      if (this.isConnected && !this.player?.isSpeaking()) {
        this.userSpokeRecently = false;
        this.callbacks.onStateChange("listening");
        if (this.hasAiSpokenAtLeastOnce && !this.isMuted) {
          this.scheduleSilenceHint();
        }
      }
    }, 6500);
  }

  setMuted(muted: boolean): void {
    this.isMuted = muted;
    this.capture?.setMuted(muted);
    if (muted) {
      this.clearSilenceHintTimer();
    } else if (
      this.isConnected &&
      this.hasAiSpokenAtLeastOnce &&
      !this.player?.isSpeaking()
    ) {
      this.scheduleSilenceHint();
    }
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
    this.isMuted = false;
    this.userSpokeRecently = false;
    this.hasAiSpokenAtLeastOnce = false;
    this.aiStoppedSpeakingAtMs = 0;
    this.consecutiveSpeechFrames = 0;
    this.silenceHintCount = 0;
    this.clearTurnTimers();
    this.clearSilenceHintTimer();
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
