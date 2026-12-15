import { getMediaRecord } from '../db/database';
import type { MaterialSwatch } from '../types/portfolio';

const GEMINI_KEY_STORAGE = 'ips_gemini_api_key';

export function getStoredGeminiApiKey(): string {
  try {
    return localStorage.getItem(GEMINI_KEY_STORAGE) || '';
  } catch {
    return '';
  }
}

export function setStoredGeminiApiKey(apiKey: string): void {
  try {
    const trimmed = apiKey.trim();
    if (trimmed) {
      localStorage.setItem(GEMINI_KEY_STORAGE, trimmed);
    } else {
      localStorage.removeItem(GEMINI_KEY_STORAGE);
    }
  } catch {
    // Ignore storage quota / private mode errors
  }
}

function rgbToHex(r: number, g: number, b: number): string {
  const toHex = (n: number) => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, '0');
  return `#${toHex(r)}${toHex(g)}${toHex(b)}`.toUpperCase();
}

function rgbToHsl(r: number, g: number, b: number): { h: number; s: number; l: number } {
  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const l = (max + min) / 2;
  let h = 0;
  let s = 0;

  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    switch (max) {
      case rn:
        h = (gn - bn) / d + (gn < bn ? 6 : 0);
        break;
      case gn:
        h = (bn - rn) / d + 2;
        break;
      case bn:
        h = (rn - gn) / d + 4;
        break;
    }
    h *= 60;
  }

  return { h, s: s * 100, l: l * 100 };
}

export function classifyMaterialTone(r: number, g: number, b: number): string {
  const { h, s, l } = rgbToHsl(r, g, b);
  const chroma = Math.max(r, g, b) - Math.min(r, g, b);

  if (l >= 90 && (s < 18 || chroma < 14)) return 'Trắng sứ';
  if (l >= 80 && (s < 22 || chroma < 18)) return h >= 20 && h <= 60 ? 'Kem sáng' : 'Đá sáng';
  if (l <= 16) return 'Đen mờ';
  if (l <= 28 && (s < 18 || chroma < 16)) return 'Than chì';
  if (s < 12 || chroma < 14) {
    if (l < 48) return 'Xám đá đậm';
    if (l < 70) return 'Xám xi măng';
    return 'Ghi sáng';
  }

  // Warm wood / beige / brass / terracotta hues (10 - 55)
  if (h >= 12 && h <= 52) {
    if (l < 32) return 'Gỗ óc chó';
    if (l < 52) return s > 35 ? 'Gỗ nâu ấm' : 'Gỗ trầm';
    if (l < 72) return s > 38 ? 'Đồng / Vàng cát' : 'Gỗ sồi tự nhiên';
    return 'Be / Vải nỉ ấm';
  }

  if (h > 52 && h <= 80) {
    return l > 65 ? 'Kem vàng' : 'Nẹp vàng ánh kim';
  }
  if (h > 80 && h <= 165) {
    return l < 42 ? 'Xanh rêu đậm' : 'Xanh olive / Cây';
  }
  if (h > 165 && h <= 245) {
    return l < 42 ? 'Xanh navy' : 'Xanh ghi mát';
  }
  if (h > 245 && h <= 330) {
    return 'Tông nhấn trầm';
  }
  // Red / Terracotta
  return l < 45 ? 'Gỗ đỏ / Đá nâu' : 'Đất nung / Nâu cam';
}

function loadImageFromBlob(blob: Blob): Promise<{ img: HTMLImageElement; cleanup: () => void }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => resolve({ img, cleanup: () => URL.revokeObjectURL(url) });
    img.onerror = (err) => {
      URL.revokeObjectURL(url);
      reject(err);
    };
    img.src = url;
  });
}

function colorDistSq(a: [number, number, number], b: [number, number, number]): number {
  const dr = a[0] - b[0];
  const dg = a[1] - b[1];
  const db = a[2] - b[2];
  return dr * dr * 0.3 + dg * dg * 0.59 + db * db * 0.11;
}

/**
 * 100% offline color swatch extractor using quantized histogram + perceptual diversity selection.
 */
export async function extractColorSwatchesFromBlob(
  blob: Blob,
  count = 5,
): Promise<MaterialSwatch[]> {
  const { img, cleanup } = await loadImageFromBlob(blob);
  try {
    const size = 96;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return [];

    ctx.drawImage(img, 0, 0, size, size);
    const { data } = ctx.getImageData(0, 0, size, size);

    // Quantize to 24-step buckets (11^3 max buckets)
    const buckets = new Map<string, { rSum: number; gSum: number; bSum: number; count: number }>();

    for (let i = 0; i < data.length; i += 4) {
      const a = data[i + 3];
      if (a < 128) continue;
      const r = data[i];
      const g = data[i + 1];
      const b = data[i + 2];

      const rq = Math.floor(r / 24);
      const gq = Math.floor(g / 24);
      const bq = Math.floor(b / 24);
      const key = `${rq}-${gq}-${bq}`;
      const entry = buckets.get(key);
      if (entry) {
        entry.rSum += r;
        entry.gSum += g;
        entry.bSum += b;
        entry.count += 1;
      } else {
        buckets.set(key, { rSum: r, gSum: g, bSum: b, count: 1 });
      }
    }

    const candidates = Array.from(buckets.values())
      .sort((a, b) => b.count - a.count)
      .map((entry) => ({
        rgb: [entry.rSum / entry.count, entry.gSum / entry.count, entry.bSum / entry.count] as [
          number,
          number,
          number,
        ],
        count: entry.count,
      }));

    const selected: Array<[number, number, number]> = [];
    const minDistSq = 950; // Perceptually distinct threshold

    for (const c of candidates) {
      if (selected.length >= count) break;
      const tooClose = selected.some((s) => colorDistSq(s, c.rgb) < minDistSq);
      if (!tooClose) {
        selected.push(c.rgb);
      }
    }

    // Fallback if image is very monochromatic
    if (selected.length < Math.min(3, count)) {
      for (const c of candidates) {
        if (selected.length >= Math.min(3, count)) break;
        const tooClose = selected.some((s) => colorDistSq(s, c.rgb) < 250);
        if (!tooClose) selected.push(c.rgb);
      }
    }

    // Sort swatches from darkest to lightest for an architectural moodboard feel
    selected.sort((a, b) => {
      const lumA = 0.299 * a[0] + 0.587 * a[1] + 0.114 * a[2];
      const lumB = 0.299 * b[0] + 0.587 * b[1] + 0.114 * b[2];
      return lumA - lumB;
    });

    return selected.map(([r, g, b]) => ({
      hex: rgbToHex(r, g, b),
      label: classifyMaterialTone(r, g, b),
    }));
  } finally {
    cleanup();
  }
}

export async function extractColorSwatchesFromMediaId(
  mediaId: string,
  count = 5,
): Promise<MaterialSwatch[]> {
  const rec = await getMediaRecord(mediaId);
  if (!rec) return [];
  return extractColorSwatchesFromBlob(rec.thumbBlob ?? rec.blob, count);
}

async function blobToJpegBase64(blob: Blob, maxEdge = 1024): Promise<string> {
  const { img, cleanup } = await loadImageFromBlob(blob);
  try {
    const w = img.naturalWidth || img.width || 1024;
    const h = img.naturalHeight || img.height || 768;
    const scale = Math.min(1, maxEdge / Math.max(w, h, 1));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(w * scale));
    canvas.height = Math.max(1, Math.round(h * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Không thể khởi tạo Canvas');
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL('image/jpeg', 0.85);
    return dataUrl.split(',')[1] || '';
  } finally {
    cleanup();
  }
}

/**
 * Calls Google Gemini Vision API to analyze an interior render image
 * and return a concise Vietnamese material specification note.
 */
export async function analyzeMaterialsWithGemini(
  mediaId: string,
  roomName: string,
  apiKey: string,
): Promise<string> {
  const key = apiKey.trim();
  if (!key) {
    throw new Error('Vui lòng nhập Gemini API Key trong tab Dự án trước khi trích vật liệu bằng AI.');
  }

  const rec = await getMediaRecord(mediaId);
  if (!rec) {
    throw new Error('Không tìm thấy dữ liệu ảnh để phân tích.');
  }

  const base64 = await blobToJpegBase64(rec.blob, 1024);
  const prompt = [
    `Bạn là kiến trúc sư nội thất chuyên nghiệp của studio 3S DECOR.`,
    `Hãy quan sát ảnh phối cảnh 3D không gian "${roomName || 'Nội thất'}" và trích xuất ngắn gọn các vật liệu hoàn thiện chính nhìn thấy trong ảnh (ví dụ: loại gỗ/veneer/melamine, đá ốp/lát, vải/da bọc, kim loại/nẹp trang trí, sàn, hệ đèn).`,
    `Yêu cầu định dạng:`,
    `- Viết bằng tiếng Việt chuẩn chuyên ngành nội thất, súc tích trong đúng 1–2 câu (khoảng 18–35 từ), ngăn cách bằng dấu phẩy.`,
    `- KHÔNG dùng gạch đầu dòng, KHÔNG dùng markdown, KHÔNG giải thích thừa hay mở bài.`,
    `- Ví dụ mẫu: "Gỗ óc chó tự nhiên phủ mờ, đá marble trắng vân mây, sofa bọc vải nỉ be ấm, nẹp inox mạ vàng xước và sàn gỗ kỹ thuật xương cá."`,
  ].join('\n');

  const models = ['gemini-2.5-flash', 'gemini-2.0-flash'];
  let lastError = 'Không thể kết nối Gemini API';

  for (const model of models) {
    const endpoint = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(key)}`;
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        contents: [
          {
            parts: [
              { text: prompt },
              {
                inlineData: {
                  mimeType: 'image/jpeg',
                  data: base64,
                },
              },
            ],
          },
        ],
        generationConfig: {
          temperature: 0.35,
          maxOutputTokens: 160,
        },
      }),
    });

    if (res.ok) {
      const json = (await res.json()) as {
        candidates?: Array<{ content?: { parts?: Array<{ text?: string }> } }>;
      };
      const text = json.candidates?.[0]?.content?.parts
        ?.map((p) => p.text || '')
        .join(' ')
        .replace(/\s+/g, ' ')
        .replace(/^["'•\-*\s]+|["'\s]+$/g, '')
        .trim();
      if (text) return text;
      throw new Error('Gemini không trả về nội dung mô tả vật liệu.');
    }

    const errBody = await res.text().catch(() => '');
    if (res.status === 404) {
      lastError = `Model ${model} không khả dụng (${res.status})`;
      continue;
    }
    if (res.status === 400 || res.status === 401 || res.status === 403) {
      throw new Error('Gemini API Key không hợp lệ hoặc chưa được cấp quyền.');
    }
    if (res.status === 429) {
      throw new Error('Đã vượt giới hạn quota Gemini API. Vui lòng thử lại sau ít phút.');
    }
    lastError = `Lỗi Gemini API (${res.status}): ${errBody.slice(0, 120)}`;
  }

  throw new Error(lastError);
}
