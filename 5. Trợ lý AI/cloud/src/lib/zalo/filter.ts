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

// ---------------------------------------------------------------------------
// Boss Relevance Filtering (Mentions, Group Broadcasts & 30-min Active Thread)
// ---------------------------------------------------------------------------

export const BOSS_SELF_SENDER_LABEL = "Anh Sơn (Bạn)";

const DEFAULT_BOSS_ALIASES = [
  "@sơn",
  "@son",
  "anh sơn",
  "anh son",
  "a sơn",
  "a son",
  "sếp sơn",
  "sep son",
  "sơn ơi",
  "son oi",
  "sơn",
];

const GROUP_BROADCAST_KEYWORDS = [
  "@all",
  "@mọi người",
  "@moi nguoi",
  "mọi người",
  "moi nguoi",
  "cả nhóm",
  "ca nhom",
  "cả nhà",
  "ca nha",
  "anh em",
  "ae ơi",
  "ae oi",
  "team",
  "các bạn",
  "cac ban",
  "mn ơi",
  "mn oi",
];

// Prevent paint-material mentions ("sơn tường", "sơn PU", "sơn bả"...) from triggering bare "sơn"
const PAINT_MATERIAL_REGEX =
  /\b(sơn\s+(tường|bả|pu|inchem|nước|lót|trắng|đen|xám|kem|màu|xịt|tĩnh\s*điện|dầu|bóng|mờ|chống\s*thấm|2k|công\s*nghiệp)|màu\s+sơn|nước\s+sơn|thợ\s+sơn|lớp\s+sơn|bả\s+sơn|mã\s+sơn|son\s+(tuong|ba|pu|inchem|nuoc|lot|trang|den|xit|tinh\s*dien))\b/gi;

export interface BossRelevanceDecision {
  relevant: boolean;
  reason: "from_boss" | "reply_to_boss" | "active_thread" | "direct_mention" | "group_broadcast" | "unrelated";
}

export function getBossAliases(customRaw?: string): string[] {
  const raw = (customRaw ?? process.env.ZALO_BOSS_ALIASES ?? "").trim();
  if (!raw) return DEFAULT_BOSS_ALIASES;
  const parsed = raw
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
  return parsed.length > 0 ? parsed : DEFAULT_BOSS_ALIASES;
}

export function isBossSelfSender(senderName?: string): boolean {
  const s = (senderName || "").trim().toLowerCase();
  return s === "bạn" || s === "ban" || s === "you" || s === BOSS_SELF_SENDER_LABEL.toLowerCase();
}

export function evaluateBossRelevance(params: {
  content: string;
  senderName?: string;
  isFromMe?: boolean;
  replyToMe?: boolean;
  inActiveBossThread?: boolean;
  customAliases?: string;
}): BossRelevanceDecision {
  if (params.isFromMe || isBossSelfSender(params.senderName)) {
    return { relevant: true, reason: "from_boss" };
  }
  if (params.replyToMe) {
    return { relevant: true, reason: "reply_to_boss" };
  }

  const text = normalizeZaloText(params.content);
  const low = text.toLowerCase();

  // 1. Group-wide broadcast (@All, mọi người, cả nhóm, anh em, team...)
  for (const kw of GROUP_BROADCAST_KEYWORDS) {
    if (low.includes(kw)) {
      return { relevant: true, reason: "group_broadcast" };
    }
  }

  // 2. Direct mention / tag of Boss (with paint-material false-positive stripping for bare "sơn")
  const sanitizedForBareSon = low.replace(PAINT_MATERIAL_REGEX, " ");
  const aliases = getBossAliases(params.customAliases);
  for (const alias of aliases) {
    if (alias === "sơn" || alias === "son") {
      // Match bare name only as a whole word after stripping paint phrases
      const re = new RegExp(`(^|[^a-zA-Z0-9\\u00c0-\\u024f\\u1e00-\\u1eff])${alias}($|[^a-zA-Z0-9\\u00c0-\\u024f\\u1e00-\\u1eff])`, "i");
      if (re.test(sanitizedForBareSon)) {
        return { relevant: true, reason: "direct_mention" };
      }
    } else if (low.includes(alias)) {
      return { relevant: true, reason: "direct_mention" };
    }
  }

  // 3. Active conversation window (within 30 min of Boss participating in this group)
  if (params.inActiveBossThread) {
    return { relevant: true, reason: "active_thread" };
  }

  return { relevant: false, reason: "unrelated" };
}

export function filterTranscriptForBossRelevance<
  T extends {
    content: string;
    senderName?: string;
    isFromMe?: boolean;
    replyToMe?: boolean;
    timestampMs?: number;
  },
>(entries: T[], windowMs = 30 * 60 * 1000): { kept: T[]; droppedUnrelated: number } {
  if (entries.length === 0) return { kept: [], droppedUnrelated: 0 };

  const keepFlags = new Array<boolean>(entries.length).fill(false);
  let lastBossIdx = -1;
  let lastBossTs: number | null = null;

  for (let i = 0; i < entries.length; i++) {
    const e = entries[i];
    const fromBoss = Boolean(e.isFromMe) || isBossSelfSender(e.senderName);
    if (fromBoss) {
      lastBossIdx = i;
      lastBossTs = typeof e.timestampMs === "number" ? e.timestampMs : null;
      keepFlags[i] = true;
      // Keep up to 3 preceding messages for conversation context
      for (let prev = Math.max(0, i - 3); prev < i; prev++) {
        keepFlags[prev] = true;
      }
      continue;
    }

    let inActiveThread = false;
    if (lastBossIdx >= 0) {
      if (lastBossTs !== null && typeof e.timestampMs === "number") {
        inActiveThread = e.timestampMs - lastBossTs <= windowMs;
      } else {
        // Fallback when DOM timestamps aren't parsed: up to 15 messages following Boss's message
        inActiveThread = i - lastBossIdx <= 15;
      }
    }

    const decision = evaluateBossRelevance({
      content: e.content,
      senderName: e.senderName,
      isFromMe: false,
      replyToMe: e.replyToMe,
      inActiveBossThread: inActiveThread,
    });

    if (decision.relevant) {
      keepFlags[i] = true;
      if (decision.reason === "reply_to_boss" && i > 0) {
        keepFlags[i - 1] = true;
      }
    }
  }

  const kept = entries.filter((_, i) => keepFlags[i]);
  return { kept, droppedUnrelated: entries.length - kept.length };
}
