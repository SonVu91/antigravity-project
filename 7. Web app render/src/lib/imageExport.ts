function sanitizeFilenamePart(raw: string): string {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .replace(/[^a-zA-Z0-9_-]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 48);
}

export function buildExportFilename(
  projectName: string,
  roomLabel: string,
  versionNumber: number,
  suffix?: string
): string {
  const proj = sanitizeFilenamePart(projectName || "Cong_Trinh");
  const room = sanitizeFilenamePart(roomLabel || "Noi_That");
  const extra = suffix ? `_${sanitizeFilenamePart(suffix)}` : "";
  return `${proj}_${room}_v${versionNumber}${extra}.png`;
}

export function triggerDataUrlDownload(dataUrl: string, filename: string): void {
  const link = document.createElement("a");
  link.href = dataUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

async function dataUrlToPngBlob(dataUrl: string): Promise<Blob> {
  if (dataUrl.startsWith("data:image/png")) {
    const res = await fetch(dataUrl);
    return res.blob();
  }

  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      const ctx = canvas.getContext("2d");
      if (!ctx) {
        reject(new Error("Không thể khởi tạo Canvas."));
        return;
      }
      ctx.drawImage(img, 0, 0);
      canvas.toBlob((blob) => {
        if (blob) resolve(blob);
        else reject(new Error("Không thể chuyển ảnh sang PNG."));
      }, "image/png");
    };
    img.onerror = () => reject(new Error("Không thể đọc ảnh."));
    img.src = dataUrl;
  });
}

/**
 * Copy ảnh PNG thẳng vào Clipboard trên Secure Context (localhost / HTTPS).
 * Nếu mở bằng IP LAN HTTP (trên iPad/điện thoại) bị trình duyệt chặn ClipboardItem,
 * tự động fallback sang tải file PNG để người dùng không bị kẹt.
 */
export async function copyImageToClipboardOrDownload(
  dataUrl: string,
  fallbackFilename: string
): Promise<{ method: "clipboard" | "download"; message: string }> {
  const canUseClipboard =
    typeof navigator !== "undefined" &&
    typeof window !== "undefined" &&
    window.isSecureContext &&
    Boolean(navigator.clipboard?.write) &&
    typeof ClipboardItem !== "undefined";

  if (canUseClipboard) {
    try {
      const pngBlob = await dataUrlToPngBlob(dataUrl);
      await navigator.clipboard.write([new ClipboardItem({ "image/png": pngBlob })]);
      return {
        method: "clipboard",
        message: "Đã copy ảnh vào Clipboard — chỉ cần Ctrl+V thẳng vào Gemini Pro / Flow!",
      };
    } catch {
      // Fallback sang tải file nếu quyền clipboard bị từ chối
    }
  }

  triggerDataUrlDownload(dataUrl, fallbackFilename);
  return {
    method: "download",
    message:
      "Trình duyệt không hỗ trợ Copy Ảnh trực tiếp (LAN HTTP) — đã tự động tải file PNG thay thế.",
  };
}

function loadImg(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Không thể tải ảnh để ghép Before/After."));
    img.src = src;
  });
}

/**
 * Ghép đôi 1 ảnh Trái / Phải (Before / After) có nhãn rõ ràng để gửi nhanh qua Zalo cho khách.
 */
export async function composeBeforeAfterImage(
  beforeDataUrl: string,
  afterDataUrl: string,
  options: {
    beforeLabel?: string;
    afterLabel?: string;
    projectTitle?: string;
  } = {}
): Promise<string> {
  const [beforeImg, afterImg] = await Promise.all([
    loadImg(beforeDataUrl),
    loadImg(afterDataUrl),
  ]);

  const targetH = Math.min(1200, Math.max(beforeImg.naturalHeight, afterImg.naturalHeight, 720));
  const beforeW = Math.round((beforeImg.naturalWidth / beforeImg.naturalHeight) * targetH);
  const afterW = Math.round((afterImg.naturalWidth / afterImg.naturalHeight) * targetH);
  const gap = 16;
  const headerH = 56;
  const pad = 20;

  const canvas = document.createElement("canvas");
  canvas.width = pad * 2 + beforeW + gap + afterW;
  canvas.height = pad * 2 + headerH + targetH;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Không thể tạo canvas ghép ảnh.");

  ctx.fillStyle = "#0E1013";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // Header bar
  ctx.fillStyle = "#F2EBE1";
  ctx.font = "600 22px system-ui, -apple-system, sans-serif";
  ctx.fillText(
    options.projectTitle
      ? `AI Interior Studio — ${options.projectTitle}`
      : "AI Interior Studio — So sánh Phương án",
    pad,
    pad + 34
  );

  // Draw left & right images
  const imgY = pad + headerH;
  ctx.drawImage(beforeImg, pad, imgY, beforeW, targetH);
  ctx.drawImage(afterImg, pad + beforeW + gap, imgY, afterW, targetH);

  // Badges
  const drawBadge = (text: string, x: number, y: number, accent: string) => {
    ctx.font = "600 18px system-ui, -apple-system, sans-serif";
    const textW = ctx.measureText(text).width;
    const boxW = textW + 28;
    const boxH = 38;
    ctx.fillStyle = "rgba(14, 16, 19, 0.82)";
    ctx.fillRect(x, y, boxW, boxH);
    ctx.fillStyle = accent;
    ctx.fillRect(x, y, 5, boxH);
    ctx.fillStyle = "#F2EBE1";
    ctx.fillText(text, x + 16, y + 25);
  };

  drawBadge(options.beforeLabel || "TRƯỚC (Hiện trạng / 3ds Max)", pad + 16, imgY + 16, "#94A3B8");
  drawBadge(
    options.afterLabel || "SAU (Phương án Render AI)",
    pad + beforeW + gap + 16,
    imgY + 16,
    "#C5A059"
  );

  return canvas.toDataURL("image/png");
}
