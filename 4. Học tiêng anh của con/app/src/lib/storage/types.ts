import type {
  Account,
  AccountsStore,
  MemorySnapshot,
  SessionRecord,
} from "@/lib/types";

export interface StorageAdapter {
  readonly mode: "google-drive" | "local";
  getAccounts(): Promise<Account[]>;
  saveAccounts(store: AccountsStore): Promise<void>;
  getMemory(accountId: string): Promise<MemorySnapshot>;
  saveMemory(snapshot: MemorySnapshot): Promise<void>;
  appendSession(session: SessionRecord): Promise<void>;
  listSessions(accountId: string, limit?: number): Promise<SessionRecord[]>;
}
