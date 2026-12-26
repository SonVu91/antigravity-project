"use client";

import React, { useState } from "react";
import { Check, ClipboardCopy, Copy, Download, ExternalLink, Image as ImageIcon } from "lucide-react";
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
  onNotify,
}: ProBridgePanelProps) {
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [busyIdx, setBusyIdx] = useState<number | null>(null);

  const handleCopyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(promptText);
      setCopiedPrompt(true);
      onNotify("Đã copy Prompt chuẩn kiến trúc vào Clipboard!");
      setTimeout(() => setCopiedPrompt(false), 1800);
    } catch {
      onNotify("Không thể truy cập Clipboard — anh hãy bôi đen Prompt và bấm Ctrl+C.");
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
    <div className="space-y-2.5">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-semibold text-[#C5A059]">
          0đ Pro Bridge — Dán thẳng sang Gemini Pro / Flow
        </span>
        <div className="flex items-center gap-1.5">
          <a
            href="https://gemini.google.com/app"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-0.5 text-[10px] text-[#F2EBE1] hover:border-[#C5A059]"
          >
            <span>Gemini Pro</span>
            <ExternalLink className="h-2.5 w-2.5" />
          </a>
          <a
            href="https://labs.google/fx/tools/flow"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-0.5 text-[10px] text-[#F2EBE1] hover:border-[#C5A059]"
          >
            <span>Google Flow</span>
            <ExternalLink className="h-2.5 w-2.5" />
          </a>
        </div>
      </div>

      <textarea
        id="pro-bridge-prompt-preview"
        name="proBridgePrompt"
        aria-label="Prompt kiến trúc chuẩn"
        rows={4}
        value={promptText}
        onChange={(e) => onPromptTextChange(e.target.value)}
        className="w-full resize-none rounded-lg border border-[#262D38] bg-[#0E1013] p-2 text-[11px] leading-relaxed text-[#F2EBE1] outline-none focus:border-[#C5A059]"
        placeholder="Prompt kiến trúc chuẩn sẽ tự sinh tại đây..."
      />

      {/* Numbered image checklist matching the Prompt */}
      {hasSourceImage && (
        <div className="space-y-1 rounded-lg border border-[#262D38] bg-[#0E1013] p-2">
          <div className="text-[10px] font-medium text-[#9AA3B2]">
            Thứ tự dán ảnh khớp Prompt ({imageOrderGuide.length} ảnh):
          </div>
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className="truncate text-[#F2EBE1]">{imageOrderGuide[0]}</span>
            <div className="flex shrink-0 items-center gap-1">
              <button
                type="button"
                disabled={busyIdx === 0}
                onClick={() => handleCopyPrimaryImage(false)}
                className="flex items-center gap-1 rounded bg-[#1C222B] px-2 py-1 text-[10px] font-medium text-[#C5A059] hover:bg-[#C5A059] hover:text-[#0E1013]"
              >
                <ImageIcon className="h-3 w-3" />
                <span>Copy Ảnh 1</span>
              </button>
              <button
                type="button"
                disabled={busyIdx === 0}
                onClick={() => handleCopyPrimaryImage(true)}
                title="Tải PNG ảnh đã đánh dấu"
                className="rounded bg-[#1C222B] p-1 text-[#9AA3B2] hover:text-[#F2EBE1]"
              >
                <Download className="h-3 w-3" />
              </button>
            </div>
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
                className="flex shrink-0 items-center gap-1 rounded bg-[#1C222B] px-2 py-1 text-[10px] text-[#F2EBE1] hover:border-[#C5A059]"
              >
                <ClipboardCopy className="h-3 w-3" />
                <span>Copy Ảnh {idx + 2}</span>
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={handleCopyPrompt}
          className="flex items-center justify-center gap-1.5 rounded-lg bg-[#C5A059] py-2 text-xs font-semibold text-[#0E1013] hover:bg-[#D6B46E]"
        >
          {copiedPrompt ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          <span>{copiedPrompt ? "Đã Copy Prompt" : "1. Copy Prompt"}</span>
        </button>

        <button
          type="button"
          disabled={!hasSourceImage || busyIdx === 0}
          onClick={() => handleCopyPrimaryImage(false)}
          className="flex items-center justify-center gap-1.5 rounded-lg border border-[#C5A059]/60 bg-[#1C222B] py-2 text-xs font-semibold text-[#F2EBE1] hover:bg-[#C5A059]/20 disabled:opacity-40"
        >
          <ImageIcon className="h-3.5 w-3.5 text-[#C5A059]" />
          <span>2. Copy Ảnh Đánh Dấu</span>
        </button>
      </div>
    </div>
  );
}
