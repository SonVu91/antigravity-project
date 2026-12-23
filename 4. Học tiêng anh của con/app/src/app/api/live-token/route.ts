import crypto from "crypto";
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
import {
  getLiveModel,
  isPaidTierConfigured,
  resolveGeminiApiKey,
} from "@/lib/models";
import {
  computeUsageFromSessions,
  decideLiveSessionTier,
  normalizeQuotaConfig,
} from "@/lib/quota";
import { checkRateLimit } from "@/lib/rate-limit";
import type { AvatarId, BillingTier } from "@/lib/types";

export async function POST(request: Request) {
  const session = await getLearnerSession();
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const limit = checkRateLimit(
    `live-token:${session.accountId}`,
    30,
    10 * 60 * 1000
  );
  if (!limit.allowed) {
    return NextResponse.json(
      {
        error:
          "Too many voice session requests. Please wait a moment and try again.",
      },
      {
        status: 429,
        headers: { "Retry-After": String(limit.retryAfterSec) },
      }
    );
  }

  try {
    const body = (await request.json().catch(() => ({}))) as {
      avatarId?: AvatarId;
      requestedTier?: BillingTier;
    };

    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const account = accounts.find((a) =>
      isLearnerSessionValidForAccount(session, a)
    );
    if (!account) {
      return NextResponse.json(
        {
          error:
            "Account not found, inactive, or session expired. Please sign in again.",
        },
        { status: 403 }
      );
    }

    const paidKeyAvailable = isPaidTierConfigured();
    const [memory, vocabProgress, recentSessions] = await Promise.all([
      storage.getMemory(account.id),
      storage.getVocabProgress(account.id, account.ageGroup),
      storage.listSessions(account.id, 200),
    ]);

    const usage = computeUsageFromSessions(recentSessions);
    const quota = normalizeQuotaConfig(account.quota);
    const requestedTier: BillingTier | undefined =
      body.requestedTier === "paid" || body.requestedTier === "free"
        ? body.requestedTier
        : undefined;

    const decision = decideLiveSessionTier({
      account,
      requestedTier,
      usage,
      paidKeyAvailable,
    });

    if (!decision.allowed) {
      return NextResponse.json(
        {
          error:
            decision.error ||
            "Đã hết hạn mức học hôm nay. Vui lòng thử lại sau.",
          usage,
          quota,
        },
        { status: 429 }
      );
    }

    const resolvedKey = resolveGeminiApiKey(decision.effectiveTier);
    if (!resolvedKey) {
      return NextResponse.json(
        {
          error:
            "GEMINI_API_KEY is not configured on the server yet. Ask a parent to set it in .env.local or Vercel.",
        },
        { status: 503 }
      );
    }

    const avatar = resolveAvatarForAccount(
      account.ageGroup,
      body.avatarId ?? account.defaultAvatar
    );
    const voiceName = resolveVoiceForAvatar(avatar, account.voiceOverride);
    const vocabPlan = buildSessionVocabPlan(vocabProgress);
    const systemInstruction = buildSystemInstruction(
      account,
      avatar,
      memory,
      vocabPlan
    );
    const model = getLiveModel();

    const ai = new GoogleGenAI({
      apiKey: resolvedKey.apiKey,
      httpOptions: { apiVersion: "v1alpha" },
    });

    // Hard server-side cap via ephemeral token expireTime
    const maxSessionSeconds = Math.max(
      60,
      Math.min(decision.maxAllowedSeconds, 30 * 60)
    );
    const nowMs = Date.now();
    const expireTime = new Date(nowMs + maxSessionSeconds * 1000).toISOString();
    const newSessionExpireTime = new Date(nowMs + 2 * 60 * 1000).toISOString();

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
            ...buildLowLatencyLiveConfig(account.ageGroup, model),
          },
        },
      },
    });

    // Reserve session record immediately so Free daily count & Paid billing tracking
    // cannot be bypassed by closing the browser tab abruptly.
    const sessionId = `sess_${crypto.randomBytes(6).toString("hex")}`;
    const startedAt = new Date(nowMs).toISOString();
    await storage.appendSession({
      id: sessionId,
      accountId: account.id,
      avatarId: avatar.id,
      startedAt,
      endedAt: startedAt,
      durationSec: resolvedKey.tier === "paid" ? 60 : 0, // Initial 1-min reservation for paid tier
      billingTier: resolvedKey.tier,
      sessionStatus: "active",
      transcript: [],
    });

    return NextResponse.json({
      token: authToken.name,
      sessionId,
      model: model.startsWith("models/") ? model : `models/${model}`,
      voiceName,
      avatarId: avatar.id,
      billingTier: resolvedKey.tier,
      fallbackUsed: decision.fallbackUsed,
      fallbackReason: decision.fallbackReason,
      maxSessionSeconds,
      expiresAt: expireTime,
      usage,
      quota,
      vocabPlan,
    });
  } catch (error) {
    console.error("Failed to create Gemini Live ephemeral token:", error);
    return NextResponse.json(
      {
        error:
          "Could not start live voice session. Please check GEMINI_API_KEY and model settings.",
      },
      { status: 500 }
    );
  }
}
