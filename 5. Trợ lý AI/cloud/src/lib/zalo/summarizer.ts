import { z } from "zod";
import { extractJsonObject } from "@/lib/agent/brain";
import { generateWithPool } from "@/lib/llm/router";

export interface ZaloTranscriptEntry {
  chatTitle: string;
  senderName?: string;
  timeLabel?: string;
  content: string;
}

const AiSummarySchema = z.object({
  action_items: z
    .array(
      z.object({
        title: z.string().min(1),
        time_label: z.string().nullish(),
        priority: z.enum(["high", "normal"]).nullish(),
        who: z.string().nullish(),
      }),
    )
    .nullish()
    .transform((v) => v ?? []),
  design_notes: z
    .array(
      z.object({
        note: z.string().min(1),
        time_label: z.string().nullish(),
      }),
    )
    .nullish()
    .transform((v) => v ?? []),
});

export type ZaloAiSummary = z.infer<typeof AiSummarySchema>;

export async function summarizeZaloTranscriptWithAI(
  groupLabel: string,
  entries: ZaloTranscriptEntry[],
): Promise<{ ok: boolean; summary: ZaloAiSummary; providerId?: string }> {
  if (entries.length === 0) {
    return { ok: true, summary: { action_items: [], design_notes: [] } };
  }

  const transcriptLines = entries.slice(-60).map((e, i) => {
    const timePart = e.timeLabel?.trim() ? `[${e.timeLabel.trim()}] ` : "";
    const whoPart = e.senderName?.trim() && e.senderName !== e.chatTitle ? `${e.senderName.trim()}: ` : "";
    return `${i + 1}. ${timePart}[${e.chatTitle}] ${whoPart}${e.content.slice(0, 350)}`;
  });

  const systemPrompt = `Bạn là LAN — Trợ lý Tổng quản Thiết kế Nội thất (3S Decor).
Nhiệm vụ: Đọc LIỀN MẠCH toàn bộ đoạn hội thoại Zalo bên dưới theo đúng thứ tự thời gian, GHÉP CÁC CÂU NGẮT QUÃNG thành ý hoàn chỉnh (KHÔNG cắt cụt câu mất ngữ cảnh, ví dụ "dừng các nhà khác lại" + "làm mới nhà này" + "nhà này gấp" PHẢI ghép thành 1 đầu mục đầy đủ rõ nhà nào cần dừng và nhà nào cần làm gấp!).

QUY TẮC BẮT BUỘC:
1. CHỐNG BỊA DỮ LIỆU TUYỆT ĐỐI: Chỉ rút ra đúng thông tin CÓ THẬT trong đoạn hội thoại.
2. Tách rõ 2 danh sách:
   - "action_items": Các đầu mục việc cần làm / ưu tiên / lịch họp / deadline / yêu cầu làm gấp / đổi tiến độ (tối đa 8 mục quan trọng nhất, mỗi mục súc tích 1 câu đầy đủ ngữ cảnh, giữ nguyên ngày/giờ nếu có trong tin).
   - "design_notes": Các LƯU Ý THIẾT KẾ NỘI THẤT & KỸ THUẬT cần ghi nhớ khi làm công trình (màu sắc, vật liệu, kích thước, bố trí tủ/vách/đèn/ổ cắm, sở thích hoặc yêu cầu sửa của chủ nhà — tối đa 10 lưu ý rõ ràng, không bỏ sót yêu cầu của khách!).
3. Trả về ĐÚNG 1 JSON OBJECT hợp lệ (không kèm chữ ngoài JSON):
{
  "action_items": [
    { "title": "Nội dung đầu mục việc đầy đủ ngữ cảnh", "time_label": "ngày/giờ từ tin nhắn hoặc null", "priority": "high" | "normal", "who": "tên người giao/nhắc hoặc null" }
  ],
  "design_notes": [
    { "note": "Lưu ý thiết kế/kỹ thuật ngắn gọn rõ ý", "time_label": "ngày/giờ hoặc null" }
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
    maxTokens: 1400,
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

  // Deterministic fallback if AI unavailable
  return {
    ok: false,
    summary: {
      action_items: [],
      design_notes: entries.slice(-8).map((e) => ({
        note: `${e.senderName ? `${e.senderName}: ` : ""}${e.content.slice(0, 160)}`,
        time_label: e.timeLabel || null,
      })),
    },
  };
}
