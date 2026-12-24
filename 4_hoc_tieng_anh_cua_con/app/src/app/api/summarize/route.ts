import { GoogleGenAI } from "@google/genai";
import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { getStorage } from "@/lib/storage";
import { getTextModel } from "@/lib/models";
import { checkRateLimit } from "@/lib/rate-limit";
import { getUnitsForAgeGroup } from "@/lib/vocab/curriculum";
import {
  extractSpokenOutcomesFromTranscript,
  mergeVocabOutcomes,
} from "@/lib/vocab/engine";
import type {
  SessionSummary,
  SessionVocabEvaluation,
  SessionVocabPlan,
  TranscriptTurn,
  VocabOutcomeKind,
  VocabWordOutcome,
} from "@/lib/types";

export async function POST(request: Request) {
  const learner = await getLearnerSession();
  if (!learner) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const limit = checkRateLimit(`summarize:${learner.accountId}`, 15, 10 * 60 * 1000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many summary requests. Please wait a moment." },
      {
        status: 429,
        headers: { "Retry-After": String(limit.retryAfterSec) },
      }
    );
  }

  try {
    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const account = accounts.find((a) =>
      isLearnerSessionValidForAccount(learner, a)
    );
    if (!account) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }

    const body = (await request.json()) as {
      transcript?: TranscriptTurn[];
      vocabPlan?: SessionVocabPlan | null;
    };
    const vocabPlan = body.vocabPlan ?? null;
    const transcript = Array.isArray(body.transcript)
      ? body.transcript.slice(-200).map((t) => ({
          role: t.role === "user" ? ("user" as const) : ("assistant" as const),
          text: typeof t.text === "string" ? t.text.slice(0, 1500) : "",
          timestamp: typeof t.timestamp === "string" ? t.timestamp : "",
        }))
      : [];
    if (transcript.length === 0) {
      return NextResponse.json({
        summary: {
          greatJob: ["You showed up and practiced English today!"],
          tipsAndNewWords: [],
          shortMemoryNote: "Had a quick English check-in.",
        } satisfies SessionSummary,
        vocabEvaluation: null,
      });
    }

    const currentVocab = await storage.getVocabProgress(
      account.id,
      account.ageGroup
    );
    const transcriptOutcomes = extractSpokenOutcomesFromTranscript(
      transcript,
      account.ageGroup,
      currentVocab.customWords,
      currentVocab.generatedUnits
    );

    const apiKey = process.env.GEMINI_API_KEY?.trim();

    if (!apiKey) {
      const fallbackEval: SessionVocabEvaluation | null =
        transcriptOutcomes.length > 0
          ? {
              mode: vocabPlan?.mode ?? "roadmap",
              wordOutcomes: transcriptOutcomes,
            }
          : null;
      return NextResponse.json({
        summary: {
          greatJob: ["Great effort speaking English today!"],
          tipsAndNewWords: ["Keep practicing a few minutes every day."],
          shortMemoryNote: `Practiced English conversation (${transcript.length} turns).`,
          ...(transcriptOutcomes.length > 0
            ? { vocabPracticed: transcriptOutcomes }
            : {}),
        } satisfies SessionSummary,
        vocabEvaluation: fallbackEval,
      });
    }

    const ai = new GoogleGenAI({ apiKey });
    const model = getTextModel();
    const formatted = transcript
      .map((t) => `${t.role === "user" ? account?.name || "Learner" : "Teacher"}: ${t.text}`)
      .join("\n");

    const plannedWords = vocabPlan
      ? [...vocabPlan.targetWords, ...vocabPlan.reviewWords]
      : [];
    const availableUnits = getUnitsForAgeGroup(
      account.ageGroup,
      currentVocab.generatedUnits
    );

    const vocabPromptSection = vocabPlan
      ? vocabPlan.mode === "placement"
        ? `
VOCABULARY PLACEMENT ANALYSIS (This was the learner's first placement conversation):
Available curriculum units for age group ${account.ageGroup}:
${availableUnits
  .map(
    (u) =>
      `- id="${u.id}" (${u.title}): ${u.words.map((w) => `${w.id}:${w.word}`).join(", ")}`
  )
  .join("\n")}

Also include in your JSON:
  "vocabEvaluation": {
    "mode": "placement",
    "recommendedUnitId": "choose the best starting unit id from the list above based on the learner's demonstrated vocabulary comfort (default to the first unit if beginner)",
    "knownWordIds": ["array of curriculum word ids the learner clearly already knows/used comfortably"],
    "placementNote": "1 short Vietnamese sentence summarizing the learner's starting vocabulary level for the parent",
    "wordOutcomes": [
      { "wordId": "exact id", "word": "word text", "outcome": "heard" | "needs_pronunciation" | "repeated" | "used_independently" }
    ]
  }`
        : `
VOCABULARY ROADMAP TRACKING:
Planned words for this session:
${plannedWords.map((w) => `- id="${w.id}", word="${w.word}"`).join("\n")}

Check which of these planned words appeared in the conversation:
- "heard": only the Teacher said the word.
- "needs_pronunciation": the Learner tried to say the word, BUT the Teacher had to correct their pronunciation or ask them to retry it. (For age group 6-8, 9-12, 13+: use "needs_pronunciation" if the Teacher corrected it at ANY point in this session even if they fixed it on retry, so they confirm it cleanly next session. For age group 2-3, 4-5: only use "needs_pronunciation" if they still struggled after retries.)
- "repeated": the Learner echoed/repeated the word clearly right after the Teacher (no unresolved pronunciation error).
- "used_independently": the Learner used the word naturally on their own or answered using it with clear pronunciation (no Teacher pronunciation correction needed).
Omit words that were never mentioned in the conversation.

Also include in your JSON:
  "vocabEvaluation": {
    "mode": "roadmap",
    "wordOutcomes": [
      { "wordId": "exact id from list above", "word": "word text", "outcome": "heard" | "needs_pronunciation" | "repeated" | "used_independently" }
    ]
  }`
      : "";

    const prompt = `You are reviewing a daily spoken American English practice session for ${account?.name || "a learner"} (age group: ${account?.ageGroup || "9-12"}, Vietnamese learner).
Return ONLY valid JSON with this exact shape:
{
  "greatJob": ["1-2 short encouraging English bullet strings celebrating what they did well"],
  "tipsAndNewWords": ["2-3 short, friendly English bullet strings highlighting useful new American English words or a gentler/more natural way to phrase something they said"],
  "pronunciationFeedbackVi": ["1-2 short, warm Vietnamese bullet strings for the parent/learner noting pronunciation progress or 1 gentle sound to keep practicing (e.g., ending sounds -t/-d/-k/-s, word stress, or playful toddler echo progress)"],
  "homePlayTipVi": "1 concrete, super-easy Vietnamese suggestion for a 2-minute real-life game or daily-routine moment after this call (e.g., holding 2 real objects and asking 'Apple or banana?') using today's practiced words",
  "shortMemoryNote": "1 concise sentence summarizing what the learner talked about today so the AI teacher remembers next time"${vocabPlan ? ',\n  "vocabEvaluation": { ... }' : ""}
}
${vocabPromptSection}

Conversation transcript:
${formatted}`;

    const result = await ai.models.generateContent({
      model,
      contents: prompt,
      config: { responseMimeType: "application/json" },
    });

    const rawText = result.text?.trim() || "{}";
    const parsed = JSON.parse(rawText) as Partial<SessionSummary> & {
      vocabEvaluation?: Partial<SessionVocabEvaluation>;
    };

    const validOutcomes = new Set<VocabOutcomeKind>([
      "heard",
      "needs_pronunciation",
      "repeated",
      "used_independently",
    ]);

    let vocabEvaluation: SessionVocabEvaluation | null = null;
    if (vocabPlan && parsed.vocabEvaluation) {
      const ev = parsed.vocabEvaluation;
      const aiWordOutcomes: VocabWordOutcome[] = Array.isArray(ev.wordOutcomes)
        ? ev.wordOutcomes
            .filter(
              (o): o is VocabWordOutcome =>
                Boolean(o) &&
                typeof o.wordId === "string" &&
                typeof o.word === "string" &&
                validOutcomes.has(o.outcome as VocabOutcomeKind)
            )
            .slice(0, 30)
        : [];
      const mergedOutcomes = mergeVocabOutcomes(aiWordOutcomes, transcriptOutcomes).slice(0, 30);

      vocabEvaluation = {
        mode: vocabPlan.mode,
        wordOutcomes: mergedOutcomes,
        recommendedUnitId:
          typeof ev.recommendedUnitId === "string"
            ? ev.recommendedUnitId
            : undefined,
        knownWordIds: Array.isArray(ev.knownWordIds)
          ? ev.knownWordIds.filter((id): id is string => typeof id === "string")
          : undefined,
        placementNote:
          typeof ev.placementNote === "string"
            ? ev.placementNote.slice(0, 300)
            : undefined,
      };
    } else if (transcriptOutcomes.length > 0) {
      vocabEvaluation = {
        mode: vocabPlan?.mode ?? "roadmap",
        wordOutcomes: transcriptOutcomes.slice(0, 30),
      };
    }

    const pronunciationFeedbackVi = Array.isArray(parsed.pronunciationFeedbackVi)
      ? parsed.pronunciationFeedbackVi
          .filter((item): item is string => typeof item === "string" && item.trim().length > 0)
          .slice(0, 2)
      : [];
    const homePlayTipVi =
      typeof parsed.homePlayTipVi === "string" && parsed.homePlayTipVi.trim()
        ? parsed.homePlayTipVi.trim().slice(0, 350)
        : undefined;

    const summary: SessionSummary = {
      greatJob: Array.isArray(parsed.greatJob)
        ? parsed.greatJob.slice(0, 3)
        : ["Awesome job speaking English today!"],
      tipsAndNewWords: Array.isArray(parsed.tipsAndNewWords)
        ? parsed.tipsAndNewWords.slice(0, 3)
        : [],
      shortMemoryNote:
        typeof parsed.shortMemoryNote === "string" && parsed.shortMemoryNote.trim()
          ? parsed.shortMemoryNote.trim()
          : `Practiced English conversation (${transcript.length} turns).`,
      ...(vocabEvaluation && vocabEvaluation.wordOutcomes.length > 0
        ? { vocabPracticed: vocabEvaluation.wordOutcomes }
        : {}),
      ...(vocabEvaluation?.placementNote
        ? { unitProgressNote: vocabEvaluation.placementNote }
        : {}),
      ...(pronunciationFeedbackVi.length > 0 ? { pronunciationFeedbackVi } : {}),
      ...(homePlayTipVi ? { homePlayTipVi } : {}),
    };

    return NextResponse.json({ summary, vocabEvaluation });
  } catch (error) {
    console.error("Summarize error:", error);
    return NextResponse.json({
      summary: {
        greatJob: ["Awesome job practicing English today!"],
        tipsAndNewWords: [],
        shortMemoryNote: "Completed a daily English speaking session.",
      } satisfies SessionSummary,
    });
  }
}
