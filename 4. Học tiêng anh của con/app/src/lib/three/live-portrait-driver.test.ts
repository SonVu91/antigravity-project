import { describe, expect, it } from "vitest";
import { AVATARS } from "../avatars";
import { PORTRAIT_LANDMARKS } from "./portrait-landmarks";
import {
  computeLivePortraitState,
  detectConversationalMood,
} from "./live-portrait-driver";
import type { AudioVisemeMetrics } from "../types";

const SILENT: AudioVisemeMetrics = {
  amplitude: 0,
  lowEnergy: 0,
  midEnergy: 0,
  highEnergy: 0,
};

describe("PORTRAIT_LANDMARKS integrity", () => {
  it("defines valid normalized (0..1) facial landmark masks for all 6 avatars", () => {
    for (const id of Object.keys(AVATARS) as Array<keyof typeof AVATARS>) {
      const lm = PORTRAIT_LANDMARKS[id];
      expect(lm, `Missing landmarks for ${id}`).toBeDefined();
      for (const part of [
        lm.face,
        lm.mouth,
        lm.leftEye,
        lm.rightEye,
        lm.brows,
        lm.leftCheek,
        lm.rightCheek,
      ]) {
        expect(part.cx).toBeGreaterThan(0);
        expect(part.cx).toBeLessThan(1);
        expect(part.cy).toBeGreaterThan(0);
        expect(part.cy).toBeLessThan(1);
        expect(part.rx).toBeGreaterThan(0);
        expect(part.ry).toBeGreaterThan(0);
      }
    }
  });
});

describe("detectConversationalMood", () => {
  it("detects happy praise, curious questions, and neutral statements", () => {
    expect(detectConversationalMood("Great job! You sounded awesome!")).toBe("happy");
    expect(detectConversationalMood("What is your favorite animal?")).toBe("curious");
    expect(detectConversationalMood("Can you say apple")).toBe("curious");
    expect(detectConversationalMood("The sun is shining today.")).toBe("neutral");
  });
});

describe("computeLivePortraitState (2.5D GPU shader driver)", () => {
  it("keeps 4-channel viseme weights normalized to 1.0 across all speech types", () => {
    const samples: AudioVisemeMetrics[] = [
      SILENT,
      { amplitude: 0.14, lowEnergy: 0.1, midEnergy: 0.15, highEnergy: 0.1 },
      { amplitude: 0.6, lowEnergy: 0.2, midEnergy: 0.58, highEnergy: 0.2 },
      { amplitude: 0.48, lowEnergy: 0.72, midEnergy: 0.18, highEnergy: 0.05 },
    ];

    for (const audio of samples) {
      const out = computeLivePortraitState({
        category: "teacher",
        state: audio.amplitude > 0 ? "speaking" : "idle",
        audio,
        micLevel: 0,
        mood: "neutral",
        timeSec: 1.5,
      });
      const sum = out.wIdle + out.wSmall + out.wWide + out.wRound;
      expect(sum).toBeCloseTo(1.0, 5);
    }
  });

  it("activates wide mouth & jawDrop on loud A speech and round mouth on O/U speech", () => {
    const wide = computeLivePortraitState({
      category: "teacher",
      state: "speaking",
      audio: { amplitude: 0.65, lowEnergy: 0.2, midEnergy: 0.6, highEnergy: 0.15 },
      micLevel: 0,
      mood: "neutral",
      timeSec: 1.0,
    });
    expect(wide.wWide).toBeGreaterThan(0.45);
    expect(wide.jawDrop).toBeGreaterThan(0.5);

    const round = computeLivePortraitState({
      category: "teacher",
      state: "speaking",
      audio: { amplitude: 0.48, lowEnergy: 0.75, midEnergy: 0.15, highEnergy: 0.05 },
      micLevel: 0,
      mood: "neutral",
      timeSec: 1.0,
    });
    expect(round.wRound).toBeGreaterThan(0.4);
  });

  it("raises eyebrows on curious questions and scales teacher motion calmer than animals", () => {
    const curious = computeLivePortraitState({
      category: "teacher",
      state: "speaking",
      audio: { amplitude: 0.25, lowEnergy: 0.15, midEnergy: 0.2, highEnergy: 0.1 },
      micLevel: 0,
      mood: "curious",
      timeSec: 2.0,
    });
    expect(curious.browLift).toBeGreaterThan(0.45);

    const teacherListen = computeLivePortraitState({
      category: "teacher",
      state: "listening",
      audio: SILENT,
      micLevel: 0.2,
      mood: "neutral",
      timeSec: 0,
    });
    const animalListen = computeLivePortraitState({
      category: "animal",
      state: "listening",
      audio: SILENT,
      micLevel: 0.2,
      mood: "neutral",
      timeSec: 0,
    });
    expect(Math.abs(teacherListen.tiltRad)).toBeLessThan(
      Math.abs(animalListen.tiltRad)
    );
  });
});
