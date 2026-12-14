import { ChevronLeft, ChevronRight, Grid3X3, Maximize2, ZoomIn, ZoomOut } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { usePortfolioStore } from '../../store/usePortfolioStore';
import { processAndStoreImage } from '../../utils/imageProcessor';
import { SlideRenderer } from '../slides/SlideRenderer';

interface LiveCanvasProps {
  onToast: (message: string, type?: 'info' | 'success' | 'error') => void;
}

export function LiveCanvas({ onToast }: LiveCanvasProps) {
  const project = usePortfolioStore((s) => s.activeProject);
  const selectedPageId = usePortfolioStore((s) => s.selectedPageId);
  const selectedSlotIndex = usePortfolioStore((s) => s.selectedSlotIndex);
  const selectPage = usePortfolioStore((s) => s.selectPage);
  const selectSlot = usePortfolioStore((s) => s.selectSlot);
  const updateSettings = usePortfolioStore((s) => s.updateSettings);
  const updatePage = usePortfolioStore((s) => s.updatePage);
  const updateSlot = usePortfolioStore((s) => s.updateSlot);
  const assignImageToSlot = usePortfolioStore((s) => s.assignImageToSlot);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const [fitScale, setFitScale] = useState(0.5);
  const [zoomMultiplier, setZoomMultiplier] = useState(1);
  const [showGrid, setShowGrid] = useState(false);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const updateSize = () => {
      const rect = el.getBoundingClientRect();
      const availW = Math.max(rect.width - 56, 200);
      const availH = Math.max(rect.height - 56, 150);
      const scale = Math.min(availW / 1920, availH / 1080);
      setFitScale(scale);
    };

    updateSize();
    const observer = new ResizeObserver(updateSize);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  if (!project) return null;

  const pageIndex = Math.max(
    0,
    project.pages.findIndex((p) => p.id === selectedPageId),
  );
  const currentPage = project.pages[pageIndex];
  if (!currentPage) return null;

  const effectiveScale = fitScale * zoomMultiplier;
  const scaledW = Math.round(1920 * effectiveScale);
  const scaledH = Math.round(1080 * effectiveScale);

  const handleDropFile = async (slotIndex: number, file: File) => {
    try {
      const record = await processAndStoreImage(file, project.id, {
        maxEdge: 2560,
        jpegQuality: 0.92,
      });
      assignImageToSlot(currentPage.id, slotIndex, record.id);
      onToast(`Đã chèn ảnh "${file.name}" vào khung ${slotIndex + 1}`, 'success');
    } catch (err) {
      onToast(`Không thể nạp ảnh: ${(err as Error).message}`, 'error');
    }
  };

  const goPrev = () => {
    if (pageIndex > 0) selectPage(project.pages[pageIndex - 1].id);
  };

  const goNext = () => {
    if (pageIndex < project.pages.length - 1) selectPage(project.pages[pageIndex + 1].id);
  };

  return (
    <main className="flex-1 min-w-0 h-full flex flex-col bg-zinc-950 relative overflow-hidden">
      {/* Main Canvas Viewport */}
      <div
        ref={containerRef}
        className="flex-1 overflow-auto flex items-center justify-center p-6"
        style={{
          backgroundImage:
            'radial-gradient(rgba(255,255,255,0.06) 1px, transparent 1px)',
          backgroundSize: '20px 20px',
        }}
      >
        <div
          className="relative shadow-[0_24px_80px_rgba(0,0,0,0.65)] ring-1 ring-white/10 bg-black shrink-0"
          style={{ width: scaledW, height: scaledH }}
        >
          <div
            style={{
              width: 1920,
              height: 1080,
              transform: `scale(${effectiveScale})`,
              transformOrigin: 'top left',
            }}
          >
            <SlideRenderer
              project={project}
              pageIndex={pageIndex}
              interactive
              selectedSlotIndex={selectedSlotIndex}
              onSelectSlot={selectSlot}
              onDropFile={handleDropFile}
              onPanChange={(slotIdx, offsetX, offsetY) =>
                updateSlot(currentPage.id, slotIdx, { offsetX, offsetY })
              }
              onUpdateSettings={updateSettings}
              onUpdatePage={(patch) => updatePage(currentPage.id, patch)}
            />
          </div>

          {/* Optional Alignment / Rule-of-thirds Grid */}
          {showGrid && (
            <div className="absolute inset-0 pointer-events-none z-20">
              <div className="absolute inset-4 border border-amber-400/40 border-dashed" />
              <div className="absolute left-1/3 top-0 bottom-0 w-px bg-amber-400/30" />
              <div className="absolute left-2/3 top-0 bottom-0 w-px bg-amber-400/30" />
              <div className="absolute top-1/3 left-0 right-0 h-px bg-amber-400/30" />
              <div className="absolute top-2/3 left-0 right-0 h-px bg-amber-400/30" />
            </div>
          )}
        </div>
      </div>

      {/* Bottom Canvas Control Bar */}
      <div className="h-11 shrink-0 border-t border-zinc-800/90 bg-zinc-900/90 px-4 flex items-center justify-between gap-3 text-xs text-zinc-400 select-none overflow-hidden">
        <div className="flex items-center gap-2 min-w-0">
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={goPrev}
              disabled={pageIndex === 0}
              className="p-1 rounded hover:bg-zinc-800 disabled:opacity-30 text-zinc-200"
              title="Trang trước"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <span className="font-mono text-zinc-200 whitespace-nowrap">
              Trang {pageIndex + 1} / {project.pages.length}
            </span>
            <button
              type="button"
              onClick={goNext}
              disabled={pageIndex >= project.pages.length - 1}
              className="p-1 rounded hover:bg-zinc-800 disabled:opacity-30 text-zinc-200"
              title="Trang kế tiếp"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
          <span
            className="hidden 2xl:block text-zinc-500 ml-2 truncate min-w-0"
            title="Mẹo: Nhấp chữ để sửa trực tiếp • Kéo thả ảnh từ máy vào khung • Kéo chuột trong khung để căn tâm ảnh"
          >
            Mẹo: Nhấp chữ để sửa trực tiếp • Kéo thả ảnh từ máy vào khung • Kéo chuột trong khung để căn tâm ảnh
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => setShowGrid((v) => !v)}
            className={`flex items-center gap-1 px-2 py-1 rounded border transition ${
              showGrid
                ? 'bg-amber-300/20 border-amber-300/50 text-amber-200'
                : 'bg-zinc-800/80 border-zinc-700 text-zinc-300 hover:bg-zinc-800'
            }`}
            title="Bật/tắt lưới căn lề"
          >
            <Grid3X3 className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Lưới</span>
          </button>

          <div className="flex items-center gap-0.5 bg-zinc-800/80 border border-zinc-700 rounded px-1 py-0.5">
            <button
              type="button"
              onClick={() => setZoomMultiplier((z) => Math.max(0.5, Math.round((z - 0.15) * 100) / 100))}
              className="p-1 hover:text-zinc-100"
              title="Thu nhỏ"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="w-11 text-center font-mono text-[11px] text-zinc-200">
              {Math.round(zoomMultiplier * 100)}%
            </span>
            <button
              type="button"
              onClick={() => setZoomMultiplier((z) => Math.min(1.8, Math.round((z + 0.15) * 100) / 100))}
              className="p-1 hover:text-zinc-100"
              title="Phóng to"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setZoomMultiplier(1)}
              className="p-1 hover:text-zinc-100 border-l border-zinc-700 ml-0.5 pl-1.5"
              title="Vừa khung màn hình (100%)"
            >
              <Maximize2 className="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>
    </main>
  );
}
