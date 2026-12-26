"use client";

import React from "react";
import { CheckCircle2, ChevronRight, HelpCircle } from "lucide-react";
import type { ExecutionMode, ToolMode } from "@/lib/types";

interface WorkflowGuideBarProps {
  toolMode: ToolMode;
  executionMode: ExecutionMode;
  hasSourceImage: boolean;
  hasCanvasMarking: boolean;
  hasLightPins: boolean;
  hasReferences: boolean;
  hasMasterReference: boolean;
  hasResults: boolean;
  onOpenQuickGuide: () => void;
}

interface StepItem {
  label: string;
  done: boolean;
}

function buildSteps(props: WorkflowGuideBarProps): StepItem[] {
  const isPro = props.executionMode === "pro_bridge";
  const renderStepLabel = isPro
    ? "Copy Prompt & Ảnh → Gemini Pro"
    : "Bấm Render AI ngay";
  const resultStepLabel = isPro
    ? "Ctrl+V nhận ảnh & Before/After"
    : "Kéo Before/After & Xuất Zalo";

  switch (props.toolMode) {
    case "inpaint_annotate":
      return [
        { label: "Nạp ảnh gốc", done: props.hasSourceImage },
        { label: "Tô Mask / Kéo Mũi tên + Ghi chú", done: props.hasCanvasMarking },
        { label: renderStepLabel, done: props.hasResults },
        { label: resultStepLabel, done: props.hasResults },
      ];
    case "material_swap":
      return [
        { label: "Nạp ảnh gốc", done: props.hasSourceImage },
        { label: "Tô vùng cần đổi", done: props.hasCanvasMarking },
        { label: "Gắn ảnh mẫu (Tab Vật liệu)", done: props.hasReferences },
        { label: renderStepLabel, done: props.hasResults },
      ];
    case "relighting":
      return [
        { label: "Nạp ảnh gốc", done: props.hasSourceImage },
        { label: "Chỉnh giờ nắng & Chấm điểm đèn", done: props.hasLightPins },
        { label: renderStepLabel, done: props.hasResults },
        { label: resultStepLabel, done: props.hasResults },
      ];
    case "multi_angle":
      return [
        { label: "Nạp ảnh góc mới", done: props.hasSourceImage },
        { label: "Ghim Ảnh Master (Tab Vật liệu)", done: props.hasMasterReference },
        { label: renderStepLabel, done: props.hasResults },
        { label: resultStepLabel, done: props.hasResults },
      ];
    case "floorplan_2d":
      return [
        { label: "Nạp mặt bằng AutoCAD 2D", done: props.hasSourceImage },
        { label: "Chọn Đổ màu 2D / 3D cắt nóc", done: props.hasSourceImage },
        { label: renderStepLabel, done: props.hasResults },
        { label: resultStepLabel, done: props.hasResults },
      ];
    case "render_ai":
    default:
      return [
        { label: "Nạp ảnh (Kéo thả / Ctrl+V)", done: props.hasSourceImage },
        { label: "Chọn nguồn & phong cách (Cột phải)", done: props.hasSourceImage },
        { label: renderStepLabel, done: props.hasResults },
        { label: resultStepLabel, done: props.hasResults },
      ];
  }
}

export function WorkflowGuideBar(props: WorkflowGuideBarProps) {
  const steps = buildSteps(props);
  const currentIdx = steps.findIndex((s) => !s.done);

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#262D38] bg-[#151920] px-3 py-1.5 text-[11px]">
      <div className="flex flex-wrap items-center gap-1.5">
        {steps.map((step, idx) => {
          const isCurrent = idx === currentIdx;
          return (
            <React.Fragment key={step.label}>
              <div
                className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 transition ${
                  step.done
                    ? "text-emerald-300"
                    : isCurrent
                      ? "bg-[#C5A059]/15 font-semibold text-[#F2EBE1] ring-1 ring-[#C5A059]/50"
                      : "text-[#7F8A9C]"
                }`}
              >
                {step.done ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                ) : (
                  <span
                    className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${
                      isCurrent
                        ? "bg-[#C5A059] text-[#0E1013]"
                        : "bg-[#262D38] text-[#9AA3B2]"
                    }`}
                  >
                    {idx + 1}
                  </span>
                )}
                <span>{step.label}</span>
              </div>
              {idx < steps.length - 1 && (
                <ChevronRight className="h-3 w-3 shrink-0 text-[#3B4454]" />
              )}
            </React.Fragment>
          );
        })}
      </div>

      <button
        type="button"
        onClick={props.onOpenQuickGuide}
        className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium text-[#C5A059] hover:bg-[#C5A059]/15"
      >
        <HelpCircle className="h-3 w-3" />
        <span>Hướng dẫn</span>
      </button>
    </div>
  );
}
