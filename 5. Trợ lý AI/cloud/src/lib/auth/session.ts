import crypto from "crypto";
import { cookies } from "next/headers";

export const SESSION_COOKIE_NAME = "lan_cloud_session";
const SESSION_TTL_MS = 7 * 24 * 60 * 60 * 1000;

function getSessionSecret(): string {
  return (
    process.env.DASHBOARD_SESSION_SECRET?.trim() ||
    process.env.DASHBOARD_PASSWORD?.trim() ||
    "dev-only-insecure-secret-change-me"
  );
}

export function isDashboardPasswordConfigured(): boolean {
  return Boolean(process.env.DASHBOARD_PASSWORD?.trim());
}

export function verifyDashboardPassword(input: string): boolean {
  const expected = process.env.DASHBOARD_PASSWORD?.trim();
  if (!expected) return false;
  const a = Buffer.from(input);
  const b = Buffer.from(expected);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

export function createSessionToken(now = Date.now()): string {
  const exp = now + SESSION_TTL_MS;
  const payload = `boss.${exp}`;
  const sig = crypto
    .createHmac("sha256", getSessionSecret())
    .update(payload)
    .digest("hex");
  return `${payload}.${sig}`;
}

export function verifySessionToken(token: string | undefined | null, now = Date.now()): boolean {
  if (!token) return false;
  const parts = token.split(".");
  if (parts.length !== 3) return false;
  const [role, expRaw, sig] = parts;
  if (role !== "boss" || !/^\d+$/.test(expRaw)) return false;
  if (Number(expRaw) < now) return false;

  const expectedSig = crypto
    .createHmac("sha256", getSessionSecret())
    .update(`${role}.${expRaw}`)
    .digest("hex");
  const a = Buffer.from(sig);
  const b = Buffer.from(expectedSig);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

export async function isAuthenticatedRequest(): Promise<boolean> {
  if (!isDashboardPasswordConfigured()) {
    return false;
  }
  const store = await cookies();
  const token = store.get(SESSION_COOKIE_NAME)?.value;
  return verifySessionToken(token);
}
