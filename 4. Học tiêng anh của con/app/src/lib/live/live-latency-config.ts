import { EndSensitivity, StartSensitivity } from "@google/genai";
import type { AgeGroup } from "../types";

export const LIVE_MIC_CHUNK_SAMPLES_16K = 640; // 40ms at 16kHz for low-latency streaming
export const MIC_LEVEL_THROTTLE_MS = 50; // ~20fps UI meter instead of 375Hz main-thread spam

/**
 * Unified beginner-first VAD silence duration (650ms) for ALL age groups.
 * Both children and adult beginners often pause briefly while searching for an English word;
 * 650ms prevents premature cut-offs while still keeping turn-taking snappy.
 */
export const UNIFIED_VAD_SILENCE_DURATION_MS = 650;
export const AUDIO_TURN_JITTER_BUFFER_SEC = 0.045; // 45ms smooth start cushion to prevent mobile audio stutter
export const ECHO_GATE_SPEECH_RMS_THRESHOLD = 0.045; // Allow deliberate loud barge-in while blocking soft speaker echo

export function getVadSilenceDurationMs(_ageGroup?: AgeGroup): number {
  void _ageGroup;
  return UNIFIED_VAD_SILENCE_DURATION_MS;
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
        prefixPaddingMs: 140,
        silenceDurationMs: getVadSilenceDurationMs(ageGroup),
      },
    },
  };
}
