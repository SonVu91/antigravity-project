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

  it("unlocks all 6 AI avatars for every age group, putting recommended category first", () => {
    for (const age of ["2-3", "4-5", "6-8"] as const) {
      const avatars = getAvatarsForAgeGroup(age);
      expect(avatars).toHaveLength(6);
      expect(avatars.slice(0, 4).every((a) => a.category === "animal")).toBe(true);
      expect(avatars.slice(4).every((a) => a.category === "teacher")).toBe(true);
    }

    for (const age of ["9-12", "13+"] as const) {
      const avatars = getAvatarsForAgeGroup(age);
      expect(avatars).toHaveLength(6);
      expect(avatars.slice(0, 2).map((a) => a.id)).toEqual([
        "teacher_emma",
        "teacher_leo",
      ]);
      expect(avatars.slice(2).every((a) => a.category === "animal")).toBe(true);
    }
  });

  it("allows selecting any of the 6 avatars regardless of age group, and falls back to age default when unset", () => {
    const teacherForToddler = resolveAvatarForAccount("2-3", "teacher_emma");
    expect(teacherForToddler.id).toBe("teacher_emma");

    const puppyForAdult = resolveAvatarForAccount("13+", "puppy");
    expect(puppyForAdult.id).toBe("puppy");

    const defaultForToddler = resolveAvatarForAccount("2-3", null);
    expect(defaultForToddler.id).toBe("puppy");

    const defaultForAdult = resolveAvatarForAccount("13+", undefined);
    expect(defaultForAdult.id).toBe("teacher_leo");
  });

  it("uses clear default voices unless overridden", () => {
    expect(resolveVoiceForAvatar(AVATARS.teacher_emma, null)).toBe("Aoede");
    expect(resolveVoiceForAvatar(AVATARS.teacher_emma, "Kore")).toBe("Kore");
    expect(resolveVoiceForAvatar(AVATARS.teacher_leo, null)).toBe("Charon");
    expect(resolveVoiceForAvatar(AVATARS.puppy, null)).toBe("Leda");
    expect(resolveVoiceForAvatar(AVATARS.dino, null)).toBe("Kore");
  });
});
