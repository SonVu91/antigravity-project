import { NextResponse } from "next/server";
import { formatVnTime } from "@/lib/agent/brain";
import { verifyCronOrQStashAuth } from "@/lib/agent/qstash";
import {
  listDueReminders,
  logAudit,
  markStaleWorkersOffline,
  markTaskReminded,
  requeueExpiredLeases,
} from "@/lib/db/repository";
import { getPrimaryBossChatId, sendTelegramMessage } from "@/lib/telegram/client";

export const maxDuration = 60;

async function runRemindersSweep(request: Request) {
  if (!verifyCronOrQStashAuth(request)) {
    return NextResponse.json({ ok: false, error: "Unauthorized" }, { status: 401 });
  }

  const [staleWorkers, requeuedJobs, dueTasks] = await Promise.all([
    markStaleWorkersOffline(),
    requeueExpiredLeases(),
    listDueReminders(new Date()),
  ]);

  let sentCount = 0;
  const fallbackChatId = getPrimaryBossChatId();

  for (const task of dueTasks) {
    const targetChat = task.createdByChatId || fallbackChatId;
    if (!targetChat) continue;

    const sent = await sendTelegramMessage({
      chatId: targetChat,
      text:
        `⏰ **NHẮC VIỆC TỪ EM LAN (#${task.id})**\n` +
        `• Việc: **${task.title}**\n` +
        `• Nhóm: \`${task.projectTag}\` | Hẹn lúc: ${formatVnTime(task.remindAt ?? task.dueAt)}` +
        (task.notes ? `\n• Ghi chú: ${task.notes}` : ""),
      buttons: [[{ text: `✅ Đánh dấu xong #${task.id}`, callback_data: `done_task:${task.id}` }]],
    });

    if (sent.ok) {
      await markTaskReminded(task.id);
      sentCount += 1;
    }
  }

  if (sentCount > 0 || staleWorkers > 0 || requeuedJobs > 0) {
    await logAudit({
      actor: "schedule",
      action: "reminders_sweep",
      detail: { sentCount, staleWorkers, requeuedJobs },
    });
  }

  return NextResponse.json({
    ok: true,
    sentCount,
    staleWorkers,
    requeuedJobs,
  });
}

export async function POST(request: Request) {
  return runRemindersSweep(request);
}

export async function GET(request: Request) {
  return runRemindersSweep(request);
}
