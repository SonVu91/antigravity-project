import { describe, expect, it } from "vitest";
import { computeSpeakerPlaybackTimeSec } from "./audio-player";

describe("audio-player hardware speaker sync", () => {
  it("uses AudioContext.getOutputTimestamp() when supported and valid", () => {
    const mockCtx = {
      currentTime: 2.5,
      baseLatency: 0.01,
      outputLatency: 0.03,
      getOutputTimestamp: () => ({
        contextTime: 2.34, // DAC is 160ms behind currentTime (e.g. Bluetooth)
        performanceTime: 1000,
      }),
    };

    // 10ms elapsed since timestamp was sampled -> 2.34 + 0.01 = 2.35s
    const syncTime = computeSpeakerPlaybackTimeSec(mockCtx, 1010);
    expect(syncTime).toBeCloseTo(2.35, 4);
  });

  it("falls back to baseLatency + outputLatency when getOutputTimestamp returns zeros", () => {
    const mockCtx = {
      currentTime: 5.0,
      baseLatency: 0.02,
      outputLatency: 0.18, // 200ms total reported latency
      getOutputTimestamp: () => ({
        contextTime: 0,
        performanceTime: 0,
      }),
    };

    const syncTime = computeSpeakerPlaybackTimeSec(mockCtx, 2000);
    expect(syncTime).toBeCloseTo(4.8, 4);
  });

  it("uses calibrated 35ms default fallback when browser reports no latency info", () => {
    const mockCtx = {
      currentTime: 3.0,
    };

    const syncTime = computeSpeakerPlaybackTimeSec(mockCtx, 500);
    expect(syncTime).toBeCloseTo(2.965, 4);
  });
});
