import crypto from "crypto";
import { and, desc, eq, ilike, isNull, lte, or, sql } from "drizzle-orm";
import { getDb, schema } from "./client";

const WORKER_STALE_SECONDS = 90;
const DEFAULT_LEASE_SECONDS = 300;

export async function claimTelegramUpdate(updateId: number): Promise<boolean> {
  const db = getDb();
  const inserted = await db
    .insert(schema.processedUpdates)
    .values({ updateId })
    .onConflictDoNothing()
    .returning({ updateId: schema.processedUpdates.updateId });
  return inserted.length > 0;
}

export function buildWorkerHeartbeatUpdateSet(
  params: {
    workerId: string;
    displayName?: string;
    capabilities?: Record<string, unknown>;
    activeJobId?: string | null;
  },
  now = new Date(),
): Record<string, unknown> {
  const displayName = params.displayName?.trim() || params.workerId;
  const updateSet: Record<string, unknown> = {
    displayName,
    status: "online",
    lastSeenAt: now,
    activeJobId: params.activeJobId ?? null,
    updatedAt: now,
  };
  if (params.capabilities !== undefined) {
    updateSet.capabilities = params.capabilities;
  }
  return updateSet;
}

export async function upsertWorkerHeartbeat(params: {
  workerId: string;
  displayName?: string;
  capabilities?: Record<string, unknown>;
  activeJobId?: string | null;
}) {
  const db = getDb();
  const now = new Date();
  const displayName = params.displayName?.trim() || params.workerId;
  const updateSet = buildWorkerHeartbeatUpdateSet(params, now);
  await db
    .insert(schema.workers)
    .values({
      id: params.workerId,
      displayName,
      status: "online",
      lastSeenAt: now,
      capabilities: params.capabilities ?? {},
      activeJobId: params.activeJobId ?? null,
      updatedAt: now,
    })
    .onConflictDoUpdate({
      target: schema.workers.id,
      set: updateSet,
    });
}

export async function markStaleWorkersOffline(staleSeconds = WORKER_STALE_SECONDS): Promise<number> {
  const db = getDb();
  const cutoff = new Date(Date.now() - staleSeconds * 1000);
  const updated = await db
    .update(schema.workers)
    .set({ status: "offline", activeJobId: null, updatedAt: new Date() })
    .where(and(eq(schema.workers.status, "online"), lte(schema.workers.lastSeenAt, cutoff)))
    .returning({ id: schema.workers.id });
  return updated.length;
}

export async function listWorkers() {
  const db = getDb();
  const rows = await db.select().from(schema.workers).orderBy(desc(schema.workers.lastSeenAt));
  const nowMs = Date.now();
  return rows.map((row) => ({
    ...row,
    isOnline: row.status === "online" && nowMs - new Date(row.lastSeenAt).getTime() <= WORKER_STALE_SECONDS * 1000,
  }));
}

export async function createJob(params: {
  targetWorker?: string | null;
  jobType: string;
  title: string;
  payload: Record<string, unknown>;
  riskLevel: "SAFE_AUTO" | "CONFIRM_REQUIRED";
  requestedByChatId: string;
  idempotencyKey?: string;
  maxAttempts?: number;
}) {
  const db = getDb();
  const id = `job_${crypto.randomUUID().slice(0, 12)}`;
  const status = params.riskLevel === "SAFE_AUTO" ? "QUEUED" : "WAITING_APPROVAL";
  const [row] = await db
    .insert(schema.jobs)
    .values({
      id,
      targetWorker: params.targetWorker?.trim() || null,
      jobType: params.jobType,
      title: params.title,
      payload: params.payload,
      riskLevel: params.riskLevel,
      status,
      requestedByChatId: params.requestedByChatId,
      maxAttempts: params.maxAttempts ?? 3,
      idempotencyKey: params.idempotencyKey ?? null,
    })
    .returning();
  return row;
}

export async function setJobApprovalMessageId(jobId: string, messageId: string) {
  const db = getDb();
  await db
    .update(schema.jobs)
    .set({ approvalMessageId: messageId, updatedAt: new Date() })
    .where(eq(schema.jobs.id, jobId));
}

export async function approveJob(jobId: string) {
  const db = getDb();
  const [row] = await db
    .update(schema.jobs)
    .set({ status: "QUEUED", updatedAt: new Date() })
    .where(and(eq(schema.jobs.id, jobId), eq(schema.jobs.status, "WAITING_APPROVAL")))
    .returning();
  return row ?? null;
}

export async function cancelJob(jobId: string) {
  const db = getDb();
  const [row] = await db
    .update(schema.jobs)
    .set({ status: "CANCELED", updatedAt: new Date() })
    .where(
      and(
        eq(schema.jobs.id, jobId),
        or(eq(schema.jobs.status, "WAITING_APPROVAL"), eq(schema.jobs.status, "QUEUED")),
      ),
    )
    .returning();
  return row ?? null;
}

export async function retryJob(jobId: string) {
  const db = getDb();
  const [row] = await db
    .update(schema.jobs)
    .set({
      status: "QUEUED",
      leasedBy: null,
      leaseExpiresAt: null,
      errorText: null,
      updatedAt: new Date(),
    })
    .where(and(eq(schema.jobs.id, jobId), eq(schema.jobs.status, "FAILED")))
    .returning();
  return row ?? null;
}

export async function getJobById(jobId: string) {
  const db = getDb();
  const [row] = await db.select().from(schema.jobs).where(eq(schema.jobs.id, jobId)).limit(1);
  return row ?? null;
}

export async function listJobs(limit = 30) {
  const db = getDb();
  return db.select().from(schema.jobs).orderBy(desc(schema.jobs.createdAt)).limit(limit);
}

export async function requeueExpiredLeases(): Promise<number> {
  const db = getDb();
  const now = new Date();
  const expired = await db
    .select()
    .from(schema.jobs)
    .where(and(eq(schema.jobs.status, "RUNNING"), lte(schema.jobs.leaseExpiresAt, now)));

  let count = 0;
  for (const job of expired) {
    const nextStatus = job.attempts >= job.maxAttempts ? "FAILED" : "QUEUED";
    await db
      .update(schema.jobs)
      .set({
        status: nextStatus,
        leasedBy: null,
        leaseExpiresAt: null,
        errorText:
          nextStatus === "FAILED"
            ? "PC Worker mất kết nối vượt quá số lần thử lại (lease expired)."
            : "Lease expired — tự động đưa lại vào hàng đợi.",
        updatedAt: now,
      })
      .where(eq(schema.jobs.id, job.id));
    count += 1;
  }
  return count;
}

export async function claimNextJob(workerId: string, leaseSeconds = DEFAULT_LEASE_SECONDS) {
  const db = getDb();
  // Atomic claim using FOR UPDATE SKIP LOCKED via raw SQL on Neon HTTP
  const res = await db.execute(sql`
    WITH next_job AS (
      SELECT id
      FROM jobs
      WHERE status = 'QUEUED'
        AND (target_worker IS NULL OR target_worker = ${workerId})
      ORDER BY created_at ASC
      LIMIT 1
      FOR UPDATE SKIP LOCKED
    )
    UPDATE jobs
    SET
      status = 'RUNNING',
      leased_by = ${workerId},
      lease_expires_at = NOW() + (${leaseSeconds} * INTERVAL '1 second'),
      attempts = attempts + 1,
      updated_at = NOW()
    FROM next_job
    WHERE jobs.id = next_job.id
    RETURNING jobs.*;
  `);
  const rows = (res as unknown as { rows?: Record<string, unknown>[] }).rows ?? [];
  if (rows.length === 0) return null;
  const r = rows[0];
  return {
    id: String(r.id),
    targetWorker: (r.target_worker as string | null) ?? null,
    jobType: String(r.job_type),
    title: String(r.title),
    payload: (r.payload as Record<string, unknown>) ?? {},
    riskLevel: String(r.risk_level),
    status: String(r.status),
    requestedByChatId: String(r.requested_by_chat_id),
    attempts: Number(r.attempts ?? 1),
    maxAttempts: Number(r.max_attempts ?? 3),
  };
}

export async function completeJob(params: {
  jobId: string;
  workerId: string;
  ok: boolean;
  result?: Record<string, unknown>;
  errorText?: string;
}) {
  const db = getDb();
  const [row] = await db
    .update(schema.jobs)
    .set({
      status: params.ok ? "DONE" : "FAILED",
      result: params.result ?? null,
      errorText: params.ok ? null : params.errorText ?? "Worker execution failed",
      leaseExpiresAt: null,
      updatedAt: new Date(),
    })
    .where(and(eq(schema.jobs.id, params.jobId), eq(schema.jobs.leasedBy, params.workerId)))
    .returning();
  return row ?? null;
}

export async function createTask(params: {
  title: string;
  notes?: string;
  projectTag?: string;
  dueAt?: Date | null;
  remindAt?: Date | null;
  qstashMessageId?: string | null;
  createdByChatId: string;
}) {
  const db = getDb();
  const [row] = await db
    .insert(schema.tasks)
    .values({
      title: params.title.trim(),
      notes: params.notes?.trim() ?? "",
      projectTag: params.projectTag?.trim() || "general",
      dueAt: params.dueAt ?? null,
      remindAt: params.remindAt ?? params.dueAt ?? null,
      qstashMessageId: params.qstashMessageId ?? null,
      createdByChatId: params.createdByChatId,
    })
    .returning();
  return row;
}

export async function listTasks(status: "open" | "all" = "open", limit = 40) {
  const db = getDb();
  if (status === "open") {
    return db
      .select()
      .from(schema.tasks)
      .where(eq(schema.tasks.status, "open"))
      .orderBy(schema.tasks.remindAt, desc(schema.tasks.createdAt))
      .limit(limit);
  }
  return db.select().from(schema.tasks).orderBy(desc(schema.tasks.createdAt)).limit(limit);
}

export async function completeTask(taskId: number) {
  const db = getDb();
  const [row] = await db
    .update(schema.tasks)
    .set({ status: "done", updatedAt: new Date() })
    .where(eq(schema.tasks.id, taskId))
    .returning();
  return row ?? null;
}

export async function dismissTask(taskId: number) {
  const db = getDb();
  const [row] = await db
    .update(schema.tasks)
    .set({ status: "dismissed", updatedAt: new Date() })
    .where(eq(schema.tasks.id, taskId))
    .returning();
  return row ?? null;
}

export async function deleteTask(taskId: number) {
  const db = getDb();
  const [row] = await db
    .delete(schema.tasks)
    .where(eq(schema.tasks.id, taskId))
    .returning();
  return row ?? null;
}

export async function listDueReminders(now = new Date()) {
  const db = getDb();
  return db
    .select()
    .from(schema.tasks)
    .where(
      and(
        eq(schema.tasks.status, "open"),
        isNull(schema.tasks.remindedAt),
        lte(schema.tasks.remindAt, now),
      ),
    )
    .orderBy(schema.tasks.remindAt)
    .limit(50);
}

export async function markTaskReminded(taskId: number) {
  const db = getDb();
  await db
    .update(schema.tasks)
    .set({ remindedAt: new Date(), updatedAt: new Date() })
    .where(eq(schema.tasks.id, taskId));
}

export async function addMemoryRule(params: {
  content: string;
  category?: string;
  projectTag?: string;
  source?: string;
}) {
  const db = getDb();
  const [row] = await db
    .insert(schema.memoryRules)
    .values({
      content: params.content.trim(),
      category: params.category?.trim() || "general",
      projectTag: params.projectTag?.trim() || "general",
      source: params.source ?? "telegram",
      active: true,
    })
    .returning();
  return row;
}

export async function listMemoryRules(activeOnly = true) {
  const db = getDb();
  if (activeOnly) {
    return db
      .select()
      .from(schema.memoryRules)
      .where(eq(schema.memoryRules.active, true))
      .orderBy(desc(schema.memoryRules.createdAt))
      .limit(100);
  }
  return db
    .select()
    .from(schema.memoryRules)
    .orderBy(desc(schema.memoryRules.createdAt))
    .limit(100);
}

export async function toggleMemoryRule(ruleId: number, active: boolean) {
  const db = getDb();
  const [row] = await db
    .update(schema.memoryRules)
    .set({ active, updatedAt: new Date() })
    .where(eq(schema.memoryRules.id, ruleId))
    .returning();
  return row ?? null;
}

export async function deleteMemoryRule(ruleId: number) {
  const db = getDb();
  const [row] = await db
    .delete(schema.memoryRules)
    .where(eq(schema.memoryRules.id, ruleId))
    .returning();
  return row ?? null;
}

export async function appendTurn(params: {
  chatId: string;
  role: "user" | "assistant" | "system";
  senderName?: string;
  content: string;
}) {
  const db = getDb();
  await db.insert(schema.conversationTurns).values({
    chatId: params.chatId,
    role: params.role,
    senderName: params.senderName ?? params.role,
    content: params.content.slice(0, 4000),
  });
}

export async function getRecentTurns(chatId: string, limit = 12) {
  const db = getDb();
  const rows = await db
    .select()
    .from(schema.conversationTurns)
    .where(eq(schema.conversationTurns.chatId, chatId))
    .orderBy(desc(schema.conversationTurns.createdAt))
    .limit(limit);
  return rows.reverse();
}

export async function upsertProjectFiles(
  machineName: string,
  files: Array<{
    projectName: string;
    filePath: string;
    fileType: string;
    summary?: Record<string, unknown>;
    modifiedAt?: string | null;
  }>,
): Promise<number> {
  const db = getDb();
  let count = 0;
  for (const f of files.slice(0, 200)) {
    await db
      .insert(schema.projectFilesIndex)
      .values({
        machineName,
        projectName: f.projectName,
        filePath: f.filePath,
        fileType: f.fileType,
        summary: f.summary ?? {},
        modifiedAt: f.modifiedAt ? new Date(f.modifiedAt) : null,
        syncedAt: new Date(),
      })
      .onConflictDoUpdate({
        target: [schema.projectFilesIndex.machineName, schema.projectFilesIndex.filePath],
        set: {
          projectName: f.projectName,
          fileType: f.fileType,
          summary: f.summary ?? {},
          modifiedAt: f.modifiedAt ? new Date(f.modifiedAt) : null,
          syncedAt: new Date(),
        },
      });
    count += 1;
  }
  return count;
}

export async function searchProjectFiles(keyword?: string, limit = 25) {
  const db = getDb();
  if (keyword?.trim()) {
    const q = `%${keyword.trim()}%`;
    return db
      .select()
      .from(schema.projectFilesIndex)
      .where(
        or(
          ilike(schema.projectFilesIndex.projectName, q),
          ilike(schema.projectFilesIndex.filePath, q),
        ),
      )
      .orderBy(desc(schema.projectFilesIndex.modifiedAt))
      .limit(limit);
  }
  return db
    .select()
    .from(schema.projectFilesIndex)
    .orderBy(desc(schema.projectFilesIndex.modifiedAt))
    .limit(limit);
}

export async function listProviderHealth() {
  const db = getDb();
  return db.select().from(schema.providerHealth).orderBy(schema.providerHealth.providerId);
}

export async function recordProviderSuccess(providerId: string) {
  const db = getDb();
  const now = new Date();
  await db
    .insert(schema.providerHealth)
    .values({
      providerId,
      cooldownUntil: null,
      lastErrorCode: null,
      lastErrorText: null,
      successCount: 1,
      errorCount: 0,
      updatedAt: now,
    })
    .onConflictDoUpdate({
      target: schema.providerHealth.providerId,
      set: {
        cooldownUntil: null,
        lastErrorCode: null,
        lastErrorText: null,
        successCount: sql`${schema.providerHealth.successCount} + 1`,
        updatedAt: now,
      },
    });
}

export async function recordProviderError(params: {
  providerId: string;
  errorCode: string;
  errorText: string;
  cooldownMinutes: number;
}) {
  const db = getDb();
  const now = new Date();
  const cooldownUntil = new Date(now.getTime() + params.cooldownMinutes * 60 * 1000);
  await db
    .insert(schema.providerHealth)
    .values({
      providerId: params.providerId,
      cooldownUntil,
      lastErrorCode: params.errorCode,
      lastErrorText: params.errorText.slice(0, 400),
      successCount: 0,
      errorCount: 1,
      updatedAt: now,
    })
    .onConflictDoUpdate({
      target: schema.providerHealth.providerId,
      set: {
        cooldownUntil,
        lastErrorCode: params.errorCode,
        lastErrorText: params.errorText.slice(0, 400),
        errorCount: sql`${schema.providerHealth.errorCount} + 1`,
        updatedAt: now,
      },
    });
}

export async function logAudit(params: {
  actor: string;
  action: string;
  targetType?: string;
  targetId?: string;
  detail?: Record<string, unknown>;
}) {
  const db = getDb();
  await db.insert(schema.auditLogs).values({
    actor: params.actor,
    action: params.action,
    targetType: params.targetType ?? "system",
    targetId: params.targetId ?? "",
    detail: params.detail ?? {},
  });
}

export async function listAuditLogs(limit = 30) {
  const db = getDb();
  return db.select().from(schema.auditLogs).orderBy(desc(schema.auditLogs.createdAt)).limit(limit);
}

export async function insertZaloMessage(params: {
  dedupHash: string;
  source: string;
  chatTitle: string;
  senderName: string;
  content: string;
  category: string;
  priority: string;
  summary: string;
  linkedTaskId?: number | null;
  notifiedAt?: Date | null;
  digestedAt?: Date | null;
}) {
  const db = getDb();
  const inserted = await db
    .insert(schema.zaloMessages)
    .values({
      dedupHash: params.dedupHash,
      source: params.source,
      chatTitle: params.chatTitle.slice(0, 200),
      senderName: params.senderName.slice(0, 120),
      content: params.content.slice(0, 3000),
      category: params.category,
      priority: params.priority,
      summary: params.summary.slice(0, 500),
      linkedTaskId: params.linkedTaskId ?? null,
      notifiedAt: params.notifiedAt ?? null,
      digestedAt: params.digestedAt ?? null,
    })
    .onConflictDoNothing({ target: schema.zaloMessages.dedupHash })
    .returning();
  return inserted[0] ?? null;
}

export async function listZaloMessages(keyword?: string, limit = 25) {
  const db = getDb();
  if (keyword?.trim()) {
    const q = `%${keyword.trim()}%`;
    return db
      .select()
      .from(schema.zaloMessages)
      .where(
        or(
          ilike(schema.zaloMessages.chatTitle, q),
          ilike(schema.zaloMessages.senderName, q),
          ilike(schema.zaloMessages.content, q),
          ilike(schema.zaloMessages.summary, q),
        ),
      )
      .orderBy(desc(schema.zaloMessages.createdAt))
      .limit(limit);
  }
  return db
    .select()
    .from(schema.zaloMessages)
    .orderBy(desc(schema.zaloMessages.createdAt))
    .limit(limit);
}

export async function listUndigestedZaloMessages(limit = 40) {
  const db = getDb();
  return db
    .select()
    .from(schema.zaloMessages)
    .where(isNull(schema.zaloMessages.digestedAt))
    .orderBy(desc(schema.zaloMessages.createdAt))
    .limit(limit);
}

export async function markZaloMessagesDigested(ids: number[]) {
  if (ids.length === 0) return;
  const db = getDb();
  const now = new Date();
  for (const id of ids) {
    await db
      .update(schema.zaloMessages)
      .set({ digestedAt: now })
      .where(eq(schema.zaloMessages.id, id));
  }
}

export async function hasRecentBossActivityInChat(chatTitle: string, withinMinutes = 30): Promise<boolean> {
  const db = getDb();
  const cutoff = new Date(Date.now() - withinMinutes * 60 * 1000);
  const rows = await db
    .select({ senderName: schema.zaloMessages.senderName, createdAt: schema.zaloMessages.createdAt })
    .from(schema.zaloMessages)
    .where(eq(schema.zaloMessages.chatTitle, chatTitle))
    .orderBy(desc(schema.zaloMessages.createdAt))
    .limit(20);
  return rows.some((r) => {
    if (!r.createdAt || new Date(r.createdAt) < cutoff) return false;
    const s = (r.senderName || "").trim().toLowerCase();
    return s === "anh sơn (bạn)" || s === "bạn" || s === "ban";
  });
}

export async function listZaloBlacklist() {
  const db = getDb();
  return db.select().from(schema.zaloBlacklist).orderBy(desc(schema.zaloBlacklist.createdAt));
}

export async function addZaloBlacklist(pattern: string, reason = "Riêng tư") {
  const db = getDb();
  const normalized = pattern.trim().toLowerCase();
  if (!normalized) return null;
  const [row] = await db
    .insert(schema.zaloBlacklist)
    .values({ pattern: normalized, reason: reason.trim() || "Riêng tư" })
    .onConflictDoNothing({ target: schema.zaloBlacklist.pattern })
    .returning();
  return row ?? null;
}

export async function removeZaloBlacklist(id: number) {
  const db = getDb();
  const [row] = await db
    .delete(schema.zaloBlacklist)
    .where(eq(schema.zaloBlacklist.id, id))
    .returning();
  return row ?? null;
}
