import {
  Copy,
  FileArchive,
  FolderKanban,
  PackageOpen,
  Plus,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { useRef, useState } from 'react';
import { usePortfolioStore } from '../../store/usePortfolioStore';
import { exportProjectToZip, importProjectFromZip } from '../../utils/projectZip';

interface ProjectManagerModalProps {
  open: boolean;
  onClose: () => void;
  onToast: (message: string, type?: 'info' | 'success' | 'error') => void;
}

export function ProjectManagerModal({ open, onClose, onToast }: ProjectManagerModalProps) {
  const activeProject = usePortfolioStore((s) => s.activeProject);
  const projectsMeta = usePortfolioStore((s) => s.projectsMeta);
  const switchProject = usePortfolioStore((s) => s.switchProject);
  const createNewProject = usePortfolioStore((s) => s.createNewProject);
  const loadDemoProject = usePortfolioStore((s) => s.loadDemoProject);
  const duplicateCurrentProject = usePortfolioStore((s) => s.duplicateCurrentProject);
  const deleteProject = usePortfolioStore((s) => s.deleteProject);
  const openImportedProject = usePortfolioStore((s) => s.openImportedProject);
  const renameActiveProject = usePortfolioStore((s) => s.renameActiveProject);

  const [newName, setNewName] = useState('');
  const zipInputRef = useRef<HTMLInputElement | null>(null);

  if (!open) return null;

  const formatDate = (ts: number) =>
    new Intl.DateTimeFormat('vi-VN', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(ts));

  const handleCreate = async () => {
    const title = newName.trim() || `Dự án ${projectsMeta.length + 1}`;
    await createNewProject(title);
    setNewName('');
    onToast(`Đã tạo dự án "${title}"`, 'success');
    onClose();
  };

  const handleImportZip = async (file: File) => {
    try {
      const imported = await importProjectFromZip(file);
      await openImportedProject(imported);
      onToast(`Đã nhập dự án "${imported.name}" từ file .zip`, 'success');
      onClose();
    } catch (err) {
      onToast(`Lỗi mở file .zip: ${(err as Error).message}`, 'error');
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl max-h-[85vh] bg-zinc-900 border border-zinc-800 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
        <div className="px-5 py-4 border-b border-zinc-800 flex items-center justify-between">
          <h2 className="text-base font-semibold text-zinc-100 flex items-center gap-2">
            <FolderKanban className="w-4 h-4 text-amber-300" />
            <span>Quản lý Dự án cục bộ (IndexedDB)</span>
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Create / Import Bar */}
        <div className="p-4 border-b border-zinc-800 bg-zinc-950/60 space-y-3">
          <div className="flex gap-2">
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleCreate();
              }}
              placeholder="Nhập tên dự án mới (VD: Biệt thự Vinhomes — Anh Minh)..."
              className="flex-1 rounded-lg bg-zinc-900 border border-zinc-800 px-3 py-2 text-xs text-zinc-100 focus:border-amber-300/70 focus:outline-none"
            />
            <button
              type="button"
              onClick={handleCreate}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-amber-300 hover:bg-amber-200 text-zinc-950 text-xs font-semibold transition"
            >
              <Plus className="w-4 h-4" />
              <span>Tạo mới</span>
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <button
              type="button"
              onClick={async () => {
                await loadDemoProject();
                onToast('Đã tạo bản sao Dự án mẫu hoàn chỉnh', 'success');
                onClose();
              }}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200"
            >
              <Sparkles className="w-3.5 h-3.5 text-amber-300" />
              <span>Tạo Dự án mẫu</span>
            </button>

            <button
              type="button"
              onClick={() => zipInputRef.current?.click()}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200"
            >
              <PackageOpen className="w-3.5 h-3.5 text-amber-300" />
              <span>Mở gói dự án (.zip)</span>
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

            {activeProject && (
              <>
                <button
                  type="button"
                  onClick={async () => {
                    await duplicateCurrentProject();
                    onToast('Đã nhân bản dự án hiện tại', 'success');
                  }}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200"
                >
                  <Copy className="w-3.5 h-3.5" />
                  <span>Nhân bản dự án đang mở</span>
                </button>

                <button
                  type="button"
                  onClick={async () => {
                    const name = await exportProjectToZip(activeProject);
                    onToast(`Đã xuất gói: ${name}`, 'success');
                  }}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200"
                >
                  <FileArchive className="w-3.5 h-3.5" />
                  <span>Xuất .zip dự án đang mở</span>
                </button>
              </>
            )}
          </div>
        </div>

        {/* Active project rename */}
        {activeProject && (
          <div className="px-5 py-3 border-b border-zinc-800/80 flex items-center gap-2 text-xs bg-zinc-900">
            <span className="text-zinc-400 shrink-0">Tên dự án đang mở:</span>
            <input
              type="text"
              value={activeProject.name}
              onChange={(e) => renameActiveProject(e.target.value)}
              className="flex-1 rounded bg-zinc-950 border border-zinc-800 px-2.5 py-1 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
            />
          </div>
        )}

        {/* Saved Projects List */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2">
          {projectsMeta.map((item) => {
            const isActive = item.id === activeProject?.id;
            return (
              <div
                key={item.id}
                onClick={async () => {
                  if (!isActive) {
                    await switchProject(item.id);
                    onToast(`Đã chuyển sang dự án "${item.name}"`, 'info');
                  }
                  onClose();
                }}
                className={`p-3 rounded-xl border flex items-center justify-between gap-3 cursor-pointer transition ${
                  isActive
                    ? 'bg-amber-300/10 border-amber-300/60'
                    : 'bg-zinc-950/60 border-zinc-800 hover:border-zinc-700 hover:bg-zinc-800/50'
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-zinc-100 truncate">
                      {item.name}
                    </span>
                    {isActive && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-300/20 text-amber-200 font-medium">
                        Đang mở
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-zinc-400 mt-0.5">
                    CĐT: {item.investorName || '—'} • {item.pageCount} trang • Cập nhật:{' '}
                    {formatDate(item.updatedAt)}
                  </div>
                </div>

                {projectsMeta.length > 1 && (
                  <button
                    type="button"
                    onClick={async (e) => {
                      e.stopPropagation();
                      await deleteProject(item.id);
                      onToast(`Đã xóa dự án "${item.name}"`, 'info');
                    }}
                    className="p-2 rounded-lg text-zinc-500 hover:text-red-400 hover:bg-red-500/15"
                    title="Xóa dự án"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
