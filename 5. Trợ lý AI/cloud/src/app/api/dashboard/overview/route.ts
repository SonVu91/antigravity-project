import { NextResponse } from "next/server";
import { isAuthenticatedRequest } from "@/lib/auth/session";
import { isDbConfigured } from "@/lib/db/client";
import {
  listAuditLogs,
  listJobs,
  listMemoryRules,
  listProviderHealth,
  listTasks,
  listWorkers,
  listZaloBlacklist,
  listZaloMessages,
} from "@/lib/db/repository";
import { buildProviderChain } from "@/lib/llm/router";

export async function GET() {
  const authed = await isAuthenticatedRequest();
  if (!authed) {
    return NextResponse.json({ ok: false, error: "Unauthorized" }, { status: 401 });
  }
  if (!isDbConfigured()) {
    return NextResponse.json({ ok: false, error: "Chưa cấu hình DATABASE_URL (Neon Postgres)." }, { status: 503 });
  }

  const [workers, jobs, tasks, rules, providerHealth, auditLogs, zaloMessages, zaloBlacklist] =
    await Promise.all([
      listWorkers(),
      listJobs(30),
      listTasks("all", 40),
      listMemoryRules(false),
      listProviderHealth(),
      listAuditLogs(20),
      listZaloMessages(undefined, 25),
      listZaloBlacklist(),
    ]);

  return NextResponse.json({
    ok: true,
    workers,
    jobs,
    tasks,
    rules,
    providerHealth,
    zaloMessages,
    zaloBlacklist,
    configuredProviders: buildProviderChain().map((p) => ({
      id: p.id,
      tier: p.tier,
      label: p.label,
      model: p.model,
    })),
    auditLogs,
    serverTime: new Date().toISOString(),
  });
}
