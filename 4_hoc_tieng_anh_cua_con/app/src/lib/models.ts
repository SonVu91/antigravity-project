import type { BillingTier } from "./types";

export const DEFAULT_LIVE_MODEL = "gemini-live-1";
export const DEFAULT_TEXT_MODEL = "gemini-3.8-flash";
export const DEFAULT_FAST_TEXT_MODEL = "gemini-3.5-flash-lite";

export function getLiveModel(): string {
  return process.env.GEMINI_LIVE_MODEL?.trim() || DEFAULT_LIVE_MODEL;
}

export function getTextModel(): string {
  return process.env.GEMINI_TEXT_MODEL?.trim() || DEFAULT_TEXT_MODEL;
}

export function getFastTextModel(): string {
  return (
    process.env.GEMINI_FAST_TEXT_MODEL?.trim() ||
    DEFAULT_FAST_TEXT_MODEL
  );
}

export function getFreeGeminiApiKey(): string | null {
  const key = process.env.GEMINI_API_KEY?.trim();
  return key ? key : null;
}

export function getPaidGeminiApiKey(): string | null {
  const key = process.env.GEMINI_PAID_API_KEY?.trim();
  return key ? key : null;
}

export function isPaidTierConfigured(): boolean {
  return Boolean(getPaidGeminiApiKey());
}

export function resolveGeminiApiKey(
  tier: BillingTier
): { apiKey: string; tier: BillingTier } | null {
  if (tier === "paid") {
    const paid = getPaidGeminiApiKey();
    if (paid) return { apiKey: paid, tier: "paid" };
  }
  const free = getFreeGeminiApiKey();
  if (free) return { apiKey: free, tier: "free" };
  return null;
}
