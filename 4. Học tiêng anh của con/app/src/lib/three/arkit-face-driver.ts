import type { AudioVisemeMetrics } from "../types";
import type { LiveConnectionState } from "../live/gemini-live-client";

export interface FaceDriverInput {
  state: LiveConnectionState;
  audio: AudioVisemeMetrics;
  micLevel: number;
  isHappyActive: boolean;
  timeSec: number;
  blinkWeight: number; // 0..1 smooth blink curve
}

export interface HeadPose {
  headPitch: number; // radians (+ down, - up)
  headYaw: number; // radians (+ right, - left)
  headRoll: number; // radians (+ tilt right, - tilt left)
  neckPitch: number;
  neckYaw: number;
  spinePitch: number;
  breathY: number; // subtle vertical breathing offset
}

export interface FaceDriverOutput {
  blendshapes: Record<string, number>;
  pose: HeadPose;
  /** High-level summary metrics for stylized 3D rigs & testing */
  jawOpen: number;
  mouthRound: number;
  mouthSmile: number;
  eyeGazeX: number; // -1..1
  eyeGazeY: number; // -1..1
  browLift: number; // 0..1
  earPerk: number; // -1..1
}

function clamp01(v: number): number {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

/**
 * Computes a smooth, natural periodic blink weight (0..1) from elapsed time.
 * Produces organic blinks every ~3.4s with occasional natural double-blinks.
 */
export function computeBlinkWeight(timeSec: number): number {
  const cycle = 3.6;
  const cycleIndex = Math.floor(timeSec / cycle);
  // Deterministic pseudo-jitter per cycle so blinks don't feel robotic
  const jitter = ((Math.sin(cycleIndex * 12.9898) * 43758.5453) % 1 + 1) % 1;
  const blinkStart = 0.6 + jitter * 1.8;
  const localT = (timeSec % cycle) - blinkStart;
  const duration = 0.16;

  if (localT >= 0 && localT <= duration) {
    return Math.sin((localT / duration) * Math.PI);
  }

  // Every 4th cycle, add a quick natural double-blink
  if (cycleIndex % 4 === 2) {
    const secondT = localT - 0.24;
    if (secondT >= 0 && secondT <= 0.14) {
      return Math.sin((secondT / 0.14) * Math.PI) * 0.92;
    }
  }

  return 0;
}

/**
 * Pure 60fps solver mapping live voice frequency metrics & conversation state
 * into 52 ARKit blendshapes + Oculus Visemes + natural head/neck/breathing pose.
 */
export function computeArkitFaceState(input: FaceDriverInput): FaceDriverOutput {
  const { state, audio, micLevel, isHappyActive, timeSec, blinkWeight } = input;
  const amp = clamp01(audio.amplitude);
  const low = clamp01(audio.lowEnergy);
  const mid = clamp01(audio.midEnergy);
  const high = clamp01(audio.highEnergy);

  const hasVoice = amp >= 0.035;
  const isSpeaking = state === "speaking" || hasVoice;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  // 1. Continuous 60fps lip-sync viseme synthesis
  // Add subtle syllable articulation wave when speaking so held vowels still feel alive
  const syllableRipple = hasVoice
    ? 0.88 + 0.12 * Math.sin(timeSec * 19.5)
    : 0;

  const rawJaw = hasVoice
    ? clamp01((amp * 0.88 + mid * 0.32) * syllableRipple)
    : 0;
  const jawOpen = clamp01(rawJaw * 0.78);

  // Rounded "O" / "U" shape when low-mid formants dominate over mid/high
  const roundBias = hasVoice
    ? clamp01((low - mid * 0.62) * 2.2) * clamp01(amp * 3.2)
    : 0;
  const mouthRound = clamp01(roundBias * 0.85);

  // Wide "E" / "I" / sibilant stretch when mid+high formants dominate
  const wideStretch = hasVoice
    ? clamp01((mid * 0.65 + high * 0.9 - low * 0.35) * 1.4) * clamp01(amp * 2.6)
    : 0;

  // 2. Emotional smile & cheek squint
  let mouthSmile = 0.24;
  let cheekSquint = 0.12;
  let eyeSquint = 0.06;
  let eyeWide = 0;
  let browLift = 0.08;
  let browDown = 0;

  if (isHappyActive) {
    mouthSmile = hasVoice ? 0.48 : 0.74;
    cheekSquint = 0.56;
    eyeSquint = 0.34;
    browLift = 0.26;
  } else if (isSpeaking) {
    mouthSmile = 0.28 + Math.sin(timeSec * 2.1) * 0.05;
    cheekSquint = 0.18 + amp * 0.14;
    browLift = 0.12 + amp * 0.38;
  } else if (isListening) {
    mouthSmile = 0.32 + Math.min(0.18, micLevel * 0.45);
    cheekSquint = 0.2;
    eyeWide = 0.12 + Math.min(0.12, micLevel * 0.3);
    browLift = 0.14 + Math.min(0.18, micLevel * 0.35);
  } else if (isThinking) {
    mouthSmile = 0.1;
    cheekSquint = 0.05;
    browLift = 0.34;
    browDown = 0.12;
  }

  // 3. Natural eye gaze (micro-saccades + thoughtful upward-right glance when thinking)
  let eyeGazeX = Math.sin(timeSec * 0.65) * 0.09;
  let eyeGazeY = Math.sin(timeSec * 0.45 + 1.1) * 0.05;

  if (isThinking) {
    eyeGazeX = 0.36 + Math.sin(timeSec * 1.4) * 0.08;
    eyeGazeY = 0.32 + Math.cos(timeSec * 1.1) * 0.06;
  } else if (isListening) {
    // Warm attentive eye contact
    eyeGazeX = Math.sin(timeSec * 0.5) * 0.04;
    eyeGazeY = 0.03;
  }

  const lookUp = clamp01(eyeGazeY);
  const lookDown = clamp01(-eyeGazeY);
  const lookRight = clamp01(eyeGazeX);
  const lookLeft = clamp01(-eyeGazeX);

  // 4. Full ARKit + Oculus Viseme blendshape dictionary
  const blink = clamp01(blinkWeight);
  const blendshapes: Record<string, number> = {
    // Mouth & Jaw (ARKit)
    jawOpen,
    mouthOpen: jawOpen,
    mouthFunnel: mouthRound,
    mouthPucker: clamp01(mouthRound * 0.72 + (isThinking ? 0.18 : 0)),
    mouthSmile: mouthSmile,
    mouthSmileLeft: mouthSmile,
    mouthSmileRight: mouthSmile,
    mouthStretchLeft: clamp01(wideStretch * 0.45),
    mouthStretchRight: clamp01(wideStretch * 0.45),
    mouthUpperUpLeft: clamp01(jawOpen * 0.26 + wideStretch * 0.18),
    mouthUpperUpRight: clamp01(jawOpen * 0.26 + wideStretch * 0.18),
    mouthLowerDownLeft: clamp01(jawOpen * 0.42),
    mouthLowerDownRight: clamp01(jawOpen * 0.42),
    mouthClose: clamp01(hasVoice ? 0 : 0.05),
    mouthDimpleLeft: clamp01(mouthSmile * 0.35),
    mouthDimpleRight: clamp01(mouthSmile * 0.35),
    mouthLeft: isThinking ? 0.14 : 0,

    // Oculus Visemes (for RPM / TalkingHead GLBs)
    viseme_sil: hasVoice ? 0 : 0.1,
    viseme_aa: clamp01(jawOpen * 0.85 * (1 - mouthRound * 0.65)),
    viseme_O: clamp01(mouthRound * 0.9),
    viseme_U: clamp01(mouthRound * 0.55),
    viseme_E: clamp01(wideStretch * 0.72),
    viseme_I: clamp01(wideStretch * 0.45),
    viseme_PP: hasVoice && amp < 0.08 ? 0.25 : 0,

    // Eyes & Eyelids
    eyeBlinkLeft: blink,
    eyeBlinkRight: blink,
    eyeSquintLeft: clamp01(eyeSquint * (1 - blink * 0.5)),
    eyeSquintRight: clamp01(eyeSquint * (1 - blink * 0.5)),
    eyeWideLeft: clamp01(eyeWide * (1 - blink)),
    eyeWideRight: clamp01(eyeWide * (1 - blink)),
    eyeLookUpLeft: lookUp,
    eyeLookUpRight: lookUp,
    eyeLookDownLeft: lookDown,
    eyeLookDownRight: lookDown,
    eyeLookOutLeft: lookLeft,
    eyeLookInRight: lookLeft,
    eyeLookInLeft: lookRight,
    eyeLookOutRight: lookRight,

    // Brows & Cheeks
    browInnerUp: browLift,
    browOuterUpLeft: clamp01(browLift * 0.75),
    browOuterUpRight: clamp01(browLift * (isThinking ? 1.15 : 0.75)),
    browDownLeft: browDown,
    browDownRight: isThinking ? 0 : browDown,
    cheekSquintLeft: cheekSquint,
    cheekSquintRight: cheekSquint,
  };

  // 5. Lifelike skeletal head, neck & breathing motion
  const breathWave = Math.sin(timeSec * 1.65);
  const breathY = breathWave * 0.006;
  const spinePitch = breathWave * 0.015;

  let headPitch = Math.sin(timeSec * 0.9) * 0.02;
  let headYaw = Math.sin(timeSec * 0.55) * 0.045;
  let headRoll = Math.sin(timeSec * 0.72 + 0.8) * 0.025;
  let earPerk = 0;

  if (isSpeaking) {
    // Expressive conversational head nods & subtle sway synced to voice
    headPitch += -amp * 0.09 + Math.sin(timeSec * 4.2) * amp * 0.055;
    headYaw += Math.sin(timeSec * 1.7) * (0.04 + amp * 0.05);
    headRoll += Math.cos(timeSec * 1.4) * (0.03 + amp * 0.045);
    earPerk = 0.25 + amp * 0.5;
  } else if (isListening) {
    // Attentive head tilt + encouraging micro-nods when the learner speaks
    const nod = micLevel > 0.07 ? Math.sin(timeSec * 6.5) * Math.min(0.08, micLevel * 0.25) : 0;
    headPitch += 0.035 + nod;
    headYaw += -0.04;
    headRoll += -0.065;
    earPerk = 0.55 + Math.min(0.45, micLevel * 1.2);
  } else if (isThinking) {
    headPitch += -0.06;
    headYaw += 0.08;
    headRoll += 0.06;
    earPerk = -0.2;
  }

  if (isHappyActive) {
    headPitch += Math.sin(timeSec * 5.2) * 0.04;
    headRoll += Math.sin(timeSec * 3.8) * 0.055;
    earPerk = 0.85;
  }

  return {
    blendshapes,
    pose: {
      headPitch,
      headYaw,
      headRoll,
      neckPitch: headPitch * 0.4,
      neckYaw: headYaw * 0.35,
      spinePitch,
      breathY,
    },
    jawOpen,
    mouthRound,
    mouthSmile,
    eyeGazeX,
    eyeGazeY,
    browLift,
    earPerk,
  };
}
