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
    const s3 = ctrl.update(createSilentVisemes(), 0, 140);
    expect(s3.blend).toBe(1);
  });

  it("holds active vowel viseme for 24ms to prevent jitter, then smoothstep-dissolves in 22ms", () => {
    const ctrl = new SharpVisemeTransitionController();
    const openAA = { ...createSilentVisemes(), sil: 0, aa: 0.9 };
    const roundO = { ...createSilentVisemes(), sil: 0, O: 0.9 };

    ctrl.update(openAA, 0.7, 100);
    // 16ms later: still inside 24ms vowel hold -> keeps aa
    const duringHold = ctrl.update(roundO, 0.7, 116);
    expect(duringHold.currSlot).toBe(10);

    // 26ms later: hold elapsed -> switches to O (slot 13)
    const onSwitch = ctrl.update(roundO, 0.7, 126);
    expect(onSwitch.prevSlot).toBe(10);
    expect(onSwitch.currSlot).toBe(13);
    expect(onSwitch.blend).toBe(0);

    // 11ms after switch (halfway of 22ms dissolve): smoothstep at 0.5 is 0.5
    const midDissolve = ctrl.update(roundO, 0.7, 137);
    expect(midDissolve.blend).toBeGreaterThan(0.45);
    expect(midDissolve.blend).toBeLessThan(0.55);

    // 24ms after switch: dissolve completed (100% sharp single viseme)
    const afterDissolve = ctrl.update(roundO, 0.7, 150);
    expect(afterDissolve.currSlot).toBe(13);
    expect(afterDissolve.blend).toBe(1);
    expect(afterDissolve.lipStretch).toBeLessThan(0); // rounded O narrows horizontally
  });

  it("allows strong phonics consonants (PP, TH, FF, CH, SS) to preempt vowel hold after 14ms", () => {
    const ctrl = new SharpVisemeTransitionController();
    const openAA = { ...createSilentVisemes(), sil: 0, aa: 0.9 };
    const strongPP = { ...createSilentVisemes(), sil: 0, PP: 0.85 };
    const strongTH = { ...createSilentVisemes(), sil: 0, TH: 0.8 };

    ctrl.update(openAA, 0.7, 100);
    // 16ms later: strong PP preempts the 24ms vowel hold
    const onPreemptPP = ctrl.update(strongPP, 0.65, 116);
    expect(onPreemptPP.prevSlot).toBe(10);
    expect(onPreemptPP.currSlot).toBe(1); // PP

    // 16ms later: strong TH preempts cleanly as well
    const onPreemptTH = ctrl.update(strongTH, 0.55, 132);
    expect(onPreemptTH.currSlot).toBe(3); // TH
  });

  it("produces positive lipStretch for wide E/I visemes", () => {
    const ctrl = new SharpVisemeTransitionController();
    const wideI = { ...createSilentVisemes(), sil: 0, I: 0.95 };
    ctrl.update(wideI, 0.65, 100);
    const s = ctrl.update(wideI, 0.65, 160);
    expect(s.lipStretch).toBeGreaterThan(0.3);
  });
});
