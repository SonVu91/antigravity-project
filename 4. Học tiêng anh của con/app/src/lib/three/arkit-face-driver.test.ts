import { existsSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { AVATARS } from "../avatars";
import {
  computeArkitFaceState,
  computeBlinkWeight,
} from "./arkit-face-driver";
import type { AudioVisemeMetrics } from "../types";

const SILENT: AudioVisemeMetrics = {
  amplitude: 0,
  lowEnergy: 0,
  midEnergy: 0,
  highEnergy: 0,
};

describe("3D Teacher GLB models on disk", () => {
  it("has valid self-hosted GLB files for Teacher Emma and Teacher Leo", () => {
    const publicDir = path.resolve(process.cwd(), "public");
    for (const id of ["teacher_emma", "teacher_leo"] as const) {
      const modelPath = AVATARS[id].modelPath;
      expect(modelPath).toBeTruthy();
      const absPath = path.join(publicDir, modelPath!.replace(/^\//, ""));
      expect(existsSync(absPath), `Missing GLB: ${absPath}`).toBe(true);
    }
  });
});

describe("computeBlinkWeight", () => {
  it("stays in [0, 1] and produces natural blink peaks over a 5s window", () => {
    let maxBlink = 0;
    let minBlink = 1;
    for (let t = 0; t < 5; t += 0.02) {
      const w = computeBlinkWeight(t);
      expect(w).toBeGreaterThanOrEqual(0);
      expect(w).toBeLessThanOrEqual(1);
      if (w > maxBlink) maxBlink = w;
      if (w < minBlink) minBlink = w;
    }
    expect(minBlink).toBe(0);
    expect(maxBlink).toBeGreaterThan(0.85);
  });
});

describe("computeArkitFaceState", () => {
  it("opens jaw & viseme_aa smoothly when speaking loudly", () => {
    const out = computeArkitFaceState({
      state: "speaking",
      audio: { amplitude: 0.65, lowEnergy: 0.25, midEnergy: 0.6, highEnergy: 0.15 },
      micLevel: 0,
      isHappyActive: false,
      timeSec: 1.2,
      blinkWeight: 0,
    });
    expect(out.jawOpen).toBeGreaterThan(0.4);
    expect(out.blendshapes.jawOpen).toBeGreaterThan(0.4);
    expect(out.blendshapes.viseme_aa).toBeGreaterThan(0.3);
    expect(out.blendshapes.browInnerUp).toBeGreaterThan(0.25);
  });

  it("activates mouthFunnel and viseme_O for low-frequency O/U vowels", () => {
    const out = computeArkitFaceState({
      state: "speaking",
      audio: { amplitude: 0.45, lowEnergy: 0.72, midEnergy: 0.2, highEnergy: 0.05 },
      micLevel: 0,
      isHappyActive: false,
      timeSec: 0.8,
      blinkWeight: 0,
    });
    expect(out.mouthRound).toBeGreaterThan(0.45);
    expect(out.blendshapes.mouthFunnel).toBeGreaterThan(0.45);
    expect(out.blendshapes.viseme_O).toBeGreaterThan(0.4);
  });

  it("produces beaming Duchenne smile blendshapes when happy praise is active", () => {
    const out = computeArkitFaceState({
      state: "listening",
      audio: SILENT,
      micLevel: 0.1,
      isHappyActive: true,
      timeSec: 2.0,
      blinkWeight: 0,
    });
    expect(out.blendshapes.mouthSmileLeft).toBeGreaterThan(0.65);
    expect(out.blendshapes.mouthSmileRight).toBeGreaterThan(0.65);
    expect(out.blendshapes.cheekSquintLeft).toBeGreaterThan(0.45);
    expect(out.earPerk).toBeGreaterThan(0.7);
  });

  it("glances eyes up-right and raises brow when thinking", () => {
    const out = computeArkitFaceState({
      state: "thinking",
      audio: SILENT,
      micLevel: 0,
      isHappyActive: false,
      timeSec: 1.0,
      blinkWeight: 0,
    });
    expect(out.blendshapes.eyeLookUpLeft).toBeGreaterThan(0.2);
    expect(out.blendshapes.browInnerUp).toBeGreaterThan(0.25);
    expect(out.jawOpen).toBe(0);
  });

  it("applies eyeBlinkLeft and eyeBlinkRight cleanly when blinking", () => {
    const out = computeArkitFaceState({
      state: "idle",
      audio: SILENT,
      micLevel: 0,
      isHappyActive: false,
      timeSec: 1.0,
      blinkWeight: 0.95,
    });
    expect(out.blendshapes.eyeBlinkLeft).toBeCloseTo(0.95, 2);
    expect(out.blendshapes.eyeBlinkRight).toBeCloseTo(0.95, 2);
  });
});
