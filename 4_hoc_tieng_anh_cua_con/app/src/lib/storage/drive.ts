import { google, drive_v3 } from "googleapis";
import { Readable } from "stream";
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

const ACCOUNTS_CACHE_TTL_MS = 45_000;

export class GoogleDriveStorage implements StorageAdapter {
  readonly mode = "google-drive" as const;
  private drive: drive_v3.Drive;
  private rootFolderId: string;
  private sessionsFolderId: string | null = null;
  private accountsCache: { data: Account[]; expiresAt: number } | null = null;

  constructor(config: {
    clientId: string;
    clientSecret: string;
    refreshToken: string;
    folderId: string;
  }) {
    const auth = new google.auth.OAuth2(config.clientId, config.clientSecret);
    auth.setCredentials({ refresh_token: config.refreshToken });
    this.drive = google.drive({ version: "v3", auth });
    this.rootFolderId = config.folderId;
  }

  private async getSessionsFolderId(): Promise<string> {
    if (this.sessionsFolderId) return this.sessionsFolderId;
    const res = await this.drive.files.list({
      q: `name = 'sessions' and '${this.rootFolderId}' in parents and mimeType = 'application/vnd.google-apps.folder' and trashed = false`,
      fields: "files(id, name)",
      pageSize: 1,
    });
    if (res.data.files && res.data.files[0]?.id) {
      this.sessionsFolderId = res.data.files[0].id;
      return this.sessionsFolderId;
    }
    const created = await this.drive.files.create({
      requestBody: {
        name: "sessions",
        mimeType: "application/vnd.google-apps.folder",
        parents: [this.rootFolderId],
      },
      fields: "id",
    });
    this.sessionsFolderId = created.data.id!;
    return this.sessionsFolderId;
  }

  private async findFileId(
    folderId: string,
    fileName: string
  ): Promise<string | null> {
    const escaped = fileName.replace(/'/g, "\\'");
    const res = await this.drive.files.list({
      q: `name = '${escaped}' and '${folderId}' in parents and trashed = false`,
      fields: "files(id, name)",
      pageSize: 1,
    });
    return res.data.files?.[0]?.id ?? null;
  }

  private async readJson<T>(
    folderId: string,
    fileName: string,
    fallback: T
  ): Promise<T> {
    const fileId = await this.findFileId(folderId, fileName);
    if (!fileId) return fallback;
    try {
      const res = await this.drive.files.get(
        { fileId, alt: "media" },
        { responseType: "text" }
      );
      const raw =
        typeof res.data === "string" ? res.data : JSON.stringify(res.data);
      return JSON.parse(raw) as T;
    } catch {
      return fallback;
    }
  }

  private async writeJson<T>(
    folderId: string,
    fileName: string,
    data: T
  ): Promise<void> {
    const jsonString = JSON.stringify(data, null, 2);
    const media = {
      mimeType: "application/json",
      body: Readable.from([jsonString]),
    };
    const fileId = await this.findFileId(folderId, fileName);
    if (fileId) {
      await this.drive.files.update({ fileId, media });
    } else {
      await this.drive.files.create({
        requestBody: {
          name: fileName,
          mimeType: "application/json",
          parents: [folderId],
        },
        media,
        fields: "id",
      });
    }
  }

  async getAccounts(): Promise<Account[]> {
    const now = Date.now();
    if (this.accountsCache && now < this.accountsCache.expiresAt) {
      return this.accountsCache.data.map((a) => ({ ...a }));
    }
    const store = await this.readJson<AccountsStore>(
      this.rootFolderId,
      "accounts.json",
      { accounts: [] }
    );
    this.accountsCache = {
      data: store.accounts.map((a) => ({ ...a })),
      expiresAt: now + ACCOUNTS_CACHE_TTL_MS,
    };
    return store.accounts.map((a) => ({ ...a }));
  }

  async saveAccounts(store: AccountsStore): Promise<void> {
    await this.writeJson(this.rootFolderId, "accounts.json", store);
    this.accountsCache = {
      data: store.accounts.map((a) => ({ ...a })),
      expiresAt: Date.now() + ACCOUNTS_CACHE_TTL_MS,
    };
  }

  async getMemory(accountId: string): Promise<MemorySnapshot> {
    const folderId = await this.getSessionsFolderId();
    return this.readJson<MemorySnapshot>(folderId, `${accountId}_memory.json`, {
      accountId,
      recentNotes: [],
      updatedAt: new Date().toISOString(),
    });
  }

  async saveMemory(snapshot: MemorySnapshot): Promise<void> {
    const folderId = await this.getSessionsFolderId();
    await this.writeJson(
      folderId,
      `${snapshot.accountId}_memory.json`,
      snapshot
    );
  }

  async getVocabProgress(
    accountId: string,
    ageGroup: AgeGroup
  ): Promise<VocabProgress> {
    const folderId = await this.getSessionsFolderId();
    const raw = await this.readJson<VocabProgress | null>(
      folderId,
      `${accountId}_vocab.json`,
      null
    );
    if (!raw) {
      return createDefaultVocabProgress(accountId, ageGroup);
    }
    return normalizeVocabProgress(raw, accountId, ageGroup);
  }

  async saveVocabProgress(progress: VocabProgress): Promise<void> {
    const folderId = await this.getSessionsFolderId();
    await this.writeJson(
      folderId,
      `${progress.accountId}_vocab.json`,
      progress
    );
  }

  async appendSession(session: SessionRecord): Promise<void> {
    const folderId = await this.getSessionsFolderId();
    const dateKey = session.startedAt.slice(0, 10);
    const fileName = `${session.accountId}_${dateKey}.json`;
    const existing = await this.readJson<SessionRecord[]>(
      folderId,
      fileName,
      []
    );
    const idx = existing.findIndex((s) => s.id === session.id);
    if (idx >= 0) {
      existing[idx] = session;
    } else {
      existing.unshift(session);
    }
    await this.writeJson(folderId, fileName, existing);
  }

  async listSessions(accountId: string, limit = 20): Promise<SessionRecord[]> {
    const folderId = await this.getSessionsFolderId();
    const escapedPrefix = `${accountId}_`.replace(/'/g, "\\'");
    const res = await this.drive.files.list({
      q: `name contains '${escapedPrefix}' and '${folderId}' in parents and trashed = false`,
      orderBy: "name desc",
      fields: "files(id, name)",
      pageSize: 15,
    });
    const files = (res.data.files ?? []).filter(
      (f) =>
        f.name &&
        f.name.endsWith(".json") &&
        !f.name.endsWith("_memory.json") &&
        !f.name.endsWith("_vocab.json")
    );

    const results: SessionRecord[] = [];
    for (const file of files) {
      if (results.length >= limit || !file.name) break;
      const items = await this.readJson<SessionRecord[]>(
        folderId,
        file.name,
        []
      );
      results.push(...items);
    }
    return results
      .sort((a, b) => b.startedAt.localeCompare(a.startedAt))
      .slice(0, limit);
  }
}
