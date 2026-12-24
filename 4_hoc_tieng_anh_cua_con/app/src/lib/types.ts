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

export type OculusVisemeKey =
  | "sil"
  | "PP"
  | "FF"
  | "TH"
  | "DD"
  | "kk"
  | "CH"
  | "SS"
  | "nn"
  | "RR"
  | "aa"
  | "E"
  | "I"
  | "O"
  | "U";

export type OculusVisemeWeights = Record<OculusVisemeKey, number>;

export interface AudioVisemeMetrics {
  amplitude: number; // 0..1 overall RMS loudness
  lowEnergy: number; // 0..1 low-mid band (~180-750Hz, rounded O/U vowels)
  midEnergy: number; // 0..1 mid band (~750-2450Hz, open A/E/I vowels)
  highEnergy: number; // 0..1 high band (~2450-6000Hz, consonants/sibilants)
  visemes?: OculusVisemeWeights; // 15-channel Oculus Viseme weights (0..1)
  plosive?: number; // 0..1 bilabial onset strength (P/B/M)
  sibilant?: number; // 0..1 fricative/sibilant energy (S/SH/F/TH)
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
  visemeAtlasPath?: string; // 5x3 15-Oculus-Viseme photorealistic mouth atlas (WebP)
  modelPath?: string; // Backup 3D ARKit GLB model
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

export type BillingTier = "free" | "paid";
export type AccountBillingMode = "free_only" | "user_choice" | "paid_preferred";
export type PaidExhaustedAction = "fallback_free" | "block";

export interface AccountQuotaConfig {
  paidDailyMinutes: number;
  paidMonthlyMinutes: number;
  maxSessionMinutes: number;
  freeDailySessionsLimit: number;
  whenPaidExhausted: PaidExhaustedAction;
}

export interface AccountQuotaUsageSnapshot {
  dayKey: string;
  monthKey: string;
  paidSecondsToday: number;
  paidSecondsMonth: number;
  freeSessionsToday: number;
  paidSessionsToday: number;
  estimatedCostUsdMonth: number;
}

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
  billingMode?: AccountBillingMode;
  quota?: Partial<AccountQuotaConfig>;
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
  vocabPracticed?: VocabWordOutcome[];
  unitProgressNote?: string;
  pronunciationFeedbackVi?: string[];
  homePlayTipVi?: string;
}

export type VocabWordStatus = "new" | "learning" | "mastered";

export type PlacementStatus = "pending" | "completed" | "skipped";

export type VocabOutcomeKind =
  | "heard"
  | "needs_pronunciation"
  | "repeated"
  | "used_independently";

export interface CurriculumWord {
  id: string;
  word: string;
  viMeaning: string;
  example: string;
}

export interface CurriculumUnit {
  id: string;
  order: number;
  level: number;
  levelLabel: string;
  ageGroup: AgeGroup;
  title: string;
  themeVi: string;
  sourceStandard: string;
  description: string;
  words: CurriculumWord[];
  isAiGenerated?: boolean;
}

export interface CustomVocabItem {
  id: string;
  word: string;
  viMeaning?: string;
  addedAt: string;
  source: "parent";
}

export interface WordProgress {
  wordId: string;
  word: string;
  status: VocabWordStatus;
  exposures: number;
  correctUses: number;
  lastPracticedAt?: string;
  nextReviewAt?: string;
  reviewStage: number; // 0=new, 1=1d, 2=3d, 3=7d, 4=14d
}

export interface VocabProgress {
  accountId: string;
  ageGroup: AgeGroup;
  placementStatus: PlacementStatus;
  currentUnitId: string;
  wordStates: Record<string, WordProgress>;
  customWords: CustomVocabItem[];
  generatedUnits?: CurriculumUnit[];
  placementNote?: string;
  syncedSessionIds?: string[];
  updatedAt: string;
}

export interface SessionVocabWordRef {
  id: string;
  word: string;
  viMeaning: string;
  example?: string;
  isCustom?: boolean;
}

export interface SessionVocabPlan {
  mode: "placement" | "roadmap";
  unitId: string;
  unitTitle: string;
  unitThemeVi: string;
  targetWords: SessionVocabWordRef[];
  reviewWords: SessionVocabWordRef[];
}

export interface VocabWordOutcome {
  wordId: string;
  word: string;
  outcome: VocabOutcomeKind;
}

export interface SessionVocabEvaluation {
  mode: "placement" | "roadmap";
  wordOutcomes: VocabWordOutcome[];
  recommendedUnitId?: string;
  knownWordIds?: string[];
  placementNote?: string;
}

export interface VocabSummaryStats {
  placementStatus: PlacementStatus;
  currentUnitId: string;
  currentUnitOrder: number;
  currentUnitTitle: string;
  currentUnitThemeVi: string;
  currentUnitMastered: number;
  currentUnitTotal: number;
  totalUnits: number;
  totalMastered: number;
  totalLearning: number;
  dueForReview: number;
  customWordsCount: number;
}

export interface SessionRecord {
  id: string;
  accountId: string;
  avatarId: AvatarId;
  startedAt: string;
  endedAt: string;
  durationSec: number;
  billingTier?: BillingTier;
  sessionStatus?: "active" | "completed";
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
