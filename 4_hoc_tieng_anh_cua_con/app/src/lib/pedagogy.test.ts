import { describe, expect, it } from "vitest";
import { buildSystemInstruction } from "./pedagogy";
import { AVATARS } from "./avatars";
import type { Account, MemorySnapshot } from "./types";

const baseAccount: Account = {
  id: "acc_test",
  name: "Bi",
  ageGroup: "2-3",
  defaultAvatar: "puppy",
  voiceOverride: null,
  accessCode: "BI-2026",
  active: true,
  interests: ["cars", "bananas"],
  todayHint: "Hôm nay Bi vừa đi công viên thấy con chó nhỏ",
  createdAt: "2026-12-12T00:00:00Z",
  updatedAt: "2026-12-12T00:00:00Z",
};

describe("Pedagogy System Instruction Builder", () => {
  it("injects learner name, interests, memory, and parent todayHint", () => {
    const memory: MemorySnapshot = {
      accountId: baseAccount.id,
      recentNotes: [
        { date: "2026-12-11", note: "Bi loved saying red car and banana." },
      ],
      updatedAt: "2026-12-11T10:00:00Z",
    };

    const prompt = buildSystemInstruction(baseAccount, AVATARS.puppy, memory);
    expect(prompt).toContain("Buddy");
    expect(prompt).toContain("Bi");
    expect(prompt).toContain("cars, bananas");
    expect(prompt).toContain("Hôm nay Bi vừa đi công viên thấy con chó nhỏ");
    expect(prompt).toContain("Bi loved saying red car and banana.");
    expect(prompt).toContain("Conduct the ENTIRE conversation in spoken English");
    expect(prompt).toContain("General American English accent");
  });

  it("injects conversational placement and natural roadmap vocab plans", () => {
    const placementPrompt = buildSystemInstruction(
      baseAccount,
      AVATARS.puppy,
      null,
      {
        mode: "placement",
        unitId: "u23_animals",
        unitTitle: "Unit 1: Animals & Sounds",
        unitThemeVi: "Động vật & tiếng kêu",
        targetWords: [
          { id: "u23_dog", word: "dog", viMeaning: "con chó" },
          { id: "u23_red", word: "red", viMeaning: "màu đỏ" },
        ],
        reviewWords: [],
      }
    );
    expect(placementPrompt).toContain("FIRST-SESSION CONVERSATIONAL PLACEMENT");
    expect(placementPrompt).toContain('"dog"');

    const roadmapPrompt = buildSystemInstruction(
      { ...baseAccount, ageGroup: "6-8" },
      AVATARS.dino,
      null,
      {
        mode: "roadmap",
        unitId: "u68_school",
        unitTitle: "Unit 1: School & Classroom",
        unitThemeVi: "Trường học",
        targetWords: [
          {
            id: "cw_1",
            word: "butterfly",
            viMeaning: "con bướm",
            isCustom: true,
          },
          { id: "u68_eraser", word: "eraser", viMeaning: "cục tẩy" },
        ],
        reviewWords: [{ id: "u68_backpack", word: "backpack", viMeaning: "ba lô" }],
      }
    );
    expect(roadmapPrompt).toContain("TODAY'S VOCABULARY ROADMAP");
    expect(roadmapPrompt).toContain("[Parent priority word]");
    expect(roadmapPrompt).toContain('"eraser"');
    expect(roadmapPrompt).toContain('"backpack"');
    expect(roadmapPrompt).toContain("S.E.E.C.R FLOW & FLEXIBILITY RULE");
  });

  it("enforces age-tiered pronunciation retry and parent co-play for toddlers and older learners", () => {
    const toddlerPrompt = buildSystemInstruction(
      { ...baseAccount, ageGroup: "2-3" },
      AVATARS.puppy,
      null,
      {
        mode: "roadmap",
        unitId: "u23_animals",
        unitTitle: "Unit 1: Animals & Sounds",
        unitThemeVi: "Động vật & tiếng kêu",
        targetWords: [
          { id: "u23_dog", word: "dog", viMeaning: "con chó" },
          { id: "u23_cat", word: "cat", viMeaning: "con mèo" },
        ],
        reviewWords: [],
      }
    );
    expect(toddlerPrompt).toContain("S.E.E.C.R WORD-TO-CONVERSATION LOOP");
    expect(toddlerPrompt).toContain("PLAYFUL PRONUNCIATION RETRY PROTOCOL (MAX 2–3 TRIES");
    expect(toddlerPrompt).toContain("Can Mom or Dad say 'apple' too?");
    expect(toddlerPrompt).toContain("2 focused new words max");

    const primaryPrompt = buildSystemInstruction(
      { ...baseAccount, ageGroup: "6-8" },
      AVATARS.dino,
      null
    );
    expect(primaryPrompt).toContain("NATURAL PRONUNCIATION RETRY PROTOCOL (FIRM BUT FRIENDLY — MAX 3–4 TRIES)");
    expect(primaryPrompt).toContain("5 classic Vietnamese learner pronunciation habits");
  });

  it("adapts rules for 9-12 and 13+ learners", () => {
    const teenPrompt = buildSystemInstruction(
      { ...baseAccount, name: "Minh", ageGroup: "9-12" },
      AVATARS.teacher_emma,
      null
    );
    expect(teenPrompt).toContain("Teacher Emma");
    expect(teenPrompt).toContain("9–12 years old");
    expect(teenPrompt).toContain("never babyish");

    const adultPrompt = buildSystemInstruction(
      { ...baseAccount, name: "Son", ageGroup: "13+" },
      AVATARS.teacher_leo,
      null
    );
    expect(adultPrompt).toContain("Teacher Leo");
    expect(adultPrompt).toContain("13+ / Adult");
    expect(adultPrompt).toContain("MS. RACHEL STYLE");
    expect(adultPrompt).toContain("ZERO SWALLOWED SOUNDS");
    expect(adultPrompt).toContain("ADAPTIVE SPEED UP");
    expect(adultPrompt).toContain("MULTILINGUAL UNDERSTANDING");
    expect(adultPrompt).toContain("UNLIMITED TOPIC FLUENCY");
    expect(adultPrompt).toContain("LIVE PACE & CLARITY MEMORY");
  });
});
