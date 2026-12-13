import crypto from "crypto";
import { cookies } from "next/headers";
import type { Account, AccountStatus } from "@/lib/types";

export const LEARNER_COOKIE = "eng_teacher_learner";
export const ADMIN_COOKIE = "eng_teacher_admin";

export interface LearnerSessionPayload {
  role: "learner";
  accountId: string;
  sessionVersion?: number;
  exp: number;
}

export interface AdminSessionPayload {
  role: "admin";
  exp: number;
}

export type SessionPayload = LearnerSessionPayload | AdminSessionPayload;

export interface ApprovalTokenPayload {
  purpose: "approve_registration";
  accountId: string;
  exp: number;
}

function getSecret(): string {
  return (
    process.env.SESSION_SECRET?.trim() ||
    "dev-only-fallback-session-secret-change-in-production"
  );
}

function signPayload(payload: object): string {
  const encoded = Buffer.from(JSON.stringify(payload), "utf8").toString(
    "base64url"
  );
  const sig = crypto
    .createHmac("sha256", getSecret())
    .update(encoded)
    .digest("base64url");
  return `${encoded}.${sig}`;
}

function verifySignedPayload<T extends { exp: number }>(
  token: string | undefined
): T | null {
  if (!token) return null;
  const parts = token.split(".");
  if (parts.length !== 2) return null;
  const [encoded, sig] = parts;
  const expected = crypto
    .createHmac("sha256", getSecret())
    .update(encoded)
    .digest("base64url");

  const sigBuf = Buffer.from(sig);
  const expBuf = Buffer.from(expected);
  if (sigBuf.length !== expBuf.length) return null;
  if (!crypto.timingSafeEqual(sigBuf, expBuf)) return null;

  try {
    const parsed = JSON.parse(
      Buffer.from(encoded, "base64url").toString("utf8")
    ) as T;
    if (!parsed || typeof parsed.exp !== "number" || Date.now() > parsed.exp) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function signSession(payload: SessionPayload): string {
  return signPayload(payload);
}

export function verifySession(token: string | undefined): SessionPayload | null {
  return verifySignedPayload<SessionPayload>(token);
}

export function signApprovalToken(
  accountId: string,
  ttlMs = 7 * 24 * 60 * 60 * 1000
): string {
  const payload: ApprovalTokenPayload = {
    purpose: "approve_registration",
    accountId,
    exp: Date.now() + ttlMs,
  };
  return signPayload(payload);
}

export function verifyApprovalToken(
  token: string | undefined
): ApprovalTokenPayload | null {
  const parsed = verifySignedPayload<ApprovalTokenPayload>(token);
  if (
    parsed &&
    parsed.purpose === "approve_registration" &&
    typeof parsed.accountId === "string" &&
    parsed.accountId.length > 0
  ) {
    return parsed;
  }
  return null;
}

export function getAccountStatus(
  account: Pick<Account, "active" | "status">
): AccountStatus {
  if (
    account.status === "pending" ||
    account.status === "active" ||
    account.status === "disabled"
  ) {
    return account.status;
  }
  return account.active ? "active" : "disabled";
}

export function isAccountActive(
  account: Pick<Account, "active" | "status">
): boolean {
  return getAccountStatus(account) === "active" && account.active;
}

export function isLearnerSessionValidForAccount(
  session: LearnerSessionPayload,
  account: Account
): boolean {
  if (account.id !== session.accountId) return false;
  if (!isAccountActive(account)) return false;
  const accountVer = account.sessionVersion ?? 1;
  const sessionVer = session.sessionVersion ?? 1;
  return sessionVer === accountVer;
}

export async function getLearnerSession(): Promise<LearnerSessionPayload | null> {
  const store = await cookies();
  const raw = store.get(LEARNER_COOKIE)?.value;
  const payload = verifySession(raw);
  if (payload && payload.role === "learner") return payload;
  return null;
}

export async function getAdminSession(): Promise<AdminSessionPayload | null> {
  const store = await cookies();
  const raw = store.get(ADMIN_COOKIE)?.value;
  const payload = verifySession(raw);
  if (payload && payload.role === "admin") return payload;
  return null;
}

export function getAdminPassword(): string {
  return process.env.ADMIN_PASSWORD?.trim() || "admin1234";
}

/**
 * Constant-time string comparison using SHA-256 digests so length differences
 * never leak timing information.
 */
export function verifySecretString(provided: string, expected: string): boolean {
  if (!provided || !expected) return false;
  const a = crypto.createHash("sha256").update(provided, "utf8").digest();
  const b = crypto.createHash("sha256").update(expected, "utf8").digest();
  return crypto.timingSafeEqual(a, b);
}

export function generateAccessCode(name: string): string {
  const clean = name
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-zA-Z0-9]/g, "")
    .toUpperCase()
    .slice(0, 5);
  const prefix = clean || "KID";
  const num = crypto.randomInt(1000, 9999);
  return `${prefix}-${num}`;
}

export function generateUniqueAccessCode(
  name: string,
  existingAccounts: Account[],
  excludeAccountId?: string
): string {
  const used = new Set(
    existingAccounts
      .filter((a) => a.id !== excludeAccountId && a.accessCode)
      .map((a) => a.accessCode.trim().toUpperCase())
  );
  let code = generateAccessCode(name);
  let guard = 0;
  while (used.has(code) && guard < 100) {
    code = generateAccessCode(name);
    guard += 1;
  }
  return code;
}
