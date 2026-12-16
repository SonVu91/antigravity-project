import { NextResponse } from "next/server";
import { z } from "zod";
import {
  createTask,
  insertZaloMessage,
  listZaloBlacklist,
  logAudit,
} from "@/lib/db/repository";
import { getPrimaryBossChatId, sendTelegramMessage } from "@/lib/telegram/client";
import {
  classifyZaloMessageFast,
  computeZaloDedupHash,
  evaluateZaloPrivacyAndNoise,
  normalizeZaloText,
  verifyZaloIngestAuth,
} from "@/lib/zalo/filter";

const IngestSchema = z.object({
  source: z.enum(["android", "chrome_ext", "zalo_pc", "manual"]).default("android"),
  chatTitle: z.string().min(1).max(200),
  senderName: z.string().max(120).optional().default(""),
  content: z.string().min(1).max(3000),
  timestampMs: z.number().int().positive().optional(),
});

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "https://chat.zalo.me",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization",
};

export async function OPTIONS() {
  return new NextResponse(null, { status: 204, headers: CORS_HEADERS });
}

export async function POST(request: Request) {
  if (!verifyZaloIngestAuth(request)) {
    return NextResponse.json(
      { ok: false, error: "Unauthorized Zalo ingest token" },
      { status: 401, headers: CORS_HEADERS },
    );
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: "Invalid JSON" }, { status: 400, headers: CORS_HEADERS });
  }

  const parsed = IngestSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json(
      { ok: false, error: parsed.error.flatten() },
      { status: 400, headers: CORS_HEADERS },
    );
  }

  const { source, chatTitle, senderName, content, timestampMs } = parsed.data;
  const blacklistRows = await listZaloBlacklist();
  const filter = evaluateZaloPrivacyAndNoise({
    chatTitle,
    senderName,
    content,
    blacklistPatterns: blacklistRows.map((b) => b.pattern),
  });

  if (!filter.accepted) {
    // Hard drop: NEVER persist sensitive OTP/bank/blacklisted/chitchat messages
    return NextResponse.json(
      { ok: true, accepted: false, dropReason: filter.dropReason },
      { status: 200, headers: CORS_HEADERS },
    );
  }

  const dedupHash = computeZaloDedupHash(chatTitle, content, timestampMs ?? Date.now());
  const triage = classifyZaloMessageFast({ chatTitle, senderName, content });

  // Insert first with dedup hash so Android + Chrome Extension never create duplicate tasks/alerts
  const stored = await insertZaloMessage({
    dedupHash,
    source,
    chatTitle,
    senderName,
    content: normalizeZaloText(content),
    category: triage.category,
    priority: triage.priority,
    summary: triage.summary,
    notifiedAt: triage.shouldNotifyNow ? new Date() : null,
  });

  if (!stored) {
    return NextResponse.json(
      { ok: true, accepted: true, duplicate: true },
      { status: 200, headers: CORS_HEADERS },
    );
  }

  let taskId: number | null = null;
  const bossChatId = getPrimaryBossChatId();

  if (triage.createActionItem) {
    const createdTask = await createTask({
      title: triage.summary,
      notes: `Nguồn Zalo (${source}) • Phân loại: ${triage.category}`,
      projectTag: "zalo",
      createdByChatId: bossChatId || "zalo",
    });
    taskId = createdTask.id;
  }

  if (triage.shouldNotifyNow && bossChatId) {
    const icon =
      triage.category === "URGENT"
        ? "🚨"
        : triage.category === "TASK"
          ? "📌"
          : "📐";
    const label =
      triage.category === "URGENT"
        ? "TIN KHẨN TỪ ZALO"
        : triage.category === "TASK"
          ? "ĐẦU MỤC VIỆC MỚI TỪ ZALO"
          : "YÊU CẦU / PHƯƠNG ÁN TỪ ZALO";

    const alertText =
      `${icon} **${label}**${taskId ? ` (#${taskId})` : ""}\n` +
      `• ${triage.summary}\n` +
      `_(Em Lan chỉ ghi nhớ & báo anh — chưa tự xử lý. Cần giao MỘC/MAI anh nhắn em nhé!)_`;

    const buttons = taskId
      ? [
          [
            { text: `✅ Đã xong #${taskId}`, callback_data: `done_task:${taskId}` },
            { text: `🗑️ Bỏ qua #${taskId}`, callback_data: `dismiss_task:${taskId}` },
          ],
        ]
      : undefined;

    await sendTelegramMessage({ chatId: bossChatId, text: alertText, buttons });
  }

  await logAudit({
    actor: `zalo:${source}`,
    action: "zalo_ingested",
    targetType: "zalo_message",
    targetId: String(stored.id),
    detail: { category: triage.category, taskId, notified: triage.shouldNotifyNow },
  });

  return NextResponse.json(
    {
      ok: true,
      accepted: true,
      duplicate: false,
      messageId: stored.id,
      category: triage.category,
      taskId,
      notified: triage.shouldNotifyNow,
    },
    { status: 200, headers: CORS_HEADERS },
  );
}
