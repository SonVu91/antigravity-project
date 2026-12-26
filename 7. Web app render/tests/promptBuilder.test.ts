import { describe, expect, it } from "vitest";
import { STYLE_PRESETS } from "@/lib/presets";
import { buildInteriorPrompt, type PromptBuildInput } from "@/lib/promptBuilder";
import type { InputSourceType, ToolMode } from "@/lib/types";

function makeBaseInput(overrides: Partial<PromptBuildInput> = {}): PromptBuildInput {
  return {
    toolMode: "render_ai",
    inputSourceType: "3dsmax_clay",
    stylePresetId: "luxury_modern",
    roomTypeId: "living_room",
    geometryLock: "strict",
    aspectRatio: "original",
    lens: "24mm",
    useArchitecturalNegativePrompt: true,
    selectedMaterialChipIds: ["plywood_wpb", "pvd_champagne", "mitered_stone_40mm"],
    selectedLightingChipIds: ["architectural_led"],
    ...overrides,
  };
}

describe("promptBuilder", () => {
  it("đảm bảo preset Luxury Hiện đại đứng đầu với đủ 5 mã màu chuẩn", () => {
    expect(STYLE_PRESETS).toHaveLength(7);
    expect(STYLE_PRESETS[0].id).toBe("luxury_modern");
    const hexes = STYLE_PRESETS[0].palette.map((p) => p.hex);
    expect(hexes).toEqual(["#F2EBE1", "#C5A059", "#3B2B23", "#D6C7B2", "#A6633C"]);
  });

  it("sinh prompt chuẩn cho đủ 6 ToolMode", () => {
    const modes: ToolMode[] = [
      "render_ai",
      "inpaint_annotate",
      "material_swap",
      "relighting",
      "multi_angle",
      "floorplan_2d",
    ];

    for (const toolMode of modes) {
      const built = buildInteriorPrompt(
        makeBaseInput({
          toolMode,
          hasBrushMask: toolMode === "inpaint_annotate",
          sunHour: 17,
          weatherTone: "golden_sunset",
          floorplanOutputMode: "cutaway_3d",
        })
      );
      expect(built.englishPrompt.length).toBeGreaterThan(200);
      expect(built.vietnameseSummary).toContain(toolMode);
    }
  });

  it("hỗ trợ đủ 5 InputSourceType bao gồm chế độ Enhance Corona Draft", () => {
    const sources: InputSourceType[] = [
      "3dsmax_clay",
      "corona_draft",
      "empty_room",
      "hand_sketch",
      "autocad_2d",
    ];

    for (const inputSourceType of sources) {
      const built = buildInteriorPrompt(makeBaseInput({ inputSourceType }));
      expect(built.englishPrompt).toContain("SOURCE IMAGE CONTEXT:");
    }

    const corona = buildInteriorPrompt(makeBaseInput({ inputSourceType: "corona_draft" }));
    expect(corona.englishPrompt).toContain("ENHANCE CORONA DRAFT RENDER MODE");
    expect(corona.englishPrompt).toContain("Denoise cleanly");
  });

  it("tôn trọng cả 3 mức GeometryLock (strict / balanced / creative)", () => {
    expect(buildInteriorPrompt(makeBaseInput({ geometryLock: "strict" })).englishPrompt).toContain(
      "STRICT GEOMETRY LOCK"
    );
    expect(
      buildInteriorPrompt(makeBaseInput({ geometryLock: "balanced" })).englishPrompt
    ).toContain("BALANCED GEOMETRY LOCK");
    expect(
      buildInteriorPrompt(makeBaseInput({ geometryLock: "creative" })).englishPrompt
    ).toContain("CREATIVE CONCEPT MODE");
  });

  it("ghép đúng tỷ lệ khung hình, ống kính, Negative Prompt và chip thi công tủ", () => {
    const built = buildInteriorPrompt(
      makeBaseInput({
        aspectRatio: "16:9",
        lens: "35mm",
        useArchitecturalNegativePrompt: true,
        customNegativePrompt: "no people",
        selectedMaterialChipIds: ["plywood_wpb", "curved_millwork", "tea_glass_slim"],
      })
    );

    expect(built.englishPrompt).toContain("Output framing aspect ratio: 16:9");
    expect(built.englishPrompt).toContain("35mm natural architectural interior lens");
    expect(built.englishPrompt).toContain("tilted vertical lines");
    expect(built.englishPrompt).toContain("no people");
    expect(built.englishPrompt).toContain("17.5mm moisture-resistant plywood");
    expect(built.englishPrompt).toContain("smoothly curved fluted wood");
    expect(built.englishPrompt).toContain("smoked tea-tinted tempered glass");
  });

  it("lọc đúng 5 thành phần ảnh tham chiếu theo checkbox bật/tắt và đánh số thứ tự ảnh", () => {
    const built = buildInteriorPrompt(
      makeBaseInput({
        referenceImages: [
          {
            id: "r1",
            dataUrl: "data:image/png;base64,AAA",
            label: "Master Living",
            isMasterAngle: true,
            analysis: {
              geometry: { enabled: false, text: "DO_NOT_INCLUDE_GEOMETRY" },
              materials: { enabled: true, text: "Calacatta Gold marble and matte walnut" },
              context: { enabled: false, text: "DO_NOT_INCLUDE_CONTEXT" },
              lighting: { enabled: true, text: "3000K warm cove LED" },
              renderStyle: { enabled: true, text: "Corona 9 editorial photography" },
            },
          },
        ],
      })
    );

    expect(built.imageOrderGuide).toHaveLength(2);
    expect(built.imageOrderGuide[0]).toContain("Ảnh 1:");
    expect(built.imageOrderGuide[1]).toContain("Ảnh 2: MASTER ANGLE REFERENCE");
    expect(built.englishPrompt).toContain("Calacatta Gold marble and matte walnut");
    expect(built.englishPrompt).toContain("3000K warm cove LED");
    expect(built.englishPrompt).not.toContain("DO_NOT_INCLUDE_GEOMETRY");
    expect(built.englishPrompt).not.toContain("DO_NOT_INCLUDE_CONTEXT");
  });

  it("ghép đúng ghi chú mũi tên Canvas và vị trí đặt đèn LightPin", () => {
    const built = buildInteriorPrompt(
      makeBaseInput({
        toolMode: "relighting",
        annotations: [
          {
            id: "a1",
            fromX: 0.2,
            fromY: 0.3,
            toX: 0.55,
            toY: 0.6,
            note: "Đổi mặt đá Calacatta Gold 40mm",
          },
        ],
        lightPins: [
          { id: "p1", x: 0.4, y: 0.2, kind: "warm_led", label: "Hắt khe trần" },
          { id: "p2", x: 0.85, y: 0.5, kind: "window_sun" },
        ],
      })
    );

    expect(built.englishPrompt).toContain('Arrow pointing to (55%, 60%): "Đổi mặt đá Calacatta Gold 40mm"');
    expect(built.englishPrompt).toContain("Light #1 at (40%, 20%): Warm architectural LED strip/accent light (3000K) — Hắt khe trần");
    expect(built.englishPrompt).toContain("Light #2 at (85%, 50%): Natural directional window sunlight entrance");
  });
});
