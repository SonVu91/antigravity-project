import { NextResponse } from "next/server";
import { z } from "zod";
import { claimNextJob, requeueExpiredLeases, upsertWorkerHeartbeat } from "@/lib/db/repository";
import { verifyWorkerAuth } from "@/lib/worker/auth";

const PollSchema = z.object({
  workerId: z.string().min(1).max(64),
  displayName: z.string().max(100).optional(),
  leaseSeconds: z.number().int().min(30).max(900).optional(),
});

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: "Invalid JSON" }, { status: 400 });
  }

  const parsed = PollSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ ok: false, error: parsed.error.flatten() }, { status: 400 });
  }

  if (!verifyWorkerAuth(request, parsed.data.workerId)) {
    return NextResponse.json({ ok: false, error: "Unauthorized worker" }, { status: 401 });
  }

  await requeueExpiredLeases();
  const job = await claimNextJob(parsed.data.workerId, parsed.data.leaseSeconds ?? 300);

  await upsertWorkerHeartbeat({
    workerId: parsed.data.workerId,
    displayName: parsed.data.displayName,
    activeJobId: job?.id ?? null,
  });

  return NextResponse.json({ ok: true, job });
}
