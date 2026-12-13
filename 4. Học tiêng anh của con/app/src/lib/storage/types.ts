import type {
  Account,
  AccountsStore,
  AgeGroup,
  MemorySnapshot,
  SessionRecord,
  VocabProgress,
} from "@/lib/types";

export interface StorageAdapter {
  readonly mode: "google-drive" | "local";
  getAccounts(): Promise<Account[]>;
  saveAccounts(store: AccountsStore): Promise<void>;
  getMemory(accountId: string): Promise<MemorySnapshot>;
  saveMemory(snapshot: MemorySnapshot): Promise<void>;
  getVocabProgress(accountId: string, ageGroup: AgeGroup): Promise<VocabProgress>;
  saveVocabProgress(progress: VocabProgress): Promise<void>;
  appendSession(session: SessionRecord): Promise<void>;
  listSessions(accountId: string, limit?: number): Promise<SessionRecord[]>;
}
