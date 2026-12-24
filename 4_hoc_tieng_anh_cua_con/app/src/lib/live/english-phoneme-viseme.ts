import type { OculusVisemeKey, OculusVisemeWeights } from "../types";
import { createSilentVisemes, OCULUS_VISEME_KEYS } from "./pcm-viseme-analyzer";

const VOWEL_VISEMES = new Set<OculusVisemeKey>(["aa", "E", "I", "O", "U"]);
const FRICATIVE_VISEMES = new Set<OculusVisemeKey>(["SS", "CH", "FF", "TH"]);
const CONSONANT_DURATION_MS = 52;
const VOWEL_DURATION_MS = 86;
const MAX_QUEUE_LENGTH = 42;
const STALE_ITEM_MS = 1400;

/**
 * High-frequency & irregular English words for kids' conversations where
 * orthographic rules alone would produce inaccurate mouth shapes.
 */
const IRREGULAR_WORD_VISEMES: Record<string, readonly OculusVisemeKey[]> = {
  the: ["TH", "aa"],
  you: ["I", "U"],
  your: ["I", "O", "RR"],
  youre: ["I", "O", "RR"],
  to: ["DD", "U"],
  too: ["DD", "U"],
  two: ["DD", "U"],
  do: ["DD", "U"],
  who: ["U"],
  what: ["U", "aa", "DD"],
  where: ["U", "E", "RR"],
  when: ["U", "E", "nn"],
  why: ["U", "aa", "I"],
  one: ["U", "aa", "nn"],
  once: ["U", "aa", "nn", "SS"],
  come: ["kk", "aa", "PP"],
  some: ["SS", "aa", "PP"],
  love: ["nn", "aa", "FF"],
  have: ["aa", "FF"],
  give: ["kk", "I", "FF"],
  live: ["nn", "I", "FF"],
  are: ["aa", "RR"],
  were: ["U", "RR"],
  they: ["TH", "E", "I"],
  there: ["TH", "E", "RR"],
  their: ["TH", "E", "RR"],
  said: ["SS", "E", "DD"],
  could: ["kk", "U", "DD"],
  would: ["U", "U", "DD"],
  should: ["CH", "U", "DD"],
  laugh: ["nn", "aa", "FF"],
  enough: ["I", "nn", "aa", "FF"],
  eight: ["E", "I", "DD"],
  eye: ["aa", "I"],
  eyes: ["aa", "I", "SS"],
  people: ["PP", "I", "PP", "nn"],
  water: ["U", "O", "DD", "RR"],
  friend: ["FF", "RR", "E", "nn", "DD"],
  school: ["SS", "kk", "U", "nn"],
  juice: ["CH", "U", "SS"],
  fruit: ["FF", "RR", "U", "DD"],
  shoe: ["CH", "U"],
  shoes: ["CH", "U", "SS"],
  move: ["PP", "U", "FF"],
  yes: ["I", "E", "SS"],
  no: ["nn", "O"],
  good: ["kk", "U", "DD"],
  great: ["kk", "RR", "E", "I", "DD"],
  wow: ["U", "aa", "U"],
  awesome: ["O", "SS", "aa", "PP"],
  please: ["PP", "nn", "I", "SS"],
  thank: ["TH", "aa", "kk"],
  thanks: ["TH", "aa", "kk", "SS"],
  very: ["FF", "E", "RR", "I"],
  beautiful: ["PP", "I", "U", "DD", "I", "FF", "nn"],
  wonderful: ["U", "aa", "nn", "DD", "RR", "FF", "nn"],
};

/**
 * Fast, zero-dependency English text -> Oculus 15-Viseme sequence mapper.
 * Combines a high-frequency irregular phonics dictionary with grapheme-to-viseme rules
 * (PP for P/B/M, FF for F/V/PH, TH for TH, CH for SH/CH/J, SS for S/Z, RR for R,
 * U for OO/W, O for O/OW, silent letters kn/wr/mb/igh, etc.).
 */
export function textToVisemeSequence(text: string): OculusVisemeKey[] {
  const words = text
    .toLowerCase()
    .replace(/[^a-z'\s]/g, " ")
    .split(/\s+/)
    .filter(Boolean);

  const out: OculusVisemeKey[] = [];

  for (const rawWord of words) {
    const word = rawWord.replace(/'/g, "");
    if (!word) continue;

    const irregular = IRREGULAR_WORD_VISEMES[word];
    if (irregular) {
      for (const v of irregular) {
        out.push(v);
      }
      continue;
    }

    let i = 0;
    const len = word.length;
    const wordVisemes: OculusVisemeKey[] = [];

    const push = (v: OculusVisemeKey) => {
      if (wordVisemes[wordVisemes.length - 1] !== v) {
        wordVisemes.push(v);
      }
    };

    while (i < len) {
      const rest = word.slice(i);
      const ch = word[i];
      const next = word[i + 1] ?? "";

      // Skip silent trailing 'e' on multi-letter words (e.g. "five", "make", "smile")
      if (i === len - 1 && ch === "e" && len > 2 && wordVisemes.length > 0) {
        i += 1;
        continue;
      }

      // 3-letter clusters
      if (rest.startsWith("tch") || rest.startsWith("dge")) {
        push("CH");
        i += 3;
        continue;
      }
      if (rest.startsWith("igh")) {
        push("aa");
        push("I");
        i += 3;
        continue;
      }

      // Silent-letter 2-letter clusters
      if (i === 0 && (rest.startsWith("kn") || rest.startsWith("gn"))) {
        push("nn");
        i += 2;
        continue;
      }
      if (i === 0 && rest.startsWith("wr")) {
        push("RR");
        i += 2;
        continue;
      }
      if (i === len - 2 && rest === "mb") {
        push("PP");
        i += 2;
        continue;
      }

      // 2-letter digraphs
      if (rest.startsWith("th")) {
        push("TH");
        i += 2;
        continue;
      }
      if (rest.startsWith("sh") || rest.startsWith("ch")) {
        push("CH");
        i += 2;
        continue;
      }
      if (rest.startsWith("ph")) {
        push("FF");
        i += 2;
        continue;
      }
      if (rest.startsWith("wh") || rest.startsWith("oo") || rest.startsWith("ew")) {
        push("U");
        i += 2;
        continue;
      }
      if (rest.startsWith("qu")) {
        push("kk");
        push("U");
        i += 2;
        continue;
      }
      if (rest.startsWith("ee") || rest.startsWith("ea") || rest.startsWith("ie")) {
        push("I");
        i += 2;
        continue;
      }
      if (
        rest.startsWith("oa") ||
        rest.startsWith("ow") ||
        rest.startsWith("aw") ||
        rest.startsWith("au")
      ) {
        push("O");
        i += 2;
        continue;
      }
      if (rest.startsWith("ou")) {
        push("aa");
        push("U");
        i += 2;
        continue;
      }
      if (rest.startsWith("ai") || rest.startsWith("ay") || rest.startsWith("ey")) {
        push("E");
        push("I");
        i += 2;
        continue;
      }
      if (rest.startsWith("oi") || rest.startsWith("oy")) {
        push("O");
        push("I");
        i += 2;
        continue;
      }
      if (rest.startsWith("ck") || rest.startsWith("ng")) {
        push("kk");
        i += 2;
        continue;
      }
      if (
        rest.startsWith("ar") ||
        rest.startsWith("er") ||
        rest.startsWith("ir") ||
        rest.startsWith("ur") ||
        rest.startsWith("or")
      ) {
        if (rest.startsWith("ar")) push("aa");
        else if (rest.startsWith("or")) push("O");
        push("RR");
        i += 2;
        continue;
      }

      // Single letters
      switch (ch) {
        case "p":
        case "b":
        case "m":
          push("PP");
          break;
        case "f":
        case "v":
          push("FF");
          break;
        case "s":
        case "z":
          push("SS");
          break;
        case "c":
          push(next === "e" || next === "i" || next === "y" ? "SS" : "kk");
          break;
        case "j":
          push("CH");
          break;
        case "t":
        case "d":
          push("DD");
          break;
        case "n":
        case "l":
          push("nn");
          break;
        case "r":
          push("RR");
          break;
        case "k":
        case "g":
        case "q":
        case "x":
          push("kk");
          break;
        case "w":
          push("U");
          break;
        case "a":
          push("aa");
          break;
        case "e":
          push("E");
          break;
        case "i":
        case "y":
          push("I");
          break;
        case "o":
          push("O");
          break;
        case "u":
          push("U");
          break;
        default:
          // 'h' is visually transparent; skip so adjacent vowel leads
          break;
      }

      i += 1;
    }

    for (const v of wordVisemes) {
      out.push(v);
    }
  }

  return out;
}

interface QueuedViseme {
  key: OculusVisemeKey;
  durationMs: number;
  enqueuedAtMs: number;
}

/**
 * Evaluates how acoustically plausible a text-predicted viseme is given the live
 * PCM FFT viseme weights & amplitude onset. Prevents out-of-sync transcripts from
 * ever forcing contradicting mouth shapes (e.g., closing lips on a sustained loud "aa"
 * or opening wide during a pure "ssss" sibilant).
 */
function computeAcousticCompatibility(
  targetKey: OculusVisemeKey,
  acoustic: OculusVisemeWeights,
  amplitude: number,
  ampDelta: number
): number {
  const isFreshOnset = ampDelta > 0.08;
  const vowelEnergy =
    acoustic.aa + acoustic.O + acoustic.U + acoustic.E + acoustic.I;
  const strongSibilant = acoustic.SS >= 0.62 && vowelEnergy < 0.35;
  const loudSustainedVowel =
    amplitude >= 0.52 &&
    !isFreshOnset &&
    acoustic.aa + acoustic.O >= 0.65 &&
    acoustic.PP < 0.15;

  // Never slam lips shut (PP) during a sustained loud open vowel without an onset dip
  if (targetKey === "PP" && loudSustainedVowel) {
    return 0.14;
  }

  // Never force a wide vowel during a pure high-frequency sibilant
  if (VOWEL_VISEMES.has(targetKey) && strongSibilant) {
    return 0.18;
  }

  // Strong boost for visually distinctive consonants (FF, TH, PP, CH, SS, DD, nn)
  // that pure acoustics often confuse, especially on onsets or moderate speech
  if (targetKey === "FF" || targetKey === "TH" || targetKey === "PP") {
    if (isFreshOnset || acoustic[targetKey] >= 0.18 || amplitude < 0.5) {
      return 1.0;
    }
    return 0.55;
  }

  if (FRICATIVE_VISEMES.has(targetKey)) {
    return acoustic.SS + acoustic.CH + acoustic.FF + acoustic.TH >= 0.15 ||
      isFreshOnset
      ? 0.95
      : 0.48;
  }

  // For vowels, gently guide acoustic formants (especially disambiguating O vs U vs aa)
  if (VOWEL_VISEMES.has(targetKey)) {
    const acousticSupport = acoustic[targetKey] ?? 0;
    return acousticSupport >= 0.2 ? 0.85 : 0.52;
  }

  return 0.72;
}

/**
 * Acoustic-Gated, Syllable-Locked Hybrid Viseme Queue:
 * - Receives real-time English text deltas from Gemini Live `outputTranscription`
 * - Locks phoneme progression to real acoustic speech energy & syllable onsets
 * - Applies acoustic consistency gating so text boosts exact phonics shapes (P/B/M, F/V, TH)
 *   without ever overriding contradicting live audio, and falls back smoothly to 100% PCM
 *   whenever transcript arrives late or drains.
 */
export class HybridVisemeQueue {
  private queue: QueuedViseme[] = [];
  private activeItem: QueuedViseme | null = null;
  private activeElapsedMs = 0;
  private lastUpdateMs = 0;
  private prevAmplitude = 0;

  reset(): void {
    this.queue = [];
    this.activeItem = null;
    this.activeElapsedMs = 0;
    this.lastUpdateMs = 0;
    this.prevAmplitude = 0;
  }

  pushTranscriptText(text: string, nowMs = Date.now()): void {
    const seq = textToVisemeSequence(text);
    if (seq.length === 0) return;

    for (const key of seq) {
      this.queue.push({
        key,
        durationMs: VOWEL_VISEMES.has(key)
          ? VOWEL_DURATION_MS
          : CONSONANT_DURATION_MS,
        enqueuedAtMs: nowMs,
      });
    }

    if (this.queue.length > MAX_QUEUE_LENGTH) {
      this.queue.splice(0, this.queue.length - MAX_QUEUE_LENGTH);
    }
  }

  blendWithAcoustic(
    acoustic: OculusVisemeWeights,
    amplitude: number,
    nowMs: number
  ): OculusVisemeWeights {
    const dtMs =
      this.lastUpdateMs > 0
        ? Math.min(60, Math.max(4, nowMs - this.lastUpdateMs))
        : 16;
    this.lastUpdateMs = nowMs;

    const ampDelta = amplitude - this.prevAmplitude;
    this.prevAmplitude = amplitude;

    // Drop stale queued items quickly (1.4s) if transcript lagged behind live audio
    while (
      this.queue.length > 0 &&
      nowMs - this.queue[0].enqueuedAtMs > STALE_ITEM_MS
    ) {
      this.queue.shift();
    }

    // During silence, keep mouth closed and pause phoneme clock
    if (amplitude < 0.042 || acoustic.sil >= 0.65) {
      return acoustic;
    }

    // Pop first queued phoneme when speech starts
    if (!this.activeItem && this.queue.length > 0) {
      this.activeItem = this.queue.shift() ?? null;
      this.activeElapsedMs = 0;
    }

    if (this.activeItem) {
      // Adaptive catch-up rate if transcript buffered ahead
      const catchupRate =
        this.queue.length > 10 ? 1.4 : this.queue.length > 5 ? 1.16 : 1.0;
      this.activeElapsedMs += dtMs * catchupRate;

      // Syllable-onset lock: if a crisp acoustic onset hits after >=45% of the current
      // phoneme has played, advance cleanly so the next phoneme aligns to the new syllable.
      const syllableOnsetAdvance =
        ampDelta > 0.11 &&
        this.activeElapsedMs >= this.activeItem.durationMs * 0.45 &&
        this.queue.length > 0;

      if (
        this.activeElapsedMs >= this.activeItem.durationMs ||
        syllableOnsetAdvance
      ) {
        this.activeItem = this.queue.shift() ?? null;
        this.activeElapsedMs = 0;
      }
    }

    if (!this.activeItem) {
      return acoustic;
    }

    const targetKey = this.activeItem.key;
    const compat = computeAcousticCompatibility(
      targetKey,
      acoustic,
      amplitude,
      ampDelta
    );

    // If transcript is strongly contradicted by live acoustics, fall back cleanly to acoustic PCM
    if (compat < 0.2) {
      return acoustic;
    }

    // Acoustic-gated blend: high compatibility boosts phonics precision; lower compatibility lets PCM lead
    const textBoost = Math.min(1, (0.48 + amplitude * 0.42) * compat);
    const acousticRetention = 1 - textBoost * 0.56;
    const secondaryDamp = 1 - textBoost * 0.42;

    const out: OculusVisemeWeights = createSilentVisemes();
    out.sil = acoustic.sil;

    for (const key of OCULUS_VISEME_KEYS) {
      if (key === "sil") continue;
      const base = acoustic[key] ?? 0;
      if (key === targetKey) {
        out[key] = Math.min(1, base * acousticRetention + textBoost * 0.78);
      } else {
        out[key] = Math.min(1, base * secondaryDamp);
      }
    }

    return out;
  }
}
