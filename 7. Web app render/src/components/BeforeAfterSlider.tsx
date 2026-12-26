"use client";

import React, { useState } from "react";
import { Download, Columns2 } from "lucide-react";
import {
  buildExportFilename,
  composeBeforeAfterImage,
  triggerDataUrlDownload,
} from "@/lib/imageExport";

interface BeforeAfterSliderProps {
  rootBeforeUrl: string;
  previousBeforeUrl?: string;
  afterUrl: string;
  projectName: string;
  roomLabel: string;
  versionNumber: number;
}

export function BeforeAfterSlider({
  rootBeforeUrl,
  previousBeforeUrl,
  afterUrl,
  projectName,
  roomLabel,
  versionNumber,
}: BeforeAfterSliderProps) {
  const [position, setPosition] = useState(50);
  const [compareBaseline, setCompareBaseline] = useState<"root" | "previous">("root");
  const [exportingPair, setExportingPair] = useState(false);

  const hasPreviousStep = Boolean(
    previousBeforeUrl && previousBeforeUrl !== rootBeforeUrl
  );
  const activeBeforeUrl =
    compareBaseline === "previous" && hasPreviousStep && previousBeforeUrl
      ? previousBeforeUrl
      : rootBeforeUrl;

  const beforeLabel =
    compareBaseline === "previous" && hasPreviousStep
      ? `Bước trước (v${Math.max(0, versionNumber - 1)})`
      : "Ảnh gốc (v0)";

  const handleExportZaloPair = async () => {
    setExportingPair(true);
    try {
      const composed = await composeBeforeAfterImage(activeBeforeUrl, afterUrl, {
        beforeLabel: `TRƯỚC — ${beforeLabel}`,
        afterLabel: `SAU — Phương án v${versionNumber}`,
        projectTitle: `${projectName} (${roomLabel})`,
      });
      const filename = buildExportFilename(
        projectName,
        roomLabel,
        versionNumber,
        "BeforeAfter_Zalo"
      );
      triggerDataUrlDownload(composed, filename);
    } finally {
      setExportingPair(false);
    }
  };

  return (
    <div className="flex flex-1 flex-col overflow-hidden rounded-xl border border-[#262D38] bg-[#0B0D10]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#262D38] bg-[#151920] px-3 py-2">
        <div className="flex items-center gap-2 text-xs">
          <span className="font-medium text-[#F2EBE1]">So sánh Before / After</span>
          {hasPreviousStep && (
            <div className="flex rounded-md border border-[#262D38] bg-[#0E1013] p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setCompareBaseline("root")}
                className={`rounded px-2 py-0.5 ${
                  compareBaseline === "root"
                    ? "bg-[#C5A059] font-medium text-[#0E1013]"
                    : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                }`}
              >
                So với gốc (v0)
              </button>
              <button
                type="button"
                onClick={() => setCompareBaseline("previous")}
                className={`rounded px-2 py-0.5 ${
                  compareBaseline === "previous"
                    ? "bg-[#C5A059] font-medium text-[#0E1013]"
                    : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                }`}
              >
                So với bước liền trước
              </button>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={exportingPair}
            onClick={handleExportZaloPair}
            className="flex items-center gap-1.5 rounded-md bg-[#C5A059] px-3 py-1.5 text-[11px] font-semibold text-[#0E1013] hover:bg-[#D6B46E] disabled:opacity-50"
          >
            <Columns2 className="h-3.5 w-3.5" />
            <span>{exportingPair ? "Đang ghép..." : "Xuất ảnh ghép Before/After (Zalo)"}</span>
          </button>
          <button
            type="button"
            onClick={() =>
              triggerDataUrlDownload(
                afterUrl,
                buildExportFilename(projectName, roomLabel, versionNumber)
              )
            }
            className="flex items-center gap-1 rounded-md border border-[#262D38] bg-[#1C222B] px-2.5 py-1.5 text-[11px] text-[#F2EBE1] hover:border-[#C5A059]"
          >
            <Download className="h-3.5 w-3.5" />
            <span>Tải PNG</span>
          </button>
        </div>
      </div>

      <div className="relative flex flex-1 items-center justify-center overflow-hidden p-4 select-none">
        <div className="relative inline-block max-h-[60vh] max-w-full overflow-hidden rounded-lg shadow-2xl">
          {/* After image (bottom full layer) */}
          <img
            src={afterUrl}
            alt="Phương án sau render"
            className="block max-h-[60vh] w-auto object-contain"
          />

          {/* Before image (clipped left layer) */}
          <div
            style={{ clipPath: `inset(0 ${100 - position}% 0 0)` }}
            className="absolute inset-0"
          >
            <img
              src={activeBeforeUrl}
              alt="Ảnh trước render"
              className="h-full w-full object-contain"
            />
          </div>

          {/* Divider line */}
          <div
            style={{ left: `${position}%` }}
            className="pointer-events-none absolute inset-y-0 w-0.5 bg-[#C5A059] shadow-[0_0_10px_rgba(197,160,89,0.8)]"
          >
            <div className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[#C5A059] bg-[#0E1013] px-1.5 py-1 text-[10px] font-bold text-[#C5A059]">
              ↔
            </div>
          </div>

          {/* Badges */}
          <div className="pointer-events-none absolute left-3 top-3 rounded bg-black/70 px-2 py-1 text-[11px] font-medium text-[#F2EBE1]">
            {beforeLabel}
          </div>
          <div className="pointer-events-none absolute right-3 top-3 rounded bg-[#C5A059]/90 px-2 py-1 text-[11px] font-semibold text-[#0E1013]">
            Phương án v{versionNumber}
          </div>

          {/* Invisible range overlay for silky mouse + touch dragging */}
          <input
            aria-label="Thanh kéo so sánh Before/After"
            type="range"
            min={0}
            max={100}
            value={position}
            onChange={(e) => setPosition(Number(e.target.value))}
            className="absolute inset-0 h-full w-full cursor-ew-resize opacity-0"
          />
        </div>
      </div>
    </div>
  );
}
