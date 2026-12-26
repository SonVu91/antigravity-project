"use client";

import React, { useRef, useState } from "react";
import { Download, Plus, SwatchBook, Trash2, Upload, X } from "lucide-react";
import { fileToDataUrl, optimizeImageDataUrl } from "@/lib/imageOptimizer";
import { MATERIAL_CATEGORIES } from "@/lib/presets";
import type { MaterialCategory, MaterialSwatch } from "@/lib/types";

interface MaterialVaultModalProps {
  open: boolean;
  swatches: MaterialSwatch[];
  onClose: () => void;
  onAddSwatch: (swatch: MaterialSwatch) => Promise<void>;
  onDeleteSwatch: (id: string) => Promise<void>;
  onAttachToReferences: (swatch: MaterialSwatch) => void;
  onExportMaterials: () => Promise<void>;
  onImportMaterials: (file: File) => Promise<void>;
}

export function MaterialVaultModal({
  open,
  swatches,
  onClose,
  onAddSwatch,
  onDeleteSwatch,
  onAttachToReferences,
  onExportMaterials,
  onImportMaterials,
}: MaterialVaultModalProps) {
  const [filterCategory, setFilterCategory] = useState<MaterialCategory | "all">("all");
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [category, setCategory] = useState<MaterialCategory>("wood");
  const [note, setNote] = useState("");
  const [previewDataUrl, setPreviewDataUrl] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const importInputRef = useRef<HTMLInputElement>(null);

  if (!open) return null;

  const filtered =
    filterCategory === "all"
      ? swatches
      : swatches.filter((s) => s.category === filterCategory);

  const handleSelectImage = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const raw = await fileToDataUrl(file);
    const optimized = await optimizeImageDataUrl(raw, { maxDimension: 900, quality: 0.85 });
    setPreviewDataUrl(optimized);
    if (!name.trim()) {
      setName(file.name.replace(/\.[^.]+$/, ""));
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!previewDataUrl || !name.trim()) return;
    setSaving(true);
    try {
      await onAddSwatch({
        id: `mat_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        name: name.trim(),
        code: code.trim() || undefined,
        category,
        note: note.trim() || undefined,
        dataUrl: previewDataUrl,
        createdAt: Date.now(),
      });
      setName("");
      setCode("");
      setNote("");
      setPreviewDataUrl(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-4xl flex-col rounded-xl border border-[#262D38] bg-[#151920] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#262D38] px-5 py-3.5">
          <div className="flex items-center gap-2">
            <SwatchBook className="h-4 w-4 text-[#C5A059]" />
            <h2 className="text-sm font-semibold text-[#F2EBE1]">
              Kho Vật Liệu Cá Nhân (Material Swatch Vault)
            </h2>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onExportMaterials}
              className="flex items-center gap-1 rounded-md border border-[#262D38] bg-[#1C222B] px-2.5 py-1.5 text-xs text-[#F2EBE1] hover:border-[#C5A059]/60"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export JSON</span>
            </button>
            <button
              type="button"
              onClick={() => importInputRef.current?.click()}
              className="flex items-center gap-1 rounded-md border border-[#262D38] bg-[#1C222B] px-2.5 py-1.5 text-xs text-[#F2EBE1] hover:border-[#C5A059]/60"
            >
              <Upload className="h-3.5 w-3.5" />
              <span>Import JSON</span>
            </button>
            <input
              ref={importInputRef}
              type="file"
              accept="application/json"
              className="hidden"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (file) await onImportMaterials(file);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={onClose}
              className="rounded p-1 text-[#9AA3B2] hover:bg-[#1C222B] hover:text-[#F2EBE1]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="grid flex-1 grid-cols-1 gap-4 overflow-y-auto p-5 md:grid-cols-3">
          {/* Left: Add Swatch Form */}
          <form
            onSubmit={handleCreate}
            className="space-y-3 rounded-lg border border-[#262D38] bg-[#0E1013] p-4"
          >
            <div className="text-xs font-semibold text-[#C5A059]">Thêm mẫu vật liệu mới</div>

            <div
              onClick={() => fileInputRef.current?.click()}
              className="flex h-32 cursor-pointer flex-col items-center justify-center overflow-hidden rounded-lg border border-dashed border-[#343E4D] bg-[#151920] hover:border-[#C5A059]"
            >
              {previewDataUrl ? (
                <img
                  src={previewDataUrl}
                  alt="Preview swatch"
                  className="h-full w-full object-cover"
                />
              ) : (
                <div className="text-center text-xs text-[#9AA3B2]">
                  <Plus className="mx-auto mb-1 h-5 w-5 text-[#C5A059]" />
                  <div>Chọn ảnh map / vân vật liệu</div>
                </div>
              )}
            </div>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={handleSelectImage}
            />

            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Tên vật liệu (vd: Óc chó mờ An Cường)"
              className="w-full rounded-md border border-[#262D38] bg-[#151920] px-2.5 py-1.5 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
            />

            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="Mã (vd: MS 388)"
                className="rounded-md border border-[#262D38] bg-[#151920] px-2.5 py-1.5 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              />
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value as MaterialCategory)}
                className="rounded-md border border-[#262D38] bg-[#151920] px-2 py-1.5 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
              >
                {MATERIAL_CATEGORIES.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>

            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Ghi chú thi công (vd: ghép 40mm, bóng mờ)"
              className="w-full rounded-md border border-[#262D38] bg-[#151920] px-2.5 py-1.5 text-xs text-[#F2EBE1] outline-none focus:border-[#C5A059]"
            />

            <button
              type="submit"
              disabled={!previewDataUrl || !name.trim() || saving}
              className="w-full rounded-md bg-[#C5A059] py-2 text-xs font-semibold text-[#0E1013] hover:bg-[#D6B46E] disabled:opacity-40"
            >
              {saving ? "Đang lưu..." : "Lưu vào Kho Vật Liệu"}
            </button>
          </form>

          {/* Right: Swatches Grid */}
          <div className="flex flex-col md:col-span-2">
            <div className="mb-3 flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => setFilterCategory("all")}
                className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
                  filterCategory === "all"
                    ? "bg-[#C5A059] text-[#0E1013]"
                    : "bg-[#1C222B] text-[#9AA3B2] hover:text-[#F2EBE1]"
                }`}
              >
                Tất cả ({swatches.length})
              </button>
              {MATERIAL_CATEGORIES.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setFilterCategory(c.id)}
                  className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
                    filterCategory === c.id
                      ? "bg-[#C5A059] text-[#0E1013]"
                      : "bg-[#1C222B] text-[#9AA3B2] hover:text-[#F2EBE1]"
                  }`}
                >
                  {c.label}
                </button>
              ))}
            </div>

            {filtered.length === 0 ? (
              <div className="flex flex-1 items-center justify-center rounded-lg border border-dashed border-[#262D38] p-8 text-center text-xs text-[#9AA3B2]">
                Chưa có mẫu vật liệu nào. Thêm ảnh vân gỗ An Cường, đá Calacatta, inox PVD bên
                trái để dùng lại 1-click cho mọi công trình.
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {filtered.map((swatch) => (
                  <div
                    key={swatch.id}
                    className="group flex flex-col overflow-hidden rounded-lg border border-[#262D38] bg-[#0E1013]"
                  >
                    <div className="relative h-24 w-full overflow-hidden bg-[#1C222B]">
                      <img
                        src={swatch.dataUrl}
                        alt={swatch.name}
                        className="h-full w-full object-cover"
                      />
                      {swatch.code && (
                        <span className="absolute left-1.5 top-1.5 rounded bg-black/75 px-1.5 py-0.5 text-[10px] font-semibold text-[#C5A059]">
                          {swatch.code}
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => onDeleteSwatch(swatch.id)}
                        title="Xóa mẫu"
                        className="absolute right-1.5 top-1.5 rounded bg-black/70 p-1 text-red-400 opacity-0 transition group-hover:opacity-100 hover:bg-red-500/20"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                    <div className="flex flex-1 flex-col justify-between p-2">
                      <div>
                        <div className="truncate text-xs font-medium text-[#F2EBE1]">
                          {swatch.name}
                        </div>
                        {swatch.note && (
                          <div className="truncate text-[10px] text-[#9AA3B2]">{swatch.note}</div>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          onAttachToReferences(swatch);
                          onClose();
                        }}
                        className="mt-2 w-full rounded bg-[#1C222B] py-1 text-[11px] font-medium text-[#C5A059] hover:bg-[#C5A059] hover:text-[#0E1013]"
                      >
                        + Gắn vào dự án
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
