import { useEffect, useState } from 'react';
import { getMediaRecord, saveMediaRecord } from '../db/database';
import type { MediaRecord } from '../types/portfolio';

export interface ProcessImageOptions {
  maxEdge?: number;
  jpegQuality?: number;
  preserveTransparency?: boolean;
  thumbMaxEdge?: number;
}

function loadBitmapOrImage(blob: Blob): Promise<{ source: CanvasImageSource; width: number; height: number; cleanup: () => void }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      resolve({
        source: img,
        width: img.naturalWidth || img.width,
        height: img.naturalHeight || img.height,
        cleanup: () => URL.revokeObjectURL(url),
      });
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(url);
      reject(err);
    };
    img.src = url;
  });
}

function canvasToBlob(canvas: HTMLCanvasElement, mimeType: string, quality?: number): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (b) => {
        if (b) resolve(b);
        else reject(new Error('Không thể mã hóa ảnh từ canvas'));
      },
      mimeType,
      quality,
    );
  });
}

async function renderResizedBlob(
  source: CanvasImageSource,
  srcW: number,
  srcH: number,
  maxEdge: number,
  mimeType: string,
  quality: number,
): Promise<{ blob: Blob; width: number; height: number }> {
  const scale = Math.min(1, maxEdge / Math.max(srcW, srcH, 1));
  const width = Math.max(1, Math.round(srcW * scale));
  const height = Math.max(1, Math.round(srcH * scale));

  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Không thể khởi tạo Canvas 2D context');

  if (mimeType === 'image/jpeg') {
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, width, height);
  }
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(source, 0, 0, width, height);

  const blob = await canvasToBlob(canvas, mimeType, quality);
  return { blob, width, height };
}

export async function processAndStoreImage(
  file: File,
  projectId: string,
  options: ProcessImageOptions = {},
): Promise<MediaRecord> {
  const {
    maxEdge = 2560,
    jpegQuality = 0.92,
    preserveTransparency = false,
    thumbMaxEdge = 420,
  } = options;

  const isSvg = file.type === 'image/svg+xml' || /\.svg$/i.test(file.name);
  if (isSvg) {
    const id = crypto.randomUUID();
    const record: MediaRecord = {
      id,
      projectId,
      blob: file,
      thumbBlob: file,
      width: 1920,
      height: 1080,
      mimeType: 'image/svg+xml',
      fileName: file.name,
      createdAt: Date.now(),
    };
    await saveMediaRecord(record);
    return record;
  }

  const loaded = await loadBitmapOrImage(file);
  try {
    const keepPng =
      preserveTransparency &&
      (file.type === 'image/png' || file.type === 'image/webp' || /\.png$/i.test(file.name));
    const targetMime = keepPng ? 'image/png' : 'image/jpeg';

    const main = await renderResizedBlob(
      loaded.source,
      loaded.width,
      loaded.height,
      maxEdge,
      targetMime,
      jpegQuality,
    );

    const thumb = await renderResizedBlob(
      loaded.source,
      loaded.width,
      loaded.height,
      thumbMaxEdge,
      keepPng ? 'image/png' : 'image/jpeg',
      0.8,
    );

    const record: MediaRecord = {
      id: crypto.randomUUID(),
      projectId,
      blob: main.blob,
      thumbBlob: thumb.blob,
      width: main.width,
      height: main.height,
      mimeType: targetMime,
      fileName: file.name,
      createdAt: Date.now(),
    };

    await saveMediaRecord(record);
    return record;
  } finally {
    loaded.cleanup();
  }
}

// In-memory ObjectURL cache for smooth rendering across Canvas & Thumbnails
const fullUrlCache = new Map<string, string>();
const thumbUrlCache = new Map<string, string>();

export async function resolveMediaUrl(imageId: string, preferThumb = false): Promise<string | undefined> {
  const cache = preferThumb ? thumbUrlCache : fullUrlCache;
  const cached = cache.get(imageId);
  if (cached) return cached;

  const record = await getMediaRecord(imageId);
  if (!record) return undefined;

  const targetBlob = preferThumb && record.thumbBlob ? record.thumbBlob : record.blob;
  const url = URL.createObjectURL(targetBlob);
  cache.set(imageId, url);
  return url;
}

export function clearMediaUrlCache(): void {
  for (const url of fullUrlCache.values()) URL.revokeObjectURL(url);
  for (const url of thumbUrlCache.values()) URL.revokeObjectURL(url);
  fullUrlCache.clear();
  thumbUrlCache.clear();
}

export function useMediaUrl(imageId?: string, preferThumb = false): string | undefined {
  const cache = preferThumb ? thumbUrlCache : fullUrlCache;
  const [url, setUrl] = useState<string | undefined>(() =>
    imageId ? cache.get(imageId) : undefined,
  );

  useEffect(() => {
    if (!imageId) {
      setUrl(undefined);
      return;
    }
    const existing = cache.get(imageId);
    if (existing) {
      setUrl(existing);
      return;
    }

    let cancelled = false;
    resolveMediaUrl(imageId, preferThumb).then((resolved) => {
      if (!cancelled) setUrl(resolved);
    });
    return () => {
      cancelled = true;
    };
  }, [imageId, preferThumb, cache]);

  return url;
}
