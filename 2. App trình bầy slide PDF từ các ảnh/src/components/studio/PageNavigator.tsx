import {
  closestCenter,
  DndContext,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { Copy, FolderPlus, GripVertical, Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { usePortfolioStore } from '../../store/usePortfolioStore';
import type { PageType, PortfolioPage, PortfolioProject } from '../../types/portfolio';
import { resolvePageContext } from '../../utils/pageInheritance';
import { SlideRenderer } from '../slides/SlideRenderer';

const PAGE_TYPE_BADGE: Record<PageType, { label: string; className: string }> = {
  cover: { label: 'Bìa', className: 'bg-amber-400/20 text-amber-300 border-amber-400/30' },
  divider: { label: 'Phân khu', className: 'bg-sky-400/20 text-sky-300 border-sky-400/30' },
  content: { label: 'Ảnh', className: 'bg-zinc-700/70 text-zinc-300 border-zinc-600/60' },
};

interface SortablePageItemProps {
  project: PortfolioProject;
  page: PortfolioPage;
  index: number;
  selected: boolean;
  canDelete: boolean;
  onSelect: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
}

function SortablePageItem({
  project,
  page,
  index,
  selected,
  canDelete,
  onSelect,
  onDuplicate,
  onDelete,
}: SortablePageItemProps) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: page.id,
  });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    zIndex: isDragging ? 30 : 1,
    opacity: isDragging ? 0.75 : 1,
  };

  const ctx = resolvePageContext(project.pages, index, project.settings);
  const badge = PAGE_TYPE_BADGE[page.type];
  const caption =
    page.type === 'cover'
      ? project.settings.projectName
      : ctx.roomName || 'Chưa đặt tên';

  // Thumbnail width ~196px => scale factor = 196 / 1920 = 0.10208
  const thumbWidth = 196;
  const thumbScale = thumbWidth / 1920;
  const thumbHeight = Math.round(1080 * thumbScale);

  return (
    <div
      ref={setNodeRef}
      style={style}
      onClick={onSelect}
      className={`group rounded-xl p-2 border transition cursor-pointer ${
        selected
          ? 'bg-zinc-800/95 border-amber-300/80 ring-1 ring-amber-300/40'
          : 'bg-zinc-900/70 border-zinc-800 hover:border-zinc-700 hover:bg-zinc-800/50'
      }`}
    >
      <div className="flex items-center justify-between gap-1 mb-1.5">
        <div className="flex items-center gap-1.5 min-w-0">
          <button
            type="button"
            {...attributes}
            {...listeners}
            onClick={(e) => e.stopPropagation()}
            className="text-zinc-500 hover:text-zinc-300 cursor-grab active:cursor-grabbing p-0.5"
            title="Kéo để đổi vị trí trang"
          >
            <GripVertical className="w-3.5 h-3.5" />
          </button>
          <span className="text-[11px] font-mono text-zinc-400">
            {String(index + 1).padStart(2, '0')}
          </span>
          <span className={`text-[10px] px-1.5 py-0.5 rounded border font-medium ${badge.className}`}>
            {badge.label}
          </span>
        </div>

        <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onDuplicate();
            }}
            title="Nhân bản trang"
            className="p-1 rounded hover:bg-zinc-700 text-zinc-400 hover:text-zinc-100"
          >
            <Copy className="w-3 h-3" />
          </button>
          {canDelete && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onDelete();
              }}
              title="Xóa trang"
              className="p-1 rounded hover:bg-red-500/20 text-zinc-400 hover:text-red-400"
            >
              <Trash2 className="w-3 h-3" />
            </button>
          )}
        </div>
      </div>

      {/* Live 16:9 Scaled Slide Thumbnail */}
      <div
        className="relative rounded-md overflow-hidden border border-zinc-800 bg-zinc-950 mx-auto pointer-events-none"
        style={{ width: thumbWidth, height: thumbHeight }}
      >
        <div
          style={{
            width: 1920,
            height: 1080,
            transform: `scale(${thumbScale})`,
            transformOrigin: 'top left',
          }}
        >
          <SlideRenderer project={project} pageIndex={index} interactive={false} preferThumb />
        </div>
      </div>

      <div className="mt-1.5 text-[11px] text-zinc-300 truncate px-0.5">{caption}</div>
    </div>
  );
}

interface PageNavigatorProps {
  onOpenBatchModal: () => void;
}

export function PageNavigator({ onOpenBatchModal }: PageNavigatorProps) {
  const project = usePortfolioStore((s) => s.activeProject);
  const selectedPageId = usePortfolioStore((s) => s.selectedPageId);
  const selectPage = usePortfolioStore((s) => s.selectPage);
  const addPage = usePortfolioStore((s) => s.addPage);
  const duplicatePage = usePortfolioStore((s) => s.duplicatePage);
  const deletePage = usePortfolioStore((s) => s.deletePage);
  const reorderPages = usePortfolioStore((s) => s.reorderPages);

  const [showAddMenu, setShowAddMenu] = useState(false);

  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: { distance: 5 },
    }),
  );

  if (!project) return null;

  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const oldIndex = project.pages.findIndex((p) => p.id === active.id);
    const newIndex = project.pages.findIndex((p) => p.id === over.id);
    if (oldIndex >= 0 && newIndex >= 0) {
      reorderPages(oldIndex, newIndex);
    }
  };

  return (
    <aside className="w-[244px] shrink-0 border-r border-zinc-800 bg-zinc-900/60 flex flex-col h-full select-none">
      {/* Top Actions */}
      <div className="p-3 border-b border-zinc-800 space-y-2 relative">
        <div className="flex items-center justify-between text-xs text-zinc-400">
          <span className="font-semibold uppercase tracking-wider text-zinc-300">
            Danh sách trang
          </span>
          <span className="font-mono">{project.pages.length} trang</span>
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          <button
            type="button"
            onClick={() => setShowAddMenu((v) => !v)}
            className="flex items-center justify-center gap-1 py-1.5 px-2 rounded-lg bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 text-xs font-medium transition"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Thêm trang</span>
          </button>

          <button
            type="button"
            onClick={onOpenBatchModal}
            className="flex items-center justify-center gap-1 py-1.5 px-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200 text-xs font-medium transition"
            title="Tạo hàng loạt từ thư mục ảnh"
          >
            <FolderPlus className="w-3.5 h-3.5 text-amber-300" />
            <span>Hàng loạt</span>
          </button>
        </div>

        {showAddMenu && (
          <div className="absolute left-3 right-3 top-[86px] z-30 rounded-xl border border-zinc-700 bg-zinc-900 shadow-2xl p-1.5 space-y-1">
            {(
              [
                { type: 'cover', title: 'Trang Bìa Dự Án', desc: 'Tiêu đề, chủ đầu tư, logo' },
                { type: 'divider', title: 'Trang Phân Khu', desc: 'Ngăn cách phòng / tầng' },
                { type: 'content', title: 'Trang Ảnh Phối Cảnh', desc: '1-3 ảnh & mặt bằng định vị' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.type}
                type="button"
                onClick={() => {
                  addPage(opt.type);
                  setShowAddMenu(false);
                }}
                className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-zinc-800 transition"
              >
                <div className="text-xs font-semibold text-zinc-100">{opt.title}</div>
                <div className="text-[10px] text-zinc-400">{opt.desc}</div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Sortable Thumbnail List */}
      <div className="flex-1 overflow-y-auto p-2.5 space-y-2">
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
          <SortableContext
            items={project.pages.map((p) => p.id)}
            strategy={verticalListSortingStrategy}
          >
            {project.pages.map((page, index) => (
              <SortablePageItem
                key={page.id}
                project={project}
                page={page}
                index={index}
                selected={page.id === selectedPageId}
                canDelete={project.pages.length > 1}
                onSelect={() => selectPage(page.id)}
                onDuplicate={() => duplicatePage(page.id)}
                onDelete={() => deletePage(page.id)}
              />
            ))}
          </SortableContext>
        </DndContext>
      </div>
    </aside>
  );
}
