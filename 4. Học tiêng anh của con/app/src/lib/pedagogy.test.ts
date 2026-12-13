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
    expect(adultPrompt).toContain("MULTILINGUAL UNDERSTANDING");
    expect(adultPrompt).toContain("UNLIMITED TOPIC FLUENCY");
    expect(adultPrompt).toContain("LIVE PACE & CLARITY MEMORY");
  });
});
