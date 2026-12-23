import { EndSensitivity, StartSensitivity } from "@google/genai";
import { describe, expect, it } from "vitest";
import {
  AUDIO_TURN_JITTER_BUFFER_SEC,
  buildLowLatencyLiveConfig,
  buildSilenceHintCue,
  getMaxSilenceHints,
  getSilenceHintDelayMs,
  getVadSilenceDurationMs,
  LIVE_MIC_CHUNK_SAMPLES_16K,
  MAX_SILENCE_HINTS,
  MIC_LEVEL_THROTTLE_MS,
  SILENCE_HINT_DELAY_MS,
  UNIFIED_VAD_SILENCE_DURATION_MS,
} from "./live-latency-config";

describe("Gemini Live low-latency & toddler-friendly configuration", () => {
  it("calibrates VAD silence duration by age group", () => {
    expect(getVadSilenceDurationMs("2-3")).toBe(500);
    expect(getVadSilenceDurationMs("4-5")).toBe(500);
    expect(getVadSilenceDurationMs("6-8")).toBe(450);
    expect(getVadSilenceDurationMs("9-12")).toBe(300);
    expect(getVadSilenceDurationMs("13+")).toBe(300);
    expect(UNIFIED_VAD_SILENCE_DURATION_MS).toBe(300);
  });

  it("omits thinkingBudget for gemini-live-1 and keeps it only for legacy 2.5 models", () => {
    const adultCfg = buildLowLatencyLiveConfig("13+", "gemini-live-1");
    expect("thinkingConfig" in adultCfg).toBe(false);
    expect(adultCfg.realtimeInputConfig.automaticActivityDetection).toEqual({
      disabled: false,
      startOfSpeechSensitivity: StartSensitivity.START_SENSITIVITY_HIGH,
      endOfSpeechSensitivity: EndSensitivity.END_SENSITIVITY_HIGH,
      prefixPaddingMs: 100,
      silenceDurationMs: 300,
    });

    const toddlerCfg = buildLowLatencyLiveConfig("2-3", "gemini-live-1");
    expect("thinkingConfig" in toddlerCfg).toBe(false);
    expect(
      toddlerCfg.realtimeInputConfig.automaticActivityDetection.silenceDurationMs
    ).toBe(500);

    const legacyCfg = buildLowLatencyLiveConfig(
      "4-5",
      "gemini-2.5-flash-native-audio-preview-12-2025"
    );
    expect(
      "thinkingConfig" in legacyCfg ? legacyCfg.thinkingConfig?.thinkingBudget : -1
    ).toBe(0);
  });

  it("uses 20ms mic chunking, throttled RMS updates, and crisp 25ms audio buffer", () => {
    expect(LIVE_MIC_CHUNK_SAMPLES_16K).toBe(320);
    expect(MIC_LEVEL_THROTTLE_MS).toBeGreaterThanOrEqual(40);
    expect(AUDIO_TURN_JITTER_BUFFER_SEC).toBe(0.025);
  });

  it("gives 2-3yo toddlers a fast 2.3s proactive hint loop with 5 playful stages", () => {
    expect(getSilenceHintDelayMs("2-3")).toBe(2300);
    expect(getMaxSilenceHints("2-3")).toBe(5);
    expect(getSilenceHintDelayMs("4-5")).toBe(3200);
    expect(getMaxSilenceHints("4-5")).toBe(4);
    expect(getSilenceHintDelayMs("6-8")).toBe(SILENCE_HINT_DELAY_MS);
    expect(getMaxSilenceHints("6-8")).toBe(MAX_SILENCE_HINTS);

    expect(buildSilenceHintCue(1, "2-3")).toContain("2-year-old");
    expect(buildSilenceHintCue(3, "2-3")).toContain("Mom or Dad");
    expect(buildSilenceHintCue(1)).toContain("2-choice hint");
    expect(buildSilenceHintCue(2)).toContain("repeat after you");
    expect(buildSilenceHintCue(3)).toContain("brand-new, super-easy everyday topic");
  });
});
