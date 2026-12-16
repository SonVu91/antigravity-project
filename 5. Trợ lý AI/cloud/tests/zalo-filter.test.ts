import { describe, expect, it } from "vitest";
import {
  classifyZaloMessageFast,
  computeZaloDedupHash,
  evaluateZaloPrivacyAndNoise,
  verifyZaloIngestAuth,
} from "@/lib/zalo/filter";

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
});
