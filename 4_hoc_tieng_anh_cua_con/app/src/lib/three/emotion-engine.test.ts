import { describe, expect, it } from "vitest";
import { detectAvatarEmotion, stripEmotionTags } from "./emotion-engine";

describe("emotion-engine", () => {
  it("strips bracketed emotion tags cleanly for display", () => {
    expect(stripEmotionTags("[happy] Great job today! [encouraging]")).toBe(
      "Great job today!"
    );
    expect(stripEmotionTags("[surprised] Wow, you visited the zoo?")).toBe(
      "Wow, you visited the zoo?"
    );
  });

  it("detects explicit bracket tags when present", () => {
    expect(detectAvatarEmotion("[thinking] Let us check")).toBe("thinking");
    expect(detectAvatarEmotion("[encouraging] Keep going")).toBe("happy");
    expect(detectAvatarEmotion("[surprised] Oh!")).toBe("surprised");
  });

  it("detects natural English cues for all 4 contextual emotions", () => {
    expect(detectAvatarEmotion("Wow! You built a robot?!")).toBe("surprised");
    expect(detectAvatarEmotion("Great job! I'm so proud of you.")).toBe("happy");
    expect(detectAvatarEmotion("Hmm, what did you eat for lunch?")).toBe(
      "thinking"
    );
    expect(detectAvatarEmotion("Today is a sunny Tuesday.")).toBe("friendly");
  });
});
