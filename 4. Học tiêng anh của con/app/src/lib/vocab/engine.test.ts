import { describe, expect, it } from "vitest";
import { getUnitsForAgeGroup } from "./curriculum";
import {
  applySessionVocabUpdate,
  buildSessionVocabPlan,
  createDefaultVocabProgress,
  getVocabSummaryStats,
  setWordStatusManually,
} from "./engine";

describe("Vocabulary Roadmap & SRS Engine", () => {
  it("provides authoritative American English curriculum units for all 5 age groups", () => {
    const groups = ["2-3", "4-5", "6-8", "9-12", "13+"] as const;
    for (const g of groups) {
      const units = getUnitsForAgeGroup(g);
      expect(units.length).toBeGreaterThanOrEqual(5);
      for (const u of units) {
        expect(u.words.length).toBeGreaterThanOrEqual(6);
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

    // Master 5 of 6 words (83.3% >= 80%) via used_independently (young child threshold = 1)
    progress = applySessionVocabUpdate(
      progress,
      {
        mode: "roadmap",
        wordOutcomes: unit1.words.slice(0, 5).map((w) => ({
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
    expect(stats.totalMastered).toBe(5);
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
});
