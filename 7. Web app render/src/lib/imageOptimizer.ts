export interface OptimizeImageOptions {
  maxDimension?: number;
  quality?: number;
  mimeType?: "image/webp" | "image/jpeg" | "image/png";
}

function loadImage(dataUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Không thể đọc dữ liệu ảnh."));
    img.src = dataUrl;
  });
}

/**
 * Resize và nén ảnh phía client trước khi gửi API (mặc định max 1600px, WebP/JPEG)
 * để giữ tổng payload < 3MB (tránh lỗi 413 trên Local & Vercel) và tối ưu dung lượng IndexedDB.
 */
export async function optimizeImageDataUrl(
  dataUrl: string,
  options: OptimizeImageOptions = {}
): Promise<string> {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return dataUrl;
  }

  const { maxDimension = 1600, quality = 0.86, mimeType = "image/webp" } = options;

  try {
    const img = await loadImage(dataUrl);
    const { naturalWidth: w, naturalHeight: h } = img;
    if (!w || !h) return dataUrl;

    const scale = Math.min(1, maxDimension / Math.max(w, h));
    const targetW = Math.max(1, Math.round(w * scale));
    const targetH = Math.max(1, Math.round(h * scale));

    const canvas = document.createElement("canvas");
    canvas.width = targetW;
    canvas.height = targetH;
    const ctx = canvas.getContext("2d");
    if (!ctx) return dataUrl;

    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, 0, 0, targetW, targetH);

    let result = canvas.toDataURL(mimeType, quality);
    if (mimeType === "image/webp" && !result.startsWith("data:image/webp")) {
      result = canvas.toDataURL("image/jpeg", quality);
    }

    // Nếu bản nén lớn hơn bản gốc và không cần resize thì giữ bản gốc
    if (scale === 1 && result.length > dataUrl.length) {
      return dataUrl;
    }

    return result;
  } catch {
    return dataUrl;
  }
}

export function estimateBase64Bytes(dataUrl: string): number {
  const commaIdx = dataUrl.indexOf(",");
  const raw = commaIdx >= 0 ? dataUrl.slice(commaIdx + 1) : dataUrl;
  return Math.ceil((raw.length * 3) / 4);
}

export function fileToDataUrl(file: File | Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        resolve(reader.result);
      } else {
        reject(new Error("Không thể đọc tệp ảnh."));
      }
    };
    reader.onerror = () => reject(new Error("Lỗi khi đọc tệp ảnh."));
    reader.readAsDataURL(file);
  });
}
