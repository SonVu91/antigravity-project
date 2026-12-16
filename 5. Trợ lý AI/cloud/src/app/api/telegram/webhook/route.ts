import { waitUntil } from "@vercel/functions";
import { NextResponse } from "next/server";
import { processTelegramUpdate } from "@/lib/agent/brain";
import { claimTelegramUpdate } from "@/lib/db/repository";
import { verifyTelegramWebhookSecret, type TelegramUpdate } from "@/lib/telegram/client";

export const maxDuration = 300; // Vercel Fluid Compute

export async function POST(request: Request) {
  const secretHeader = request.headers.get("x-telegram-bot-api-secret-token");
  if (!verifyTelegramWebhookSecret(secretHeader)) {
    return NextResponse.json({ ok: false, error: "Invalid webhook secret" }, { status: 401 });
  }

  let update: TelegramUpdate;
  try {
    update = (await request.json()) as TelegramUpdate;
  } catch {
    return NextResponse.json({ ok: true, ignored: "invalid_json" }, { status: 200 });
  }

  if (typeof update?.update_id !== "number") {
    return NextResponse.json({ ok: true, ignored: "missing_update_id" }, { status: 200 });
  }

  try {
    const claimed = await claimTelegramUpdate(update.update_id);
    if (!claimed) {
      return NextResponse.json({ ok: true, duplicate: true }, { status: 200 });
    }
  } catch (err) {
    console.error("[webhook] update dedup error:", err);
    // Still return 200 to avoid Telegram webhook retry storms
    return NextResponse.json({ ok: false, error: "db_error" }, { status: 200 });
  }

  // Acknowledge Telegram immediately (<200ms) while Fluid Compute runs LAN's brain in background
  waitUntil(
    processTelegramUpdate(update).catch((err) => {
      console.error("[webhook] background process error:", err);
    }),
  );

  return NextResponse.json({ ok: true, queued: true }, { status: 200 });
}
