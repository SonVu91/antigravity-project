"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  KeyRound,
  Loader2,
  Palette,
  Sliders,
  Sparkles,
  Square,
  SwatchBook,
  Trash2,
  Upload,
  Wand2,
  Zap,
} from "lucide-react";
import {
  ASPECT_RATIO_OPTIONS,
  CONSTRUCTION_MATERIAL_CHIPS,
  DEFAULT_IMAGE_MODEL,
  GEOMETRY_LOCK_OPTIONS,
  INPUT_SOURCE_OPTIONS,
  LENS_OPTIONS,
  LIGHTING_CHIPS,
  PRO_IMAGE_MODEL,
  ROOM_TYPES,
  STYLE_PRESETS,
} from "@/lib/presets";
import { calculateRenderCost, formatUsd, formatVnd } from "@/lib/pricing";
import type {
  AspectRatioOption,
  ExecutionMode,
  GeometryLock,
  InputSourceType,
  LensOption,
  ReferenceFiveParts,
  ReferenceImageItem,
  Resolution,
  ThinkingLevel,
  ToolMode,
} from "@/lib/types";
import { ProBridgePanel } from "./ProBridgePanel";

type InspectorTab = "basic" | "materials" | "camera";

interface InspectorPanelProps {
  executionMode: ExecutionMode;
  onChangeExecutionMode: (mode: ExecutionMode) => void;
  onSwitchToProBridge: () => void;
  hasApiKey: boolean;
  onOpenApiKeyModal: () => void;
  onPickSourceImage: () => void;
  onPickProResultImage: () => void;
  toolMode: ToolMode;
  inputSourceType: InputSourceType;
  onChangeInputSourceType: (v: InputSourceType) => void;
  stylePresetId: string;
  onChangeStylePresetId: (id: string) => void;
  roomTypeId: string;
  onChangeRoomTypeId: (id: string) => void;
  geometryLock: GeometryLock;
  onChangeGeometryLock: (lock: GeometryLock) => void;
  aspectRatio: AspectRatioOption;
  onChangeAspectRatio: (r: AspectRatioOption) => void;
  lens: LensOption;
  onChangeLens: (l: LensOption) => void;
  useArchitecturalNegativePrompt: boolean;
  onToggleArchitecturalNegativePrompt: (v: boolean) => void;
  customNegativePrompt: string;
  onChangeCustomNegativePrompt: (v: string) => void;
  selectedMaterialChipIds: string[];
  onToggleMaterialChip: (id: string) => void;
  selectedLightingChipIds: string[];
  onToggleLightingChip: (id: string) => void;
  customUserPrompt: string;
  onChangeCustomUserPrompt: (v: string) => void;
  sunHour: number;
  onChangeSunHour: (h: number) => void;
  weatherTone: "clear_sunny" | "soft_overcast" | "golden_sunset" | "warm_night";
  onChangeWeatherTone: (
    t: "clear_sunny" | "soft_overcast" | "golden_sunset" | "warm_night"
  ) => void;
  floorplanOutputMode: "colored_2d" | "cutaway_3d";
  onChangeFloorplanOutputMode: (m: "colored_2d" | "cutaway_3d") => void;
  referenceImages: ReferenceImageItem[];
  onUploadReferenceFile: (file: File) => Promise<void>;
  onRemoveReference: (id: string) => void;
  onAnalyzeReference: (id: string) => Promise<void>;
  analyzingRefId: string | null;
  onUpdateReferencePart: (
    refId: string,
    partKey: keyof ReferenceFiveParts,
    patch: { enabled?: boolean; text?: string }
  ) => void;
  onOpenMaterialVault: () => void;
  onSuggestPromptFromSource: () => Promise<void>;
  suggestingPrompt: boolean;
  // Pro Bridge & Auto API
  builtPromptText: string;
  onOverridePromptText: (text: string) => void;
  imageOrderGuide: string[];
  hasSourceImage: boolean;
  projectName: string;
  roomLabel: string;
  versionNumber: number;
  onGetAnnotatedSource: () => Promise<string | null>;
  onNotify: (msg: string) => void;
  // Auto API settings
  activeModelId: string;
  onChangeModelId: (id: string) => void;
  resolution: Resolution;
  onChangeResolution: (res: Resolution) => void;
  thinkingLevel: ThinkingLevel;
  onChangeThinkingLevel: (lvl: ThinkingLevel) => void;
  count: number;
  onChangeCount: (c: number) => void;
  exchangeRate: number;
  isRendering: boolean;
  onTriggerRender: () => Promise<void>;
  onCancelRender: () => void;
  fallbackBannerError: string | null;
}

const FIVE_PART_LABELS: Array<{ key: keyof ReferenceFiveParts; label: string }> = [
  { key: "geometry", label: "Hình khối" },
  { key: "materials", label: "Vật liệu & Chi tiết" },
  { key: "context", label: "Bối cảnh" },
  { key: "lighting", label: "Ánh sáng" },
  { key: "renderStyle", label: "Phong cách Render" },
];

export function InspectorPanel(props: InspectorPanelProps) {
  const [activeTab, setActiveTab] = useState<InspectorTab>("basic");
  const refFileInputRef = useRef<HTMLInputElement>(null);

  // Auto-open the most relevant tab when user switches between the 6 Studio tools
  useEffect(() => {
    if (props.toolMode === "material_swap" || props.toolMode === "multi_angle") {
      setActiveTab("materials");
    } else {
      setActiveTab("basic");
    }
  }, [props.toolMode]);

  const costEstimate = calculateRenderCost({
    modelId: props.activeModelId,
    resolution: props.resolution,
    count: props.count,
    exchangeRate: props.exchangeRate,
  });

  return (
    <aside className="flex w-full lg:w-[370px] xl:w-[400px] shrink-0 flex-col border-l border-[#262D38] bg-[#151920] overflow-hidden">
      {/* 3 Compact Tabs Header */}
      <div className="grid shrink-0 grid-cols-3 border-b border-[#262D38] bg-[#12161C] p-1.5 gap-1">
        {(
          [
            { id: "basic", label: "Cơ bản", icon: Sliders },
            { id: "materials", label: "Vật liệu & Mẫu", icon: Palette },
            { id: "camera", label: "Camera & Khác", icon: Camera },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`flex items-center justify-center gap-1.5 rounded-md py-1.5 text-[11px] font-medium transition ${
                active
                  ? "bg-[#C5A059] text-[#0E1013] shadow-xs"
                  : "text-[#9AA3B2] hover:bg-[#1C222B] hover:text-[#F2EBE1]"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Scrollable Tab Body */}
      <div className="flex-1 space-y-4 overflow-y-auto p-3.5">
        {activeTab === "basic" && (
          <>
            {/* Input Source Type */}
            <div>
              <label
                htmlFor="input-source-type-select"
                className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]"
              >
                Nguồn ảnh đầu vào
              </label>
              <select
                id="input-source-type-select"
                name="inputSourceType"
                value={props.inputSourceType}
                onChange={(e) =>
                  props.onChangeInputSourceType(e.target.value as InputSourceType)
                }
                className="w-full rounded-lg border border-[#262D38] bg-[#0E1013] px-2.5 py-2 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              >
                {INPUT_SOURCE_OPTIONS.map((opt) => (
                  <option key={opt.id} value={opt.id}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-[10px] text-[#9AA3B2]">
                {INPUT_SOURCE_OPTIONS.find((o) => o.id === props.inputSourceType)?.hint}
              </p>
            </div>

            {/* Tool-specific controls: Relighting / Floorplan */}
            {props.toolMode === "relighting" && (
              <div className="space-y-2 rounded-lg border border-[#C5A059]/30 bg-[#0E1013] p-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-[#C5A059]">Khung giờ nắng</span>
                  <span className="font-semibold text-[#F2EBE1]">{props.sunHour}:00</span>
                </div>
                <input
                  id="relighting-sun-hour"
                  name="sunHour"
                  aria-label="Khung giờ nắng"
                  type="range"
                  min={5}
                  max={23}
                  value={props.sunHour}
                  onChange={(e) => props.onChangeSunHour(Number(e.target.value))}
                  className="w-full accent-[#C5A059]"
                />
                <div className="grid grid-cols-2 gap-1.5 pt-1">
                  {(
                    [
                      { id: "clear_sunny", label: "Nắng trong" },
                      { id: "soft_overcast", label: "Trời dịu mát" },
                      { id: "golden_sunset", label: "Hoàng hôn ấm" },
                      { id: "warm_night", label: "Buổi tối đèn ấm" },
                    ] as const
                  ).map((w) => (
                    <button
                      key={w.id}
                      type="button"
                      onClick={() => props.onChangeWeatherTone(w.id)}
                      className={`rounded py-1 text-[11px] border ${
                        props.weatherTone === w.id
                          ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                          : "border-[#262D38] bg-[#151920] text-[#9AA3B2]"
                      }`}
                    >
                      {w.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {props.toolMode === "floorplan_2d" && (
              <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-[#262D38] bg-[#0E1013] p-2">
                <button
                  type="button"
                  onClick={() => props.onChangeFloorplanOutputMode("colored_2d")}
                  className={`rounded py-1.5 text-[11px] font-medium ${
                    props.floorplanOutputMode === "colored_2d"
                      ? "bg-[#C5A059] text-[#0E1013]"
                      : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                  }`}
                >
                  Đổ màu 2D có bóng
                </button>
                <button
                  type="button"
                  onClick={() => props.onChangeFloorplanOutputMode("cutaway_3d")}
                  className={`rounded py-1.5 text-[11px] font-medium ${
                    props.floorplanOutputMode === "cutaway_3d"
                      ? "bg-[#C5A059] text-[#0E1013]"
                      : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                  }`}
                >
                  Phối cảnh 3D cắt nóc
                </button>
              </div>
            )}

            {/* Style Presets (Luxury Hiện đại first) */}
            <div>
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                Phong cách nội thất (7 Preset)
              </label>
              <div className="space-y-1.5">
                {STYLE_PRESETS.map((preset) => {
                  const active = props.stylePresetId === preset.id;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => props.onChangeStylePresetId(preset.id)}
                      className={`w-full rounded-lg border p-2 text-left transition ${
                        active
                          ? "border-[#C5A059] bg-[#C5A059]/12"
                          : "border-[#262D38] bg-[#0E1013] hover:border-[#394352]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-[#F2EBE1]">
                          {preset.name}
                        </span>
                        <div className="flex items-center gap-1">
                          {preset.palette.map((swatch) => (
                            <span
                              key={swatch.hex}
                              title={`${swatch.name} (${swatch.hex})`}
                              style={{ backgroundColor: swatch.hex }}
                              className="h-3 w-3 rounded-full border border-white/20"
                            />
                          ))}
                        </div>
                      </div>
                      <div className="mt-0.5 truncate text-[10px] text-[#9AA3B2]">
                        {preset.tagline}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Room Type */}
            <div>
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                Loại phòng
              </label>
              <div className="flex flex-wrap gap-1.5">
                {ROOM_TYPES.map((room) => (
                  <button
                    key={room.id}
                    type="button"
                    onClick={() => props.onChangeRoomTypeId(room.id)}
                    className={`rounded-md px-2.5 py-1 text-[11px] font-medium border transition ${
                      props.roomTypeId === room.id
                        ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                        : "border-[#262D38] bg-[#0E1013] text-[#9AA3B2] hover:text-[#F2EBE1]"
                    }`}
                  >
                    {room.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Geometry Lock */}
            <div>
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                Mức bám hình khối (Geometry Lock)
              </label>
              <div className="grid grid-cols-3 gap-1.5">
                {GEOMETRY_LOCK_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    title={opt.hint}
                    onClick={() => props.onChangeGeometryLock(opt.id)}
                    className={`rounded-lg border py-1.5 text-center text-xs font-medium ${
                      props.geometryLock === opt.id
                        ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                        : "border-[#262D38] bg-[#0E1013] text-[#9AA3B2] hover:text-[#F2EBE1]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Quick Lighting Chips */}
            <div>
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                Ánh sáng nhanh
              </label>
              <div className="flex flex-wrap gap-1.5">
                {LIGHTING_CHIPS.map((chip) => {
                  const selected = props.selectedLightingChipIds.includes(chip.id);
                  return (
                    <button
                      key={chip.id}
                      type="button"
                      onClick={() => props.onToggleLightingChip(chip.id)}
                      className={`rounded-full px-2.5 py-1 text-[11px] border transition ${
                        selected
                          ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                          : "border-[#262D38] bg-[#0E1013] text-[#9AA3B2] hover:text-[#F2EBE1]"
                      }`}
                    >
                      {chip.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Custom Designer Note + AI Suggest */}
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="custom-designer-prompt"
                  className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]"
                >
                  Yêu cầu bổ sung của KTS
                </label>
                <button
                  type="button"
                  disabled={!props.hasSourceImage || props.suggestingPrompt}
                  onClick={props.onSuggestPromptFromSource}
                  className="flex items-center gap-1 rounded bg-[#1C222B] px-2 py-0.5 text-[10px] font-medium text-[#C5A059] hover:bg-[#C5A059]/20 disabled:opacity-40"
                >
                  {props.suggestingPrompt ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Sparkles className="h-3 w-3" />
                  )}
                  <span>AI Gợi ý từ ảnh</span>
                </button>
              </div>
              <textarea
                id="custom-designer-prompt"
                name="customUserPrompt"
                rows={2}
                value={props.customUserPrompt}
                onChange={(e) => props.onChangeCustomUserPrompt(e.target.value)}
                placeholder="vd: thêm thảm lông ngắn màu kem, giữ nguyên vị trí đảo bếp..."
                className="w-full rounded-lg border border-[#262D38] bg-[#0E1013] p-2 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              />
            </div>
          </>
        )}

        {activeTab === "materials" && (
          <>
            {/* Construction & Material Chips */}
            <div>
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                Chi tiết thi công tủ & Vật liệu nhanh
              </label>
              <div className="flex flex-wrap gap-1.5">
                {CONSTRUCTION_MATERIAL_CHIPS.map((chip) => {
                  const selected = props.selectedMaterialChipIds.includes(chip.id);
                  return (
                    <button
                      key={chip.id}
                      type="button"
                      onClick={() => props.onToggleMaterialChip(chip.id)}
                      className={`rounded-md px-2 py-1 text-[11px] border transition ${
                        selected
                          ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                          : "border-[#262D38] bg-[#0E1013] text-[#9AA3B2] hover:text-[#F2EBE1]"
                      }`}
                    >
                      {chip.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Reference Images + Material Vault */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                  Ảnh tham chiếu / Vật liệu ({props.referenceImages.length}/3)
                </label>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={props.onOpenMaterialVault}
                    className="flex items-center gap-1 rounded border border-[#C5A059]/40 bg-[#C5A059]/10 px-2 py-1 text-[10px] font-medium text-[#C5A059] hover:bg-[#C5A059]/20"
                  >
                    <SwatchBook className="h-3 w-3" />
                    <span>Kho Vật Liệu</span>
                  </button>
                  <button
                    type="button"
                    disabled={props.referenceImages.length >= 3}
                    onClick={() => refFileInputRef.current?.click()}
                    className="flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-1 text-[10px] text-[#F2EBE1] hover:border-[#C5A059] disabled:opacity-40"
                  >
                    <Upload className="h-3 w-3" />
                    <span>Tải ảnh</span>
                  </button>
                  <input
                    ref={refFileInputRef}
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      if (file) await props.onUploadReferenceFile(file);
                      e.target.value = "";
                    }}
                  />
                </div>
              </div>

              {props.referenceImages.length === 0 ? (
                <div className="rounded-lg border border-dashed border-[#262D38] bg-[#0E1013] p-4 text-center text-[11px] text-[#9AA3B2]">
                  Thêm tối đa 3 ảnh mẫu vật liệu, ảnh moodboard hoặc Master Reference để đồng bộ
                  nhiều góc.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {props.referenceImages.map((ref, idx) => (
                    <div
                      key={ref.id}
                      className="rounded-lg border border-[#262D38] bg-[#0E1013] p-2.5 space-y-2"
                    >
                      <div className="flex items-center gap-2.5">
                        <img
                          src={ref.dataUrl}
                          alt={ref.label || `Tham chiếu ${idx + 1}`}
                          className="h-12 w-16 shrink-0 rounded object-cover bg-[#1C222B]"
                        />
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="rounded bg-[#C5A059]/20 px-1.5 py-0.5 text-[10px] font-semibold text-[#C5A059]">
                              Ảnh {idx + 2}
                            </span>
                            {ref.isMasterAngle && (
                              <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                                Master Angle
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 truncate text-[11px] text-[#F2EBE1]">
                            {ref.label || `Ảnh tham chiếu #${idx + 1}`}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => props.onRemoveReference(ref.id)}
                          className="rounded p-1 text-red-400 hover:bg-red-500/15"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      <button
                        type="button"
                        disabled={props.analyzingRefId === ref.id}
                        onClick={() => props.onAnalyzeReference(ref.id)}
                        className="flex w-full items-center justify-center gap-1.5 rounded bg-[#1C222B] py-1.5 text-[11px] font-medium text-[#C5A059] hover:bg-[#C5A059]/20 disabled:opacity-50"
                      >
                        {props.analyzingRefId === ref.id ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Sparkles className="h-3.5 w-3.5" />
                        )}
                        <span>AI Phân tích 5 thành phần (Gemini Flash)</span>
                      </button>

                      {ref.analysis && (
                        <div className="space-y-1.5 border-t border-[#262D38] pt-2">
                          {FIVE_PART_LABELS.map(({ key, label }) => {
                            const field = ref.analysis![key];
                            return (
                              <div key={key} className="space-y-1">
                                <label className="flex items-center gap-1.5 text-[11px] text-[#F2EBE1]">
                                  <input
                                    type="checkbox"
                                    checked={field.enabled}
                                    onChange={(e) =>
                                      props.onUpdateReferencePart(ref.id, key, {
                                        enabled: e.target.checked,
                                      })
                                    }
                                    className="accent-[#C5A059]"
                                  />
                                  <span className="font-medium">{label}</span>
                                </label>
                                {field.enabled && (
                                  <input
                                    type="text"
                                    value={field.text}
                                    onChange={(e) =>
                                      props.onUpdateReferencePart(ref.id, key, {
                                        text: e.target.value,
                                      })
                                    }
                                    className="w-full rounded border border-[#262D38] bg-[#151920] px-2 py-1 text-[10px] text-[#F2EBE1] outline-none focus:border-[#C5A059]"
                                  />
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}

        {activeTab === "camera" && (
          <>
            {/* Aspect Ratio */}
            <div>
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                Khóa Tỷ lệ khung hình (Aspect Ratio)
              </label>
              <div className="grid grid-cols-5 gap-1">
                {ASPECT_RATIO_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => props.onChangeAspectRatio(opt.id)}
                    className={`rounded-md border py-1.5 text-[11px] font-medium ${
                      props.aspectRatio === opt.id
                        ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                        : "border-[#262D38] bg-[#0E1013] text-[#9AA3B2]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Lens Option */}
            <div>
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-[#9AA3B2]">
                Góc ống kính kiến trúc
              </label>
              <div className="grid grid-cols-3 gap-1.5">
                {LENS_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => props.onChangeLens(opt.id)}
                    className={`rounded-lg border py-1.5 text-xs font-medium ${
                      props.lens === opt.id
                        ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                        : "border-[#262D38] bg-[#0E1013] text-[#9AA3B2]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Negative Prompt */}
            <div className="space-y-2 rounded-lg border border-[#262D38] bg-[#0E1013] p-3">
              <label className="flex items-center gap-2 text-xs font-medium text-[#F2EBE1]">
                <input
                  type="checkbox"
                  checked={props.useArchitecturalNegativePrompt}
                  onChange={(e) =>
                    props.onToggleArchitecturalNegativePrompt(e.target.checked)
                  }
                  className="accent-[#C5A059]"
                />
                <span>Bật Negative Prompt chống méo đường đứng</span>
              </label>
              <p className="text-[10px] text-[#9AA3B2]">
                Tự động loại trừ lỗi nghiêng tường/trần, méo fisheye, bóng đèn lơ lửng và vân gỗ
                giả nhựa.
              </p>
              <textarea
                id="custom-negative-prompt"
                name="customNegativePrompt"
                aria-label="Negative Prompt bổ sung"
                rows={2}
                value={props.customNegativePrompt}
                onChange={(e) => props.onChangeCustomNegativePrompt(e.target.value)}
                placeholder="Tránh thêm (tùy chọn, vd: no people, no pets, no bright red)..."
                className="w-full rounded border border-[#262D38] bg-[#151920] p-2 text-[11px] text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              />
            </div>
          </>
        )}
      </div>

      {/* Sticky Action Footer (Always visible in 1 click) */}
      <div className="shrink-0 space-y-2.5 border-t border-[#262D38] bg-[#12161C] p-3.5">
        {/* Quick Mode Switcher right above the Render action so user never loses the Render button */}
        <div className="grid grid-cols-2 gap-1 rounded-lg border border-[#262D38] bg-[#0E1013] p-0.5">
          <button
            type="button"
            onClick={() => props.onChangeExecutionMode("pro_bridge")}
            className={`flex items-center justify-center gap-1.5 rounded-md py-1.5 text-[11px] font-semibold transition ${
              props.executionMode === "pro_bridge"
                ? "bg-[#C5A059] text-[#0E1013] shadow-xs"
                : "text-[#9AA3B2] hover:text-[#F2EBE1]"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>Render 0đ (Gemini Pro)</span>
          </button>
          <button
            type="button"
            onClick={() => props.onChangeExecutionMode("auto_api")}
            className={`flex items-center justify-center gap-1.5 rounded-md py-1.5 text-[11px] font-semibold transition ${
              props.executionMode === "auto_api"
                ? "bg-emerald-500 text-[#0E1013] shadow-xs"
                : "text-[#9AA3B2] hover:text-[#F2EBE1]"
            }`}
          >
            <Zap className="h-3.5 w-3.5" />
            <span>Render Tự động (API)</span>
          </button>
        </div>

        {props.executionMode === "pro_bridge" ? (
          <ProBridgePanel
            promptText={props.builtPromptText}
            onPromptTextChange={props.onOverridePromptText}
            imageOrderGuide={props.imageOrderGuide}
            hasSourceImage={props.hasSourceImage}
            referenceImages={props.referenceImages}
            projectName={props.projectName}
            roomLabel={props.roomLabel}
            versionNumber={props.versionNumber}
            onGetAnnotatedSource={props.onGetAnnotatedSource}
            onPickSourceImage={props.onPickSourceImage}
            onPickProResultImage={props.onPickProResultImage}
            onNotify={props.onNotify}
          />
        ) : (
          <div className="space-y-2.5">
            {/* Prerequisite 1-click helpers */}
            {!props.hasSourceImage && (
              <button
                type="button"
                onClick={props.onPickSourceImage}
                className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-emerald-500/60 bg-emerald-500/10 py-1.5 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/20"
              >
                <Upload className="h-3.5 w-3.5 text-emerald-400" />
                <span>Chưa có ảnh gốc — Bấm nạp ảnh ngay (hoặc Ctrl+V)</span>
              </button>
            )}

            {props.hasSourceImage && !props.hasApiKey && (
              <button
                type="button"
                onClick={props.onOpenApiKeyModal}
                className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-amber-500/50 bg-amber-500/10 py-1.5 text-[11px] font-medium text-amber-200 hover:bg-amber-500/20"
              >
                <KeyRound className="h-3.5 w-3.5 text-amber-400" />
                <span>Chưa cài Gemini API Key — Bấm để nhập Key</span>
              </button>
            )}

            {props.fallbackBannerError && (
              <div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-2.5 text-[11px] text-amber-200">
                <div className="flex items-start gap-1.5">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                  <div className="flex-1">
                    <div>{props.fallbackBannerError}</div>
                    <button
                      type="button"
                      onClick={props.onSwitchToProBridge}
                      className="mt-1.5 rounded bg-[#C5A059] px-2.5 py-1 text-[11px] font-semibold text-[#0E1013]"
                    >
                      Chuyển ngay sang 0đ Pro Bridge (giữ nguyên toàn bộ thiết lập)
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Model selector */}
            <div className="flex items-center gap-2">
              <select
                id="auto-api-model-select"
                name="autoApiModelId"
                aria-label="Chọn Model AI"
                value={
                  props.activeModelId === DEFAULT_IMAGE_MODEL ||
                  props.activeModelId === PRO_IMAGE_MODEL
                    ? props.activeModelId
                    : "custom"
                }
                onChange={(e) => {
                  if (e.target.value !== "custom") props.onChangeModelId(e.target.value);
                }}
                className="flex-1 rounded-md border border-[#262D38] bg-[#0E1013] px-2 py-1.5 text-[11px] text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              >
                <option value={DEFAULT_IMAGE_MODEL}>Nano Banana 3 (Nhanh / 1K–8K)</option>
                <option value={PRO_IMAGE_MODEL}>Nano Banana Pro (Suy luận sâu)</option>
                {props.activeModelId !== DEFAULT_IMAGE_MODEL &&
                  props.activeModelId !== PRO_IMAGE_MODEL && (
                    <option value="custom">Custom: {props.activeModelId}</option>
                  )}
              </select>

              <select
                id="auto-api-count-select"
                name="autoApiCount"
                aria-label="Số lượng phương án"
                value={props.count}
                onChange={(e) => props.onChangeCount(Number(e.target.value))}
                className="w-24 rounded-md border border-[#262D38] bg-[#0E1013] px-2 py-1.5 text-[11px] text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              >
                {[1, 2, 3, 4].map((n) => (
                  <option key={n} value={n}>
                    {n} ảnh
                  </option>
                ))}
              </select>
            </div>

            {/* Resolution + Thinking Level */}
            <div className="grid grid-cols-2 gap-2">
              <div className="flex rounded-md border border-[#262D38] bg-[#0E1013] p-0.5">
                {(["1K", "2K", "4K", "8K"] as Resolution[]).map((res) => (
                  <button
                    key={res}
                    type="button"
                    onClick={() => props.onChangeResolution(res)}
                    className={`flex-1 rounded py-1 text-[10px] font-semibold ${
                      props.resolution === res
                        ? "bg-emerald-500 text-[#0E1013]"
                        : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                    }`}
                  >
                    {res}
                  </button>
                ))}
              </div>

              <select
                id="auto-api-thinking-select"
                name="autoApiThinkingLevel"
                aria-label="Thinking Level"
                value={props.thinkingLevel}
                onChange={(e) =>
                  props.onChangeThinkingLevel(e.target.value as ThinkingLevel)
                }
                className="rounded-md border border-[#262D38] bg-[#0E1013] px-2 py-1 text-[11px] text-[#F2EBE1] outline-none"
              >
                <option value="minimal">Thinking: Nhanh</option>
                <option value="medium">Thinking: Cân bằng</option>
                <option value="high">Thinking: Sâu</option>
              </select>
            </div>

            {/* Cost Estimator Box */}
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 px-3 py-2 text-[11px]">
              <div className="flex items-center justify-between">
                <span className="text-[#9AA3B2]">
                  Ước tính ({props.count} × {costEstimate.effectiveResolution}):
                </span>
                <span className="font-semibold text-emerald-400">
                  {formatUsd(costEstimate.totalUsd)} ≈ {formatVnd(costEstimate.totalVnd)}
                </span>
              </div>
              {costEstimate.warning && (
                <div className="mt-1 text-[10px] text-amber-300">{costEstimate.warning}</div>
              )}
            </div>

            {/* Render / Cancel Action */}
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!props.hasSourceImage || props.isRendering}
                onClick={props.onTriggerRender}
                className="flex flex-1 items-center justify-center gap-2 rounded-lg bg-emerald-500 py-2.5 text-xs font-bold text-[#0E1013] hover:bg-emerald-400 disabled:opacity-40"
              >
                {props.isRendering ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>Đang Render {props.count} phương án...</span>
                  </>
                ) : (
                  <>
                    <Zap className="h-4 w-4" />
                    <span>Render AI ngay</span>
                  </>
                )}
              </button>

              {props.isRendering && (
                <button
                  type="button"
                  onClick={props.onCancelRender}
                  title="Hủy ngang"
                  className="flex items-center gap-1 rounded-lg border border-red-500/50 bg-red-500/15 px-3 py-2.5 text-xs font-semibold text-red-300 hover:bg-red-500/25"
                >
                  <Square className="h-3.5 w-3.5" />
                  <span>Hủy</span>
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

// Re-export icon reference to keep tree-shaking happy
export { Wand2 };
