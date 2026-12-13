import { existsSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { AVATARS } from "./avatars";
import {
  computeHeadMotion,
  detectPositiveEmotion,
  selectAvatarFrame,
  stabilizeAvatarFrame,
  stepMouthFrameSequentially,
} from "./avatar-expression";
import type { AudioVisemeMetrics, AvatarFrameKey } from "./types";

const SILENT: AudioVisemeMetrics = {
  amplitude: 0,
  lowEnergy: 0,
  midEnergy: 0,
  highEnergy: 0,
};

const REQUIRED_FRAME_KEYS: AvatarFrameKey[] = [
  "idle",
  "mouth-small",
  "mouth-wide",
  "mouth-round",
  "blink",
  "thinking",
  "happy",
];

describe("Avatar frame assets integrity", () => {
  it("defines all 7 expression/viseme frames for every avatar and files exist on disk", () => {
    const publicDir = path.resolve(process.cwd(), "public");
    for (const avatar of Object.values(AVATARS)) {
      for (const key of REQUIRED_FRAME_KEYS) {
        const relUrl = avatar.frames[key];
        expect(relUrl, `${avatar.id}.${key} should be defined`).toBeTruthy();
        const absPath = path.join(publicDir, relUrl.replace(/^\//, ""));
        expect(
          existsSync(absPath),
          `Missing frame file for ${avatar.id}.${key}: ${absPath}`
        ).toBe(true);
      }
    }
  });
});

describe("selectAvatarFrame (lip-sync & facial expressions)", () => {
  it("selects mouth-round for low-frequency dominant rounded O/U vowels", () => {
    const frame = selectAvatarFrame({
      state: "speaking",
      audio: { amplitude: 0.25, lowEnergy: 0.42, midEnergy: 0.2, highEnergy: 0.05 },
      isBlinking: false,
      isHappyActive: false,
    });
    expect(frame).toBe("mouth-round");
  });

  it("selects mouth-wide for loud or open A vowel syllables", () => {
    const frame = selectAvatarFrame({
      state: "speaking",
      audio: { amplitude: 0.45, lowEnergy: 0.18, midEnergy: 0.4, highEnergy: 0.12 },
      isBlinking: false,
      isHappyActive: false,
    });
    expect(frame).toBe("mouth-wide");
  });

  it("selects mouth-small for softer mid-speech syllables", () => {
    const frame = selectAvatarFrame({
      state: "speaking",
      audio: { amplitude: 0.14, lowEnergy: 0.1, midEnergy: 0.14, highEnergy: 0.08 },
      isBlinking: false,
      isHappyActive: false,
    });
    expect(frame).toBe("mouth-small");
  });

  it("closes mouth cleanly during brief silent pauses while speaking", () => {
    expect(
      selectAvatarFrame({
        state: "speaking",
        audio: { amplitude: 0.02, lowEnergy: 0.01, midEnergy: 0.01, highEnergy: 0 },
        isBlinking: false,
        isHappyActive: false,
      })
    ).toBe("idle");

    expect(
      selectAvatarFrame({
        state: "speaking",
        audio: { amplitude: 0.01, lowEnergy: 0, midEnergy: 0, highEnergy: 0 },
        isBlinking: false,
        isHappyActive: true,
      })
    ).toBe("happy");
  });

  it("shows thinking expression while thinking or connecting", () => {
    expect(
      selectAvatarFrame({
        state: "thinking",
        audio: SILENT,
        isBlinking: false,
        isHappyActive: false,
      })
    ).toBe("thinking");

    expect(
      selectAvatarFrame({
        state: "connecting",
        audio: SILENT,
        isBlinking: true,
        isHappyActive: false,
      })
    ).toBe("blink");
  });

  it("shows happy expression after praise while listening and blinks naturally", () => {
    expect(
      selectAvatarFrame({
        state: "listening",
        audio: SILENT,
        isBlinking: false,
        isHappyActive: true,
      })
    ).toBe("happy");

    expect(
      selectAvatarFrame({
        state: "idle",
        audio: SILENT,
        isBlinking: true,
        isHappyActive: false,
      })
    ).toBe("blink");
  });
});

describe("stabilizeAvatarFrame", () => {
  it("debounces rapid mouth-to-mouth jitter within minMouthHoldMs", () => {
    const res = stabilizeAvatarFrame({
      previousFrame: "mouth-wide",
      candidateFrame: "mouth-small",
      lastChangeMs: 1000,
      nowMs: 1030,
      minMouthHoldMs: 65,
    });
    expect(res.frame).toBe("mouth-wide");
    expect(res.changedAtMs).toBe(1000);
  });

  it("allows mouth viseme transitions after minMouthHoldMs", () => {
    const res = stabilizeAvatarFrame({
      previousFrame: "mouth-wide",
      candidateFrame: "mouth-round",
      lastChangeMs: 1000,
      nowMs: 1080,
      minMouthHoldMs: 65,
    });
    expect(res.frame).toBe("mouth-round");
    expect(res.changedAtMs).toBe(1080);
  });

  it("switches immediately when transitioning out of speech to idle or blink", () => {
    const res = stabilizeAvatarFrame({
      previousFrame: "mouth-small",
      candidateFrame: "idle",
      lastChangeMs: 1000,
      nowMs: 1010,
      minMouthHoldMs: 65,
    });
    expect(res.frame).toBe("idle");
    expect(res.changedAtMs).toBe(1010);
  });
});

describe("detectPositiveEmotion", () => {
  it("detects encouraging English praise cues", () => {
    expect(detectPositiveEmotion("Great job! You said that clearly.")).toBe(true);
    expect(detectPositiveEmotion("Awesome! High five!")).toBe(true);
    expect(detectPositiveEmotion("Yay, that's wonderful!")).toBe(true);
  });

  it("does not trigger on neutral questions or empty text", () => {
    expect(detectPositiveEmotion("What color is your favorite car?")).toBe(false);
    expect(detectPositiveEmotion("")).toBe(false);
    expect(detectPositiveEmotion(null)).toBe(false);
  });
});

describe("computeHeadMotion", () => {
  it("produces animated bounce during speech and attentive tilt during listening", () => {
    const animalSpeak = computeHeadMotion({
      category: "animal",
      state: "speaking",
      amplitude: 0.5,
      micLevel: 0,
      isHappyActive: false,
    });
    expect(animalSpeak.scale).toBeGreaterThan(1.01);
    expect(animalSpeak.translateY).toBeLessThan(0);

    const teacherListen = computeHeadMotion({
      category: "teacher",
      state: "listening",
      amplitude: 0,
      micLevel: 0.3,
      isHappyActive: false,
    });
    expect(teacherListen.tiltDeg).toBeLessThan(0);
    expect(teacherListen.translateY).toBeGreaterThan(0);
  });
});

describe("stepMouthFrameSequentially", () => {
  it("bridges through mouth-small when opening from idle to wide/round and closing back to idle", () => {
    expect(stepMouthFrameSequentially("idle", "mouth-wide")).toEqual({
      nextFrame: "mouth-small",
      isBridgeStep: true,
    });
    expect(stepMouthFrameSequentially("mouth-small", "mouth-wide")).toEqual({
      nextFrame: "mouth-wide",
      isBridgeStep: false,
    });
    expect(stepMouthFrameSequentially("mouth-wide", "idle")).toEqual({
      nextFrame: "mouth-small",
      isBridgeStep: true,
    });
    expect(stepMouthFrameSequentially("mouth-round", "idle")).toEqual({
      nextFrame: "mouth-small",
      isBridgeStep: true,
    });
    expect(stepMouthFrameSequentially("mouth-small", "idle")).toEqual({
      nextFrame: "idle",
      isBridgeStep: false,
    });
  });
});
