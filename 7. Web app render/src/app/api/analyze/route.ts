import { NextRequest, NextResponse } from "next/server";
import { analyzeImageWithGemini } from "@/lib/geminiClient";
import {
  isQuotaOrBillingError,
  resolveApiKey,
  validateAnalyzePayload,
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
            "Chưa có Gemini API Key. Vui lòng bấm 'Cài đặt API Key' ở góc trên để nhập key (Gemini Flash phân tích ảnh có Free Tier).",
        },
        { status: 400 }
      );
    }

    const body = await request.json();
    const validation = validateAnalyzePayload(body);
    if (!validation.ok || !validation.data) {
      return NextResponse.json({ error: validation.error }, { status: 400 });
    }

    const result = await analyzeImageWithGemini({
      apiKey,
      imageBase64: validation.data.imageBase64,
      mode: validation.data.mode,
      roomType: validation.data.roomType,
    });

    return NextResponse.json(result, { status: 200 });
  } catch (error: unknown) {
    const err = error as { status?: number; message?: string };
    const message = err?.message || "Lỗi không xác định khi phân tích ảnh bằng Gemini Flash.";
    const status = typeof err?.status === "number" ? err.status : 500;

    if (isQuotaOrBillingError(status, message)) {
      return NextResponse.json(
        {
          error: `Hết hạn mức hoặc cần kiểm tra quyền API Key: ${message}`,
          fallbackToProBridge: true,
        },
        { status: status === 429 ? 429 : 403 }
      );
    }

    return NextResponse.json({ error: message }, { status: 500 });
  }
}
