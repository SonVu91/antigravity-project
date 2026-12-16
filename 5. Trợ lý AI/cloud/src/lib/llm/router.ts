import { isDbConfigured } from "@/lib/db/client";
import {
  listProviderHealth,
  recordProviderError,
  recordProviderSuccess,
} from "@/lib/db/repository";

export interface LLMMessage {
  role: "system" | "user" | "assistant";
  content:
    | string
    | Array<
        | { type: "text"; text: string }
        | { type: "image_url"; image_url: { url: string } }
      >;
}

export interface LLMProviderConfig {
  id: string;
  tier: number;
  label: string;
  baseUrl: string;
  apiKey: string;
  model: string;
  supportsVision?: boolean;
  extraHeaders?: Record<string, string>;
}

export interface LLMGenerateOptions {
  messages: LLMMessage[];
  temperature?: number;
  maxTokens?: number;
  requireVision?: boolean;
  jsonMode?: boolean;
  preferPro?: boolean;
  preferFast?: boolean;
  timeoutMs?: number;
}

export interface LLMGenerateResult {
  ok: boolean;
  text: string;
  providerId: string;
  model: string;
  tier: number;
  fallbackUsed: boolean;
  attempts: Array<{ providerId: string; status: string; error?: string }>;
}

// Local in-memory circuit breaker cache (supplements Neon DB across warm Fluid instances)
const memoryCooldowns = new Map<string, number>();

export function buildProviderChain(preferPro = false, preferFast = false): LLMProviderConfig[] {
  const providers: LLMProviderConfig[] = [];

  // Tier 1: Google Gemini AI Studio Free (verified live 200 OK models)
  const geminiKeys = (process.env.GEMINI_API_KEYS || process.env.CLOUD_API_KEY || "")
    .split(",")
    .map((k) => k.trim())
    .filter(Boolean);
  const geminiLite = process.env.GEMINI_MODEL_LITE?.trim() || "gemini-3.1-flash-lite";
  const geminiSmart = process.env.GEMINI_MODEL_SMART?.trim() || "gemini-3-flash-preview";
  const geminiBase = "https://generativelanguage.googleapis.com/v1beta/openai";

  geminiKeys.forEach((key, idx) => {
    if (preferPro) {
      providers.push({
        id: `gemini-smart-${idx + 1}`,
        tier: 1,
        label: `Gemini Flash Free #${idx + 1}`,
        baseUrl: geminiBase,
        apiKey: key,
        model: geminiSmart,
        supportsVision: true,
      });
    }
    providers.push({
      id: `gemini-lite-${idx + 1}`,
      tier: 1,
      label: `Gemini Flash-Lite Free #${idx + 1}`,
      baseUrl: geminiBase,
      apiKey: key,
      model: geminiLite,
      supportsVision: true,
    });
    if (!preferPro && geminiSmart !== geminiLite) {
      providers.push({
        id: `gemini-smart-${idx + 1}`,
        tier: 1,
        label: `Gemini Flash Free #${idx + 1}`,
        baseUrl: geminiBase,
        apiKey: key,
        model: geminiSmart,
        supportsVision: true,
      });
    }
  });

  // Tier 2: Groq Free (verified live 200 OK: openai/gpt-oss-120b & openai/gpt-oss-20b)
  const groqKey = process.env.GROQ_API_KEY?.trim();
  if (groqKey) {
    const groqSmart = process.env.GROQ_MODEL_SMART?.trim() || "openai/gpt-oss-120b";
    const groqFast = process.env.GROQ_MODEL_FAST?.trim() || "openai/gpt-oss-20b";
    if (preferFast) {
      providers.push({
        id: "groq-fast",
        tier: 2,
        label: "Groq Fast Free (20B)",
        baseUrl: "https://api.groq.com/openai/v1",
        apiKey: groqKey,
        model: groqFast,
        supportsVision: false,
      });
      if (groqSmart !== groqFast) {
        providers.push({
          id: "groq-smart",
          tier: 2,
          label: "Groq Smart Free (120B)",
          baseUrl: "https://api.groq.com/openai/v1",
          apiKey: groqKey,
          model: groqSmart,
          supportsVision: false,
        });
      }
    } else {
      providers.push({
        id: "groq-smart",
        tier: 2,
        label: "Groq Smart Free (120B)",
        baseUrl: "https://api.groq.com/openai/v1",
        apiKey: groqKey,
        model: groqSmart,
        supportsVision: false,
      });
      if (groqFast !== groqSmart) {
        providers.push({
          id: "groq-fast",
          tier: 2,
          label: "Groq Fast Free (20B)",
          baseUrl: "https://api.groq.com/openai/v1",
          apiKey: groqKey,
          model: groqFast,
          supportsVision: false,
        });
      }
    }
  }

  // Tier 3a: Cerebras Free (~1M tokens/day)
  const cerebrasKey = process.env.CEREBRAS_API_KEY?.trim();
  if (cerebrasKey) {
    providers.push({
      id: "cerebras-free",
      tier: 3,
      label: "Cerebras Free",
      baseUrl: "https://api.cerebras.ai/v1",
      apiKey: cerebrasKey,
      model: process.env.CEREBRAS_MODEL?.trim() || "gpt-oss-120b",
      supportsVision: false,
    });
  }

  // Tier 3b: Mistral Free
  const mistralKey = process.env.MISTRAL_API_KEY?.trim();
  if (mistralKey) {
    providers.push({
      id: "mistral-free",
      tier: 3,
      label: "Mistral Free",
      baseUrl: "https://api.mistral.ai/v1",
      apiKey: mistralKey,
      model: process.env.MISTRAL_MODEL?.trim() || "mistral-small-latest",
      supportsVision: false,
    });
  }

  // Tier 3c: OpenRouter Free
  const openRouterKey = process.env.OPENROUTER_API_KEY?.trim();
  if (openRouterKey) {
    providers.push({
      id: "openrouter-free",
      tier: 3,
      label: "OpenRouter Free",
      baseUrl: "https://openrouter.ai/api/v1",
      apiKey: openRouterKey,
      model: process.env.OPENROUTER_MODEL_FREE?.trim() || "openrouter/free",
      supportsVision: true,
      extraHeaders: {
        "HTTP-Referer": process.env.APP_BASE_URL?.trim() || "https://lan-cloud-orchestrator.vercel.app",
        "X-Title": "LAN Cloud Orchestrator",
      },
    });
  }

  // Tier 4: Optional Paid Fallback (safety net when all free tiers hit 429)
  const paidKey = process.env.PAID_FALLBACK_API_KEY?.trim();
  if (paidKey) {
    providers.push({
      id: "paid-fallback",
      tier: 4,
      label: "Paid Fallback",
      baseUrl: (process.env.PAID_FALLBACK_BASE_URL?.trim() || "https://openrouter.ai/api/v1").replace(/\/+$/, ""),
      apiKey: paidKey,
      model: process.env.PAID_FALLBACK_MODEL?.trim() || "google/gemini-3.1-flash-lite",
      supportsVision: true,
    });
  }

  return providers;
}

export function classifyCooldownMinutes(statusCode: number): number {
  if (statusCode === 429) return 10;
  if (statusCode === 401 || statusCode === 403 || statusCode === 404) return 60;
  if (statusCode >= 500 || statusCode === 408) return 2;
  return 5;
}

export function resetMemoryCooldownsForTest() {
  memoryCooldowns.clear();
}

async function loadCooldownMap(): Promise<Map<string, number>> {
  const map = new Map<string, number>(memoryCooldowns);
  if (isDbConfigured()) {
    try {
      const rows = await listProviderHealth();
      for (const row of rows) {
        if (row.cooldownUntil) {
          const ts = new Date(row.cooldownUntil).getTime();
          if (ts > (map.get(row.providerId) ?? 0)) {
            map.set(row.providerId, ts);
          }
        }
      }
    } catch {
      // Do not fail LLM routing if DB health table read fails
    }
  }
  return map;
}

export async function generateWithPool(
  options: LLMGenerateOptions,
  customProviders?: LLMProviderConfig[],
  fetchImpl: typeof fetch = fetch,
): Promise<LLMGenerateResult> {
  const allProviders = customProviders ?? buildProviderChain(options.preferPro, options.preferFast);
  const candidates = options.requireVision
    ? allProviders.filter((p) => p.supportsVision)
    : allProviders;

  const attempts: Array<{ providerId: string; status: string; error?: string }> = [];

  if (candidates.length === 0) {
    return {
      ok: false,
      text: "",
      providerId: "deterministic-fallback",
      model: "none",
      tier: 5,
      fallbackUsed: true,
      attempts: [{ providerId: "none", status: "no_providers_configured" }],
    };
  }

  const cooldowns = await loadCooldownMap();
  const now = Date.now();
  const ready = candidates.filter((p) => (cooldowns.get(p.id) ?? 0) <= now);
  const cooling = candidates.filter((p) => (cooldowns.get(p.id) ?? 0) > now);
  // Try ready providers first; if all are in cooldown, try the earliest-expiring ones as a last resort
  const ordered = ready.length > 0 ? ready : cooling.sort((a, b) => (cooldowns.get(a.id) ?? 0) - (cooldowns.get(b.id) ?? 0));

  for (let i = 0; i < ordered.length; i += 1) {
    const provider = ordered[i];
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options.timeoutMs ?? 25000);

    try {
      const body: Record<string, unknown> = {
        model: provider.model,
        messages: options.messages,
        temperature: options.temperature ?? 0.3,
        max_tokens: options.maxTokens ?? 1200,
      };
      if (options.jsonMode) {
        body.response_format = { type: "json_object" };
      }

      const res = await fetchImpl(`${provider.baseUrl.replace(/\/+$/, "")}/chat/completions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${provider.apiKey}`,
          ...(provider.extraHeaders ?? {}),
        },
        body: JSON.stringify(body),
        signal: controller.signal,
      });

      if (!res.ok) {
        const errText = await res.text().catch(() => `HTTP ${res.status}`);
        const cdMin = classifyCooldownMinutes(res.status);
        memoryCooldowns.set(provider.id, Date.now() + cdMin * 60 * 1000);
        attempts.push({ providerId: provider.id, status: `http_${res.status}`, error: errText.slice(0, 180) });
        if (isDbConfigured() && !customProviders) {
          void recordProviderError({
            providerId: provider.id,
            errorCode: String(res.status),
            errorText: errText,
            cooldownMinutes: cdMin,
          }).catch(() => {});
        }
        continue;
      }

      const data = (await res.json()) as {
        choices?: Array<{ message?: { content?: string | null } }>;
      };
      const text = data.choices?.[0]?.message?.content?.trim() ?? "";
      if (!text) {
        attempts.push({ providerId: provider.id, status: "empty_response" });
        continue;
      }

      memoryCooldowns.delete(provider.id);
      if (isDbConfigured() && !customProviders) {
        void recordProviderSuccess(provider.id).catch(() => {});
      }
      attempts.push({ providerId: provider.id, status: "ok" });
      return {
        ok: true,
        text,
        providerId: provider.id,
        model: provider.model,
        tier: provider.tier,
        fallbackUsed: i > 0 || provider.tier > 1,
        attempts,
      };
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      memoryCooldowns.set(provider.id, Date.now() + 2 * 60 * 1000);
      attempts.push({ providerId: provider.id, status: "network_error", error: msg.slice(0, 180) });
      if (isDbConfigured() && !customProviders) {
        void recordProviderError({
          providerId: provider.id,
          errorCode: "NETWORK",
          errorText: msg,
          cooldownMinutes: 2,
        }).catch(() => {});
      }
    } finally {
      clearTimeout(timeout);
    }
  }

  return {
    ok: false,
    text: "",
    providerId: "deterministic-fallback",
    model: "none",
    tier: 5,
    fallbackUsed: true,
    attempts,
  };
}

export async function transcribeVoiceWithGroq(
  audioBuffer: ArrayBuffer,
  filename = "voice.ogg",
  fetchImpl: typeof fetch = fetch,
): Promise<{ ok: boolean; text: string; error?: string }> {
  const groqKey = process.env.GROQ_API_KEY?.trim();
  if (!groqKey) {
    return { ok: false, text: "", error: "Chưa cấu hình GROQ_API_KEY để nghe voice note miễn phí." };
  }

  const form = new FormData();
  form.append("file", new Blob([audioBuffer], { type: "audio/ogg" }), filename);
  form.append("model", process.env.GROQ_WHISPER_MODEL?.trim() || "whisper-large-v3-turbo");
  form.append("language", "vi");

  try {
    const res = await fetchImpl("https://api.groq.com/openai/v1/audio/transcriptions", {
      method: "POST",
      headers: { Authorization: `Bearer ${groqKey}` },
      body: form,
    });
    if (!res.ok) {
      const err = await res.text().catch(() => `HTTP ${res.status}`);
      return { ok: false, text: "", error: `Groq Whisper lỗi ${res.status}: ${err.slice(0, 160)}` };
    }
    const data = (await res.json()) as { text?: string };
    return { ok: true, text: (data.text ?? "").trim() };
  } catch (err) {
    return { ok: false, text: "", error: err instanceof Error ? err.message : String(err) };
  }
}
