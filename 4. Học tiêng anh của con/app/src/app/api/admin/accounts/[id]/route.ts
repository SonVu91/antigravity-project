import { NextResponse } from "next/server";
import {
  generateUniqueAccessCode,
  getAccountStatus,
  getAdminSession,
} from "@/lib/auth";
import { getAppBaseUrl, sendLearnerAccessCodeEmail } from "@/lib/email";
import { getAccountBillingMode, normalizeQuotaConfig } from "@/lib/quota";
import { getStorage } from "@/lib/storage";
import { resolveAvatarForAccount } from "@/lib/avatars";
import type {
  AccountBillingMode,
  AccountQuotaConfig,
  AccountStatus,
  AgeGroup,
  AvatarId,
  GeminiVoiceName,
} from "@/lib/types";

export async function PATCH(
  request: Request,
  context: { params: Promise<{ id: string }> }
) {
  const admin = await getAdminSession();
  if (!admin) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  try {
    const { id } = await context.params;
    const body = (await request.json()) as {
      action?: "approve" | "resend_email" | "rotate_code";
      name?: string;
      email?: string;
      ageGroup?: AgeGroup;
      defaultAvatar?: AvatarId;
      voiceOverride?: GeminiVoiceName | null;
      active?: boolean;
      interests?: string[];
      todayHint?: string;
      billingMode?: AccountBillingMode;
      quota?: Partial<AccountQuotaConfig>;
      regenerateCode?: boolean;
      accessCode?: string;
      sendEmail?: boolean;
    };

    const storage = getStorage();
    const accounts = await storage.getAccounts();
    const idx = accounts.findIndex((a) => a.id === id);
    if (idx < 0) {
      return NextResponse.json(
        { error: "Account not found." },
        { status: 404 }
      );
    }

    const current = accounts[idx];
    const currentStatus = getAccountStatus(current);
    const now = new Date().toISOString();
    const baseUrl = getAppBaseUrl(request);

    // 1. Resend access code email without modifying account
    if (body.action === "resend_email") {
      if (currentStatus !== "active" || !current.accessCode) {
        return NextResponse.json(
          { error: "Chỉ có thể gửi lại mã cho tài khoản đang hoạt động." },
          { status: 400 }
        );
      }
      if (!current.email?.trim()) {
        return NextResponse.json(
          { error: "Tài khoản này chưa có địa chỉ email." },
          { status: 400 }
        );
      }
      const loginUrl = `${baseUrl}/?code=${encodeURIComponent(current.accessCode)}`;
      const emailResult = await sendLearnerAccessCodeEmail({
        account: current,
        loginUrl,
      });
      return NextResponse.json({ account: current, emailResult });
    }

    // 2. Approve pending account & send access code email
    if (body.action === "approve") {
      const nextAgeGroup = body.ageGroup ?? current.ageGroup;
      const nextAvatar = resolveAvatarForAccount(
        nextAgeGroup,
        body.defaultAvatar ?? current.defaultAvatar
      ).id;
      const nextCode =
        current.accessCode?.trim() ||
        generateUniqueAccessCode(body.name ?? current.name, accounts, current.id);

      const updated = {
        ...current,
        name: body.name?.trim() || current.name,
        ageGroup: nextAgeGroup,
        defaultAvatar: nextAvatar,
        accessCode: nextCode,
        active: true,
        status: "active" as AccountStatus,
        sessionVersion: current.sessionVersion ?? 1,
        approvedAt: current.approvedAt ?? now,
        updatedAt: now,
      };
      accounts[idx] = updated;
      await storage.saveAccounts({ accounts });

      const loginUrl = `${baseUrl}/?code=${encodeURIComponent(updated.accessCode)}`;
      const emailResult = updated.email
        ? await sendLearnerAccessCodeEmail({
            account: updated,
            loginUrl,
          })
        : { sent: false, skipped: true, reason: "Tài khoản không có email." };

      return NextResponse.json({ account: updated, emailResult });
    }

    // 3. Standard update / rotate code / toggle active
    const nextAgeGroup = body.ageGroup ?? current.ageGroup;
    const nextAvatar = resolveAvatarForAccount(
      nextAgeGroup,
      body.defaultAvatar ?? current.defaultAvatar
    ).id;

    const isRotating =
      body.action === "rotate_code" || body.regenerateCode === true;

    let nextCode = current.accessCode;
    let nextSessionVersion = current.sessionVersion ?? 1;

    if (isRotating) {
      nextCode = generateUniqueAccessCode(
        body.name ?? current.name,
        accounts,
        current.id
      );
      // Increment sessionVersion to immediately kick out old logged-in devices
      nextSessionVersion += 1;
    } else if (body.accessCode?.trim()) {
      nextCode = body.accessCode.trim().toUpperCase();
      if (nextCode !== current.accessCode) {
        nextSessionVersion += 1;
      }
    }

    let nextStatus: AccountStatus = currentStatus;
    let nextActive = current.active;

    if (typeof body.active === "boolean") {
      nextActive = body.active;
      nextStatus = body.active ? "active" : "disabled";
      if (body.active && !nextCode) {
        nextCode = generateUniqueAccessCode(
          body.name ?? current.name,
          accounts,
          current.id
        );
      }
    }

    const updated = {
      ...current,
      name: body.name?.trim() || current.name,
      email:
        body.email !== undefined
          ? body.email.trim().toLowerCase() || undefined
          : current.email,
      ageGroup: nextAgeGroup,
      defaultAvatar: nextAvatar,
      voiceOverride:
        body.voiceOverride === undefined
          ? current.voiceOverride
          : body.voiceOverride,
      active: nextActive,
      status: nextStatus,
      sessionVersion: nextSessionVersion,
      interests: Array.isArray(body.interests)
        ? body.interests.map((s) => s.trim()).filter(Boolean)
        : current.interests,
      todayHint:
        typeof body.todayHint === "string"
          ? body.todayHint.trim()
          : current.todayHint,
      billingMode:
        body.billingMode !== undefined
          ? getAccountBillingMode({ billingMode: body.billingMode })
          : getAccountBillingMode(current),
      quota:
        body.quota !== undefined
          ? normalizeQuotaConfig({
              ...normalizeQuotaConfig(current.quota),
              ...body.quota,
            })
          : normalizeQuotaConfig(current.quota),
      accessCode: nextCode,
      updatedAt: now,
    };

    accounts[idx] = updated;
    await storage.saveAccounts({ accounts });

    let emailResult = undefined;
    if (
      isRotating &&
      body.sendEmail !== false &&
      updated.email &&
      updated.status === "active"
    ) {
      const loginUrl = `${baseUrl}/?code=${encodeURIComponent(updated.accessCode)}`;
      emailResult = await sendLearnerAccessCodeEmail({
        account: updated,
        loginUrl,
        isCodeRotated: true,
      });
    }

    return NextResponse.json({ account: updated, emailResult });
  } catch (error) {
    console.error("Update account error:", error);
    return NextResponse.json(
      { error: "Failed to update account." },
      { status: 500 }
    );
  }
}

export async function DELETE(
  _request: Request,
  context: { params: Promise<{ id: string }> }
) {
  const admin = await getAdminSession();
  if (!admin) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const next = accounts.filter((a) => a.id !== id);
  if (next.length === accounts.length) {
    return NextResponse.json({ error: "Account not found." }, { status: 404 });
  }
  await storage.saveAccounts({ accounts: next });
  return NextResponse.json({ ok: true });
}
