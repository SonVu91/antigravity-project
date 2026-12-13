import type { AudioVisemeMetrics, AvatarCategory } from "../types";
import type { LiveConnectionState } from "../live/gemini-live-client";
import { detectPositiveEmotion } from "../avatar-expression";
import { computeBlinkWeight } from "./arkit-face-driver";

export type ConversationalMood = "neutral" | "happy" | "curious";

const CURIOUS_QUESTION_REGEX =
  /\?\s*$|^\s*(what|where|when|why|who|how|do you|did you|can you|would you|have you|are you|is it)\b/i;

export function detectConversationalMood(
  text: string | null | undefined
): ConversationalMood {
  if (!text) return "neutral";
  if (detectPositiveEmotion(text)) return "happy";
  if (CURIOUS_QUESTION_REGEX.test(text.trim())) return "curious";
  return "neutral";
}

export interface LivePortraitInput {
  category: AvatarCategory;
  state: LiveConnectionState;
  audio: AudioVisemeMetrics;
  micLevel: number;
  mood: ConversationalMood;
  timeSec: number;
}

export interface LivePortraitUniformState {
  // Continuous 4-channel viseme blend weights (sum = 1.0)
  wIdle: number;
  wSmall: number;
  wWide: number;
  wRound: number;
  // Independent eye / expression layers (0..1)
  blink: number;
  thinking: number;
  happy: number;
  // Continuous GPU UV micro-deformations
  jawDrop: number; // 0..1 smooth chin/jaw descent when speaking
  browLift: number; // 0..1 eyebrow raise on questions/emphasis/thinking
  cheekGlow: number; // 0..1 warm Duchenne smile glow
  // 2.5D volumetric head parallax & breathing
  parallaxX: number; // -1..1 horizontal head turn
  parallaxY: number; // -1..1 vertical head nod
  tiltRad: number; // subtle roll tilt in radians
  breathScale: number; // 1.0 +/- subtle breathing
}

function clamp01(v: number): number {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

/**
 * Pure 60fps 2.5D Live-Portrait shader state solver.
 * Produces continuous (non-stepped) mouth blending weights, independent blinking,
 * conversational mood micro-expressions, and age-appropriate 2.5D parallax motion.
 */
export function computeLivePortraitState(
  input: LivePortraitInput
): LivePortraitUniformState {
  const { category, state, audio, micLevel, mood, timeSec } = input;
  const isAnimal = category === "animal";
  const motionScale = isAnimal ? 1.0 : 0.58; // Calm FaceTime teachers, lively animals

  const amp = clamp01(audio.amplitude);
  const low = clamp01(audio.lowEnergy);
  const mid = clamp01(audio.midEnergy);
  const high = clamp01(audio.highEnergy);

  const hasVoice = amp >= 0.032;
  const isSpeaking = state === "speaking" || hasVoice;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  // 1. Continuous 4-channel viseme weights (mouth opens seamlessly with 0ms latency)
  let wIdle = 1;
  let wSmall = 0;
  let wWide = 0;
  let wRound = 0;

  if (hasVoice) {
    // Organic syllable articulation wave prevents static "frozen open" mouth on held vowels
    const syllableWave = 0.86 + 0.14 * Math.sin(timeSec * 18.5);
    const openEnergy = clamp01((amp * 1.15 + mid * 0.25) * syllableWave);

    // Rounded "O"/"U" dominance when low-mid formants dominate over mid+high
    const roundScore = clamp01((low - mid * 0.65) * 2.4) * clamp01(amp * 3.0);
    // Wide "A" dominance when amplitude & mid formants are strong
    const wideScore = clamp01((openEnergy - 0.22) * 1.65) * (1 - roundScore * 0.7);
    // Soft/mid "E"/"I"/consonant shape
    const smallScore = clamp01(openEnergy * 1.8) * (1 - wideScore * 0.65) * (1 - roundScore * 0.6);
    const idleResidual = clamp01(1 - openEnergy * 2.6);

    const sum = idleResidual + smallScore + wideScore + roundScore || 1;
    wIdle = idleResidual / sum;
    wSmall = smallScore / sum;
    wWide = wideScore / sum;
    wRound = roundScore / sum;
  }

  // 2. Continuous GPU jaw-drop & brow emphasis
  const jawDrop = hasVoice ? clamp01(wWide * 0.9 + wRound * 0.65 + wSmall * 0.35) : 0;

  let browLift = 0.05;
  if (isThinking) {
    browLift = 0.58;
  } else if (mood === "curious") {
    browLift = isSpeaking ? 0.52 + amp * 0.25 : 0.45;
  } else if (isSpeaking) {
    browLift = 0.14 + amp * 0.48 + high * 0.18;
  } else if (isListening) {
    browLift = 0.12 + Math.min(0.32, micLevel * 0.75);
  } else if (mood === "happy") {
    browLift = 0.28;
  }
  browLift = clamp01(browLift);

  // 3. Independent eye blink & contextual expression layers
  const blink = computeBlinkWeight(timeSec);
  const thinking = isThinking ? 0.92 : 0;
  const happy =
    mood === "happy" ? (hasVoice ? 0.45 : 0.88) : isListening && micLevel > 0.12 ? 0.22 : 0;
  const cheekGlow = clamp01(happy * 0.85 + (isSpeaking ? amp * 0.2 : 0));

  // 4. Organic 2.5D volumetric head parallax, nodding & breathing
  const breathWave = Math.sin(timeSec * 1.55);
  const breathScale = 1 + breathWave * (isAnimal ? 0.011 : 0.006);

  let parallaxX = Math.sin(timeSec * 0.55) * 0.22 * motionScale;
  let parallaxY = breathWave * 0.14 * motionScale;
  let tiltRad = Math.sin(timeSec * 0.65 + 0.7) * 0.018 * motionScale;

  if (isSpeaking) {
    // Expressive syllable-synced head nods & subtle conversational sway
    parallaxX += Math.sin(timeSec * 1.65) * (0.2 + amp * 0.32) * motionScale;
    parallaxY += (Math.sin(timeSec * 4.4) * amp * 0.38 - amp * 0.18) * motionScale;
    tiltRad += Math.cos(timeSec * 1.35) * (0.018 + amp * 0.028) * motionScale;
  } else if (isListening) {
    // Attentive slight head tilt + encouraging nod when the learner speaks
    const nod =
      micLevel > 0.06
        ? Math.sin(timeSec * 6.2) * Math.min(0.35, micLevel * 0.95) * motionScale
        : 0;
    parallaxX += -0.18 * motionScale;
    parallaxY += 0.12 * motionScale + nod;
    tiltRad += -0.042 * motionScale;
  } else if (isThinking) {
    parallaxX += 0.34 * motionScale;
    parallaxY += -0.26 * motionScale;
    tiltRad += 0.045 * motionScale;
  }

  if (mood === "curious" && !isThinking) {
    tiltRad += 0.032 * motionScale;
  } else if (mood === "happy") {
    parallaxY += Math.sin(timeSec * 4.8) * 0.18 * motionScale;
    tiltRad += Math.sin(timeSec * 3.4) * 0.025 * motionScale;
  }

  return {
    wIdle,
    wSmall,
    wWide,
    wRound,
    blink,
    thinking,
    happy,
    jawDrop,
    browLift,
    cheekGlow,
    parallaxX,
    parallaxY,
    tiltRad,
    breathScale,
  };
}
