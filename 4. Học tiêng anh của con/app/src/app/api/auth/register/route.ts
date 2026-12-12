import crypto from "crypto";
import { NextResponse } from "next/server";
import { signApprovalToken } from "@/lib/auth";
import { resolveAvatarForAccount } from "@/lib/avatars";
import {
  getAppBaseUrl,
  sendAdminRegistrationNotification,
} from "@/lib/email";
import { checkRateLimit } from "@/lib/rate-limit";
import { getStorage } from "@/lib/storage";
import type { Account, AgeGroup } from "@/lib/types";

const VALID_AGE_GROUPS: AgeGroup[] = ["2-3", "4-5", "6-8", "9-12", "13+"];
const MAX_PROFILES_PER_EMAIL = 5;
const RATE_WINDOW_MS = 15 * 60 * 1000; // 15 minutes

function isValidEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) && email.length <= 160;
}

function getClientIp(request: Request): string {
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) {
    return forwarded.split(",")[0]?.trim() || "unknown";
  }
  return request.headers.get("x-real-ip")?.trim() || "unknown";
}

export async function POST(request: Request) {
  try {
    const body = (await request.json()) as {
      name?: string;
      email?: string;
      ageGroup?: AgeGroup;
      registerNote?: string;
      website?: string; // Honeypot field
    };

    // Silent honeypot trap for bots
    if (body.website && body.website.trim().length > 0) {
      return NextResponse.json({
        ok: true,
        message:
          "Yêu cầu đăng ký đã được gửi. Quản trị viên sẽ xác nhận và gửi mã đăng nhập vào email của bạn.",
      });
    }

    const name = body.name?.trim() || "";
    const email = body.email?.trim().toLowerCase() || "";
    const ageGroup = body.ageGroup;
    const registerNote = body.registerNote?.trim().slice(0, 200) || "";

    if (name.length < 2 || name.length > 60) {
      return NextResponse.json(
        { error: "Vui lòng nhập tên người học (từ 2 đến 60 ký tự)." },
        { status: 400 }
      );
    }

    if (!isValidEmail(email)) {
      return NextResponse.json(
        { error: "Vui lòng nhập địa chỉ email hợp lệ để nhận mã đăng nhập." },
        { status: 400 }
      );
    }

    if (!ageGroup || !VALID_AGE_GROUPS.includes(ageGroup)) {
      return NextResponse.json(
        { error: "Vui lòng chọn nhóm độ tuổi phù hợp." },
        { status: 400 }
      );
    }

    // Rate limiting by IP and by email
    const ip = getClientIp(request);
    const ipLimit = checkRateLimit(`reg:ip:${ip}`, 5, RATE_WINDOW_MS);
    if (!ipLimit.allowed) {
      return NextResponse.json(
        {
          error:
            "Bạn vừa gửi quá nhiều yêu cầu đăng ký. Vui lòng thử lại sau ít phút.",
        },
        { status: 429 }
      );
    }

    const emailLimit = checkRateLimit(`reg:email:${email}`, 3, RATE_WINDOW_MS);
    if (!emailLimit.allowed) {
      return NextResponse.json(
        {
          error:
            "Email này vừa gửi nhiều yêu cầu đăng ký. Vui lòng đợi quản trị viên xác nhận hoặc thử lại sau ít phút.",
        },
        { status: 429 }
      );
    }

    const storage = getStorage();
    const accounts = await storage.getAccounts();

    const sameEmailAccounts = accounts.filter(
      (a) => a.email?.trim().toLowerCase() === email
    );
    if (sameEmailAccounts.length >= MAX_PROFILES_PER_EMAIL) {
      return NextResponse.json(
        {
          error: `Mỗi email chỉ được đăng ký tối đa ${MAX_PROFILES_PER_EMAIL} hồ sơ học viên. Vui lòng liên hệ quản trị viên nếu cần thêm.`,
        },
        { status: 400 }
      );
    }

    const resolvedAvatar = resolveAvatarForAccount(ageGroup);
    const now = new Date().toISOString();

    const newAccount: Account = {
      id: `acc_${crypto.randomBytes(6).toString("hex")}`,
      name,
      ageGroup,
      defaultAvatar: resolvedAvatar.id,
      voiceOverride: null,
      accessCode: "",
      active: false,
      status: "pending",
      email,
      registerNote,
      sessionVersion: 1,
      interests: [],
      todayHint: "",
      createdAt: now,
      updatedAt: now,
    };

    accounts.push(newAccount);
    await storage.saveAccounts({ accounts });

    const baseUrl = getAppBaseUrl(request);
    const token = signApprovalToken(newAccount.id);
    const approvalUrl = `${baseUrl}/admin/approve?token=${encodeURIComponent(token)}`;
    const adminUrl = `${baseUrl}/admin`;

    const emailResult = await sendAdminRegistrationNotification({
      account: newAccount,
      approvalUrl,
      adminUrl,
    });

    return NextResponse.json(
      {
        ok: true,
        accountId: newAccount.id,
        emailSent: emailResult.sent,
        message:
          "Đã gửi yêu cầu đăng ký! Sau khi quản trị viên xác nhận, mã đăng nhập sẽ được gửi tới email của bạn.",
      },
      { status: 201 }
    );
  } catch (error) {
    console.error("Registration error:", error);
    return NextResponse.json(
      { error: "Không thể gửi yêu cầu đăng ký lúc này. Vui lòng thử lại sau." },
      { status: 500 }
    );
  }
}
