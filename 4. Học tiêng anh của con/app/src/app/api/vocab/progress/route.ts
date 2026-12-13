import { NextResponse } from "next/server";
import {
  getLearnerSession,
  isLearnerSessionValidForAccount,
} from "@/lib/auth";
import { getStorage } from "@/lib/storage";
import { getVocabSummaryStats } from "@/lib/vocab/engine";

export async function GET() {
  const session = await getLearnerSession();
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const storage = getStorage();
  const accounts = await storage.getAccounts();
  const account = accounts.find((a) =>
    isLearnerSessionValidForAccount(session, a)
  );
  if (!account) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const progress = await storage.getVocabProgress(account.id, account.ageGroup);
  const stats = getVocabSummaryStats(progress);

  return NextResponse.json({ stats });
}
