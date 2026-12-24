import { NextResponse } from "next/server";
import {
  ADMIN_COOKIE,
  getAdminPassword,
  getAdminSession,
  signSession,
  verifySecretString,
} from "@/lib/auth";
import { isEmailConfigured } from "@/lib/email";
import { isPaidTierConfigured } from "@/lib/models";
import { checkRateLimit, getClientIp } from "@/lib/rate-limit";
import { getStorage } from "@/lib/storage";

export async function GET() {
  const session = await getAdminSession();
  if (!session) {
    return NextResponse.json({ authenticated: false });
  }
  const storage = getStorage();
  return NextResponse.json({
    authenticated: true,
    storageMode: storage.mode,
    hasGeminiKey: Boolean(process.env.GEMINI_API_KEY?.trim()),
    hasPaidGeminiKey: isPaidTierConfigured(),
    hasEmailConfig: isEmailConfigured(),
  });
}

export async function POST(request: Request) {
  const ip = getClientIp(request);
  const limit = checkRateLimit(`admin-login:${ip}`, 10, 15 * 60 * 1000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many login attempts. Please try again later." },
      {
        status: 429,
        headers: { "Retry-After": String(limit.retryAfterSec) },
      }
    );
  }

  try {
    const body = (await request.json()) as { password?: string };
    const provided = typeof body.password === "string" ? body.password : "";
    const expected = getAdminPassword();

    if (!verifySecretString(provided, expected)) {
      return NextResponse.json(
        { error: "Incorrect admin password." },
        { status: 401 }
      );
    }

    const token = signSession({
      role: "admin",
      exp: Date.now() + 7 * 24 * 60 * 60 * 1000, // 7 days
    });

    const response = NextResponse.json({ authenticated: true });
    response.cookies.set(ADMIN_COOKIE, token, {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: 7 * 24 * 60 * 60,
    });
    return response;
  } catch (error) {
    console.error("Admin login error:", error);
    return NextResponse.json({ error: "Login failed." }, { status: 500 });
  }
}
