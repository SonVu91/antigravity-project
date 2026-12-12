import { NextResponse } from "next/server";
import {
  ADMIN_COOKIE,
  getAdminPassword,
  getAdminSession,
  signSession,
} from "@/lib/auth";
import { isEmailConfigured } from "@/lib/email";
import { getStorage } from "@/lib/storage";

export async function GET() {
  const session = await getAdminSession();
  const storage = getStorage();
  return NextResponse.json({
    authenticated: Boolean(session),
    storageMode: storage.mode,
    hasGeminiKey: Boolean(process.env.GEMINI_API_KEY?.trim()),
    hasEmailConfig: isEmailConfigured(),
  });
}

export async function POST(request: Request) {
  try {
    const body = (await request.json()) as { password?: string };
    const provided = body.password ?? "";
    const expected = getAdminPassword();

    if (!provided || provided !== expected) {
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
