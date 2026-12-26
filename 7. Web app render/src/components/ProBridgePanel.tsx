"use client";

import React, { useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronUp,
  ClipboardCopy,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  Upload,
} from "lucide-react";
import {
  buildExportFilename,
  copyImageToClipboardOrDownload,
  triggerDataUrlDownload,
} from "@/lib/imageExport";
import type { ReferenceImageItem } from "@/lib/types";

interface ProBridgePanelProps {
  promptText: string;
  onPromptTextChange: (next: string) => void;
  imageOrderGuide: string[];
  hasSourceImage: boolean;
  referenceImages: ReferenceImageItem[];
  projectName: string;
  roomLabel: string;
  versionNumber: number;
  onGetAnnotatedSource: () => Promise<string | null>;
  onPickSourceImage: () => void;
  onPickProResultImage: () => void;
  onNotify: (msg: string) => void;
}

export function ProBridgePanel({
  promptText,
  onPromptTextChange,
  imageOrderGuide,
  hasSourceImage,
  referenceImages,
  projectName,
  roomLabel,
  versionNumber,
  onGetAnnotatedSource,
  onPickSourceImage,
  onPickProResultImage,
  onNotify,
}: ProBridgePanelProps) {
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [busyIdx, setBusyIdx] = useState<number | null>(null);
  const [showPrompt, setShowPrompt] = useState(false);

  const handleCopyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(promptText);
      setCopiedPrompt(true);
      onNotify("Đã copy Prompt chuẩn kiến trúc! Tiếp theo bấm '2. Copy Ảnh' rồi dán sang Gemini Pro.");
      setTimeout(() => setCopiedPrompt(false), 1800);
    } catch {
      onNotify("Không thể truy cập Clipboard — anh hãy bấm 'Xem / Sửa Prompt' rồi Ctrl+C.");
    }
  };

  const handleCopyPrimaryImage = async (forceDownload: boolean) => {
    setBusyIdx(0);
    try {
      const dataUrl = await onGetAnnotatedSource();
      if (!dataUrl) {
        onNotify("Chưa có ảnh đầu vào trên Canvas.");
        return;
      }
      const filename = buildExportFilename(projectName, roomLabel, versionNumber, "Input_Marked");
      if (forceDownload) {
        triggerDataUrlDownload(dataUrl, filename);
        onNotify(`Đã tải ảnh đầu vào: ${filename}`);
      } else {
        const res = await copyImageToClipboardOrDownload(dataUrl, filename);
        onNotify(res.message);
      }
    } finally {
      setBusyIdx(null);
    }
  };

  const handleCopyRefImage = async (ref: ReferenceImageItem, idx: number) => {
    setBusyIdx(idx + 1);
    try {
      const filename = buildExportFilename(
        projectName,
        roomLabel,
        versionNumber,
        `Ref_${idx + 2}`
      );
      const res = await copyImageToClipboardOrDownload(ref.dataUrl, filename);
      onNotify(`Ảnh ${idx + 2}: ${res.message}`);
    } finally {
      setBusyIdx(null);
    }
  };

  return (
    <div className="space-y-2">
      {/* Compact explanation + Quick Open links */}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] leading-tight text-[#9AA3B2]">
          Xuất Prompt + Ảnh đánh dấu dán sang web (0đ):
        </span>
        <div className="flex shrink-0 items-center gap-1">
          <a
            href="https://gemini.google.com/app"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-0.5 text-[10px] font-medium text-[#F2EBE1] hover:border-[#C5A059]"
          >
            <span>Gemini Pro</span>
            <ExternalLink className="h-2.5 w-2.5 text-[#C5A059]" />
          </a>
          <a
            href="https://labs.google/fx/tools/flow"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-0.5 text-[10px] font-medium text-[#F2EBE1] hover:border-[#C5A059]"
          >
            <span>Google Flow</span>
            <ExternalLink className="h-2.5 w-2.5 text-[#C5A059]" />
          </a>
        </div>
      </div>

      {/* Collapsible Prompt Preview (keeps Inspector spacious on laptops) */}
      <div className="rounded-lg border border-[#262D38] bg-[#0E1013]">
        <button
          type="button"
          onClick={() => setShowPrompt((v) => !v)}
          className="flex w-full items-center justify-between px-2.5 py-1.5 text-[11px] text-[#9AA3B2] hover:text-[#F2EBE1]"
        >
          <span className="flex items-center gap-1.5">
            <FileText className="h-3.5 w-3.5 text-[#C5A059]" />
            <span>Xem / Sửa Prompt chuẩn ({promptText.length} ký tự)</span>
          </span>
          {showPrompt ? (
            <ChevronDown className="h-3.5 w-3.5" />
          ) : (
            <ChevronUp className="h-3.5 w-3.5" />
          )}
        </button>

        {showPrompt && (
          <div className="border-t border-[#262D38] p-2">
            <textarea
              id="pro-bridge-prompt-preview"
              name="proBridgePrompt"
              aria-label="Prompt kiến trúc chuẩn"
              rows={4}
              value={promptText}
              onChange={(e) => onPromptTextChange(e.target.value)}
              className="w-full resize-none rounded border border-[#262D38] bg-[#151920] p-2 text-[11px] leading-relaxed text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              placeholder="Prompt kiến trúc chuẩn sẽ tự sinh tại đây..."
            />
          </div>
        )}
      </div>

      {/* Missing Source Image 1-Click Helper */}
      {!hasSourceImage && (
        <button
          type="button"
          onClick={onPickSourceImage}
          className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-[#C5A059]/70 bg-[#C5A059]/10 py-2 text-[11px] font-semibold text-[#F2EBE1] hover:bg-[#C5A059]/20"
        >
          <Upload className="h-3.5 w-3.5 text-[#C5A059]" />
          <span>Chưa có ảnh gốc — Bấm nạp ảnh ngay (hoặc Ctrl+V)</span>
        </button>
      )}

      {/* Extra Reference Images Quick Copy (when 2+ images attached) */}
      {hasSourceImage && referenceImages.length > 0 && (
        <div className="space-y-1 rounded-lg border border-[#262D38] bg-[#0E1013] p-2">
          <div className="text-[10px] font-medium text-[#9AA3B2]">
            Ảnh tham chiếu dán kèm ({referenceImages.length} ảnh):
          </div>
          {referenceImages.slice(0, 3).map((ref, idx) => (
            <div
              key={ref.id}
              className="flex items-center justify-between gap-2 text-[11px]"
            >
              <span className="truncate text-[#9AA3B2]">
                {imageOrderGuide[idx + 1] || `Ảnh ${idx + 2}: Tham chiếu`}
              </span>
              <button
                type="button"
                disabled={busyIdx === idx + 1}
                onClick={() => handleCopyRefImage(ref, idx)}
                className="flex shrink-0 items-center gap-1 rounded bg-[#1C222B] px-2 py-0.5 text-[10px] text-[#F2EBE1] hover:border-[#C5A059]"
              >
                <ClipboardCopy className="h-3 w-3 text-[#C5A059]" />
                <span>Copy Ảnh {idx + 2}</span>
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Step 1 & Step 2 Action Row */}
      <div className="grid grid-cols-2 gap-1.5">
        <button
          type="button"
          onClick={handleCopyPrompt}
          className="flex items-center justify-center gap-1.5 rounded-lg bg-[#C5A059] py-2 text-xs font-semibold text-[#0E1013] hover:bg-[#D6B46E]"
        >
          {copiedPrompt ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          <span>{copiedPrompt ? "Đã Copy Prompt" : "1. Copy Prompt"}</span>
        </button>

        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={!hasSourceImage || busyIdx === 0}
            onClick={() => handleCopyPrimaryImage(false)}
            className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#C5A059]/60 bg-[#1C222B] py-2 text-xs font-semibold text-[#F2EBE1] hover:bg-[#C5A059]/20 disabled:opacity-40"
          >
            <ImageIcon className="h-3.5 w-3.5 text-[#C5A059]" />
            <span>2. Copy Ảnh</span>
          </button>
          <button
            type="button"
            disabled={!hasSourceImage || busyIdx === 0}
            onClick={() => handleCopyPrimaryImage(true)}
            title="Tải file PNG ảnh đã đánh dấu (dự phòng khi không copy được)"
            className="flex h-full items-center justify-center rounded-lg border border-[#262D38] bg-[#1C222B] px-2 text-[#9AA3B2] hover:border-[#C5A059]/60 hover:text-[#F2EBE1] disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Step 3 Action Row: Receive result back into App */}
      <button
        type="button"
        disabled={!hasSourceImage}
        onClick={onPickProResultImage}
        className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 py-1.5 text-[11px] font-medium text-emerald-200 hover:bg-emerald-500/20 disabled:opacity-40"
      >
        <Upload className="h-3.5 w-3.5 text-emerald-400" />
        <span>3. Nhận ảnh từ Gemini Pro (hoặc Ctrl+V)</span>
      </button>
    </div>
  );
}
