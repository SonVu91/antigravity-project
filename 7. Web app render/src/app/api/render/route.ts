import { NextRequest, NextResponse } from "next/server";
import { generateSingleVariantWithGemini } from "@/lib/geminiClient";
import { DEFAULT_IMAGE_MODEL } from "@/lib/presets";
import { calculateRenderCost } from "@/lib/pricing";
import {
  isQuotaOrBillingError,
  resolveApiKey,
  validateRenderPayload,
} from "@/lib/validation";

export async function POST(request: NextRequest) {
  try {
    const apiKey = resolveApiKey(
      request.headers.get("x-gemini-api-key"),
      process.env.GEMINI_API_KEY
    );

    if (!apiKey) {
      return NextResponse.json(
        {
          error:
            "Chưa có Gemini API Key để chạy Auto API. Anh có thể nhập key trong 'Cài đặt API Key' hoặc chuyển sang chế độ 0đ Pro Bridge.",
          fallbackToProBridge: true,
        },
        { status: 400 }
      );
    }

    const body = await request.json();
    const validation = validateRenderPayload(body);
    if (!validation.ok || !validation.data) {
      return NextResponse.json({ error: validation.error }, { status: 400 });
    }

    const payload = validation.data;
    const model =
      payload.modelId?.trim() || process.env.GEMINI_IMAGE_MODEL || DEFAULT_IMAGE_MODEL;

    // Chạy song song theo số lượng phương án và trả kết quả từng phần (Partial Success)
    const tasks = Array.from({ length: payload.count }, () =>
      generateSingleVariantWithGemini({
        apiKey,
        payload,
        modelId: model,
      })
    );

    const settled = await Promise.allSettled(tasks);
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
        if (isQuotaOrBillingError(status, msg)) {
          billingErrorCount += 1;
        }
        warnings.push(`Phương án #${index + 1} thất bại: ${msg}`);
      }
    });

    if (images.length === 0) {
      const shouldFallback =
        billingErrorCount > 0 || isQuotaOrBillingError(firstErrorStatus, firstErrorMessage);
      const httpStatus = shouldFallback
        ? firstErrorStatus === 429
          ? 429
          : 403
        : 500;
      return NextResponse.json(
        {
          error: shouldFallback
            ? `Không thể gọi Auto API (cần bật Paid Tier hoặc đã chạm hạn mức): ${firstErrorMessage}`
            : firstErrorMessage || "Không tạo được ảnh nào từ Gemini API.",
          fallbackToProBridge: shouldFallback,
        },
        { status: httpStatus }
      );
    }

    const actualCost = calculateRenderCost({
      modelId: model,
      resolution: payload.resolution,
      count: images.length,
    });

    if (actualCost.warning) {
      warnings.unshift(actualCost.warning);
    }

    return NextResponse.json(
      {
        images,
        model,
        estimatedCostUsd: actualCost.totalUsd,
        warnings: warnings.length > 0 ? warnings : undefined,
      },
      { status: 200 }
    );
  } catch (error: unknown) {
    const err = error as { status?: number; message?: string };
    const message = err?.message || "Lỗi hệ thống tại /api/render.";
    const status = typeof err?.status === "number" ? err.status : 500;
    const shouldFallback = isQuotaOrBillingError(status, message);

    return NextResponse.json(
      {
        error: message,
        fallbackToProBridge: shouldFallback,
      },
      { status: shouldFallback ? (status === 429 ? 429 : 403) : 500 }
    );
  }
}
