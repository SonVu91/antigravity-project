import { NextResponse } from "next/server";
import { getStorage } from "@/lib/storage";
import { checkRateLimit, getClientIp } from "@/lib/rate-limit";
import {
  getAccountStatus,
  isAccountActive,
  LEARNER_COOKIE,
  signSession,
} from "@/lib/auth";

export async function POST(request: Request) {
  const ip = getClientIp(request);
  const limit = checkRateLimit(`learner-login:${ip}`, 15, 10 * 60 * 1000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Quá nhiều lần thử đăng nhập. Vui lòng thử lại sau ít phút." },
      {
        status: 429,
        headers: { "Retry-After": String(limit.retryAfterSec) },
      }
    );
  }

  try {
    const body = (await request.json()) as { accessCode?: string };
    const code =
      typeof body.accessCode === "string"
        ? body.accessCode.trim().toUpperCase().slice(0, 32)
        : "";
    if (!code) {
      return NextResponse.json(
        { error: "Please enter your access code." },
        { status: 400 }
      );
    }

    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const account = accounts.find(
      (a) => a.accessCode && a.accessCode.trim().toUpperCase() === code
    );

    if (!account) {
      return NextResponse.json(
        { error: "Không tìm thấy mã đăng nhập. Vui lòng kiểm tra lại email hoặc hỏi quản trị viên." },
        { status: 401 }
      );
    }

    const status = getAccountStatus(account);
    if (status === "pending") {
      return NextResponse.json(
        { error: "Tài khoản này đang chờ quản trị viên xác nhận." },
        { status: 403 }
      );
    }

    if (!isAccountActive(account)) {
      return NextResponse.json(
        { error: "Tài khoản này hiện đang bị tạm khóa." },
        { status: 403 }
      );
    }

    const token = signSession({
      role: "learner",
      accountId: account.id,
      sessionVersion: account.sessionVersion ?? 1,
      exp: Date.now() + 30 * 24 * 60 * 60 * 1000, // 30 days
    });

    const response = NextResponse.json({
      account: {
        id: account.id,
        name: account.name,
        ageGroup: account.ageGroup,
        defaultAvatar: account.defaultAvatar,
        voiceOverride: account.voiceOverride,
        interests: account.interests,
        todayHint: account.todayHint,
      },
    });

    response.cookies.set(LEARNER_COOKIE, token, {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: 30 * 24 * 60 * 60,
    });

    return response;
  } catch (error) {
    console.error("Learner login error:", error);
    return NextResponse.json(
      { error: "Unable to sign in right now." },
      { status: 500 }
    );
  }
}
