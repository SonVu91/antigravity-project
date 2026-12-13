import { describe, expect, it } from "vitest";
import { computeArkitFaceState, computeBlinkWeight } from "./arkit-face-driver";
import { createSilentVisemes } from "../live/pcm-viseme-analyzer";

describe("arkit-face-driver", () => {
  it("maps 15 Oculus visemes into bounded [0, 1] ARKit & Oculus blendshapes", () => {
    const visemes = {
      ...createSilentVisemes(),
      sil: 0,
      O: 0.85,
      aa: 0.3,
    };

    const out = computeArkitFaceState({
      state: "speaking",
      audio: {
        amplitude: 0.65,
        lowEnergy: 0.7,
        midEnergy: 0.3,
        highEnergy: 0.1,
        visemes,
      },
      micLevel: 0,
      isHappyActive: false,
      mood: "neutral",
      timeSec: 1.5,
      blinkWeight: 0.4,
    });

    expect(out.blendshapes.viseme_O).toBeCloseTo(0.85, 2);
    expect(out.blendshapes.mouthFunnel).toBeGreaterThan(0.5);
    expect(out.blendshapes.eyeBlinkLeft).toBeCloseTo(0.4, 2);
    expect(out.blendshapes.eyeBlinkRight).toBeCloseTo(0.4, 2);

    for (const [, val] of Object.entries(out.blendshapes)) {
      expect(Number.isFinite(val)).toBe(true);
      expect(val).toBeGreaterThanOrEqual(0);
      expect(val).toBeLessThanOrEqual(1);
    }
  });

  it("closes jaw cleanly on silence even if speaking state has not yet flipped", () => {
    const out = computeArkitFaceState({
      state: "idle",
      audio: {
        amplitude: 0,
        lowEnergy: 0,
        midEnergy: 0,
        highEnergy: 0,
        visemes: createSilentVisemes(),
      },
      micLevel: 0,
      isHappyActive: false,
      timeSec: 2.0,
      blinkWeight: 0,
    });

    expect(out.jawOpen).toBe(0);
    expect(out.blendshapes.jawOpen).toBe(0);
    expect(out.blendshapes.viseme_sil).toBe(1);
  });

  it("expresses curious brow lift and attentive listening nods", () => {
    const curious = computeArkitFaceState({
      state: "listening",
      audio: { amplitude: 0, lowEnergy: 0, midEnergy: 0, highEnergy: 0 },
      micLevel: 0.45,
      isHappyActive: false,
      mood: "curious",
      timeSec: 4.1,
      blinkWeight: 0,
    });

    expect(curious.browLift).toBeGreaterThan(0.15);
    expect(curious.pose.headRoll).not.toBe(0);
  });

  it("produces periodic natural blinks within [0, 1]", () => {
    let sawBlink = false;
    let sawOpen = false;
    for (let t = 0; t < 12; t += 0.04) {
      const w = computeBlinkWeight(t);
      expect(w).toBeGreaterThanOrEqual(0);
      expect(w).toBeLessThanOrEqual(1);
      if (w > 0.7) sawBlink = true;
      if (w === 0) sawOpen = true;
    }
    expect(sawBlink).toBe(true);
    expect(sawOpen).toBe(true);
  });
});
