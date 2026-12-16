import {
  bigint,
  boolean,
  index,
  integer,
  jsonb,
  pgTable,
  serial,
  text,
  timestamp,
  uniqueIndex,
} from "drizzle-orm/pg-core";

export const workers = pgTable("workers", {
  id: text("id").primaryKey(), // e.g. "PC-CONG-TY", "PC-O-NHA"
  displayName: text("display_name").notNull(),
  status: text("status").notNull().default("offline"), // online | offline
  lastSeenAt: timestamp("last_seen_at", { withTimezone: true }).notNull().defaultNow(),
  capabilities: jsonb("capabilities").$type<Record<string, unknown>>().notNull().default({}),
  activeJobId: text("active_job_id"),
  updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(),
});

export const jobs = pgTable(
  "jobs",
  {
    id: text("id").primaryKey(),
    targetWorker: text("target_worker"), // null = any available PC worker
    jobType: text("job_type").notNull(), // e.g. "orchestrator_message", "build_3d", "scan_projects", "sync_index"
    title: text("title").notNull(),
    payload: jsonb("payload").$type<Record<string, unknown>>().notNull().default({}),
    riskLevel: text("risk_level").notNull().default("CONFIRM_REQUIRED"), // SAFE_AUTO | CONFIRM_REQUIRED
    status: text("status").notNull().default("WAITING_APPROVAL"), // WAITING_APPROVAL | QUEUED | RUNNING | DONE | FAILED | CANCELED
    requestedByChatId: text("requested_by_chat_id").notNull(),
    approvalMessageId: text("approval_message_id"),
    leasedBy: text("leased_by"),
    leaseExpiresAt: timestamp("lease_expires_at", { withTimezone: true }),
    attempts: integer("attempts").notNull().default(0),
    maxAttempts: integer("max_attempts").notNull().default(3),
    result: jsonb("result").$type<Record<string, unknown>>(),
    errorText: text("error_text"),
    idempotencyKey: text("idempotency_key"),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    index("jobs_status_idx").on(table.status),
    index("jobs_target_status_idx").on(table.targetWorker, table.status),
    uniqueIndex("jobs_idempotency_idx").on(table.idempotencyKey),
  ],
);

export const tasks = pgTable(
  "tasks",
  {
    id: serial("id").primaryKey(),
    title: text("title").notNull(),
    notes: text("notes").notNull().default(""),
    projectTag: text("project_tag").notNull().default("general"),
    dueAt: timestamp("due_at", { withTimezone: true }),
    remindAt: timestamp("remind_at", { withTimezone: true }),
    qstashMessageId: text("qstash_message_id"),
    recurrenceCron: text("recurrence_cron"),
    status: text("status").notNull().default("open"), // open | done | canceled
    remindedAt: timestamp("reminded_at", { withTimezone: true }),
    createdByChatId: text("created_by_chat_id").notNull(),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    index("tasks_status_remind_idx").on(table.status, table.remindAt),
  ],
);

export const memoryRules = pgTable(
  "memory_rules",
  {
    id: serial("id").primaryKey(),
    category: text("category").notNull().default("general"), // general | interior | personal | project
    content: text("content").notNull(),
    projectTag: text("project_tag").notNull().default("general"),
    active: boolean("active").notNull().default(true),
    source: text("source").notNull().default("telegram"),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
    updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [index("memory_rules_active_idx").on(table.active)],
);

export const conversationTurns = pgTable(
  "conversation_turns",
  {
    id: serial("id").primaryKey(),
    chatId: text("chat_id").notNull(),
    role: text("role").notNull(), // user | assistant | system
    senderName: text("sender_name").notNull().default("user"),
    content: text("content").notNull(),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [index("conversation_turns_chat_idx").on(table.chatId, table.createdAt)],
);

export const processedUpdates = pgTable("processed_updates", {
  updateId: bigint("update_id", { mode: "number" }).primaryKey(),
  processedAt: timestamp("processed_at", { withTimezone: true }).notNull().defaultNow(),
});

export const projectFilesIndex = pgTable(
  "project_files_index",
  {
    id: serial("id").primaryKey(),
    machineName: text("machine_name").notNull(),
    projectName: text("project_name").notNull(),
    filePath: text("file_path").notNull(),
    fileType: text("file_type").notNull(), // skp | dwg | dxf | max | pdf | image | other
    summary: jsonb("summary").$type<Record<string, unknown>>().notNull().default({}),
    modifiedAt: timestamp("modified_at", { withTimezone: true }),
    syncedAt: timestamp("synced_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    uniqueIndex("project_files_machine_path_idx").on(table.machineName, table.filePath),
    index("project_files_project_idx").on(table.projectName),
  ],
);

export const projectStatuses = pgTable("project_statuses", {
  projectKey: text("project_key").primaryKey(), // e.g. "interior", "trade_coin", "english_app", "portfolio"
  displayName: text("display_name").notNull(),
  status: text("status").notNull().default("unknown"), // ok | warning | error | unknown
  summaryText: text("summary_text").notNull().default(""),
  metrics: jsonb("metrics").$type<Record<string, unknown>>().notNull().default({}),
  updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(),
});

export const providerHealth = pgTable("provider_health", {
  providerId: text("provider_id").primaryKey(),
  cooldownUntil: timestamp("cooldown_until", { withTimezone: true }),
  lastErrorCode: text("last_error_code"),
  lastErrorText: text("last_error_text"),
  successCount: integer("success_count").notNull().default(0),
  errorCount: integer("error_count").notNull().default(0),
  updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(),
});

export const auditLogs = pgTable(
  "audit_logs",
  {
    id: serial("id").primaryKey(),
    actor: text("actor").notNull(), // lan | boss | worker:PC-CONG-TY | schedule
    action: text("action").notNull(),
    targetType: text("target_type").notNull().default("system"),
    targetId: text("target_id").notNull().default(""),
    detail: jsonb("detail").$type<Record<string, unknown>>().notNull().default({}),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [index("audit_logs_created_idx").on(table.createdAt)],
);

export const zaloMessages = pgTable(
  "zalo_messages",
  {
    id: serial("id").primaryKey(),
    dedupHash: text("dedup_hash").notNull(),
    source: text("source").notNull().default("android"), // android | chrome_ext | manual
    chatTitle: text("chat_title").notNull(), // group or contact name
    senderName: text("sender_name").notNull().default(""),
    content: text("content").notNull(),
    category: text("category").notNull().default("NOTE"), // URGENT | TASK | DESIGN_BRIEF | NOTE
    priority: text("priority").notNull().default("normal"), // high | normal
    summary: text("summary").notNull().default(""),
    linkedTaskId: integer("linked_task_id"),
    notifiedAt: timestamp("notified_at", { withTimezone: true }),
    digestedAt: timestamp("digested_at", { withTimezone: true }),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [
    uniqueIndex("zalo_messages_dedup_idx").on(table.dedupHash),
    index("zalo_messages_created_idx").on(table.createdAt),
    index("zalo_messages_digested_idx").on(table.digestedAt),
  ],
);

export const zaloBlacklist = pgTable(
  "zalo_blacklist",
  {
    id: serial("id").primaryKey(),
    pattern: text("pattern").notNull(), // chat title or sender keyword (case-insensitive match)
    reason: text("reason").notNull().default("Riêng tư"),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (table) => [uniqueIndex("zalo_blacklist_pattern_idx").on(table.pattern)],
);
