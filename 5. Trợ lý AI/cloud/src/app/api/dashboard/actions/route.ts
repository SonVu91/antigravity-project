import { NextResponse } from "next/server";
import { z } from "zod";
import { scheduleExactReminderWithQStash } from "@/lib/agent/qstash";
import { isAuthenticatedRequest } from "@/lib/auth/session";
import {
  addMemoryRule,
  addZaloBlacklist,
  approveJob,
  cancelJob,
  completeTask,
  createTask,
  deleteMemoryRule,
  deleteTask,
  dismissTask,
  logAudit,
  removeZaloBlacklist,
  retryJob,
  toggleMemoryRule,
} from "@/lib/db/repository";
import { getPrimaryBossChatId } from "@/lib/telegram/client";

const ActionSchema = z.discriminatedUnion("action", [
  z.object({ action: z.literal("approve_job"), jobId: z.string().min(1) }),
  z.object({ action: z.literal("cancel_job"), jobId: z.string().min(1) }),
  z.object({ action: z.literal("retry_job"), jobId: z.string().min(1) }),
  z.object({
    action: z.literal("create_task"),
    title: z.string().min(1).max(300),
    projectTag: z.string().max(40).optional(),
    remindAtIso: z.string().nullable().optional(),
  }),
  z.object({ action: z.literal("complete_task"), taskId: z.number().int().positive() }),
  z.object({ action: z.literal("dismiss_task"), taskId: z.number().int().positive() }),
  z.object({ action: z.literal("delete_task"), taskId: z.number().int().positive() }),
  z.object({
    action: z.literal("add_zalo_blacklist"),
    pattern: z.string().min(1).max(120),
    reason: z.string().max(120).optional(),
  }),
  z.object({ action: z.literal("remove_zalo_blacklist"), id: z.number().int().positive() }),
  z.object({
    action: z.literal("add_rule"),
    content: z.string().min(1).max(1000),
    category: z.string().max(40).optional(),
  }),
  z.object({
    action: z.literal("toggle_rule"),
    ruleId: z.number().int().positive(),
    active: z.boolean(),
  }),
  z.object({ action: z.literal("delete_rule"), ruleId: z.number().int().positive() }),
]);

export async function POST(request: Request) {
  const authed = await isAuthenticatedRequest();
  if (!authed) {
    return NextResponse.json({ ok: false, error: "Unauthorized" }, { status: 401 });
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: "Invalid JSON" }, { status: 400 });
  }

  const parsed = ActionSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ ok: false, error: parsed.error.flatten() }, { status: 400 });
  }

  const data = parsed.data;
  switch (data.action) {
    case "approve_job": {
      const job = await approveJob(data.jobId);
      await logAudit({ actor: "boss:web", action: "approve_job", targetType: "job", targetId: data.jobId });
      return NextResponse.json({ ok: Boolean(job), job });
    }
    case "cancel_job": {
      const job = await cancelJob(data.jobId);
      await logAudit({ actor: "boss:web", action: "cancel_job", targetType: "job", targetId: data.jobId });
      return NextResponse.json({ ok: Boolean(job), job });
    }
    case "retry_job": {
      const job = await retryJob(data.jobId);
      await logAudit({ actor: "boss:web", action: "retry_job", targetType: "job", targetId: data.jobId });
      return NextResponse.json({ ok: Boolean(job), job });
    }
    case "create_task": {
      const remindDate = data.remindAtIso ? new Date(data.remindAtIso) : null;
      const validRemind = remindDate && !Number.isNaN(remindDate.getTime()) ? remindDate : null;
      const task = await createTask({
        title: data.title,
        projectTag: data.projectTag || "general",
        dueAt: validRemind,
        remindAt: validRemind,
        createdByChatId: getPrimaryBossChatId() || "web",
      });
      if (validRemind) {
        await scheduleExactReminderWithQStash({ taskId: task.id, remindAt: validRemind });
      }
      await logAudit({ actor: "boss:web", action: "create_task", targetType: "task", targetId: String(task.id) });
      return NextResponse.json({ ok: true, task });
    }
    case "complete_task": {
      const task = await completeTask(data.taskId);
      return NextResponse.json({ ok: Boolean(task), task });
    }
    case "dismiss_task": {
      const task = await dismissTask(data.taskId);
      return NextResponse.json({ ok: Boolean(task), task });
    }
    case "delete_task": {
      const task = await deleteTask(data.taskId);
      return NextResponse.json({ ok: Boolean(task), task });
    }
    case "add_zalo_blacklist": {
      const item = await addZaloBlacklist(data.pattern, data.reason);
      return NextResponse.json({ ok: Boolean(item), item });
    }
    case "remove_zalo_blacklist": {
      const item = await removeZaloBlacklist(data.id);
      return NextResponse.json({ ok: Boolean(item), item });
    }
    case "add_rule": {
      const rule = await addMemoryRule({
        content: data.content,
        category: data.category || "general",
        source: "web_dashboard",
      });
      await logAudit({ actor: "boss:web", action: "add_rule", targetType: "rule", targetId: String(rule.id) });
      return NextResponse.json({ ok: true, rule });
    }
    case "toggle_rule": {
      const rule = await toggleMemoryRule(data.ruleId, data.active);
      return NextResponse.json({ ok: Boolean(rule), rule });
    }
    case "delete_rule": {
      const rule = await deleteMemoryRule(data.ruleId);
      return NextResponse.json({ ok: Boolean(rule), rule });
    }
  }
}
