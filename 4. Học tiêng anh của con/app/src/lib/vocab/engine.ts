import type {
  AgeGroup,
  CurriculumUnit,
  CustomVocabItem,
  PlacementStatus,
  SessionRecord,
  SessionVocabEvaluation,
  SessionVocabPlan,
  SessionVocabWordRef,
  TranscriptTurn,
  VocabOutcomeKind,
  VocabProgress,
  VocabSummaryStats,
  VocabWordOutcome,
  VocabWordStatus,
  WordProgress,
} from "@/lib/types";
import { getUnitById, getUnitsForAgeGroup } from "./curriculum";

const REVIEW_INTERVAL_DAYS = [0, 1, 3, 7, 14];
const DAY_MS = 24 * 60 * 60 * 1000;

function addDaysIso(baseIso: string, days: number): string {
  const baseMs = Date.parse(baseIso) || Date.now();
  return new Date(baseMs + days * DAY_MS).toISOString();
}

export function getTargetCountForAgeGroup(ageGroup: AgeGroup): number {
  switch (ageGroup) {
    case "2-3":
      return 2;
    case "4-5":
      return 3;
    case "6-8":
      return 4;
    case "9-12":
    case "13+":
      return 5;
  }
}

export function createDefaultVocabProgress(
  accountId: string,
  ageGroup: AgeGroup,
  options?: {
    placementStatus?: PlacementStatus;
    currentUnitId?: string;
    now?: string;
  }
): VocabProgress {
  const units = getUnitsForAgeGroup(ageGroup);
  const firstUnitId = units[0]?.id ?? "u912_school_life";
  const requestedUnit = options?.currentUnitId
    ? getUnitById(ageGroup, options.currentUnitId)
    : undefined;

  return {
    accountId,
    ageGroup,
    placementStatus: options?.placementStatus ?? "pending",
    currentUnitId: requestedUnit?.id ?? firstUnitId,
    wordStates: {},
    customWords: [],
    generatedUnits: [],
    updatedAt: options?.now ?? new Date().toISOString(),
  };
}

export function normalizeVocabProgress(
  raw: VocabProgress | null | undefined,
  accountId: string,
  ageGroup: AgeGroup
): VocabProgress {
  const generatedUnits = Array.isArray(raw?.generatedUnits)
    ? raw.generatedUnits
    : [];
  const units = getUnitsForAgeGroup(ageGroup, generatedUnits);
  const firstUnitId = units[0]?.id ?? "u912_school_life";
  if (!raw) {
    return createDefaultVocabProgress(accountId, ageGroup);
  }
  const validUnit = getUnitById(ageGroup, raw.currentUnitId, generatedUnits);
  return {
    accountId,
    ageGroup,
    placementStatus:
      raw.placementStatus === "completed" || raw.placementStatus === "skipped"
        ? raw.placementStatus
        : "pending",
    currentUnitId: validUnit ? validUnit.id : firstUnitId,
    wordStates: raw.wordStates && typeof raw.wordStates === "object" ? raw.wordStates : {},
    customWords: Array.isArray(raw.customWords) ? raw.customWords : [],
    generatedUnits,
    placementNote: raw.placementNote,
    syncedSessionIds: Array.isArray(raw.syncedSessionIds)
      ? raw.syncedSessionIds.filter((id): id is string => typeof id === "string")
      : [],
    updatedAt: raw.updatedAt || new Date().toISOString(),
  };
}

function getAllWordsMap(
  ageGroup: AgeGroup,
  customWords: CustomVocabItem[],
  generatedUnits?: CurriculumUnit[]
): Map<string, SessionVocabWordRef> {
  const map = new Map<string, SessionVocabWordRef>();
  for (const unit of getUnitsForAgeGroup(ageGroup, generatedUnits)) {
    for (const w of unit.words) {
      map.set(w.id, {
        id: w.id,
        word: w.word,
        viMeaning: w.viMeaning,
        example: w.example,
      });
    }
  }
  for (const cw of customWords) {
    map.set(cw.id, {
      id: cw.id,
      word: cw.word,
      viMeaning: cw.viMeaning || "",
      isCustom: true,
    });
  }
  return map;
}

export function buildSessionVocabPlan(
  progress: VocabProgress,
  nowIso: string = new Date().toISOString()
): SessionVocabPlan {
  const generatedUnits = progress.generatedUnits ?? [];
  const units = getUnitsForAgeGroup(progress.ageGroup, generatedUnits);
  const currentUnit: CurriculumUnit =
    getUnitById(progress.ageGroup, progress.currentUnitId, generatedUnits) ??
    units[0];

  // Mode 1: First-session conversational placement
  if (progress.placementStatus === "pending") {
    const sampleWords: SessionVocabWordRef[] = [];
    const sampleUnits = units.slice(0, 4);
    for (const unit of sampleUnits) {
      for (const w of unit.words.slice(0, 2)) {
        sampleWords.push({
          id: w.id,
          word: w.word,
          viMeaning: w.viMeaning,
          example: w.example,
        });
      }
    }
    return {
      mode: "placement",
      unitId: currentUnit.id,
      unitTitle: currentUnit.title,
      unitThemeVi: currentUnit.themeVi,
      targetWords: sampleWords.slice(0, 6),
      reviewWords: [],
    };
  }

  // Mode 2: Natural roadmap + spaced repetition
  const targetLimit = getTargetCountForAgeGroup(progress.ageGroup);
  const targetWords: SessionVocabWordRef[] = [];
  const pickedIds = new Set<string>();

  // 1. Prioritize parent-added custom words that are still truly "new"
  for (const cw of progress.customWords) {
    if (targetWords.length >= targetLimit) break;
    const state = progress.wordStates[cw.id];
    if (!state || state.status === "new") {
      targetWords.push({
        id: cw.id,
        word: cw.word,
        viMeaning: cw.viMeaning || "",
        isCustom: true,
      });
      pickedIds.add(cw.id);
    }
  }

  // 2. Fill remaining target slots from current unit using ONLY truly "new" words
  // (words already repeated -> "learning" or mastered -> "mastered" are excluded from new words
  // and handled via spaced-repetition reviewWords instead)
  const unitNewWords = currentUnit.words.filter((w) => {
    if (pickedIds.has(w.id)) return false;
    const st = progress.wordStates[w.id];
    return !st || st.status === "new";
  });

  for (const w of unitNewWords) {
    if (targetWords.length >= targetLimit) break;
    targetWords.push({
      id: w.id,
      word: w.word,
      viMeaning: w.viMeaning,
      example: w.example,
    });
    pickedIds.add(w.id);
  }

  // 3. If current unit has fewer new words left than targetLimit, peek into upcoming units
  if (targetWords.length < targetLimit) {
    const upcomingUnits = units.filter((u) => u.order > currentUnit.order);
    for (const nextUnit of upcomingUnits) {
      if (targetWords.length >= targetLimit) break;
      for (const w of nextUnit.words) {
        if (targetWords.length >= targetLimit) break;
        if (pickedIds.has(w.id)) continue;
        const st = progress.wordStates[w.id];
        if (!st || st.status === "new") {
          targetWords.push({
            id: w.id,
            word: w.word,
            viMeaning: w.viMeaning,
            example: w.example,
          });
          pickedIds.add(w.id);
        }
      }
    }
  }

  // 4. Pick 1-2 due spaced-repetition review words not already in targetWords
  const nowMs = Date.parse(nowIso) || Date.now();
  const allWordsMap = getAllWordsMap(
    progress.ageGroup,
    progress.customWords,
    generatedUnits
  );
  const dueCandidates = Object.values(progress.wordStates)
    .filter((st) => {
      if (pickedIds.has(st.wordId)) return false;
      if (!allWordsMap.has(st.wordId)) return false;
      if (st.status === "new") return false;
      if (!st.nextReviewAt) return false;
      const dueMs = Date.parse(st.nextReviewAt);
      return !Number.isNaN(dueMs) && dueMs <= nowMs;
    })
    .sort((a, b) => {
      const aDue = Date.parse(a.nextReviewAt || "") || 0;
      const bDue = Date.parse(b.nextReviewAt || "") || 0;
      return aDue - bDue;
    });

  const reviewWords: SessionVocabWordRef[] = [];
  for (const st of dueCandidates.slice(0, 2)) {
    const ref = allWordsMap.get(st.wordId);
    if (ref) reviewWords.push(ref);
  }

  return {
    mode: "roadmap",
    unitId: currentUnit.id,
    unitTitle: currentUnit.title,
    unitThemeVi: currentUnit.themeVi,
    targetWords,
    reviewWords,
  };
}

export function applySessionVocabUpdate(
  progress: VocabProgress,
  evaluation: SessionVocabEvaluation,
  nowIso: string = new Date().toISOString()
): VocabProgress {
  const generatedUnits = progress.generatedUnits ?? [];
  const units = getUnitsForAgeGroup(progress.ageGroup, generatedUnits);
  const allWordsMap = getAllWordsMap(
    progress.ageGroup,
    progress.customWords,
    generatedUnits
  );
  const nextStates: Record<string, WordProgress> = { ...progress.wordStates };

  // Apply placement results if applicable
  let nextPlacementStatus = progress.placementStatus;
  let nextUnitId = progress.currentUnitId;
  let nextPlacementNote = progress.placementNote;

  if (evaluation.mode === "placement") {
    nextPlacementStatus = "completed";
    if (evaluation.placementNote?.trim()) {
      nextPlacementNote = evaluation.placementNote.trim();
    }
    if (
      evaluation.recommendedUnitId &&
      getUnitById(progress.ageGroup, evaluation.recommendedUnitId, generatedUnits)
    ) {
      nextUnitId = evaluation.recommendedUnitId;
    }
    if (Array.isArray(evaluation.knownWordIds)) {
      for (const wordId of evaluation.knownWordIds) {
        const ref = allWordsMap.get(wordId);
        if (!ref) continue;
        nextStates[wordId] = {
          wordId,
          word: ref.word,
          status: "mastered",
          exposures: Math.max(1, nextStates[wordId]?.exposures ?? 0),
          correctUses: Math.max(2, nextStates[wordId]?.correctUses ?? 0),
          lastPracticedAt: nowIso,
          reviewStage: 3,
          nextReviewAt: addDaysIso(nowIso, REVIEW_INTERVAL_DAYS[3]),
        };
      }
    }
  }

  // Apply per-word outcomes
  for (const item of evaluation.wordOutcomes ?? []) {
    const ref = allWordsMap.get(item.wordId);
    const wordLabel = ref?.word ?? item.word;
    const prev: WordProgress = nextStates[item.wordId] ?? {
      wordId: item.wordId,
      word: wordLabel,
      status: "new",
      exposures: 0,
      correctUses: 0,
      reviewStage: 0,
    };

    const exposures = prev.exposures + 1;
    let correctUses = prev.correctUses;
    let reviewStage = prev.reviewStage;
    let status: VocabWordStatus = prev.status;

    if (item.outcome === "heard" || item.outcome === "needs_pronunciation") {
      status = prev.status === "mastered" ? "mastered" : "learning";
      reviewStage = Math.max(1, prev.reviewStage);
    } else if (item.outcome === "repeated") {
      correctUses += 1;
      if (correctUses >= 2 || prev.status === "mastered") {
        status = "mastered";
        reviewStage = Math.min(REVIEW_INTERVAL_DAYS.length - 1, Math.max(2, prev.reviewStage + 1));
      } else {
        status = "learning";
        reviewStage = Math.max(1, prev.reviewStage);
      }
    } else if (item.outcome === "used_independently") {
      correctUses += 1;
      reviewStage = Math.min(REVIEW_INTERVAL_DAYS.length - 1, Math.max(2, prev.reviewStage + 1));
      status = "mastered";
    }

    const intervalDays = REVIEW_INTERVAL_DAYS[reviewStage] ?? 1;
    nextStates[item.wordId] = {
      wordId: item.wordId,
      word: wordLabel,
      status,
      exposures,
      correctUses,
      lastPracticedAt: nowIso,
      reviewStage,
      nextReviewAt: addDaysIso(nowIso, intervalDays),
    };
  }

  // Auto-advance to next unit if >= 80% of current unit words are mastered
  const activeUnit =
    getUnitById(progress.ageGroup, nextUnitId, generatedUnits) ?? units[0];
  if (activeUnit && activeUnit.words.length > 0) {
    const masteredInUnit = activeUnit.words.filter(
      (w) => nextStates[w.id]?.status === "mastered"
    ).length;
    const ratio = masteredInUnit / activeUnit.words.length;
    if (ratio >= 0.8) {
      const nextUnit = units.find((u) => u.order === activeUnit.order + 1);
      if (nextUnit) {
        nextUnitId = nextUnit.id;
      }
    }
  }

  return {
    ...progress,
    placementStatus: nextPlacementStatus,
    currentUnitId: nextUnitId,
    wordStates: nextStates,
    placementNote: nextPlacementNote,
    updatedAt: nowIso,
  };
}

export function setWordStatusManually(
  progress: VocabProgress,
  wordId: string,
  wordLabel: string,
  status: VocabWordStatus,
  nowIso: string = new Date().toISOString()
): VocabProgress {
  const prev = progress.wordStates[wordId];
  const nextStates = { ...progress.wordStates };

  if (status === "new") {
    delete nextStates[wordId];
  } else if (status === "learning") {
    nextStates[wordId] = {
      wordId,
      word: wordLabel,
      status: "learning",
      exposures: Math.max(1, prev?.exposures ?? 1),
      correctUses: prev?.correctUses ?? 0,
      lastPracticedAt: nowIso,
      reviewStage: 1,
      nextReviewAt: addDaysIso(nowIso, 1),
    };
  } else {
    nextStates[wordId] = {
      wordId,
      word: wordLabel,
      status: "mastered",
      exposures: Math.max(2, prev?.exposures ?? 2),
      correctUses: Math.max(2, prev?.correctUses ?? 2),
      lastPracticedAt: nowIso,
      reviewStage: 3,
      nextReviewAt: addDaysIso(nowIso, 7),
    };
  }

  return {
    ...progress,
    wordStates: nextStates,
    updatedAt: nowIso,
  };
}

export function getVocabSummaryStats(
  progress: VocabProgress,
  nowIso: string = new Date().toISOString()
): VocabSummaryStats {
  const generatedUnits = progress.generatedUnits ?? [];
  const units = getUnitsForAgeGroup(progress.ageGroup, generatedUnits);
  const currentUnit =
    getUnitById(progress.ageGroup, progress.currentUnitId, generatedUnits) ??
    units[0];
  const nowMs = Date.parse(nowIso) || Date.now();

  const currentUnitMastered = currentUnit
    ? currentUnit.words.filter(
        (w) => progress.wordStates[w.id]?.status === "mastered"
      ).length
    : 0;

  let totalMastered = 0;
  let totalLearning = 0;
  let dueForReview = 0;

  for (const st of Object.values(progress.wordStates)) {
    if (st.status === "mastered") totalMastered += 1;
    else if (st.status === "learning") totalLearning += 1;

    if (st.status !== "new" && st.nextReviewAt) {
      const dueMs = Date.parse(st.nextReviewAt);
      if (!Number.isNaN(dueMs) && dueMs <= nowMs) {
        dueForReview += 1;
      }
    }
  }

  return {
    placementStatus: progress.placementStatus,
    currentUnitId: currentUnit?.id ?? "",
    currentUnitOrder: currentUnit?.order ?? 1,
    currentUnitTitle: currentUnit?.title ?? "Unit 1",
    currentUnitThemeVi: currentUnit?.themeVi ?? "",
    currentUnitMastered,
    currentUnitTotal: currentUnit?.words.length ?? 0,
    totalUnits: units.length,
    totalMastered,
    totalLearning,
    dueForReview,
    customWordsCount: progress.customWords.length,
  };
}

const OUTCOME_RANK: Record<VocabOutcomeKind, number> = {
  heard: 1,
  needs_pronunciation: 2,
  repeated: 3,
  used_independently: 4,
};

const PRONUNCIATION_CORRECTION_CUE =
  /\b(try again|say it again|one more time|watch my mouth|look at my mouth|listen closely|pronunciation|tune-up|pop the|put a little|at the end|stress the|almost!|give it another try|let's try)\b/i;

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function buildWordMatcher(rawWord: string): RegExp | null {
  const cleaned = rawWord.trim().toLowerCase();
  if (!cleaned) return null;
  if (cleaned.includes(" ") || cleaned.includes("-")) {
    return new RegExp(`\\b${escapeRegExp(cleaned).replace(/\s+/g, "\\s+")}\\b`, "i");
  }
  const escaped = escapeRegExp(cleaned);
  if (cleaned.length <= 2) {
    return new RegExp(`\\b${escaped}\\b`, "i");
  }
  // Allow common English inflections (plural -s/-es, -ing, -ed) without matching unrelated words
  return new RegExp(`\\b${escaped}(?:s|es|ed|ing)?\\b`, "i");
}

/**
 * Deterministically scans learner turns in a transcript against ALL curriculum units
 * (including AI-generated units) and custom parent words so any word the learner
 * actually spoke is guaranteed to be ticked in unit history, even outside today's planned words.
 */
export function extractSpokenOutcomesFromTranscript(
  transcript: TranscriptTurn[],
  ageGroup: AgeGroup,
  customWords: CustomVocabItem[] = [],
  generatedUnits?: CurriculumUnit[]
): VocabWordOutcome[] {
  if (!Array.isArray(transcript) || transcript.length === 0) return [];

  const allWordsMap = getAllWordsMap(ageGroup, customWords, generatedUnits);
  const matchers: Array<{ id: string; word: string; regex: RegExp }> = [];
  for (const ref of allWordsMap.values()) {
    const regex = buildWordMatcher(ref.word);
    if (regex) {
      matchers.push({ id: ref.id, word: ref.word, regex });
    }
  }

  const isYoungChild = ageGroup === "2-3" || ageGroup === "4-5";
  const detected = new Map<string, VocabWordOutcome>();
  const correctedIds = new Set<string>();

  for (let i = 0; i < transcript.length; i++) {
    const turn = transcript[i];
    if (turn.role !== "user" || !turn.text) continue;

    // Look at the immediately preceding assistant turn (if any) to tell repeated vs independent
    let prevAssistantText = "";
    for (let j = i - 1; j >= 0; j--) {
      if (transcript[j].role === "assistant") {
        prevAssistantText = transcript[j].text || "";
        break;
      }
      if (transcript[j].role === "user") break;
    }

    // Look at the immediately following assistant turn (if any) to see if teacher corrected pronunciation
    let nextAssistantText = "";
    for (let j = i + 1; j < transcript.length; j++) {
      if (transcript[j].role === "assistant") {
        nextAssistantText = transcript[j].text || "";
        break;
      }
      if (transcript[j].role === "user") break;
    }

    const teacherIsCorrecting = nextAssistantText
      ? PRONUNCIATION_CORRECTION_CUE.test(nextAssistantText)
      : false;

    for (const m of matchers) {
      if (!m.regex.test(turn.text)) continue;

      const correctedThisWord =
        teacherIsCorrecting && m.regex.test(nextAssistantText);

      let outcome: VocabOutcomeKind;
      if (correctedThisWord) {
        correctedIds.add(m.id);
        outcome = "needs_pronunciation";
      } else {
        const echoedTeacher = prevAssistantText
          ? m.regex.test(prevAssistantText)
          : false;
        outcome = echoedTeacher ? "repeated" : "used_independently";
      }

      // For older learners (6+), if the word required pronunciation correction in this session,
      // keep it at "needs_pronunciation" so they confirm it cleanly on a future session before mastering.
      if (!isYoungChild && correctedIds.has(m.id)) {
        detected.set(m.id, {
          wordId: m.id,
          word: m.word,
          outcome: "needs_pronunciation",
        });
        continue;
      }

      const existing = detected.get(m.id);
      if (!existing || OUTCOME_RANK[outcome] > OUTCOME_RANK[existing.outcome]) {
        detected.set(m.id, { wordId: m.id, word: m.word, outcome });
      }
    }
  }

  return Array.from(detected.values());
}

/**
 * Merges AI-evaluated outcomes (primary) with deterministic transcript scan outcomes (secondary).
 * Preserves explicit AI "needs_pronunciation" flags so regex fallback never over-promotes a
 * mispronounced word to mastered; otherwise keeps the stronger mastery outcome per wordId.
 */
export function mergeVocabOutcomes(
  primary: VocabWordOutcome[],
  secondary: VocabWordOutcome[]
): VocabWordOutcome[] {
  const map = new Map<string, VocabWordOutcome>();
  const aiNeedsPronunciation = new Set<string>();

  for (const item of primary) {
    if (item.outcome === "needs_pronunciation") {
      aiNeedsPronunciation.add(item.wordId);
    }
    const existing = map.get(item.wordId);
    if (!existing || OUTCOME_RANK[item.outcome] > OUTCOME_RANK[existing.outcome]) {
      map.set(item.wordId, item);
    }
  }

  for (const item of secondary) {
    if (aiNeedsPronunciation.has(item.wordId)) {
      continue;
    }
    const existing = map.get(item.wordId);
    if (!existing || OUTCOME_RANK[item.outcome] > OUTCOME_RANK[existing.outcome]) {
      map.set(item.wordId, item);
    }
  }

  return Array.from(map.values());
}

/**
 * Retroactively scans saved past sessions (idempotently via syncedSessionIds) so any
 * curriculum words the learner already spoke in earlier sessions get ticked in unit history
 * and removed from the new-words queue.
 */
export function syncVocabProgressFromSessions(
  progress: VocabProgress,
  sessions: SessionRecord[],
  nowIso: string = new Date().toISOString()
): {
  progress: VocabProgress;
  syncedSessionsCount: number;
  wordsUpdatedCount: number;
} {
  const alreadySynced = new Set(progress.syncedSessionIds ?? []);
  const chronological = [...sessions].sort((a, b) =>
    (a.startedAt || "").localeCompare(b.startedAt || "")
  );

  let current = progress;
  let syncedSessionsCount = 0;
  const updatedWordIds = new Set<string>();

  for (const sess of chronological) {
    if (!sess.id || alreadySynced.has(sess.id)) continue;

    const fromTranscript = extractSpokenOutcomesFromTranscript(
      sess.transcript ?? [],
      current.ageGroup,
      current.customWords,
      current.generatedUnits
    );
    const fromSummary = Array.isArray(sess.summary?.vocabPracticed)
      ? sess.summary.vocabPracticed
      : [];
    const merged = mergeVocabOutcomes(fromSummary, fromTranscript);

    if (merged.length > 0) {
      const beforeStates = current.wordStates;
      current = applySessionVocabUpdate(
        current,
        {
          mode: "roadmap",
          wordOutcomes: merged,
        },
        sess.endedAt || sess.startedAt || nowIso
      );
      for (const item of merged) {
        const before = beforeStates[item.wordId]?.status ?? "new";
        const after = current.wordStates[item.wordId]?.status ?? "new";
        if (after !== before || !beforeStates[item.wordId]) {
          updatedWordIds.add(item.wordId);
        }
      }
    }

    alreadySynced.add(sess.id);
    syncedSessionsCount += 1;
  }

  const nextSyncedIds = Array.from(alreadySynced).slice(-300);
  current = {
    ...current,
    syncedSessionIds: nextSyncedIds,
    updatedAt: nowIso,
  };

  return {
    progress: current,
    syncedSessionsCount,
    wordsUpdatedCount: updatedWordIds.size,
  };
}
