import { EndSensitivity, StartSensitivity } from "@google/genai";
import type { AgeGroup } from "../types";

export const LIVE_MIC_CHUNK_SAMPLES_16K = 640; // 40ms at 16kHz (down from 100ms)
export const MIC_LEVEL_THROTTLE_MS = 50; // ~20fps UI meter instead of 375Hz main-thread spam

/**
 * Age-adaptive VAD silence duration:
 * - Older learners (9-12, 13+): snappy 350ms turn-taking like a real phone call
 * - Younger kids (2-8): 550ms breathing room so AI won't cut in mid-word while still responding fast
 */
export function getVadSilenceDurationMs(ageGroup: AgeGroup): number {
  if (ageGroup === "2-3" || ageGroup === "4-5" || ageGroup === "6-8") {
    return 550;
  }
  return 350;
}

export function buildLowLatencyLiveConfig(ageGroup: AgeGroup) {
  return {
    thinkingConfig: {
      thinkingBudget: 0,
    },
    realtimeInputConfig: {
      automaticActivityDetection: {
        disabled: false,
        startOfSpeechSensitivity: StartSensitivity.START_SENSITIVITY_HIGH,
        endOfSpeechSensitivity: EndSensitivity.END_SENSITIVITY_HIGH,
        prefixPaddingMs: 120,
        silenceDurationMs: getVadSilenceDurationMs(ageGroup),
      },
    },
  };
}
