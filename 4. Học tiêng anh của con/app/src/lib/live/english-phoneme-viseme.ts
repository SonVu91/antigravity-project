import type { OculusVisemeKey, OculusVisemeWeights } from "../types";
import { createSilentVisemes, OCULUS_VISEME_KEYS } from "./pcm-viseme-analyzer";

const VOWEL_VISEMES = new Set<OculusVisemeKey>(["aa", "E", "I", "O", "U"]);
const CONSONANT_DURATION_MS = 58;
const VOWEL_DURATION_MS = 96;
const MAX_QUEUE_LENGTH = 48;
const STALE_ITEM_MS = 2200;

/**
 * Fast, zero-dependency English text -> Oculus 15-Viseme sequence mapper.
 * Extracts visually distinctive English articulatory targets (PP for P/B/M, FF for F/V/PH,
 * TH for TH, CH for SH/CH/J, SS for S/Z, RR for R, U for OO/W, O for O/OW, etc.)
 * to guide real-time acoustic PCM lip-sync with exact consonant & vowel shapes.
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
      if (rest.startsWith("oa") || rest.startsWith("ow") || rest.startsWith("aw") || rest.startsWith("au")) {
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
 * Hybrid Text + Audio Viseme Queue:
 * - Receives real-time English text deltas from Gemini Live `outputTranscription`
 * - Advances through exact phoneme visemes strictly clocked by live acoustic PCM energy
 * - Blends text-guided phonemes with acoustic PCM weights, and gracefully falls back to
 *   100% acoustic PCM whenever text hasn't arrived yet or has finished draining.
 */
export class HybridVisemeQueue {
  private queue: QueuedViseme[] = [];
  private activeItem: QueuedViseme | null = null;
  private activeElapsedMs = 0;
  private lastUpdateMs = 0;

  reset(): void {
    this.queue = [];
    this.activeItem = null;
    this.activeElapsedMs = 0;
    this.lastUpdateMs = 0;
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

    // Drop stale queued items if audio paused or lagged far behind transcript
    while (
      this.queue.length > 0 &&
      nowMs - this.queue[0].enqueuedAtMs > STALE_ITEM_MS
    ) {
      this.queue.shift();
    }

    // During silence, keep mouth closed and pause phoneme clock
    if (amplitude < 0.045 || acoustic.sil >= 0.65) {
      return acoustic;
    }

    // Advance phoneme clock only while speech audio is active
    if (!this.activeItem && this.queue.length > 0) {
      this.activeItem = this.queue.shift() ?? null;
      this.activeElapsedMs = 0;
    }

    if (this.activeItem) {
      // Slightly accelerate queue playback if many phonemes are buffered ahead
      const catchupRate = this.queue.length > 10 ? 1.32 : this.queue.length > 5 ? 1.12 : 1.0;
      this.activeElapsedMs += dtMs * catchupRate;

      if (this.activeElapsedMs >= this.activeItem.durationMs) {
        this.activeItem = this.queue.shift() ?? null;
        this.activeElapsedMs = 0;
      }
    }

    if (!this.activeItem) {
      return acoustic;
    }

    // Hybrid blend: 58% text-guided exact phoneme + 42% live acoustic PCM
    const targetKey = this.activeItem.key;
    const textWeight = Math.min(1, 0.52 + amplitude * 0.45);
    const out: OculusVisemeWeights = createSilentVisemes();
    out.sil = acoustic.sil;

    for (const key of OCULUS_VISEME_KEYS) {
      if (key === "sil") continue;
      const base = acoustic[key] ?? 0;
      if (key === targetKey) {
        out[key] = Math.min(1, base * 0.42 + textWeight * 0.72);
      } else {
        out[key] = Math.min(1, base * 0.55);
      }
    }

    return out;
  }
}
