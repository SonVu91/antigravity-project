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

// ============================================================================
// High-Speed Radix-2 512-Point FFT (Precomputed tables, <0.05ms per frame)
// At 24kHz sample rate: 256 bins with 46.875 Hz resolution across 0..12kHz.
// ============================================================================
const FFT_SIZE = 512;
const FFT_HALF = FFT_SIZE >> 1;

const HANN_WINDOW = new Float32Array(FFT_SIZE);
const BIT_REV = new Uint16Array(FFT_SIZE);
const TWIDDLE_COS = new Float32Array(FFT_HALF);
const TWIDDLE_SIN = new Float32Array(FFT_HALF);

(function initFftTables() {
  const bits = 9; // log2(512)
  for (let i = 0; i < FFT_SIZE; i++) {
    HANN_WINDOW[i] = 0.5 * (1 - Math.cos((2 * Math.PI * i) / (FFT_SIZE - 1)));
    let rev = 0;
    let x = i;
    for (let b = 0; b < bits; b++) {
      rev = (rev << 1) | (x & 1);
      x >>= 1;
    }
    BIT_REV[i] = rev;
  }
  for (let i = 0; i < FFT_HALF; i++) {
    const angle = (-2 * Math.PI * i) / FFT_SIZE;
    TWIDDLE_COS[i] = Math.cos(angle);
    TWIDDLE_SIN[i] = Math.sin(angle);
  }
})();

// Reusable module-level scratch buffers for zero-GC 60fps FFT execution
const fftRe = new Float32Array(FFT_SIZE);
const fftIm = new Float32Array(FFT_SIZE);
const fftMag = new Float32Array(FFT_HALF);

/**
 * Computes 256-bin magnitude spectrum on a pre-emphasized, Hann-windowed 512-sample frame.
 */
function computeSpectrum512(preEmphasized: Float32Array): Float32Array {
  const len = preEmphasized.length;
  for (let i = 0; i < FFT_SIZE; i++) {
    const rev = BIT_REV[i];
    const sample = i < len ? preEmphasized[i] * HANN_WINDOW[i] : 0;
    fftRe[rev] = sample;
    fftIm[rev] = 0;
  }

  for (let size = 2; size <= FFT_SIZE; size <<= 1) {
    const halfSize = size >> 1;
    const step = FFT_SIZE / size;
    for (let i = 0; i < FFT_SIZE; i += size) {
      let twiddleIdx = 0;
      for (let j = i; j < i + halfSize; j++) {
        const k = j + halfSize;
        const wr = TWIDDLE_COS[twiddleIdx];
        const wi = TWIDDLE_SIN[twiddleIdx];
        const tr = wr * fftRe[k] - wi * fftIm[k];
        const ti = wr * fftIm[k] + wi * fftRe[k];
        fftRe[k] = fftRe[j] - tr;
        fftIm[k] = fftIm[j] - ti;
        fftRe[j] += tr;
        fftIm[j] += ti;
        twiddleIdx += step;
      }
    }
  }

  const norm = 1 / (FFT_SIZE * 0.5);
  for (let i = 0; i < FFT_HALF; i++) {
    fftMag[i] = Math.hypot(fftRe[i], fftIm[i]) * norm;
  }
  return fftMag;
}

/**
 * Computes RMS energy and spectral peak frequency inside [minHz, maxHz] from FFT bins.
 */
function measureRange(
  mag: Float32Array,
  binHz: number,
  minHz: number,
  maxHz: number
): { energy: number; peakHz: number; peakVal: number } {
  const start = Math.max(1, Math.floor(minHz / binHz));
  const end = Math.min(mag.length - 1, Math.ceil(maxHz / binHz));
  if (end < start) return { energy: 0, peakHz: minHz, peakVal: 0 };

  let sumSq = 0;
  let peakVal = 0;
  let peakBin = start;
  for (let i = start; i <= end; i++) {
    const v = mag[i];
    sumSq += v * v;
    if (v > peakVal) {
      peakVal = v;
      peakBin = i;
    }
  }
  const count = end - start + 1;
  return {
    energy: Math.sqrt(sumSq / count),
    peakHz: peakBin * binHz,
    peakVal,
  };
}

// Voice register scaling (female F1/F2 formants sit ~12% higher, male ~10% lower)
export type VoiceFormantProfile = "neutral" | "female" | "male";

const FORMANT_SCALE: Record<VoiceFormantProfile, number> = {
  neutral: 1.0,
  female: 1.12,
  male: 0.9,
};

export interface PcmWindowAnalysis {
  amplitude: number;
  lowEnergy: number;
  midEnergy: number;
  highEnergy: number;
  plosive: number;
  sibilant: number;
  voicing: number;
  centroidHz: number;
  visemes: OculusVisemeWeights;
}

/**
 * High-resolution 512-point FFT formant + voicing + fricative analyzer for 24kHz English speech.
 * Tuned for Phonics-clear articulation (distinct aa/O/U/E/I/RR vowels & PP/FF/TH/SS/CH consonants)
 * while maintaining natural conversational video-call realism.
 */
export function analyzePcmWindow(
  samples: Float32Array,
  sampleRate: number,
  prevAmplitude = 0,
  voiceProfile: VoiceFormantProfile = "neutral",
  recentPeakAmplitude = 0,
  rmsGain = 4.0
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
      voicing: 0,
      centroidHz: 0,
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

  // Clean silence gate: snaps lips firmly closed on inter-word pauses & breath gaps
  if (amplitude < 0.042) {
    return {
      amplitude: 0,
      lowEnergy: 0,
      midEnergy: 0,
      highEnergy: 0,
      plosive: 0,
      sibilant: 0,
      voicing: 0,
      centroidHz: 0,
      visemes: createSilentVisemes(),
    };
  }

  // Speech pre-emphasis filter (y[n] = x[n] - 0.94 * x[n-1]) flattens glottal tilt (-6dB/oct)
  // so F2/F3 vowels (E, I) and fricatives (SS, CH, FF, TH) stand out crisply.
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

  const zcr = zeroCrossings / n;
  const preZcr = preZeroCrossings / n;

  // 512-point FFT magnitude spectrum (binHz = 46.875 Hz at 24kHz)
  const mag = computeSpectrum512(pre);
  const binHz = sampleRate / FFT_SIZE;
  const scale = FORMANT_SCALE[voiceProfile];

  // 7 contiguous formant & fricative bands calibrated to the speaker's vocal tract
  const subBand = measureRange(mag, binHz, 170 * scale, 430 * scale); // F1 low: U, O, nasal M/N
  const f1HighBand = measureRange(mag, binHz, 450 * scale, 860 * scale); // F1 high: aa, O
  const f2LowBand = measureRange(mag, binHz, 860 * scale, 1460 * scale); // F2 low: aa, O, RR
  const f2MidBand = measureRange(mag, binHz, 1460 * scale, 2180 * scale); // F2 mid: E, DD, kk
  const f2HighBand = measureRange(mag, binHz, 2180 * scale, 2950 * scale); // F2 high: I, E
  const f3Band = measureRange(mag, binHz, 2950 * scale, 4350 * scale); // F3 / CH / SH / FF / TH
  const sibBand = measureRange(mag, binHz, 4350, 8600); // High sibilant SS / Z / FF

  const bSub = subBand.energy;
  const bF1H = f1HighBand.energy;
  const bF2L = f2LowBand.energy;
  const bF2M = f2MidBand.energy;
  const bF2H = f2HighBand.energy;
  const bF3 = f3Band.energy;
  const bSib = sibBand.energy;

  const totalSpec = bSub + bF1H + bF2L + bF2M + bF2H + bF3 + bSib + 1e-6;
  const rSub = bSub / totalSpec;
  const rF1H = bF1H / totalSpec;
  const rF2L = bF2L / totalSpec;
  const rF2M = bF2M / totalSpec;
  const rF2H = bF2H / totalSpec;
  const rF3 = bF3 / totalSpec;
  const rSib = bSib / totalSpec;

  // Spectral centroid & voiced-to-unvoiced ratio across 150Hz..8600Hz
  const minBin = Math.max(1, Math.floor(150 / binHz));
  const maxBin = Math.min(mag.length - 1, Math.ceil(8600 / binHz));
  let weightedFreq = 0;
  let totalMag = 1e-6;
  for (let i = minBin; i <= maxBin; i++) {
    const m = mag[i];
    weightedFreq += m * (i * binHz);
    totalMag += m;
  }
  const centroidHz = weightedFreq / totalMag;

  // Voicing ratio: vowel/sonorant energy (<2900Hz) vs high frication (>2900Hz)
  const voicing = clamp01((rSub + rF1H + rF2L + rF2M + rF2H) * 1.15);

  // Coarse 3-band summaries for fallback/telemetry compatibility
  const lowEnergy = clamp01((rSub + rF1H) * amplitude * 2.2);
  const midEnergy = clamp01((rF2L + rF2M + rF2H) * amplitude * 2.1);
  const highEnergy = clamp01((rF3 + rSib) * amplitude * 2.5);

  // ============================================================================
  // Plosive / Bilabial (PP: P/B/M) detection
  // 1) Utterance-initial burst from silence
  // 2) Mid-sentence vocal dip followed by a crisp burst ("happy", "apple", "super")
  // 3) Low-frequency bilabial nasal murmur ("M" closure)
  // ============================================================================
  const deltaAmp = Math.max(0, amplitude - prevAmplitude);
  const fromSilenceBurst =
    prevAmplitude < 0.065 && deltaAmp > 0.12 ? clamp01(deltaAmp * 2.65) : 0;
  const midSentenceBurst =
    recentPeakAmplitude > 0.2 &&
    prevAmplitude < recentPeakAmplitude * 0.64 &&
    deltaAmp > 0.08
      ? clamp01(deltaAmp * 3.2)
      : 0;
  const nasalBilabialMurmur =
    rSub > 0.36 && rF2H + rF3 + rSib < 0.18 && amplitude > 0.055 && amplitude < 0.34
      ? clamp01((rSub - 0.32) * 2.4)
      : 0;
  const plosive = Math.max(
    fromSilenceBurst,
    midSentenceBurst,
    nasalBilabialMurmur * 0.78
  );

  // Sibilant / fricative detection (centroid + high energy + ZCR)
  const highCentroidFactor = clamp01((centroidHz - 2900) / 2600);
  const sibilant = clamp01(
    (zcr > 0.15 ? (zcr - 0.13) * 2.4 : 0) * 0.42 +
      (rSib * 1.75 + rF3 * 0.72) * (preZcr > 0.24 ? 1.18 : 0.88) +
      highCentroidFactor * 0.32
  );

  // Phonics-clear articulation envelope:
  // Opens clearly on vowels so kids can read mouth shapes while keeping soft transitions natural.
  const voiceGain = clamp01(amplitude * 1.28);
  const wideOpenGate = clamp01((amplitude - 0.12) / 0.32); // responsive phonics openness
  const softSpeechBias = clamp01(1.12 - amplitude * 1.55);

  // F1/F2 peak bonus cues for true vowel triangle separation
  const f1PeakNorm = f1HighBand.peakHz / scale;
  const f2PeakNorm =
    (f2HighBand.peakVal > f2MidBand.peakVal
      ? f2HighBand.peakHz
      : f2MidBand.peakVal > f2LowBand.peakVal
      ? f2MidBand.peakHz
      : f2LowBand.peakHz) / scale;

  const openF1Bonus = f1PeakNorm >= 560 && f1PeakNorm <= 860 && rF1H > 0.18 ? 0.16 : 0;
  const frontF2Bonus = f2PeakNorm >= 1950 && rF2H + rF2M > 0.28 ? 0.18 : 0;
  const backRoundBonus = f2PeakNorm <= 1250 && rSub + rF1H > 0.4 ? 0.16 : 0;

  // --- VOWELS (Phonics-clear F1/F2 vowel triangle) ---
  // "aa" (open jaw: father, cat, apple): strong F1 high + F2 low, voiced
  const scoreAA =
    clamp01((rF1H * 1.6 + rF2L * 1.25 - rSib * 1.2 - rF2H * 0.55 + openF1Bonus) * 1.5) *
    voiceGain *
    voicing *
    (0.4 + 0.6 * wideOpenGate);

  // "O" (rounded open: go, hello, dog): strong sub + F1 high + F2 low, weak F2 high/sib
  const scoreO =
    clamp01(
      (rSub * 1.35 + rF1H * 1.3 + rF2L * 0.55 - rF2M * 0.65 - rF2H * 1.05 - rSib * 1.2 + backRoundBonus) *
        1.55
    ) *
    voiceGain *
    voicing *
    (0.42 + 0.58 * wideOpenGate);

  // "U" (tight puckered: blue, two, moon): dominant F1 sub-low, very weak F2/high
  const scoreU =
    clamp01(
      (rSub * 2.55 - rF2L * 0.45 - rF2M * 0.85 - rF2H * 1.1 - rSib * 1.2 + backRoundBonus * 0.8) *
        1.6
    ) *
    voiceGain *
    voicing;

  // "E" (mid-wide smile: bed, red, hello): strong F2 mid + moderate F1, low sub/sib
  const scoreE =
    clamp01(
      (rF2M * 1.8 + rF1H * 0.55 + rF2H * 0.45 - rSub * 0.55 - rSib * 0.95) * 1.55
    ) *
    voiceGain *
    voicing;

  // "I" (wide tight smile: see, three, happy): strong F2 high + F3, low F1 high
  const scoreI =
    clamp01(
      (rF2H * 1.75 + rF3 * 0.85 + rF2M * 0.45 - rF1H * 0.75 - rSub * 0.5 + frontF2Bonus) * 1.5
    ) *
    voiceGain *
    voicing;

  // "RR" (r-colored: red, car, three): strong F2 low + moderate sub, dipped F3
  const scoreRR =
    clamp01((rF2L * 1.55 + rSub * 0.6 - rF3 * 0.5 - rSib * 0.9) * 1.25) *
    voiceGain *
    voicing;

  // --- CONSONANTS ---
  // "SS" (s, z): concentrated >4.3kHz sibilance + high ZCR + high centroid
  const scoreSS =
    clamp01(
      (rSib * 2.3 +
        (zcr > 0.2 ? (zcr - 0.18) * 2.3 : 0) +
        highCentroidFactor * 0.45 -
        rSub * 0.6) *
        0.95
    ) * voiceGain;

  // "CH" (sh, ch, j): concentrated 2.9-4.3kHz F3 frication > high sibilant
  const scoreCH =
    clamp01((rF3 * 2.25 + rSib * 0.35 - rF1H * 0.7 - rSub * 0.7) * 0.95) *
    voiceGain;

  // "FF" (f, v): broadband soft/medium frication across F3 + Sib
  const broadbandFric = Math.min(rF3, rSib) * 2.4;
  const scoreFF = clamp01(
    (sibilant * 0.72 + broadbandFric * 0.48) * (0.45 + 0.55 * softSpeechBias)
  );

  // "TH" (th): soft dental frication
  const scoreTH = clamp01(
    (rF3 * 0.85 + rSib * 0.65) * 0.68 * (0.4 + 0.6 * softSpeechBias)
  );

  // "PP" (p, b, m): plosive burst or bilabial nasal closure
  const scorePP = clamp01(plosive * 0.98);

  // "DD" / "nn" / "kk": natural tongue-tip / velar transitions
  const scoreDD =
    clamp01(
      (rF2M * 0.8 + rF2H * 0.55 + rF3 * 0.4) *
        (1 - scoreSS * 0.75) *
        (0.42 + 0.58 * softSpeechBias)
    ) * voiceGain;

  const scoreNN =
    clamp01(
      (rSub * 0.95 + rF1H * 0.45) *
        (1 - wideOpenGate * 0.55) *
        (0.5 + 0.5 * softSpeechBias)
    ) * voiceGain;

  const scoreKK =
    clamp01((rF2L * 0.8 + rF2M * 0.5 + rF3 * 0.35) * (0.38 + 0.48 * softSpeechBias)) *
    voiceGain;

  const visemes: OculusVisemeWeights = {
    sil: clamp01(1 - voiceGain * 1.75),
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

  // Winner-sharpening so the dominant phonics viseme reads clearly without muddy blending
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
      visemes[key] = clamp01(visemes[key] * 0.46);
    }
    visemes[maxKey] = clamp01(Math.min(1, maxVal * 1.24));
  }

  return {
    amplitude,
    lowEnergy,
    midEnergy,
    highEnergy,
    plosive,
    sibilant,
    voicing,
    centroidHz,
    visemes,
  };
}

/**
 * Snappy real-time co-articulation tracker for 60fps viseme playback.
 * Uses fast 10ms attack / 28ms release (eliminating stacked smoothing lag) so the
 * downstream SharpVisemeTransitionController owns crisp ghost-free transitions.
 */
export class RealtimeVisemeTracker {
  private current: OculusVisemeWeights = createSilentVisemes();
  private prevAmplitude = 0;
  private recentPeakAmplitude = 0;
  private runningSpeechRms = 0.135; // Adaptive Auto-Gain (AGC) baseline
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

    // Adaptive Auto-Gain (AGC): tracks active speaker RMS so gentle & enthusiastic voices
    // both articulate clearly without under-opening or clipping.
    let sumSq = 0;
    for (let i = 0; i < samples.length; i++) {
      sumSq += samples[i] * samples[i];
    }
    const windowRms = samples.length > 0 ? Math.sqrt(sumSq / samples.length) : 0;
    if (windowRms > 0.016) {
      const agcAlpha = 1 - Math.exp(-dtSec / 1.0);
      this.runningSpeechRms += (windowRms - this.runningSpeechRms) * agcAlpha;
    }
    const clampedRefRms = Math.min(0.22, Math.max(0.072, this.runningSpeechRms));
    const adaptiveGain = 0.56 / clampedRefRms; // ~4.0x at nominal 0.14 RMS

    const raw = analyzePcmWindow(
      samples,
      sampleRate,
      this.prevAmplitude,
      this.voiceProfile,
      this.recentPeakAmplitude,
      adaptiveGain
    );

    // Snappy single-stage envelope (10ms attack / 28ms release) so mouth hits syllables on time
    // and closes cleanly during inter-word silence without lingering.
    const attackAlpha = 1 - Math.exp(-dtSec / 0.01);
    const releaseAlpha = 1 - Math.exp(-dtSec / 0.028);

    const smoothed: OculusVisemeWeights = createSilentVisemes();
    if (raw.amplitude < 0.042 && raw.visemes.sil >= 0.9) {
      // Fast snap toward silence on pauses so mouth never keeps flapping after voice stops
      const silAlpha = 1 - Math.exp(-dtSec / 0.016);
      for (const key of OCULUS_VISEME_KEYS) {
        const prev = this.current[key];
        const target = raw.visemes[key];
        smoothed[key] = clamp01(prev + (target - prev) * silAlpha);
      }
    } else {
      for (const key of OCULUS_VISEME_KEYS) {
        const prev = this.current[key];
        const target = raw.visemes[key];
        const alpha = target >= prev ? attackAlpha : releaseAlpha;
        smoothed[key] = clamp01(prev + (target - prev) * alpha);
      }
    }

    const ampAlpha =
      raw.amplitude >= this.prevAmplitude ? attackAlpha : releaseAlpha;
    const smoothAmp = clamp01(
      this.prevAmplitude + (raw.amplitude - this.prevAmplitude) * ampAlpha
    );

    const peakDecay = Math.exp(-dtSec / 0.13);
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
