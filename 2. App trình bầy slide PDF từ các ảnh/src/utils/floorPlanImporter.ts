import type { FloorPlan } from '../types/portfolio';
import { processAndStoreImage } from './imageProcessor';
import { normalizeSpaces } from './labels';

export interface ImportedFloorPlanItem {
  name: string;
  imageId: string;
}

function stripDiacritics(input: string): string {
  return input
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase();
}

/**
 * Extracts a clean floor plan display name from a filename.
 * e.g. "01_MB_Tang_1.png" -> "MB Tang 1" or "Tầng 1"
 */
export function extractFloorPlanNameFromFile(
  fileName: string,
  pageIndex?: number,
  totalPages?: number,
): string {
  const withoutExt = fileName.replace(/\.[^.]+$/, '');
  const cleaned = normalizeSpaces(
    withoutExt
      .replace(/^\s*\d+\s*[-._)]\s*/u, '')
      .replace(/[_]+/g, ' ')
      .replace(/\s*-\s*/g, ' - '),
  );
  const baseName = cleaned || 'Mặt bằng';
  if (totalPages && totalPages > 1 && pageIndex !== undefined) {
    return `${baseName} - T${pageIndex + 1}`;
  }
  return baseName;
}

/**
 * Detects a canonical floor identifier from Vietnamese/English floor or room labels.
 * Returns e.g. "tang-1", "tang-2", "tret", "lung", "tum", "ham", "mai", or null.
 */
export function detectFloorKey(text: string): string | null {
  if (!text) return null;
  const norm = stripDiacritics(text);

  // Match "tang 1", "tang 2", "lau 1", "floor 2", "level 3", "t1", "t2", "f1", "l2"
  const numbered =
    norm.match(/\b(?:tang|lau|floor|level)\s*0*(\d+)\b/) ||
    norm.match(/(?:^|[\s\-_•.,/()])(?:t|f|l)0*(\d+)(?=$|[\s\-_•.,/()])/);
  if (numbered?.[1]) {
    return `tang-${Number(numbered[1])}`;
  }

  if (/\b(?:tret|ground)\b/.test(norm)) return 'tret';
  if (/\b(?:lung|mezzanine)\b/.test(norm)) return 'lung';
  if (/\b(?:ham|basement)\b/.test(norm)) return 'ham';
  if (/\b(?:tum|attic|san thuong|rooftop)\b/.test(norm)) return 'tum';
  if (/\b(?:mai|roof)\b/.test(norm)) return 'mai';
  return null;
}

/**
 * Finds the best matching floor plan for a room/divider based on floor key or token overlap.
 */
export function findMatchingFloorPlanId(
  textCandidates: Array<string | undefined>,
  floorPlans: FloorPlan[],
): string | undefined {
  if (floorPlans.length === 0) return undefined;

  const combined = textCandidates.filter(Boolean).join(' ');
  const targetKey = detectFloorKey(combined);
  if (targetKey) {
    const byKey = floorPlans.find((fp) => detectFloorKey(fp.name) === targetKey);
    if (byKey) return byKey.id;
  }

  // Fallback: check if floor plan name appears directly inside room/subtitle text
  const normCombined = stripDiacritics(combined);
  if (normCombined.length >= 2) {
    const bySubstring = floorPlans.find((fp) => {
      const normFp = stripDiacritics(fp.name).trim();
      return normFp.length >= 2 && normCombined.includes(normFp);
    });
    if (bySubstring) return bySubstring.id;
  }

  return undefined;
}

export function isPdfFile(file: File): boolean {
  return file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
}

async function renderPdfToPngFiles(file: File, maxPages = 20): Promise<File[]> {
  const pdfjsLib = await import('pdfjs-dist');
  // Configure worker using Vite asset URL resolution
  if (!pdfjsLib.GlobalWorkerOptions.workerSrc) {
    pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
      'pdfjs-dist/build/pdf.worker.min.mjs',
      import.meta.url,
    ).toString();
  }

  const arrayBuffer = await file.arrayBuffer();
  const loadingTask = pdfjsLib.getDocument({ data: arrayBuffer });
  const pdf = await loadingTask.promise;
  const total = Math.min(pdf.numPages, maxPages);
  const results: File[] = [];

  for (let pageNum = 1; pageNum <= total; pageNum++) {
    const page = await pdf.getPage(pageNum);
    const baseViewport = page.getViewport({ scale: 1 });
    const targetMaxEdge = 1800;
    const scale = Math.min(
      3,
      Math.max(1.2, targetMaxEdge / Math.max(baseViewport.width, baseViewport.height, 1)),
    );
    const viewport = page.getViewport({ scale });

    const canvas = document.createElement('canvas');
    canvas.width = Math.round(viewport.width);
    canvas.height = Math.round(viewport.height);
    const ctx = canvas.getContext('2d');
    if (!ctx) continue;

    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    await page.render({
      canvasContext: ctx,
      viewport,
      canvas,
    }).promise;

    const blob = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (b) => (b ? resolve(b) : reject(new Error('Không thể xuất ảnh từ trang PDF'))),
        'image/png',
      );
    });

    const pageName =
      total > 1
        ? `${file.name.replace(/\.pdf$/i, '')}_Trang_${pageNum}.png`
        : `${file.name.replace(/\.pdf$/i, '')}.png`;
    results.push(new File([blob], pageName, { type: 'image/png' }));
  }

  return results;
}

/**
 * Imports one or more image/PDF files as floor plan records.
 */
export async function importFloorPlanFiles(
  files: File[],
  projectId: string,
  onProgress?: (message: string) => void,
): Promise<ImportedFloorPlanItem[]> {
  const imported: ImportedFloorPlanItem[] = [];

  for (const file of files) {
    if (isPdfFile(file)) {
      onProgress?.(`Đang đọc bản vẽ PDF "${file.name}"...`);
      const pageFiles = await renderPdfToPngFiles(file);
      for (let i = 0; i < pageFiles.length; i++) {
        onProgress?.(`Đang lưu mặt bằng ${i + 1}/${pageFiles.length} từ "${file.name}"...`);
        const rec = await processAndStoreImage(pageFiles[i], projectId, {
          maxEdge: 1800,
          preserveTransparency: true,
        });
        imported.push({
          name: extractFloorPlanNameFromFile(file.name, i, pageFiles.length),
          imageId: rec.id,
        });
      }
    } else if (file.type.startsWith('image/') || /\.(jpe?g|png|webp|bmp|svg|avif)$/i.test(file.name)) {
      onProgress?.(`Đang nạp mặt bằng "${file.name}"...`);
      const rec = await processAndStoreImage(file, projectId, {
        maxEdge: 1800,
        preserveTransparency: true,
      });
      imported.push({
        name: extractFloorPlanNameFromFile(file.name),
        imageId: rec.id,
      });
    }
  }

  return imported;
}

/**
 * Imports a single replacement image or PDF (first page) for an existing floor plan.
 */
export async function importFloorPlanReplacement(
  file: File,
  projectId: string,
): Promise<string> {
  if (isPdfFile(file)) {
    const pages = await renderPdfToPngFiles(file, 1);
    if (pages.length === 0) {
      throw new Error('File PDF không có trang hợp lệ.');
    }
    const rec = await processAndStoreImage(pages[0], projectId, {
      maxEdge: 1800,
      preserveTransparency: true,
    });
    return rec.id;
  }

  const rec = await processAndStoreImage(file, projectId, {
    maxEdge: 1800,
    preserveTransparency: true,
  });
  return rec.id;
}
