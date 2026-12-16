import { NextResponse } from "next/server";
import { z } from "zod";
import { logAudit, upsertProjectFiles } from "@/lib/db/repository";
import { verifyWorkerAuth } from "@/lib/worker/auth";

const IndexSyncSchema = z.object({
  workerId: z.string().min(1).max(64),
  files: z
    .array(
      z.object({
        projectName: z.string().min(1).max(200),
        filePath: z.string().min(1).max(500),
        fileType: z.string().min(1).max(32),
        summary: z.record(z.unknown()).optional(),
        modifiedAt: z.string().nullable().optional(),
      }),
    )
    .max(200),
});

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: "Invalid JSON" }, { status: 400 });
  }

  const parsed = IndexSyncSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ ok: false, error: parsed.error.flatten() }, { status: 400 });
  }

  if (!verifyWorkerAuth(request, parsed.data.workerId)) {
    return NextResponse.json({ ok: false, error: "Unauthorized worker" }, { status: 401 });
  }

  const syncedCount = await upsertProjectFiles(parsed.data.workerId, parsed.data.files);
  await logAudit({
    actor: `worker:${parsed.data.workerId}`,
    action: "index_sync",
    detail: { syncedCount },
  });

  return NextResponse.json({ ok: true, syncedCount });
}
