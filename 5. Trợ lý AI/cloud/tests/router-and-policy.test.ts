import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  extractContextKeywords,
  extractJsonObject,
  formatWorkerLearningSnippet,
  hasFakeJobClaim,
  isBotStatusQuery,
  isEmergencyStopCommand,
  isPureDiscussionQuery,
  parsePlannedAction,
  shouldExecutePcJob,
  shouldPreferFastModel,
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
import { buildWorkerHeartbeatUpdateSet } from "@/lib/db/repository";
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
  it("blocks forbidden security paths and wallet secrets with specific matchedRule", () => {
    const winRes = evaluateJobPolicy({ jobType: "scan_projects", payload: { path: "C:\\Windows\\System32" } });
    expect(winRes.riskLevel).toBe("FORBIDDEN");
    expect(winRes.matchedRule).toContain("C:/Windows");

    const appDataRes = evaluateJobPolicy({
      jobType: "orchestrator_readonly",
      payload: { instruction: "Liệt kê C:\\Users\\Admin\\AppData\\Local\\Temp" },
    });
    expect(appDataRes.riskLevel).toBe("FORBIDDEN");
    expect(appDataRes.matchedRule).toContain("/AppData/");

    const walletRes = evaluateJobPolicy({ jobType: "read_summary", payload: { file: "wallets/root.xprv" } });
    expect(walletRes.riskLevel).toBe("FORBIDDEN");
    expect(walletRes.matchedRule).toBeTruthy();

    const envRes = evaluateJobPolicy({ jobType: "read_summary", payload: { file: ".env.local" } });
    expect(envRes.riskLevel).toBe("FORBIDDEN");
    expect(envRes.matchedRule).toContain(".env");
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

  it("suppresses accidental PC jobs for pure discussion queries while allowing explicit PC requests", () => {
    // Exact regression case from user screenshot
    expect(isPureDiscussionQuery("triển khai có ảnh hưởng đến việc học của 2 em ko lan")).toBe(true);
    expect(isPureDiscussionQuery("cái này có nên làm bây giờ không em?")).toBe(true);
    expect(isPureDiscussionQuery("tại sao hôm nay bot chậm thế")).toBe(true);

    // Explicit PC action requests phrased politely as questions MUST still be allowed
    expect(isPureDiscussionQuery("em kiểm tra giúp anh thư mục D:\\DuAn được không?")).toBe(false);
    expect(isPureDiscussionQuery("dọn file tạm trên PC-CONG-TY giúp anh")).toBe(false);
    expect(isPureDiscussionQuery("bảo Mộc quét lại dự án nhà anh Hùng")).toBe(false);
  });

  it("routes complex/work queries to Smart models and extracts entity keywords & worker learning summary", () => {
    expect(shouldPreferFastModel("ok em", false)).toBe(true);
    expect(shouldPreferFastModel("Chào Lan", false)).toBe(true);
    expect(shouldPreferFastModel("triển khai có ảnh hưởng đến việc học của 2 em ko lan", false)).toBe(false);
    expect(shouldPreferFastModel("bên nhà anh Hùng sao rồi?", false)).toBe(false);

    const kws = extractContextKeywords("bên nhà anh Hùng chốt tủ bếp hôm qua sao rồi em?");
    expect(kws).toContain("hùng");
    expect(kws).toContain("bếp");

    const learningText = formatWorkerLearningSnippet({
      learning_summary: {
        total_cataloged: 42,
        deep_learned_count: 15,
        recent_projects: ["Villa Ecopark", "Tủ bếp Anh Hùng"],
      },
    });
    expect(learningText).toContain("15/42");
    expect(learningText).toContain("Villa Ecopark");

    const multi = parsePlannedAction(
      JSON.stringify({
        reply: "Dạ em đã nhớ quy tắc và đặt lịch nhắc cho anh rồi ạ.",
        action: "create_task",
        task: { title: "Gọi anh Hùng chốt bản vẽ", project_tag: "interior" },
        rule: { content: "Luôn gửi bản 2D trước khi dựng 3D cho khách mới", category: "interior" },
        clarify_pc_job: {
          target_worker: "PC-CONG-TY",
          job_type: "scan_projects",
          title: "Quét thư mục nhà anh Hùng",
          instruction: "Tìm các file SKP liên quan nhà anh Hùng",
        },
      }),
    );
    expect(multi.task?.title).toBe("Gọi anh Hùng chốt bản vẽ");
    expect(multi.rule?.content).toContain("2D");
    expect(multi.clarify_pc_job?.job_type).toBe("scan_projects");
  });

  it("preserves worker capabilities when poll/complete omits capabilities", () => {
    const pollSet = buildWorkerHeartbeatUpdateSet({
      workerId: "PC-CONG-TY",
      displayName: "PC-CONG-TY",
      activeJobId: null,
    });
    expect("capabilities" in pollSet).toBe(false);

    const hbSet = buildWorkerHeartbeatUpdateSet({
      workerId: "PC-CONG-TY",
      capabilities: { gpu: "GTX 1060", learning_summary: { total_cataloged: 64 } },
    });
    expect(hbSet.capabilities).toEqual({
      gpu: "GTX 1060",
      learning_summary: { total_cataloged: 64 },
    });
  });

  it("excludes deprecated Cerebras/Mistral from Cloud LLM chain and enforces fail-closed webhook secret in production", () => {
    process.env.GEMINI_API_KEYS = "gkey";
    process.env.GROQ_API_KEY = "groqkey";
    process.env.CEREBRAS_API_KEY = "legacy_cerebras";
    process.env.MISTRAL_API_KEY = "legacy_mistral";
    process.env.OPENROUTER_API_KEY = "orkey";

    const ids = buildProviderChain(false, false).map((p) => p.id);
    expect(ids).not.toContain("cerebras-free");
    expect(ids).not.toContain("mistral-free");
    expect(ids).toContain("openrouter-free");

    delete process.env.TELEGRAM_WEBHOOK_SECRET;
    (process.env as Record<string, string | undefined>).NODE_ENV = "production";
    expect(verifyTelegramWebhookSecret(null)).toBe(false);
    expect(verifyTelegramWebhookSecret("anything")).toBe(false);

    process.env.TELEGRAM_WEBHOOK_SECRET = "prod-secret-123456";
    expect(verifyTelegramWebhookSecret("prod-secret-123456")).toBe(true);
    expect(verifyTelegramWebhookSecret("wrong")).toBe(false);
  });

  it("never leaks raw JSON when LLM output is truncated mid-response and catches bot status queries", () => {
    const truncated = '{\n  "reply": "Dạ anh, em Lan xin báo cáo:\\n- **Tiến độ:** 0/64 mẫu.\\n\\nAnh có muốn';
    const parsed = parsePlannedAction(truncated);
    expect(parsed.action).toBe("reply_only");
    expect(parsed.reply).not.toContain('"reply"');
    expect(parsed.reply).toContain("Dạ anh, em Lan xin báo cáo:");

    expect(isBotStatusQuery("tình hình hiện tại của 2 em Mộc và Mai sao rồi")).toBe(true);
  });

  it("allows clean_temp as CONFIRM_REQUIRED while still blocking non-temp C:/Windows or AppData paths", () => {
    const okClean = evaluateJobPolicy({
      jobType: "clean_temp",
      title: "Dọn dẹp file rác ổ C",
      payload: { instruction: "Dọn C:\\Windows\\Temp và AppData\\Local\\Temp" },
    });
    expect(okClean.riskLevel).toBe("CONFIRM_REQUIRED");

    const badSystem = evaluateJobPolicy({
      jobType: "clean_temp",
      title: "Xóa System32",
      payload: { instruction: "Xóa C:\\Windows\\System32" },
    });
    expect(badSystem.riskLevel).toBe("FORBIDDEN");

    const badRoaming = evaluateJobPolicy({
      jobType: "clean_temp",
      title: "Xóa AppData Roaming",
      payload: { instruction: "Xóa C:\\Users\\Admin\\AppData\\Roaming\\Secret" },
    });
    expect(badRoaming.riskLevel).toBe("FORBIDDEN");
  });

  it("supports multi-action pc_job alongside save_rule and detects fake job claims", () => {
    const multiRuleAndJob = parsePlannedAction(
      JSON.stringify({
        reply: "Dạ em đã lưu quy tắc và đẩy lệnh tìm xóa cafe.skp rồi ạ.",
        action: "save_rule",
        rule: { content: "Bỏ qua file 3ds Max khi học mẫu", category: "interior" },
        pc_job: {
          target_worker: "PC-CONG-TY",
          job_type: "delete_files",
          title: "Tìm và xóa cafe.skp",
          instruction: "Tìm và xóa file cafe.skp",
        },
      }),
    );
    expect(shouldExecutePcJob(multiRuleAndJob)).toBe(true);
    expect(isPureDiscussionQuery("em chưa xóa file cafe cho anh à")).toBe(false);
    expect(hasFakeJobClaim("Em đã lệnh cho Mộc tìm và xóa file cafe.skp rồi ạ. Anh bấm duyệt trên Telegram giúp em nhé.")).toBe(true);
    expect(hasFakeJobClaim("Dạ em đã ghi nhớ quy tắc mới rồi ạ.")).toBe(false);
  });
});
