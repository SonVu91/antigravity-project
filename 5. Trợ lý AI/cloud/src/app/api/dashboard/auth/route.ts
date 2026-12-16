import { NextResponse } from "next/server";
import { z } from "zod";
import {
  createSessionToken,
  isAuthenticatedRequest,
  isDashboardPasswordConfigured,
  SESSION_COOKIE_NAME,
  verifyDashboardPassword,
} from "@/lib/auth/session";

const LoginSchema = z.object({
  password: z.string().min(1),
});

export async function GET() {
  const configured = isDashboardPasswordConfigured();
  const authenticated = configured ? await isAuthenticatedRequest() : false;
  return NextResponse.json({ ok: true, configured, authenticated });
}

export async function POST(request: Request) {
  if (!isDashboardPasswordConfigured()) {
    return NextResponse.json(
      { ok: false, error: "Chưa cấu hình DASHBOARD_PASSWORD trên Vercel." },
      { status: 503 },
    );
  }
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: "Invalid JSON" }, { status: 400 });
  }
  const parsed = LoginSchema.safeParse(body);
  if (!parsed.success || !verifyDashboardPassword(parsed.data.password)) {
    return NextResponse.json({ ok: false, error: "Mật khẩu không đúng." }, { status: 401 });
  }

  const token = createSessionToken();
  const res = NextResponse.json({ ok: true, authenticated: true });
  res.cookies.set(SESSION_COOKIE_NAME, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 7 * 24 * 60 * 60,
  });
  return res;
}

export async function DELETE() {
  const res = NextResponse.json({ ok: true, authenticated: false });
  res.cookies.delete(SESSION_COOKIE_NAME);
  return res;
}
