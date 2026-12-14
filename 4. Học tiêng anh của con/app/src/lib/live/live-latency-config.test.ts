import { EndSensitivity, StartSensitivity } from "@google/genai";
import { describe, expect, it } from "vitest";
import {
  AUDIO_TURN_JITTER_BUFFER_SEC,
  buildLowLatencyLiveConfig,
  buildSilenceHintCue,
  getVadSilenceDurationMs,
  LIVE_MIC_CHUNK_SAMPLES_16K,
  MAX_SILENCE_HINTS,
  MIC_LEVEL_THROTTLE_MS,
  SILENCE_HINT_DELAY_MS,
  UNIFIED_VAD_SILENCE_DURATION_MS,
} from "./live-latency-config";

describe("Gemini Live low-latency configuration", () => {
  it("uses snappy 300ms unified VAD silence duration for all age groups", () => {
    expect(getVadSilenceDurationMs("2-3")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("4-5")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("6-8")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("9-12")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("13+")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(UNIFIED_VAD_SILENCE_DURATION_MS).toBe(300);
  });

  it("disables internal thinking budget and enables high-sensitivity snappy VAD", () => {
    const adultCfg = buildLowLatencyLiveConfig("13+");
    expect(adultCfg.thinkingConfig.thinkingBudget).toBe(0);
    expect(adultCfg.realtimeInputConfig.automaticActivityDetection).toEqual({
      disabled: false,
      startOfSpeechSensitivity: StartSensitivity.START_SENSITIVITY_HIGH,
      endOfSpeechSensitivity: EndSensitivity.END_SENSITIVITY_HIGH,
      prefixPaddingMs: 100,
      silenceDurationMs: 300,
    });

    const kidCfg = buildLowLatencyLiveConfig("4-5");
    expect(kidCfg.thinkingConfig.thinkingBudget).toBe(0);
    expect(
      kidCfg.realtimeInputConfig.automaticActivityDetection.silenceDurationMs
    ).toBe(300);
  });

  it("uses 20ms mic chunking, throttled RMS updates, and crisp 25ms audio buffer", () => {
    expect(LIVE_MIC_CHUNK_SAMPLES_16K).toBe(320);
    expect(MIC_LEVEL_THROTTLE_MS).toBeGreaterThanOrEqual(40);
    expect(AUDIO_TURN_JITTER_BUFFER_SEC).toBe(0.025);
  });

  it("configures 4-second proactive silence hints with 3 escalating stages", () => {
    expect(SILENCE_HINT_DELAY_MS).toBe(4000);
    expect(MAX_SILENCE_HINTS).toBe(3);
    expect(buildSilenceHintCue(1)).toContain("2-choice hint");
    expect(buildSilenceHintCue(2)).toContain("repeat after you");
    expect(buildSilenceHintCue(3)).toContain("brand-new, super-easy everyday topic");
  });
});
