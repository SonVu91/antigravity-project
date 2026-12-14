import { CheckCircle2, Download, FileText, Loader2, X } from 'lucide-react';
import { useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { usePortfolioStore } from '../../store/usePortfolioStore';
import type { PdfExportPresetId } from '../../types/portfolio';
import { buildExportFilename } from '../../utils/labels';
import {
  exportPortfolioToPdf,
  PDF_EXPORT_PRESETS,
  type PdfExportProgress,
} from '../../utils/pdfExporter';
import { SlideRenderer } from '../slides/SlideRenderer';

interface ExportPdfModalProps {
  open: boolean;
  onClose: () => void;
  onToast: (message: string, type?: 'info' | 'success' | 'error') => void;
}

export function ExportPdfModal({ open, onClose, onToast }: ExportPdfModalProps) {
  const project = usePortfolioStore((s) => s.activeProject);

  const [presetId, setPresetId] = useState<PdfExportPresetId>('full-hd');
  const [exporting, setExporting] = useState(false);
  const [progress, setProgress] = useState<PdfExportProgress | null>(null);
  const [renderPageIndex, setRenderPageIndex] = useState<number | null>(null);
  const [completedFileName, setCompletedFileName] = useState<string | null>(null);

  const cancelFlagRef = useRef(false);
  const hostRef = useRef<HTMLDivElement | null>(null);

  if (!open || !project) return null;

  const previewFileName = buildExportFilename(
    project.settings.projectName || project.name,
    project.settings.investorName,
  );

  const handleStartExport = async () => {
    if (exporting) return;
    cancelFlagRef.current = false;
    setCompletedFileName(null);
    setExporting(true);
    setProgress({
      currentPage: 0,
      totalPages: project.pages.length,
      status: 'Đang chuẩn bị kết xuất font & hình ảnh...',
    });

    try {
      const result = await exportPortfolioToPdf({
        project,
        presetId,
        shouldCancel: () => cancelFlagRef.current,
        onProgress: (p) => setProgress(p),
        renderPageIntoHost: async (pageIndex) => {
          flushSync(() => {
            setRenderPageIndex(pageIndex);
          });
          if (!hostRef.current) {
            throw new Error('Không tìm thấy vùng kết xuất slide');
          }
          return hostRef.current;
        },
      });

      if (result.cancelled) {
        onToast('Đã hủy quá trình xuất PDF', 'info');
      } else {
        setCompletedFileName(result.fileName);
        onToast(`Đã xuất thành công file ${result.fileName}`, 'success');
      }
    } catch (err) {
      console.error('PDF export error:', err);
      const detail = err instanceof Error ? err.message : 'Không thể kết xuất hình ảnh trang slide';
      onToast(`Lỗi xuất PDF: ${detail}`, 'error');
    } finally {
      setExporting(false);
      setRenderPageIndex(null);
    }
  };

  const pct =
    progress && progress.totalPages > 0
      ? Math.round((progress.currentPage / progress.totalPages) * 100)
      : 0;

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-zinc-900 border border-zinc-800 rounded-2xl shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-zinc-800 flex items-center justify-between">
          <h2 className="text-base font-semibold text-zinc-100 flex items-center gap-2">
            <FileText className="w-4 h-4 text-amber-300" />
            <span>Xuất hồ sơ thuyết trình PDF (16:9)</span>
          </h2>
          <button
            type="button"
            onClick={() => {
              if (exporting) {
                cancelFlagRef.current = true;
              } else {
                onClose();
              }
            }}
            className="p-1.5 rounded-lg text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div className="space-y-2">
            <div className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Chọn độ phân giải xuất
            </div>
            {(Object.keys(PDF_EXPORT_PRESETS) as PdfExportPresetId[]).map((id) => {
              const preset = PDF_EXPORT_PRESETS[id];
              const active = presetId === id;
              return (
                <button
                  key={id}
                  type="button"
                  disabled={exporting}
                  onClick={() => setPresetId(id)}
                  className={`w-full p-3 rounded-xl border text-left transition ${
                    active
                      ? 'bg-amber-300/15 border-amber-300/70 text-amber-100'
                      : 'bg-zinc-950/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                  }`}
                >
                  <div className="text-xs font-semibold">{preset.label}</div>
                  <div className="text-[11px] text-zinc-400 mt-0.5">{preset.description}</div>
                </button>
              );
            })}
          </div>

          <div className="rounded-xl bg-zinc-950 border border-zinc-800 p-3 text-xs space-y-1">
            <div className="text-zinc-400">Tên file tự động chuẩn hóa:</div>
            <div className="font-mono text-amber-200 break-all">{previewFileName}</div>
            <div className="text-[11px] text-zinc-500">
              Tổng số trang: {project.pages.length} trang • Khổ giấy 16:9 Landscape (297 × 167 mm)
            </div>
          </div>

          {exporting && progress && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="text-amber-200 flex items-center gap-1.5">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  {progress.status}
                </span>
                <span className="font-mono text-zinc-300">{pct}%</span>
              </div>
              <div className="h-2 rounded-full bg-zinc-800 overflow-hidden">
                <div
                  className="h-full bg-amber-300 transition-all duration-200"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          )}

          {completedFileName && !exporting && (
            <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 p-3 text-xs text-emerald-300 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>Đã hoàn tất xuất PDF: {completedFileName}</span>
            </div>
          )}
        </div>

        <div className="px-5 py-3.5 border-t border-zinc-800 flex items-center justify-end gap-2">
          {exporting ? (
            <button
              type="button"
              onClick={() => {
                cancelFlagRef.current = true;
              }}
              className="px-4 py-2 rounded-lg bg-red-500/20 hover:bg-red-500/30 border border-red-500/40 text-red-200 text-xs font-semibold"
            >
              Dừng xuất
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-medium"
              >
                Đóng
              </button>
              <button
                type="button"
                onClick={handleStartExport}
                className="flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-300 hover:bg-amber-200 text-zinc-950 text-xs font-semibold transition"
              >
                <Download className="w-4 h-4" />
                <span>Bắt đầu xuất PDF</span>
              </button>
            </>
          )}
        </div>
      </div>

      {/* Offscreen 1920x1080 Render Host for html-to-image */}
      {renderPageIndex !== null && (
        <div
          style={{
            position: 'fixed',
            left: -10000,
            top: 0,
            width: 1920,
            height: 1080,
            overflow: 'hidden',
            pointerEvents: 'none',
            zIndex: -1,
          }}
        >
          <div ref={hostRef} style={{ width: 1920, height: 1080 }}>
            <SlideRenderer project={project} pageIndex={renderPageIndex} interactive={false} />
          </div>
        </div>
      )}
    </div>
  );
}
