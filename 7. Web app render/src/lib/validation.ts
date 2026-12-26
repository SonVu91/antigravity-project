import { VALID_RESOLUTIONS } from "./pricing";
import type {
  AnalyzeRequestPayload,
  AspectRatioOption,
  GeometryLock,
  InputSourceType,
  RenderRequestPayload,
  ThinkingLevel,
  ToolMode,
} from "./types";

const VALID_TOOL_MODES: ToolMode[] = [
  "render_ai",
  "inpaint_annotate",
  "material_swap",
  "relighting",
  "multi_angle",
  "floorplan_2d",
];

const VALID_GEOMETRY_LOCKS: GeometryLock[] = ["strict", "balanced", "creative"];
const VALID_THINKING_LEVELS: ThinkingLevel[] = ["minimal", "medium", "high"];
const VALID_INPUT_SOURCES: InputSourceType[] = [
  "3dsmax_clay",
  "corona_draft",
  "empty_room",
  "hand_sketch",
  "autocad_2d",
];
const VALID_ASPECT_RATIOS: AspectRatioOption[] = [
  "original",
  "16:9",
  "4:3",
  "3:4",
  "1:1",
];

export interface ValidationResult<T> {
  ok: boolean;
  data?: T;
  error?: string;
}

export function resolveApiKey(headerKey: string | null, envKey?: string): string | null {
  const fromHeader = headerKey?.trim();
  if (fromHeader) return fromHeader;
  const fromEnv = envKey?.trim();
  if (fromEnv) return fromEnv;
  return null;
}

export function validateAnalyzePayload(body: unknown): ValidationResult<AnalyzeRequestPayload> {
  if (!body || typeof body !== "object") {
    return { ok: false, error: "Payload phân tích ảnh không hợp lệ." };
  }

  const record = body as Record<string, unknown>;
  const imageBase64 = typeof record.imageBase64 === "string" ? record.imageBase64.trim() : "";
  const mode = record.mode;
  const roomType = typeof record.roomType === "string" ? record.roomType.trim() : undefined;

  if (!imageBase64) {
    return { ok: false, error: "Thiếu dữ liệu ảnh đầu vào (imageBase64)." };
  }

  if (mode !== "suggest_prompt" && mode !== "extract_5_parts") {
    return {
      ok: false,
      error: "Chế độ phân tích phải là 'suggest_prompt' hoặc 'extract_5_parts'.",
    };
  }

  return {
    ok: true,
    data: {
      imageBase64,
      mode,
      roomType,
    },
  };
}

export function validateRenderPayload(body: unknown): ValidationResult<RenderRequestPayload> {
  if (!body || typeof body !== "object") {
    return { ok: false, error: "Payload render không hợp lệ." };
  }

  const record = body as Record<string, unknown>;
  const toolMode = record.toolMode as ToolMode;
  const prompt = typeof record.prompt === "string" ? record.prompt.trim() : "";
  const sourceImageBase64 =
    typeof record.sourceImageBase64 === "string" ? record.sourceImageBase64.trim() : "";
  const resolution = record.resolution as RenderRequestPayload["resolution"];
  const thinkingLevel = (record.thinkingLevel ?? "medium") as ThinkingLevel;
  const geometryLock = (record.geometryLock ?? "strict") as GeometryLock;
  const count = typeof record.count === "number" ? record.count : 1;
  const inputSourceType = record.inputSourceType as InputSourceType | undefined;
  const aspectRatio = (record.aspectRatio ?? "original") as AspectRatioOption;
  const modelId = typeof record.modelId === "string" ? record.modelId.trim() : undefined;

  if (!VALID_TOOL_MODES.includes(toolMode)) {
    return { ok: false, error: "Công cụ render (toolMode) không hợp lệ." };
  }

  if (!sourceImageBase64) {
    return { ok: false, error: "Vui lòng tải hoặc dán ảnh đầu vào trước khi Render." };
  }

  if (!prompt) {
    return { ok: false, error: "Prompt diễn họa không được để trống." };
  }

  if (!VALID_RESOLUTIONS.includes(resolution)) {
    return { ok: false, error: "Độ phân giải phải thuộc 1K, 2K, 4K hoặc 8K." };
  }

  if (!VALID_THINKING_LEVELS.includes(thinkingLevel)) {
    return { ok: false, error: "Thinking Level phải là minimal, medium hoặc high." };
  }

  if (!VALID_GEOMETRY_LOCKS.includes(geometryLock)) {
    return { ok: false, error: "Mức bám hình khối phải là strict, balanced hoặc creative." };
  }

  if (!Number.isInteger(count) || count < 1 || count > 4) {
    return { ok: false, error: "Số lượng phương án phải từ 1 đến 4." };
  }

  if (inputSourceType && !VALID_INPUT_SOURCES.includes(inputSourceType)) {
    return { ok: false, error: "Loại nguồn ảnh đầu vào không hợp lệ." };
  }

  if (!VALID_ASPECT_RATIOS.includes(aspectRatio)) {
    return { ok: false, error: "Tỷ lệ khung hình không hợp lệ." };
  }

  const referenceImages = Array.isArray(record.referenceImages)
    ? record.referenceImages
        .slice(0, 3)
        .filter((item): item is { dataUrl: string; label?: string; isMasterAngle?: boolean } =>
          Boolean(item && typeof item === "object" && typeof (item as { dataUrl?: unknown }).dataUrl === "string")
        )
    : undefined;

  return {
    ok: true,
    data: {
      toolMode,
      inputSourceType,
      modelId,
      prompt,
      sourceImageBase64,
      annotatedImageBase64:
        typeof record.annotatedImageBase64 === "string" ? record.annotatedImageBase64 : undefined,
      maskImageBase64:
        typeof record.maskImageBase64 === "string" ? record.maskImageBase64 : undefined,
      referenceImages,
      resolution,
      aspectRatio,
      thinkingLevel,
      count,
      geometryLock,
    },
  };
}

export function isQuotaOrBillingError(statusCode: number | undefined, message: string): boolean {
  if (statusCode === 402 || statusCode === 403 || statusCode === 429) {
    return true;
  }
  const lowered = message.toLowerCase();
  return (
    lowered.includes("quota") ||
    lowered.includes("resource_exhausted") ||
    lowered.includes("billing") ||
    lowered.includes("paid tier") ||
    lowered.includes("permission_denied") ||
    lowered.includes("rate limit")
  );
}
