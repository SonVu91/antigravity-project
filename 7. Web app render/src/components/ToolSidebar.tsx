"use client";

import React from "react";
import {
  Brush,
  Camera,
  LayoutGrid,
  Palette,
  Sun,
  Wand2,
} from "lucide-react";
import { TOOL_MODE_OPTIONS } from "@/lib/presets";
import type { ToolMode } from "@/lib/types";

interface ToolSidebarProps {
  activeTool: ToolMode;
  onSelectTool: (tool: ToolMode) => void;
}

const TOOL_ICONS: Record<ToolMode, React.ComponentType<{ className?: string }>> = {
  render_ai: Wand2,
  inpaint_annotate: Brush,
  material_swap: Palette,
  relighting: Sun,
  multi_angle: Camera,
  floorplan_2d: LayoutGrid,
};

const TOOL_SUBTITLES: Record<ToolMode, string> = {
  render_ai: "Lên phối cảnh từ ảnh gốc",
  inpaint_annotate: "Tô Mask / Mũi tên sửa cục bộ",
  material_swap: "Ốp mẫu gỗ, đá, inox PVD",
  relighting: "Giờ nắng & chấm điểm đèn",
  multi_angle: "Khóa vật liệu nhiều góc",
  floorplan_2d: "Đổ màu 2D / 3D cắt nóc",
};

export function ToolSidebar({ activeTool, onSelectTool }: ToolSidebarProps) {
  return (
    <aside className="flex w-16 lg:w-52 shrink-0 flex-col border-r border-[#262D38] bg-[#12161C] py-3">
      <div className="mb-2 px-3 text-[10px] font-semibold uppercase tracking-wider text-[#9AA3B2] hidden lg:block">
        6 Công cụ Studio
      </div>
      <nav className="flex flex-col gap-1 px-2">
        {TOOL_MODE_OPTIONS.map((tool) => {
          const Icon = TOOL_ICONS[tool.id];
          const isActive = activeTool === tool.id;
          return (
            <button
              key={tool.id}
              type="button"
              onClick={() => onSelectTool(tool.id)}
              title={`${tool.label} — ${tool.description}`}
              className={`group flex items-center gap-2.5 rounded-lg px-2.5 py-2.5 text-left transition ${
                isActive
                  ? "bg-[#C5A059]/15 text-[#F2EBE1] border border-[#C5A059]/40"
                  : "border border-transparent text-[#9AA3B2] hover:bg-[#1C222B] hover:text-[#F2EBE1]"
              }`}
            >
              <Icon
                className={`h-4 w-4 shrink-0 ${
                  isActive ? "text-[#C5A059]" : "text-[#9AA3B2] group-hover:text-[#F2EBE1]"
                }`}
              />
              <div className="hidden lg:block min-w-0">
                <div className="truncate text-xs font-medium">{tool.shortLabel}</div>
                <div className="truncate text-[10px] text-[#7F8A9C]">
                  {TOOL_SUBTITLES[tool.id]}
                </div>
              </div>
            </button>
          );
        })}
      </nav>

      <div className="mt-auto hidden lg:block px-3 pt-4">
        <div className="rounded-lg border border-[#262D38] bg-[#0E1013] p-2.5 text-[11px] leading-relaxed text-[#9AA3B2]">
          <div className="mb-1 font-medium text-[#C5A059]">Phím tắt nhanh</div>
          <div>• <kbd className="rounded bg-[#1C222B] px-1 text-[#F2EBE1]">Ctrl+V</kbd> Dán ảnh</div>
          <div>• <kbd className="rounded bg-[#1C222B] px-1 text-[#F2EBE1]">Ctrl+Z</kbd> Hoàn tác nét</div>
          <div>• <kbd className="rounded bg-[#1C222B] px-1 text-[#F2EBE1]">Space</kbd> + Kéo để Pan</div>
          <div>• Cuộn chuột để Zoom</div>
        </div>
      </div>
    </aside>
  );
}
