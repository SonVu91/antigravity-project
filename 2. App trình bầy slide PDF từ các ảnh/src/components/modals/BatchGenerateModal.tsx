import {
  ArrowDown,
  ArrowUp,
  FolderInput,
  ImagePlus,
  Loader2,
  Plus,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { useRef, useState } from 'react';
import { usePortfolioStore, type BatchRoomInput } from '../../store/usePortfolioStore';
import type { ContentLayoutId } from '../../types/portfolio';
import { findMatchingFloorPlanId } from '../../utils/floorPlanImporter';
import { groupFilesBySubfolder } from '../../utils/folderParser';
import { processAndStoreImage } from '../../utils/imageProcessor';

interface DraftRoomGroup {
  id: string;
  roomName: string;
  floorPlanId?: string;
  contentLayout: ContentLayoutId;
  files: File[];
}

interface BatchGenerateModalProps {
  open: boolean;
  onClose: () => void;
  onToast: (message: string, type?: 'info' | 'success' | 'error') => void;
}

const CONTENT_LAYOUT_CHOICES: Array<{ id: ContentLayoutId; label: string }> = [
  { id: 'content-1', label: '1 ảnh / trang (Sidebar 72/28)' },
  { id: 'content-2', label: '1 ảnh / trang (Tràn viền + Card)' },
  { id: 'content-3', label: '2 ảnh / trang (Chia đôi)' },
  { id: 'content-4', label: '3 ảnh / trang (1 lớn + 2 nhỏ)' },
];

export function BatchGenerateModal({ open, onClose, onToast }: BatchGenerateModalProps) {
  const project = usePortfolioStore((s) => s.activeProject);
  const applyBatchGenerate = usePortfolioStore((s) => s.applyBatchGenerate);

  const [groups, setGroups] = useState<DraftRoomGroup[]>([
    { id: crypto.randomUUID(), roomName: 'PHÒNG KHÁCH - BẾP', contentLayout: 'content-1', files: [] },
    { id: crypto.randomUUID(), roomName: 'PHÒNG NGỦ MASTER', contentLayout: 'content-1', files: [] },
  ]);
  const [mode, setMode] = useState<'replace' | 'append'>('replace');
  const [processing, setProcessing] = useState(false);
  const [progressText, setProgressText] = useState('');

  const folderInputRef = useRef<HTMLInputElement | null>(null);

  if (!open || !project) return null;

  const floorPlans = project.settings.floorPlans;

  const handlePickParentFolder = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const parsed = groupFilesBySubfolder(Array.from(fileList));
    if (parsed.length === 0) {
      onToast('Không tìm thấy file ảnh hợp lệ trong thư mục đã chọn', 'error');
      return;
    }

    setGroups(
      parsed.map((g) => ({
        id: crypto.randomUUID(),
        roomName: g.roomName,
        floorPlanId: findMatchingFloorPlanId([g.roomName], floorPlans) ?? floorPlans[0]?.id,
        contentLayout: 'content-1',
        files: g.files,
      })),
    );
    const totalImages = parsed.reduce((acc, g) => acc + g.files.length, 0);
    onToast(`Đã quét ${parsed.length} phân khu với ${totalImages} ảnh`, 'success');
  };

  const addManualGroup = () => {
    setGroups((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        roomName: `PHÒNG ${prev.length + 1}`,
        floorPlanId: floorPlans[0]?.id,
        contentLayout: 'content-1',
        files: [],
      },
    ]);
  };

  const updateGroup = (id: string, patch: Partial<DraftRoomGroup>) => {
    setGroups((prev) => prev.map((g) => (g.id === id ? { ...g, ...patch } : g)));
  };

  const removeGroup = (id: string) => {
    setGroups((prev) => prev.filter((g) => g.id !== id));
  };

  const moveGroup = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= groups.length) return;
    setGroups((prev) => {
      const next = [...prev];
      const [item] = next.splice(index, 1);
      next.splice(target, 0, item);
      return next;
    });
  };

  const appendFilesToGroup = (id: string, fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const incoming = Array.from(fileList).filter((f) => f.type.startsWith('image/'));
    setGroups((prev) =>
      prev.map((g) => (g.id === id ? { ...g, files: [...g.files, ...incoming] } : g)),
    );
  };

  const handleGenerate = async () => {
    if (groups.length === 0 || processing) return;
    setProcessing(true);
    try {
      const totalFiles = groups.reduce((acc, g) => acc + g.files.length, 0);
      let processedCount = 0;
      const payload: BatchRoomInput[] = [];

      for (const group of groups) {
        const imageIds: string[] = [];
        for (const file of group.files) {
          processedCount += 1;
          setProgressText(`Đang nén & lưu ảnh ${processedCount} / ${totalFiles}: ${file.name}`);
          const rec = await processAndStoreImage(file, project.id, {
            maxEdge: 2560,
            jpegQuality: 0.92,
          });
          imageIds.push(rec.id);
        }
        payload.push({
          roomName: group.roomName,
          floorPlanId: group.floorPlanId,
          contentLayout: group.contentLayout,
          imageIds,
        });
      }

      applyBatchGenerate(payload, mode);
      onToast(`Đã tự động tạo hồ sơ cho ${groups.length} phân khu (${totalFiles} ảnh)`, 'success');
      onClose();
    } catch (err) {
      onToast(`Lỗi tạo hồ sơ hàng loạt: ${(err as Error).message}`, 'error');
    } finally {
      setProcessing(false);
      setProgressText('');
    }
  };

  const totalImages = groups.reduce((acc, g) => acc + g.files.length, 0);

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-3xl max-h-[88vh] bg-zinc-900 border border-zinc-800 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-5 py-4 border-b border-zinc-800 flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-zinc-100 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-amber-300" />
              <span>Tạo nhanh theo thư mục phòng (Batch Auto-Generate)</span>
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Chọn trực tiếp thư mục cha từ Windows (thư mục con = tên phòng) hoặc tự tạo nhóm phòng & kéo thả ảnh.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={processing}
            className="p-1.5 rounded-lg text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Folder Quick Import Bar */}
        <div className="px-5 py-3 bg-zinc-950/70 border-b border-zinc-800 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={processing}
              onClick={() => folderInputRef.current?.click()}
              className="flex items-center gap-2 px-3.5 py-2 rounded-lg bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 text-xs font-semibold transition"
            >
              <FolderInput className="w-4 h-4" />
              <span>Chọn thư mục cha từ Windows</span>
            </button>
            <input
              ref={folderInputRef}
              type="file"
              // @ts-expect-error webkitdirectory is supported on Chrome/Edge Windows
              webkitdirectory=""
              directory=""
              multiple
              className="hidden"
              onChange={(e) => {
                handlePickParentFolder(e.target.files);
                e.target.value = '';
              }}
            />

            <button
              type="button"
              disabled={processing}
              onClick={addManualGroup}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200 text-xs font-medium transition"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Thêm nhóm phòng</span>
            </button>
          </div>

          <div className="flex items-center gap-3 text-xs text-zinc-300">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="radio"
                name="batchMode"
                checked={mode === 'replace'}
                onChange={() => setMode('replace')}
                className="accent-amber-300"
              />
              <span>Tạo mới cả Bìa</span>
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="radio"
                name="batchMode"
                checked={mode === 'append'}
                onChange={() => setMode('append')}
                className="accent-amber-300"
              />
              <span>Nối tiếp cuối hồ sơ</span>
            </label>
          </div>
        </div>

        {/* Room Groups List */}
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {groups.map((group, idx) => (
            <div
              key={group.id}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                appendFilesToGroup(group.id, e.dataTransfer.files);
              }}
              className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-3.5 space-y-3"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-mono text-amber-300 bg-amber-300/10 px-2 py-1 rounded">
                  {String(idx + 1).padStart(2, '0')}
                </span>

                <input
                  type="text"
                  value={group.roomName}
                  onChange={(e) => updateGroup(group.id, { roomName: e.target.value })}
                  placeholder="Tên không gian..."
                  className="flex-1 min-w-[160px] rounded-lg bg-zinc-900 border border-zinc-800 px-2.5 py-1.5 text-xs font-semibold text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                />

                <select
                  value={group.contentLayout}
                  onChange={(e) =>
                    updateGroup(group.id, { contentLayout: e.target.value as ContentLayoutId })
                  }
                  className="rounded-lg bg-zinc-900 border border-zinc-800 px-2 py-1.5 text-xs text-zinc-200 focus:outline-none"
                >
                  {CONTENT_LAYOUT_CHOICES.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </select>

                {floorPlans.length > 0 && (
                  <select
                    value={group.floorPlanId || ''}
                    onChange={(e) =>
                      updateGroup(group.id, { floorPlanId: e.target.value || undefined })
                    }
                    className="rounded-lg bg-zinc-900 border border-zinc-800 px-2 py-1.5 text-xs text-zinc-200 focus:outline-none"
                  >
                    <option value="">Mặt bằng mặc định</option>
                    {floorPlans.map((fp) => (
                      <option key={fp.id} value={fp.id}>
                        {fp.name}
                      </option>
                    ))}
                  </select>
                )}

                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => moveGroup(idx, -1)}
                    disabled={idx === 0}
                    className="p-1 rounded hover:bg-zinc-800 text-zinc-400 disabled:opacity-30"
                  >
                    <ArrowUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => moveGroup(idx, 1)}
                    disabled={idx === groups.length - 1}
                    className="p-1 rounded hover:bg-zinc-800 text-zinc-400 disabled:opacity-30"
                  >
                    <ArrowDown className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => removeGroup(group.id)}
                    className="p-1 rounded hover:bg-red-500/20 text-zinc-400 hover:text-red-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 text-xs">
                <label className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 border border-dashed border-zinc-700 text-zinc-300 cursor-pointer">
                  <ImagePlus className="w-3.5 h-3.5 text-amber-300" />
                  <span>Chọn hoặc kéo thả ảnh vào nhóm này ({group.files.length} ảnh)</span>
                  <input
                    type="file"
                    accept="image/*"
                    multiple
                    className="hidden"
                    onChange={(e) => {
                      appendFilesToGroup(group.id, e.target.files);
                      e.target.value = '';
                    }}
                  />
                </label>

                {group.files.length > 0 && (
                  <button
                    type="button"
                    onClick={() => updateGroup(group.id, { files: [] })}
                    className="text-[11px] text-zinc-400 hover:text-red-400"
                  >
                    Xóa danh sách ảnh
                  </button>
                )}
              </div>

              {group.files.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {group.files.slice(0, 12).map((f, fIdx) => (
                    <span
                      key={`${f.name}-${fIdx}`}
                      className="text-[11px] px-2 py-0.5 rounded bg-zinc-800 text-zinc-300 max-w-[180px] truncate"
                    >
                      {f.name}
                    </span>
                  ))}
                  {group.files.length > 12 && (
                    <span className="text-[11px] px-2 py-0.5 rounded bg-zinc-800 text-amber-300">
                      +{group.files.length - 12} ảnh nữa
                    </span>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="px-5 py-3.5 border-t border-zinc-800 bg-zinc-900 flex items-center justify-between gap-3">
          <div className="text-xs text-zinc-400">
            {processing ? (
              <span className="flex items-center gap-2 text-amber-300">
                <Loader2 className="w-4 h-4 animate-spin" />
                {progressText}
              </span>
            ) : (
              <span>
                Tổng cộng: <strong className="text-zinc-200">{groups.length}</strong> phân khu •{' '}
                <strong className="text-zinc-200">{totalImages}</strong> ảnh render
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={processing}
              className="px-4 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-medium"
            >
              Hủy
            </button>
            <button
              type="button"
              onClick={handleGenerate}
              disabled={processing || groups.length === 0}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-300 hover:bg-amber-200 text-zinc-950 text-xs font-semibold disabled:opacity-40 transition"
            >
              <Sparkles className="w-4 h-4" />
              <span>Sinh toàn bộ hồ sơ</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
