export type AgeGroup = "2-3" | "4-5" | "6-8" | "9-12" | "13+";

export type AnimalAvatarId = "puppy" | "kitty" | "bear" | "dino";
export type TeacherAvatarId = "teacher_emma" | "teacher_leo";
export type AvatarId = AnimalAvatarId | TeacherAvatarId;

export type AvatarCategory = "animal" | "teacher";

export type GeminiVoiceName =
  | "Puck"
  | "Zephyr"
  | "Charon"
  | "Fenrir"
  | "Aoede"
  | "Orus"
  | "Kore"
  | "Leda";

export interface AvatarDefinition {
  id: AvatarId;
  name: string;
  displayRole: string;
  category: AvatarCategory;
  defaultVoice: GeminiVoiceName;
  accentColor: string;
  bgGradient: string;
  personalityNote: string;
  imagePath?: string; // Used for teacher portraits
}

export interface AgeGroupProfile {
  id: AgeGroup;
  label: string;
  shortLabel: string;
  avatarCategory: AvatarCategory;
  defaultAvatar: AvatarId;
  showSubtitlesByDefault: boolean;
  showSummaryAtEnd: boolean;
  uiTheme: "playful" | "modern";
  description: string;
}

export type AccountStatus = "pending" | "active" | "disabled";

export interface Account {
  id: string;
  name: string;
  ageGroup: AgeGroup;
  defaultAvatar: AvatarId;
  voiceOverride: GeminiVoiceName | null;
  accessCode: string;
  active: boolean;
  status?: AccountStatus;
  email?: string;
  registerNote?: string;
  sessionVersion?: number;
  approvedAt?: string;
  interests: string[];
  todayHint: string;
  createdAt: string;
  updatedAt: string;
}

export interface AccountsStore {
  accounts: Account[];
}

export interface TranscriptTurn {
  role: "user" | "assistant";
  text: string;
  timestamp: string;
  viTranslation?: string;
}

export interface SessionSummary {
  greatJob: string[];
  tipsAndNewWords: string[];
  shortMemoryNote: string;
}

export interface SessionRecord {
  id: string;
  accountId: string;
  avatarId: AvatarId;
  startedAt: string;
  endedAt: string;
  durationSec: number;
  topicSelected?: string;
  transcript: TranscriptTurn[];
  summary?: SessionSummary;
}

export interface MemoryItem {
  date: string;
  note: string;
}

export interface MemorySnapshot {
  accountId: string;
  recentNotes: MemoryItem[];
  updatedAt: string;
}

export interface QuickTopic {
  id: string;
  title: string;
  emoji: string;
  promptCue: string;
  colorClass: string;
}
