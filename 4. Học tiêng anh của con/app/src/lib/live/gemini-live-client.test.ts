import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GeminiLiveClient } from "./gemini-live-client";
import {
  buildSilenceHintCue,
  SILENCE_HINT_DELAY_MS,
} from "./live-latency-config";
import type { AudioCaptureCallbacks } from "./audio-capture";

let capturedMicCallbacks: AudioCaptureCallbacks | null = null;
let capturedSpeakingCallback: ((speaking: boolean) => void) | undefined;
let playerSpeakingState = false;

vi.mock("./audio-capture", () => {
  return {
    MicAudioCapture: vi.fn().mockImplementation(() => ({
      start: vi.fn(async (cbs: AudioCaptureCallbacks) => {
        capturedMicCallbacks = cbs;
      }),
      setMuted: vi.fn(),
      stop: vi.fn(),
    })),
  };
});

vi.mock("./audio-player", () => {
  return {
    ZERO_AUDIO_METRICS: {
      amplitude: 0,
      lowEnergy: 0,
      midEnergy: 0,
      highEnergy: 0,
      plosive: 0,
      sibilant: 0,
    },
    PcmAudioPlayer: vi.fn().mockImplementation((onSpeakingChange?: (s: boolean) => void) => {
      capturedSpeakingCallback = onSpeakingChange;
      return {
        warmUp: vi.fn(),
        enqueuePcm24kBase64: vi.fn(() => {
          if (!playerSpeakingState) {
            playerSpeakingState = true;
            capturedSpeakingCallback?.(true);
          }
        }),
        pushTranscriptText: vi.fn(),
        interrupt: vi.fn(() => {
          playerSpeakingState = false;
          capturedSpeakingCallback?.(false);
        }),
        isSpeaking: vi.fn(() => playerSpeakingState),
        getAmplitude: vi.fn(() => 0),
        getAudioMetrics: vi.fn(() => ({
          amplitude: 0,
          lowEnergy: 0,
          midEnergy: 0,
          highEnergy: 0,
        })),
        dispose: vi.fn(() => {
          playerSpeakingState = false;
        }),
      };
    }),
  };
});

class MockWebSocket {
  static OPEN = 1;
  static latest: MockWebSocket | null = null;
  readyState = MockWebSocket.OPEN;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;

  constructor() {
    MockWebSocket.register(this);
    queueMicrotask(() => {
      this.onopen?.();
      queueMicrotask(() => {
        this.onmessage?.({
          data: JSON.stringify({ setupComplete: {} }),
        } as MessageEvent);
      });
    });
  }

  static register(instance: MockWebSocket): void {
    MockWebSocket.latest = instance;
  }

  send(payload: string): void {
    this.sent.push(payload);
  }

  close(): void {
    this.readyState = 3;
    this.onclose?.();
  }
}

function simulateAiTurnComplete() {
  MockWebSocket.latest?.onmessage?.({
    data: JSON.stringify({
      serverContent: {
        modelTurn: {
          parts: [{ inlineData: { mimeType: "audio/pcm", data: "AAAA" } }],
        },
      },
    }),
  } as MessageEvent);
  MockWebSocket.latest?.onmessage?.({
    data: JSON.stringify({
      serverContent: { turnComplete: true },
    }),
  } as MessageEvent);
  // Speaker finishes playing audio
  playerSpeakingState = false;
  capturedSpeakingCallback?.(false);
}

function getSentTextCues(): string[] {
  const ws = MockWebSocket.latest;
  if (!ws) return [];
  return ws.sent
    .map((s) => JSON.parse(s) as { clientContent?: { turns?: Array<{ parts?: Array<{ text?: string }> }> } })
    .filter((m) => m.clientContent?.turns?.[0]?.parts?.[0]?.text)
    .map((m) => m.clientContent!.turns![0].parts![0].text!);
}

describe("GeminiLiveClient 4-second 3-stage silence hints & echo immunity", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    capturedMicCallbacks = null;
    capturedSpeakingCallback = undefined;
    playerSpeakingState = false;
    MockWebSocket.latest = null;
    vi.stubGlobal("WebSocket", MockWebSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("fires all 3 escalating hints every 4s even with post-speech echo and room noise, then stops", async () => {
    const states: string[] = [];
    const client = new GeminiLiveClient({
      onStateChange: (s) => states.push(s),
      onUserTranscript: vi.fn(),
      onAssistantTranscript: vi.fn(),
      onMicLevel: vi.fn(),
      onError: vi.fn(),
    });

    await client.connect({
      ephemeralToken: "tok_buddy",
      model: "models/gemini-2.5-flash-native-audio-preview-12-2025",
      voiceProfile: "female",
    });

    // AI (Buddy) greets learner and finishes speaking
    simulateAiTurnComplete();

    // Simulate post-speech room reverb (within 450ms cooldown) + brief noise taps
    vi.advanceTimersByTime(100);
    capturedMicCallbacks?.onMicLevel(0.28);
    capturedMicCallbacks?.onMicLevel(0.26);
    capturedMicCallbacks?.onMicLevel(0.25);

    // After cooldown: soft ambient fan hum (0.16 < 0.22) and a single brief desk tap (0.35 for 1 frame)
    vi.advanceTimersByTime(600);
    capturedMicCallbacks?.onMicLevel(0.16);
    capturedMicCallbacks?.onMicLevel(0.15);
    capturedMicCallbacks?.onMicLevel(0.35);
    capturedMicCallbacks?.onMicLevel(0.05);

    // Advance remaining time to 4000ms -> Stage 1 hint MUST fire
    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS - 700);
    let cues = getSentTextCues();
    expect(cues).toHaveLength(2); // initial greeting + Stage 1
    expect(cues[1]).toBe(buildSilenceHintCue(1));
    expect(cues[1]).not.toContain("[System cue:");

    // AI speaks Stage 1 hint and finishes -> 4s later Stage 2 fires
    simulateAiTurnComplete();
    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS);
    cues = getSentTextCues();
    expect(cues).toHaveLength(3);
    expect(cues[2]).toBe(buildSilenceHintCue(2));

    // AI speaks Stage 2 hint and finishes -> 4s later Stage 3 (topic switch) fires
    simulateAiTurnComplete();
    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS);
    cues = getSentTextCues();
    expect(cues).toHaveLength(4);
    expect(cues[3]).toBe(buildSilenceHintCue(3));

    // AI speaks Stage 3 and finishes -> should NOT fire a 4th hint
    simulateAiTurnComplete();
    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS * 3);
    expect(getSentTextCues()).toHaveLength(4);
    expect(states[states.length - 1]).toBe("listening");

    client.disconnect();
  });

  it("cancels and resets silence hints when learner speaks or mutes", async () => {
    const client = new GeminiLiveClient({
      onStateChange: vi.fn(),
      onUserTranscript: vi.fn(),
      onAssistantTranscript: vi.fn(),
      onMicLevel: vi.fn(),
      onError: vi.fn(),
    });

    await client.connect({
      ephemeralToken: "tok_buddy",
      model: "models/gemini-2.5-flash-native-audio-preview-12-2025",
    });

    simulateAiTurnComplete();

    // Mute pauses the silence hint timer
    client.setMuted(true);
    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS * 2);
    expect(getSentTextCues()).toHaveLength(1); // Only initial greeting

    // Unmute restarts 4s timer -> Stage 1 fires
    client.setMuted(false);
    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS);
    expect(getSentTextCues()).toHaveLength(2);

    // AI responds, then user actually speaks (inputTranscription) -> cancels & resets counter to 0
    simulateAiTurnComplete();
    vi.advanceTimersByTime(1500);
    MockWebSocket.latest?.onmessage?.({
      data: JSON.stringify({
        serverContent: { inputTranscription: { text: "Apple!" } },
      }),
    } as MessageEvent);

    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS);
    expect(getSentTextCues()).toHaveLength(2); // No hint fired while user answered

    // Next AI turn -> counter was reset, so Stage 1 fires again after 4s of silence
    simulateAiTurnComplete();
    vi.advanceTimersByTime(SILENCE_HINT_DELAY_MS);
    const cues = getSentTextCues();
    expect(cues).toHaveLength(3);
    expect(cues[2]).toBe(buildSilenceHintCue(1));

    client.disconnect();
  });
});
