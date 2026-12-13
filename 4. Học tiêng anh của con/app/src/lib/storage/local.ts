import fs from "fs/promises";
import path from "path";
import type {
  Account,
  AccountsStore,
  AgeGroup,
  MemorySnapshot,
  SessionRecord,
  VocabProgress,
} from "@/lib/types";
import {
  createDefaultVocabProgress,
  normalizeVocabProgress,
} from "@/lib/vocab/engine";
import type { StorageAdapter } from "./types";

export class LocalFileStorage implements StorageAdapter {
  readonly mode = "local" as const;
  private baseDir: string;

  constructor(baseDir?: string) {
    this.baseDir = baseDir ?? path.join(process.cwd(), ".local-data");
  }

  private async ensureDirs(): Promise<void> {
    await fs.mkdir(path.join(this.baseDir, "sessions"), { recursive: true });
  }

  private async readJson<T>(filePath: string, fallback: T): Promise<T> {
    try {
      const raw = await fs.readFile(filePath, "utf8");
      return JSON.parse(raw) as T;
    } catch {
      return fallback;
    }
  }

  private async writeJson<T>(filePath: string, data: T): Promise<void> {
    await this.ensureDirs();
    await fs.writeFile(filePath, JSON.stringify(data, null, 2), "utf8");
  }

  async getAccounts(): Promise<Account[]> {
    const file = path.join(this.baseDir, "accounts.json");
    const store = await this.readJson<AccountsStore>(file, { accounts: [] });
    return store.accounts;
  }

  async saveAccounts(store: AccountsStore): Promise<void> {
    const file = path.join(this.baseDir, "accounts.json");
    await this.writeJson(file, store);
  }

  async getMemory(accountId: string): Promise<MemorySnapshot> {
    const file = path.join(
      this.baseDir,
      "sessions",
      `${accountId}_memory.json`
    );
    return this.readJson<MemorySnapshot>(file, {
      accountId,
      recentNotes: [],
      updatedAt: new Date().toISOString(),
    });
  }

  async saveMemory(snapshot: MemorySnapshot): Promise<void> {
    const file = path.join(
      this.baseDir,
      "sessions",
      `${snapshot.accountId}_memory.json`
    );
    await this.writeJson(file, snapshot);
  }

  async getVocabProgress(
    accountId: string,
    ageGroup: AgeGroup
  ): Promise<VocabProgress> {
    const file = path.join(
      this.baseDir,
      "sessions",
      `${accountId}_vocab.json`
    );
    const raw = await this.readJson<VocabProgress | null>(file, null);
    if (!raw) {
      return createDefaultVocabProgress(accountId, ageGroup);
    }
    return normalizeVocabProgress(raw, accountId, ageGroup);
  }

  async saveVocabProgress(progress: VocabProgress): Promise<void> {
    const file = path.join(
      this.baseDir,
      "sessions",
      `${progress.accountId}_vocab.json`
    );
    await this.writeJson(file, progress);
  }

  async appendSession(session: SessionRecord): Promise<void> {
    const dateKey = session.startedAt.slice(0, 10);
    const file = path.join(
      this.baseDir,
      "sessions",
      `${session.accountId}_${dateKey}.json`
    );
    const existing = await this.readJson<SessionRecord[]>(file, []);
    const idx = existing.findIndex((s) => s.id === session.id);
    if (idx >= 0) {
      existing[idx] = session;
    } else {
      existing.unshift(session);
    }
    await this.writeJson(file, existing);
  }

  async listSessions(accountId: string, limit = 20): Promise<SessionRecord[]> {
    await this.ensureDirs();
    const sessionsDir = path.join(this.baseDir, "sessions");
    const files = await fs.readdir(sessionsDir);
    const matching = files
      .filter(
        (f) =>
          f.startsWith(`${accountId}_`) &&
          f.endsWith(".json") &&
          !f.endsWith("_memory.json") &&
          !f.endsWith("_vocab.json")
      )
      .sort()
      .reverse();

    const results: SessionRecord[] = [];
    for (const file of matching) {
      if (results.length >= limit) break;
      const items = await this.readJson<SessionRecord[]>(
        path.join(sessionsDir, file),
        []
      );
      results.push(...items);
    }
    return results
      .sort((a, b) => b.startedAt.localeCompare(a.startedAt))
      .slice(0, limit);
  }
}
