import crypto from "crypto";
import { NextResponse } from "next/server";
import {
  generateUniqueAccessCode,
  getAccountStatus,
  getAdminSession,
} from "@/lib/auth";
import { getAppBaseUrl, sendLearnerAccessCodeEmail } from "@/lib/email";
import { isPaidTierConfigured } from "@/lib/models";
import {
  computeUsageFromSessions,
  getAccountBillingMode,
  normalizeQuotaConfig,
} from "@/lib/quota";
import { getStorage } from "@/lib/storage";
import { resolveAvatarForAccount } from "@/lib/avatars";
import type {
  Account,
  AccountBillingMode,
  AccountQuotaConfig,
  AccountQuotaUsageSnapshot,
  AgeGroup,
  AvatarId,
  GeminiVoiceName,
} from "@/lib/types";

export async function GET() {
  const admin = await getAdminSession();
  if (!admin) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }
  const storage = getStorage();
  const rawAccounts = await storage.getAccounts();

  const usageByAccount: Record<string, AccountQuotaUsageSnapshot> = {};
  await Promise.all(
    rawAccounts.map(async (acc) => {
      const sessions = await storage.listSessions(acc.id, 200);
      usageByAccount[acc.id] = computeUsageFromSessions(sessions);
    })
  );

  const accounts = rawAccounts.map((acc) => ({
    ...acc,
    status: getAccountStatus(acc),
    sessionVersion: acc.sessionVersion ?? 1,
    billingMode: getAccountBillingMode(acc),
    quota: normalizeQuotaConfig(acc.quota),
  }));

  return NextResponse.json({
    accounts,
    usageByAccount,
    paidTierAvailable: isPaidTierConfigured(),
    storageMode: storage.mode,
  });
}

export async function POST(request: Request) {
  const admin = await getAdminSession();
  if (!admin) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  try {
    const body = (await request.json()) as {
      name?: string;
      email?: string;
      ageGroup?: AgeGroup;
      defaultAvatar?: AvatarId;
      voiceOverride?: GeminiVoiceName | null;
      accessCode?: string;
      interests?: string[];
      todayHint?: string;
      billingMode?: AccountBillingMode;
      quota?: Partial<AccountQuotaConfig>;
      sendEmail?: boolean;
    };

    const name = body.name?.trim();
    const email = body.email?.trim().toLowerCase() || undefined;
    const ageGroup: AgeGroup = body.ageGroup ?? "9-12";

    if (!name) {
      return NextResponse.json(
        { error: "Name is required." },
        { status: 400 }
      );
    }

    const storage = getStorage();
    const accounts = await storage.getAccounts();

    let accessCode =
      body.accessCode?.trim().toUpperCase() ||
      generateUniqueAccessCode(name, accounts);
    if (
      accounts.some(
        (a) => a.accessCode && a.accessCode.toUpperCase() === accessCode
      )
    ) {
      accessCode = generateUniqueAccessCode(name, accounts);
    }

    const resolvedAvatar = resolveAvatarForAccount(ageGroup, body.defaultAvatar);
    const now = new Date().toISOString();

    const newAccount: Account = {
      id: `acc_${crypto.randomBytes(6).toString("hex")}`,
      name,
      email,
      ageGroup,
      defaultAvatar: resolvedAvatar.id,
      voiceOverride: body.voiceOverride ?? null,
      accessCode,
      active: true,
      status: "active",
      sessionVersion: 1,
      approvedAt: now,
      interests: Array.isArray(body.interests)
        ? body.interests.map((s) => s.trim()).filter(Boolean)
        : [],
      todayHint: body.todayHint?.trim() ?? "",
      billingMode: getAccountBillingMode({ billingMode: body.billingMode }),
      quota: normalizeQuotaConfig(body.quota),
      createdAt: now,
      updatedAt: now,
    };

    accounts.push(newAccount);
    await storage.saveAccounts({ accounts });

    let emailResult = undefined;
    if (email && body.sendEmail !== false) {
      const baseUrl = getAppBaseUrl(request);
      const loginUrl = `${baseUrl}/?code=${encodeURIComponent(newAccount.accessCode)}`;
      emailResult = await sendLearnerAccessCodeEmail({
        account: newAccount,
        loginUrl,
      });
    }

    return NextResponse.json(
      { account: newAccount, emailResult },
      { status: 201 }
    );
  } catch (error) {
    console.error("Create account error:", error);
    return NextResponse.json(
      { error: "Failed to create account." },
      { status: 500 }
    );
  }
}
