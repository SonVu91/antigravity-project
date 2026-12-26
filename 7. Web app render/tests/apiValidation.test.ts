import { describe, expect, it } from "vitest";
import {
  isQuotaOrBillingError,
  resolveApiKey,
  validateAnalyzePayload,
  validateRenderPayload,
} from "@/lib/validation";

describe("apiValidation", () => {
  it("ưu tiên API key từ header x-gemini-api-key trước env", () => {
    expect(resolveApiKey("  header_key  ", "env_key")).toBe("header_key");
    expect(resolveApiKey("", "env_key")).toBe("env_key");
    expect(resolveApiKey(null, undefined)).toBeNull();
  });

  it("validateAnalyzePayload từ chối khi thiếu ảnh hoặc sai mode", () => {
    expect(validateAnalyzePayload(null).ok).toBe(false);
    expect(validateAnalyzePayload({ mode: "suggest_prompt" }).ok).toBe(false);
    expect(
      validateAnalyzePayload({ imageBase64: "data:image/png;base64,abc", mode: "invalid" }).ok
    ).toBe(false);

    const valid = validateAnalyzePayload({
      imageBase64: "data:image/png;base64,abc",
      mode: "extract_5_parts",
      roomType: "Phòng khách",
    });
    expect(valid.ok).toBe(true);
    expect(valid.data?.mode).toBe("extract_5_parts");
  });

  it("validateRenderPayload kiểm tra đủ các trường bắt buộc và giới hạn count/resolution", () => {
    const missingImage = validateRenderPayload({
      toolMode: "render_ai",
      prompt: "Modern Luxury",
      resolution: "1K",
      thinkingLevel: "medium",
      count: 1,
      geometryLock: "strict",
    });
    expect(missingImage.ok).toBe(false);

    const badCount = validateRenderPayload({
      toolMode: "render_ai",
      prompt: "Modern Luxury",
      sourceImageBase64: "data:image/png;base64,abc",
      resolution: "2K",
      thinkingLevel: "medium",
      count: 6,
      geometryLock: "strict",
    });
    expect(badCount.ok).toBe(false);

    const badRes = validateRenderPayload({
      toolMode: "render_ai",
      prompt: "Modern Luxury",
      sourceImageBase64: "data:image/png;base64,abc",
      resolution: "12K",
      thinkingLevel: "medium",
      count: 1,
      geometryLock: "strict",
    });
    expect(badRes.ok).toBe(false);

    const valid = validateRenderPayload({
      toolMode: "inpaint_annotate",
      inputSourceType: "corona_draft",
      modelId: "gemini-nano-banana-3",
      prompt: "Enhance Corona draft",
      sourceImageBase64: "data:image/png;base64,abc",
      resolution: "8K",
      aspectRatio: "16:9",
      thinkingLevel: "high",
      count: 2,
      geometryLock: "strict",
    });
    expect(valid.ok).toBe(true);
    expect(valid.data?.resolution).toBe("8K");
    expect(valid.data?.inputSourceType).toBe("corona_draft");
  });

  it("nhận diện chính xác lỗi quota/billing để bật Auto-Fallback sang 0đ Pro Bridge", () => {
    expect(isQuotaOrBillingError(402, "Payment required")).toBe(true);
    expect(isQuotaOrBillingError(403, "Forbidden")).toBe(true);
    expect(isQuotaOrBillingError(429, "Too many requests")).toBe(true);
    expect(isQuotaOrBillingError(500, "RESOURCE_EXHAUSTED on project")).toBe(true);
    expect(isQuotaOrBillingError(400, "Paid Tier billing required")).toBe(true);
    expect(isQuotaOrBillingError(500, "Internal server error")).toBe(false);
  });
});
