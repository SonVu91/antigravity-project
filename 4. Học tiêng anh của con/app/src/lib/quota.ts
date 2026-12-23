import type {
  Account,
  AccountBillingMode,
  AccountQuotaConfig,
  AccountQuotaUsageSnapshot,
  BillingTier,
  PaidExhaustedAction,
  SessionRecord,
} from "./types";

export const DEFAULT_ACCOUNT_QUOTA: AccountQuotaConfig = {
  paidDailyMinutes: 15,
  paidMonthlyMinutes: 300,
  maxSessionMinutes: 10,
  freeDailySessionsLimit: 5,
  whenPaidExhausted: "fallback_free",
};

/**
 * Blended estimate for Gemini Live 1 Paid Tier with implicit audio history caching.
 * Actual billing varies by turn length and voice activity (~$0.017 - $0.048/min).
 */
export const ESTIMATED_PAID_COST_USD_PER_MIN = 0.03;
export const APPROX_USD_TO_VND_RATE = 25500;
const VN_TIMEZONE = "Asia/Ho_Chi_Minh";

function clampInt(value: unknown, fallback: number, min: number, max: number): number {
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) return fallback;
  return Math.max(min, Math.min(max, Math.round(num)));
}

export function normalizeQuotaConfig(
  raw?: Partial<AccountQuotaConfig> | null
): AccountQuotaConfig {
  const whenPaidExhausted: PaidExhaustedAction =
    raw?.whenPaidExhausted === "block" ? "block" : "fallback_free";

  return {
    paidDailyMinutes: clampInt(
      raw?.paidDailyMinutes,
      DEFAULT_ACCOUNT_QUOTA.paidDailyMinutes,
      0,
      600
    ),
    paidMonthlyMinutes: clampInt(
      raw?.paidMonthlyMinutes,
      DEFAULT_ACCOUNT_QUOTA.paidMonthlyMinutes,
      0,
      10000
    ),
    maxSessionMinutes: clampInt(
      raw?.maxSessionMinutes,
      DEFAULT_ACCOUNT_QUOTA.maxSessionMinutes,
      1,
      30
    ),
    freeDailySessionsLimit: clampInt(
      raw?.freeDailySessionsLimit,
      DEFAULT_ACCOUNT_QUOTA.freeDailySessionsLimit,
      1,
      50
    ),
    whenPaidExhausted,
  };
}

export function getAccountBillingMode(
  account: Pick<Account, "billingMode">
): AccountBillingMode {
  if (
    account.billingMode === "user_choice" ||
    account.billingMode === "paid_preferred" ||
    account.billingMode === "free_only"
  ) {
    return account.billingMode;
  }
  return "free_only";
}

export function getVnDateParts(date: Date = new Date()): {
  dayKey: string;
  monthKey: string;
} {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: VN_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);

  const year = parts.find((p) => p.type === "year")?.value ?? "2026";
  const month = parts.find((p) => p.type === "month")?.value ?? "01";
  const day = parts.find((p) => p.type === "day")?.value ?? "01";

  return {
    dayKey: `${year}-${month}-${day}`,
    monthKey: `${year}-${month}`,
  };
}

export function computeUsageFromSessions(
  sessions: SessionRecord[],
  now: Date = new Date()
): AccountQuotaUsageSnapshot {
  const { dayKey, monthKey } = getVnDateParts(now);

  let paidSecondsToday = 0;
  let paidSecondsMonth = 0;
  let freeSessionsToday = 0;
  let paidSessionsToday = 0;

  for (const s of sessions) {
    const parsed = new Date(s.startedAt);
    if (Number.isNaN(parsed.getTime())) continue;
    const sParts = getVnDateParts(parsed);
    const tier: BillingTier = s.billingTier === "paid" ? "paid" : "free";
    const dur = Math.max(0, Math.round(s.durationSec || 0));

    if (tier === "paid" && sParts.monthKey === monthKey) {
      paidSecondsMonth += dur;
    }
    if (sParts.dayKey === dayKey) {
      if (tier === "paid") {
        paidSecondsToday += dur;
        paidSessionsToday += 1;
      } else {
        freeSessionsToday += 1;
      }
    }
  }

  const estimatedCostUsdMonth =
    Math.round((paidSecondsMonth / 60) * ESTIMATED_PAID_COST_USD_PER_MIN * 1000) /
    1000;

  return {
    dayKey,
    monthKey,
    paidSecondsToday,
    paidSecondsMonth,
    freeSessionsToday,
    paidSessionsToday,
    estimatedCostUsdMonth,
  };
}

export interface LiveTierDecision {
  allowed: boolean;
  effectiveTier: BillingTier;
  maxAllowedSeconds: number;
  fallbackUsed: boolean;
  fallbackReason?: string;
  error?: string;
}

export function decideLiveSessionTier(params: {
  account: Pick<Account, "billingMode" | "quota">;
  requestedTier?: BillingTier;
  usage: AccountQuotaUsageSnapshot;
  paidKeyAvailable: boolean;
}): LiveTierDecision {
  const { account, requestedTier, usage, paidKeyAvailable } = params;
  const billingMode = getAccountBillingMode(account);
  const quota = normalizeQuotaConfig(account.quota);
  const maxSessionSeconds = quota.maxSessionMinutes * 60;

  const freeRemainingSessions =
    quota.freeDailySessionsLimit - usage.freeSessionsToday;
  const paidDailyRemainingSec =
    quota.paidDailyMinutes * 60 - usage.paidSecondsToday;
  const paidMonthlyRemainingSec =
    quota.paidMonthlyMinutes * 60 - usage.paidSecondsMonth;
  const paidRemainingSec = Math.max(
    0,
    Math.min(paidDailyRemainingSec, paidMonthlyRemainingSec)
  );

  // Determine desired tier from account policy + learner request
  let wantsPaid = false;
  if (billingMode === "paid_preferred") {
    wantsPaid = requestedTier !== "free";
  } else if (billingMode === "user_choice") {
    wantsPaid = requestedTier === "paid";
  }

  if (wantsPaid && paidKeyAvailable && paidRemainingSec >= 60) {
    return {
      allowed: true,
      effectiveTier: "paid",
      maxAllowedSeconds: Math.min(paidRemainingSec, maxSessionSeconds),
      fallbackUsed: false,
    };
  }

  // Handle Paid request that could not be granted
  let fallbackUsed = false;
  let fallbackReason: string | undefined;

  if (wantsPaid) {
    if (!paidKeyAvailable) {
      fallbackUsed = true;
      fallbackReason =
        "Chế độ Trả phí chưa được cấu hình key trên server — đã tự chuyển sang Miễn phí.";
    } else if (paidRemainingSec < 60) {
      if (quota.whenPaidExhausted === "block") {
        return {
          allowed: false,
          effectiveTier: "paid",
          maxAllowedSeconds: 0,
          fallbackUsed: false,
          error:
            "Bạn đã dùng hết hạn mức phút Trả phí (ngày/tháng). Vui lòng liên hệ phụ huynh để cộng thêm phút.",
        };
      }
      fallbackUsed = true;
      fallbackReason =
        "Đã hết hạn mức phút Trả phí — đã tự chuyển sang chế độ Miễn phí để bé học tiếp.";
    }
  }

  // Enforce Free daily session limit
  if (freeRemainingSessions <= 0) {
    return {
      allowed: false,
      effectiveTier: "free",
      maxAllowedSeconds: 0,
      fallbackUsed: false,
      error: `Tài khoản đã dùng hết ${quota.freeDailySessionsLimit} buổi học Miễn phí hôm nay. Hẹn gặp lại bé ngày mai nhé!`,
    };
  }

  return {
    allowed: true,
    effectiveTier: "free",
    maxAllowedSeconds: Math.min(maxSessionSeconds, 30 * 60),
    fallbackUsed,
    fallbackReason,
  };
}

export function formatEstimatedCostVnd(usd: number): string {
  const vnd = Math.round(usd * APPROX_USD_TO_VND_RATE);
  return `${vnd.toLocaleString("vi-VN")}đ`;
}
