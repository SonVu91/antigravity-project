import { GoogleGenAI } from "@google/genai";
import { DEFAULT_IMAGE_MODEL, DEFAULT_VISION_MODEL, PRO_IMAGE_MODEL } from "./presets";
import type {
  AspectRatioOption,
  ReferenceFiveParts,
  RenderRequestPayload,
  Resolution,
} from "./types";

function parseBase64DataUrl(dataUrl: string): { mimeType: string; data: string } {
  const match = dataUrl.match(/^data:([^;]+);base64,(.+)$/);
  if (match) {
    return { mimeType: match[1], data: match[2] };
  }
  return { mimeType: "image/png", data: dataUrl };
}

function extractJsonObject(text: string): string {
  const trimmed = text.trim();
  const fenceMatch = trimmed.match(/```(?:json)?\s*([\s\S]*?)```/i);
  if (fenceMatch) return fenceMatch[1].trim();
  const firstBrace = trimmed.indexOf("{");
  const lastBrace = trimmed.lastIndexOf("}");
  if (firstBrace >= 0 && lastBrace > firstBrace) {
    return trimmed.slice(firstBrace, lastBrace + 1);
  }
  return trimmed;
}

export async function analyzeImageWithGemini(params: {
  apiKey: string;
  imageBase64: string;
  mode: "suggest_prompt" | "extract_5_parts";
  roomType?: string;
}): Promise<{ prompt?: string; parts?: ReferenceFiveParts }> {
  const ai = new GoogleGenAI({ apiKey: params.apiKey });
  const visionModel = process.env.GEMINI_VISION_MODEL || DEFAULT_VISION_MODEL;
  const img = parseBase64DataUrl(params.imageBase64);

  if (params.mode === "suggest_prompt") {
    const instruction = [
      "You are an expert architectural interior visualization director (3ds Max + Corona 9).",
      params.roomType ? `Space context: ${params.roomType}.` : "",
      "Analyze the uploaded interior image and write ONE concise, rich, photorealistic English prompt describing ideal materials, joinery details, lighting, and camera quality to elevate this scene. Return plain text only (no markdown).",
    ]
      .filter(Boolean)
      .join(" ");

    const response = await ai.models.generateContent({
      model: visionModel,
      contents: [
        {
          role: "user",
          parts: [
            { inlineData: { mimeType: img.mimeType, data: img.data } },
            { text: instruction },
          ],
        },
      ],
    });

    return { prompt: (response.text || "").trim() };
  }

  const extractInstruction = `Analyze this interior reference image and break it down into 5 architectural components.
Return STRICT JSON ONLY with this exact schema (short clear English descriptions, 1-2 sentences each):
{
  "geometry": "spatial massing, cabinet lines, curved edges, ceiling & proportion details",
  "materials": "wood veneer, marble stone veining, PVD metal trims, fabrics, glass finishes",
  "context": "furniture styling, decor accessories, architectural backdrop",
  "lighting": "daylight direction, cove LED warmth, contrast, shadow softness",
  "renderStyle": "photographic tone, lens feel, color grading, Corona 9 realism"
}`;

  const response = await ai.models.generateContent({
    model: visionModel,
    contents: [
      {
        role: "user",
        parts: [
          { inlineData: { mimeType: img.mimeType, data: img.data } },
          { text: extractInstruction },
        ],
      },
    ],
  });

  const rawJson = extractJsonObject(response.text || "{}");
  const parsed = JSON.parse(rawJson) as Record<string, unknown>;

  const parts: ReferenceFiveParts = {
    geometry: {
      enabled: true,
      text: typeof parsed.geometry === "string" ? parsed.geometry : "",
    },
    materials: {
      enabled: true,
      text: typeof parsed.materials === "string" ? parsed.materials : "",
    },
    context: {
      enabled: true,
      text: typeof parsed.context === "string" ? parsed.context : "",
    },
    lighting: {
      enabled: true,
      text: typeof parsed.lighting === "string" ? parsed.lighting : "",
    },
    renderStyle: {
      enabled: true,
      text: typeof parsed.renderStyle === "string" ? parsed.renderStyle : "",
    },
  };

  return { parts };
}

function mapEffectiveResolution(modelId: string, resolution: Resolution): Resolution {
  if (modelId === PRO_IMAGE_MODEL && resolution === "8K") {
    return "4K";
  }
  return resolution;
}

export async function generateSingleVariantWithGemini(params: {
  apiKey: string;
  payload: RenderRequestPayload;
  modelId?: string;
}): Promise<string> {
  const ai = new GoogleGenAI({ apiKey: params.apiKey });
  const model =
    params.modelId?.trim() ||
    params.payload.modelId?.trim() ||
    process.env.GEMINI_IMAGE_MODEL ||
    DEFAULT_IMAGE_MODEL;

  const primaryImageRaw =
    params.payload.annotatedImageBase64 || params.payload.sourceImageBase64;
  const primaryImage = parseBase64DataUrl(primaryImageRaw);

  const parts: Array<
    { text: string } | { inlineData: { mimeType: string; data: string } }
  > = [{ inlineData: { mimeType: primaryImage.mimeType, data: primaryImage.data } }];

  if (params.payload.maskImageBase64 && params.payload.toolMode === "inpaint_annotate") {
    const maskImg = parseBase64DataUrl(params.payload.maskImageBase64);
    parts.push({ inlineData: { mimeType: maskImg.mimeType, data: maskImg.data } });
  }

  for (const ref of (params.payload.referenceImages ?? []).slice(0, 3)) {
    const refImg = parseBase64DataUrl(ref.dataUrl);
    parts.push({ inlineData: { mimeType: refImg.mimeType, data: refImg.data } });
  }

  parts.push({ text: params.payload.prompt });

  const effectiveRes = mapEffectiveResolution(model, params.payload.resolution);
  const imageConfig: Record<string, string> = {
    imageSize: effectiveRes,
  };
  const ratio: AspectRatioOption | undefined = params.payload.aspectRatio;
  if (ratio && ratio !== "original") {
    imageConfig.aspectRatio = ratio;
  }

  const response = await ai.models.generateContent({
    model,
    contents: [{ role: "user", parts }],
    config: {
      responseModalities: ["IMAGE"],
      imageConfig,
    } as Record<string, unknown>,
  });

  const candidates = response.candidates ?? [];
  for (const candidate of candidates) {
    const contentParts = candidate.content?.parts ?? [];
    for (const part of contentParts) {
      if (part.inlineData?.data) {
        const mime = part.inlineData.mimeType || "image/png";
        return `data:${mime};base64,${part.inlineData.data}`;
      }
    }
  }

  throw new Error("Model không trả về dữ liệu ảnh (có thể bị bộ lọc nội dung hoặc quá tải).");
}
