import { describe, expect, it } from "vitest";
import { DEFAULT_IMAGE_MODEL, PRO_IMAGE_MODEL } from "@/lib/presets";
import { calculateRenderCost } from "@/lib/pricing";

describe("pricing — Nano Banana 3 & Nano Banana Pro", () => {
  it("tính đúng đơn giá USD & VND cho gemini-nano-banana-3 (1K / 2K / 4K / 8K)", () => {
    const r1k = calculateRenderCost({
      modelId: DEFAULT_IMAGE_MODEL,
      resolution: "1K",
      count: 1,
      exchangeRate: 25500,
    });
    expect(r1k.totalUsd).toBe(0.0336);
    expect(r1k.totalVnd).toBe(Math.round(0.0336 * 25500));
    expect(r1k.isEstimatedReference).toBe(false);

    const r2k = calculateRenderCost({
      modelId: DEFAULT_IMAGE_MODEL,
      resolution: "2K",
      count: 2,
      exchangeRate: 25500,
    });
    expect(r2k.totalUsd).toBe(0.1008);
    expect(r2k.totalVnd).toBe(Math.round(0.1008 * 25500));

    const r4k = calculateRenderCost({
      modelId: DEFAULT_IMAGE_MODEL,
      resolution: "4K",
      count: 4,
      exchangeRate: 25500,
    });
    expect(r4k.totalUsd).toBe(0.452);

    const r8k = calculateRenderCost({
      modelId: DEFAULT_IMAGE_MODEL,
      resolution: "8K",
      count: 1,
      exchangeRate: 25500,
    });
    expect(r8k.totalUsd).toBe(0.3402);
    expect(r8k.effectiveResolution).toBe("8K");
  });

  it("tính đúng cho gemini-3-pro-image-preview và tự quy đổi cảnh báo 8K -> 4K", () => {
    const pro2k = calculateRenderCost({
      modelId: PRO_IMAGE_MODEL,
      resolution: "2K",
      count: 2,
      exchangeRate: 25500,
    });
    expect(pro2k.totalUsd).toBe(0.268);
    expect(pro2k.warning).toBeUndefined();

    const pro8k = calculateRenderCost({
      modelId: PRO_IMAGE_MODEL,
      resolution: "8K",
      count: 1,
      exchangeRate: 25500,
    });
    expect(pro8k.effectiveResolution).toBe("4K");
    expect(pro8k.totalUsd).toBe(0.24);
    expect(pro8k.warning).toContain("tối đa 4K");
  });

  it("gắn nhãn ước tính tham khảo khi nhập Custom Model ID", () => {
    const custom = calculateRenderCost({
      modelId: "gemini-future-image-v4",
      resolution: "2K",
      count: 1,
    });
    expect(custom.isEstimatedReference).toBe(true);
    expect(custom.warning).toContain("Model tùy chỉnh");
  });

  it("chặn input không hợp lệ (count ngoài 1..4, tỷ giá âm, resolution sai)", () => {
    expect(() =>
      calculateRenderCost({ resolution: "1K", count: 0 })
    ).toThrow();
    expect(() =>
      calculateRenderCost({ resolution: "1K", count: 5 })
    ).toThrow();
    expect(() =>
      calculateRenderCost({ resolution: "1K", count: 1, exchangeRate: -100 })
    ).toThrow();
    expect(() =>
      calculateRenderCost({
        resolution: "16K" as "1K",
        count: 1,
      })
    ).toThrow();
  });
});
