import { describe, expect, it } from "vitest";
import { SharpVisemeTransitionController } from "./viseme-transition";
import { createSilentVisemes } from "../live/pcm-viseme-analyzer";

describe("SharpVisemeTransitionController", () => {
  it("snaps to silence immediately without syllable hold delay", () => {
    const ctrl = new SharpVisemeTransitionController();
    const openAA = { ...createSilentVisemes(), sil: 0, aa: 0.9 };
    const s1 = ctrl.update(openAA, 0.7, 100);
    expect(s1.currSlot).toBe(10); // aa

    // Immediately drop to silence 10ms later (barge-in)
    const s2 = ctrl.update(createSilentVisemes(), 0, 110);
    expect(s2.currSlot).toBe(0); // sil
    const s3 = ctrl.update(createSilentVisemes(), 0, 150);
    expect(s3.blend).toBe(1);
  });

  it("holds active vowel viseme for 38ms to prevent jitter, then smoothstep-dissolves in 36ms", () => {
    const ctrl = new SharpVisemeTransitionController();
    const openAA = { ...createSilentVisemes(), sil: 0, aa: 0.9 };
    const roundO = { ...createSilentVisemes(), sil: 0, O: 0.9 };

    ctrl.update(openAA, 0.7, 100);
    // 25ms later: still inside 38ms vowel hold -> keeps aa
    const duringHold = ctrl.update(roundO, 0.7, 125);
    expect(duringHold.currSlot).toBe(10);

    // 42ms later: hold elapsed -> switches to O (slot 13)
    const onSwitch = ctrl.update(roundO, 0.7, 142);
    expect(onSwitch.prevSlot).toBe(10);
    expect(onSwitch.currSlot).toBe(13);
    expect(onSwitch.blend).toBe(0);

    // 18ms after switch (halfway): smoothstep at 0.5 is 0.5
    const midDissolve = ctrl.update(roundO, 0.7, 160);
    expect(midDissolve.blend).toBeGreaterThan(0.45);
    expect(midDissolve.blend).toBeLessThan(0.55);

    // 38ms after switch: dissolve completed (100% sharp single viseme)
    const afterDissolve = ctrl.update(roundO, 0.7, 180);
    expect(afterDissolve.currSlot).toBe(13);
    expect(afterDissolve.blend).toBe(1);
    expect(afterDissolve.lipStretch).toBeLessThan(0); // rounded O narrows horizontally
  });

  it("allows strong bilabial PP consonant to preempt vowel hold after 18ms", () => {
    const ctrl = new SharpVisemeTransitionController();
    const openAA = { ...createSilentVisemes(), sil: 0, aa: 0.9 };
    const strongPP = { ...createSilentVisemes(), sil: 0, PP: 0.85 };

    ctrl.update(openAA, 0.7, 100);
    // 22ms later: strong PP preempts the 38ms vowel hold
    const onPreempt = ctrl.update(strongPP, 0.65, 122);
    expect(onPreempt.prevSlot).toBe(10);
    expect(onPreempt.currSlot).toBe(1); // PP
  });

  it("produces positive lipStretch for wide E/I visemes", () => {
    const ctrl = new SharpVisemeTransitionController();
    const wideI = { ...createSilentVisemes(), sil: 0, I: 0.95 };
    ctrl.update(wideI, 0.65, 100);
    const s = ctrl.update(wideI, 0.65, 160);
    expect(s.lipStretch).toBeGreaterThan(0.3);
  });
});
