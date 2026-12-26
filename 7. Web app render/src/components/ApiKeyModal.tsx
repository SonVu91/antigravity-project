"use client";

import React, { useState } from "react";
import { Eye, EyeOff, KeyRound, X } from "lucide-react";
import { DEFAULT_EXCHANGE_RATE, DEFAULT_IMAGE_MODEL, PRO_IMAGE_MODEL } from "@/lib/presets";
import type { UserSettings } from "@/lib/types";

interface ApiKeyModalProps {
  open: boolean;
  settings: UserSettings;
  onClose: () => void;
  onSave: (next: UserSettings) => void;
}

export function ApiKeyModal({ open, settings, onClose, onSave }: ApiKeyModalProps) {
  const [apiKey, setApiKey] = useState(settings.apiKey);
  const [modelId, setModelId] = useState(settings.modelId);
  const [customModelId, setCustomModelId] = useState(settings.customModelId);
  const [exchangeRate, setExchangeRate] = useState(String(settings.exchangeRate));
  const [showKey, setShowKey] = useState(false);

  if (!open) return null;

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const parsedRate = Number(exchangeRate);
    onSave({
      ...settings,
      apiKey: apiKey.trim(),
      modelId,
      customModelId: customModelId.trim(),
      exchangeRate:
        Number.isFinite(parsedRate) && parsedRate > 0 ? parsedRate : DEFAULT_EXCHANGE_RATE,
    });
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-md rounded-xl border border-[#262D38] bg-[#151920] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#262D38] px-5 py-3.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#F2EBE1]">
            <KeyRound className="h-4 w-4 text-[#C5A059]" />
            <span>Cài đặt Gemini API Key & Model</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-[#9AA3B2] hover:bg-[#1C222B] hover:text-[#F2EBE1]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-4 p-5">
          <div>
            <label
              htmlFor="gemini-api-key-input"
              className="mb-1.5 block text-xs font-medium text-[#F2EBE1]"
            >
              Google AI Studio API Key (BYOK)
            </label>
            <div className="relative">
              <input
                id="gemini-api-key-input"
                name="geminiApiKey"
                autoComplete="new-password"
                type={showKey ? "text" : "password"}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="AIzaSy..."
                className="w-full rounded-lg border border-[#262D38] bg-[#0E1013] py-2 pl-3 pr-10 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              />
              <button
                type="button"
                onClick={() => setShowKey((v) => !v)}
                className="absolute right-2.5 top-2 text-[#9AA3B2] hover:text-[#F2EBE1]"
              >
                {showKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            <p className="mt-1.5 text-[11px] text-[#9AA3B2]">
              Key chỉ lưu cục bộ trong <code className="text-[#F2EBE1]">localStorage</code> trình
              duyệt máy anh, không gửi đi đâu ngoài Google Gemini API. Để trống nếu chỉ dùng{" "}
              <span className="text-[#C5A059]">0đ Pro Bridge</span> hoặc đã cấu hình{" "}
              <code className="text-[#F2EBE1]">.env.local</code>.
            </p>
          </div>

          <div>
            <label
              htmlFor="default-image-model-select"
              className="mb-1.5 block text-xs font-medium text-[#F2EBE1]"
            >
              Model tạo ảnh mặc định (Auto API)
            </label>
            <select
              id="default-image-model-select"
              name="defaultImageModel"
              value={modelId}
              onChange={(e) => setModelId(e.target.value)}
              className="w-full rounded-lg border border-[#262D38] bg-[#0E1013] px-3 py-2 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
            >
              <option value={DEFAULT_IMAGE_MODEL}>
                Nano Banana 3 ({DEFAULT_IMAGE_MODEL}) — 1K/2K/4K/8K
              </option>
              <option value={PRO_IMAGE_MODEL}>
                Nano Banana Pro ({PRO_IMAGE_MODEL}) — Suy luận sâu 1K/2K/4K
              </option>
              <option value="custom">Tự nhập Model ID tùy chỉnh...</option>
            </select>
          </div>

          {modelId === "custom" && (
            <div>
              <label
                htmlFor="custom-model-id-input"
                className="mb-1.5 block text-xs font-medium text-[#F2EBE1]"
              >
                Custom Model ID
              </label>
              <input
                id="custom-model-id-input"
                name="customModelId"
                type="text"
                value={customModelId}
                onChange={(e) => setCustomModelId(e.target.value)}
                placeholder="vd: gemini-nano-banana-3 hoặc model mới của Google"
                className="w-full rounded-lg border border-[#262D38] bg-[#0E1013] px-3 py-2 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              />
            </div>
          )}

          <div>
            <label
              htmlFor="exchange-rate-input"
              className="mb-1.5 block text-xs font-medium text-[#F2EBE1]"
            >
              Tỷ giá quy đổi tạm tính (VND / USD)
            </label>
            <input
              id="exchange-rate-input"
              name="exchangeRate"
              type="number"
              min={1000}
              step={100}
              value={exchangeRate}
              onChange={(e) => setExchangeRate(e.target.value)}
              className="w-full rounded-lg border border-[#262D38] bg-[#0E1013] px-3 py-2 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-[#262D38] px-3.5 py-2 text-xs text-[#9AA3B2] hover:text-[#F2EBE1]"
            >
              Hủy
            </button>
            <button
              type="submit"
              className="rounded-lg bg-[#C5A059] px-4 py-2 text-xs font-semibold text-[#0E1013] hover:bg-[#D6B46E]"
            >
              Lưu cài đặt
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
