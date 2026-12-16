import crypto from "crypto";

export interface ZaloFilterDecision {
  accepted: boolean;
  dropReason?: "sensitive_otp_bank" | "blacklisted" | "chitchat_noise" | "empty";
}

export interface ZaloTriageResult {
  category: "URGENT" | "TASK" | "DESIGN_BRIEF" | "NOTE";
  priority: "high" | "normal";
  shouldNotifyNow: boolean;
  createActionItem: boolean;
  summary: string;
}

const SENSITIVE_PATTERNS = [
  /\b(otp|ma xac thuc|mã xác thực|mã otp|smart\s*otp|verify\s*code|verification\s*code)\b/i,
  /\b(biến động số dư|bien dong so du|số dư hiện tại|so du hien tai|số dư tk|giao dịch thành công)\b/i,
  /\b(tk\s*\d{4,}|stk\s*\d{4,}|tài khoản\s*\d{4,}).*(vnd|vnđ|\+[\d.,]+|-[\d.,]+)/i,
  /\b(vietcombank|techcombank|mbbank|bidv|vietinbank|vpbank|acb|tpbank|sacombank|agribank)\b.*\b(số dư|giao dịch|otp|chuyển khoản|vnd)\b/i,
  /\b(mật khẩu|mat khau|password|seed\s*phrase|mnemonic|private\s*key|root\.xprv)\b/i,
];

const AD_SPAM_PATTERNS = [
  /\b(khuyến mãi|khuyen mai|giảm giá sốc|voucher|mã giảm giá|ưu đãi độc quyền|quảng cáo|vay tiêu dùng|lãi suất 0%)\b/i,
];

const CHITCHAT_EXACT = new Set([
  "ok",
  "oke",
  "okie",
  "okay",
  "ok anh",
  "ok a",
  "ok em",
  "ok e",
  "ok ạ",
  "dạ",
  "da",
  "dạ anh",
  "dạ vâng",
  "vâng",
  "vang",
  "vâng ạ",
  "ừ",
  "u",
  "uh",
  "uhm",
  "ờ",
  "cảm ơn",
  "cam on",
  "cảm ơn anh",
  "thanks",
  "thank you",
  "tks",
  "ty",
  "haha",
  "hihi",
  "keke",
  "đã xem",
  "[sticker]",
  "[nhãn dán]",
  "[hình ảnh]",
  "[photo]",
  "[audio]",
  "[cuộc gọi nhỡ]",
]);

const URGENT_KEYWORDS = [
  "gấp",
  "khẩn",
  "sửa ngay",
  "hủy ngay",
  "lỗi thi công",
  "sai kích thước",
  "cháy tiến độ",
  "kiểm tra gấp",
  "báo lại ngay",
  "chờ gấp",
];

const TASK_KEYWORDS = [
  "hạn",
  "deadline",
  "giao file",
  "khảo sát",
  "lịch hẹn",
  "họp",
  "sáng mai",
  "chiều nay",
  "ngày mai",
  "tuần này",
  "tuần sau",
  "chốt lịch",
  "nhớ gửi",
  "gửi anh",
  "gửi lại",
  "thanh toán",
  "tạm ứng",
  "nghiệm thu",
  "lắp đặt",
];

const BRIEF_KEYWORDS = [
  "tủ bếp",
  "tu bep",
  "tủ áo",
  "tu ao",
  "kệ tv",
  "kệ tivi",
  "mặt bằng",
  "mat bang",
  "dựng 3d",
  "phối cảnh",
  "kích thước",
  "bổ kỹ thuật",
  "chốt phương án",
  "sửa phương án",
  "đổi vật liệu",
  "báo giá",
  "bao gia",
  "bản vẽ",
  "file cad",
  "file skp",
];

export function verifyZaloIngestAuth(request: Request): boolean {
  const expected = process.env.ZALO_INGEST_TOKEN?.trim();
  if (!expected) return false; // Fail-closed
  const auth = request.headers.get("authorization") || "";
  if (!auth.startsWith("Bearer ")) return false;
  const provided = auth.slice(7).trim();
  const a = Buffer.from(provided);
  const b = Buffer.from(expected);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

export function normalizeZaloText(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

export function computeZaloDedupHash(
  chatTitle: string,
  content: string,
  timestampMs = Date.now(),
): string {
  const bucket5m = Math.floor(timestampMs / (5 * 60 * 1000));
  const raw = `${chatTitle.trim().toLowerCase()}|${normalizeZaloText(content).toLowerCase()}|${bucket5m}`;
  return crypto.createHash("sha256").update(raw).digest("hex").slice(0, 32);
}

export function evaluateZaloPrivacyAndNoise(params: {
  chatTitle: string;
  senderName?: string;
  content: string;
  blacklistPatterns: string[];
}): ZaloFilterDecision {
  const text = normalizeZaloText(params.content);
  if (!text) {
    return { accepted: false, dropReason: "empty" };
  }

  // 1. Hard privacy drop: OTP, bank balance, passwords, seed phrases
  const combined = `${params.chatTitle} ${params.senderName ?? ""} ${text}`;
  for (const p of SENSITIVE_PATTERNS) {
    if (p.test(combined)) {
      return { accepted: false, dropReason: "sensitive_otp_bank" };
    }
  }

  // 2. Blacklist match (chat title or sender name)
  const hay = `${params.chatTitle} ${params.senderName ?? ""}`.toLowerCase();
  for (const pat of params.blacklistPatterns) {
    const cleanPat = pat.trim().toLowerCase();
    if (cleanPat && hay.includes(cleanPat)) {
      return { accepted: false, dropReason: "blacklisted" };
    }
  }

  // 3. Ad / OA spam drop
  for (const ad of AD_SPAM_PATTERNS) {
    if (ad.test(text)) {
      return { accepted: false, dropReason: "chitchat_noise" };
    }
  }

  // 4. Short chitchat / emoji-only noise drop (0-token)
  const lower = text.toLowerCase().replace(/[.!?,~]+$/g, "").trim();
  if (CHITCHAT_EXACT.has(lower)) {
    return { accepted: false, dropReason: "chitchat_noise" };
  }
  const lettersOnly = lower.replace(/[^a-z0-9\u00c0-\u024f\u1e00-\u1eff]/gi, "");
  if (lettersOnly.length < 3) {
    return { accepted: false, dropReason: "chitchat_noise" };
  }

  return { accepted: true };
}

export function classifyZaloMessageFast(params: {
  chatTitle: string;
  senderName?: string;
  content: string;
}): ZaloTriageResult {
  const text = normalizeZaloText(params.content);
  const low = text.toLowerCase();
  const who = params.senderName && params.senderName !== params.chatTitle
    ? `${params.chatTitle} (${params.senderName})`
    : params.chatTitle;
  const snippet = text.length > 140 ? `${text.slice(0, 137)}...` : text;
  const summary = `[${who}] ${snippet}`;

  if (URGENT_KEYWORDS.some((k) => low.includes(k))) {
    return {
      category: "URGENT",
      priority: "high",
      shouldNotifyNow: true,
      createActionItem: true,
      summary,
    };
  }

  if (TASK_KEYWORDS.some((k) => low.includes(k))) {
    return {
      category: "TASK",
      priority: "high",
      shouldNotifyNow: true,
      createActionItem: true,
      summary,
    };
  }

  if (BRIEF_KEYWORDS.some((k) => low.includes(k))) {
    return {
      category: "DESIGN_BRIEF",
      priority: "high",
      shouldNotifyNow: true,
      createActionItem: true,
      summary,
    };
  }

  return {
    category: "NOTE",
    priority: "normal",
    shouldNotifyNow: false,
    createActionItem: false,
    summary,
  };
}
