import crypto from "crypto";

function safeEqual(a: string, b: string): boolean {
  const bufA = Buffer.from(a);
  const bufB = Buffer.from(b);
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

/**
 * Supports:
 * - Per-machine tokens: "PC-CONG-TY:secret1,PC-O-NHA:secret2"
 * - Shared token: "my-super-secret-token"
 * Fail-closed when WORKER_AUTH_TOKENS is unset.
 */
export function verifyWorkerAuth(request: Request, workerId: string): boolean {
  const raw = process.env.WORKER_AUTH_TOKENS?.trim();
  if (!raw) return false;

  const header = request.headers.get("authorization") || "";
  if (!header.startsWith("Bearer ")) return false;
  const provided = header.slice(7).trim();
  if (!provided) return false;

  const entries = raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  for (const entry of entries) {
    const colonIdx = entry.indexOf(":");
    if (colonIdx > 0) {
      const targetId = entry.slice(0, colonIdx).trim();
      const secret = entry.slice(colonIdx + 1).trim();
      if (targetId === workerId && secret && safeEqual(provided, secret)) {
        return true;
      }
    } else if (safeEqual(provided, entry)) {
      return true;
    }
  }

  return false;
}
