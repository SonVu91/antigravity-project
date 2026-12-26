"use client";

import React, { useState } from "react";
import {
  FolderPlus,
  HelpCircle,
  History,
  KeyRound,
  Layers,
  Sparkles,
  SwatchBook,
  Zap,
} from "lucide-react";
import type { ExecutionMode, ProjectRecord } from "@/lib/types";

interface TopBarProps {
  projects: ProjectRecord[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
  onCreateProject: (name: string) => void;
  executionMode: ExecutionMode;
  onChangeExecutionMode: (mode: ExecutionMode) => void;
  hasApiKey: boolean;
  onOpenApiKeyModal: () => void;
  onOpenMaterialVault: () => void;
  onToggleHistoryDrawer: () => void;
  onOpenQuickGuide: () => void;
  historyCount: number;
  materialCount: number;
}

export function TopBar({
  projects,
  activeProjectId,
  onSelectProject,
  onCreateProject,
  executionMode,
  onChangeExecutionMode,
  hasApiKey,
  onOpenApiKeyModal,
  onOpenMaterialVault,
  onToggleHistoryDrawer,
  onOpenQuickGuide,
  historyCount,
  materialCount,
}: TopBarProps) {
  const [creating, setCreating] = useState(false);
  const [newProjectName, setNewProjectName] = useState("");

  const handleSubmitProject = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newProjectName.trim();
    if (!trimmed) return;
    onCreateProject(trimmed);
    setNewProjectName("");
    setCreating(false);
  };

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-[#262D38] bg-[#12161C] px-4">
      {/* Left: Brand & Project Selector */}
      <div className="flex items-center gap-3 min-w-0">
        <div className="flex items-center gap-2 shrink-0">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#C5A059]/15 border border-[#C5A059]/40 text-[#C5A059]">
            <Layers className="h-4 w-4" />
          </div>
          <div className="leading-tight hidden sm:block">
            <div className="text-sm font-semibold tracking-wide text-[#F2EBE1]">
              AI Interior Studio
            </div>
            <div className="text-[10px] text-[#9AA3B2]">3ds Max • Corona 9 • Dual-Mode</div>
          </div>
        </div>

        <div className="h-6 w-px bg-[#262D38] hidden sm:block" />

        {creating ? (
          <form onSubmit={handleSubmitProject} className="flex items-center gap-1.5">
            <input
              id="new-project-name"
              name="newProjectName"
              type="text"
              autoFocus
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              placeholder="Tên công trình mới..."
              className="h-8 w-44 rounded-md border border-[#C5A059]/50 bg-[#0E1013] px-2.5 text-xs text-[#F2EBE1] outline-none"
            />
            <button
              type="submit"
              className="h-8 rounded-md bg-[#C5A059] px-2.5 text-xs font-medium text-[#0E1013] hover:bg-[#D6B46E]"
            >
              Tạo
            </button>
            <button
              type="button"
              onClick={() => setCreating(false)}
              className="h-8 rounded-md border border-[#262D38] px-2 text-xs text-[#9AA3B2] hover:text-[#F2EBE1]"
            >
              Hủy
            </button>
          </form>
        ) : (
          <div className="flex items-center gap-1.5 min-w-0">
            <select
              id="project-selector"
              name="projectId"
              aria-label="Chọn công trình"
              value={activeProjectId}
              onChange={(e) => onSelectProject(e.target.value)}
              className="h-8 max-w-[200px] truncate rounded-md border border-[#262D38] bg-[#1C222B] px-2.5 text-xs font-medium text-[#F2EBE1] outline-none focus:border-[#C5A059]"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => setCreating(true)}
              title="Tạo công trình mới"
              className="flex h-8 items-center gap-1 rounded-md border border-[#262D38] bg-[#1C222B] px-2 text-xs text-[#9AA3B2] hover:border-[#C5A059]/50 hover:text-[#F2EBE1]"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              <span className="hidden md:inline">Mới</span>
            </button>
          </div>
        )}
      </div>

      {/* Center: Dual-Mode Switch */}
      <div className="flex items-center rounded-lg border border-[#262D38] bg-[#0E1013] p-0.5">
        <button
          type="button"
          onClick={() => onChangeExecutionMode("pro_bridge")}
          className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
            executionMode === "pro_bridge"
              ? "bg-[#C5A059] text-[#0E1013] shadow-sm"
              : "text-[#9AA3B2] hover:text-[#F2EBE1]"
          }`}
        >
          <Sparkles className="h-3.5 w-3.5" />
          <span>0đ Pro Bridge</span>
        </button>
        <button
          type="button"
          onClick={() => onChangeExecutionMode("auto_api")}
          className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
            executionMode === "auto_api"
              ? "bg-emerald-500 text-[#0E1013] shadow-sm"
              : "text-[#9AA3B2] hover:text-[#F2EBE1]"
          }`}
        >
          <Zap className="h-3.5 w-3.5" />
          <span>Auto API</span>
        </button>
      </div>

      {/* Right: Vault, History, API Key */}
      <div className="flex items-center gap-2 shrink-0">
        <button
          type="button"
          onClick={onOpenMaterialVault}
          className="flex h-8 items-center gap-1.5 rounded-md border border-[#262D38] bg-[#1C222B] px-2.5 text-xs text-[#F2EBE1] hover:border-[#C5A059]/60"
          title="Kho Vật Liệu Cá Nhân (Material Swatch Vault)"
        >
          <SwatchBook className="h-3.5 w-3.5 text-[#C5A059]" />
          <span className="hidden lg:inline">Kho Vật Liệu</span>
          {materialCount > 0 && (
            <span className="rounded bg-[#C5A059]/20 px-1.5 py-0.5 text-[10px] font-semibold text-[#C5A059]">
              {materialCount}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={onToggleHistoryDrawer}
          className="flex h-8 items-center gap-1.5 rounded-md border border-[#262D38] bg-[#1C222B] px-2.5 text-xs text-[#F2EBE1] hover:border-[#C5A059]/60"
          title="Lịch sử công trình & Sao lưu JSON"
        >
          <History className="h-3.5 w-3.5 text-[#9AA3B2]" />
          <span className="hidden lg:inline">Lịch sử</span>
          {historyCount > 0 && (
            <span className="rounded bg-[#262D38] px-1.5 py-0.5 text-[10px] text-[#F2EBE1]">
              {historyCount}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={onOpenApiKeyModal}
          className="flex h-8 items-center gap-1.5 rounded-md border border-[#262D38] bg-[#1C222B] px-2.5 text-xs text-[#F2EBE1] hover:border-[#C5A059]/60"
          title="Cài đặt Gemini API Key & Model"
        >
          <span
            className={`h-2 w-2 rounded-full ${
              hasApiKey ? "bg-emerald-400" : "bg-zinc-500"
            }`}
          />
          <KeyRound className="h-3.5 w-3.5 text-[#9AA3B2]" />
          <span className="hidden md:inline">API Key</span>
        </button>

        <button
          type="button"
          onClick={onOpenQuickGuide}
          className="flex h-8 items-center gap-1.5 rounded-md border border-[#C5A059]/40 bg-[#C5A059]/10 px-2.5 text-xs font-medium text-[#F2EBE1] hover:bg-[#C5A059]/20"
          title="Hướng dẫn nhanh cách dùng 6 công cụ & 2 chế độ Render"
        >
          <HelpCircle className="h-3.5 w-3.5 text-[#C5A059]" />
          <span className="hidden xl:inline">Hướng dẫn</span>
        </button>
      </div>
    </header>
  );
}
