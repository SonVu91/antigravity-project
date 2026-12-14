import { GoogleGenAI, Modality } from "@google/genai";
import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { getStorage } from "@/lib/storage";
import {
  resolveAvatarForAccount,
  resolveVoiceForAvatar,
} from "@/lib/avatars";
import { buildSystemInstruction } from "@/lib/pedagogy";
import { buildSessionVocabPlan } from "@/lib/vocab/engine";
import { buildLowLatencyLiveConfig } from "@/lib/live/live-latency-config";
import { checkRateLimit } from "@/lib/rate-limit";
import type { AvatarId } from "@/lib/types";

const DEFAULT_LIVE_MODEL = "gemini-2.5-flash-native-audio-preview-12-2025";

export async function POST(request: Request) {
  const session = await getLearnerSession();
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const limit = checkRateLimit(`live-token:${session.accountId}`, 30, 10 * 60 * 1000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many voice session requests. Please wait a moment and try again." },
      {
        status: 429,
        headers: { "Retry-After": String(limit.retryAfterSec) },
      }
    );
  }

  const apiKey = process.env.GEMINI_API_KEY?.trim();
  if (!apiKey) {
    return NextResponse.json(
      {
        error:
          "GEMINI_API_KEY is not configured on the server yet. Ask a parent to set it in .env.local or Vercel.",
      },
      { status: 503 }
    );
  }

  try {
    const body = (await request.json().catch(() => ({}))) as {
      avatarId?: AvatarId;
    };

    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const account = accounts.find((a) =>
      isLearnerSessionValidForAccount(session, a)
    );
    if (!account) {
      return NextResponse.json(
        { error: "Account not found, inactive, or session expired. Please sign in again." },
        { status: 403 }
      );
    }

    const avatar = resolveAvatarForAccount(
      account.ageGroup,
      body.avatarId ?? account.defaultAvatar
    );
    const voiceName = resolveVoiceForAvatar(avatar, account.voiceOverride);
    const [memory, vocabProgress] = await Promise.all([
      storage.getMemory(account.id),
      storage.getVocabProgress(account.id, account.ageGroup),
    ]);
    const vocabPlan = buildSessionVocabPlan(vocabProgress);
    const systemInstruction = buildSystemInstruction(
      account,
      avatar,
      memory,
      vocabPlan
    );
    const model =
      process.env.GEMINI_LIVE_MODEL?.trim() || DEFAULT_LIVE_MODEL;

    const ai = new GoogleGenAI({
      apiKey,
      httpOptions: { apiVersion: "v1alpha" },
    });

    const expireTime = new Date(Date.now() + 30 * 60 * 1000).toISOString();
    const newSessionExpireTime = new Date(
      Date.now() + 2 * 60 * 1000
    ).toISOString();

    const authToken = await ai.authTokens.create({
      config: {
        uses: 1,
        expireTime,
        newSessionExpireTime,
        liveConnectConstraints: {
          model: model.startsWith("models/") ? model : `models/${model}`,
          config: {
            responseModalities: [Modality.AUDIO],
            systemInstruction: {
              parts: [{ text: systemInstruction }],
            },
            speechConfig: {
              voiceConfig: {
                prebuiltVoiceConfig: {
                  voiceName,
                },
              },
            },
            inputAudioTranscription: {},
            outputAudioTranscription: {},
            ...buildLowLatencyLiveConfig(account.ageGroup),
          },
        },
      },
    });

    return NextResponse.json({
      token: authToken.name,
      model: model.startsWith("models/") ? model : `models/${model}`,
      voiceName,
      avatarId: avatar.id,
      expiresAt: expireTime,
      vocabPlan,
    });
  } catch (error) {
    console.error("Failed to create Gemini Live ephemeral token:", error);
    return NextResponse.json(
      { error: "Could not start live voice session. Please check GEMINI_API_KEY and model settings." },
      { status: 500 }
    );
  }
}
