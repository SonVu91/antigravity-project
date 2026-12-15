import { describe, expect, it } from "vitest";
import { getUnitsForAgeGroup } from "./curriculum";
import {
  applySessionVocabUpdate,
  buildSessionVocabPlan,
  createDefaultVocabProgress,
  extractSpokenOutcomesFromTranscript,
  getVocabSummaryStats,
  mergeVocabOutcomes,
  setWordStatusManually,
  syncVocabProgressFromSessions,
} from "./engine";

describe("Vocabulary Roadmap & SRS Engine", () => {
  it("provides 15 authoritative American English curriculum units (150 words) per age group", () => {
    const groups = ["2-3", "4-5", "6-8", "9-12", "13+"] as const;
    for (const g of groups) {
      const units = getUnitsForAgeGroup(g);
      expect(units).toHaveLength(15);
      for (const u of units) {
        expect(u.words).toHaveLength(10);
        expect(u.level).toBeGreaterThanOrEqual(1);
        expect(u.level).toBeLessThanOrEqual(3);
        expect(u.sourceStandard.length).toBeGreaterThan(5);
      }
    }
  });

  it("builds a placement plan on first session when placementStatus is pending", () => {
    const progress = createDefaultVocabProgress("acc_1", "6-8");
    expect(progress.placementStatus).toBe("pending");

    const plan = buildSessionVocabPlan(progress, "2026-12-13T10:00:00Z");
    expect(plan.mode).toBe("placement");
    expect(plan.targetWords.length).toBeGreaterThanOrEqual(4);
    expect(plan.reviewWords).toHaveLength(0);
  });

  it("completes placement, marks known words mastered, and places learner in recommended unit", () => {
    const progress = createDefaultVocabProgress("acc_1", "6-8");
    const updated = applySessionVocabUpdate(
      progress,
      {
        mode: "placement",
        recommendedUnitId: "u68_routine",
        knownWordIds: ["u68_backpack", "u68_teacher"],
        placementNote: "Bé đã quen từ vựng trường học cơ bản, sẵn sàng vào Unit 2.",
        wordOutcomes: [
          { wordId: "u68_backpack", word: "backpack", outcome: "used_independently" },
        ],
      },
      "2026-12-13T10:00:00Z"
    );

    expect(updated.placementStatus).toBe("completed");
    expect(updated.currentUnitId).toBe("u68_routine");
    expect(updated.wordStates["u68_backpack"]?.status).toBe("mastered");
    expect(updated.wordStates["u68_teacher"]?.status).toBe("mastered");
    expect(updated.placementNote).toContain("Unit 2");
  });

  it("selects 2 focused new words per session for 2-3 toddler zero-beginners", () => {
    const progress = createDefaultVocabProgress("acc_toddler", "2-3", {
      placementStatus: "completed",
      currentUnitId: "u23_animals",
      now: "2026-12-13T10:00:00Z",
    });
    const plan = buildSessionVocabPlan(progress, "2026-12-13T10:00:00Z");
    expect(plan.mode).toBe("roadmap");
    expect(plan.targetWords).toHaveLength(2);
  });

  it("prioritizes parent custom words and includes due spaced-repetition review words", () => {
    let progress = createDefaultVocabProgress("acc_2", "4-5", {
      placementStatus: "completed",
      currentUnitId: "u45_snacks",
      now: "2026-12-10T10:00:00Z",
    });

    progress = {
      ...progress,
      customWords: [
        {
          id: "cw_butterfly",
          word: "butterfly",
          viMeaning: "con bướm",
          addedAt: "2026-12-10T10:00:00Z",
          source: "parent",
        },
      ],
      wordStates: {
        u45_sunny: {
          wordId: "u45_sunny",
          word: "sunny",
          status: "learning",
          exposures: 1,
          correctUses: 1,
          lastPracticedAt: "2026-12-10T10:00:00Z",
          reviewStage: 1,
          nextReviewAt: "2026-12-11T10:00:00Z",
        },
      },
    };

    const plan = buildSessionVocabPlan(progress, "2026-12-13T10:00:00Z");
    expect(plan.mode).toBe("roadmap");
    expect(plan.targetWords).toHaveLength(3); // 4-5 age group picks 3 target words
    expect(plan.targetWords[0].id).toBe("cw_butterfly");
    expect(plan.targetWords[0].isCustom).toBe(true);
    expect(plan.reviewWords.map((w) => w.id)).toContain("u45_sunny");
  });

  it("auto-advances to the next unit once >= 80% of current unit words are mastered", () => {
    const units = getUnitsForAgeGroup("2-3");
    const unit1 = units[0];
    const unit2 = units[1];

    let progress = createDefaultVocabProgress("acc_3", "2-3", {
      placementStatus: "completed",
      currentUnitId: unit1.id,
      now: "2026-12-13T10:00:00Z",
    });

    // Master 8 of 10 words (80% >= 80%) via used_independently (young child threshold = 1)
    progress = applySessionVocabUpdate(
      progress,
      {
        mode: "roadmap",
        wordOutcomes: unit1.words.slice(0, 8).map((w) => ({
          wordId: w.id,
          word: w.word,
          outcome: "used_independently",
        })),
      },
      "2026-12-13T10:00:00Z"
    );

    expect(progress.currentUnitId).toBe(unit2.id);
    const stats = getVocabSummaryStats(progress, "2026-12-13T10:00:00Z");
    expect(stats.currentUnitId).toBe(unit2.id);
    expect(stats.totalMastered).toBe(8);
  });

  it("includes AI-generated expansion units in plans and stats", () => {
    const aiUnit = {
      id: "uai_68_dino",
      order: 16,
      level: 4,
      levelLabel: "Level 4: AI Expansion",
      ageGroup: "6-8" as const,
      title: "Unit 16: Dinosaurs",
      themeVi: "Khủng long",
      sourceStandard: "AI Expansion · General American English",
      description: "Fun dinosaur words.",
      isAiGenerated: true,
      words: [
        { id: "uai_68_dino_trex", word: "T-Rex", viMeaning: "khủng long bạo chúa", example: "A giant T-Rex!" },
        { id: "uai_68_dino_claw", word: "claw", viMeaning: "móng vuốt", example: "Sharp dinosaur claws!" },
      ],
    };

    const progress = {
      ...createDefaultVocabProgress("acc_5", "6-8", {
        placementStatus: "completed",
      }),
      generatedUnits: [aiUnit],
      currentUnitId: aiUnit.id,
    };

    const plan = buildSessionVocabPlan(progress, "2026-12-13T10:00:00Z");
    expect(plan.unitId).toBe(aiUnit.id);
    expect(plan.targetWords.map((w) => w.word)).toContain("T-Rex");

    const stats = getVocabSummaryStats(progress, "2026-12-13T10:00:00Z");
    expect(stats.totalUnits).toBe(16);
    expect(stats.currentUnitTitle).toBe("Unit 16: Dinosaurs");
  });

  it("supports manual parent override of word status", () => {
    const progress = createDefaultVocabProgress("acc_4", "9-12", {
      placementStatus: "skipped",
    });
    const mastered = setWordStatusManually(
      progress,
      "u912_science",
      "science",
      "mastered",
      "2026-12-13T10:00:00Z"
    );
    expect(mastered.wordStates["u912_science"]?.status).toBe("mastered");

    const reset = setWordStatusManually(
      mastered,
      "u912_science",
      "science",
      "new",
      "2026-12-13T10:00:00Z"
    );
    expect(reset.wordStates["u912_science"]).toBeUndefined();
  });

  it("scans cross-unit spoken words, excludes repeated/mastered words from new targets, and syncs past history idempotently", () => {
    const transcript = [
      {
        role: "assistant" as const,
        text: "Look, a dog! Woof woof! Can you say dog?",
        timestamp: "2026-12-14T10:00:00Z",
      },
      {
        role: "user" as const,
        text: "dog",
        timestamp: "2026-12-14T10:00:05Z",
      },
      {
        role: "assistant" as const,
        text: "Yay! What snack do you like?",
        timestamp: "2026-12-14T10:00:10Z",
      },
      {
        role: "user" as const,
        text: "I like red apples and mom!",
        timestamp: "2026-12-14T10:00:15Z",
      },
    ];

    const outcomes = extractSpokenOutcomesFromTranscript(transcript, "2-3");
    const byId = new Map(outcomes.map((o) => [o.wordId, o.outcome]));
    // Echoed right after teacher -> repeated
    expect(byId.get("u23_dog")).toBe("repeated");
    // Spoken spontaneously from other units (Colors, Fruits, Family) -> used_independently
    expect(byId.get("u23_red")).toBe("used_independently");
    expect(byId.get("u23_apple")).toBe("used_independently");
    expect(byId.get("u23_mom")).toBe("used_independently");

    const initial = createDefaultVocabProgress("acc_sync", "2-3", {
      placementStatus: "completed",
      currentUnitId: "u23_animals",
      now: "2026-12-14T09:00:00Z",
    });

    const sessions = [
      {
        id: "sess_hist_1",
        accountId: "acc_sync",
        avatarId: "puppy" as const,
        startedAt: "2026-12-14T10:00:00Z",
        endedAt: "2026-12-14T10:05:00Z",
        durationSec: 300,
        transcript,
      },
    ];

    const firstSync = syncVocabProgressFromSessions(
      initial,
      sessions,
      "2026-12-14T10:06:00Z"
    );
    expect(firstSync.syncedSessionsCount).toBe(1);
    expect(firstSync.progress.wordStates["u23_dog"]?.status).toBe("learning");
    expect(firstSync.progress.wordStates["u23_red"]?.status).toBe("mastered");
    expect(firstSync.progress.wordStates["u23_apple"]?.status).toBe("mastered");
    expect(firstSync.progress.wordStates["u23_mom"]?.status).toBe("mastered");

    // Next session plan must exclude BOTH "learning" (dog) AND "mastered" words from targetWords (new words)
    const nextPlan = buildSessionVocabPlan(
      firstSync.progress,
      "2026-12-14T11:00:00Z"
    );
    expect(nextPlan.targetWords.map((w) => w.id)).not.toContain("u23_dog");
    expect(nextPlan.targetWords).toHaveLength(2);

    // Running sync a second time must be idempotent (does not double-count dog into mastered)
    const secondSync = syncVocabProgressFromSessions(
      firstSync.progress,
      sessions,
      "2026-12-14T12:00:00Z"
    );
    expect(secondSync.syncedSessionsCount).toBe(0);
    expect(secondSync.progress.wordStates["u23_dog"]?.status).toBe("learning");
  });

  it("applies age-tiered pronunciation correction rules (toddlers can recover same-session; 6+ stays learning until next clean session)", () => {
    const correctedThenFixedTranscript = [
      {
        role: "user" as const,
        text: "I have a backpack",
        timestamp: "2026-12-14T10:00:00Z",
      },
      {
        role: "assistant" as const,
        text: "Great idea! Almost! Let's pop the 'k' at the end: backpack! Try again!",
        timestamp: "2026-12-14T10:00:05Z",
      },
      {
        role: "user" as const,
        text: "backpack",
        timestamp: "2026-12-14T10:00:10Z",
      },
      {
        role: "assistant" as const,
        text: "Awesome! That sounded super clear!",
        timestamp: "2026-12-14T10:00:15Z",
      },
    ];

    // Age 6-8: corrected once -> capped at needs_pronunciation -> stays "learning" (not mastered yet)
    const olderOutcomes = extractSpokenOutcomesFromTranscript(
      correctedThenFixedTranscript,
      "6-8"
    );
    const olderBackpack = olderOutcomes.find((o) => o.wordId === "u68_backpack");
    expect(olderBackpack?.outcome).toBe("needs_pronunciation");

    const olderProgress = applySessionVocabUpdate(
      createDefaultVocabProgress("acc_68", "6-8", { placementStatus: "completed" }),
      { mode: "roadmap", wordOutcomes: olderOutcomes },
      "2026-12-14T10:05:00Z"
    );
    expect(olderProgress.wordStates["u68_backpack"]?.status).toBe("learning");

    // Age 2-3: corrected once then succeeded cleanly -> allowed to recover to repeated
    const toddlerTranscript = [
      {
        role: "user" as const,
        text: "dog",
        timestamp: "2026-12-14T10:00:00Z",
      },
      {
        role: "assistant" as const,
        text: "Yay! Look at my mouth: dog! Try again!",
        timestamp: "2026-12-14T10:00:05Z",
      },
      {
        role: "user" as const,
        text: "dog",
        timestamp: "2026-12-14T10:00:10Z",
      },
      {
        role: "assistant" as const,
        text: "Woohoo! Happy puppy!",
        timestamp: "2026-12-14T10:00:15Z",
      },
    ];
    const toddlerOutcomes = extractSpokenOutcomesFromTranscript(
      toddlerTranscript,
      "2-3"
    );
    expect(toddlerOutcomes.find((o) => o.wordId === "u23_dog")?.outcome).toBe(
      "repeated"
    );

    // mergeVocabOutcomes preserves explicit AI needs_pronunciation over transcript fallback
    const merged = mergeVocabOutcomes(
      [{ wordId: "u68_backpack", word: "backpack", outcome: "needs_pronunciation" }],
      [{ wordId: "u68_backpack", word: "backpack", outcome: "used_independently" }]
    );
    expect(merged[0]?.outcome).toBe("needs_pronunciation");
  });
});
