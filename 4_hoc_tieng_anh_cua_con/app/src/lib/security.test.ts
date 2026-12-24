import { beforeEach, describe, expect, it } from "vitest";
import { verifySecretString } from "./auth";
import {
  checkRateLimit,
  getClientIp,
  resetRateLimitsForTest,
} from "./rate-limit";

describe("Security hardening helpers", () => {
  beforeEach(() => {
    resetRateLimitsForTest();
  });

  it("compares secrets in constant time and handles mismatched lengths safely", () => {
    expect(verifySecretString("super-secret-123", "super-secret-123")).toBe(true);
    expect(verifySecretString("super-secret-124", "super-secret-123")).toBe(false);
    expect(verifySecretString("short", "much-longer-secret")).toBe(false);
    expect(verifySecretString("", "non-empty")).toBe(false);
  });

  it("extracts client IP safely from x-forwarded-for and x-real-ip", () => {
    const req1 = new Request("https://example.com", {
      headers: { "x-forwarded-for": "203.0.113.5, 10.0.0.1" },
    });
    expect(getClientIp(req1)).toBe("203.0.113.5");

    const req2 = new Request("https://example.com", {
      headers: { "x-real-ip": "198.51.100.8" },
    });
    expect(getClientIp(req2)).toBe("198.51.100.8");

    const req3 = new Request("https://example.com");
    expect(getClientIp(req3)).toBe("unknown");
  });

  it("enforces sliding-window rate limits and returns retryAfterSec when exceeded", () => {
    const t0 = 1_000_000;
    expect(checkRateLimit("login:1.2.3.4", 2, 60_000, t0).allowed).toBe(true);
    expect(checkRateLimit("login:1.2.3.4", 2, 60_000, t0 + 1000).allowed).toBe(true);

    const blocked = checkRateLimit("login:1.2.3.4", 2, 60_000, t0 + 2000);
    expect(blocked.allowed).toBe(false);
    expect(blocked.retryAfterSec).toBeGreaterThan(0);

    // Allowed again after window expires
    expect(checkRateLimit("login:1.2.3.4", 2, 60_000, t0 + 61_000).allowed).toBe(true);
  });
});
