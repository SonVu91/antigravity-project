import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
  LEARNER_COOKIE,
} from "@/lib/auth";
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

  return NextResponse.json({
    storageMode: storage.mode,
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
}
