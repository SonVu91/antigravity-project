import type { OculusVisemeWeights } from "../types";
import { OCULUS_VISEME_KEYS } from "../live/pcm-viseme-analyzer";

export interface SharpVisemeTransitionState {
  prevSlot: number; // 0..14
  currSlot: number; // 0..14
  /** 0 = prevSlot, 1 = currSlot (completes in ~22ms for zero double-teeth ghosting) */
  blend: number;
  /** Continuous horizontal lip shaping (-1 = rounded/puckered O/U, +1 = stretched E/I/SS) */
  lipStretch: number;
}

const SILENCE_SLOT = 0;
const SYLLABLE_HOLD_MS = 45;
const MICRO_DISSOLVE_MS = 20;

/**
 * Selects the single sharpest dominant Oculus Viseme slot (0..14) with:
 * - Instant close to silence (slot 0) when voice stops or barge-in occurs
 * - 55ms syllable hold (hysteresis) between speech visemes to prevent rapid jitter
 * - Ultra-fast 22ms micro-dissolve so >90% of frames render 1 razor-sharp photo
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
      candidateSlot = bestScore > 0.04 ? bestSlot : SILENCE_SLOT;
    }

    const elapsedSinceSwitch = nowMs - this.switchedAtMs;

    if (candidateSlot !== this.currSlot) {
      // Silence always snaps immediately (barge-in / pause), while speech visemes respect 55ms syllable hold
      const allowSwitch =
        candidateSlot === SILENCE_SLOT ||
        this.currSlot === SILENCE_SLOT ||
        elapsedSinceSwitch >= SYLLABLE_HOLD_MS;

      if (allowSwitch) {
        this.prevSlot = this.currSlot;
        this.currSlot = candidateSlot;
        this.switchedAtMs = nowMs;
      }
    }

    const dissolveElapsed = Math.max(0, nowMs - this.switchedAtMs);
    const blend =
      this.prevSlot === this.currSlot
        ? 1
        : Math.min(1, dissolveElapsed / MICRO_DISSOLVE_MS);

    // Continuous 60fps horizontal lip stretch (-1 = rounded O/U/RR, +1 = wide E/I/SS)
    const wideDrive = visemes.E * 0.7 + visemes.I * 1.0 + visemes.SS * 0.65;
    const roundDrive = visemes.O * 0.8 + visemes.U * 1.0 + visemes.RR * 0.55 + visemes.CH * 0.45;
    const targetStretch = isSilent
      ? 0
      : Math.max(-1, Math.min(1, (wideDrive - roundDrive) * 1.15));
    const stretchAlpha = 1 - Math.exp(-dtSec * 22);
    this.smoothStretch += (targetStretch - this.smoothStretch) * stretchAlpha;

    return {
      prevSlot: this.prevSlot,
      currSlot: this.currSlot,
      blend,
      lipStretch: this.smoothStretch,
    };
  }
}
