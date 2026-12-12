import crypto from "crypto";
import { NextResponse } from "next/server";
import {
  getAdminSession,
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { getStorage } from "@/lib/storage";
import type {
  AvatarId,
  SessionRecord,
  SessionSummary,
  TranscriptTurn,
} from "@/lib/types";

export async function GET(request: Request) {
  const admin = await getAdminSession();
  const learner = await getLearnerSession();

  const { searchParams } = new URL(request.url);
  const requestedAccountId = searchParams.get("accountId");

  const storage = getStorage();
  let targetAccountId: string | null = null;
  if (admin && requestedAccountId) {
    targetAccountId = requestedAccountId;
  } else if (learner) {
    const accounts = await storage.getAccounts();
    const valid = accounts.find((a) =>
      isLearnerSessionValidForAccount(learner, a)
    );
    if (!valid) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    targetAccountId = valid.id;
  } else {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const sessions = await storage.listSessions(targetAccountId, 30);
  return NextResponse.json({ sessions });
}

export async function POST(request: Request) {
  const learner = await getLearnerSession();
  if (!learner) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  try {
    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const validAccount = accounts.find((a) =>
      isLearnerSessionValidForAccount(learner, a)
    );
    if (!validAccount) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }

    const body = (await request.json()) as {
      id?: string;
      avatarId?: AvatarId;
      startedAt?: string;
      endedAt?: string;
      durationSec?: number;
      topicSelected?: string;
      transcript?: TranscriptTurn[];
      summary?: SessionSummary;
    };

    const now = new Date().toISOString();
    const record: SessionRecord = {
      id: body.id || `sess_${crypto.randomBytes(6).toString("hex")}`,
      accountId: validAccount.id,
      avatarId: body.avatarId || "puppy",
      startedAt: body.startedAt || now,
      endedAt: body.endedAt || now,
      durationSec: Math.max(0, Math.round(body.durationSec ?? 0)),
      topicSelected: body.topicSelected,
      transcript: Array.isArray(body.transcript) ? body.transcript : [],
      summary: body.summary,
    };

    await storage.appendSession(record);

    if (record.summary?.shortMemoryNote) {
      const memory = await storage.getMemory(validAccount.id);
      const nextNotes = [
        ...memory.recentNotes,
        {
          date: record.startedAt.slice(0, 10),
          note: record.summary.shortMemoryNote,
        },
      ].slice(-10);
      await storage.saveMemory({
        accountId: validAccount.id,
        recentNotes: nextNotes,
        updatedAt: now,
      });
    }

    return NextResponse.json({ session: record }, { status: 201 });
  } catch (error) {
    console.error("Save session error:", error);
    return NextResponse.json(
      { error: "Failed to save session." },
      { status: 500 }
    );
  }
}
