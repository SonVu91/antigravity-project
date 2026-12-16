import { NextResponse } from "next/server";
import { formatVnTime } from "@/lib/agent/brain";
import { verifyCronOrQStashAuth } from "@/lib/agent/qstash";
import { listJobs, listTasks, listWorkers, logAudit } from "@/lib/db/repository";
import { getPrimaryBossChatId, sendTelegramMessage } from "@/lib/telegram/client";

export const maxDuration = 60;

async function runDailyBrief(request: Request) {
  if (!verifyCronOrQStashAuth(request)) {
    return NextResponse.json({ ok: false, error: "Unauthorized" }, { status: 401 });
  }

  const targetChat = getPrimaryBossChatId();
  if (!targetChat) {
    return NextResponse.json({ ok: false, error: "No TELEGRAM_ALLOWED_USER_IDS configured" }, { status: 200 });
  }

  const [workers, openTasks, recentJobs] = await Promise.all([
    listWorkers(),
    listTasks("open", 10),
    listJobs(10),
  ]);

  const waitingApproval = recentJobs.filter((j) => j.status === "WAITING_APPROVAL").length;
  const queued = recentJobs.filter((j) => j.status === "QUEUED").length;
  const onlinePcs = workers.filter((w) => w.isOnline).map((w) => w.displayName);

  const taskLines =
    openTasks.length === 0
      ? "• Hôm nay chưa có nhắc việc nào tồn đọng."
      : openTasks
          .slice(0, 6)
          .map((t) => `• #${t.id} [${t.projectTag}] ${t.title} (${formatVnTime(t.remindAt ?? t.dueAt)})`)
          .join("\n");

  const text =
    `☀️ **BẢN TIN SÁNG TỪ EM LAN (CLOUD 24/24)**\n\n` +
    `📋 **Việc đang mở (${openTasks.length}):**\n${taskLines}\n\n` +
    `📦 **Hàng đợi PC:** ${waitingApproval} lệnh chờ anh duyệt • ${queued} lệnh chờ PC bật\n` +
    `💻 **PC đang Online:** ${onlinePcs.length > 0 ? onlinePcs.join(", ") : "Chưa có máy nào bật"}\n\n` +
    `Chúc anh một ngày làm việc hiệu quả! Cần em sắp xếp gì anh cứ nhắn hoặc gửi voice nhé.`;

  const sent = await sendTelegramMessage({ chatId: targetChat, text });
  await logAudit({ actor: "schedule", action: "daily_brief", detail: { ok: sent.ok } });

  return NextResponse.json({ ok: sent.ok });
}

export async function POST(request: Request) {
  return runDailyBrief(request);
}

export async function GET(request: Request) {
  return runDailyBrief(request);
}
