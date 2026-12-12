import { describe, expect, it } from "vitest";
import {
  AGE_GROUPS,
  AVATARS,
  getAvatarsForAgeGroup,
  resolveAvatarForAccount,
  resolveVoiceForAvatar,
} from "./avatars";

describe("Avatars & 5 Age Groups mapping", () => {
  it("defines all 5 required age groups", () => {
    expect(AGE_GROUPS.map((g) => g.id)).toEqual([
      "2-3",
      "4-5",
      "6-8",
      "9-12",
      "13+",
    ]);
  });

  it("maps 2-3, 4-5, 6-8 to the 4 cute animal avatars", () => {
    for (const age of ["2-3", "4-5", "6-8"] as const) {
      const avatars = getAvatarsForAgeGroup(age);
      expect(avatars).toHaveLength(4);
      expect(avatars.every((a) => a.category === "animal")).toBe(true);
    }
  });

  it("maps 9-12 and 13+ to the 2 young teacher avatars", () => {
    for (const age of ["9-12", "13+"] as const) {
      const avatars = getAvatarsForAgeGroup(age);
      expect(avatars.map((a) => a.id)).toEqual(["teacher_emma", "teacher_leo"]);
      expect(avatars.every((a) => a.category === "teacher")).toBe(true);
    }
  });

  it("falls back to age-appropriate avatar when mismatched", () => {
    const resolvedForToddler = resolveAvatarForAccount("2-3", "teacher_emma");
    expect(resolvedForToddler.category).toBe("animal");

    const resolvedForTeen = resolveAvatarForAccount("13+", "puppy");
    expect(resolvedForTeen.category).toBe("teacher");
  });

  it("uses avatar default voice unless overridden", () => {
    expect(resolveVoiceForAvatar(AVATARS.teacher_emma, null)).toBe("Aoede");
    expect(resolveVoiceForAvatar(AVATARS.teacher_emma, "Kore")).toBe("Kore");
    expect(resolveVoiceForAvatar(AVATARS.puppy, null)).toBe("Puck");
  });
});
