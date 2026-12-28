import type { PhotoAnnotation } from './schema';

/**
 * Compresses an uploaded/captured image offline to WebP (fallback JPEG)
 * with longest side <= maxDim (default 1600px, ~150-250KB).
 */
export async function compressImageToWebP(
  file: File | Blob,
  maxDim = 1600,
  quality = 0.8
): Promise<Blob> {
  const bitmapUrl = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = reject;
      el.src = bitmapUrl;
    });

    let { width, height } = img;
    if (width > maxDim || height > maxDim) {
      if (width >= height) {
        height = Math.round((height * maxDim) / width);
        width = maxDim;
      } else {
        width = Math.round((width * maxDim) / height);
        height = maxDim;
      }
    }

    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    if (!ctx) return file;
    ctx.drawImage(img, 0, 0, width, height);

    const webp = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob((b) => resolve(b), 'image/webp', quality)
    );
    if (webp && webp.size > 0) return webp;

    const jpeg = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob((b) => resolve(b), 'image/jpeg', quality)
    );
    return jpeg || file;
  } finally {
    URL.revokeObjectURL(bitmapUrl);
  }
}

/**
 * Renders a photo blob + its vector arrow/text annotations onto a JPEG Data URL
 * for crisp PDF A4 embedding without distortion.
 */
export async function renderAnnotatedPhotoDataUrl(
  blob: Blob,
  annotations: PhotoAnnotation[],
  maxWidth = 1000
): Promise<{ dataUrl: string; width: number; height: number }> {
  const url = URL.createObjectURL(blob);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = reject;
      el.src = url;
    });

    const scale = img.width > maxWidth ? maxWidth / img.width : 1;
    const w = Math.round(img.width * scale);
    const h = Math.round(img.height * scale);
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d')!;
    ctx.drawImage(img, 0, 0, w, h);

    for (const ann of annotations) {
      ctx.strokeStyle = ann.color || '#ef4444';
      ctx.fillStyle = ann.color || '#ef4444';
      ctx.lineWidth = Math.max(3, w * 0.005);

      if (ann.kind === 'arrow' && ann.x2 !== undefined && ann.y2 !== undefined) {
        const x1 = ann.x1 * w;
        const y1 = ann.y1 * h;
        const x2 = ann.x2 * w;
        const y2 = ann.y2 * h;
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(x2, y2);
        ctx.stroke();

        const angle = Math.atan2(y2 - y1, x2 - x1);
        const headLen = Math.max(14, w * 0.025);
        ctx.beginPath();
        ctx.moveTo(x2, y2);
        ctx.lineTo(x2 - headLen * Math.cos(angle - Math.PI / 6), y2 - headLen * Math.sin(angle - Math.PI / 6));
        ctx.lineTo(x2 - headLen * Math.cos(angle + Math.PI / 6), y2 - headLen * Math.sin(angle + Math.PI / 6));
        ctx.closePath();
        ctx.fill();
      } else if (ann.kind === 'text' && ann.text) {
        const x = ann.x1 * w;
        const y = ann.y1 * h;
        const fontSize = Math.max(18, Math.round(w * 0.032));
        ctx.font = `bold ${fontSize}px sans-serif`;
        const metrics = ctx.measureText(ann.text);
        ctx.fillStyle = 'rgba(0,0,0,0.65)';
        ctx.fillRect(x - 6, y - fontSize, metrics.width + 12, fontSize + 10);
        ctx.fillStyle = ann.color || '#facc15';
        ctx.fillText(ann.text, x, y);
      }
    }

    return { dataUrl: canvas.toDataURL('image/jpeg', 0.82), width: w, height: h };
  } finally {
    URL.revokeObjectURL(url);
  }
}
