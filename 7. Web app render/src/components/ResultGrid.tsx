"use client";

import React from "react";
import {
  ArrowRightCircle,
  Brush,
  Camera,
  Download,
  SlidersHorizontal,
  Sun,
} from "lucide-react";
import { buildExportFilename, triggerDataUrlDownload } from "@/lib/imageExport";

interface ResultGridProps {
  images: string[];
  selectedIndex: number;
  projectName: string;
  roomLabel: string;
  versionNumber: number;
  onSelectForCompare: (index: number) => void;
  onContinueEditing: (imageUrl: string) => void;
  onSetMasterReference: (imageUrl: string) => void;
  onSendToTool: (imageUrl: string, tool: "inpaint_annotate" | "relighting") => void;
}

export function ResultGrid({
  images,
  selectedIndex,
  projectName,
  roomLabel,
  versionNumber,
  onSelectForCompare,
  onContinueEditing,
  onSetMasterReference,
  onSendToTool,
}: ResultGridProps) {
  if (images.length === 0) return null;

  return (
    <div className="grid flex-1 grid-cols-1 gap-3 overflow-y-auto p-1 sm:grid-cols-2">
      {images.map((url, idx) => {
        const isSelected = idx === selectedIndex;
        return (
          <div
            key={`${idx}_${url.slice(-24)}`}
            className={`flex flex-col overflow-hidden rounded-xl border bg-[#151920] transition ${
              isSelected ? "border-[#C5A059]" : "border-[#262D38]"
            }`}
          >
            <div className="relative aspect-video w-full overflow-hidden bg-[#0B0D10]">
              <img
                src={url}
                alt={`Phương án ${idx + 1}`}
                className="h-full w-full object-contain"
              />
              <span className="absolute left-2.5 top-2.5 rounded bg-black/75 px-2 py-0.5 text-[11px] font-semibold text-[#C5A059]">
                Phương án #{idx + 1}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 p-2.5">
              <button
                type="button"
                onClick={() => onSelectForCompare(idx)}
                className="flex items-center gap-1 rounded bg-[#C5A059] px-2.5 py-1.5 text-[11px] font-semibold text-[#0E1013] hover:bg-[#D6B46E]"
              >
                <SlidersHorizontal className="h-3 w-3" />
                <span>So sánh Before/After</span>
              </button>

              <button
                type="button"
                onClick={() => onContinueEditing(url)}
                title="Đẩy ảnh này làm đầu vào bước tiếp theo (Version Chain)"
                className="flex items-center gap-1 rounded border border-[#C5A059]/40 bg-[#C5A059]/10 px-2.5 py-1.5 text-[11px] font-medium text-[#F2EBE1] hover:bg-[#C5A059]/25"
              >
                <ArrowRightCircle className="h-3 w-3 text-[#C5A059]" />
                <span>Tiếp tục sửa</span>
              </button>

              <button
                type="button"
                onClick={() => onSetMasterReference(url)}
                title="Đặt làm Master Reference cho Đồng Bộ Nhiều Góc"
                className="flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-1.5 text-[11px] text-[#9AA3B2] hover:text-[#F2EBE1]"
              >
                <Camera className="h-3 w-3" />
                <span>Chuẩn đồng bộ</span>
              </button>

              <button
                type="button"
                onClick={() => onSendToTool(url, "inpaint_annotate")}
                className="flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-1.5 text-[11px] text-[#9AA3B2] hover:text-[#F2EBE1]"
              >
                <Brush className="h-3 w-3" />
                <span>Sửa vùng</span>
              </button>

              <button
                type="button"
                onClick={() => onSendToTool(url, "relighting")}
                className="flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-1.5 text-[11px] text-[#9AA3B2] hover:text-[#F2EBE1]"
              >
                <Sun className="h-3 w-3" />
                <span>Ánh sáng</span>
              </button>

              <button
                type="button"
                onClick={() =>
                  triggerDataUrlDownload(
                    url,
                    buildExportFilename(projectName, roomLabel, versionNumber, `PA${idx + 1}`)
                  )
                }
                className="ml-auto flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-1.5 text-[11px] text-[#F2EBE1] hover:border-[#C5A059]"
              >
                <Download className="h-3 w-3" />
                <span>PNG</span>
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}
