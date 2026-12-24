import crypto from "crypto";
import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { checkRateLimit } from "@/lib/rate-limit";
import { getStorage } from "@/lib/storage";
import {
  findCurriculumWord,
  getUnitById,
  getUnitsForAgeGroup,
} from "@/lib/vocab/curriculum";
import {
  getVocabSummaryStats,
  setWordStatusManually,
  syncVocabProgressFromSessions,
} from "@/lib/vocab/engine";
import { generateAiExpansionUnit } from "@/lib/vocab/generator";
import type { PlacementStatus, VocabWordStatus } from "@/lib/types";

export async function GET() {
  const session = await getLearnerSession();
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const account = accounts.find((a) =>
    isLearnerSessionValidForAccount(session, a)
  );
  if (!account) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const progress = await storage.getVocabProgress(account.id, account.ageGroup);
  const units = getUnitsForAgeGroup(account.ageGroup, progress.generatedUnits);
  const stats = getVocabSummaryStats(progress);

  return NextResponse.json({
    stats,
    progress,
    units,
    todayHint: account.todayHint || "",
  });
}

export async function PATCH(request: Request) {
  const session = await getLearnerSession();
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const limit = checkRateLimit(
    `vocab-patch:${session.accountId}`,
    60,
    10 * 60 * 1000
  );
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Quá nhiều thao tác liên tiếp. Vui lòng thử lại sau giây lát." },
      { status: 429, headers: { "Retry-After": String(limit.retryAfterSec) } }
    );
  }

  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const accountIdx = accounts.findIndex((a) =>
    isLearnerSessionValidForAccount(session, a)
  );
  if (accountIdx < 0) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const account = accounts[accountIdx];
  const body = (await request.json()) as {
    action?:
      | "set_unit"
      | "set_placement"
      | "set_word_status"
      | "add_custom_word"
      | "remove_custom_word"
      | "set_today_hint"
      | "generate_unit"
      | "sync_from_history";
    unitId?: string;
    placementStatus?: PlacementStatus;
    wordId?: string;
    status?: VocabWordStatus;
    word?: string;
    viMeaning?: string;
    todayHint?: string;
    topic?: string;
  };

  const now = new Date().toISOString();
  let progress = await storage.getVocabProgress(account.id, account.ageGroup);
  let nextTodayHint = account.todayHint || "";

  let syncedSessionsCount: number | undefined;
  let wordsUpdatedCount: number | undefined;

  switch (body.action) {
    case "set_today_hint": {
      nextTodayHint =
        typeof body.todayHint === "string"
          ? body.todayHint.trim().slice(0, 400)
          : "";
      const nextAccounts = accounts.map((acc, idx) =>
        idx === accountIdx
          ? { ...acc, todayHint: nextTodayHint, updatedAt: now }
          : acc
      );
      await storage.saveAccounts({ accounts: nextAccounts });
      break;
    }

    case "set_unit": {
      if (
        !body.unitId ||
        !getUnitById(account.ageGroup, body.unitId, progress.generatedUnits)
      ) {
        return NextResponse.json({ error: "Invalid unitId" }, { status: 400 });
      }
      progress = {
        ...progress,
        currentUnitId: body.unitId,
        placementStatus:
          progress.placementStatus === "pending"
            ? "skipped"
            : progress.placementStatus,
        updatedAt: now,
      };
      await storage.saveVocabProgress(progress);
      break;
    }

    case "set_placement": {
      if (
        body.placementStatus !== "pending" &&
        body.placementStatus !== "completed" &&
        body.placementStatus !== "skipped"
      ) {
        return NextResponse.json(
          { error: "Invalid placementStatus" },
          { status: 400 }
        );
      }
      progress = {
        ...progress,
        placementStatus: body.placementStatus,
        updatedAt: now,
      };
      await storage.saveVocabProgress(progress);
      break;
    }

    case "set_word_status": {
      if (
        !body.wordId ||
        (body.status !== "new" &&
          body.status !== "learning" &&
          body.status !== "mastered")
      ) {
        return NextResponse.json(
          { error: "Invalid wordId or status" },
          { status: 400 }
        );
      }
      const curriculumMatch = findCurriculumWord(
        account.ageGroup,
        body.wordId,
        progress.generatedUnits
      );
      const customMatch = progress.customWords.find(
        (c) => c.id === body.wordId
      );
      const wordLabel =
        curriculumMatch?.word.word ??
        customMatch?.word ??
        progress.wordStates[body.wordId]?.word;
      if (!wordLabel) {
        return NextResponse.json({ error: "Word not found" }, { status: 404 });
      }
      progress = setWordStatusManually(
        progress,
        body.wordId,
        wordLabel,
        body.status,
        now
      );
      await storage.saveVocabProgress(progress);
      break;
    }

    case "add_custom_word": {
      const cleanWord =
        typeof body.word === "string" ? body.word.trim().slice(0, 80) : "";
      if (!cleanWord) {
        return NextResponse.json(
          { error: "Vui lòng nhập từ vựng tiếng Anh." },
          { status: 400 }
        );
      }
      const exists = progress.customWords.some(
        (c) => c.word.toLowerCase() === cleanWord.toLowerCase()
      );
      if (exists) {
        return NextResponse.json(
          { error: "Từ này đã có trong danh sách ưu tiên." },
          { status: 409 }
        );
      }
      const cleanMeaning =
        typeof body.viMeaning === "string"
          ? body.viMeaning.trim().slice(0, 120)
          : undefined;
      const newCustom = {
        id: `cw_${crypto.randomBytes(4).toString("hex")}`,
        word: cleanWord,
        viMeaning: cleanMeaning || undefined,
        addedAt: now,
        source: "parent" as const,
      };
      progress = {
        ...progress,
        customWords: [newCustom, ...progress.customWords].slice(0, 50),
        updatedAt: now,
      };
      await storage.saveVocabProgress(progress);
      break;
    }

    case "remove_custom_word": {
      if (!body.wordId) {
        return NextResponse.json({ error: "Missing wordId" }, { status: 400 });
      }
      const nextStates = { ...progress.wordStates };
      delete nextStates[body.wordId];
      progress = {
        ...progress,
        customWords: progress.customWords.filter((c) => c.id !== body.wordId),
        wordStates: nextStates,
        updatedAt: now,
      };
      await storage.saveVocabProgress(progress);
      break;
    }

    case "generate_unit": {
      try {
        const newUnit = await generateAiExpansionUnit(
          account,
          progress,
          body.topic
        );
        const existingGen = progress.generatedUnits ?? [];
        progress = {
          ...progress,
          generatedUnits: [...existingGen, newUnit],
          currentUnitId: newUnit.id,
          placementStatus:
            progress.placementStatus === "pending"
              ? "skipped"
              : progress.placementStatus,
          updatedAt: now,
        };
        await storage.saveVocabProgress(progress);
      } catch (err) {
        return NextResponse.json(
          {
            error:
              err instanceof Error
                ? err.message
                : "Không thể tạo thêm Unit mới lúc này.",
          },
          { status: 500 }
        );
      }
      break;
    }

    case "sync_from_history": {
      const pastSessions = await storage.listSessions(account.id, 100);
      const synced = syncVocabProgressFromSessions(progress, pastSessions, now);
      progress = synced.progress;
      syncedSessionsCount = synced.syncedSessionsCount;
      wordsUpdatedCount = synced.wordsUpdatedCount;
      await storage.saveVocabProgress(progress);
      break;
    }

    default:
      return NextResponse.json({ error: "Invalid action" }, { status: 400 });
  }

  const units = getUnitsForAgeGroup(account.ageGroup, progress.generatedUnits);
  const stats = getVocabSummaryStats(progress, now);

  return NextResponse.json({
    stats,
    progress,
    units,
    todayHint: nextTodayHint,
    ...(typeof syncedSessionsCount === "number"
      ? { syncedSessionsCount, wordsUpdatedCount }
      : {}),
  });
}
