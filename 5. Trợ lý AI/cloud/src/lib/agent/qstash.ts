import crypto from "crypto";

export async function scheduleExactReminderWithQStash(params: {
  taskId: number;
  remindAt: Date;
  fetchImpl?: typeof fetch;
}): Promise<{ scheduled: boolean; messageId?: string; reason?: string }> {
  const token = process.env.QSTASH_TOKEN?.trim();
  const baseUrl = process.env.APP_BASE_URL?.trim()?.replace(/\/+$/, "");
  const cronSecret = process.env.CRON_SECRET?.trim();

  if (!token || !baseUrl) {
    return {
      scheduled: false,
      reason: "QStash chưa cấu hình — dùng Vercel Schedules định kỳ (0đ).",
    };
  }

  const delaySeconds = Math.max(0, Math.floor((params.remindAt.getTime() - Date.now()) / 1000));
  if (delaySeconds > 7 * 24 * 3600) {
    // Upstash QStash free tier supports up to 7 days max delay; longer tasks are picked up by Vercel Schedules sweep
    return {
      scheduled: false,
      reason: "Lịch nhắc cách hiện tại > 7 ngày — sẽ được Vercel Schedules tự động kích hoạt khi đến gần.",
    };
  }

  const destination = `${baseUrl}/api/schedules/reminders`;
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
    "Upstash-Delay": `${delaySeconds}s`,
  };
  if (cronSecret) {
    headers["Upstash-Forward-Authorization"] = `Bearer ${cronSecret}`;
  }

  const fetchFn = params.fetchImpl ?? fetch;
  try {
    const res = await fetchFn(`https://qstash.upstash.io/v2/publish/${encodeURIComponent(destination)}`, {
      method: "POST",
      headers,
      body: JSON.stringify({ source: "qstash", taskId: params.taskId }),
    });
    if (!res.ok) {
      const err = await res.text().catch(() => `HTTP ${res.status}`);
      return { scheduled: false, reason: `QStash HTTP ${res.status}: ${err.slice(0, 120)}` };
    }
    const data = (await res.json()) as { messageId?: string };
    return { scheduled: true, messageId: data.messageId };
  } catch (err) {
    return { scheduled: false, reason: err instanceof Error ? err.message : String(err) };
  }
}

export function verifyCronOrQStashAuth(request: Request): boolean {
  const expected = process.env.CRON_SECRET?.trim();
  if (!expected) return true; // Local dev fallback
  const auth = request.headers.get("authorization") || "";
  if (!auth.startsWith("Bearer ")) return false;
  const provided = auth.slice(7).trim();
  const a = Buffer.from(provided);
  const b = Buffer.from(expected);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}
