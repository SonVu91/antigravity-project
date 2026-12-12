import { NextResponse } from "next/server";
import {
  generateUniqueAccessCode,
  getAccountStatus,
  verifyApprovalToken,
} from "@/lib/auth";
import { getAppBaseUrl, sendLearnerAccessCodeEmail } from "@/lib/email";
import { getStorage } from "@/lib/storage";

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const token = searchParams.get("token") ?? undefined;
  const payload = verifyApprovalToken(token);

  if (!payload) {
    return NextResponse.json(
      { error: "Link xác nhận không hợp lệ hoặc đã hết hạn." },
      { status: 400 }
    );
  }

  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const account = accounts.find((a) => a.id === payload.accountId);

  if (!account) {
    return NextResponse.json(
      { error: "Không tìm thấy yêu cầu đăng ký (có thể đã bị xóa hoặc từ chối)." },
      { status: 404 }
    );
  }

  return NextResponse.json({
    account: {
      id: account.id,
      name: account.name,
      email: account.email ?? "",
      ageGroup: account.ageGroup,
      registerNote: account.registerNote ?? "",
      status: getAccountStatus(account),
      accessCode: account.accessCode,
      createdAt: account.createdAt,
      approvedAt: account.approvedAt,
    },
  });
}

export async function POST(request: Request) {
  try {
    const body = (await request.json()) as {
      token?: string;
      action?: "approve" | "reject";
    };

    const payload = verifyApprovalToken(body.token);
    if (!payload) {
      return NextResponse.json(
        { error: "Link xác nhận không hợp lệ hoặc đã hết hạn." },
        { status: 400 }
      );
    }

    const action = body.action === "reject" ? "reject" : "approve";
    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const idx = accounts.findIndex((a) => a.id === payload.accountId);

    if (idx < 0) {
      return NextResponse.json(
        { error: "Không tìm thấy yêu cầu đăng ký (có thể đã được xử lý trước đó)." },
        { status: 404 }
      );
    }

    const current = accounts[idx];
    const currentStatus = getAccountStatus(current);

    if (action === "reject") {
      if (currentStatus !== "pending") {
        return NextResponse.json(
          { error: "Tài khoản này đã được duyệt trước đó. Hãy quản lý trong trang /admin." },
          { status: 409 }
        );
      }
      const next = accounts.filter((a) => a.id !== current.id);
      await storage.saveAccounts({ accounts: next });
      return NextResponse.json({ ok: true, rejected: true });
    }

    // Approve action
    if (currentStatus === "active") {
      return NextResponse.json({
        ok: true,
        alreadyApproved: true,
        account: {
          id: current.id,
          name: current.name,
          email: current.email ?? "",
          ageGroup: current.ageGroup,
          status: "active",
          accessCode: current.accessCode,
          approvedAt: current.approvedAt,
        },
      });
    }

    const now = new Date().toISOString();
    const code =
      current.accessCode?.trim() ||
      generateUniqueAccessCode(current.name, accounts, current.id);

    const updated = {
      ...current,
      accessCode: code,
      active: true,
      status: "active" as const,
      sessionVersion: current.sessionVersion ?? 1,
      approvedAt: current.approvedAt ?? now,
      updatedAt: now,
    };

    accounts[idx] = updated;
    await storage.saveAccounts({ accounts });

    const baseUrl = getAppBaseUrl(request);
    const loginUrl = `${baseUrl}/?code=${encodeURIComponent(updated.accessCode)}`;
    const emailResult = await sendLearnerAccessCodeEmail({
      account: updated,
      loginUrl,
    });

    return NextResponse.json({
      ok: true,
      alreadyApproved: false,
      emailResult,
      loginUrl,
      account: {
        id: updated.id,
        name: updated.name,
        email: updated.email ?? "",
        ageGroup: updated.ageGroup,
        status: "active",
        accessCode: updated.accessCode,
        approvedAt: updated.approvedAt,
      },
    });
  } catch (error) {
    console.error("Approve token error:", error);
    return NextResponse.json(
      { error: "Không thể xử lý yêu cầu lúc này." },
      { status: 500 }
    );
  }
}
