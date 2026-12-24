import { describe, expect, it } from "vitest";
import {
  DEFAULT_ACCOUNT_QUOTA,
  computeUsageFromSessions,
  decideLiveSessionTier,
  normalizeQuotaConfig,
} from "./quota";
import {
  DEFAULT_FAST_TEXT_MODEL,
  DEFAULT_LIVE_MODEL,
  DEFAULT_TEXT_MODEL,
} from "./models";
import type { SessionRecord } from "./types";

function makeSession(overrides: Partial<SessionRecord>): SessionRecord {
  return {
    id: "sess_1",
    accountId: "acc_1",
    avatarId: "puppy",
    startedAt: "2026-12-23T08:00:00.000Z",
    endedAt: "2026-12-23T08:05:00.000Z",
    durationSec: 300,
    transcript: [],
    ...overrides,
  };
}

describe("Models & Quota helpers", () => {
  it("pins upgraded Gemini model defaults", () => {
    expect(DEFAULT_LIVE_MODEL).toBe("gemini-live-1");
    expect(DEFAULT_TEXT_MODEL).toBe("gemini-3.8-flash");
    expect(DEFAULT_FAST_TEXT_MODEL).toBe("gemini-3.5-flash-lite");
  });

  it("normalizes quota config safely within bounds", () => {
    expect(normalizeQuotaConfig(undefined)).toEqual(DEFAULT_ACCOUNT_QUOTA);
    expect(
      normalizeQuotaConfig({
        paidDailyMinutes: -5,
        paidMonthlyMinutes: 99999,
        maxSessionMinutes: 120,
        freeDailySessionsLimit: 0,
        whenPaidExhausted: "block",
      })
    ).toEqual({
      paidDailyMinutes: 0,
      paidMonthlyMinutes: 10000,
      maxSessionMinutes: 30,
      freeDailySessionsLimit: 1,
      whenPaidExhausted: "block",
    });
  });

  it("computes daily and monthly usage in Vietnam timezone", () => {
    const now = new Date("2026-12-23T10:00:00.000Z"); // 17:00 VN on 2026-12-23
    const sessions: SessionRecord[] = [
      makeSession({ id: "s1", billingTier: "paid", durationSec: 300, startedAt: "2026-12-23T02:00:00.000Z" }),
      makeSession({ id: "s2", billingTier: "free", durationSec: 180, startedAt: "2026-12-23T04:00:00.000Z" }),
      makeSession({ id: "s3", billingTier: "paid", durationSec: 600, startedAt: "2026-12-20T04:00:00.000Z" }),
      makeSession({ id: "s4", billingTier: "paid", durationSec: 600, startedAt: "2026-11-30T04:00:00.000Z" }),
    ];

    const usage = computeUsageFromSessions(sessions, now);
    expect(usage.dayKey).toBe("2026-12-23");
    expect(usage.monthKey).toBe("2026-12");
    expect(usage.paidSecondsToday).toBe(300);
    expect(usage.paidSecondsMonth).toBe(900);
    expect(usage.freeSessionsToday).toBe(1);
    expect(usage.paidSessionsToday).toBe(1);
    expect(usage.estimatedCostUsdMonth).toBeCloseTo(0.45, 2);
  });

  it("enforces paid quota and falls back to free or blocks according to policy", () => {
    const exhaustedUsage = {
      dayKey: "2026-12-23",
      monthKey: "2026-12",
      paidSecondsToday: 900,
      paidSecondsMonth: 900,
      freeSessionsToday: 1,
      paidSessionsToday: 2,
      estimatedCostUsdMonth: 0.45,
    };

    const fallbackDecision = decideLiveSessionTier({
      account: {
        billingMode: "user_choice",
        quota: { paidDailyMinutes: 15, paidMonthlyMinutes: 300, maxSessionMinutes: 10, freeDailySessionsLimit: 5, whenPaidExhausted: "fallback_free" },
      },
      requestedTier: "paid",
      usage: exhaustedUsage,
      paidKeyAvailable: true,
    });
    expect(fallbackDecision.allowed).toBe(true);
    expect(fallbackDecision.effectiveTier).toBe("free");
    expect(fallbackDecision.fallbackUsed).toBe(true);

    const blockDecision = decideLiveSessionTier({
      account: {
        billingMode: "paid_preferred",
        quota: { paidDailyMinutes: 15, paidMonthlyMinutes: 300, maxSessionMinutes: 10, freeDailySessionsLimit: 5, whenPaidExhausted: "block" },
      },
      requestedTier: "paid",
      usage: exhaustedUsage,
      paidKeyAvailable: true,
    });
    expect(blockDecision.allowed).toBe(false);
    expect(blockDecision.error).toBeTruthy();
  });

  it("caps paid maxAllowedSeconds strictly to remaining daily/monthly/session limits", () => {
    const usage = {
      dayKey: "2026-12-23",
      monthKey: "2026-12",
      paidSecondsToday: 12 * 60, // 3 min left today out of 15
      paidSecondsMonth: 60 * 60,
      freeSessionsToday: 0,
      paidSessionsToday: 2,
      estimatedCostUsdMonth: 1.8,
    };

    const decision = decideLiveSessionTier({
      account: {
        billingMode: "user_choice",
        quota: { paidDailyMinutes: 15, paidMonthlyMinutes: 300, maxSessionMinutes: 10, freeDailySessionsLimit: 5, whenPaidExhausted: "fallback_free" },
      },
      requestedTier: "paid",
      usage,
      paidKeyAvailable: true,
    });
    expect(decision.allowed).toBe(true);
    expect(decision.effectiveTier).toBe("paid");
    expect(decision.maxAllowedSeconds).toBe(180); // 3 minutes strict cap
  });
});
