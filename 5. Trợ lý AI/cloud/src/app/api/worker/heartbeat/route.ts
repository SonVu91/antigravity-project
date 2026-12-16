import { NextResponse } from "next/server";
import { z } from "zod";
import { upsertWorkerHeartbeat } from "@/lib/db/repository";
import { verifyWorkerAuth } from "@/lib/worker/auth";

const HeartbeatSchema = z.object({
  workerId: z.string().min(1).max(64),
  displayName: z.string().max(100).optional(),
  capabilities: z.record(z.unknown()).optional(),
  activeJobId: z.string().nullable().optional(),
});

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: "Invalid JSON" }, { status: 400 });
  }

  const parsed = HeartbeatSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ ok: false, error: parsed.error.flatten() }, { status: 400 });
  }

  if (!verifyWorkerAuth(request, parsed.data.workerId)) {
    return NextResponse.json({ ok: false, error: "Unauthorized worker" }, { status: 401 });
  }

  await upsertWorkerHeartbeat(parsed.data);
  return NextResponse.json({ ok: true, serverTime: new Date().toISOString() });
}
