import fs from "fs/promises";
import os from "os";
import path from "path";
import { describe, expect, it } from "vitest";
import { generateAccessCode, signSession, verifySession } from "./auth";
import { LocalFileStorage } from "./storage/local";

describe("Auth & LocalFileStorage", () => {
  it("signs and verifies learner and admin sessions securely", () => {
    const token = signSession({
      role: "learner",
      accountId: "acc_123",
      exp: Date.now() + 60_000,
    });
    const verified = verifySession(token);
    expect(verified).toMatchObject({ role: "learner", accountId: "acc_123" });

    // Tampered token fails verification
    expect(verifySession(`${token}x`)).toBeNull();

    // Expired token fails verification
    const expired = signSession({
      role: "admin",
      exp: Date.now() - 1000,
    });
    expect(verifySession(expired)).toBeNull();
  });

  it("generates uppercase clean access codes", () => {
    const code = generateAccessCode("Minh Anh");
    expect(code).toMatch(/^MINHA-\d{4}$/);
  });

  it("persists accounts, sessions, and memory snapshots", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "eng-teacher-"));
    try {
      const storage = new LocalFileStorage(tmpDir);
      await storage.saveAccounts({
        accounts: [
          {
            id: "acc_1",
            name: "Bi",
            ageGroup: "2-3",
            defaultAvatar: "puppy",
            voiceOverride: null,
            accessCode: "BI-1234",
            active: true,
            interests: ["cars"],
            todayHint: "",
            createdAt: "2026-12-12T00:00:00Z",
            updatedAt: "2026-12-12T00:00:00Z",
          },
        ],
      });

      const loaded = await storage.getAccounts();
      expect(loaded).toHaveLength(1);
      expect(loaded[0].accessCode).toBe("BI-1234");

      await storage.appendSession({
        id: "sess_1",
        accountId: "acc_1",
        avatarId: "puppy",
        startedAt: "2026-12-12T09:00:00Z",
        endedAt: "2026-12-12T09:05:00Z",
        durationSec: 300,
        transcript: [
          {
            role: "assistant",
            text: "Hi Bi!",
            timestamp: "2026-12-12T09:00:05Z",
          },
        ],
      });

      const sessions = await storage.listSessions("acc_1");
      expect(sessions).toHaveLength(1);
      expect(sessions[0].durationSec).toBe(300);

      await storage.saveMemory({
        accountId: "acc_1",
        recentNotes: [{ date: "2026-12-12", note: "Practiced animal sounds." }],
        updatedAt: "2026-12-12T09:05:00Z",
      });
      const mem = await storage.getMemory("acc_1");
      expect(mem.recentNotes[0].note).toBe("Practiced animal sounds.");

      const defaultVocab = await storage.getVocabProgress("acc_1", "2-3");
      expect(defaultVocab.placementStatus).toBe("pending");
      await storage.saveVocabProgress({
        ...defaultVocab,
        placementStatus: "completed",
      });
      const loadedVocab = await storage.getVocabProgress("acc_1", "2-3");
      expect(loadedVocab.placementStatus).toBe("completed");

      // listSessions must ignore _vocab.json and _memory.json
      const sessionsAfterVocab = await storage.listSessions("acc_1");
      expect(sessionsAfterVocab).toHaveLength(1);
    } finally {
      await fs.rm(tmpDir, { recursive: true, force: true });
    }
  });
});
