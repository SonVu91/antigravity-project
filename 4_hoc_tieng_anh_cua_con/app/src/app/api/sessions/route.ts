import crypto from "crypto";
import { NextResponse } from "next/server";
import {
  getAdminSession,
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { getStorage } from "@/lib/storage";
import { checkRateLimit } from "@/lib/rate-limit";
import {
  applySessionVocabUpdate,
  extractSpokenOutcomesFromTranscript,
  getVocabSummaryStats,
  mergeVocabOutcomes,
} from "@/lib/vocab/engine";
import type {
  AvatarId,
  BillingTier,
  SessionRecord,
  SessionSummary,
  SessionVocabEvaluation,
  TranscriptTurn,
  VocabSummaryStats,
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

  const limit = checkRateLimit(`sessions:${learner.accountId}`, 20, 10 * 60 * 1000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many session save requests. Please wait a moment." },
      {
        status: 429,
        headers: { "Retry-After": String(limit.retryAfterSec) },
      }
    );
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
      billingTier?: BillingTier;
      sessionStatus?: "active" | "completed";
      topicSelected?: string;
      transcript?: TranscriptTurn[];
      summary?: SessionSummary;
      vocabEvaluation?: SessionVocabEvaluation | null;
    };

    const now = new Date().toISOString();
    const billingTier: BillingTier =
      body.billingTier === "paid" ? "paid" : "free";
    const sessionStatus =
      body.sessionStatus === "active" ? "active" : "completed";
    const record: SessionRecord = {
      id: body.id || `sess_${crypto.randomBytes(6).toString("hex")}`,
      accountId: validAccount.id,
      avatarId: body.avatarId || "puppy",
      startedAt: body.startedAt || now,
      endedAt: body.endedAt || now,
      durationSec: Math.max(0, Math.round(body.durationSec ?? 0)),
      billingTier,
      sessionStatus,
      topicSelected:
        typeof body.topicSelected === "string"
          ? body.topicSelected.slice(0, 120)
          : undefined,
      transcript: Array.isArray(body.transcript)
        ? body.transcript.slice(-200).map((t) => ({
            role: t.role === "user" ? ("user" as const) : ("assistant" as const),
            text: typeof t.text === "string" ? t.text.slice(0, 1500) : "",
            timestamp: typeof t.timestamp === "string" ? t.timestamp : now,
            ...(typeof t.viTranslation === "string"
              ? { viTranslation: t.viTranslation.slice(0, 1500) }
              : {}),
          }))
        : [],
      summary: body.summary,
    };

    await storage.appendSession(record);

    if (sessionStatus === "active") {
      return NextResponse.json({ ok: true, id: record.id });
    }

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

    let vocabStats: VocabSummaryStats | undefined;
    const currentVocab = await storage.getVocabProgress(
      validAccount.id,
      validAccount.ageGroup
    );
    const transcriptOutcomes = extractSpokenOutcomesFromTranscript(
      record.transcript,
      validAccount.ageGroup,
      currentVocab.customWords,
      currentVocab.generatedUnits
    );
    const mergedOutcomes = mergeVocabOutcomes(
      body.vocabEvaluation?.wordOutcomes ?? [],
      transcriptOutcomes
    );

    if (body.vocabEvaluation || mergedOutcomes.length > 0) {
      const effectiveEval: SessionVocabEvaluation = body.vocabEvaluation
        ? {
            ...body.vocabEvaluation,
            wordOutcomes: mergedOutcomes,
          }
        : {
            mode: "roadmap",
            wordOutcomes: mergedOutcomes,
          };
      const updatedVocab = applySessionVocabUpdate(
        currentVocab,
        effectiveEval,
        now
      );
      const nextSynced = Array.from(
        new Set([...(updatedVocab.syncedSessionIds ?? []), record.id])
      ).slice(-300);
      const finalVocab = {
        ...updatedVocab,
        syncedSessionIds: nextSynced,
      };
      await storage.saveVocabProgress(finalVocab);
      vocabStats = getVocabSummaryStats(finalVocab, now);
    }

    return NextResponse.json({ session: record, vocabStats }, { status: 201 });
  } catch (error) {
    console.error("Save session error:", error);
    return NextResponse.json(
      { error: "Failed to save session." },
      { status: 500 }
    );
  }
}
