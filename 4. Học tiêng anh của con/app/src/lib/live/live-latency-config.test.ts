import { EndSensitivity, StartSensitivity } from "@google/genai";
import { describe, expect, it } from "vitest";
import {
  AUDIO_TURN_JITTER_BUFFER_SEC,
  buildLowLatencyLiveConfig,
  getVadSilenceDurationMs,
  LIVE_MIC_CHUNK_SAMPLES_16K,
  MIC_LEVEL_THROTTLE_MS,
  UNIFIED_VAD_SILENCE_DURATION_MS,
} from "./live-latency-config";

describe("Gemini Live low-latency configuration", () => {
  it("uses unified beginner-friendly VAD silence duration (650ms) for all age groups", () => {
    expect(getVadSilenceDurationMs("2-3")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("4-5")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("6-8")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("9-12")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(getVadSilenceDurationMs("13+")).toBe(UNIFIED_VAD_SILENCE_DURATION_MS);
    expect(UNIFIED_VAD_SILENCE_DURATION_MS).toBe(650);
  });

  it("disables internal thinking budget and enables high-sensitivity patient VAD", () => {
    const adultCfg = buildLowLatencyLiveConfig("13+");
    expect(adultCfg.thinkingConfig.thinkingBudget).toBe(0);
    expect(adultCfg.realtimeInputConfig.automaticActivityDetection).toEqual({
      disabled: false,
      startOfSpeechSensitivity: StartSensitivity.START_SENSITIVITY_HIGH,
      endOfSpeechSensitivity: EndSensitivity.END_SENSITIVITY_HIGH,
      prefixPaddingMs: 140,
      silenceDurationMs: 650,
    });

    const kidCfg = buildLowLatencyLiveConfig("4-5");
    expect(kidCfg.thinkingConfig.thinkingBudget).toBe(0);
    expect(
      kidCfg.realtimeInputConfig.automaticActivityDetection.silenceDurationMs
    ).toBe(650);
  });

  it("uses 40ms mic chunking, throttled RMS updates, and smooth turn jitter buffer", () => {
    expect(LIVE_MIC_CHUNK_SAMPLES_16K).toBe(640);
    expect(MIC_LEVEL_THROTTLE_MS).toBeGreaterThanOrEqual(40);
    expect(AUDIO_TURN_JITTER_BUFFER_SEC).toBeGreaterThanOrEqual(0.04);
  });
});
