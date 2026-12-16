import crypto from "crypto";

export type BotRole = "supervisor" | "maker" | "critic";

export interface InlineButton {
  text: string;
  callback_data: string;
}

export interface TelegramUpdate {
  update_id: number;
  message?: {
    message_id: number;
    from?: { id: number; first_name?: string; username?: string };
    chat: { id: number; type: string; title?: string };
    text?: string;
    caption?: string;
    voice?: { file_id: string; duration?: number; mime_type?: string };
    audio?: { file_id: string; file_name?: string; mime_type?: string };
    photo?: Array<{ file_id: string; width: number; height: number; file_size?: number }>;
    document?: { file_id: string; file_name?: string; mime_type?: string; file_size?: number };
  };
  callback_query?: {
    id: string;
    from: { id: number; first_name?: string; username?: string };
    message?: { message_id: number; chat: { id: number; type: string }; text?: string };
    data?: string;
  };
}

export function getBotToken(role: BotRole = "supervisor"): string {
  if (role === "maker") {
    return (
      process.env.TELEGRAM_MAKER_BOT_TOKEN?.trim() ||
      process.env.TELEGRAM_SUPERVISOR_BOT_TOKEN?.trim() ||
      ""
    );
  }
  if (role === "critic") {
    return (
      process.env.TELEGRAM_CRITIC_BOT_TOKEN?.trim() ||
      process.env.TELEGRAM_SUPERVISOR_BOT_TOKEN?.trim() ||
      ""
    );
  }
  return process.env.TELEGRAM_SUPERVISOR_BOT_TOKEN?.trim() || "";
}

export function getAllowedUserIds(): Set<number> {
  const raw = process.env.TELEGRAM_ALLOWED_USER_IDS || "";
  const ids = new Set<number>();
  for (const part of raw.split(",")) {
    const trimmed = part.trim();
    if (/^-?\d+$/.test(trimmed)) {
      ids.add(Number(trimmed));
    }
  }
  return ids;
}

export function isAuthorizedTelegramSender(userId?: number, chatId?: number): boolean {
  const allowed = getAllowedUserIds();
  if (allowed.size === 0) return false; // Fail-closed security invariant
  if (typeof userId === "number" && allowed.has(userId)) return true;
  if (typeof chatId === "number" && allowed.has(chatId)) return true;
  return false;
}

export function getPrimaryBossChatId(): string | null {
  const allowed = Array.from(getAllowedUserIds()).sort((a, b) => a - b);
  const privateId = allowed.find((id) => id > 0);
  if (privateId) return String(privateId);
  return process.env.TELEGRAM_GROUP_CHAT_ID?.trim() || null;
}

export function verifyTelegramWebhookSecret(headerValue: string | null): boolean {
  const expected = process.env.TELEGRAM_WEBHOOK_SECRET?.trim();
  if (!expected) {
    // Fail-closed on production; allow unset only in local dev / unit tests
    return process.env.NODE_ENV !== "production";
  }
  if (!headerValue) return false;
  const a = Buffer.from(headerValue);
  const b = Buffer.from(expected);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

export function splitTelegramText(text: string, maxLen = 3800): string[] {
  if (text.length <= maxLen) return [text];
  const chunks: string[] = [];
  let remaining = text;
  while (remaining.length > maxLen) {
    let splitAt = remaining.lastIndexOf("\n", maxLen);
    if (splitAt < maxLen * 0.5) splitAt = maxLen;
    chunks.push(remaining.slice(0, splitAt).trim());
    remaining = remaining.slice(splitAt).trim();
  }
  if (remaining) chunks.push(remaining);
  return chunks;
}

export async function sendTelegramMessage(params: {
  chatId: string | number;
  text: string;
  role?: BotRole;
  buttons?: InlineButton[][];
  fetchImpl?: typeof fetch;
}): Promise<{ ok: boolean; messageId?: string; error?: string }> {
  const token = getBotToken(params.role ?? "supervisor");
  if (!token) {
    return { ok: false, error: "Missing Telegram Bot Token" };
  }
  const fetchFn = params.fetchImpl ?? fetch;
  const chunks = splitTelegramText(params.text);
  let lastMessageId: string | undefined;

  for (let i = 0; i < chunks.length; i += 1) {
    const isLast = i === chunks.length - 1;
    const payload: Record<string, unknown> = {
      chat_id: params.chatId,
      text: chunks[i],
      parse_mode: "Markdown",
    };
    if (isLast && params.buttons && params.buttons.length > 0) {
      payload.reply_markup = { inline_keyboard: params.buttons };
    }

    let res = await fetchFn(`https://api.telegram.org/bot${token}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      // Retry as plain text if Telegram rejects Markdown entities
      delete payload.parse_mode;
      res = await fetchFn(`https://api.telegram.org/bot${token}/sendMessage`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }

    if (!res.ok) {
      const err = await res.text().catch(() => `HTTP ${res.status}`);
      return { ok: false, error: err.slice(0, 200) };
    }

    const data = (await res.json()) as { result?: { message_id?: number } };
    if (data.result?.message_id) {
      lastMessageId = String(data.result.message_id);
    }
  }

  return { ok: true, messageId: lastMessageId };
}

export async function sendTelegramChatAction(
  chatId: string | number,
  action: "typing" | "upload_document" = "typing",
  role: BotRole = "supervisor",
) {
  const token = getBotToken(role);
  if (!token) return;
  await fetch(`https://api.telegram.org/bot${token}/sendChatAction`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chatId, action }),
  }).catch(() => {});
}

export async function answerTelegramCallback(
  callbackQueryId: string,
  text?: string,
  role: BotRole = "supervisor",
) {
  const token = getBotToken(role);
  if (!token) return;
  await fetch(`https://api.telegram.org/bot${token}/answerCallbackQuery`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ callback_query_id: callbackQueryId, text }),
  }).catch(() => {});
}

export async function downloadTelegramFile(
  fileId: string,
  role: BotRole = "supervisor",
): Promise<{ ok: boolean; buffer?: ArrayBuffer; filePath?: string; error?: string }> {
  const token = getBotToken(role);
  if (!token) return { ok: false, error: "Missing bot token" };

  const metaRes = await fetch(`https://api.telegram.org/bot${token}/getFile?file_id=${encodeURIComponent(fileId)}`);
  if (!metaRes.ok) {
    return { ok: false, error: `getFile HTTP ${metaRes.status}` };
  }
  const meta = (await metaRes.json()) as { ok?: boolean; result?: { file_path?: string } };
  const filePath = meta.result?.file_path;
  if (!meta.ok || !filePath) {
    return { ok: false, error: "Không lấy được đường dẫn file từ Telegram." };
  }

  const fileRes = await fetch(`https://api.telegram.org/file/bot${token}/${filePath}`);
  if (!fileRes.ok) {
    return { ok: false, error: `download HTTP ${fileRes.status}` };
  }
  const buffer = await fileRes.arrayBuffer();
  return { ok: true, buffer, filePath };
}
