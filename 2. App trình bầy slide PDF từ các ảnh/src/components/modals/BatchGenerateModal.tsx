import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  FolderInput,
  ImagePlus,
  Loader2,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { usePortfolioStore, type BatchRoomInput } from '../../store/usePortfolioStore';
import type { ContentLayoutId, PortfolioProject } from '../../types/portfolio';
import { findMatchingFloorPlanId } from '../../utils/floorPlanImporter';
import { groupFilesBySubfolder } from '../../utils/folderParser';
import { processAndStoreImage, resolveMediaUrl } from '../../utils/imageProcessor';

interface DraftFileItem {
  id: string;
  name: string;
  previewUrl: string;
  /** Present for newly selected local files */
  file?: File;
  /** Present for images already stored in the current project */
  existingImageId?: string;
  /** True only if previewUrl was created by this modal via URL.createObjectURL */
  ownsPreviewUrl?: boolean;
}

interface DraftRoomGroup {
  id: string;
  roomName: string;
  floorPlanId?: string;
  contentLayout: ContentLayoutId;
  items: DraftFileItem[];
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

function createDraftItemFromFile(file: File): DraftFileItem {
  return {
    id: crypto.randomUUID(),
    name: file.name,
    file,
    previewUrl: URL.createObjectURL(file),
    ownsPreviewUrl: true,
  };
}

function revokeOwnedItems(items: DraftFileItem[]): void {
  for (const item of items) {
    if (item.ownsPreviewUrl && item.previewUrl) {
      URL.revokeObjectURL(item.previewUrl);
    }
  }
}

async function buildGroupsFromProject(project: PortfolioProject): Promise<DraftRoomGroup[]> {
  const groups: DraftRoomGroup[] = [];
  let current: DraftRoomGroup | null = null;

  for (const page of project.pages) {
    if (page.type === 'cover') continue;

    if (page.type === 'divider') {
      current = {
        id: crypto.randomUUID(),
        roomName: page.roomName || 'KHÔNG GIAN',
        floorPlanId: page.floorPlanId,
        contentLayout: 'content-1',
        items: [],
      };
      groups.push(current);
      continue;
    }

    if (page.type === 'content') {
      if (!current) {
        current = {
          id: crypto.randomUUID(),
          roomName: page.roomName || 'KHÔNG GIAN CHÍNH',
          floorPlanId: page.floorPlanId,
          contentLayout: (page.layoutId as ContentLayoutId) || 'content-1',
          items: [],
        };
        groups.push(current);
      } else if (current.items.length === 0 && page.layoutId.startsWith('content-')) {
        current.contentLayout = page.layoutId as ContentLayoutId;
      }

      for (const slot of page.images) {
        if (!slot.imageId) continue;
        const previewUrl = (await resolveMediaUrl(slot.imageId, true)) || '';
        current.items.push({
          id: crypto.randomUUID(),
          name: slot.caption?.trim() || `Ảnh ${current.items.length + 1}`,
          previewUrl,
          existingImageId: slot.imageId,
          ownsPreviewUrl: false,
        });
      }
    }
  }

  return groups;
}

export function BatchGenerateModal({ open, onClose, onToast }: BatchGenerateModalProps) {
  const project = usePortfolioStore((s) => s.activeProject);
  const applyBatchGenerate = usePortfolioStore((s) => s.applyBatchGenerate);

  const [groups, setGroups] = useState<DraftRoomGroup[]>([]);
  const [loadingExisting, setLoadingExisting] = useState(false);
  const [mode, setMode] = useState<'replace' | 'append'>('replace');
  const [processing, setProcessing] = useState(false);
  const [progressText, setProgressText] = useState('');
  const [replaceTarget, setReplaceTarget] = useState<{ groupId: string; itemId: string } | null>(null);

  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const replaceImageInputRef = useRef<HTMLInputElement | null>(null);
  const groupsRef = useRef(groups);
  groupsRef.current = groups;

  // Populate modal with existing project rooms & images whenever modal opens
  useEffect(() => {
    if (!open || !project) return;
    let cancelled = false;
    setLoadingExisting(true);

    buildGroupsFromProject(project)
      .then((existingGroups) => {
        if (cancelled) return;
        groupsRef.current.forEach((g) => revokeOwnedItems(g.items));
        if (existingGroups.length > 0) {
          setGroups(existingGroups);
        } else {
          setGroups([
            {
              id: crypto.randomUUID(),
              roomName: 'PHÒNG KHÁCH - BẾP',
              floorPlanId: project.settings.floorPlans[0]?.id,
              contentLayout: 'content-1',
              items: [],
            },
            {
              id: crypto.randomUUID(),
              roomName: 'PHÒNG NGỦ MASTER',
              floorPlanId: project.settings.floorPlans[0]?.id,
              contentLayout: 'content-1',
              items: [],
            },
          ]);
        }
        setMode('replace');
      })
      .finally(() => {
        if (!cancelled) setLoadingExisting(false);
      });

    return () => {
      cancelled = true;
    };
  }, [open, project?.id]);

  // Clean up preview ObjectURLs when modal unmounts
  useEffect(() => {
    return () => {
      for (const g of groupsRef.current) {
        revokeOwnedItems(g.items);
      }
    };
  }, []);

  if (!open || !project) return null;

  const floorPlans = project.settings.floorPlans;

  const handlePickParentFolder = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const parsed = groupFilesBySubfolder(Array.from(fileList));
    if (parsed.length === 0) {
      onToast('Không tìm thấy file ảnh hợp lệ trong thư mục đã chọn', 'error');
      return;
    }

    setGroups((prev) => {
      prev.forEach((g) => revokeOwnedItems(g.items));
      return parsed.map((g) => ({
        id: crypto.randomUUID(),
        roomName: g.roomName,
        floorPlanId: findMatchingFloorPlanId([g.roomName], floorPlans) ?? floorPlans[0]?.id,
        contentLayout: 'content-1',
        items: g.files.map(createDraftItemFromFile),
      }));
    });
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
        items: [],
      },
    ]);
  };

  const updateGroup = (id: string, patch: Partial<DraftRoomGroup>) => {
    setGroups((prev) => prev.map((g) => (g.id === id ? { ...g, ...patch } : g)));
  };

  const removeGroup = (id: string) => {
    setGroups((prev) => {
      const target = prev.find((g) => g.id === id);
      if (target) revokeOwnedItems(target.items);
      return prev.filter((g) => g.id !== id);
    });
  };

  const clearGroupImages = (id: string) => {
    setGroups((prev) =>
      prev.map((g) => {
        if (g.id !== id) return g;
        revokeOwnedItems(g.items);
        return { ...g, items: [] };
      }),
    );
  };

  const clearAllImages = () => {
    setGroups((prev) =>
      prev.map((g) => {
        revokeOwnedItems(g.items);
        return { ...g, items: [] };
      }),
    );
    onToast('Đã xóa toàn bộ danh sách ảnh trong hộp thoại', 'info');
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
    const incoming = Array.from(fileList)
      .filter((f) => f.type.startsWith('image/') || /\.(jpe?g|png|webp|bmp|avif)$/i.test(f.name))
      .map(createDraftItemFromFile);
    if (incoming.length === 0) return;
    setGroups((prev) =>
      prev.map((g) => (g.id === id ? { ...g, items: [...g.items, ...incoming] } : g)),
    );
  };

  const removeImageItem = (groupId: string, itemId: string) => {
    setGroups((prev) =>
      prev.map((g) => {
        if (g.id !== groupId) return g;
        const target = g.items.find((it) => it.id === itemId);
        if (target?.ownsPreviewUrl && target.previewUrl) {
          URL.revokeObjectURL(target.previewUrl);
        }
        return { ...g, items: g.items.filter((it) => it.id !== itemId) };
      }),
    );
  };

  const replaceImageItem = (groupId: string, itemId: string, newFile: File) => {
    const replacement = createDraftItemFromFile(newFile);
    setGroups((prev) =>
      prev.map((g) => {
        if (g.id !== groupId) return g;
        return {
          ...g,
          items: g.items.map((it) => {
            if (it.id !== itemId) return it;
            if (it.ownsPreviewUrl && it.previewUrl) {
              URL.revokeObjectURL(it.previewUrl);
            }
            return replacement;
          }),
        };
      }),
    );
    onToast(`Đã thay ảnh "${newFile.name}"`, 'success');
  };

  const moveImageItem = (groupId: string, itemIndex: number, delta: -1 | 1) => {
    setGroups((prev) =>
      prev.map((g) => {
        if (g.id !== groupId) return g;
        const targetIndex = itemIndex + delta;
        if (targetIndex < 0 || targetIndex >= g.items.length) return g;
        const nextItems = [...g.items];
        const [moved] = nextItems.splice(itemIndex, 1);
        nextItems.splice(targetIndex, 0, moved);
        return { ...g, items: nextItems };
      }),
    );
  };

  const handleGenerate = async () => {
    if (groups.length === 0 || processing) return;
    setProcessing(true);
    try {
      const newFilesTotal = groups.reduce(
        (acc, g) => acc + g.items.filter((it) => Boolean(it.file)).length,
        0,
      );
      let processedNew = 0;
      const payload: BatchRoomInput[] = [];

      for (const group of groups) {
        const imageIds: string[] = [];
        for (const item of group.items) {
          if (item.file) {
            processedNew += 1;
            setProgressText(`Đang nén & lưu ảnh mới ${processedNew} / ${newFilesTotal}: ${item.name}`);
            const rec = await processAndStoreImage(item.file, project.id, {
              maxEdge: 2560,
              jpegQuality: 0.92,
            });
            imageIds.push(rec.id);
          } else if (item.existingImageId) {
            imageIds.push(item.existingImageId);
          }
        }
        payload.push({
          roomName: group.roomName,
          floorPlanId: group.floorPlanId,
          contentLayout: group.contentLayout,
          imageIds,
        });
      }

      const totalCount = payload.reduce((acc, g) => acc + g.imageIds.length, 0);
      applyBatchGenerate(payload, mode);
      onToast(`Đã cập nhật hồ sơ cho ${groups.length} phân khu (${totalCount} ảnh)`, 'success');
      onClose();
    } catch (err) {
      onToast(`Lỗi tạo hồ sơ hàng loạt: ${(err as Error).message}`, 'error');
    } finally {
      setProcessing(false);
      setProgressText('');
    }
  };

  const totalImages = groups.reduce((acc, g) => acc + g.items.length, 0);

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-4xl max-h-[90vh] bg-zinc-900 border border-zinc-800 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
        {/* Hidden single-image replacement picker */}
        <input
          ref={replaceImageInputRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file && replaceTarget) {
              replaceImageItem(replaceTarget.groupId, replaceTarget.itemId, file);
            }
            setReplaceTarget(null);
            e.target.value = '';
          }}
        />

        {/* Header */}
        <div className="px-5 py-4 border-b border-zinc-800 flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-zinc-100 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-amber-300" />
              <span>Quản lý & Thêm ảnh hàng loạt (Batch Auto-Generate)</span>
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Tự động nạp danh sách phòng & ảnh hiện tại — bạn có thể xóa lẻ, thay ảnh, đổi thứ tự hoặc chọn thư mục mới.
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
          <div className="flex flex-wrap items-center gap-2">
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

            {totalImages > 0 && (
              <button
                type="button"
                disabled={processing}
                onClick={clearAllImages}
                className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-zinc-900 hover:bg-red-500/15 border border-zinc-700 hover:border-red-500/40 text-zinc-300 hover:text-red-300 text-xs font-medium transition"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Xóa toàn bộ ảnh</span>
              </button>
            )}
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
              <span>Cập nhật hồ sơ (giữ Bìa)</span>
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
          {loadingExisting ? (
            <div className="py-12 flex items-center justify-center gap-2 text-xs text-zinc-400">
              <Loader2 className="w-4 h-4 animate-spin text-amber-300" />
              <span>Đang nạp danh sách ảnh hiện tại...</span>
            </div>
          ) : (
            groups.map((group, idx) => (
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
                      title="Di chuyển nhóm lên"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveGroup(idx, 1)}
                      disabled={idx === groups.length - 1}
                      className="p-1 rounded hover:bg-zinc-800 text-zinc-400 disabled:opacity-30"
                      title="Di chuyển nhóm xuống"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => removeGroup(group.id)}
                      className="p-1 rounded hover:bg-red-500/20 text-zinc-400 hover:text-red-400"
                      title="Xóa nhóm phòng này"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2 text-xs">
                  <label className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 border border-dashed border-zinc-700 text-zinc-300 cursor-pointer">
                    <ImagePlus className="w-3.5 h-3.5 text-amber-300" />
                    <span>Chọn hoặc kéo thả ảnh vào nhóm này ({group.items.length} ảnh)</span>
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

                  {group.items.length > 0 && (
                    <button
                      type="button"
                      disabled={processing}
                      onClick={() => clearGroupImages(group.id)}
                      className="text-[11px] text-zinc-400 hover:text-red-400 flex items-center gap-1"
                    >
                      <Trash2 className="w-3 h-3" />
                      <span>Xóa hết ảnh nhóm này</span>
                    </button>
                  )}
                </div>

                {/* Thumbnail Grid with Per-Image Delete, Replace, and Reorder */}
                {group.items.length > 0 && (
                  <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 gap-2.5 pt-1">
                    {group.items.map((item, itemIdx) => (
                      <div
                        key={item.id}
                        className="group relative rounded-lg border border-zinc-800 bg-zinc-900/90 overflow-hidden flex flex-col"
                      >
                        <div className="relative aspect-[16/10] bg-zinc-950 overflow-hidden">
                          {item.previewUrl ? (
                            <img
                              src={item.previewUrl}
                              alt={item.name}
                              className="w-full h-full object-contain"
                              draggable={false}
                            />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center text-[10px] text-zinc-500">
                              Đang tải...
                            </div>
                          )}

                          {/* Index badge */}
                          <span className="absolute left-1.5 top-1.5 px-1.5 py-0.5 rounded bg-black/75 text-[10px] font-mono text-amber-300">
                            {itemIdx + 1}
                          </span>

                          {/* Quick Delete button */}
                          <button
                            type="button"
                            disabled={processing}
                            onClick={() => removeImageItem(group.id, item.id)}
                            className="absolute right-1.5 top-1.5 p-1 rounded-md bg-black/75 hover:bg-red-600 text-zinc-200 hover:text-white transition"
                            title="Xóa ảnh này"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        {/* Footer: filename + replace & reorder buttons */}
                        <div className="px-2 py-1.5 flex items-center justify-between gap-1 bg-zinc-900 border-t border-zinc-800/80">
                          <span
                            className="text-[10px] text-zinc-300 truncate flex-1 min-w-0"
                            title={item.name}
                          >
                            {item.name}
                          </span>
                          <div className="flex items-center gap-0.5 shrink-0">
                            <button
                              type="button"
                              disabled={processing || itemIdx === 0}
                              onClick={() => moveImageItem(group.id, itemIdx, -1)}
                              className="p-0.5 rounded hover:bg-zinc-800 text-zinc-400 hover:text-zinc-100 disabled:opacity-25"
                              title="Đưa sang trái"
                            >
                              <ChevronLeft className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={processing || itemIdx === group.items.length - 1}
                              onClick={() => moveImageItem(group.id, itemIdx, 1)}
                              className="p-0.5 rounded hover:bg-zinc-800 text-zinc-400 hover:text-zinc-100 disabled:opacity-25"
                              title="Đưa sang phải"
                            >
                              <ChevronRight className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={processing}
                              onClick={() => {
                                setReplaceTarget({ groupId: group.id, itemId: item.id });
                                replaceImageInputRef.current?.click();
                              }}
                              className="p-0.5 rounded hover:bg-amber-300/20 text-zinc-400 hover:text-amber-300"
                              title="Thay ảnh khác vào đúng vị trí này"
                            >
                              <RefreshCw className="w-3 h-3" />
                            </button>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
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
              disabled={processing || loadingExisting || groups.length === 0}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-300 hover:bg-amber-200 text-zinc-950 text-xs font-semibold disabled:opacity-40 transition"
            >
              <Sparkles className="w-4 h-4" />
              <span>Cập nhật hồ sơ</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
