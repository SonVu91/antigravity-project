import { describe, expect, it } from "vitest";
import {
  HybridVisemeQueue,
  textToVisemeSequence,
} from "./english-phoneme-viseme";
import { createSilentVisemes } from "./pcm-viseme-analyzer";

describe("english-phoneme-viseme", () => {
  it("maps visually distinctive English words to accurate Oculus Visemes", () => {
    expect(textToVisemeSequence("happy")).toEqual(["aa", "PP", "I"]);
    expect(textToVisemeSequence("five")).toEqual(["FF", "I", "FF"]);
    expect(textToVisemeSequence("three")).toEqual(["TH", "RR", "I"]);
    expect(textToVisemeSequence("blue")).toEqual(["PP", "nn", "U"]);
    expect(textToVisemeSequence("hello")).toEqual(["E", "nn", "O"]);
  });

  it("maps high-frequency irregular English words and silent letters accurately", () => {
    expect(textToVisemeSequence("the")).toEqual(["TH", "aa"]);
    expect(textToVisemeSequence("you")).toEqual(["I", "U"]);
    expect(textToVisemeSequence("two")).toEqual(["DD", "U"]);
    expect(textToVisemeSequence("laugh")).toEqual(["nn", "aa", "FF"]);
    expect(textToVisemeSequence("knee")).toEqual(["nn", "I"]);
    expect(textToVisemeSequence("write")).toEqual(["RR", "I", "DD"]);
  });

  it("guides acoustic visemes with exact queued phonemes while speaking and falls back cleanly", () => {
    const queue = new HybridVisemeQueue();
    queue.pushTranscriptText("five", 1000);

    // Acoustic says generic 'aa' on fresh word onset, transcript knows we are on 'F' ('FF')
    const acousticAA = { ...createSilentVisemes(), sil: 0, aa: 0.75 };
    const blended = queue.blendWithAcoustic(acousticAA, 0.6, 1016);
    expect(blended.FF).toBeGreaterThan(blended.aa);

    // During silence, preserves silence and does not force lips open
    const silent = queue.blendWithAcoustic(createSilentVisemes(), 0, 1032);
    expect(silent.sil).toBe(1);

    // Reset clears queue immediately -> falls back to 100% acoustic
    queue.reset();
    const fallback = queue.blendWithAcoustic(acousticAA, 0.6, 1050);
    expect(fallback.aa).toBe(0.75);
    expect(fallback.FF).toBe(0);
  });

  it("gates out-of-sync transcript visemes when strongly contradicted by live acoustics", () => {
    const queue = new HybridVisemeQueue();
    queue.pushTranscriptText("papa", 1000);

    // First frame establishes sustained loud amplitude
    const sustainedAA = { ...createSilentVisemes(), sil: 0, aa: 0.9 };
    queue.blendWithAcoustic(sustainedAA, 0.75, 1016);
    // Second frame: still sustained loud open 'aa' (no onset dip) -> must NOT slam lips shut on PP
    const gated = queue.blendWithAcoustic(sustainedAA, 0.75, 1032);
    expect(gated.aa).toBeGreaterThan(gated.PP);
  });
});
