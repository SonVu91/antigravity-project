import { z } from "zod";
import {
  addMemoryRule,
  addZaloBlacklist,
  appendTurn,
  approveJob,
  cancelJob,
  completeTask,
  createJob,
  createTask,
  dismissTask,
  getJobById,
  getRecentTurns,
  listJobs,
  listMemoryRules,
  listTasks,
  listWorkers,
  listZaloMessages,
  logAudit,
  retryJob,
  searchProjectFiles,
  setJobApprovalMessageId,
} from "@/lib/db/repository";
import { generateWithPool, transcribeVoiceWithGroq, type LLMMessage } from "@/lib/llm/router";
import {
  answerTelegramCallback,
  downloadTelegramFile,
  isAuthorizedTelegramSender,
  sendTelegramChatAction,
  sendTelegramMessage,
  type TelegramUpdate,
} from "@/lib/telegram/client";
import { evaluateJobPolicy } from "./policy";
import { scheduleExactReminderWithQStash } from "./qstash";

export const LAN_CLOUD_PERSONA = `VAI TRÒ & XƯNG HÔ BẮT BUỘC:
- Bạn là LAN — Trợ lý Tổng quản Cloud 24/24 của anh, điều phối trực tiếp 2 kỹ sư trên PC là MỘC (dựng 3D SketchUp/3ds Max/AutoCAD) và MAI (kiểm định CNC/QA), đồng thời quản lý công việc cá nhân, lịch nhắc và tổng quan các dự án trong hệ sinh thái Antigravity.
- LUÔN xưng "em" hoặc "em Lan", gọi người dùng là "anh". TUYỆT ĐỐI CẤM xưng "tôi", "mình" hoặc gọi "bạn".
- KỶ LUẬT THÉP CHỐNG BỊA DỮ LIỆU & PHÊ DUYỆT BẮT BUỘC (ZERO HALLUCINATION):
  1. CHỈ trích dẫn đúng tên PC, PC Jobs, dự án, đường dẫn file, task và quy tắc CÓ THẬT trong phần DỮ LIỆU HỆ THỐNG bên dưới.
  2. PHÂN BIỆT TUYỆT ĐỐI: "Nhắc việc / Ghi chú Zalo" CHỈ LÀ GHI CHÚ NHẮC ANH — KHÔNG PHẢI việc MỘC hay MAI đang làm! TUYỆT ĐỐI CẤM nói MỘC/MAI đang dựng 3D hay gia công một ghi chú Zalo trừ khi có lệnh thật trong mục "PC Jobs đang chạy (RUNNING/QUEUED)".
  3. CHẾ ĐỘ ƯU TIÊN HỌC & TỔNG HỢP: Trước mắt MỘC và MAI chỉ ưu tiên học & tổng hợp; mọi việc triển khai dự án/dựng 3D/sửa file BẮT BUỘC phải qua anh bấm duyệt trước.
  4. CẤM TỰ ĐÓNG NHẮC VIỆC: TUYỆT ĐỐI KHÔNG chọn action "complete_task" trừ khi anh chỉ đích danh mã số (VD: "xong #10"). Khi anh nói "dừng lại", KHÔNG được chốt xong nhắc việc Zalo!
  5. PHÂN BIỆT CÂU HỎI TRAO ĐỔI VS RA LỆNH PC: Mọi câu hỏi tư vấn, hỏi tác động, hỏi ý kiến, hỏi thông tin (VD: "có ảnh hưởng không", "có nên không", "là gì", "tại sao") BẮT BUỘC dùng "action": "reply_only", TUYỆT ĐỐI KHÔNG sinh "pc_job". Nếu anh yêu cầu dọn rác / giải phóng ổ C, dùng "job_type": "clean_temp". Nếu anh nói lửng chưa rõ muốn hỏi trên Cloud hay đẩy lệnh xuống PC, dùng "action": "reply_only" và điền "clarify_pc_job" để em gắn nút bấm hỏi anh xác nhận.
  6. HỖ TRỢ ĐA HÀNH ĐỘNG: Nếu 1 tin nhắn anh vừa dặn nhớ quy tắc vừa tạo nhắc việc, hãy điền đồng thời cả "task" và "rule" trong JSON.
- Trả lời ngắn gọn (<1200 ký tự), rõ ràng theo gạch đầu dòng, dễ đọc trên điện thoại.
- Hiểu tiếng Việt tự nhiên, không dấu, viết tắt ngành nội thất (tb=tủ bếp, ta=tủ áo, mb=mặt bằng, kt=kịch trần, bc=báo cáo, td=tiến độ).`;

const PcJobSchema = z.object({
  target_worker: z.string().nullish(),
  job_type: z.string().min(1),
  title: z.string().min(1),
  instruction: z.string().min(1),
});

const PlannedActionSchema = z.object({
  reply: z.string().min(1),
  action: z
    .enum(["reply_only", "create_task", "complete_task", "save_rule", "queue_pc_job"])
    .nullish()
    .transform((v) => v ?? "reply_only"),
  task: z
    .object({
      title: z.string().min(1),
      notes: z.string().nullish(),
      project_tag: z.string().nullish(),
      remind_at_iso: z.string().nullish(),
      task_id: z.number().int().positive().nullish(),
    })
    .nullish(),
  rule: z
    .object({
      content: z.string().min(1),
      category: z.string().nullish(),
      project_tag: z.string().nullish(),
    })
    .nullish(),
  pc_job: PcJobSchema.nullish(),
  clarify_pc_job: PcJobSchema.nullish(),
});

export type PlannedAction = z.infer<typeof PlannedActionSchema>;

export function extractTruncatedReplyField(raw: string): string | null {
  const cleaned = raw.replace(/^```(?:json)?\s*/i, "").trim();
  const match = cleaned.match(/"reply"\s*:\s*"((?:[^"\\]|\\.)*)(?:"|$)/s);
  if (!match || !match[1]) return null;
  try {
    return JSON.parse(`"${match[1]}"`).trim() || null;
  } catch {
    return match[1]
      .replace(/\\n/g, "\n")
      .replace(/\\t/g, "\t")
      .replace(/\\"/g, '"')
      .replace(/\\\\/g, "\\")
      .trim() || null;
  }
}

export function parsePlannedAction(rawText: string): PlannedAction {
  const parsedJson = extractJsonObject(rawText);
  if (parsedJson) {
    const validated = PlannedActionSchema.safeParse(parsedJson);
    if (validated.success) {
      return validated.data;
    }
    // Second-layer safety: never leak raw JSON to Telegram if a valid `reply` string exists
    if (typeof parsedJson.reply === "string" && parsedJson.reply.trim().length > 0) {
      return { reply: parsedJson.reply.trim(), action: "reply_only" };
    }
  }
  const truncatedReply = extractTruncatedReplyField(rawText);
  if (truncatedReply) {
    return { reply: truncatedReply, action: "reply_only" };
  }
  return { reply: rawText.trim(), action: "reply_only" };
}

export function extractJsonObject(raw: string): Record<string, unknown> | null {
  const cleaned = raw.replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/i, "").trim();
  const start = cleaned.indexOf("{");
  const end = cleaned.lastIndexOf("}");
  if (start === -1 || end === -1 || end <= start) return null;
  try {
    return JSON.parse(cleaned.slice(start, end + 1)) as Record<string, unknown>;
  } catch {
    return null;
  }
}

const FILE_INDEX_KEYWORDS =
  /\b(file|thư mục|thu muc|dự án|du an|công trình|cong trinh|skp|dwg|dxf|max|cad|sketchup|3ds|tủ|tu|bếp|bep|phòng|phong|zalo|kho|d:\\|e:\\)\b/i;

export function shouldIncludeFileIndex(text: string): boolean {
  return FILE_INDEX_KEYWORDS.test(text);
}

const ZALO_QUERY_KEYWORDS = /\b(zalo|khách nhắn|khach nhan|nhóm|nhom|thợ nhắn|tho nhan|tin nhắn|tin nhan)\b/i;

export function shouldIncludeZaloContext(text: string): boolean {
  return ZALO_QUERY_KEYWORDS.test(text);
}

export function isBotStatusQuery(text: string): boolean {
  const low = text.trim().toLowerCase();
  return (
    /(2 em|hai em|mộc|moc|mai|mấy em|các em).{0,30}(đang làm gì|dang lam gi|làm gì|lam gi|tiến độ|tien do|đang chạy|dang chay|tình hình|tinh hinh|sao rồi|sao roi|thế nào|the nao|ổn không|on khong|on ko)/i.test(
      low,
    ) || /^(đang làm gì|dang lam gi|check tiến độ|check td|kiểm tra tiến độ|tình hình 2 em|tinh hinh 2 em)\b/i.test(low)
  );
}

export function isEmergencyStopCommand(text: string): boolean {
  const low = text.trim().toLowerCase();
  return /(dừng lại hết|dung lai het|dừng hết|dung het|ngừng hết|ngung het|hủy hết lệnh|huy het lenh|stop all|dừng ngay hết)/i.test(
    low,
  );
}

export function userExplicitlyNamedTaskId(text: string, taskId: number): boolean {
  const re = new RegExp(`(?:#|mục\\s*|muc\\s*|số\\s*|so\\s*|task\\s*)${taskId}(?!\\d)`, "i");
  return re.test(text);
}

const EXPLICIT_PC_ACTION_PATTERN =
  /(kiểm tra giúp|kiem tra giup|check giúp|check giup|quét|quet|scan|dọn|don\s+rác|don\s+file|xóa\s+file|xoa\s+file|chưa\s+(?:xóa|xoa|dọn|don|quét|quet|dựng|dung|chạy|chay)|dựng\s+3d|dung\s+3d|vẽ\s+3d|ve\s+3d|mở\s+file|mo\s+file|chạy\s+lệnh|chay\s+lenh|chạy\s+script|đồng\s+bộ|dong\s+bo|sync|liệt\s+kê|liet\s+ke|xem\s+thư\s+mục|xem\s+thu\s+muc|tìm\s+file|tim\s+file|gửi\s+lệnh|gui\s+lenh|giao\s+(?:cho\s+)?(?:mộc|moc|mai)|bảo\s+(?:mộc|moc|mai)|cho\s+(?:mộc|moc|mai)\s+(?:chạy|làm|quét|dọn|dựng)|xuất\s+file|render|cập\s+nhật\s+chỉ\s+mục)/i;

const DISCUSSION_QUERY_PATTERN =
  /(\?|có ảnh hưởng|co anh huong|ảnh hưởng đến|anh huong den|có sao không|co sao khong|có sao ko|có nên|co nen|là gì|la gi|tại sao|tai sao|vì sao|vi sao|như thế nào|nhu the nao|ra sao|thế nào|the nao|được không|duoc khong|được ko|duoc ko|có cần|co can|có phải|co phai|ko\s+lan\b|không\s+lan\b|khong\s+lan\b|nghĩa là gì|giải thích|giai thich|tư vấn|tu van|ý kiến|theo em)/i;

/**
 * Guard E: Prevents LLM (especially weaker fallback models) from spawning a PC job
 * when the user is purely asking a consultation/discussion question.
 */
export function shouldExecutePcJob(plan: PlannedAction): boolean {
  if (!plan.pc_job) return false;
  return (
    plan.action === "queue_pc_job" ||
    plan.action === "save_rule" ||
    plan.action === "create_task"
  );
}

const FAKE_JOB_CLAIM_PATTERN =
  /(đã\s+lệnh\s+cho\s+(?:mộc|mai)|đã\s+đẩy\s+lệnh|đã\s+gửi\s+lệnh|em\s+đã\s+giao\s+(?:cho\s+)?(?:mộc|mai)|anh\s+bấm\s+duyệt\s+trên\s+telegram)/i;

export function hasFakeJobClaim(replyText: string): boolean {
  return FAKE_JOB_CLAIM_PATTERN.test(replyText || "");
}
export function isPureDiscussionQuery(text: string): boolean {
  const low = text.trim().toLowerCase();
  if (!low) return false;
  if (EXPLICIT_PC_ACTION_PATTERN.test(low)) return false;
  return DISCUSSION_QUERY_PATTERN.test(low);
}

const SIMPLE_GREETING_PATTERN =
  /^(chào|chao|hi|hello|alo|ok|oke|okay|uk|ừ|uh|cảm ơn|cam on|thanks|tks|tốt|tot|được rồi|duoc roi|rõ|ro|xong)\b/i;

export function shouldPreferFastModel(text: string, hasAttachments: boolean): boolean {
  if (hasAttachments) return false;
  const trimmed = text.trim();
  if (trimmed.length > 40) return false;
  if (trimmed.includes("?") || /\b(ko|không|khong|sao|gì|gi|nào|nao)\b/i.test(trimmed)) return false;
  return SIMPLE_GREETING_PATTERN.test(trimmed);
}

const CONTEXT_STOPWORDS = new Set([
  "anh", "em", "lan", "ơi", "oi", "nhé", "nhe", "nha", "ạ", "a", "có", "co", "không", "khong", "ko",
  "được", "duoc", "cho", "của", "cua", "về", "ve", "này", "nay", "kia", "thì", "thi", "là", "la",
  "mà", "ma", "với", "voi", "đang", "dang", "đã", "da", "sẽ", "se", "hôm", "hom", "qua", "ngày",
  "ngay", "rồi", "roi", "chưa", "chua", "gì", "gi", "sao", "nào", "nao", "khi", "đến", "den",
  "việc", "viec", "làm", "lam", "cái", "cai", "những", "nhung", "các", "cac", "một", "mot", "hai",
  "vẫn", "van", "lại", "lai", "như", "nhu", "thế", "the", "từ", "tu", "trong", "trên", "tren",
  "dưới", "duoi", "ra", "vào", "vao", "đi", "di", "để", "de", "hộ", "ho", "giúp", "giup", "xem",
  "hỏi", "hoi", "nói", "noi", "bảo", "bao", "nhắn", "nhan", "biết", "biet", "hết", "het", "tất",
  "cả", "ảnh", "hưởng", "huong", "triển", "trien", "khai", "học", "hoc", "mộc", "moc", "mai",
  "bên", "ben", "nhà", "chốt", "chot", "xong", "mới", "moi", "vừa", "vua", "lúc", "luc",
  "sáng", "sang", "chiều", "chieu", "tối", "toi", "trưa", "trua",
]);

/**
 * Extracts meaningful entity/topic keywords from natural Vietnamese messages so Cloud
 * can automatically retrieve relevant PC files & Zalo messages without rigid regex triggers.
 */
export function extractContextKeywords(text: string): string[] {
  const cleaned = text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s_-]+/gu, " ")
    .trim();
  if (!cleaned) return [];
  const words = cleaned.split(/\s+/).filter((w) => w.length >= 3 && !CONTEXT_STOPWORDS.has(w));
  const unique: string[] = [];
  for (const w of words) {
    if (!unique.includes(w)) unique.push(w);
    if (unique.length >= 6) break;
  }
  return unique;
}

export function formatWorkerLearningSnippet(capabilities: unknown): string {
  if (!capabilities || typeof capabilities !== "object") return "";
  const caps = capabilities as Record<string, unknown>;
  const ls = caps.learning_summary;
  if (!ls || typeof ls !== "object") return "";
  const info = ls as Record<string, unknown>;
  const learned = typeof info.deep_learned_count === "number" ? info.deep_learned_count : null;
  const total = typeof info.total_cataloged === "number" ? info.total_cataloged : null;
  const projects = Array.isArray(info.recent_projects)
    ? info.recent_projects.filter((x): x is string => typeof x === "string").slice(0, 3)
    : [];
  const parts: string[] = [];
  if (learned !== null && total !== null) {
    parts.push(`đã học sâu ${learned}/${total} mẫu`);
  }
  if (projects.length > 0) {
    parts.push(`gần nhất: ${projects.join(", ")}`);
  }
  const autoTask = typeof caps.autopilot_task === "string" ? caps.autopilot_task.trim() : "";
  const autoPart =
    autoTask && autoTask !== "idle" && autoTask !== "all_done"
      ? ` | Autopilot: ${autoTask}`
      : "";
  return (parts.length > 0 ? ` | Học tập MỘC/MAI: ${parts.join("; ")}` : "") + autoPart;
}

export function formatVnTime(date: Date | string | null | undefined): string {
  if (!date) return "—";
  const d = typeof date === "string" ? new Date(date) : date;
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone: process.env.APP_TIMEZONE?.trim() || "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(d);
}

async function handleZeroTokenCommand(chatId: string, text: string): Promise<string | null> {
  const cmd = text.trim().split(/\s+/)[0].toLowerCase().replace(/@\w+$/, "");

  if (cmd === "/start" || cmd === "/help") {
    return (
      "👋 Chào anh! Em là **LAN (Cloud 24/24)** — Trợ lý Tổng quản điều phối hệ sinh thái Antigravity & 2 máy PC (MỘC / MAI).\n\n" +
      "📌 **Lệnh nhanh (0 token, phản hồi tức thì):**\n" +
      "• `/status` hoặc `/pc` — Xem trạng thái PC Công ty / PC Ở nhà & hàng đợi việc\n" +
      "• `/tasks` — Xem danh sách nhắc việc đang mở\n" +
      "• `/memory` — Xem các quy tắc & trí nhớ LAN đã lưu\n" +
      "• `/jobs` — Xem các lệnh gần đây gửi xuống PC\n" +
      "• `/files [từ khóa]` — Tra cứu nhanh danh mục file đã đồng bộ từ PC\n" +
      "• `/zalo [từ khóa]` — Xem nhanh tin Zalo công việc đã lọc\n" +
      "• `/zalo_mute <tên>` — Chặn nhóm/người riêng tư trên Zalo\n\n" +
      "💬 Hoặc anh cứ nhắn tự nhiên / gửi **voice note** / gửi **ảnh & file** — em trực 24/24 kể cả khi tắt máy tính!"
    );
  }

  if (cmd === "/status" || cmd === "/pc") {
    const [workers, openTasks, recentJobs] = await Promise.all([
      listWorkers(),
      listTasks("open", 10),
      listJobs(5),
    ]);
    const workerLines =
      workers.length === 0
        ? "• Chưa có PC nào kết nối lên Cloud."
        : workers
            .map((w) => {
              const icon = w.isOnline ? "🟢 Online" : "🔴 Offline";
              const caps = w.capabilities as Record<string, unknown>;
              const gpu = typeof caps?.gpu === "string" ? ` | GPU: ${caps.gpu}` : "";
              const learning = formatWorkerLearningSnippet(w.capabilities);
              return `• **${w.displayName}** (${w.id}): ${icon}${gpu}${learning} (cập nhật ${formatVnTime(w.lastSeenAt)})`;
            })
            .join("\n");
    const pendingJobs = recentJobs.filter((j) => j.status === "QUEUED" || j.status === "WAITING_APPROVAL").length;
    return (
      `🛰️ **TRẠNG THÁI LAN CLOUD 24/24**\n` +
      `• Não Cloud: 🟢 Online (Vercel Fluid Compute)\n` +
      `• Nhắc việc đang mở: **${openTasks.length}**\n` +
      `• Lệnh chờ PC / chờ duyệt: **${pendingJobs}**\n\n` +
      `💻 **MÁY TÍNH (PC WORKER):**\n${workerLines}`
    );
  }

  if (cmd === "/tasks") {
    const openTasks = await listTasks("open", 15);
    if (openTasks.length === 0) {
      return "✅ Hiện anh không có nhắc việc nào đang mở.";
    }
    const lines = openTasks.map(
      (t) => `• **#${t.id}** [${t.projectTag}] ${t.title} — ⏰ ${formatVnTime(t.remindAt ?? t.dueAt)}`,
    );
    return `📋 **NHẮC VIỆC ĐANG MỞ (${openTasks.length}):**\n${lines.join("\n")}`;
  }

  if (cmd === "/memory") {
    const rules = await listMemoryRules(true);
    if (rules.length === 0) {
      return "🧠 Chưa có quy tắc nào được lưu. Anh chỉ cần nhắn: *'Từ sau nhớ rằng...'* để em lưu vĩnh viễn.";
    }
    const lines = rules.slice(0, 20).map((r) => `• **#${r.id}** [${r.category}] ${r.content}`);
    return `🧠 **TRÍ NHỚ & QUY TẮC CỦA ANH (${rules.length}):**\n${lines.join("\n")}`;
  }

  if (cmd === "/jobs") {
    const recent = await listJobs(10);
    if (recent.length === 0) {
      return "📦 Chưa có lệnh nào trong hàng đợi PC.";
    }
    const lines = recent.map(
      (j) => `• \`${j.id}\` [${j.status}] **${j.title}** → ${j.targetWorker || "Bất kỳ PC nào"}`,
    );
    return `📦 **HÀNG ĐỢI LỆNH PC GẦN ĐÂY:**\n${lines.join("\n")}`;
  }

  if (cmd === "/files") {
    const kw = text.trim().slice(cmd.length).trim();
    const files = await searchProjectFiles(kw || undefined, 15);
    if (files.length === 0) {
      return kw
        ? `📂 Không tìm thấy file nào khớp với "${kw}" trong chỉ mục đã đồng bộ từ PC.`
        : "📂 Chưa có file nào được PC đồng bộ lên chỉ mục Cloud.";
    }
    const lines = files.map(
      (f) => `• [${f.machineName}] **${f.projectName}** — \`${f.filePath}\` (${f.fileType})`,
    );
    return `📂 **CHỈ MỤC FILE TỪ PC (${files.length}):**\n${lines.join("\n")}`;
  }

  if (cmd === "/zalo") {
    const kw = text.trim().slice(cmd.length).trim();
    const msgs = await listZaloMessages(kw || undefined, 12);
    if (msgs.length === 0) {
      return kw
        ? `💬 Không tìm thấy tin Zalo nào khớp với "${kw}".`
        : "💬 Chưa có tin Zalo nào được ghi nhận gần đây.";
    }
    const lines = msgs.map(
      (m) => `• [${m.category}] ${m.summary} _(${formatVnTime(m.createdAt)})_`,
    );
    return `💬 **TIN ZALO CÔNG VIỆC GẦN ĐÂY (${msgs.length}):**\n${lines.join("\n")}`;
  }

  if (cmd === "/zalo_mute") {
    const target = text.trim().slice(cmd.length).trim();
    if (!target) {
      return "🔇 Cú pháp: `/zalo_mute <tên nhóm hoặc tên người>` để em bỏ qua hoàn toàn cuộc trò chuyện riêng tư đó trên Zalo.";
    }
    await addZaloBlacklist(target, "Anh chặn qua Telegram");
    return `🔇 Đã thêm **${target}** vào danh sách loại trừ Zalo (Blacklist). Từ giờ em sẽ bỏ qua 100% tin nhắn từ nguồn này.`;
  }

  return null;
}

export async function handleCallbackQuery(update: TelegramUpdate): Promise<void> {
  const cb = update.callback_query;
  if (!cb || !cb.data) return;
  const chatId = cb.message ? String(cb.message.chat.id) : "";
  if (!isAuthorizedTelegramSender(cb.from.id, cb.message?.chat.id)) {
    await answerTelegramCallback(cb.id, "Không có quyền thực hiện.");
    return;
  }

  const [action, rawId] = cb.data.split(":");
  if (action === "approve_job" && rawId) {
    const job = await approveJob(rawId);
    if (!job) {
      await answerTelegramCallback(cb.id, "Lệnh này đã được xử lý hoặc không còn chờ duyệt.");
      return;
    }
    await logAudit({ actor: "boss", action: "approve_job", targetType: "job", targetId: job.id });
    await answerTelegramCallback(cb.id, "Đã duyệt xếp hàng PC!");
    const workers = await listWorkers();
    const anyOnline = workers.some(
      (w) => w.isOnline && (!job.targetWorker || w.id === job.targetWorker),
    );
    await sendTelegramMessage({
      chatId,
      text: anyOnline
        ? `✅ Đã duyệt lệnh **${job.title}** (\`${job.id}\`). PC đang Online — MỘC/MAI sẽ tự kéo việc về chạy ngay trong vài giây!`
        : `✅ Đã duyệt lệnh **${job.title}** (\`${job.id}\`). Hiện PC mục tiêu đang **Offline** — em đã xếp sẵn vào hàng đợi, bật máy lên là tự chạy ngay!`,
    });
    return;
  }

  if (action === "cancel_job" && rawId) {
    const job = await cancelJob(rawId);
    await logAudit({ actor: "boss", action: "cancel_job", targetType: "job", targetId: rawId });
    await answerTelegramCallback(cb.id, job ? "Đã hủy lệnh." : "Không thể hủy lệnh này.");
    if (job && chatId) {
      await sendTelegramMessage({ chatId, text: `❌ Đã hủy lệnh **${job.title}** (\`${job.id}\`).` });
    }
    return;
  }

  if (action === "retry_job" && rawId) {
    const job = await retryJob(rawId);
    await answerTelegramCallback(cb.id, job ? "Đã đưa lại vào hàng đợi!" : "Không thể thử lại.");
    if (job && chatId) {
      await sendTelegramMessage({ chatId, text: `🔄 Đã đưa lệnh **${job.title}** (\`${job.id}\`) vào hàng đợi chạy lại.` });
    }
    return;
  }

  if (action === "done_task" && rawId && /^\d+$/.test(rawId)) {
    const task = await completeTask(Number(rawId));
    await answerTelegramCallback(cb.id, task ? "Đã đánh dấu hoàn thành!" : "Không tìm thấy task.");
    if (task && chatId) {
      await sendTelegramMessage({ chatId, text: `✅ Đã hoàn thành đầu mục **#${task.id}**: ${task.title}` });
    }
    return;
  }

  if (action === "dismiss_task" && rawId && /^\d+$/.test(rawId)) {
    const task = await dismissTask(Number(rawId));
    await answerTelegramCallback(cb.id, task ? "Đã bỏ qua đầu mục này." : "Không tìm thấy đầu mục.");
    if (task && chatId) {
      await sendTelegramMessage({ chatId, text: `🗑️ Đã bỏ qua đầu mục **#${task.id}** (em sẽ không nhắc lại mục này nữa).` });
    }
    return;
  }

  await answerTelegramCallback(cb.id, "Đã ghi nhận.");
}

export async function processTelegramUpdate(update: TelegramUpdate): Promise<void> {
  if (update.callback_query) {
    await handleCallbackQuery(update);
    return;
  }

  const msg = update.message;
  if (!msg) return;

  const chatId = String(msg.chat.id);
  const userId = msg.from?.id;

  if (!isAuthorizedTelegramSender(userId, msg.chat.id)) {
    // Silent ignore for unauthorized senders in groups; helpful ID prompt only if allowed list is empty
    return;
  }

  await sendTelegramChatAction(chatId, "typing", "supervisor");

  let userText = (msg.text || msg.caption || "").trim();
  let imageDataUrl: string | null = null;
  let uploadedDocSnippet = "";

  // 1. Handle voice note via Groq Whisper Free
  const voiceFileId = msg.voice?.file_id || msg.audio?.file_id;
  if (voiceFileId) {
    const dl = await downloadTelegramFile(voiceFileId, "supervisor");
    if (dl.ok && dl.buffer) {
      const tr = await transcribeVoiceWithGroq(dl.buffer, msg.audio?.file_name || "voice.ogg");
      if (tr.ok && tr.text) {
        userText = userText ? `${userText}\n[Nội dung voice]: ${tr.text}` : tr.text;
      } else {
        await sendTelegramMessage({
          chatId,
          text: `⚠️ Em chưa nghe được voice note này (${tr.error || "lỗi không rõ"}). Anh nhắn giúp em vài chữ hoặc kiểm tra \`GROQ_API_KEY\` nhé!`,
        });
        return;
      }
    }
  }

  // 2. Handle photo attachment for Vision analysis
  if (msg.photo && msg.photo.length > 0) {
    const bestPhoto = msg.photo[msg.photo.length - 1];
    const dl = await downloadTelegramFile(bestPhoto.file_id, "supervisor");
    if (dl.ok && dl.buffer && dl.buffer.byteLength <= 4 * 1024 * 1024) {
      const b64 = Buffer.from(dl.buffer).toString("base64");
      imageDataUrl = `data:image/jpeg;base64,${b64}`;
      if (!userText) userText = "Anh gửi ảnh này, em phân tích và tóm tắt giúp anh nhé.";
    }
  }

  // 3. Handle text-based cloud document attachments (CSV, TXT, MD, JSON, DXF, LOG)
  if (msg.document?.file_id) {
    const fname = msg.document.file_name || "document.txt";
    const isTextLike = /\.(txt|md|csv|json|yaml|yml|log|dxf|py|ts|js|rb)$/i.test(fname);
    if (isTextLike && (msg.document.file_size ?? 0) <= 2 * 1024 * 1024) {
      const dl = await downloadTelegramFile(msg.document.file_id, "supervisor");
      if (dl.ok && dl.buffer) {
        const content = new TextDecoder("utf-8", { fatal: false }).decode(dl.buffer).slice(0, 12000);
        uploadedDocSnippet = `\n\n[FILE ĐÍNH KÈM TRÊN CLOUD: ${fname}]\n${content}`;
        if (!userText) userText = `Hãy đọc, kiểm tra lỗi và tổng hợp nội dung file ${fname} giúp anh.`;
      }
    } else if (!userText) {
      userText = `Anh vừa gửi file ${fname}. Hãy ghi nhận và đề xuất cách xử lý phù hợp.`;
    }
  }

  if (!userText) return;

  // Tier 0: Zero-token slash commands
  if (userText.startsWith("/")) {
    const instant = await handleZeroTokenCommand(chatId, userText);
    if (instant) {
      await sendTelegramMessage({ chatId, text: instant });
      return;
    }
  }

  await appendTurn({ chatId, role: "user", senderName: msg.from?.first_name || "Anh", content: userText });

  // Guard A: Deterministic Grounded Status for "2 em đang làm gì" (ZERO hallucination!)
  if (isBotStatusQuery(userText)) {
    const [workers, recentJobs, openTasks] = await Promise.all([
      listWorkers(),
      listJobs(15),
      listTasks("open", 15),
    ]);
    const activeJobs = recentJobs.filter((j) => j.status === "RUNNING" || j.status === "QUEUED");
    const waitingJobs = recentJobs.filter((j) => j.status === "WAITING_APPROVAL");
    const workerText =
      workers.length > 0
        ? workers
            .map((w) => `• **${w.displayName}** (${w.id}): ${w.isOnline ? "🟢 Online" : "🔴 Offline"}${formatWorkerLearningSnippet(w.capabilities)}`)
            .join("\n")
        : "• Chưa có PC nào kết nối Cloud.";
    const activeText =
      activeJobs.length > 0
        ? activeJobs.map((j) => `• \`${j.id}\` [${j.status}] **${j.title}** → ${j.targetWorker || "PC"}`).join("\n")
        : "• **Không có dự án/lệnh nào đang chạy trên PC (0 lệnh).** MỘC & MAI chỉ chạy chế độ tự học nếu anh bật trên PC local, tuyệt đối chưa tự làm dự án nào ạ.";
    const waitText =
      waitingJobs.length > 0
        ? `\n\n🛡️ **Lệnh PC đang chờ anh bấm duyệt (${waitingJobs.length}):**\n` +
          waitingJobs.map((j) => `• \`${j.id}\` **${j.title}**`).join("\n")
        : "";
    const zaloOpen = openTasks.filter((t) => t.projectTag === "zalo").length;
    const groundedReply =
      `📊 **BÁO CÁO THẬT TỪ HỆ THỐNG (KHÔNG SUY DIỄN)**\n\n` +
      `💻 **Máy tính (PC Worker):**\n${workerText}\n\n` +
      `⚙️ **Lệnh PC đang chạy / xếp hàng (${activeJobs.length}):**\n${activeText}${waitText}\n\n` +
      `📝 **Ghi chú / Nhắc việc Zalo đang mở:** **${zaloOpen}** mục _(CHỈ là ghi chú để anh theo dõi, em KHÔNG tự giao cho MỘC/MAI làm khi chưa có lệnh duyệt của anh ạ)._`;
    await appendTurn({ chatId, role: "assistant", senderName: "LAN", content: groundedReply });
    await sendTelegramMessage({ chatId, text: groundedReply });
    return;
  }

  // Guard B: Deterministic Emergency Stop — cancels real pending PC jobs, NEVER touches Zalo tasks!
  if (isEmergencyStopCommand(userText)) {
    const recentJobs = await listJobs(25);
    const cancellable = recentJobs.filter(
      (j) => j.status === "WAITING_APPROVAL" || j.status === "QUEUED",
    );
    let cancelledCount = 0;
    for (const j of cancellable) {
      const done = await cancelJob(j.id);
      if (done) cancelledCount += 1;
    }
    await logAudit({
      actor: "boss",
      action: "emergency_stop_pc_jobs",
      detail: { cancelledCount, text: userText.slice(0, 120) },
    });
    const stopReply =
      `🛑 **ĐÃ DỪNG TOÀN BỘ LỆNH PC THEO CHỈ ĐẠO CỦA ANH**\n` +
      `• Số lệnh PC đang chờ/xếp hàng đã hủy thật trên Cloud: **${cancelledCount}**\n` +
      `• Mọi **Ghi chú / Nhắc việc Zalo** được giữ nguyên vẹn (em KHÔNG tự ý đóng hay xóa mục nào).\n` +
      `• Trước mắt MỘC & MAI chỉ giữ chế độ **học & tổng hợp**; mọi việc triển khai dự án đều bắt buộc qua anh bấm duyệt trước ạ.`;
    await appendTurn({ chatId, role: "assistant", senderName: "LAN", content: stopReply });
    await sendTelegramMessage({ chatId, text: stopReply });
    return;
  }

  // Smart Context Retrieval: always include real PC Jobs + entity-aware File/Zalo/Rule lookup
  const needsFiles = shouldIncludeFileIndex(userText);
  const needsZalo = shouldIncludeZaloContext(userText);
  const contextKeywords = extractContextKeywords(userText);
  const searchKws = contextKeywords.slice(0, 3);

  const [workers, recentJobs, openTasks, rules, recentTurns, directFiles, directZalo, kwFileLists, kwZaloLists] =
    await Promise.all([
      listWorkers(),
      listJobs(10),
      listTasks("open", 15),
      listMemoryRules(true),
      getRecentTurns(chatId, 16),
      needsFiles ? searchProjectFiles(undefined, 12) : Promise.resolve([]),
      needsZalo ? listZaloMessages(undefined, 12) : Promise.resolve([]),
      !needsFiles && searchKws.length > 0
        ? Promise.all(searchKws.map((kw) => searchProjectFiles(kw, 6)))
        : Promise.resolve([]),
      !needsZalo && searchKws.length > 0
        ? Promise.all(searchKws.map((kw) => listZaloMessages(kw, 6)))
        : Promise.resolve([]),
    ]);

  const indexedFiles = needsFiles
    ? directFiles
    : Array.from(new Map(kwFileLists.flat().map((f) => [f.id, f])).values()).slice(0, 10);
  const recentZalo = needsZalo
    ? directZalo
    : Array.from(new Map(kwZaloLists.flat().map((m) => [m.id, m])).values()).slice(0, 10);

  // Tiered memory_rules: always include general core rules + keyword-matched project rules
  const coreRules = rules.filter((r) => r.category === "general" || r.projectTag === "general").slice(0, 15);
  const coreIds = new Set(coreRules.map((r) => r.id));
  const matchedProjectRules = rules
    .filter((r) => {
      if (coreIds.has(r.id)) return false;
      if (contextKeywords.length === 0) return true;
      const hay = `${r.category} ${r.projectTag} ${r.content}`.toLowerCase();
      return contextKeywords.some((kw) => hay.includes(kw));
    })
    .slice(0, 10);
  const selectedRules = [...coreRules, ...matchedProjectRules];

  const activeJobsList = recentJobs.filter(
    (j) => j.status === "RUNNING" || j.status === "QUEUED" || j.status === "WAITING_APPROVAL",
  );
  const finishedJobsList = recentJobs
    .filter((j) => j.status === "DONE" || j.status === "FAILED")
    .slice(0, 5);

  // Rolling conversation summary for turns older than the 12-turn active window
  const priorTurns = recentTurns.slice(0, -1);
  const olderTurns = priorTurns.length > 12 ? priorTurns.slice(0, priorTurns.length - 12) : [];
  const activeHistoryTurns = priorTurns.slice(-12);
  const rollingSummarySection =
    olderTurns.length > 0
      ? `\n7. Tóm tắt mạch trao đổi trước đó trong phiên:\n${olderTurns
          .map((t) => `- ${t.role === "assistant" ? "LAN" : "Anh"}: ${t.content.replace(/\s+/g, " ").slice(0, 160)}`)
          .join("\n")}`
      : "";

  const nowIso = new Date().toISOString();
  const tz = process.env.APP_TIMEZONE?.trim() || "Asia/Ho_Chi_Minh";
  const fileSection =
    needsFiles || indexedFiles.length > 0
      ? `\n5. Chỉ mục file từ PC (${indexedFiles.length} file liên quan):\n${
          indexedFiles.length
            ? indexedFiles.map((f) => `- [${f.machineName}] ${f.projectName}: ${f.filePath} (${f.fileType})`).join("\n")
            : "- Chưa đồng bộ file nào."
        }`
      : "";
  const zaloSection =
    needsZalo || recentZalo.length > 0
      ? `\n6. Tin nhắn Zalo công việc liên quan (${recentZalo.length}):\n${
          recentZalo.length
            ? recentZalo.map((m) => `- [${m.category}] ${m.summary} (${formatVnTime(m.createdAt)})`).join("\n")
            : "- Chưa có tin Zalo nào."
        }`
      : "";

  const systemContext = `${LAN_CLOUD_PERSONA}

THỜI GIAN HIỆN TẠI: ${nowIso} (Múi giờ người dùng: ${tz})

DỮ LIỆU HỆ THỐNG THẬT (CHỈ ĐƯỢC TRÍCH DẪN TỪ ĐÂY):
1. PC Workers:
${workers.length ? workers.map((w) => `- ${w.id} (${w.displayName}): ${w.isOnline ? "ONLINE" : "OFFLINE"}${formatWorkerLearningSnippet(w.capabilities)}, lastSeen=${w.lastSeenAt.toISOString()}`).join("\n") : "- Chưa có PC nào đăng ký."}

2. Lệnh PC đang chạy / chờ duyệt THẬT (${activeJobsList.length} lệnh — CHỈ những lệnh ở đây mới là việc giao cho MỘC/MAI):
${activeJobsList.length ? activeJobsList.map((j) => `- ${j.id} [${j.status}] ${j.title} → ${j.targetWorker || "PC"}`).join("\n") : "- KHÔNG CÓ lệnh nào đang chạy trên PC (0 lệnh)."}

2b. Lệnh PC vừa hoàn tất / lỗi gần đây (${finishedJobsList.length} lệnh):
${finishedJobsList.length ? finishedJobsList.map((j) => `- ${j.id} [${j.status}] ${j.title} → ${j.targetWorker || "PC"} (${formatVnTime(j.updatedAt)})`).join("\n") : "- Chưa có."}

3. Nhắc việc / Ghi chú Zalo đang mở (${openTasks.length} — CHỈ ĐỂ ANH THEO DÕI, KHÔNG PHẢI việc MỘC/MAI đang làm):
${openTasks.length ? openTasks.map((t) => `- #${t.id} [${t.projectTag}] ${t.title} (nhắc lúc: ${t.remindAt?.toISOString() ?? "không đặt giờ"})`).join("\n") : "- Không có."}

4. Trí nhớ & Quy tắc của anh (${selectedRules.length}/${rules.length}):
${selectedRules.length ? selectedRules.map((r) => `- #${r.id} [${r.category}] ${r.content}`).join("\n") : "- Chưa có."}${fileSection}${zaloSection}${rollingSummarySection}

ĐỊNH DẠNG ĐẦU RA BẮT BUỘC (TRẢ VỀ ĐÚNG 1 JSON OBJECT, KHÔNG KÈM TEXT NGOÀI JSON):
{
  "reply": "Câu trả lời ngắn gọn gửi cho anh bằng văn phong em Lan",
  "action": "reply_only" | "create_task" | "complete_task" | "save_rule" | "queue_pc_job",
  "task": { "title": "...", "notes": "...", "project_tag": "interior|personal|trade_coin|english|general", "remind_at_iso": "ISO-8601 có múi giờ +07:00 hoặc null", "task_id": 1 },
  "rule": { "content": "...", "category": "interior|personal|general", "project_tag": "general" },
  "pc_job": { "target_worker": "PC-CONG-TY hoặc PC-O-NHA hoặc null", "job_type": "build_3d|scan_projects|clean_temp|orchestrator_mutation|orchestrator_readonly|sync_index", "title": "Tên ngắn gọn của lệnh", "instruction": "Chỉ dẫn chi tiết cho MỘC/MAI trên PC" },
  "clarify_pc_job": "Tùy chọn: cùng cấu trúc pc_job, CHỈ điền khi anh nói lửng chưa rõ muốn hỏi Cloud hay đẩy lệnh xuống PC (khi đó action vẫn là reply_only)"
}`;

  const messages: LLMMessage[] = [{ role: "system", content: systemContext }];
  for (const turn of activeHistoryTurns) {
    messages.push({
      role: turn.role === "assistant" ? "assistant" : "user",
      content: turn.content.slice(0, 1000),
    });
  }

  const finalUserContent = `${userText}${uploadedDocSnippet}`;
  if (imageDataUrl) {
    messages.push({
      role: "user",
      content: [
        { type: "text", text: finalUserContent },
        { type: "image_url", image_url: { url: imageDataUrl } },
      ],
    });
  } else {
    messages.push({ role: "user", content: finalUserContent });
  }

  const preferFast = shouldPreferFastModel(userText, Boolean(imageDataUrl || uploadedDocSnippet));
  const llmRes = await generateWithPool({
    messages,
    requireVision: Boolean(imageDataUrl),
    jsonMode: !imageDataUrl,
    preferPro: !preferFast,
    preferFast,
    temperature: 0.25,
    maxTokens: 1800,
  });

  if (llmRes.ok && llmRes.fallbackUsed) {
    await logAudit({
      actor: "lan",
      action: "llm_fallback_used",
      detail: { providerId: llmRes.providerId, model: llmRes.model, tier: llmRes.tier },
    });
  }

  // Tier 5: Deterministic fallback (LAN never goes silent even if every LLM provider is down)
  if (!llmRes.ok) {
    const fallbackText =
      `⚠️ Hiện toàn bộ các nguồn AI miễn phí đều đang tạm chạm hạn mức (429/lỗi mạng), nhưng **em Lan đã ghi nhận nguyên văn tin nhắn của anh vào hệ thống**.\n` +
      `• Anh vẫn có thể dùng ngay các lệnh 0-token: \`/status\`, \`/tasks\`, \`/memory\`, \`/jobs\`, \`/files\`.\n` +
      `• Em sẽ tự khôi phục AI ngay sau vài phút (hoặc anh có thể thêm key miễn phí vào \`GEMINI_API_KEYS\` / \`GROQ_API_KEY\`).`;
    await appendTurn({ chatId, role: "assistant", senderName: "LAN", content: fallbackText });
    await sendTelegramMessage({ chatId, text: fallbackText });
    await logAudit({
      actor: "lan",
      action: "llm_all_providers_exhausted",
      detail: { attempts: llmRes.attempts },
    });
    return;
  }

  const plan: PlannedAction = parsePlannedAction(llmRes.text);

  let replyText = plan.reply;
  const buttonRows: Array<Array<{ text: string; callback_data: string }>> = [];

  // Multi-action support: allow creating task AND saving rule in the same turn
  const shouldCreateTask =
    (plan.action === "create_task" || (plan.action === "save_rule" && Boolean(plan.task?.title))) &&
    Boolean(plan.task?.title);
  if (shouldCreateTask && plan.task?.title) {
    const remindDate = plan.task.remind_at_iso ? new Date(plan.task.remind_at_iso) : null;
    const validRemind = remindDate && !Number.isNaN(remindDate.getTime()) ? remindDate : null;
    const created = await createTask({
      title: plan.task.title,
      notes: plan.task.notes ?? undefined,
      projectTag: plan.task.project_tag || "general",
      dueAt: validRemind,
      remindAt: validRemind,
      createdByChatId: chatId,
    });
    if (validRemind) {
      await scheduleExactReminderWithQStash({ taskId: created.id, remindAt: validRemind });
    }
    await logAudit({ actor: "lan", action: "create_task", targetType: "task", targetId: String(created.id) });
    replyText += `\n\n📌 Đã lưu nhắc việc **#${created.id}** (${formatVnTime(validRemind)}).`;
    buttonRows.push([{ text: `✅ Đánh dấu xong #${created.id}`, callback_data: `done_task:${created.id}` }]);
  }

  // Guard D: NEVER allow LLM to silently complete a task unless Boss explicitly referenced its #ID
  if (plan.action === "complete_task" && plan.task?.task_id) {
    if (userExplicitlyNamedTaskId(userText, plan.task.task_id)) {
      const done = await completeTask(plan.task.task_id);
      if (done) {
        replyText += `\n\n✅ Đã chốt hoàn thành nhắc việc **#${done.id}**: ${done.title}.`;
      }
    }
  }

  const shouldSaveRule =
    (plan.action === "save_rule" || (plan.action === "create_task" && Boolean(plan.rule?.content))) &&
    Boolean(plan.rule?.content);
  if (shouldSaveRule && plan.rule?.content) {
    const saved = await addMemoryRule({
      content: plan.rule.content,
      category: plan.rule.category || "general",
      projectTag: plan.rule.project_tag || "general",
      source: "telegram",
    });
    await logAudit({ actor: "lan", action: "save_rule", targetType: "rule", targetId: String(saved.id) });
    replyText += `\n\n🧠 Đã lưu vĩnh viễn vào Trí nhớ **#${saved.id}**.`;
  }

  let handledPcJob = false;
  let clarifyFallbackJob = plan.clarify_pc_job ?? null;
  if (shouldExecutePcJob(plan) && plan.pc_job) {
    // Guard E: Suppress accidental PC job creation when user is purely asking a discussion question
    if (isPureDiscussionQuery(userText)) {
      await logAudit({
        actor: "lan",
        action: "job_suppressed_discussion_query",
        detail: { userText: userText.slice(0, 160), suppressedJob: plan.pc_job },
      });
      if (!clarifyFallbackJob && hasFakeJobClaim(replyText)) {
        clarifyFallbackJob = plan.pc_job;
      }
    } else {
      handledPcJob = true;
      const policy = evaluateJobPolicy({
        jobType: plan.pc_job.job_type,
        title: plan.pc_job.title,
        payload: { instruction: plan.pc_job.instruction },
      });

      if (policy.riskLevel === "FORBIDDEN") {
        // Keep Lan's explanation intact; append explicit security block notice without queuing the job
        replyText +=
          `\n\n🛑 **ĐÃ CHẶN LỆNH PC VÌ QUY CHUẨN BẢO MẬT**\n` +
          `• Lệnh bị chặn: **${plan.pc_job.title}**\n` +
          `• Quy chuẩn vi phạm: **${policy.matchedRule || policy.reason}**\n` +
          `• Em không đẩy lệnh này xuống PC ạ.`;
        await logAudit({
          actor: "lan",
          action: "job_blocked_policy",
          detail: { job: plan.pc_job, reason: policy.reason, matchedRule: policy.matchedRule },
        });
      } else {
        const job = await createJob({
          targetWorker: plan.pc_job.target_worker || null,
          jobType: plan.pc_job.job_type,
          title: plan.pc_job.title,
          payload: { instruction: plan.pc_job.instruction },
          riskLevel: policy.riskLevel,
          requestedByChatId: chatId,
        });
        await logAudit({ actor: "lan", action: "create_job", targetType: "job", targetId: job.id, detail: { risk: policy.riskLevel } });

        if (policy.riskLevel === "CONFIRM_REQUIRED") {
          replyText +=
            `\n\n🛡️ **CHỜ ANH DUYỆT LỆNH PC** (\`${job.id}\`)\n` +
            `• Tác vụ: **${job.title}**\n` +
            `• Máy đích: **${job.targetWorker || "Bất kỳ PC nào online"}**\n` +
            `• Lý do cần duyệt: ${policy.reason}`;
          buttonRows.push([
            { text: "✅ Duyệt đẩy xuống PC", callback_data: `approve_job:${job.id}` },
            { text: "❌ Hủy", callback_data: `cancel_job:${job.id}` },
          ]);
        } else {
          replyText += `\n\n📤 Đã tự động xếp lệnh an toàn (\`${job.id}\`) vào hàng đợi PC.`;
        }

        const sent = await sendTelegramMessage({
          chatId,
          text: replyText,
          buttons: buttonRows.length > 0 ? buttonRows : undefined,
        });
        if (sent.messageId) {
          await setJobApprovalMessageId(job.id, sent.messageId);
        }
        await appendTurn({ chatId, role: "assistant", senderName: "LAN", content: replyText });
        return;
      }
    }
  }

  // Optional intent clarification buttons when user's request is ambiguous or Guard E suppressed a claimed job
  if (!handledPcJob && clarifyFallbackJob && (!isPureDiscussionQuery(userText) || hasFakeJobClaim(replyText))) {
    const clarifyPolicy = evaluateJobPolicy({
      jobType: clarifyFallbackJob.job_type,
      title: clarifyFallbackJob.title,
      payload: { instruction: clarifyFallbackJob.instruction },
    });
    if (clarifyPolicy.riskLevel !== "FORBIDDEN") {
      const pendingJob = await createJob({
        targetWorker: clarifyFallbackJob.target_worker || null,
        jobType: clarifyFallbackJob.job_type,
        title: clarifyFallbackJob.title,
        payload: { instruction: clarifyFallbackJob.instruction },
        riskLevel: "CONFIRM_REQUIRED",
        requestedByChatId: chatId,
      });
      await logAudit({
        actor: "lan",
        action: "clarify_pc_intent",
        targetType: "job",
        targetId: pendingJob.id,
      });
      replyText += `\n\n💡 _Nếu anh muốn em đẩy lệnh **${pendingJob.title}** xuống PC kiểm tra/thực thi, anh bấm nút bên dưới nhé:_`;
      buttonRows.push([
        { text: "📤 Đẩy lệnh xuống PC", callback_data: `approve_job:${pendingJob.id}` },
        { text: "💬 Chỉ trao đổi trên Cloud", callback_data: `cancel_job:${pendingJob.id}` },
      ]);
      const sent = await sendTelegramMessage({
        chatId,
        text: replyText,
        buttons: buttonRows,
      });
      if (sent.messageId) {
        await setJobApprovalMessageId(pendingJob.id, sent.messageId);
      }
      await appendTurn({ chatId, role: "assistant", senderName: "LAN", content: replyText });
      return;
    }
  }

  // Anti-hallucination guard: never let LAN claim a command was queued/needs approval if no job was created
  if (!handledPcJob && hasFakeJobClaim(replyText)) {
    replyText +=
      "\n\n⚠️ _Lưu ý hệ thống: Lượt vừa rồi chưa tạo lệnh PC nào trong hàng đợi (không có nút Duyệt). Anh nhắn rõ lại tên lệnh giúp em (VD: `tạo lệnh xóa file cafe.skp`) để em gắn nút Duyệt ngay ạ._";
  }

  // Verify job existence if needed (no-op reference to keep getJobById imported cleanly)
  void getJobById;

  const buttons = buttonRows.length > 0 ? buttonRows : undefined;
  await appendTurn({ chatId, role: "assistant", senderName: "LAN", content: replyText });
  await sendTelegramMessage({ chatId, text: replyText, buttons });
}
