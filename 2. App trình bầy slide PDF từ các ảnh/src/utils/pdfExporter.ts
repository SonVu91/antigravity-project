import { toJpeg } from 'html-to-image';
import { jsPDF } from 'jspdf';
import type { PdfExportPreset, PdfExportPresetId, PortfolioProject } from '../types/portfolio';
import { buildExportFilename } from './labels';

export const PDF_EXPORT_PRESETS: Record<PdfExportPresetId, PdfExportPreset> = {
  'zalo-hd': {
    id: 'zalo-hd',
    label: 'Gửi Zalo / Xem nhanh (HD 720p)',
    description: '1280 × 720px • Nhẹ, gửi nhanh qua Zalo/Email',
    width: 1280,
    height: 720,
    pixelRatio: 1280 / 1920,
    jpegQuality: 0.82,
  },
  'full-hd': {
    id: 'full-hd',
    label: 'Trình chiếu chuẩn (Full HD 1080p)',
    description: '1920 × 1080px • Sắc nét cho TV, máy chiếu & khách hàng',
    width: 1920,
    height: 1080,
    pixelRatio: 1,
    jpegQuality: 0.91,
  },
  'print-2k': {
    id: 'print-2k',
    label: 'In ấn cao cấp (2K 1440p)',
    description: '2560 × 1440px • Độ phân giải cao cho in hồ sơ A3/A4',
    width: 2560,
    height: 1440,
    pixelRatio: 2560 / 1920,
    jpegQuality: 0.95,
  },
};

export interface PdfExportProgress {
  currentPage: number;
  totalPages: number;
  status: string;
}

function waitForNextFrames(count = 2): Promise<void> {
  return new Promise((resolve) => {
    let remaining = count;
    const step = () => {
      remaining -= 1;
      if (remaining <= 0) resolve();
      else requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

async function waitForImagesLoaded(container: HTMLElement): Promise<void> {
  const imgs = Array.from(container.querySelectorAll('img'));
  await Promise.all(
    imgs.map((img) => {
      if (img.complete && img.naturalWidth > 0) return Promise.resolve();
      return new Promise<void>((resolve) => {
        const done = () => resolve();
        img.addEventListener('load', done, { once: true });
        img.addEventListener('error', done, { once: true });
        setTimeout(done, 4000);
      });
    }),
  );
}

/**
 * Sequential low-memory PDF exporter:
 * Renders one 1920x1080 slide at a time into the offscreen host element,
 * waits for fonts & images, captures as JPEG via html-to-image, appends to jsPDF,
 * and yields between pages to prevent browser tab freezes on 20-50 page decks.
 */
export async function exportPortfolioToPdf(options: {
  project: PortfolioProject;
  presetId: PdfExportPresetId;
  renderPageIntoHost: (pageIndex: number) => Promise<HTMLElement>;
  onProgress: (progress: PdfExportProgress) => void;
  shouldCancel?: () => boolean;
}): Promise<{ fileName: string; cancelled: boolean }> {
  const { project, presetId, renderPageIntoHost, onProgress, shouldCancel } = options;
  const preset = PDF_EXPORT_PRESETS[presetId];
  const totalPages = project.pages.length;

  // 16:9 Landscape in mm (297mm x 167.0625mm)
  const pageWidthMm = 297;
  const pageHeightMm = 167.0625;

  const pdf = new jsPDF({
    orientation: 'landscape',
    unit: 'mm',
    format: [pageWidthMm, pageHeightMm],
    compress: true,
  });

  if (document.fonts?.ready) {
    await document.fonts.ready;
  }

  for (let i = 0; i < totalPages; i++) {
    if (shouldCancel?.()) {
      return { fileName: '', cancelled: true };
    }

    onProgress({
      currentPage: i + 1,
      totalPages,
      status: `Đang kết xuất trang ${i + 1} / ${totalPages}...`,
    });

    const hostEl = await renderPageIntoHost(i);
    await waitForNextFrames(3);
    await waitForImagesLoaded(hostEl);
    await waitForNextFrames(1);

    const dataUrl = await toJpeg(hostEl, {
      width: 1920,
      height: 1080,
      canvasWidth: preset.width,
      canvasHeight: preset.height,
      pixelRatio: preset.pixelRatio,
      quality: preset.jpegQuality,
      backgroundColor: '#1A1A1A',
      cacheBust: false,
    });

    if (i > 0) {
      pdf.addPage([pageWidthMm, pageHeightMm], 'landscape');
    }

    pdf.addImage(dataUrl, 'JPEG', 0, 0, pageWidthMm, pageHeightMm, undefined, 'FAST');

    // Allow GC & UI progress bar repaint between pages
    await waitForNextFrames(1);
  }

  onProgress({
    currentPage: totalPages,
    totalPages,
    status: 'Đang đóng gói và tải xuống file PDF...',
  });

  const fileName = buildExportFilename(
    project.settings.projectName || project.name,
    project.settings.investorName,
    new Date(),
    'pdf',
  );

  pdf.save(fileName);
  return { fileName, cancelled: false };
}
