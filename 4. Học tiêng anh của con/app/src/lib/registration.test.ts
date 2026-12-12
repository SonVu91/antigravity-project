import { describe, expect, it } from "vitest";
import {
  generateUniqueAccessCode,
  getAccountStatus,
  isAccountActive,
  isLearnerSessionValidForAccount,
  signApprovalToken,
  verifyApprovalToken,
} from "./auth";
import { escapeHtml, getAppBaseUrl, sendAdminRegistrationNotification } from "./email";
import { checkRateLimit, resetRateLimitsForTest } from "./rate-limit";
import type { Account } from "./types";

function makeAccount(overrides: Partial<Account> = {}): Account {
  return {
    id: "acc_test_1",
    name: "Bé Minh",
    ageGroup: "6-8",
    defaultAvatar: "puppy",
    voiceOverride: null,
    accessCode: "MINH-4821",
    active: true,
    status: "active",
    email: "parent@example.com",
    sessionVersion: 1,
    interests: [],
    todayHint: "",
    createdAt: "2026-12-12T00:00:00Z",
    updatedAt: "2026-12-12T00:00:00Z",
    ...overrides,
  };
}

describe("Registration, Approval Tokens & Session Invalidation", () => {
  it("signs and verifies HMAC approval tokens and rejects tampered or expired tokens", () => {
    const token = signApprovalToken("acc_abc123", 60_000);
    const parsed = verifyApprovalToken(token);
    expect(parsed).toMatchObject({
      purpose: "approve_registration",
      accountId: "acc_abc123",
    });

    // Tampered
    expect(verifyApprovalToken(`${token}z`)).toBeNull();
    // Expired
    const expired = signApprovalToken("acc_abc123", -1000);
    expect(verifyApprovalToken(expired)).toBeNull();
  });

  it("resolves account status cleanly including legacy accounts without status field", () => {
    expect(getAccountStatus({ active: true })).toBe("active");
    expect(getAccountStatus({ active: false })).toBe("disabled");
    expect(getAccountStatus({ active: false, status: "pending" })).toBe(
      "pending"
    );
    expect(isAccountActive({ active: false, status: "pending" })).toBe(false);
    expect(isAccountActive({ active: true, status: "active" })).toBe(true);
  });

  it("invalidates learner session immediately when account is disabled or code is rotated (sessionVersion bumped)", () => {
    const activeAcc = makeAccount({ sessionVersion: 1, active: true, status: "active" });
    const sessionV1 = {
      role: "learner" as const,
      accountId: activeAcc.id,
      sessionVersion: 1,
      exp: Date.now() + 60_000,
    };

    expect(isLearnerSessionValidForAccount(sessionV1, activeAcc)).toBe(true);

    // Rotate code bumps sessionVersion to 2 -> old session v1 immediately rejected
    const rotatedAcc = makeAccount({ sessionVersion: 2 });
    expect(isLearnerSessionValidForAccount(sessionV1, rotatedAcc)).toBe(false);

    // Disabled account -> immediately rejected
    const disabledAcc = makeAccount({ active: false, status: "disabled" });
    expect(isLearnerSessionValidForAccount(sessionV1, disabledAcc)).toBe(false);

    // Pending account -> immediately rejected
    const pendingAcc = makeAccount({ active: false, status: "pending" });
    expect(isLearnerSessionValidForAccount(sessionV1, pendingAcc)).toBe(false);
  });

  it("generates unique access codes avoiding collisions", () => {
    const existing = [makeAccount({ id: "a1", accessCode: "MINH-1111" })];
    const code = generateUniqueAccessCode("Minh", existing);
    expect(code).toMatch(/^MINH-\d{4}$/);
    expect(code).not.toBe("MINH-1111");
  });

  it("enforces sliding-window rate limits correctly", () => {
    resetRateLimitsForTest();
    const t0 = 1_000_000;
    expect(checkRateLimit("k1", 2, 10_000, t0).allowed).toBe(true);
    expect(checkRateLimit("k1", 2, 10_000, t0 + 1000).allowed).toBe(true);
    const blocked = checkRateLimit("k1", 2, 10_000, t0 + 2000);
    expect(blocked.allowed).toBe(false);
    expect(blocked.retryAfterSec).toBeGreaterThan(0);

    // After window passes, allowed again
    expect(checkRateLimit("k1", 2, 10_000, t0 + 11_000).allowed).toBe(true);
  });

  it("escapes HTML safely in email templates and skips gracefully when SMTP is unconfigured", async () => {
    expect(escapeHtml(`<script>alert("x")</script>`)).toBe(
      "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;"
    );

    const prevUser = process.env.SMTP_GMAIL_USER;
    const prevPass = process.env.SMTP_GMAIL_APP_PASSWORD;
    delete process.env.SMTP_GMAIL_USER;
    delete process.env.SMTP_GMAIL_APP_PASSWORD;

    try {
      const res = await sendAdminRegistrationNotification({
        account: makeAccount({ status: "pending", active: false }),
        approvalUrl: "http://localhost:3000/admin/approve?token=test",
        adminUrl: "http://localhost:3000/admin",
      });
      expect(res.sent).toBe(false);
      expect(res.skipped).toBe(true);
    } finally {
      if (prevUser !== undefined) process.env.SMTP_GMAIL_USER = prevUser;
      if (prevPass !== undefined) process.env.SMTP_GMAIL_APP_PASSWORD = prevPass;
    }

    const prevBase = process.env.APP_BASE_URL;
    process.env.APP_BASE_URL = "https://demo.vercel.app/";
    try {
      expect(getAppBaseUrl()).toBe("https://demo.vercel.app");
    } finally {
      if (prevBase !== undefined) process.env.APP_BASE_URL = prevBase;
      else delete process.env.APP_BASE_URL;
    }
  });
});
