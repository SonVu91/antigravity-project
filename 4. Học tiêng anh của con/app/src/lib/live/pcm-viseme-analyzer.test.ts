import { describe, expect, it } from "vitest";
import {
  analyzePcmWindow,
  OCULUS_VISEME_KEYS,
  RealtimeVisemeTracker,
} from "./pcm-viseme-analyzer";

const SAMPLE_RATE = 24000;
const WINDOW_SIZE = 512;

function makeSine(freqs: number[], amplitude = 0.45): Float32Array {
  const buf = new Float32Array(WINDOW_SIZE);
  for (let i = 0; i < WINDOW_SIZE; i++) {
    let val = 0;
    for (const f of freqs) {
      val += Math.sin((2 * Math.PI * f * i) / SAMPLE_RATE);
    }
    buf[i] = (val / freqs.length) * amplitude;
  }
  return buf;
}

function makeHighFreqSibilant(amplitude = 0.4): Float32Array {
  const buf = new Float32Array(WINDOW_SIZE);
  for (let i = 0; i < WINDOW_SIZE; i++) {
    // High-frequency 5.4kHz + 6.4kHz energy with rapid zero-crossings
    buf[i] =
      (Math.sin((2 * Math.PI * 5400 * i) / SAMPLE_RATE) * 0.6 +
        Math.sin((2 * Math.PI * 6400 * i) / SAMPLE_RATE) * 0.4) *
      amplitude;
  }
  return buf;
}

describe("pcm-viseme-analyzer", () => {
  it("returns full silence viseme for silent PCM buffer", () => {
    const silence = new Float32Array(WINDOW_SIZE);
    const res = analyzePcmWindow(silence, SAMPLE_RATE, 0);
    expect(res.amplitude).toBe(0);
    expect(res.visemes.sil).toBe(1);
    expect(res.visemes.aa).toBe(0);
    expect(res.visemes.O).toBe(0);
  });

  it("activates rounded O/U visemes more strongly than E/I for low formant vowels", () => {
    const lowVowel = makeSine([300, 420], 0.5);
    const res = analyzePcmWindow(lowVowel, SAMPLE_RATE, 0.3);
    expect(res.amplitude).toBeGreaterThan(0.2);
    expect(res.visemes.U + res.visemes.O).toBeGreaterThan(
      res.visemes.E + res.visemes.I
    );
  });

  it("activates open aa viseme for F1-high + F2-low formants", () => {
    const openA = makeSine([680, 1180], 0.5);
    const res = analyzePcmWindow(openA, SAMPLE_RATE, 0.3);
    expect(res.amplitude).toBeGreaterThan(0.2);
    expect(res.visemes.aa).toBeGreaterThan(0.3);
    expect(res.visemes.aa).toBeGreaterThan(res.visemes.SS);
  });

  it("activates front wide E/I visemes for high-F2 formants (2200-2600Hz)", () => {
    const frontI = makeSine([320, 2450], 0.5);
    const res = analyzePcmWindow(frontI, SAMPLE_RATE, 0.3);
    expect(res.visemes.I + res.visemes.E).toBeGreaterThan(
      res.visemes.aa + res.visemes.O
    );
  });

  it("separates CH (3.4kHz) from SS (5.8kHz) fricatives via FFT resolution", () => {
    const shFricative = makeSine([3300, 3700], 0.45);
    const shRes = analyzePcmWindow(shFricative, SAMPLE_RATE, 0.3);
    expect(shRes.visemes.CH).toBeGreaterThan(shRes.visemes.SS);

    const sib = makeHighFreqSibilant(0.45);
    const sRes = analyzePcmWindow(sib, SAMPLE_RATE, 0.3);
    expect(sRes.sibilant).toBeGreaterThan(0.3);
    expect(sRes.visemes.SS).toBeGreaterThan(sRes.visemes.CH);
    expect(sRes.visemes.SS).toBeGreaterThan(sRes.visemes.O);
    expect(sRes.visemes.SS).toBeGreaterThan(sRes.visemes.U);
  });

  it("detects bilabial plosive onset when jumping from silence", () => {
    const burst = makeSine([600, 1200], 0.55);
    const res = analyzePcmWindow(burst, SAMPLE_RATE, 0.01);
    expect(res.plosive).toBeGreaterThan(0.2);
    expect(res.visemes.PP).toBeGreaterThan(0.15);
  });

  it("detects mid-sentence bilabial PP closure after a vocal dip and supports female formants", () => {
    const burst = makeSine([740, 1340], 0.55);
    // Mid-sentence dip: recentPeak=0.65, dipped to prev=0.22, then bursts back up
    const res = analyzePcmWindow(burst, SAMPLE_RATE, 0.22, "female", 0.65);
    expect(res.plosive).toBeGreaterThan(0.3);
    expect(res.visemes.PP).toBeGreaterThan(0.25);
    expect(res.visemes.aa).toBeGreaterThan(0.2);
  });

  it("keeps all 15 viseme weights bounded in [0, 1] and resets cleanly on interrupt", () => {
    const tracker = new RealtimeVisemeTracker();
    const vowel = makeSine([650, 1180], 0.5);
    const m1 = tracker.updateFromPcm(vowel, SAMPLE_RATE, 1000);
    const m2 = tracker.updateFromPcm(vowel, SAMPLE_RATE, 1032);
    expect(m2.amplitude).toBeGreaterThanOrEqual(m1.amplitude);

    for (const key of OCULUS_VISEME_KEYS) {
      expect(m2.visemes![key]).toBeGreaterThanOrEqual(0);
      expect(m2.visemes![key]).toBeLessThanOrEqual(1);
    }

    tracker.reset();
    const silence = new Float32Array(WINDOW_SIZE);
    const afterReset = tracker.updateFromPcm(silence, SAMPLE_RATE, 1050);
    expect(afterReset.amplitude).toBe(0);
    expect(afterReset.visemes!.sil).toBe(1);
  });
});
