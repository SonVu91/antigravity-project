import { EndSensitivity, StartSensitivity } from "@google/genai";
import type { AgeGroup } from "../types";

export const LIVE_MIC_CHUNK_SAMPLES_16K = 320; // 20ms at 16kHz for ultra-fast streaming
export const MIC_LEVEL_THROTTLE_MS = 50; // ~20fps UI meter instead of 375Hz main-thread spam

/**
 * Age-calibrated VAD silence duration:
 * Toddlers (2-5) get a gentle 500ms cushion so brief pauses mid-word don't cut them off,
 * while older kids and adults get snappy 300-450ms turn handoffs.
 */
export const UNIFIED_VAD_SILENCE_DURATION_MS = 300;
export const AUDIO_TURN_JITTER_BUFFER_SEC = 0.025; // 25ms crisp start cushion
export const ECHO_GATE_SPEECH_RMS_THRESHOLD = 0.045; // Allow deliberate loud barge-in while blocking soft speaker echo
export const POST_SPEECH_ECHO_COOLDOWN_MS = 450; // Ignore speaker tail reverb right after AI finishes speaking
export const MIC_SPEECH_LEVEL_THRESHOLD = 0.22; // Ignore soft fan/ambient noise so silence hints aren't falsely cancelled
export const MIC_SPEECH_SUSTAINED_FRAMES = 3; // Require ~150ms sustained voice (not a 1-frame tap/pop) to cancel silence hint
export const THINKING_UI_DELAY_MS = 260; // Instant visual feedback right after learner finishes speaking

/**
 * Proactive silence hint defaults (overridden per age group below).
 * For 2-3yo toddlers, waiting 4s creates awkward silence and drops engagement,
 * so they get a warm 2.3s nudge and up to 5 playful keeps-the-energy-alive hints.
 */
export const SILENCE_HINT_DELAY_MS = 4000;
export const MAX_SILENCE_HINTS = 3;

export function getVadSilenceDurationMs(ageGroup?: AgeGroup): number {
  switch (ageGroup) {
    case "2-3":
    case "4-5":
      return 500;
    case "6-8":
      return 450;
    case "9-12":
    case "13+":
    default:
      return UNIFIED_VAD_SILENCE_DURATION_MS;
  }
}

export function getSilenceHintDelayMs(ageGroup?: AgeGroup): number {
  switch (ageGroup) {
    case "2-3":
      return 2300;
    case "4-5":
      return 3200;
    case "6-8":
      return SILENCE_HINT_DELAY_MS;
    case "9-12":
    case "13+":
      return 4500;
    default:
      return SILENCE_HINT_DELAY_MS;
  }
}

export function getMaxSilenceHints(ageGroup?: AgeGroup): number {
  switch (ageGroup) {
    case "2-3":
      return 5;
    case "4-5":
      return 4;
    case "6-8":
    case "9-12":
    case "13+":
    default:
      return MAX_SILENCE_HINTS;
  }
}

export function buildSilenceHintCue(stage: number, ageGroup?: AgeGroup): string {
  if (ageGroup === "2-3") {
    if (stage === 1) {
      return "Your little 2-year-old friend is quiet right now—keep the mood super happy with zero awkward pause! Smile warmly, make a fun sound or tiny action, and offer an easy 2-choice hint spoken slowly and playfully.";
    }
    if (stage === 2) {
      return "Keep it super joyful and pressure-free! Playfully model the answer yourself once with clapping or a silly voice (e.g., 'I say... apple! Yay!'), and invite them or Mom/Dad to echo just 1 fun word.";
    }
    if (stage === 3) {
      return "Turn this into a tiny giggle game! Invite Mom or Dad right beside them to say it first ('Can Mommy or Daddy say it?'), cheer excitedly, and keep moving warmly.";
    }
    if (stage === 4) {
      return "Switch smoothly to a super exciting mini action or sound (like 'Woof woof!', 'Jump jump!', or 'Bye-bye!'). Keep talking warmly with zero pressure to answer right away.";
    }
    return "Do a brand-new, super-easy everyday peek-a-boo or animal sound game! Keep the warmth high and celebrate just being together.";
  }

  if (stage === 1) {
    return "I am not sure how to answer yet. Please encourage me warmly and give me a short, easy 2-choice hint or sentence starter for your last question, spoken slowly and clearly.";
  }
  if (stage === 2) {
    return "Please give me one super-short 1 to 3 word answer to repeat after you, spoken slowly and clearly.";
  }
  return "Let us try a brand-new, super-easy everyday topic! Ask me a fun, simple 2-choice question, spoken slowly and clearly.";
}

export function isLegacyThinkingBudgetLiveModel(model?: string): boolean {
  if (!model) return false;
  return model.includes("gemini-2.5");
}

export function buildLowLatencyLiveConfig(ageGroup: AgeGroup, model?: string) {
  const base = {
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

  // gemini-live-1 & gemini-4-live reject `thinkingBudget` (omitting thinkingLevel
  // defaults to fastest MINIMAL latency). Only legacy 2.5 Live models use thinkingBudget: 0.
  if (isLegacyThinkingBudgetLiveModel(model)) {
    return {
      thinkingConfig: {
        thinkingBudget: 0,
      },
      ...base,
    };
  }

  return base;
}
