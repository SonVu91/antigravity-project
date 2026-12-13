import { GoogleGenAI } from "@google/genai";
import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { getStorage } from "@/lib/storage";
import { checkRateLimit } from "@/lib/rate-limit";
import type { SessionSummary, TranscriptTurn } from "@/lib/types";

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

    const body = (await request.json()) as { transcript?: TranscriptTurn[] };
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
      });
    }

    const apiKey = process.env.GEMINI_API_KEY?.trim();

    if (!apiKey) {
      return NextResponse.json({
        summary: {
          greatJob: ["Great effort speaking English today!"],
          tipsAndNewWords: ["Keep practicing a few minutes every day."],
          shortMemoryNote: `Practiced English conversation (${transcript.length} turns).`,
        } satisfies SessionSummary,
      });
    }

    const ai = new GoogleGenAI({ apiKey });
    const model = process.env.GEMINI_TEXT_MODEL?.trim() || "gemini-2.5-flash";
    const formatted = transcript
      .map((t) => `${t.role === "user" ? account?.name || "Learner" : "Teacher"}: ${t.text}`)
      .join("\n");

    const prompt = `You are reviewing a daily spoken English practice session for ${account?.name || "a learner"} (age group: ${account?.ageGroup || "9-12"}).
Return ONLY valid JSON with this exact shape:
{
  "greatJob": ["1-2 short encouraging English bullet strings celebrating what they did well"],
  "tipsAndNewWords": ["2-3 short, friendly English bullet strings highlighting useful new words or a gentler/more natural way to phrase something they said"],
  "shortMemoryNote": "1 concise sentence summarizing what the learner talked about today so the AI teacher remembers next time"
}

Conversation transcript:
${formatted}`;

    const result = await ai.models.generateContent({
      model,
      contents: prompt,
      config: { responseMimeType: "application/json" },
    });

    const rawText = result.text?.trim() || "{}";
    const parsed = JSON.parse(rawText) as Partial<SessionSummary>;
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
    };

    return NextResponse.json({ summary });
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
