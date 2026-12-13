import crypto from "crypto";
import { GoogleGenAI } from "@google/genai";
import type {
  Account,
  AgeGroup,
  CurriculumUnit,
  CurriculumWord,
  VocabProgress,
} from "@/lib/types";
import { getUnitsForAgeGroup } from "./curriculum";

function getProgressiveDifficultyNote(ageGroup: AgeGroup, existingCount: number): string {
  switch (ageGroup) {
    case "2-3":
      return existingCount >= 18
        ? "Slightly step up toward 4-5 Kindergarten readiness (simple concrete words & easy 2-word phrases, MacArthur-Bates CDI / Dolch Pre-K)."
        : "Toddler concrete everyday American English words (MacArthur-Bates CDI US).";
    case "4-5":
      return existingCount >= 18
        ? "Gently bridge toward Cambridge Pre-A1 Starters (US English vocabulary) while keeping words concrete and playful."
        : "Kindergarten American English (Dolch K + Oxford Picture Dictionary for Kids US).";
    case "6-8":
      return existingCount >= 18
        ? "Step up smoothly from A1 Movers toward A2 Flyers (US English vocabulary & natural phrases)."
        : "Primary A1 Movers / Pre-A1 Starters (American English vocabulary).";
    case "9-12":
      return existingCount >= 18
        ? "Step up smoothly toward Cambridge B1 Preliminary / B2 everyday spoken fluency (US English)."
        : "Cambridge A2 Flyers/KET + Oxford 3000 (A2–B1) natural American English.";
    case "13+":
      return existingCount >= 18
        ? "Step up toward C1 articulate spoken fluency, nuanced idioms, and domain-specific American English."
        : "Oxford 5000 (B2) + natural American collocations, phrasal verbs, and idioms.";
  }
}

export async function generateAiExpansionUnit(
  account: Account,
  progress: VocabProgress,
  topicInput?: string
): Promise<CurriculumUnit> {
  const apiKey = process.env.GEMINI_API_KEY?.trim();
  if (!apiKey) {
    throw new Error("GEMINI_API_KEY is not configured on the server.");
  }

  const allExistingUnits = getUnitsForAgeGroup(
    account.ageGroup,
    progress.generatedUnits
  );
  const existingWordsSet = new Set<string>();
  for (const u of allExistingUnits) {
    for (const w of u.words) {
      existingWordsSet.add(w.word.toLowerCase());
    }
  }
  for (const cw of progress.customWords) {
    existingWordsSet.add(cw.word.toLowerCase());
  }

  const nextOrder = allExistingUnits.length + 1;
  const cleanTopic = topicInput?.trim().slice(0, 120) || "";
  const existingTitles = allExistingUnits.map((u) => u.title).join(", ");
  const avoidWordsSample = Array.from(existingWordsSet).slice(-120).join(", ");

  const ai = new GoogleGenAI({ apiKey });
  const model = process.env.GEMINI_TEXT_MODEL?.trim() || "gemini-2.5-flash";

  const prompt = `You are an expert American English curriculum designer creating the next vocabulary unit for ${account.name} (age group: ${account.ageGroup}).
Learner's interests: ${account.interests.join(", ") || "everyday topics"}.
Difficulty progression rule: ${getProgressiveDifficultyNote(account.ageGroup, allExistingUnits.length)}
${
  cleanTopic
    ? `PARENT/LEARNER REQUESTED TOPIC (may be in Vietnamese or English): "${cleanTopic}" — build the unit around this exact topic!`
    : `Choose a fresh, high-value everyday topic NOT already covered by these existing units: ${existingTitles}.`
}

STRICT RULES:
1. Use 100% standard General American English spelling and vocabulary (e.g., mom, soccer, cookie, truck, eraser, sneakers, fall, vacation).
2. Generate exactly 10 practical, spoken-friendly words or short phrases.
3. DO NOT duplicate any of these existing words: ${avoidWordsSample}.
4. Return ONLY valid JSON with this exact shape:
{
  "titleShort": "Short English topic title (2-4 words, without 'Unit N:')",
  "themeVi": "Short Vietnamese theme label (2-5 words)",
  "sourceStandard": "Short framework label (e.g. 'AI Expansion · American English B1')",
  "description": "1 short English sentence describing what the learner practices",
  "words": [
    {
      "word": "American English word or phrase",
      "viMeaning": "concise Vietnamese meaning",
      "example": "1 natural, age-appropriate American English example sentence"
    }
  ]
}`;

  const result = await ai.models.generateContent({
    model,
    contents: prompt,
    config: { responseMimeType: "application/json" },
  });

  const rawText = result.text?.trim() || "{}";
  const parsed = JSON.parse(rawText) as {
    titleShort?: string;
    themeVi?: string;
    sourceStandard?: string;
    description?: string;
    words?: Array<{ word?: string; viMeaning?: string; example?: string }>;
  };

  const unitSuffix = crypto.randomBytes(3).toString("hex");
  const unitId = `uai_${account.ageGroup.replace("+", "p")}_${unitSuffix}`;

  const words: CurriculumWord[] = [];
  const seenInUnit = new Set<string>();
  for (const item of parsed.words ?? []) {
    const wordText = typeof item.word === "string" ? item.word.trim() : "";
    const lower = wordText.toLowerCase();
    if (!wordText || seenInUnit.has(lower) || existingWordsSet.has(lower)) {
      continue;
    }
    seenInUnit.add(lower);
    const slug = lower.replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 20);
    words.push({
      id: `${unitId}_${slug || words.length + 1}`,
      word: wordText.slice(0, 60),
      viMeaning:
        typeof item.viMeaning === "string" && item.viMeaning.trim()
          ? item.viMeaning.trim().slice(0, 80)
          : wordText,
      example:
        typeof item.example === "string" && item.example.trim()
          ? item.example.trim().slice(0, 160)
          : `Let's use "${wordText}" in a sentence!`,
    });
    if (words.length >= 10) break;
  }

  if (words.length < 5) {
    throw new Error("AI không tạo đủ từ mới không trùng lặp. Vui lòng thử lại với chủ đề khác.");
  }

  const titleShort =
    typeof parsed.titleShort === "string" && parsed.titleShort.trim()
      ? parsed.titleShort.trim().slice(0, 60)
      : cleanTopic || "Everyday Expansion";

  return {
    id: unitId,
    order: nextOrder,
    level: 4,
    levelLabel: "Level 4: AI Expansion (Mở rộng vô hạn)",
    ageGroup: account.ageGroup,
    title: `Unit ${nextOrder}: ${titleShort}`,
    themeVi:
      typeof parsed.themeVi === "string" && parsed.themeVi.trim()
        ? parsed.themeVi.trim().slice(0, 60)
        : cleanTopic || "Chủ đề mở rộng",
    sourceStandard:
      typeof parsed.sourceStandard === "string" && parsed.sourceStandard.trim()
        ? parsed.sourceStandard.trim().slice(0, 80)
        : "AI Expansion · General American English",
    description:
      typeof parsed.description === "string" && parsed.description.trim()
        ? parsed.description.trim().slice(0, 160)
        : "AI-generated American English vocabulary unit tailored to the learner.",
    words,
    isAiGenerated: true,
  };
}
