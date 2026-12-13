import crypto from "crypto";
import { NextResponse } from "next/server";
import { getAdminSession } from "@/lib/auth";
import { getStorage } from "@/lib/storage";
import {
  findCurriculumWord,
  getUnitById,
  getUnitsForAgeGroup,
} from "@/lib/vocab/curriculum";
import {
  getVocabSummaryStats,
  setWordStatusManually,
} from "@/lib/vocab/engine";
import { generateAiExpansionUnit } from "@/lib/vocab/generator";
import type { PlacementStatus, VocabWordStatus } from "@/lib/types";

interface RouteContext {
  params: Promise<{ accountId: string }>;
}

export async function GET(_request: Request, context: RouteContext) {
  const admin = await getAdminSession();
  if (!admin) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { accountId } = await context.params;
  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const account = accounts.find((a) => a.id === accountId);
  if (!account) {
    return NextResponse.json({ error: "Account not found" }, { status: 404 });
  }

  const progress = await storage.getVocabProgress(account.id, account.ageGroup);
  const units = getUnitsForAgeGroup(account.ageGroup, progress.generatedUnits);
  const stats = getVocabSummaryStats(progress);

  return NextResponse.json({
    account: {
      id: account.id,
      name: account.name,
      ageGroup: account.ageGroup,
    },
    progress,
    units,
    stats,
  });
}

export async function PATCH(request: Request, context: RouteContext) {
  const admin = await getAdminSession();
  if (!admin) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { accountId } = await context.params;
  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const account = accounts.find((a) => a.id === accountId);
  if (!account) {
    return NextResponse.json({ error: "Account not found" }, { status: 404 });
  }

  const body = (await request.json()) as {
    action?:
      | "set_unit"
      | "set_placement"
      | "set_word_status"
      | "add_custom_word"
      | "remove_custom_word"
      | "generate_unit";
    unitId?: string;
    placementStatus?: PlacementStatus;
    wordId?: string;
    status?: VocabWordStatus;
    word?: string;
    viMeaning?: string;
    topic?: string;
  };

  let progress = await storage.getVocabProgress(account.id, account.ageGroup);
  const now = new Date().toISOString();

  switch (body.action) {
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
      break;
    }

    case "add_custom_word": {
      const cleanWord = typeof body.word === "string" ? body.word.trim().slice(0, 80) : "";
      if (!cleanWord) {
        return NextResponse.json(
          { error: "Word cannot be empty" },
          { status: 400 }
        );
      }
      const exists = progress.customWords.some(
        (c) => c.word.toLowerCase() === cleanWord.toLowerCase()
      );
      if (exists) {
        return NextResponse.json(
          { error: "Word already exists in custom list" },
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

    default:
      return NextResponse.json({ error: "Invalid action" }, { status: 400 });
  }

  await storage.saveVocabProgress(progress);
  const units = getUnitsForAgeGroup(account.ageGroup, progress.generatedUnits);
  const stats = getVocabSummaryStats(progress, now);

  return NextResponse.json({ progress, units, stats });
}
