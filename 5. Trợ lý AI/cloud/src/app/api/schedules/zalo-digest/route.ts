import { NextResponse } from "next/server";
import { verifyCronOrQStashAuth } from "@/lib/agent/qstash";
import {
  listTasks,
  listUndigestedZaloMessages,
  logAudit,
  markZaloMessagesDigested,
} from "@/lib/db/repository";
import { getPrimaryBossChatId, sendTelegramMessage, type InlineButton } from "@/lib/telegram/client";

export const maxDuration = 60;

async function runZaloDigest(request: Request) {
  if (!verifyCronOrQStashAuth(request)) {
    return NextResponse.json({ ok: false, error: "Unauthorized" }, { status: 401 });
  }

  const bossChatId = getPrimaryBossChatId();
  if (!bossChatId) {
    return NextResponse.json({ ok: false, error: "No boss chat ID configured" }, { status: 200 });
  }

  const [newMessages, allTasks] = await Promise.all([
    listUndigestedZaloMessages(30),
    listTasks("all", 30),
  ]);

  const openZaloTasks = allTasks.filter((t) => t.status === "open" && t.projectTag === "zalo");
  const openOtherTasks = allTasks.filter((t) => t.status === "open" && t.projectTag !== "zalo");
  const recentlyDoneCount = allTasks.filter((t) => t.status === "done").length;

  // Skip noisy empty digest if truly nothing new AND no open items
  if (newMessages.length === 0 && openZaloTasks.length === 0 && openOtherTasks.length === 0) {
    return NextResponse.json({ ok: true, skipped: "nothing_to_report" });
  }

  const vnHour = Number(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: process.env.APP_TIMEZONE?.trim() || "Asia/Ho_Chi_Minh",
      hour: "2-digit",
      hour12: false,
    }).format(new Date()),
  );
  const slotLabel = vnHour < 11 ? "07:00 SÁNG" : "13:00 TRƯA";

  const openLines =
    openZaloTasks.length > 0
      ? openZaloTasks
          .slice(0, 8)
          .map((t) => `• **#${t.id}** ${t.title}`)
          .join("\n")
      : "• Không còn đầu mục Zalo nào tồn đọng.";

  const noteMsgs = newMessages.filter((m) => m.category === "NOTE").slice(0, 6);
  const noteLines =
    noteMsgs.length > 0
      ? `\n\n📝 **Ghi chú mới từ Zalo (${noteMsgs.length}):**\n` +
        noteMsgs.map((m) => `• ${m.summary}`).join("\n")
      : "";

  const otherLine =
    openOtherTasks.length > 0
      ? `\n\n📋 **Việc khác đang mở:** ${openOtherTasks.length} đầu mục (gõ \`/tasks\` để xem chi tiết).`
      : "";

  const text =
    `💬 **TỔNG HỢP ZALO & RÀ ĐẦU MỤC (${slotLabel})**\n` +
    `• Tin Zalo mới ghi nhận: **${newMessages.length}** | Đã hoàn thành gần đây: **${recentlyDoneCount}**\n\n` +
    `📌 **Đầu mục việc Zalo chưa xong (${openZaloTasks.length}):**\n${openLines}` +
    `${noteLines}${otherLine}\n\n` +
    `_Anh bấm nút bên dưới để chốt xong hoặc bỏ qua đầu mục không quan trọng nhé!_`;

  // Provide quick 1-tap buttons for up to 3 top open Zalo tasks
  const buttons: InlineButton[][] = openZaloTasks.slice(0, 3).map((t) => [
    { text: `✅ Xong #${t.id}`, callback_data: `done_task:${t.id}` },
    { text: `🗑️ Bỏ qua #${t.id}`, callback_data: `dismiss_task:${t.id}` },
  ]);

  const sent = await sendTelegramMessage({
    chatId: bossChatId,
    text,
    buttons: buttons.length > 0 ? buttons : undefined,
  });

  if (sent.ok && newMessages.length > 0) {
    await markZaloMessagesDigested(newMessages.map((m) => m.id));
  }

  await logAudit({
    actor: "schedule",
    action: "zalo_digest",
    detail: { slotLabel, newMessages: newMessages.length, openZaloTasks: openZaloTasks.length, ok: sent.ok },
  });

  return NextResponse.json({
    ok: sent.ok,
    slotLabel,
    newMessages: newMessages.length,
    openZaloTasks: openZaloTasks.length,
  });
}

export async function POST(request: Request) {
  return runZaloDigest(request);
}

export async function GET(request: Request) {
  return runZaloDigest(request);
}
