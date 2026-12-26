import { analyzeImageWithGemini, generateSingleVariantWithGemini } from "./geminiClient";
import { DEFAULT_IMAGE_MODEL } from "./presets";
import { calculateRenderCost } from "./pricing";
import type {
  ReferenceFiveParts,
  RenderApiErrorResponse,
  RenderApiSuccessResponse,
  RenderRequestPayload,
} from "./types";
import { isQuotaOrBillingError } from "./validation";

const IS_STATIC_PAGES = process.env.NEXT_PUBLIC_STATIC_EXPORT === "true";

export async function requestImageAnalysis(params: {
  apiKey: string;
  imageBase64: string;
  mode: "suggest_prompt" | "extract_5_parts";
  roomType?: string;
}): Promise<{ prompt?: string; parts?: ReferenceFiveParts; error?: string }> {
  if (IS_STATIC_PAGES) {
    const key = params.apiKey.trim();
    if (!key) {
      return {
        error:
          "Chưa có Gemini API Key. Vui lòng bấm 'API Key' ở góc trên để nhập key (Gemini Flash phân tích ảnh có Free Tier).",
      };
    }
    try {
      return await analyzeImageWithGemini({
        apiKey: key,
        imageBase64: params.imageBase64,
        mode: params.mode,
        roomType: params.roomType,
      });
    } catch (error: unknown) {
      const err = error as { message?: string };
      return {
        error: err?.message || "Lỗi khi phân tích ảnh trực tiếp qua Gemini Flash.",
      };
    }
  }

  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (params.apiKey.trim()) headers["x-gemini-api-key"] = params.apiKey.trim();

  const res = await fetch("/api/analyze", {
    method: "POST",
    headers,
    body: JSON.stringify({
      imageBase64: params.imageBase64,
      mode: params.mode,
      roomType: params.roomType,
    }),
  });

  const data = (await res.json()) as {
    prompt?: string;
    parts?: ReferenceFiveParts;
    error?: string;
  };
  if (!res.ok) {
    return { error: data.error || "Không phân tích được ảnh." };
  }
  return data;
}

export async function requestInteriorRender(params: {
  apiKey: string;
  payload: RenderRequestPayload;
  signal?: AbortSignal;
}): Promise<
  | ({ ok: true } & RenderApiSuccessResponse)
  | ({ ok: false } & RenderApiErrorResponse)
> {
  if (IS_STATIC_PAGES) {
    const key = params.apiKey.trim();
    if (!key) {
      return {
        ok: false,
        error:
          "Chưa có Gemini API Key để chạy Auto API trên Web GitHub Pages. Anh hãy nhập key trong 'API Key' hoặc dùng chế độ 0đ Pro Bridge.",
        fallbackToProBridge: true,
      };
    }

    const model = params.payload.modelId?.trim() || DEFAULT_IMAGE_MODEL;
    const tasks = Array.from({ length: params.payload.count }, () =>
      generateSingleVariantWithGemini({
        apiKey: key,
        payload: params.payload,
        modelId: model,
      })
    );

    const settled = await Promise.allSettled(tasks);
    if (params.signal?.aborted) {
      const abortErr = new Error("Aborted");
      abortErr.name = "AbortError";
      throw abortErr;
    }

    const images: string[] = [];
    const warnings: string[] = [];
    let billingErrorCount = 0;
    let firstErrorStatus: number | undefined;
    let firstErrorMessage = "";

    settled.forEach((outcome, index) => {
      if (outcome.status === "fulfilled") {
        images.push(outcome.value);
      } else {
        const reason = outcome.reason as { status?: number; message?: string };
        const msg = reason?.message || "Lỗi không xác định khi tạo ảnh.";
        const status = typeof reason?.status === "number" ? reason.status : undefined;
        if (!firstErrorMessage) {
          firstErrorMessage = msg;
          firstErrorStatus = status;
        }
        if (isQuotaOrBillingError(status, msg)) billingErrorCount += 1;
        warnings.push(`Phương án #${index + 1} thất bại: ${msg}`);
      }
    });

    if (images.length === 0) {
      const shouldFallback =
        billingErrorCount > 0 || isQuotaOrBillingError(firstErrorStatus, firstErrorMessage);
      return {
        ok: false,
        error: shouldFallback
          ? `Không thể gọi Auto API (cần bật Paid Tier hoặc đã chạm hạn mức): ${firstErrorMessage}`
          : firstErrorMessage || "Không tạo được ảnh nào từ Gemini API.",
        fallbackToProBridge: shouldFallback,
      };
    }

    const actualCost = calculateRenderCost({
      modelId: model,
      resolution: params.payload.resolution,
      count: images.length,
    });
    if (actualCost.warning) warnings.unshift(actualCost.warning);

    return {
      ok: true,
      images,
      model,
      estimatedCostUsd: actualCost.totalUsd,
      warnings: warnings.length > 0 ? warnings : undefined,
    };
  }

  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (params.apiKey.trim()) headers["x-gemini-api-key"] = params.apiKey.trim();

  const res = await fetch("/api/render", {
    method: "POST",
    headers,
    signal: params.signal,
    body: JSON.stringify(params.payload),
  });

  const data = (await res.json()) as RenderApiSuccessResponse & RenderApiErrorResponse;
  if (!res.ok) {
    return {
      ok: false,
      error: data.error || "Render AI gặp lỗi.",
      fallbackToProBridge: data.fallbackToProBridge,
    };
  }

  return {
    ok: true,
    images: data.images,
    model: data.model,
    estimatedCostUsd: data.estimatedCostUsd,
    warnings: data.warnings,
  };
}
