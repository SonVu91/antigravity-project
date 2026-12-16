import { z } from "zod";
import { extractJsonObject } from "@/lib/agent/brain";
import { generateWithPool } from "@/lib/llm/router";

export interface ZaloTranscriptEntry {
  chatTitle: string;
  senderName?: string;
  timeLabel?: string;
  content: string;
  isFromMe?: boolean;
  replyToMe?: boolean;
}

const AiSummarySchema = z.object({
  action_items: z
    .array(
      z.object({
        title: z.string().min(1),
        time_label: z.string().nullish(),
        priority: z.enum(["high", "normal"]).nullish(),
        who: z.string().nullish(),
        chat_title: z.string().nullish(),
      }),
    )
    .nullish()
    .transform((v) => v ?? []),
  design_notes: z
    .array(
      z.object({
        note: z.string().min(1),
        time_label: z.string().nullish(),
        who: z.string().nullish(),
        chat_title: z.string().nullish(),
      }),
    )
    .nullish()
    .transform((v) => v ?? []),
});

export type ZaloAiSummary = z.infer<typeof AiSummarySchema>;

export function formatSenderGroupPrefix(params: {
  timeLabel?: string | null;
  who?: string | null;
  chatTitle?: string | null;
  fallbackGroup?: string;
}): string {
  const timePart = params.timeLabel?.trim() ? `[${params.timeLabel.trim()}] ` : "";
  const grp = (params.chatTitle || params.fallbackGroup || "").trim();
  const who = (params.who || "").trim();
  if (who && grp && who.toLowerCase() !== grp.toLowerCase()) {
    return `${timePart}**${who}** (${grp}): `;
  }
  if (who) {
    return `${timePart}**${who}**: `;
  }
  if (grp) {
    return `${timePart}**${grp}**: `;
  }
  return timePart;
}

export async function summarizeZaloTranscriptWithAI(
  groupLabel: string,
  entries: ZaloTranscriptEntry[],
): Promise<{ ok: boolean; summary: ZaloAiSummary; providerId?: string }> {
  if (entries.length === 0) {
    return { ok: true, summary: { action_items: [], design_notes: [] } };
  }

  const transcriptLines = entries.slice(-60).map((e, i) => {
    const timePart = e.timeLabel?.trim() ? `[${e.timeLabel.trim()}] ` : "";
    const whoRaw = e.senderName?.trim() || (e.isFromMe ? "Anh Sơn (Bạn)" : e.chatTitle);
    return `${i + 1}. ${timePart}[Nhóm: ${e.chatTitle}] [Người gửi: ${whoRaw}] ${e.content.slice(0, 350)}`;
  });

  const systemPrompt = `Bạn là LAN — Trợ lý Tổng quản Thiết kế Nội thất (3S Decor), phục vụ trực tiếp cho anh Sơn.
Nhiệm vụ: Đọc LIỀN MẠCH đoạn hội thoại Zalo bên dưới (đã lọc theo mức độ liên quan tới anh Sơn) theo đúng thứ tự thời gian, GHÉP CÁC CÂU NGẮT QUÃNG thành ý hoàn chỉnh.

QUY TẮC BẮT BUỘC:
1. CHỐNG BỊA DỮ LIỆU TUYỆT ĐỐI: Chỉ rút ra đúng thông tin CÓ THẬT trong đoạn hội thoại.
2. CHỈ GIỮ THÔNG TIN LIÊN QUAN ĐẾN ANH SƠN: việc giao/nhắc anh Sơn, tin nhắn nhắc cả nhóm (@All / mọi người / anh em / team), hoặc nội dung trong hội thoại anh Sơn đang trực tiếp tham gia. Bỏ qua mọi trao đổi riêng lẻ không liên quan giữa người khác.
3. BẮT BUỘC GHI RÕ NGƯỜI GỬI ("who") VÀ TÊN NHÓM ("chat_title") CHO TỪNG MỤC (cả action_items lẫn design_notes) theo đúng nhãn [Người gửi: ...] và [Nhóm: ...] trong transcript — TUYỆT ĐỐI KHÔNG bỏ trống người gửi nếu có!
4. Tách rõ 2 danh sách:
   - "action_items": Các đầu mục việc cần làm / ưu tiên / lịch họp / deadline / yêu cầu làm gấp / đổi tiến độ (tối đa 8 mục quan trọng nhất).
   - "design_notes": Các LƯU Ý THIẾT KẾ NỘI THẤT, KỸ THUẬT & TRAO ĐỔI QUAN TRỌNG cần anh Sơn ghi nhớ (màu sắc, vật liệu, kích thước, bố trí tủ/vách/đèn/ổ cắm, yêu cầu sửa của khách — tối đa 10 lưu ý rõ ràng).
5. Trả về ĐÚNG 1 JSON OBJECT hợp lệ (không kèm chữ ngoài JSON):
{
  "action_items": [
    { "title": "Nội dung đầu mục việc đầy đủ ngữ cảnh", "time_label": "ngày/giờ từ tin nhắn hoặc null", "priority": "high" | "normal", "who": "tên người gửi", "chat_title": "tên nhóm" }
  ],
  "design_notes": [
    { "note": "Lưu ý thiết kế/kỹ thuật ngắn gọn rõ ý", "time_label": "ngày/giờ hoặc null", "who": "tên người gửi", "chat_title": "tên nhóm" }
  ]
}`;

  const res = await generateWithPool({
    messages: [
      { role: "system", content: systemPrompt },
      {
        role: "user",
        content: `NHÓM ZALO: ${groupLabel}\n\nĐOẠN HỘI THOẠI (${transcriptLines.length} tin):\n${transcriptLines.join("\n")}`,
      },
    ],
    jsonMode: true,
    temperature: 0.2,
    maxTokens: 1500,
  });

  if (res.ok) {
    const rawObj = extractJsonObject(res.text);
    if (rawObj) {
      const parsed = AiSummarySchema.safeParse(rawObj);
      if (parsed.success) {
        return { ok: true, summary: parsed.data, providerId: res.providerId };
      }
    }
  }

  // Deterministic fallback if AI unavailable (always preserves real sender + group)
  return {
    ok: false,
    summary: {
      action_items: [],
      design_notes: entries.slice(-8).map((e) => ({
        note: e.content.slice(0, 180),
        time_label: e.timeLabel || null,
        who: e.senderName?.trim() || (e.isFromMe ? "Anh Sơn (Bạn)" : null),
        chat_title: e.chatTitle,
      })),
    },
  };
}
