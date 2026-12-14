import type {
  AudioVisemeMetrics,
  OculusVisemeKey,
  OculusVisemeWeights,
} from "../types";

export const OCULUS_VISEME_KEYS: readonly OculusVisemeKey[] = [
  "sil",
  "PP",
  "FF",
  "TH",
  "DD",
  "kk",
  "CH",
  "SS",
  "nn",
  "RR",
  "aa",
  "E",
  "I",
  "O",
  "U",
] as const;

export function createSilentVisemes(): OculusVisemeWeights {
  return {
    sil: 1,
    PP: 0,
    FF: 0,
    TH: 0,
    DD: 0,
    kk: 0,
    CH: 0,
    SS: 0,
    nn: 0,
    RR: 0,
    aa: 0,
    E: 0,
    I: 0,
    O: 0,
    U: 0,
  };
}

function clamp01(v: number): number {
  if (!Number.isFinite(v)) return 0;
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

/**
 * Computes narrowband spectral energy around a center frequency using Goertzel's algorithm
 * on a Hann-windowed PCM slice. Fast enough for 60fps on mobile/tablet browsers (~512 samples).
 */
function goertzelBandMagnitude(
  samples: Float32Array,
  sampleRate: number,
  targetHz: number
): number {
  const n = samples.length;
  if (n === 0 || targetHz <= 0 || targetHz >= sampleRate * 0.5) return 0;

  const k = Math.round((n * targetHz) / sampleRate);
  const omega = (2 * Math.PI * k) / n;
  const coeff = 2 * Math.cos(omega);

  let s0 = 0;
  let s1 = 0;
  let s2 = 0;

  for (let i = 0; i < n; i++) {
    // Hann window reduces spectral leakage across formant bands
    const w = 0.5 * (1 - Math.cos((2 * Math.PI * i) / (n - 1)));
    s0 = samples[i] * w + coeff * s1 - s2;
    s2 = s1;
    s1 = s0;
  }

  const power = Math.max(0, s1 * s1 + s2 * s2 - coeff * s1 * s2);
  return Math.sqrt(power) / (n * 0.5);
}

/**
 * Averages Goertzel magnitudes across representative frequencies in an acoustic formant band.
 */
function measureBand(
  samples: Float32Array,
  sampleRate: number,
  freqs: readonly number[]
): number {
  let sum = 0;
  for (let i = 0; i < freqs.length; i++) {
    sum += goertzelBandMagnitude(samples, sampleRate, freqs[i]);
  }
  return sum / freqs.length;
}

// 6 acoustic formant/consonant bands tailored for 24kHz English speech,
// calibrated per voice register (female voices have ~14% higher F1/F2 formants than male voices)
export type VoiceFormantProfile = "neutral" | "female" | "male";

interface FormantBands {
  subLow: readonly number[];
  lowMid: readonly number[];
  midLow: readonly number[];
  midHigh: readonly number[];
  upperMid: readonly number[];
  highSib: readonly number[];
}

const FORMANT_BANDS: Record<VoiceFormantProfile, FormantBands> = {
  neutral: {
    subLow: [220, 320, 420], // F1 low (U, O, nasal nn/m)
    lowMid: [520, 650, 780], // F1 high (aa, O)
    midLow: [950, 1180, 1400], // F2 low-mid (aa, RR, O)
    midHigh: [1700, 2050, 2400], // F2 high (E, I, DD)
    upperMid: [2800, 3300, 3850], // F3 / CH / FF / TH
    highSib: [4500, 5600, 6800], // Sibilant SS / F / TH
  },
  female: {
    subLow: [250, 360, 470],
    lowMid: [600, 740, 890],
    midLow: [1080, 1340, 1600],
    midHigh: [1950, 2320, 2720],
    upperMid: [3050, 3600, 4200],
    highSib: [4800, 5900, 7200],
  },
  male: {
    subLow: [190, 285, 380],
    lowMid: [470, 590, 720],
    midLow: [880, 1080, 1280],
    midHigh: [1580, 1900, 2240],
    upperMid: [2600, 3100, 3650],
    highSib: [4200, 5300, 6500],
  },
};

export interface PcmWindowAnalysis {
  amplitude: number;
  lowEnergy: number;
  midEnergy: number;
  highEnergy: number;
  plosive: number;
  sibilant: number;
  visemes: OculusVisemeWeights;
}

/**
 * Analyzes a single PCM float32 window (typically 512 samples at 24kHz = ~21.3ms)
 * into 15 Oculus Viseme weights + coarse energy bands.
 */
export function analyzePcmWindow(
  samples: Float32Array,
  sampleRate: number,
  prevAmplitude = 0,
  voiceProfile: VoiceFormantProfile = "neutral",
  recentPeakAmplitude = 0,
  rmsGain = 3.9
): PcmWindowAnalysis {
  const n = samples.length;
  if (n === 0) {
    return {
      amplitude: 0,
      lowEnergy: 0,
      midEnergy: 0,
      highEnergy: 0,
      plosive: 0,
      sibilant: 0,
      visemes: createSilentVisemes(),
    };
  }

  let sumSq = 0;
  let zeroCrossings = 0;
  let prev = samples[0];
  for (let i = 0; i < n; i++) {
    const s = samples[i];
    sumSq += s * s;
    if ((s >= 0 && prev < 0) || (s < 0 && prev >= 0)) {
      zeroCrossings++;
    }
    prev = s;
  }

  const rms = Math.sqrt(sumSq / n);
  const amplitude = clamp01(rms * rmsGain);

  // Silence gate calibrated so brief natural inter-word pauses cleanly close the mouth
  if (amplitude < 0.045) {
    return {
      amplitude: 0,
      lowEnergy: 0,
      midEnergy: 0,
      highEnergy: 0,
      plosive: 0,
      sibilant: 0,
      visemes: createSilentVisemes(),
    };
  }

  // Standard speech pre-emphasis filter (y[n] = x[n] - 0.94 * x[n-1])
  // Flattens the natural -6dB/oct glottal spectral tilt of human voices so F2/F3 vowels (E, I)
  // and fricatives (SS, FF, CH) are detected accurately instead of being drowned out by F0/F1.
  const pre = new Float32Array(n);
  pre[0] = samples[0];
  let preZeroCrossings = 0;
  for (let i = 1; i < n; i++) {
    const val = samples[i] - 0.94 * samples[i - 1];
    pre[i] = val;
    if ((val >= 0 && pre[i - 1] < 0) || (val < 0 && pre[i - 1] >= 0)) {
      preZeroCrossings++;
    }
  }

  // Zero-crossing rate on raw & pre-emphasized signal
  const zcr = zeroCrossings / n;
  const preZcr = preZeroCrossings / n;

  // Measure 6 formant/fricative bands on pre-emphasized speech
  const bands = FORMANT_BANDS[voiceProfile];
  const bSub = measureBand(pre, sampleRate, bands.subLow);
  const bLow = measureBand(pre, sampleRate, bands.lowMid);
  const bMidL = measureBand(pre, sampleRate, bands.midLow);
  const bMidH = measureBand(pre, sampleRate, bands.midHigh);
  const bUp = measureBand(pre, sampleRate, bands.upperMid);
  const bHigh = measureBand(pre, sampleRate, bands.highSib);

  const totalSpec = bSub + bLow + bMidL + bMidH + bUp + bHigh + 1e-6;
  const rSub = bSub / totalSpec;
  const rLow = bLow / totalSpec;
  const rMidL = bMidL / totalSpec;
  const rMidH = bMidH / totalSpec;
  const rUp = bUp / totalSpec;
  const rHigh = bHigh / totalSpec;

  const lowEnergy = clamp01((rSub + rLow) * amplitude * 2.1);
  const midEnergy = clamp01((rMidL + rMidH) * amplitude * 2.1);
  const highEnergy = clamp01((rUp + rHigh) * amplitude * 2.4);

  // Plosive / bilabial onset (P/B/M):
  // 1) Utterance-initial jump from silence, OR
  // 2) Mid-sentence vocal dip followed by a crisp burst (e.g. "happy", "apple", "super"), OR
  // 3) Soft low-frequency bilabial nasal murmur ("M" closure)
  const deltaAmp = Math.max(0, amplitude - prevAmplitude);
  const fromSilenceBurst =
    prevAmplitude < 0.065 && deltaAmp > 0.13 ? clamp01(deltaAmp * 2.5) : 0;
  const midSentenceBurst =
    recentPeakAmplitude > 0.22 &&
    prevAmplitude < recentPeakAmplitude * 0.62 &&
    deltaAmp > 0.085
      ? clamp01(deltaAmp * 3.1)
      : 0;
  const nasalBilabialMurmur =
    rSub > 0.42 && rMidH + rHigh < 0.16 && amplitude > 0.06 && amplitude < 0.34
      ? clamp01((rSub - 0.36) * 2.2)
      : 0;
  const plosive = Math.max(
    fromSilenceBurst,
    midSentenceBurst,
    nasalBilabialMurmur * 0.72
  );

  // Sibilant / fricative detection (high ZCR + high spectral energy)
  const sibilant = clamp01(
    (zcr > 0.16 ? (zcr - 0.14) * 2.5 : 0) * 0.5 +
      (rHigh * 1.65 + rUp * 0.75) * (preZcr > 0.25 ? 1.15 : 0.85)
  );

  // Conversational FaceTime openness gating:
  // Soft syllables favor relaxed/narrow shapes (nn, DD, E, FF, SS) while wide-open vowels (aa, O)
  // open naturally on stronger stressed vocal peaks instead of flapping open on quiet transitions.
  const voiceGain = clamp01(amplitude * 1.2);
  const wideOpenGate = clamp01((amplitude - 0.16) / 0.34); // 0 on soft speech -> 1 on stressed peaks
  const softSpeechBias = clamp01(1.15 - amplitude * 1.65);

  // Vowels
  // "aa" (open jaw): strong F1 (bLow) + F2 mid-low (bMidL), gated by stress loudness
  const scoreAA =
    clamp01((rLow * 1.45 + rMidL * 1.2 - rHigh * 1.15) * 1.55) *
    voiceGain *
    (0.32 + 0.68 * wideOpenGate);
  // "O" (rounded open): strong sub+low F1, weaker high F2, gated by loudness
  const scoreO =
    clamp01((rSub * 1.35 + rLow * 1.25 - rMidH * 0.9 - rHigh * 1.1) * 1.65) *
    voiceGain *
    (0.35 + 0.65 * wideOpenGate);
  // "U" (tight rounded): dominant very low F1 (rSub), very low F2/high
  const scoreU =
    clamp01((rSub * 2.35 - rMidL * 0.55 - rMidH * 0.95 - rHigh * 1.1) * 1.65) *
    voiceGain;
  // "E" (mid-wide conversational vowel): balanced F1/F2, great natural everyday mouth shape
  const scoreE =
    clamp01((rMidH * 1.45 + rMidL * 0.75 - rSub * 0.45 - rHigh * 0.85) * 1.65) *
    voiceGain;
  // "I" (tight smile): strong F2 mid-high + F3 upper-mid, low F1
  const scoreI =
    clamp01((rMidH * 1.25 + rUp * 1.15 - rLow * 0.75) * 1.55) * voiceGain;
  // "RR" (r-colored): mid-low F2 + subtle rounding
  const scoreRR =
    clamp01((rMidL * 1.4 + rSub * 0.55 - rHigh * 0.85) * 1.2) * voiceGain;

  // Consonants
  // "SS" (s, z): high ZCR + concentrated 4.5-7kHz
  const scoreSS =
    clamp01((rHigh * 2.1 + (zcr > 0.22 ? (zcr - 0.2) * 2.2 : 0)) * 0.95) *
    voiceGain;
  // "CH" (sh, ch, j): upper-mid 2.8-4kHz + moderate-high ZCR
  const scoreCH =
    clamp01((rUp * 2.0 + rHigh * 0.5 - rLow * 0.75) * 0.95) * voiceGain;
  // "FF" (f, v): broad upper-mid/high frication at softer amplitude
  const scoreFF = clamp01(sibilant * 0.9 * (0.45 + 0.55 * softSpeechBias));
  // "TH" (th): soft mid-high frication
  const scoreTH = clamp01(
    (rUp * 0.9 + rHigh * 0.65) * 0.65 * (0.4 + 0.6 * softSpeechBias)
  );
  // "PP" (p, b, m): plosive onset burst or mid-sentence bilabial closure
  const scorePP = clamp01(plosive * 0.96);
  // "DD" / "nn" / "kk": natural relaxed conversational shapes during softer speech & transitions
  const scoreDD =
    clamp01((rMidH * 0.85 + rUp * 0.55) * (1 - scoreSS * 0.7) * (0.45 + 0.55 * softSpeechBias)) *
    voiceGain;
  const scoreNN =
    clamp01((rSub * 0.95 + rLow * 0.55) * (1 - wideOpenGate * 0.55) * (0.55 + 0.55 * softSpeechBias)) *
    voiceGain;
  const scoreKK =
    clamp01((rMidL * 0.85 + rUp * 0.45) * (0.4 + 0.45 * softSpeechBias)) *
    voiceGain;

  const visemes: OculusVisemeWeights = {
    sil: clamp01(1 - voiceGain * 1.6),
    PP: clamp01(scorePP),
    FF: clamp01(scoreFF),
    TH: clamp01(scoreTH),
    DD: clamp01(scoreDD),
    kk: clamp01(scoreKK),
    CH: clamp01(scoreCH),
    SS: clamp01(scoreSS),
    nn: clamp01(scoreNN),
    RR: clamp01(scoreRR),
    aa: clamp01(scoreAA),
    E: clamp01(scoreE),
    I: clamp01(scoreI),
    O: clamp01(scoreO),
    U: clamp01(scoreU),
  };

  // Winner-sharpening so the dominant phoneme reads clearly on the 3D mouth without muddy blending
  let maxKey: OculusVisemeKey = "aa";
  let maxVal = 0;
  for (const key of OCULUS_VISEME_KEYS) {
    if (key === "sil") continue;
    if (visemes[key] > maxVal) {
      maxVal = visemes[key];
      maxKey = key;
    }
  }
  if (maxVal > 0.05) {
    for (const key of OCULUS_VISEME_KEYS) {
      if (key === "sil" || key === maxKey) continue;
      // Attenuate secondary visemes for crisper articulation
      visemes[key] = clamp01(visemes[key] * 0.52);
    }
    visemes[maxKey] = clamp01(Math.min(1, maxVal * 1.18));
  }

  return {
    amplitude,
    lowEnergy,
    midEnergy,
    highEnergy,
    plosive,
    sibilant,
    visemes,
  };
}

/**
 * Stateful real-time co-articulation smoother for 60fps viseme playback.
 * Fast attack (~18ms) catches syllables cleanly; crisp release (~52ms) prevents lag;
 * tracks short-term peak envelope so mid-sentence P/B/M closures trigger naturally;
 * reset() snaps cleanly to silence on user barge-in interruption.
 */
export class RealtimeVisemeTracker {
  private current: OculusVisemeWeights = createSilentVisemes();
  private prevAmplitude = 0;
  private recentPeakAmplitude = 0;
  private runningSpeechRms = 0.135; // Adaptive Auto-Gain (AGC) baseline speech RMS
  private lastTimestampMs = 0;
  private voiceProfile: VoiceFormantProfile;

  constructor(voiceProfile: VoiceFormantProfile = "neutral") {
    this.voiceProfile = voiceProfile;
  }

  setVoiceProfile(profile: VoiceFormantProfile): void {
    this.voiceProfile = profile;
  }

  reset(): void {
    this.current = createSilentVisemes();
    this.prevAmplitude = 0;
    this.recentPeakAmplitude = 0;
    this.runningSpeechRms = 0.135;
    this.lastTimestampMs = 0;
  }

  updateFromPcm(
    samples: Float32Array,
    sampleRate: number,
    nowMs: number
  ): AudioVisemeMetrics {
    const dtSec =
      this.lastTimestampMs > 0
        ? Math.min(0.1, Math.max(0.004, (nowMs - this.lastTimestampMs) / 1000))
        : 0.016;
    this.lastTimestampMs = nowMs;

    // Adaptive Auto-Gain (AGC): gently tracks active speaker RMS so quiet storytelling
    // and enthusiastic speech both articulate cleanly without under-opening or clipping.
    let sumSq = 0;
    for (let i = 0; i < samples.length; i++) {
      sumSq += samples[i] * samples[i];
    }
    const windowRms = samples.length > 0 ? Math.sqrt(sumSq / samples.length) : 0;
    if (windowRms > 0.016) {
      const agcAlpha = 1 - Math.exp(-dtSec / 1.1);
      this.runningSpeechRms += (windowRms - this.runningSpeechRms) * agcAlpha;
    }
    const clampedRefRms = Math.min(0.22, Math.max(0.075, this.runningSpeechRms));
    const adaptiveGain = 0.54 / clampedRefRms; // ~3.9x at nominal 0.138 RMS

    const raw = analyzePcmWindow(
      samples,
      sampleRate,
      this.prevAmplitude,
      this.voiceProfile,
      this.recentPeakAmplitude,
      adaptiveGain
    );

    const attackAlpha = 1 - Math.exp(-dtSec / 0.018); // ~18ms crisp attack
    const releaseAlpha = 1 - Math.exp(-dtSec / 0.052); // ~52ms clean release

    const smoothed: OculusVisemeWeights = createSilentVisemes();
    for (const key of OCULUS_VISEME_KEYS) {
      const prev = this.current[key];
      const target = raw.visemes[key];
      const alpha = target >= prev ? attackAlpha : releaseAlpha;
      smoothed[key] = clamp01(prev + (target - prev) * alpha);
    }

    const ampAlpha = raw.amplitude >= this.prevAmplitude ? attackAlpha : releaseAlpha;
    const smoothAmp = clamp01(
      this.prevAmplitude + (raw.amplitude - this.prevAmplitude) * ampAlpha
    );

    const peakDecay = Math.exp(-dtSec / 0.14);
    this.recentPeakAmplitude = Math.max(
      smoothAmp,
      this.recentPeakAmplitude * peakDecay
    );

    this.current = smoothed;
    this.prevAmplitude = smoothAmp;

    return {
      amplitude: smoothAmp,
      lowEnergy: raw.lowEnergy,
      midEnergy: raw.midEnergy,
      highEnergy: raw.highEnergy,
      plosive: raw.plosive,
      sibilant: raw.sibilant,
      visemes: smoothed,
    };
  }
}
