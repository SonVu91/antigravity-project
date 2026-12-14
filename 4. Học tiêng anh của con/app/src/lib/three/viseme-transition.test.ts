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
    const s3 = ctrl.update(createSilentVisemes(), 0, 135);
    expect(s3.blend).toBe(1);
  });

  it("holds active speech viseme for 55ms to prevent rapid jitter, then dissolves in 22ms", () => {
    const ctrl = new SharpVisemeTransitionController();
    const openAA = { ...createSilentVisemes(), sil: 0, aa: 0.9 };
    const roundO = { ...createSilentVisemes(), sil: 0, O: 0.9 };

    ctrl.update(openAA, 0.7, 100);
    // 25ms later: still inside 55ms hold -> keeps aa
    const duringHold = ctrl.update(roundO, 0.7, 125);
    expect(duringHold.currSlot).toBe(10);

    // 60ms later: hold elapsed -> switches to O (slot 13)
    const onSwitch = ctrl.update(roundO, 0.7, 160);
    expect(onSwitch.prevSlot).toBe(10);
    expect(onSwitch.currSlot).toBe(13);
    expect(onSwitch.blend).toBe(0);

    // 25ms after switch: dissolve completed (100% sharp single viseme)
    const afterDissolve = ctrl.update(roundO, 0.7, 185);
    expect(afterDissolve.currSlot).toBe(13);
    expect(afterDissolve.blend).toBe(1);
    expect(afterDissolve.lipStretch).toBeLessThan(0); // rounded O narrows horizontally
  });

  it("produces positive lipStretch for wide E/I visemes", () => {
    const ctrl = new SharpVisemeTransitionController();
    const wideI = { ...createSilentVisemes(), sil: 0, I: 0.95 };
    ctrl.update(wideI, 0.65, 100);
    const s = ctrl.update(wideI, 0.65, 160);
    expect(s.lipStretch).toBeGreaterThan(0.3);
  });
});
