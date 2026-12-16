import { NextResponse } from "next/server";
import { z } from "zod";
import { completeJob, logAudit, upsertWorkerHeartbeat } from "@/lib/db/repository";
import { sendTelegramMessage } from "@/lib/telegram/client";
import { verifyWorkerAuth } from "@/lib/worker/auth";

const CompleteSchema = z.object({
  workerId: z.string().min(1).max(64),
  jobId: z.string().min(1),
  ok: z.boolean(),
  summary: z.string().max(3000).nullish(),
  result: z.record(z.unknown()).nullish(),
  errorText: z.string().max(2000).nullish(),
  senderRole: z.enum(["supervisor", "maker", "critic"]).nullish(),
});

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: "Invalid JSON" }, { status: 400 });
  }

  const parsed = CompleteSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ ok: false, error: parsed.error.flatten() }, { status: 400 });
  }

  if (!verifyWorkerAuth(request, parsed.data.workerId)) {
    return NextResponse.json({ ok: false, error: "Unauthorized worker" }, { status: 401 });
  }

  const job = await completeJob({
    jobId: parsed.data.jobId,
    workerId: parsed.data.workerId,
    ok: parsed.data.ok,
    result: parsed.data.result ?? undefined,
    errorText: parsed.data.errorText ?? undefined,
  });

  await upsertWorkerHeartbeat({
    workerId: parsed.data.workerId,
    activeJobId: null,
  });

  if (!job) {
    return NextResponse.json({ ok: false, error: "Job not found or lease mismatch" }, { status: 404 });
  }

  await logAudit({
    actor: `worker:${parsed.data.workerId}`,
    action: parsed.data.ok ? "job_completed" : "job_failed",
    targetType: "job",
    targetId: job.id,
    detail: { summary: parsed.data.summary, errorText: parsed.data.errorText },
  });

  if (job.requestedByChatId) {
    const text = parsed.data.ok
      ? `✅ **HOÀN TẤT LỆNH PC** (\`${job.id}\` — máy **${parsed.data.workerId}**)\n• Tác vụ: **${job.title}**\n${parsed.data.summary ? `• Kết quả:\n${parsed.data.summary}` : "• Đã hoàn thành thành công."}`
      : `❌ **LỖI THỰC THI TRÊN PC** (\`${job.id}\` — máy **${parsed.data.workerId}**)\n• Tác vụ: **${job.title}**\n• Nguyên nhân: ${parsed.data.errorText || "Lỗi không xác định"}`;
    const buttons = parsed.data.ok
      ? undefined
      : [[{ text: "🔄 Thử chạy lại lệnh này", callback_data: `retry_job:${job.id}` }]];

    const primaryRole = parsed.data.senderRole ?? "maker";
    let sendRes = await sendTelegramMessage({
      chatId: job.requestedByChatId,
      role: primaryRole,
      text,
      buttons,
    });
    if (!sendRes.ok && primaryRole !== "supervisor") {
      // Fallback to LAN (supervisor) when Maker/Critic bot cannot DM a private chat (e.g. 403 Forbidden)
      sendRes = await sendTelegramMessage({
        chatId: job.requestedByChatId,
        role: "supervisor",
        text,
        buttons,
      });
    }
    if (!sendRes.ok) {
      await logAudit({
        actor: "cloud",
        action: "telegram_notify_failed",
        targetType: "job",
        targetId: job.id,
        detail: { chatId: job.requestedByChatId, role: primaryRole, error: sendRes.error },
      });
    }
  }

  return NextResponse.json({ ok: true, jobId: job.id, status: job.status });
}
