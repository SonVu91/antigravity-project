import { NextResponse } from "next/server";
import { z } from "zod";
import {
  createTask,
  insertZaloMessage,
  listZaloBlacklist,
  logAudit,
} from "@/lib/db/repository";
import { getPrimaryBossChatId, sendTelegramMessage, type InlineButton } from "@/lib/telegram/client";
import {
  classifyZaloMessageFast,
  computeZaloDedupHash,
  evaluateZaloPrivacyAndNoise,
  normalizeZaloText,
  verifyZaloIngestAuth,
} from "@/lib/zalo/filter";
import { summarizeZaloTranscriptWithAI } from "@/lib/zalo/summarizer";

const SingleIngestSchema = z.object({
  mode: z.literal("single").optional(),
  source: z.enum(["android", "chrome_ext", "zalo_pc", "manual"]).default("android"),
  chatTitle: z.string().min(1).max(200),
  senderName: z.string().max(120).optional().default(""),
  content: z.string().min(1).max(3000),
  timestampMs: z.number().int().positive().optional(),
});

const HistoryBackfillSchema = z.object({
  mode: z.literal("history_backfill"),
  source: z.enum(["android", "chrome_ext", "zalo_pc", "manual"]).default("chrome_ext"),
  chatTitle: z.string().min(1).max(200),
  forceResummarize: z.boolean().optional().default(true),
  messages: z
    .array(
      z.object({
        senderName: z.string().max(120).optional().default(""),
        timeLabel: z.string().max(60).optional().default(""),
        content: z.string().min(1).max(3000),
        timestampMs: z.number().int().positive().optional(),
      }),
    )
    .min(1)
    .max(100),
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

  const blacklistRows = await listZaloBlacklist();
  const blacklistPatterns = blacklistRows.map((b) => b.pattern);
  const bossChatId = getPrimaryBossChatId();

  // Branch A: History Backfill Batch Mode (1 single consolidated Telegram summary, zero spam!)
  if (typeof body === "object" && body !== null && (body as { mode?: string }).mode === "history_backfill") {
    const parsedBatch = HistoryBackfillSchema.safeParse(body);
    if (!parsedBatch.success) {
      return NextResponse.json(
        { ok: false, error: parsedBatch.error.flatten() },
        { status: 400, headers: CORS_HEADERS },
      );
    }

    const { source, chatTitle, messages, forceResummarize } = parsedBatch.data;
    let storedCount = 0;
    let droppedCount = 0;
    let duplicateCount = 0;
    const transcriptForAi: Array<{
      chatTitle: string;
      senderName: string;
      timeLabel: string;
      content: string;
    }> = [];

    for (const item of messages) {
      const filter = evaluateZaloPrivacyAndNoise({
        chatTitle,
        senderName: item.senderName,
        content: item.content,
        blacklistPatterns,
      });
      if (!filter.accepted) {
        droppedCount += 1;
        continue;
      }

      const cleanContent = normalizeZaloText(item.content);
      transcriptForAi.push({
        chatTitle,
        senderName: item.senderName || "",
        timeLabel: item.timeLabel || "",
        content: cleanContent,
      });

      const dedupHash = computeZaloDedupHash(chatTitle, cleanContent, item.timestampMs ?? Date.now());
      const triage = classifyZaloMessageFast({
        chatTitle,
        senderName: item.senderName,
        content: cleanContent,
      });

      const stored = await insertZaloMessage({
        dedupHash,
        source,
        chatTitle,
        senderName: item.senderName,
        content: cleanContent,
        category: triage.category,
        priority: triage.priority,
        summary: item.timeLabel ? `[${item.timeLabel}] ${triage.summary}` : triage.summary,
        notifiedAt: new Date(),
        digestedAt: new Date(),
      });

      if (!stored) {
        duplicateCount += 1;
      } else {
        storedCount += 1;
      }
    }

    const createdActionItems: Array<{ id: number; title: string; timeLabel: string; priority: string }> = [];
    let designNotes: Array<{ note: string; time_label?: string | null }> = [];

    if (transcriptForAi.length > 0 && (storedCount > 0 || forceResummarize)) {
      const aiRes = await summarizeZaloTranscriptWithAI(chatTitle, transcriptForAi);
      designNotes = aiRes.summary.design_notes;

      for (const act of aiRes.summary.action_items.slice(0, 8)) {
        const timeTag = act.time_label ? `[${act.time_label}] ` : "";
        const whoTag = act.who ? ` (${act.who})` : "";
        const fullTitle = `[${chatTitle}] ${timeTag}${act.title}${whoTag}`.slice(0, 280);
        const createdTask = await createTask({
          title: fullTitle,
          notes: `AI tổng hợp lịch sử Zalo (${source})`,
          projectTag: "zalo",
          createdByChatId: bossChatId || "zalo",
        });
        createdActionItems.push({
          id: createdTask.id,
          title: `${timeTag}${act.title}${whoTag}`,
          timeLabel: act.time_label || "",
          priority: act.priority || "normal",
        });
      }
    }

    if (bossChatId && transcriptForAi.length > 0) {
      const itemLines =
        createdActionItems.length > 0
          ? createdActionItems
              .map((it) => `• **#${it.id}** ${it.priority === "high" ? "🔴 " : ""}${it.title}`)
              .join("\n")
          : "• Không có đầu mục việc khẩn mới.";

      const noteLines =
        designNotes.length > 0
          ? `\n\n📝 **Lưu ý thiết kế & kỹ thuật (${designNotes.length}):**\n` +
            designNotes
              .slice(0, 10)
              .map((n) => `• ${n.time_label ? `[${n.time_label}] ` : ""}${n.note}`)
              .join("\n")
          : "";

      const summaryText =
        `📜 **TỔNG HỢP THÔNG MINH LỊCH SỬ ZALO: ${chatTitle}**\n` +
        `• Phân tích: **${transcriptForAi.length}** tin có ích (mới: ${storedCount}, trùng: ${duplicateCount}, lọc nhiễu: ${droppedCount})\n\n` +
        `📌 **Đầu mục việc & ưu tiên (${createdActionItems.length}):**\n${itemLines}` +
        `${noteLines}\n\n` +
        `_(Em Lan đã đọc liền mạch toàn bộ ngữ cảnh & lưu ghi nhớ — anh bấm nút bên dưới để chốt xong hoặc bỏ qua mục không quan trọng nhé!)_`;

      const buttons: InlineButton[][] = createdActionItems.slice(0, 4).map((it) => [
        { text: `✅ Xong #${it.id}`, callback_data: `done_task:${it.id}` },
        { text: `🗑️ Bỏ qua #${it.id}`, callback_data: `dismiss_task:${it.id}` },
      ]);

      await sendTelegramMessage({
        chatId: bossChatId,
        text: summaryText,
        buttons: buttons.length > 0 ? buttons : undefined,
      });
    }

    await logAudit({
      actor: `zalo:${source}`,
      action: "zalo_history_backfill",
      detail: {
        chatTitle,
        storedCount,
        droppedCount,
        duplicateCount,
        actionItems: createdActionItems.length,
        designNotes: designNotes.length,
      },
    });

    return NextResponse.json(
      {
        ok: true,
        mode: "history_backfill",
        storedCount,
        droppedCount,
        duplicateCount,
        actionItemsCount: createdActionItems.length,
        designNotesCount: designNotes.length,
      },
      { status: 200, headers: CORS_HEADERS },
    );
  }

  // Branch B: Single Real-Time Message Mode
  const parsed = SingleIngestSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json(
      { ok: false, error: parsed.error.flatten() },
      { status: 400, headers: CORS_HEADERS },
    );
  }

  const { source, chatTitle, senderName, content, timestampMs } = parsed.data;
  const filter = evaluateZaloPrivacyAndNoise({
    chatTitle,
    senderName,
    content,
    blacklistPatterns,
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

  // Insert first with dedup hash so Android + Chrome Extension + Zalo PC never create duplicate tasks/alerts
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
