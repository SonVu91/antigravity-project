import {
  CONSTRUCTION_MATERIAL_CHIPS,
  DEFAULT_ARCHITECTURAL_NEGATIVE_PROMPT,
  INPUT_SOURCE_OPTIONS,
  LENS_OPTIONS,
  LIGHTING_CHIPS,
  ROOM_TYPES,
  STYLE_PRESETS,
} from "./presets";
import type {
  AspectRatioOption,
  CanvasAnnotation,
  GeometryLock,
  InputSourceType,
  LensOption,
  LightPin,
  ReferenceImageItem,
  ToolMode,
} from "./types";

export interface PromptBuildInput {
  toolMode: ToolMode;
  inputSourceType: InputSourceType;
  stylePresetId: string;
  roomTypeId: string;
  geometryLock: GeometryLock;
  aspectRatio: AspectRatioOption;
  lens: LensOption;
  useArchitecturalNegativePrompt: boolean;
  customNegativePrompt?: string;
  selectedMaterialChipIds: string[];
  selectedLightingChipIds: string[];
  customUserPrompt?: string;
  sunHour?: number; // 5..23 for relighting
  weatherTone?: "clear_sunny" | "soft_overcast" | "golden_sunset" | "warm_night";
  floorplanOutputMode?: "colored_2d" | "cutaway_3d";
  annotations?: CanvasAnnotation[];
  lightPins?: LightPin[];
  hasBrushMask?: boolean;
  referenceImages?: ReferenceImageItem[];
}

export interface BuiltPromptResult {
  englishPrompt: string;
  vietnameseSummary: string;
  imageOrderGuide: string[];
}

function describeGeometryLock(lock: GeometryLock): string {
  switch (lock) {
    case "strict":
      return "STRICT GEOMETRY LOCK: Maintain 100% of the structural edges, cabinet lines, ceiling soffits, wall partitions, window frames, and camera perspective from Image 1 without shifting or adding unrequested architecture.";
    case "balanced":
      return "BALANCED GEOMETRY LOCK: Preserve the primary room layout, architectural shell, and main furniture placement from Image 1 while refining millwork proportions, styling accents, and surface detailing.";
    case "creative":
      return "CREATIVE CONCEPT MODE: Use Image 1 as spatial envelope guidance while freely proposing cohesive architectural interior layouts, bespoke cabinetry, and designer furniture.";
  }
}

function describeToolDirective(input: PromptBuildInput): string {
  switch (input.toolMode) {
    case "render_ai":
      return "TASK: Transform Image 1 into an ultra-photorealistic architectural interior visualization comparable to high-end Corona Renderer 9 photography.";
    case "inpaint_annotate": {
      const maskNote = input.hasBrushMask
        ? "Focus modifications strictly inside the highlighted brush mask region(s) shown on Image 1 while keeping all unmasked areas seamless and unchanged."
        : "Apply localized targeted edits strictly where indicated by the drawn arrows and callout annotations on Image 1, keeping all other areas untouched.";
      return `TASK (LOCALIZED INPAINT & ANNOTATION EDIT): ${maskNote} Remove all drawn arrows, mask overlays, and text callouts in the final photorealistic output.`;
    }
    case "material_swap":
      return "TASK (MATERIAL SWAP): Replace the target surface/cabinet/stone finish indicated on Image 1 with the exact texture, grain scale, sheen, and color tone of the provided material swatch reference image(s), maintaining realistic reflections and edge joinery.";
    case "relighting": {
      const hour = input.sunHour ?? 16;
      const weatherMap: Record<NonNullable<PromptBuildInput["weatherTone"]>, string> = {
        clear_sunny: "crisp clear sunlight",
        soft_overcast: "soft overcast diffused daylight",
        golden_sunset: "warm golden-hour low-angle sunset light",
        warm_night: "deep evening sky outside with warm 3000K interior lighting",
      };
      const weatherText = weatherMap[input.weatherTone ?? "golden_sunset"];
      return `TASK (ARCHITECTURAL RELIGHTING): Keep all geometry and materials from Image 1 intact, and re-render the lighting atmosphere for ${hour}:00 (${weatherText}). Follow all numbered light pin markers on Image 1 and remove all pin markers in the final image.`;
    }
    case "multi_angle":
      return "TASK (MULTI-ANGLE CONSISTENCY): Render the new camera viewpoint in Image 1 while strictly locking the exact material palette, wood veneer tone, marble veining, PVD metal finish, lighting color temperature, and styling established in the Master Reference image.";
    case "floorplan_2d":
      return input.floorplanOutputMode === "cutaway_3d"
        ? "TASK (2D AUTOCAD FLOORPLAN TO 3D CUTAWAY): Convert the 2D AutoCAD floorplan in Image 1 into an elevated isometric 3D cutaway architectural interior visualization with photorealistic flooring, bespoke cabinetry, furniture, and soft global shadows while strictly following wall and room proportions."
        : "TASK (2D AUTOCAD FLOORPLAN PRESENTATION RENDER): Convert the 2D AutoCAD floorplan in Image 1 into a clean top-down architectural presentation colored floorplan with realistic wood/stone flooring textures, furniture shading, soft ambient occlusion shadows, and legible spatial zoning.";
  }
}

function formatLightKind(kind: LightPin["kind"]): string {
  switch (kind) {
    case "warm_led":
      return "Warm architectural LED strip/accent light (3000K)";
    case "neutral_light":
      return "Neutral architectural ceiling downlight (4000K)";
    case "window_sun":
      return "Natural directional window sunlight entrance";
  }
}

export function buildInteriorPrompt(input: PromptBuildInput): BuiltPromptResult {
  const stylePreset =
    STYLE_PRESETS.find((p) => p.id === input.stylePresetId) ?? STYLE_PRESETS[0];
  const sourcePreset =
    INPUT_SOURCE_OPTIONS.find((s) => s.id === input.inputSourceType) ??
    INPUT_SOURCE_OPTIONS[0];
  const room = ROOM_TYPES.find((r) => r.id === input.roomTypeId) ?? ROOM_TYPES[0];
  const lensOption = LENS_OPTIONS.find((l) => l.id === input.lens) ?? LENS_OPTIONS[0];

  const sections: string[] = [];
  const imageOrderGuide: string[] = [
    `Ảnh 1: Ảnh đầu vào chính (${sourcePreset.label}${
      input.hasBrushMask ||
      (input.annotations && input.annotations.length > 0) ||
      (input.lightPins && input.lightPins.length > 0)
        ? " — đã ghép đánh dấu Canvas"
        : ""
    })`,
  ];

  sections.push(describeToolDirective(input));
  sections.push(`SOURCE IMAGE CONTEXT: ${sourcePreset.promptInstruction}`);
  sections.push(describeGeometryLock(input.geometryLock));
  sections.push(`SPACE TYPE: ${room.en}.`);
  sections.push(`STYLE DIRECTION (${stylePreset.name}): ${stylePreset.promptSnippet}.`);

  const materialSnippets = CONSTRUCTION_MATERIAL_CHIPS.filter((c) =>
    input.selectedMaterialChipIds.includes(c.id)
  ).map((c) => c.en);
  if (materialSnippets.length > 0) {
    sections.push(`MILLWORK & MATERIAL SPECIFICATIONS: ${materialSnippets.join("; ")}.`);
  }

  const lightingSnippets = LIGHTING_CHIPS.filter((c) =>
    input.selectedLightingChipIds.includes(c.id)
  ).map((c) => c.en);
  if (lightingSnippets.length > 0) {
    sections.push(`LIGHTING ATMOSPHERE: ${lightingSnippets.join("; ")}.`);
  }

  const refs = (input.referenceImages ?? []).slice(0, 3);
  if (refs.length > 0) {
    const refDirectives: string[] = [];
    refs.forEach((ref, idx) => {
      const imageNum = idx + 2;
      const roleLabel = ref.isMasterAngle
        ? "MASTER ANGLE REFERENCE (lock materials, palette & lighting)"
        : ref.label?.trim() || `Reference ${idx + 1}`;
      imageOrderGuide.push(`Ảnh ${imageNum}: ${roleLabel}`);

      if (ref.analysis) {
        const enabledParts: string[] = [];
        if (ref.analysis.geometry.enabled && ref.analysis.geometry.text.trim()) {
          enabledParts.push(`Geometry: ${ref.analysis.geometry.text.trim()}`);
        }
        if (ref.analysis.materials.enabled && ref.analysis.materials.text.trim()) {
          enabledParts.push(`Materials & Details: ${ref.analysis.materials.text.trim()}`);
        }
        if (ref.analysis.context.enabled && ref.analysis.context.text.trim()) {
          enabledParts.push(`Context: ${ref.analysis.context.text.trim()}`);
        }
        if (ref.analysis.lighting.enabled && ref.analysis.lighting.text.trim()) {
          enabledParts.push(`Lighting: ${ref.analysis.lighting.text.trim()}`);
        }
        if (ref.analysis.renderStyle.enabled && ref.analysis.renderStyle.text.trim()) {
          enabledParts.push(`Render Style: ${ref.analysis.renderStyle.text.trim()}`);
        }
        if (enabledParts.length > 0) {
          refDirectives.push(`Image ${imageNum} (${roleLabel}) -> ${enabledParts.join(" | ")}`);
        } else {
          refDirectives.push(`Image ${imageNum} (${roleLabel}) as visual inspiration.`);
        }
      } else {
        refDirectives.push(`Image ${imageNum} (${roleLabel}) as direct visual/material reference.`);
      }
    });
    sections.push(`REFERENCE IMAGES GUIDE:\n- ${refDirectives.join("\n- ")}`);
  }

  if (input.annotations && input.annotations.length > 0) {
    const noteLines = input.annotations.map((ann, idx) => {
      const px = Math.round(ann.toX * 100);
      const py = Math.round(ann.toY * 100);
      return `${idx + 1}. Arrow pointing to (${px}%, ${py}%): "${ann.note.trim() || "Apply targeted edit here"}"`;
    });
    sections.push(`CANVAS CALLOUT NOTES (execute and remove markers in final image):\n${noteLines.join("\n")}`);
  }

  if (input.lightPins && input.lightPins.length > 0) {
    const pinLines = input.lightPins.map((pin, idx) => {
      const px = Math.round(pin.x * 100);
      const py = Math.round(pin.y * 100);
      const customLabel = pin.label?.trim() ? ` — ${pin.label.trim()}` : "";
      return `Light #${idx + 1} at (${px}%, ${py}%): ${formatLightKind(pin.kind)}${customLabel}`;
    });
    sections.push(`LIGHT PIN PLACEMENTS (render natural glow, remove pin numbers):\n${pinLines.join("\n")}`);
  }

  if (input.customUserPrompt?.trim()) {
    sections.push(`ADDITIONAL DESIGNER INSTRUCTIONS: ${input.customUserPrompt.trim()}`);
  }

  const ratioClause =
    input.aspectRatio === "original"
      ? "Keep the exact original aspect ratio of Image 1."
      : `Output framing aspect ratio: ${input.aspectRatio}.`;
  sections.push(
    `CAMERA & RENDER QUALITY: Photorealistic architectural photography, ${lensOption.prompt}. ${ratioClause} Ultra-sharp physical textures, accurate reflections, natural soft shadows, zero noise.`
  );

  const negativePieces: string[] = [];
  if (input.useArchitecturalNegativePrompt) {
    negativePieces.push(DEFAULT_ARCHITECTURAL_NEGATIVE_PROMPT);
  }
  if (input.customNegativePrompt?.trim()) {
    negativePieces.push(input.customNegativePrompt.trim());
  }
  if (negativePieces.length > 0) {
    sections.push(`AVOID (NEGATIVE CONSTRAINTS): ${negativePieces.join(", ")}.`);
  }

  const vietnameseSummary = [
    `Công cụ: ${input.toolMode}`,
    `Nguồn: ${sourcePreset.label}`,
    `Phong cách: ${stylePreset.name}`,
    `Phòng: ${room.label}`,
    `Khóa hình khối: ${input.geometryLock}`,
    `Tỷ lệ: ${input.aspectRatio === "original" ? "Giữ gốc" : input.aspectRatio} | Ống kính: ${input.lens}`,
  ].join(" • ");

  return {
    englishPrompt: sections.join("\n\n"),
    vietnameseSummary,
    imageOrderGuide,
  };
}
