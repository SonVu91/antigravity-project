import { EndSensitivity, StartSensitivity } from "@google/genai";
import { describe, expect, it } from "vitest";
import {
  buildLowLatencyLiveConfig,
  getVadSilenceDurationMs,
  LIVE_MIC_CHUNK_SAMPLES_16K,
  MIC_LEVEL_THROTTLE_MS,
} from "./live-latency-config";

describe("Gemini Live low-latency configuration", () => {
  it("uses age-adaptive VAD silence durations (550ms for 2-8, 350ms for 9-12 and 13+)", () => {
    expect(getVadSilenceDurationMs("2-3")).toBe(550);
    expect(getVadSilenceDurationMs("4-5")).toBe(550);
    expect(getVadSilenceDurationMs("6-8")).toBe(550);
    expect(getVadSilenceDurationMs("9-12")).toBe(350);
    expect(getVadSilenceDurationMs("13+")).toBe(350);
  });

  it("disables internal thinking budget and enables high-sensitivity VAD", () => {
    const adultCfg = buildLowLatencyLiveConfig("13+");
    expect(adultCfg.thinkingConfig.thinkingBudget).toBe(0);
    expect(adultCfg.realtimeInputConfig.automaticActivityDetection).toEqual({
      disabled: false,
      startOfSpeechSensitivity: StartSensitivity.START_SENSITIVITY_HIGH,
      endOfSpeechSensitivity: EndSensitivity.END_SENSITIVITY_HIGH,
      prefixPaddingMs: 120,
      silenceDurationMs: 350,
    });

    const kidCfg = buildLowLatencyLiveConfig("4-5");
    expect(kidCfg.thinkingConfig.thinkingBudget).toBe(0);
    expect(
      kidCfg.realtimeInputConfig.automaticActivityDetection.silenceDurationMs
    ).toBe(550);
  });

  it("uses 40ms mic chunking and throttled RMS meter updates", () => {
    expect(LIVE_MIC_CHUNK_SAMPLES_16K).toBe(640);
    expect(MIC_LEVEL_THROTTLE_MS).toBeGreaterThanOrEqual(40);
  });
});
