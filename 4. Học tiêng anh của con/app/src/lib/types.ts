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

export type AvatarFrameKey =
  | "idle"
  | "mouth-small"
  | "mouth-wide"
  | "mouth-round"
  | "blink"
  | "thinking"
  | "happy";

export type AvatarFrames = Record<AvatarFrameKey, string>;

export interface AudioVisemeMetrics {
  amplitude: number; // 0..1 overall RMS loudness
  lowEnergy: number; // 0..1 low-mid band (~180-750Hz, rounded O/U vowels)
  midEnergy: number; // 0..1 mid band (~750-2450Hz, open A/E/I vowels)
  highEnergy: number; // 0..1 high band (~2450-6000Hz, consonants/sibilants)
}

export interface AvatarDefinition {
  id: AvatarId;
  name: string;
  displayRole: string;
  category: AvatarCategory;
  defaultVoice: GeminiVoiceName;
  accentColor: string;
  bgGradient: string;
  personalityNote: string;
  imagePath?: string; // Primary preview portrait
  modelPath?: string; // 3D ARKit GLB model for realistic WebGL teachers
  frames: AvatarFrames; // Pre-aligned fallback expression & lip-sync frames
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
