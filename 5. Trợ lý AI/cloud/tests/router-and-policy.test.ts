import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  extractJsonObject,
  isBotStatusQuery,
  isEmergencyStopCommand,
  parsePlannedAction,
  userExplicitlyNamedTaskId,
} from "@/lib/agent/brain";
import { evaluateJobPolicy } from "@/lib/agent/policy";
import { createSessionToken, verifySessionToken } from "@/lib/auth/session";
import {
  buildProviderChain,
  generateWithPool,
  resetMemoryCooldownsForTest,
  type LLMProviderConfig,
} from "@/lib/llm/router";
import {
  isAuthorizedTelegramSender,
  splitTelegramText,
  verifyTelegramWebhookSecret,
} from "@/lib/telegram/client";
import { verifyWorkerAuth } from "@/lib/worker/auth";

const ORIGINAL_ENV = { ...process.env };

beforeEach(() => {
  process.env = { ...ORIGINAL_ENV };
  resetMemoryCooldownsForTest();
});

afterEach(() => {
  process.env = { ...ORIGINAL_ENV };
});

describe("5-Tier LLM Router & Circuit Breaker", () => {
  it("builds multi-key Gemini + Groq + OpenRouter + Paid chain in tier order", () => {
    process.env.GEMINI_API_KEYS = "gkey1,gkey2";
    process.env.GROQ_API_KEY = "groqkey";
    process.env.OPENROUTER_API_KEY = "orkey";
    process.env.PAID_FALLBACK_API_KEY = "paidkey";

    const chain = buildProviderChain(false, false);
    expect(chain.map((p) => p.id)).toEqual([
      "gemini-lite-1",
      "gemini-smart-1",
      "gemini-lite-2",
      "gemini-smart-2",
      "groq-smart",
      "groq-fast",
      "openrouter-free",
      "paid-fallback",
    ]);
    expect(chain[0].tier).toBe(1);
    expect(chain[4].tier).toBe(2);
    expect(chain[6].tier).toBe(3);
    expect(chain[7].tier).toBe(4);
  });

  it("fails over immediately on 429 and skips cooling provider on next call", async () => {
    const providers: LLMProviderConfig[] = [
      { id: "p1", tier: 1, label: "P1", baseUrl: "https://p1.test", apiKey: "k1", model: "m1" },
      { id: "p2", tier: 2, label: "P2", baseUrl: "https://p2.test", apiKey: "k2", model: "m2" },
    ];

    const calledUrls: string[] = [];
    const mockFetch: typeof fetch = async (input) => {
      const url = String(input);
      calledUrls.push(url);
      if (url.startsWith("https://p1.test")) {
        return new Response("Rate limit exceeded", { status: 429 });
      }
      return new Response(
        JSON.stringify({ choices: [{ message: { content: "Xin chào anh, em Lan đây!" } }] }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    };

    const res1 = await generateWithPool(
      { messages: [{ role: "user", content: "Chào Lan" }] },
      providers,
      mockFetch,
    );
    expect(res1.ok).toBe(true);
    expect(res1.providerId).toBe("p2");
    expect(res1.fallbackUsed).toBe(true);
    expect(calledUrls.length).toBe(2);

    // Second call should bypass p1 (cooling down) and hit p2 directly!
    calledUrls.length = 0;
    const res2 = await generateWithPool(
      { messages: [{ role: "user", content: "Lần 2" }] },
      providers,
      mockFetch,
    );
    expect(res2.ok).toBe(true);
    expect(res2.providerId).toBe("p2");
    expect(calledUrls).toEqual(["https://p2.test/chat/completions"]);
  });

  it("returns Tier 5 deterministic fallback when all providers fail", async () => {
    const providers: LLMProviderConfig[] = [
      { id: "p1", tier: 1, label: "P1", baseUrl: "https://p1.test", apiKey: "k1", model: "m1" },
    ];
    const mockFetch: typeof fetch = async () => new Response("Quota exceeded", { status: 429 });
    const res = await generateWithPool(
      { messages: [{ role: "user", content: "Hi" }] },
      providers,
      mockFetch,
    );
    expect(res.ok).toBe(false);
    expect(res.tier).toBe(5);
    expect(res.providerId).toBe("deterministic-fallback");
  });
});

describe("Policy Guardrails", () => {
  it("blocks forbidden security paths and wallet secrets", () => {
    expect(
      evaluateJobPolicy({ jobType: "scan_projects", payload: { path: "C:\\Windows\\System32" } }).riskLevel,
    ).toBe("FORBIDDEN");
    expect(
      evaluateJobPolicy({ jobType: "read_summary", payload: { file: "wallets/root.xprv" } }).riskLevel,
    ).toBe("FORBIDDEN");
    expect(
      evaluateJobPolicy({ jobType: "read_summary", payload: { file: ".env.local" } }).riskLevel,
    ).toBe("FORBIDDEN");
  });

  it("requires confirmation for 3D mutations and trade actions", () => {
    expect(evaluateJobPolicy({ jobType: "build_3d", title: "Dựng tủ bếp" }).riskLevel).toBe(
      "CONFIRM_REQUIRED",
    );
    expect(evaluateJobPolicy({ jobType: "trade_action", title: "Dừng bot coin" }).riskLevel).toBe(
      "CONFIRM_REQUIRED",
    );
  });

  it("allows safe read-only and index sync jobs automatically", () => {
    expect(evaluateJobPolicy({ jobType: "sync_index", title: "Đồng bộ file" }).riskLevel).toBe(
      "SAFE_AUTO",
    );
  });
});

describe("Security: Worker Auth, Telegram Auth & Dashboard Session", () => {
  it("enforces per-machine worker tokens and fails closed when unset", () => {
    delete process.env.WORKER_AUTH_TOKENS;
    const reqUnset = new Request("https://lan.test/api/worker/poll", {
      headers: { Authorization: "Bearer anything" },
    });
    expect(verifyWorkerAuth(reqUnset, "PC-CONG-TY")).toBe(false);

    process.env.WORKER_AUTH_TOKENS = "PC-CONG-TY:secret_office,PC-O-NHA:secret_home";
    const reqOfficeOk = new Request("https://lan.test/api/worker/poll", {
      headers: { Authorization: "Bearer secret_office" },
    });
    const reqCrossMachine = new Request("https://lan.test/api/worker/poll", {
      headers: { Authorization: "Bearer secret_home" },
    });
    expect(verifyWorkerAuth(reqOfficeOk, "PC-CONG-TY")).toBe(true);
    expect(verifyWorkerAuth(reqCrossMachine, "PC-CONG-TY")).toBe(false);
  });

  it("validates Telegram allowlist fail-closed and webhook secret", () => {
    delete process.env.TELEGRAM_ALLOWED_USER_IDS;
    expect(isAuthorizedTelegramSender(12345, 12345)).toBe(false);

    process.env.TELEGRAM_ALLOWED_USER_IDS = "12345,-100999";
    expect(isAuthorizedTelegramSender(12345, 999)).toBe(true);
    expect(isAuthorizedTelegramSender(777, -100999)).toBe(true);
    expect(isAuthorizedTelegramSender(777, 888)).toBe(false);

    process.env.TELEGRAM_WEBHOOK_SECRET = "super-secret-webhook-token";
    expect(verifyTelegramWebhookSecret("super-secret-webhook-token")).toBe(true);
    expect(verifyTelegramWebhookSecret("wrong-token")).toBe(false);
    expect(verifyTelegramWebhookSecret(null)).toBe(false);
  });

  it("signs and verifies dashboard session tokens and rejects tampering/expiry", () => {
    process.env.DASHBOARD_SESSION_SECRET = "unit-test-secret-32-chars-minimum";
    const now = 1_700_000_000_000;
    const token = createSessionToken(now);
    expect(verifySessionToken(token, now + 1000)).toBe(true);
    expect(verifySessionToken(`${token}x`, now + 1000)).toBe(false);
    expect(verifySessionToken(token, now + 8 * 24 * 3600 * 1000)).toBe(false);
  });

  it("splits long Telegram replies cleanly and extracts fenced JSON", () => {
    const longText = "a".repeat(2500) + "\n" + "b".repeat(2500);
    const chunks = splitTelegramText(longText, 3800);
    expect(chunks.length).toBe(2);
    expect(chunks.every((c) => c.length <= 3800)).toBe(true);

    const extracted = extractJsonObject('```json\n{"reply":"OK","action":"reply_only"}\n```');
    expect(extracted).toEqual({ reply: "OK", action: "reply_only" });

    // Regression test: Gemini returns null for unused optional fields (task/rule/pc_job)
    const parsedNulls = parsePlannedAction(
      '{"reply":"Em đã sẵn sàng phục vụ anh!","action":"reply_only","task":null,"rule":null,"pc_job":null}',
    );
    expect(parsedNulls.action).toBe("reply_only");
    expect(parsedNulls.reply).toBe("Em đã sẵn sàng phục vụ anh!");

    // Second-layer safety: malformed sub-field still extracts reply instead of leaking raw JSON
    const parsedMalformedSub = parsePlannedAction(
      '{"reply":"Đã ghi nhận anh nhé!","action":"create_task","task":{"bad":123}}',
    );
    expect(parsedMalformedSub.reply).toBe("Đã ghi nhận anh nhé!");
    expect(parsedMalformedSub.action).toBe("reply_only");
  });

  it("enforces steel discipline guards (bot status, emergency stop, explicit task #ID lock)", () => {
    expect(isBotStatusQuery("2 em đang làm gì vậy lan")).toBe(true);
    expect(isBotStatusQuery("Mộc với Mai đang chạy gì thế")).toBe(true);
    expect(isBotStatusQuery("anh muốn dựng tủ bếp 4m")).toBe(false);

    expect(isEmergencyStopCommand("sao lại đã làm rồi. dừng lại hết cho anh nhé")).toBe(true);
    expect(isEmergencyStopCommand("hủy hết lệnh đi em")).toBe(true);
    expect(isEmergencyStopCommand("em bảo 2 em ấy tập trung học trước cho anh")).toBe(false);

    // Prevents accidental completion of Task #10 when Boss says "dừng lại hết"
    expect(userExplicitlyNamedTaskId("sao lại đã làm rồi. dừng lại hết cho anh nhé", 10)).toBe(false);
    expect(userExplicitlyNamedTaskId("Em bảo 2 em ấy tập trung học trước cho anh", 10)).toBe(false);
    expect(userExplicitlyNamedTaskId("chốt xong #10 giúp anh", 10)).toBe(true);
    expect(userExplicitlyNamedTaskId("đánh dấu xong mục 10", 10)).toBe(true);
    expect(userExplicitlyNamedTaskId("chốt xong #100", 10)).toBe(false);
  });
});
