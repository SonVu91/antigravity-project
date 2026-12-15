import {
  CheckCircle2,
  Download,
  FolderKanban,
  FolderPlus,
  Loader2,
  PackageOpen,
  Redo2,
  RefreshCw,
  Save,
  Undo2,
} from 'lucide-react';
import { useRef, useState } from 'react';
import { usePortfolioStore } from '../../store/usePortfolioStore';
import { APP_VERSION, checkForAppUpdate } from '../../utils/appVersion';
import { exportProjectToZip, importProjectFromZip } from '../../utils/projectZip';

interface TopToolbarProps {
  onOpenProjectManager: () => void;
  onOpenBatchModal: () => void;
  onOpenExportPdf: () => void;
  onToast: (message: string, type?: 'info' | 'success' | 'error') => void;
}

export function TopToolbar({
  onOpenProjectManager,
  onOpenBatchModal,
  onOpenExportPdf,
  onToast,
}: TopToolbarProps) {
  const activeProject = usePortfolioStore((s) => s.activeProject);
  const isSaving = usePortfolioStore((s) => s.isSaving);
  const pastLen = usePortfolioStore((s) => s.past.length);
  const futureLen = usePortfolioStore((s) => s.future.length);
  const undo = usePortfolioStore((s) => s.undo);
  const redo = usePortfolioStore((s) => s.redo);
  const openImportedProject = usePortfolioStore((s) => s.openImportedProject);

  const [zipBusy, setZipBusy] = useState(false);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const zipInputRef = useRef<HTMLInputElement | null>(null);

  const handleManualUpdateCheck = async () => {
    if (checkingUpdate) return;
    setCheckingUpdate(true);
    try {
      const result = await checkForAppUpdate({ forceReload: true });
      if (result.status === 'updating') {
        onToast(`Đang cập nhật lên phiên bản v${result.remoteVersion || 'mới'}...`, 'info');
      } else if (result.status === 'up-to-date') {
        onToast(`Bạn đang dùng phiên bản mới nhất (v${APP_VERSION})`, 'success');
      } else {
        onToast('Không thể kiểm tra cập nhật (đang ngoại tuyến)', 'info');
      }
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleExportZip = async () => {
    if (!activeProject || zipBusy) return;
    setZipBusy(true);
    try {
      const fileName = await exportProjectToZip(activeProject);
      onToast(`Đã xuất gói dự án: ${fileName}`, 'success');
    } catch (err) {
      onToast(`Lỗi xuất .zip: ${(err as Error).message}`, 'error');
    } finally {
      setZipBusy(false);
    }
  };

  const handleImportZip = async (file: File) => {
    setZipBusy(true);
    try {
      const imported = await importProjectFromZip(file);
      await openImportedProject(imported);
      onToast(`Đã mở gói dự án "${imported.name}"`, 'success');
    } catch (err) {
      onToast(`Lỗi mở file .zip: ${(err as Error).message}`, 'error');
    } finally {
      setZipBusy(false);
    }
  };

  return (
    <header className="h-14 shrink-0 border-b border-zinc-800 bg-zinc-900/95 px-4 flex items-center justify-between gap-3 select-none">
      {/* Left: Brand + Project Switcher */}
      <div className="flex items-center gap-3 min-w-0">
        <div className="flex items-center gap-2.5 pr-3 border-r border-zinc-800">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-amber-200/90 to-stone-400 flex items-center justify-center text-zinc-950 font-bold text-xs tracking-wider shadow-sm">
            IP
          </div>
          <div className="hidden sm:block leading-tight">
            <div className="text-xs font-semibold tracking-wider text-zinc-100 uppercase">
              Interior Portfolio
            </div>
            <div className="flex items-center gap-1.5 text-[10px] text-zinc-400">
              <span>Offline PDF Studio</span>
              <button
                type="button"
                onClick={handleManualUpdateCheck}
                disabled={checkingUpdate}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-amber-300 font-mono text-[9px] border border-zinc-700/80 transition"
                title={`Phiên bản v${APP_VERSION} — Nhấp để kiểm tra cập nhật mới nhất`}
              >
                <RefreshCw className={`w-2.5 h-2.5 ${checkingUpdate ? 'animate-spin' : ''}`} />
                <span>v{APP_VERSION}</span>
              </button>
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={onOpenProjectManager}
          className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-zinc-800/80 hover:bg-zinc-800 border border-zinc-700/70 text-sm text-zinc-100 transition max-w-[260px]"
          title="Quản lý & chuyển đổi dự án"
        >
          <FolderKanban className="w-4 h-4 text-amber-300 shrink-0" />
          <span className="truncate font-medium">
            {activeProject?.name || activeProject?.settings.projectName || 'Dự án'}
          </span>
        </button>

        {/* Save status badge */}
        <div className="hidden md:flex items-center gap-1.5 text-xs text-zinc-400">
          {isSaving ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-300" />
              <span>Đang lưu...</span>
            </>
          ) : (
            <>
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
              <span>Đã lưu cục bộ</span>
            </>
          )}
        </div>
      </div>

      {/* Center: Undo / Redo */}
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={undo}
          disabled={pastLen === 0}
          title="Hoàn tác (Ctrl+Z)"
          className="p-2 rounded-lg text-zinc-300 hover:bg-zinc-800 disabled:opacity-35 disabled:hover:bg-transparent transition"
        >
          <Undo2 className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={redo}
          disabled={futureLen === 0}
          title="Làm lại (Ctrl+Y)"
          className="p-2 rounded-lg text-zinc-300 hover:bg-zinc-800 disabled:opacity-35 disabled:hover:bg-transparent transition"
        >
          <Redo2 className="w-4 h-4" />
        </button>
      </div>

      {/* Right: Batch, ZIP, Export PDF */}
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onOpenBatchModal}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-xs font-medium text-zinc-100 transition"
        >
          <FolderPlus className="w-4 h-4 text-amber-300" />
          <span className="hidden lg:inline">Tạo nhanh theo thư mục</span>
          <span className="lg:hidden">Tạo nhanh</span>
        </button>

        <button
          type="button"
          onClick={handleExportZip}
          disabled={!activeProject || zipBusy}
          title="Lưu gói dự án (.zip) ra ổ cứng"
          className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-xs font-medium text-zinc-200 disabled:opacity-40 transition"
        >
          <Save className="w-3.5 h-3.5" />
          <span className="hidden xl:inline">Lưu .zip</span>
        </button>

        <button
          type="button"
          onClick={() => zipInputRef.current?.click()}
          disabled={zipBusy}
          title="Mở gói dự án (.zip) từ ổ cứng"
          className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-xs font-medium text-zinc-200 disabled:opacity-40 transition"
        >
          <PackageOpen className="w-3.5 h-3.5" />
          <span className="hidden xl:inline">Mở .zip</span>
        </button>

        <input
          ref={zipInputRef}
          type="file"
          accept=".zip"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) handleImportZip(f);
            e.target.value = '';
          }}
        />

        <button
          type="button"
          onClick={onOpenExportPdf}
          disabled={!activeProject || activeProject.pages.length === 0}
          className="flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-amber-300 hover:bg-amber-200 text-zinc-950 font-semibold text-xs tracking-wide shadow-sm transition disabled:opacity-40"
        >
          <Download className="w-4 h-4" />
          <span>Xuất PDF</span>
        </button>
      </div>
    </header>
  );
}
