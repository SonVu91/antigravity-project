import { describe, expect, it } from "vitest";
import {
  classifyZaloMessageFast,
  computeZaloDedupHash,
  evaluateBossRelevance,
  evaluateZaloPrivacyAndNoise,
  filterTranscriptForBossRelevance,
  verifyZaloIngestAuth,
} from "@/lib/zalo/filter";
import { formatSenderGroupPrefix } from "@/lib/zalo/summarizer";

describe("Zalo 0-Token Privacy Filter & Noise Rejection", () => {
  it("drops OTP, bank balance alerts, and passwords immediately", () => {
    expect(
      evaluateZaloPrivacyAndNoise({
        chatTitle: "Vietcombank",
        content: "Ma xac thuc OTP cua quy khach la 482910. Khong chia se.",
        blacklistPatterns: [],
      }),
    ).toEqual({ accepted: false, dropReason: "sensitive_otp_bank" });

    expect(
      evaluateZaloPrivacyAndNoise({
        chatTitle: "MBBank",
        content: "TK 0912345678 +15,000,000 VND. Bien dong so du hien tai: 42,000,000 VND",
        blacklistPatterns: [],
      }),
    ).toEqual({ accepted: false, dropReason: "sensitive_otp_bank" });
  });

  it("drops blacklisted private groups and short chitchat noise", () => {
    expect(
      evaluateZaloPrivacyAndNoise({
        chatTitle: "Nhóm Gia Đình Nội Ngoại",
        content: "Cuối tuần này cả nhà ăn lẩu nhé",
        blacklistPatterns: ["gia đình"],
      }),
    ).toEqual({ accepted: false, dropReason: "blacklisted" });

    for (const noise of ["ok", "Dạ vâng!", "Cảm ơn anh", "👍👍", "[Sticker]"]) {
      expect(
        evaluateZaloPrivacyAndNoise({
          chatTitle: "Khách Anh Minh",
          content: noise,
          blacklistPatterns: [],
        }),
      ).toEqual({ accepted: false, dropReason: "chitchat_noise" });
    }
  });

  it("accepts real work messages and classifies urgency accurately", () => {
    const ok = evaluateZaloPrivacyAndNoise({
      chatTitle: "Dự án Anh Minh - Vinhomes",
      senderName: "Anh Minh",
      content: "Sáng mai 9h khảo sát lại kích thước tủ bếp giúp anh nhé",
      blacklistPatterns: ["gia đình"],
    });
    expect(ok.accepted).toBe(true);

    const triage = classifyZaloMessageFast({
      chatTitle: "Dự án Anh Minh - Vinhomes",
      senderName: "Anh Minh",
      content: "Sáng mai 9h khảo sát lại kích thước tủ bếp giúp anh nhé",
    });
    expect(triage.category).toBe("TASK");
    expect(triage.shouldNotifyNow).toBe(true);
    expect(triage.createActionItem).toBe(true);

    const urgent = classifyZaloMessageFast({
      chatTitle: "Xưởng Mộc",
      senderName: "Anh Thợ",
      content: "Lỗi thi công vách đầu giường rồi, kiểm tra gấp giúp em!",
    });
    expect(urgent.category).toBe("URGENT");
    expect(urgent.shouldNotifyNow).toBe(true);

    const note = classifyZaloMessageFast({
      chatTitle: "Nhà cung cấp An Cường",
      content: "Mã ván MS 388 EV hiện kho Hà Nội vẫn còn đủ tấm 17mm.",
    });
    expect(note.category).toBe("NOTE");
    expect(note.shouldNotifyNow).toBe(false);
  });

  it("produces identical dedup hash for duplicate Android + Chrome messages in same 5m window", () => {
    const t = 1_760_000_000_000;
    const h1 = computeZaloDedupHash("Anh Minh", "Chốt   tủ bếp  chữ L", t);
    const h2 = computeZaloDedupHash("anh minh", "chốt tủ bếp chữ l", t + 30_000);
    expect(h1).toBe(h2);
  });

  it("enforces fail-closed Bearer auth on ZALO_INGEST_TOKEN", () => {
    delete process.env.ZALO_INGEST_TOKEN;
    const req = new Request("https://lan.test/api/zalo/ingest", {
      headers: { Authorization: "Bearer anything" },
    });
    expect(verifyZaloIngestAuth(req)).toBe(false);

    process.env.ZALO_INGEST_TOKEN = "zalo-secret-123";
    const reqOk = new Request("https://lan.test/api/zalo/ingest", {
      headers: { Authorization: "Bearer zalo-secret-123" },
    });
    const reqBad = new Request("https://lan.test/api/zalo/ingest", {
      headers: { Authorization: "Bearer wrong" },
    });
    expect(verifyZaloIngestAuth(reqOk)).toBe(true);
    expect(verifyZaloIngestAuth(reqBad)).toBe(false);
  });

  it("filters Boss-relevant messages accurately (mentions, @All, 30-min active thread, anti-paint false positive)", () => {
    // Direct mention & group broadcast accepted
    expect(evaluateBossRelevance({ content: "@Sơn kiểm tra giúp em bản vẽ bếp nhé" })).toEqual({
      relevant: true,
      reason: "direct_mention",
    });
    expect(evaluateBossRelevance({ content: "@All sáng mai 8h30 họp triển khai nhà Vinhomes" })).toEqual({
      relevant: true,
      reason: "group_broadcast",
    });
    // Paint material "sơn tường / sơn PU" does NOT trigger bare "sơn"
    expect(evaluateBossRelevance({ content: "Nhà anh Hùng chọn sơn tường màu trắng kem và sơn PU bóng mờ nhé" })).toEqual({
      relevant: false,
      reason: "unrelated",
    });
    // Unrelated coworker chatter dropped
    expect(evaluateBossRelevance({ content: "Nam ơi gửi file dự toán cho chị Lan giúp em" })).toEqual({
      relevant: false,
      reason: "unrelated",
    });

    // 30-min active conversation window around Boss's message
    const baseTs = 1_760_000_000_000;
    const { kept, droppedUnrelated } = filterTranscriptForBossRelevance([
      { senderName: "Hùng", content: "Hôm nay đi công trình nào vậy Nam?", timestampMs: baseTs },
      { senderName: "Nam", content: "Em qua bên Cầu Giấy đo rèm chị Hoa", timestampMs: baseTs + 60_000 },
      { senderName: "Hùng", content: "Chiều nhớ mang thước laser nhé", timestampMs: baseTs + 120_000 },
      { senderName: "Minh", content: "Bếp nhà anh Tuấn sửa lại cánh lật giá bát 800 nhé", timestampMs: baseTs + 180_000 },
      { senderName: "Anh Sơn (Bạn)", content: "Ok em để anh chốt lại bản vẽ 4000x2800", isFromMe: true, timestampMs: baseTs + 240_000 },
      { senderName: "Minh", content: "Vâng em gửi thêm mã hút mùi 700 ngay đây", timestampMs: baseTs + 600_000 },
      { senderName: "Nam", content: "Chuyện khác sau 2 tiếng không liên quan", timestampMs: baseTs + 2 * 3600_000 },
    ]);
    // Keeps 3 context msgs before Boss + Boss msg + reply within 30 min; drops msg 2 hours later
    expect(kept.some((m) => m.content.includes("mã hút mùi 700"))).toBe(true);
    expect(kept.some((m) => m.content.includes("sau 2 tiếng"))).toBe(false);
    expect(droppedUnrelated).toBeGreaterThanOrEqual(2);
  });

  it("formats sender + group prefix cleanly for Telegram summaries", () => {
    expect(
      formatSenderGroupPrefix({ timeLabel: "09:15", who: "Minh KTS", chatTitle: "3S Decor" }),
    ).toBe("[09:15] **Minh KTS** (3S Decor): ");
    expect(
      formatSenderGroupPrefix({ timeLabel: null, who: null, chatTitle: "3S Decor" }),
    ).toBe("**3S Decor**: ");
  });
});
