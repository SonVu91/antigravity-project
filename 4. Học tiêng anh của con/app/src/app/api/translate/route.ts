import { GoogleGenAI } from "@google/genai";
import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { getStorage } from "@/lib/storage";

export async function POST(request: Request) {
  const learner = await getLearnerSession();
  if (!learner) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  try {
    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const valid = accounts.find((a) =>
      isLearnerSessionValidForAccount(learner, a)
    );
    if (!valid) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }

    const body = (await request.json()) as { text?: string };
    const text = body.text?.trim();
    if (!text) {
      return NextResponse.json({ error: "Missing text" }, { status: 400 });
    }

    const apiKey = process.env.GEMINI_API_KEY?.trim();
    if (!apiKey) {
      return NextResponse.json(
        { error: "GEMINI_API_KEY is not configured." },
        { status: 503 }
      );
    }

    const ai = new GoogleGenAI({ apiKey });
    const model = process.env.GEMINI_TEXT_MODEL?.trim() || "gemini-2.5-flash";
    const result = await ai.models.generateContent({
      model,
      contents: `Translate this friendly spoken English sentence into natural, simple Vietnamese for a student/parent. Output ONLY the Vietnamese translation, nothing else:\n\n${text}`,
    });

    return NextResponse.json({
      translation: result.text?.trim() || "",
    });
  } catch (error) {
    console.error("Translate error:", error);
    return NextResponse.json(
      { error: "Translation failed." },
      { status: 500 }
    );
  }
}
