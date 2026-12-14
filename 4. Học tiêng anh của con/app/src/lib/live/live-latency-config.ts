import { EndSensitivity, StartSensitivity } from "@google/genai";
import type { AgeGroup } from "../types";

export const LIVE_MIC_CHUNK_SAMPLES_16K = 320; // 20ms at 16kHz for ultra-fast streaming
export const MIC_LEVEL_THROTTLE_MS = 50; // ~20fps UI meter instead of 375Hz main-thread spam

/**
 * Snappy 300ms VAD silence duration for ALL age groups:
 * AI responds almost immediately once the learner finishes speaking.
 */
export const UNIFIED_VAD_SILENCE_DURATION_MS = 300;
export const AUDIO_TURN_JITTER_BUFFER_SEC = 0.025; // 25ms crisp start cushion
export const ECHO_GATE_SPEECH_RMS_THRESHOLD = 0.045; // Allow deliberate loud barge-in while blocking soft speaker echo
export const THINKING_UI_DELAY_MS = 260; // Instant visual feedback right after learner finishes speaking

/**
 * Proactive silence hint configuration:
 * If the learner hasn't answered within 4 seconds after the AI finishes speaking,
 * the AI gently steps in with up to 3 escalating hints (easy choices -> echo phrase -> fresh easy topic).
 */
export const SILENCE_HINT_DELAY_MS = 4000;
export const MAX_SILENCE_HINTS = 3;

export function buildSilenceHintCue(stage: 1 | 2 | 3): string {
  if (stage === 1) {
    return "[System cue: The learner has been quiet for 4 seconds and may be unsure how to answer. Warmly encourage them in slow, crystal-clear English (Ms. Rachel style, zero swallowed sounds) and give an easy 2-choice hint or a short sentence starter for your last question, such as 'You can say: ...'. Keep it to 1–2 very short sentences.]";
  }
  if (stage === 2) {
    return "[System cue: The learner is still quiet after the first hint. Cheerfully give them one super-short, easy 1–3 word answer to repeat after you in slow, crystal-clear English (e.g., 'Let us say it together! Ready? ...'). Keep it warm and ultra-short.]";
  }
  return "[System cue: The learner is still quiet after two hints. Warmly and playfully switch to a brand-new, super-easy everyday topic with a fun, simple 2-choice question in slow, crystal-clear English to spark their interest. Keep it to 1–2 short sentences.]";
}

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
        prefixPaddingMs: 100,
        silenceDurationMs: getVadSilenceDurationMs(ageGroup),
      },
    },
  };
}
