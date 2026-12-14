import type { AudioVisemeMetrics, OculusVisemeWeights } from "../types";
import type { LiveConnectionState } from "../live/gemini-live-client";
import { createSilentVisemes } from "../live/pcm-viseme-analyzer";

export type FaceConversationalMood =
  | "neutral"
  | "friendly"
  | "happy"
  | "curious"
  | "thinking"
  | "surprised";

export interface FaceDriverInput {
  state: LiveConnectionState;
  audio: AudioVisemeMetrics;
  micLevel: number;
  isHappyActive: boolean;
  mood?: FaceConversationalMood;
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
  /** Full 52 ARKit + 15 Oculus Viseme morph weights (0..1) */
  blendshapes: Record<string, number>;
  /** Dedicated 15-channel Oculus Viseme weights */
  visemes: OculusVisemeWeights;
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
  if (!Number.isFinite(v)) return 0;
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

/**
 * Computes a smooth, natural periodic blink weight (0..1) from elapsed time.
 * Produces organic blinks every ~3.6s with occasional natural double-blinks.
 */
export function computeBlinkWeight(timeSec: number): number {
  const cycle = 3.6;
  const cycleIndex = Math.floor(timeSec / cycle);
  // Deterministic pseudo-jitter per cycle so blinks don't feel robotic
  const jitter = (((Math.sin(cycleIndex * 12.9898) * 43758.5453) % 1) + 1) % 1;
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
 * Synthesizes 15 Oculus Visemes from coarse 3-band metrics when full PCM visemes
 * are not provided (fallback compatibility path).
 */
function synthesizeFallbackVisemes(
  amp: number,
  low: number,
  mid: number,
  high: number,
  timeSec: number
): OculusVisemeWeights {
  if (amp < 0.032) return createSilentVisemes();

  const ripple = 0.88 + 0.12 * Math.sin(timeSec * 19.5);
  const open = clamp01((amp * 0.88 + mid * 0.32) * ripple);
  const round = clamp01((low - mid * 0.62) * 2.2) * clamp01(amp * 3.2);
  const wide =
    clamp01((mid * 0.65 + high * 0.9 - low * 0.35) * 1.4) * clamp01(amp * 2.6);
  const sib = clamp01((high - low * 0.5) * 1.8) * clamp01(amp * 2.5);

  return {
    sil: clamp01(1 - amp * 2.5),
    PP: amp < 0.08 ? 0.25 : 0,
    FF: clamp01(sib * 0.45),
    TH: clamp01(sib * 0.3),
    DD: clamp01(wide * 0.25),
    kk: clamp01(open * 0.2),
    CH: clamp01(sib * 0.5),
    SS: clamp01(sib * 0.75),
    nn: clamp01(low * 0.25),
    RR: clamp01(round * 0.35),
    aa: clamp01(open * 0.85 * (1 - round * 0.65)),
    E: clamp01(wide * 0.72),
    I: clamp01(wide * 0.45),
    O: clamp01(round * 0.85),
    U: clamp01(round * 0.55),
  };
}

/**
 * Pure 60fps solver mapping live 24kHz PCM viseme metrics & conversation state
 * into 52 ARKit blendshapes + 15 Oculus Visemes + lifelike head/neck/eye/breathing pose.
 */
export function computeArkitFaceState(input: FaceDriverInput): FaceDriverOutput {
  const {
    state,
    audio,
    micLevel,
    isHappyActive,
    mood = isHappyActive ? "happy" : "neutral",
    timeSec,
    blinkWeight,
  } = input;

  const amp = clamp01(audio.amplitude);
  const low = clamp01(audio.lowEnergy);
  const mid = clamp01(audio.midEnergy);
  const high = clamp01(audio.highEnergy);

  const hasVoice = amp >= 0.032;
  const isSpeaking = state === "speaking" || hasVoice;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";
  const isHappy = isHappyActive || mood === "happy";
  const isCurious = mood === "curious" || mood === "thinking";
  const isSurprised = mood === "surprised";

  // 1. Resolve 15 Oculus Visemes (prefer look-ahead PCM analyzer; fallback to 3-band synthesis)
  const visemes: OculusVisemeWeights = audio.visemes
    ? {
        sil: clamp01(audio.visemes.sil),
        PP: clamp01(audio.visemes.PP),
        FF: clamp01(audio.visemes.FF),
        TH: clamp01(audio.visemes.TH),
        DD: clamp01(audio.visemes.DD),
        kk: clamp01(audio.visemes.kk),
        CH: clamp01(audio.visemes.CH),
        SS: clamp01(audio.visemes.SS),
        nn: clamp01(audio.visemes.nn),
        RR: clamp01(audio.visemes.RR),
        aa: clamp01(audio.visemes.aa),
        E: clamp01(audio.visemes.E),
        I: clamp01(audio.visemes.I),
        O: clamp01(audio.visemes.O),
        U: clamp01(audio.visemes.U),
      }
    : synthesizeFallbackVisemes(amp, low, mid, high, timeSec);

  // Derive ARKit mouth articulation weights from the 15 Oculus Visemes
  const jawOpen = hasVoice
    ? clamp01(
        visemes.aa * 0.72 +
          visemes.O * 0.56 +
          visemes.E * 0.42 +
          visemes.I * 0.25 +
          visemes.DD * 0.28 +
          visemes.kk * 0.3 +
          visemes.RR * 0.34 +
          visemes.U * 0.26 -
          visemes.PP * 0.45
      )
    : 0;

  const mouthRound = hasVoice
    ? clamp01(visemes.O * 0.85 + visemes.U * 0.95 + visemes.RR * 0.42 + visemes.CH * 0.35)
    : 0;

  const wideStretch = hasVoice
    ? clamp01(visemes.E * 0.75 + visemes.I * 0.9 + visemes.SS * 0.55)
    : 0;

  const lipPress = hasVoice ? clamp01(visemes.PP * 0.9) : 0;
  const lipTuckLower = hasVoice ? clamp01(visemes.FF * 0.85 + visemes.TH * 0.4) : 0;

  // 2. Emotional smile, cheeks & brows (Spec Section 5.3: friendly / happy / thinking / surprised)
  let mouthSmile = 0.25;
  let cheekSquint = 0.15;
  let eyeSquint = 0.05;
  let eyeWide = 0;
  let browLift = 0.08;
  let browOuterLift = 0.06;
  let browDown = 0;

  if (isSurprised) {
    mouthSmile = hasVoice ? 0.22 : 0.3;
    cheekSquint = 0.12;
    eyeWide = 0.4;
    browLift = 0.6;
    browOuterLift = 0.5;
  } else if (isHappy) {
    mouthSmile = hasVoice ? 0.46 : 0.65;
    cheekSquint = 0.45;
    eyeSquint = 0.28;
    browLift = 0.2;
    browOuterLift = 0.22;
  } else if (isThinking || mood === "thinking") {
    mouthSmile = 0.1;
    cheekSquint = 0.05;
    browLift = 0.35;
    browOuterLift = 0.18;
    browDown = 0.08;
  } else if (isSpeaking) {
    // Subtle warm smile while teaching, dynamically modulated so vowels remain clear
    mouthSmile = clamp01(0.25 - mouthRound * 0.15 + Math.sin(timeSec * 2.1) * 0.04);
    cheekSquint = 0.15 + amp * 0.14;
    browLift = clamp01(
      (isCurious ? 0.34 : 0.12) + amp * 0.34 + (audio.sibilant ?? high) * 0.12
    );
    browOuterLift = clamp01(browLift * 0.72);
  } else if (isListening) {
    mouthSmile = 0.3 + Math.min(0.16, micLevel * 0.42);
    cheekSquint = 0.18;
    eyeWide = 0.08 + Math.min(0.1, micLevel * 0.25);
    browLift = 0.12 + Math.min(0.18, micLevel * 0.35);
    browOuterLift = clamp01(browLift * 0.72);
  } else if (isCurious) {
    browLift = 0.35;
    browOuterLift = 0.24;
    mouthSmile = 0.24;
  }

  // 3. Natural eye gaze (attentive camera eye contact + micro-saccades + thinking upward glance)
  const saccadeBucket = Math.floor(timeSec * 0.55);
  const sx = Math.sin(saccadeBucket * 19.19) * 0.065;
  const sy = Math.cos(saccadeBucket * 7.73) * 0.035;

  let eyeGazeX = sx + Math.sin(timeSec * 0.45) * 0.025;
  let eyeGazeY = sy + Math.sin(timeSec * 0.35 + 1.1) * 0.02;

  if (isThinking || mood === "thinking") {
    eyeGazeX = -0.22 + Math.sin(timeSec * 1.1) * 0.05;
    eyeGazeY = 0.3 + Math.cos(timeSec * 0.9) * 0.04;
  } else if (isListening) {
    eyeGazeX = Math.sin(timeSec * 0.4) * 0.035;
    eyeGazeY = 0.02;
  }

  const lookUp = clamp01(eyeGazeY);
  const lookDown = clamp01(-eyeGazeY);
  const lookRight = clamp01(eyeGazeX);
  const lookLeft = clamp01(-eyeGazeX);

  // 4. Full 52 ARKit + 15 Oculus Viseme blendshape dictionary
  const blink = clamp01(blinkWeight);
  const blendshapes: Record<string, number> = {
    // Mouth & Jaw (ARKit)
    jawOpen,
    mouthOpen: jawOpen,
    mouthFunnel: clamp01(mouthRound * 0.85 + visemes.CH * 0.35),
    mouthPucker: clamp01(
      visemes.U * 0.85 + visemes.O * 0.45 + (isThinking ? 0.15 : 0)
    ),
    mouthClose: clamp01(hasVoice ? lipPress * 0.8 : 0.04),
    mouthPressLeft: lipPress,
    mouthPressRight: lipPress,
    mouthRollLower: lipTuckLower,
    mouthRollUpper: clamp01(lipPress * 0.45),
    mouthSmile,
    mouthSmileLeft: mouthSmile,
    mouthSmileRight: mouthSmile,
    mouthStretchLeft: clamp01(wideStretch * 0.5),
    mouthStretchRight: clamp01(wideStretch * 0.5),
    mouthUpperUpLeft: clamp01(jawOpen * 0.22 + wideStretch * 0.2 + visemes.FF * 0.25),
    mouthUpperUpRight: clamp01(jawOpen * 0.22 + wideStretch * 0.2 + visemes.FF * 0.25),
    mouthLowerDownLeft: clamp01(jawOpen * 0.44 + visemes.TH * 0.2),
    mouthLowerDownRight: clamp01(jawOpen * 0.44 + visemes.TH * 0.2),
    mouthShrugUpper: clamp01(visemes.FF * 0.22 + visemes.SS * 0.15),
    mouthDimpleLeft: clamp01(mouthSmile * 0.32),
    mouthDimpleRight: clamp01(mouthSmile * 0.32),
    mouthLeft: isThinking ? 0.12 : 0,

    // All 15 Oculus Visemes (for RPM / AvatarSDK / Avaturn / TalkingHead GLBs)
    viseme_sil: visemes.sil,
    viseme_PP: visemes.PP,
    viseme_FF: visemes.FF,
    viseme_TH: visemes.TH,
    viseme_DD: visemes.DD,
    viseme_kk: visemes.kk,
    viseme_CH: visemes.CH,
    viseme_SS: visemes.SS,
    viseme_nn: visemes.nn,
    viseme_RR: visemes.RR,
    viseme_aa: visemes.aa,
    viseme_E: visemes.E,
    viseme_I: visemes.I,
    viseme_O: visemes.O,
    viseme_U: visemes.U,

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
    browOuterUpLeft: clamp01(browOuterLift),
    browOuterUpRight: clamp01(
      browOuterLift * (isThinking || isCurious ? 1.15 : 1.0)
    ),
    browDownLeft: browDown,
    browDownRight: isThinking ? 0 : browDown,
    cheekSquintLeft: cheekSquint,
    cheekSquintRight: cheekSquint,
  };

  // 5. Lifelike skeletal head, neck & breathing motion (calm, natural FaceTime amplitude)
  const breathWave = Math.sin(timeSec * 1.55);
  const breathY = breathWave * 0.0045;
  const spinePitch = breathWave * 0.012;

  let headPitch = Math.sin(timeSec * 0.85) * 0.016;
  let headYaw = Math.sin(timeSec * 0.48) * 0.036;
  let headRoll = Math.sin(timeSec * 0.64 + 0.8) * 0.02;
  let earPerk = 0;

  if (isSpeaking) {
    // Expressive conversational emphasis nods synced to speech amplitude
    headPitch += -amp * 0.065 + Math.sin(timeSec * 3.8) * amp * 0.042;
    headYaw += Math.sin(timeSec * 1.45) * (0.03 + amp * 0.04);
    headRoll += Math.cos(timeSec * 1.2) * (0.022 + amp * 0.032);
    earPerk = 0.25 + amp * 0.5;
  } else if (isListening) {
    // Attentive slight head tilt + encouraging micro-nods when the learner speaks
    const nod =
      micLevel > 0.06
        ? Math.sin(timeSec * 5.8) * Math.min(0.065, micLevel * 0.22)
        : 0;
    headPitch += 0.028 + nod;
    headYaw += -0.03;
    headRoll += -0.05;
    earPerk = 0.55 + Math.min(0.45, micLevel * 1.2);
  } else if (isThinking) {
    headPitch += -0.05;
    headYaw += 0.065;
    headRoll += 0.048;
    earPerk = -0.2;
  }

  if (isSurprised) {
    headPitch -= 0.045;
    earPerk = 0.95;
  } else if (isHappy) {
    headPitch += Math.sin(timeSec * 4.5) * 0.03;
    headRoll += Math.sin(timeSec * 3.2) * 0.04;
    earPerk = 0.85;
  } else if (isCurious) {
    // Spec Section 5.3: ~5 degree thoughtful head tilt (0.087 rad)
    headRoll += 0.087;
    headPitch -= 0.025;
  }

  return {
    blendshapes,
    visemes,
    pose: {
      headPitch,
      headYaw,
      headRoll,
      neckPitch: headPitch * 0.38,
      neckYaw: headYaw * 0.32,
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
