import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
  LEARNER_COOKIE,
} from "@/lib/auth";
import { isPaidTierConfigured } from "@/lib/models";
import {
  computeUsageFromSessions,
  getAccountBillingMode,
  normalizeQuotaConfig,
} from "@/lib/quota";
import { getStorage } from "@/lib/storage";

export async function GET() {
  const session = await getLearnerSession();
  if (!session) {
    return NextResponse.json({ account: null }, { status: 200 });
  }

  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const account = accounts.find((a) =>
    isLearnerSessionValidForAccount(session, a)
  );

  if (!account) {
    const response = NextResponse.json({ account: null }, { status: 200 });
    response.cookies.set(LEARNER_COOKIE, "", {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: 0,
    });
    return response;
  }

  const recentSessions = await storage.listSessions(account.id, 200);
  const usage = computeUsageFromSessions(recentSessions);
  const quota = normalizeQuotaConfig(account.quota);
  const billingMode = getAccountBillingMode(account);

  return NextResponse.json({
    storageMode: storage.mode,
    paidTierAvailable: isPaidTierConfigured(),
    usage,
    account: {
      id: account.id,
      name: account.name,
      ageGroup: account.ageGroup,
      defaultAvatar: account.defaultAvatar,
      voiceOverride: account.voiceOverride,
      interests: account.interests,
      todayHint: account.todayHint,
      billingMode,
      quota,
    },
  });
}
