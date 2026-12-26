"use client";

import React from "react";
import { HelpCircle, Keyboard, Layers, Sparkles, X, Zap } from "lucide-react";
import { TOOL_MODE_OPTIONS } from "@/lib/presets";

interface QuickGuideModalProps {
  open: boolean;
  onClose: () => void;
}

export function QuickGuideModal({ open, onClose }: QuickGuideModalProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-[#262D38] bg-[#151920] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#262D38] bg-[#12161C] px-5 py-3.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#F2EBE1]">
            <HelpCircle className="h-4 w-4 text-[#C5A059]" />
            <span>Hướng dẫn nhanh — AI Interior Studio</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hướng dẫn"
            className="rounded p-1 text-[#9AA3B2] hover:bg-[#1C222B] hover:text-[#F2EBE1]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 space-y-5 overflow-y-auto p-5 text-xs text-[#D6DCE6]">
          {/* Section 1: 2 Modes explained clearly */}
          <section className="space-y-2.5">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#C5A059]">
              <Sparkles className="h-3.5 w-3.5" />
              <span>1. Hai chế độ Render (chọn ngay ở đáy cột phải)</span>
            </h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-[#C5A059]/40 bg-[#C5A059]/8 p-3 space-y-1.5">
                <div className="flex items-center gap-1.5 font-semibold text-[#F2EBE1]">
                  <Sparkles className="h-3.5 w-3.5 text-[#C5A059]" />
                  <span>Render 0đ (Gemini Pro / Flow) — Mặc định</span>
                </div>
                <p className="leading-relaxed text-[11px] text-[#C5CCD8]">
                  App <strong className="text-[#F2EBE1]">không tự vẽ ảnh</strong> mà đóng vai trò
                  trạm Studio: anh đánh dấu vùng chọn / mũi tên / đèn và chọn vật liệu → App tự
                  xuất <strong className="text-[#F2EBE1]">Prompt chuẩn + Ảnh đã đánh dấu</strong>.
                </p>
                <ol className="list-decimal space-y-0.5 pl-4 text-[11px] text-[#C5CCD8]">
                  <li>Bấm <strong className="text-[#F2EBE1]">1. Copy Prompt</strong></li>
                  <li>Bấm <strong className="text-[#F2EBE1]">2. Copy Ảnh Đánh Dấu</strong> rồi dán sang Gemini Pro / Flow</li>
                  <li>Copy ảnh kết quả bên đó quay về App bấm <strong className="text-[#F2EBE1]">Ctrl+V</strong> để kéo Before/After & xuất ảnh Zalo</li>
                </ol>
              </div>

              <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/8 p-3 space-y-1.5">
                <div className="flex items-center gap-1.5 font-semibold text-[#F2EBE1]">
                  <Zap className="h-3.5 w-3.5 text-emerald-400" />
                  <span>Render Tự động (Auto API)</span>
                </div>
                <p className="leading-relaxed text-[11px] text-[#C5CCD8]">
                  Khi nhập <strong className="text-[#F2EBE1]">Gemini API Key trả phí</strong> tại
                  nút <code className="text-[#F2EBE1]">API Key</code> góc trên phải, anh chỉ cần
                  bấm <strong className="text-emerald-300">Render AI ngay</strong> — App gọi trực
                  tiếp Nano Banana và trả 1–4 ảnh thẳng lên màn hình (~850đ/ảnh 1K, ~1.285đ/ảnh
                  2K).
                </p>
              </div>
            </div>
          </section>

          {/* Section 2: 6 Tools */}
          <section className="space-y-2.5">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#C5A059]">
              <Layers className="h-3.5 w-3.5" />
              <span>2. Cách dùng 6 công cụ ở cột bên trái</span>
            </h3>
            <div className="grid gap-2 sm:grid-cols-2">
              {TOOL_MODE_OPTIONS.map((tool, index) => (
                <div
                  key={tool.id}
                  className="rounded-lg border border-[#262D38] bg-[#0E1013] p-2.5"
                >
                  <div className="text-xs font-semibold text-[#F2EBE1]">
                    {index + 1}. {tool.label}
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-[#9AA3B2]">
                    {tool.description}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* Section 3: Shortcuts */}
          <section className="space-y-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#C5A059]">
              <Keyboard className="h-3.5 w-3.5" />
              <span>3. Phím tắt thao tác nhanh</span>
            </h3>
            <div className="grid grid-cols-2 gap-2 rounded-lg border border-[#262D38] bg-[#0E1013] p-3 text-[11px] sm:grid-cols-4">
              <div>
                <kbd className="rounded bg-[#1C222B] px-1.5 py-0.5 font-semibold text-[#F2EBE1]">
                  Ctrl + V
                </kbd>
                <div className="mt-1 text-[#9AA3B2]">Dán ảnh gốc / nhận ảnh kết quả</div>
              </div>
              <div>
                <kbd className="rounded bg-[#1C222B] px-1.5 py-0.5 font-semibold text-[#F2EBE1]">
                  Ctrl + Z
                </kbd>
                <div className="mt-1 text-[#9AA3B2]">Hoàn tác nét cọ Mask</div>
              </div>
              <div>
                <kbd className="rounded bg-[#1C222B] px-1.5 py-0.5 font-semibold text-[#F2EBE1]">
                  Space + Kéo
                </kbd>
                <div className="mt-1 text-[#9AA3B2]">Kéo vùng nhìn (Pan)</div>
              </div>
              <div>
                <kbd className="rounded bg-[#1C222B] px-1.5 py-0.5 font-semibold text-[#F2EBE1]">
                  Cuộn chuột
                </kbd>
                <div className="mt-1 text-[#9AA3B2]">Phóng to / thu nhỏ Canvas</div>
              </div>
            </div>
          </section>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end border-t border-[#262D38] bg-[#12161C] px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-[#C5A059] px-4 py-1.5 text-xs font-semibold text-[#0E1013] hover:bg-[#D6B46E]"
          >
            Đã hiểu, bắt đầu làm việc
          </button>
        </div>
      </div>
    </div>
  );
}
