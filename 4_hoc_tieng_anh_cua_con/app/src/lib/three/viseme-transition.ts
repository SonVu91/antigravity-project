import type { OculusVisemeWeights } from "../types";
import { OCULUS_VISEME_KEYS } from "../live/pcm-viseme-analyzer";

export interface SharpVisemeTransitionState {
  prevSlot: number; // 0..14
  currSlot: number; // 0..14
  /** 0 = prevSlot, 1 = currSlot (completes in 22ms for zero double-teeth ghosting) */
  blend: number;
  /** Continuous horizontal lip shaping (-1 = rounded/puckered O/U, +1 = stretched E/I/SS) */
  lipStretch: number;
}

const SILENCE_SLOT = 0;
const PP_SLOT = 1;
const FF_SLOT = 2;
const TH_SLOT = 3;
const CH_SLOT = 6;
const SS_SLOT = 7;

// Single-stage Phonics-clear timings (no stacked smoothing lag):
// - 24ms vowel hold prevents single-frame jitter while catching rapid English syllables
// - 14ms priority consonant preemption catches crisp P/B/M, F/V, TH, SH/CH, S/Z shapes
// - 22ms smoothstep micro-dissolve keeps teeth & lips razor-sharp with zero ghosting
const SYLLABLE_HOLD_MS = 24;
const CONSONANT_PREEMPT_HOLD_MS = 14;
const MICRO_DISSOLVE_MS = 22;

/**
 * Selects the single sharpest dominant Oculus Viseme slot (0..14) with:
 * - Instant close to silence (slot 0) when voice stops or barge-in occurs
 * - 24ms syllable hold between vowels to prevent rapid jitter, with fast 14ms preemption
 *   for strong phonics consonants (PP, FF, TH, CH, SS) so words like "happy"/"five"/"three" read crisply
 * - Smoothstep-eased 22ms micro-dissolve for ghost-free 60fps mouth articulation
 * - Continuous horizontal lipStretch (-1..+1) for silky 60fps GPU geometric morphing
 */
export class SharpVisemeTransitionController {
  private prevSlot = SILENCE_SLOT;
  private currSlot = SILENCE_SLOT;
  private switchedAtMs = 0;
  private smoothStretch = 0;
  private lastMs = 0;

  reset(): void {
    this.prevSlot = SILENCE_SLOT;
    this.currSlot = SILENCE_SLOT;
    this.switchedAtMs = 0;
    this.smoothStretch = 0;
    this.lastMs = 0;
  }

  update(
    visemes: OculusVisemeWeights,
    amplitude: number,
    nowMs: number
  ): SharpVisemeTransitionState {
    const dtSec =
      this.lastMs > 0
        ? Math.min(0.05, Math.max(0.004, (nowMs - this.lastMs) / 1000))
        : 0.016;
    this.lastMs = nowMs;

    const isSilent = amplitude < 0.042 || visemes.sil >= 0.65;

    let candidateSlot = SILENCE_SLOT;
    let candidateScore = 0;
    if (!isSilent) {
      let bestSlot = 10; // default 'aa'
      let bestScore = -1;
      for (let i = 1; i < OCULUS_VISEME_KEYS.length; i++) {
        const w = visemes[OCULUS_VISEME_KEYS[i]] ?? 0;
        if (w > bestScore) {
          bestScore = w;
          bestSlot = i;
        }
      }
      if (bestScore > 0.04) {
        candidateSlot = bestSlot;
        candidateScore = bestScore;
      }
    }

    const elapsedSinceSwitch = nowMs - this.switchedAtMs;

    if (candidateSlot !== this.currSlot) {
      const isPriorityConsonant =
        (candidateSlot === PP_SLOT && candidateScore >= 0.48) ||
        ((candidateSlot === FF_SLOT ||
          candidateSlot === TH_SLOT ||
          candidateSlot === CH_SLOT ||
          candidateSlot === SS_SLOT) &&
          candidateScore >= 0.56);

      // Silence always snaps immediately (barge-in / pause); strong phonics consonants
      // can preempt after 14ms so bilabial/dental/fricative shapes are never swallowed.
      const allowSwitch =
        candidateSlot === SILENCE_SLOT ||
        this.currSlot === SILENCE_SLOT ||
        (isPriorityConsonant && elapsedSinceSwitch >= CONSONANT_PREEMPT_HOLD_MS) ||
        elapsedSinceSwitch >= SYLLABLE_HOLD_MS;

      if (allowSwitch) {
        this.prevSlot = this.currSlot;
        this.currSlot = candidateSlot;
        this.switchedAtMs = nowMs;
      }
    }

    const dissolveElapsed = Math.max(0, nowMs - this.switchedAtMs);
    const linearT =
      this.prevSlot === this.currSlot
        ? 1
        : Math.min(1, dissolveElapsed / MICRO_DISSOLVE_MS);
    // Smoothstep S-curve easing for crisp, ghost-free 60fps mouth articulation
    const blend = linearT * linearT * (3 - 2 * linearT);

    // Continuous 60fps horizontal lip stretch (-1 = rounded O/U/RR, +1 = wide E/I/SS)
    const wideDrive = visemes.E * 0.78 + visemes.I * 1.0 + visemes.SS * 0.7;
    const roundDrive =
      visemes.O * 0.85 + visemes.U * 1.05 + visemes.RR * 0.58 + visemes.CH * 0.45;
    const targetStretch = isSilent
      ? 0
      : Math.max(-1, Math.min(1, (wideDrive - roundDrive) * 1.25));
    const stretchAlpha = 1 - Math.exp(-dtSec * 28);
    this.smoothStretch += (targetStretch - this.smoothStretch) * stretchAlpha;

    return {
      prevSlot: this.prevSlot,
      currSlot: this.currSlot,
      blend,
      lipStretch: this.smoothStretch,
    };
  }
}
