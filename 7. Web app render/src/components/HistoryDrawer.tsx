"use client";

import React, { useRef, useState } from "react";
import {
  Download,
  Edit3,
  GitBranch,
  History,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import type { ProjectRecord, RenderHistoryItem } from "@/lib/types";

interface HistoryDrawerProps {
  open: boolean;
  project: ProjectRecord | undefined;
  history: RenderHistoryItem[];
  activeHistoryId: string | null;
  onClose: () => void;
  onSelectHistoryItem: (item: RenderHistoryItem) => void;
  onDeleteHistoryItem: (id: string) => Promise<void>;
  onRenameProject: (newName: string) => Promise<void>;
  onDeleteProject: () => Promise<void>;
  onExportProject: () => Promise<void>;
  onImportProject: (file: File) => Promise<void>;
}

export function HistoryDrawer({
  open,
  project,
  history,
  activeHistoryId,
  onClose,
  onSelectHistoryItem,
  onDeleteHistoryItem,
  onRenameProject,
  onDeleteProject,
  onExportProject,
  onImportProject,
}: HistoryDrawerProps) {
  const [renaming, setRenaming] = useState(false);
  const [nameInput, setNameInput] = useState(project?.name || "");
  const importRef = useRef<HTMLInputElement>(null);

  if (!open) return null;

  const handleRenameSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nameInput.trim()) return;
    await onRenameProject(nameInput.trim());
    setRenaming(false);
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/60 backdrop-blur-xs">
      <div className="flex h-full w-full max-w-md flex-col border-l border-[#262D38] bg-[#151920] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#262D38] px-4 py-3.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#F2EBE1]">
            <History className="h-4 w-4 text-[#C5A059]" />
            <span>Lịch sử Công trình & Version Chain</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-[#9AA3B2] hover:bg-[#1C222B] hover:text-[#F2EBE1]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Project Actions */}
        {project && (
          <div className="space-y-2 border-b border-[#262D38] bg-[#101318] p-4">
            {renaming ? (
              <form onSubmit={handleRenameSubmit} className="flex items-center gap-1.5">
                <input
                  type="text"
                  autoFocus
                  value={nameInput}
                  onChange={(e) => setNameInput(e.target.value)}
                  className="flex-1 rounded border border-[#C5A059] bg-[#0E1013] px-2.5 py-1 text-xs text-[#F2EBE1] outline-none"
                />
                <button
                  type="submit"
                  className="rounded bg-[#C5A059] px-2.5 py-1 text-xs font-semibold text-[#0E1013]"
                >
                  Lưu
                </button>
              </form>
            ) : (
              <div className="flex items-center justify-between">
                <div className="truncate text-xs font-semibold text-[#F2EBE1]">
                  {project.name}
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => {
                      setNameInput(project.name);
                      setRenaming(true);
                    }}
                    title="Đổi tên công trình"
                    className="rounded p-1 text-[#9AA3B2] hover:bg-[#1C222B] hover:text-[#F2EBE1]"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={onDeleteProject}
                    title="Xóa công trình"
                    className="rounded p-1 text-red-400 hover:bg-red-500/15"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}

            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={onExportProject}
                className="flex items-center justify-center gap-1.5 rounded-md border border-[#262D38] bg-[#1C222B] py-1.5 text-[11px] font-medium text-[#F2EBE1] hover:border-[#C5A059]"
              >
                <Download className="h-3.5 w-3.5 text-[#C5A059]" />
                <span>Export Project (.json)</span>
              </button>
              <button
                type="button"
                onClick={() => importRef.current?.click()}
                className="flex items-center justify-center gap-1.5 rounded-md border border-[#262D38] bg-[#1C222B] py-1.5 text-[11px] font-medium text-[#F2EBE1] hover:border-[#C5A059]"
              >
                <Upload className="h-3.5 w-3.5 text-[#C5A059]" />
                <span>Import Project (.json)</span>
              </button>
              <input
                ref={importRef}
                type="file"
                accept="application/json"
                className="hidden"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  if (file) await onImportProject(file);
                  e.target.value = "";
                }}
              />
            </div>
          </div>
        )}

        {/* History Items List */}
        <div className="flex-1 space-y-2.5 overflow-y-auto p-4">
          {history.length === 0 ? (
            <div className="rounded-lg border border-dashed border-[#262D38] p-6 text-center text-xs text-[#9AA3B2]">
              Chưa có phiên render nào trong công trình này. Khi anh dán ảnh kết quả từ Gemini Pro
              hoặc chạy Auto API, phiên bản sẽ tự lưu tại đây.
            </div>
          ) : (
            history.map((item) => {
              const isActive = item.id === activeHistoryId;
              const thumb = item.resultImages[0] || item.sourceImageDataUrl;
              return (
                <div
                  key={item.id}
                  onClick={() => {
                    onSelectHistoryItem(item);
                    onClose();
                  }}
                  className={`group flex cursor-pointer gap-3 rounded-lg border p-2.5 transition ${
                    isActive
                      ? "border-[#C5A059] bg-[#C5A059]/10"
                      : "border-[#262D38] bg-[#0E1013] hover:border-[#3A4352]"
                  }`}
                >
                  <img
                    src={thumb}
                    alt={`v${item.versionNumber}`}
                    className="h-16 w-24 shrink-0 rounded object-cover bg-[#1C222B]"
                  />
                  <div className="flex flex-1 flex-col justify-between min-w-0">
                    <div>
                      <div className="flex items-center gap-1.5">
                        <span className="inline-flex items-center gap-0.5 rounded bg-[#C5A059]/20 px-1.5 py-0.5 text-[10px] font-semibold text-[#C5A059]">
                          <GitBranch className="h-2.5 w-2.5" />v{item.versionNumber}
                        </span>
                        <span className="rounded bg-[#1C222B] px-1.5 py-0.5 text-[10px] text-[#9AA3B2]">
                          {item.executionMode === "pro_bridge" ? "Pro Bridge" : "Auto API"}
                        </span>
                        <span className="text-[10px] text-[#9AA3B2]">
                          {item.resultImages.length} ảnh
                        </span>
                      </div>
                      <div className="mt-1 truncate text-[11px] text-[#F2EBE1]">
                        {item.toolMode} • {new Date(item.createdAt).toLocaleTimeString("vi-VN")}
                      </div>
                    </div>
                    <div className="flex items-center justify-between text-[10px] text-[#9AA3B2]">
                      <span>{item.resolution || "Pro Web"}</span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDeleteHistoryItem(item.id);
                        }}
                        className="rounded p-1 text-red-400 opacity-0 transition group-hover:opacity-100 hover:bg-red-500/15"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
