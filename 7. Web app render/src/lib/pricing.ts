import { DEFAULT_EXCHANGE_RATE, DEFAULT_IMAGE_MODEL, PRO_IMAGE_MODEL } from "./presets";
import type { Resolution } from "./types";

export const MODEL_PRICING_USD: Record<string, Partial<Record<Resolution, number>>> = {
  [DEFAULT_IMAGE_MODEL]: {
    "1K": 0.0336,
    "2K": 0.0504,
    "4K": 0.113,
    "8K": 0.3402,
  },
  [PRO_IMAGE_MODEL]: {
    "1K": 0.134,
    "2K": 0.134,
    "4K": 0.24,
  },
};

export const VALID_RESOLUTIONS: Resolution[] = ["1K", "2K", "4K", "8K"];

export interface CostEstimateInput {
  modelId?: string;
  resolution: Resolution;
  count: number;
  exchangeRate?: number;
}

export interface CostEstimateResult {
  modelId: string;
  requestedResolution: Resolution;
  effectiveResolution: Resolution;
  count: number;
  unitUsd: number;
  totalUsd: number;
  totalVnd: number;
  exchangeRate: number;
  isEstimatedReference: boolean;
  warning?: string;
}

export function calculateRenderCost(input: CostEstimateInput): CostEstimateResult {
  const {
    modelId = DEFAULT_IMAGE_MODEL,
    resolution,
    count,
    exchangeRate = DEFAULT_EXCHANGE_RATE,
  } = input;

  if (!VALID_RESOLUTIONS.includes(resolution)) {
    throw new Error(`Độ phân giải không hợp lệ: ${String(resolution)}`);
  }

  if (!Number.isInteger(count) || count < 1 || count > 4) {
    throw new Error("Số lượng phương án phải là số nguyên từ 1 đến 4.");
  }

  if (!Number.isFinite(exchangeRate) || exchangeRate <= 0) {
    throw new Error("Tỷ giá VND/USD phải là số dương hợp lệ.");
  }

  const normalizedModel = modelId.trim() || DEFAULT_IMAGE_MODEL;
  const knownTable = MODEL_PRICING_USD[normalizedModel];

  let effectiveResolution: Resolution = resolution;
  let unitUsd: number;
  let isEstimatedReference = false;
  let warning: string | undefined;

  if (knownTable) {
    const exactPrice = knownTable[resolution];
    if (typeof exactPrice === "number") {
      unitUsd = exactPrice;
    } else if (normalizedModel === PRO_IMAGE_MODEL && resolution === "8K") {
      effectiveResolution = "4K";
      unitUsd = knownTable["4K"] ?? 0.24;
      warning =
        "Nano Banana Pro (gemini-3-pro-image-preview) tối đa 4K — hệ thống tự quy về 4K khi gọi API.";
    } else {
      unitUsd = MODEL_PRICING_USD[DEFAULT_IMAGE_MODEL][resolution] ?? 0.0336;
    }
  } else {
    isEstimatedReference = true;
    unitUsd = MODEL_PRICING_USD[DEFAULT_IMAGE_MODEL][resolution] ?? 0.0336;
    warning = `Model tùy chỉnh (${normalizedModel}): chi phí hiển thị là ước tính tham khảo theo bảng giá Nano Banana 3.`;
  }

  const totalUsd = Number((unitUsd * count).toFixed(4));
  const totalVnd = Math.round(totalUsd * exchangeRate);

  return {
    modelId: normalizedModel,
    requestedResolution: resolution,
    effectiveResolution,
    count,
    unitUsd,
    totalUsd,
    totalVnd,
    exchangeRate,
    isEstimatedReference,
    warning,
  };
}

export function formatVnd(amount: number): string {
  return `${Math.round(amount).toLocaleString("vi-VN")}đ`;
}

export function formatUsd(amount: number): string {
  return `$${amount.toFixed(4)}`;
}
