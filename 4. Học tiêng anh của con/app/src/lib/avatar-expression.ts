import type { AudioVisemeMetrics, AvatarFrameKey } from "./types";
import type { LiveConnectionState } from "./live/gemini-live-client";

const POSITIVE_PRAISE_REGEX =
  /\b(great job|good job|well done|awesome|amazing|wonderful|excellent|fantastic|bravo|yay|hooray|woohoo|proud of you|super|nice work|high five|love it|perfect|wow|you did it|spot on)\b/i;

export function detectPositiveEmotion(text: string | null | undefined): boolean {
  if (!text) return false;
  return POSITIVE_PRAISE_REGEX.test(text);
}

export interface VisemeSelectionInput {
  state: LiveConnectionState;
  audio: AudioVisemeMetrics;
  isBlinking: boolean;
  isHappyActive: boolean;
}

/**
 * Pure mapping from live connection state + audio frequency metrics + blink/emotion flags
 * to the active portrait frame key.
 */
export function selectAvatarFrame({
  state,
  audio,
  isBlinking,
  isHappyActive,
}: VisemeSelectionInput): AvatarFrameKey {
  const { amplitude, lowEnergy, midEnergy } = audio;
  const hasVoiceEnergy = amplitude >= 0.055;
  const isSpeaking = state === "speaking" || hasVoiceEnergy;

  if (isSpeaking) {
    if (!hasVoiceEnergy) {
      // Brief pause between words/syllables
      if (isHappyActive) return "happy";
      return isBlinking ? "blink" : "idle";
    }

    // Rounded "O" / "U" vowels: strong low-mid energy relative to mid formants
    if (lowEnergy >= 0.16 && lowEnergy > midEnergy * 1.15) {
      return "mouth-round";
    }

    // Wide open "A" vowel / energetic syllable
    if (amplitude >= 0.3 || (amplitude >= 0.2 && midEnergy >= 0.22)) {
      return "mouth-wide";
    }

    // Gentle mid-speech mouth shape ("E"/"I"/consonants)
    return "mouth-small";
  }

  if (state === "thinking" || state === "connecting") {
    return isBlinking ? "blink" : "thinking";
  }

  if (state === "listening") {
    if (isHappyActive) {
      return isBlinking ? "blink" : "happy";
    }
    return isBlinking ? "blink" : "idle";
  }

  // Idle or error
  return isBlinking ? "blink" : "idle";
}

export const MOUTH_FRAMES: ReadonlySet<AvatarFrameKey> = new Set([
  "mouth-small",
  "mouth-wide",
  "mouth-round",
]);

/**
 * Stabilizes rapid frame transitions during speech so mouth shapes hold cleanly
 * (~65ms minimum hold between different mouth visemes) while reacting immediately
 * to silence or non-mouth expression changes.
 */
export function stabilizeAvatarFrame(params: {
  previousFrame: AvatarFrameKey;
  candidateFrame: AvatarFrameKey;
  lastChangeMs: number;
  nowMs: number;
  minMouthHoldMs?: number;
}): { frame: AvatarFrameKey; changedAtMs: number } {
  const {
    previousFrame,
    candidateFrame,
    lastChangeMs,
    nowMs,
    minMouthHoldMs = 65,
  } = params;

  if (candidateFrame === previousFrame) {
    return { frame: previousFrame, changedAtMs: lastChangeMs };
  }

  // Only debounce rapid mouth-to-mouth jitter; let silence/blink/thinking/happy switch immediately
  if (
    MOUTH_FRAMES.has(previousFrame) &&
    MOUTH_FRAMES.has(candidateFrame) &&
    nowMs - lastChangeMs < minMouthHoldMs
  ) {
    return { frame: previousFrame, changedAtMs: lastChangeMs };
  }

  return { frame: candidateFrame, changedAtMs: nowMs };
}

/**
 * Ensures natural, connected mouth transitions by stepping through "mouth-small"
 * instead of jumping directly between "idle" (closed) and wide/round open shapes.
 */
export function stepMouthFrameSequentially(
  current: AvatarFrameKey,
  target: AvatarFrameKey
): { nextFrame: AvatarFrameKey; isBridgeStep: boolean } {
  if (current === target) {
    return { nextFrame: current, isBridgeStep: false };
  }

  const isWideOrRound = (f: AvatarFrameKey) =>
    f === "mouth-wide" || f === "mouth-round";

  if (current === "idle" && isWideOrRound(target)) {
    return { nextFrame: "mouth-small", isBridgeStep: true };
  }

  if (isWideOrRound(current) && target === "idle") {
    return { nextFrame: "mouth-small", isBridgeStep: true };
  }

  return { nextFrame: target, isBridgeStep: false };
}

export interface HeadMotionStyle {
  tiltDeg: number;
  scale: number;
  translateY: number;
}

/**
 * Computes subtle organic head motion (tilt, syllable bounce, attentive nod)
 * tailored for animal vs teacher avatars.
 */
export function computeHeadMotion(params: {
  category: "animal" | "teacher";
  state: LiveConnectionState;
  amplitude: number;
  micLevel: number;
  isHappyActive: boolean;
}): HeadMotionStyle {
  const { category, state, amplitude, micLevel, isHappyActive } = params;
  const isAnimal = category === "animal";
  const isSpeaking = state === "speaking" || amplitude >= 0.055;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  if (isSpeaking) {
    const bounceBoost = isAnimal ? 0.042 : 0.022;
    const liftPx = isAnimal ? -amplitude * 3.5 : -amplitude * 1.8;
    const speakTilt = isHappyActive
      ? isAnimal
        ? -2.2
        : -1.1
      : (amplitude - 0.2) * (isAnimal ? 2.5 : 1.1);
    return {
      tiltDeg: Number(speakTilt.toFixed(2)),
      scale: Number((1 + amplitude * bounceBoost).toFixed(4)),
      translateY: Number(liftPx.toFixed(2)),
    };
  }

  if (isListening) {
    const attentiveNod = micLevel > 0.08 ? Math.min(2.5, micLevel * 5) : 0;
    return {
      tiltDeg: isAnimal ? -3.2 : -1.5,
      scale: Number((1 + micLevel * (isAnimal ? 0.025 : 0.012)).toFixed(4)),
      translateY: Number(attentiveNod.toFixed(2)),
    };
  }

  if (isThinking) {
    return {
      tiltDeg: isAnimal ? 3.4 : 1.6,
      scale: 1,
      translateY: -1,
    };
  }

  return {
    tiltDeg: 0,
    scale: 1,
    translateY: 0,
  };
}
