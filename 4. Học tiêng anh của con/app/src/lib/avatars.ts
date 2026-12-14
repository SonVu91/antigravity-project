import type {
  AgeGroup,
  AgeGroupProfile,
  AvatarCategory,
  AvatarDefinition,
  AvatarId,
  GeminiVoiceName,
} from "./types";

export const AGE_GROUPS: AgeGroupProfile[] = [
  {
    id: "2-3",
    label: "2–3 Years (Toddler Immersion)",
    shortLabel: "2–3 yrs",
    avatarCategory: "animal",
    defaultAvatar: "puppy",
    showSubtitlesByDefault: false,
    showSummaryAtEnd: false,
    uiTheme: "playful",
    description:
      "Slow, cheerful voice, 2–4 word phrases, animal sounds, zero-reading giant buttons.",
  },
  {
    id: "4-5",
    label: "4–5 Years (Kindergarten)",
    shortLabel: "4–5 yrs",
    avatarCategory: "animal",
    defaultAvatar: "kitty",
    showSubtitlesByDefault: false,
    showSummaryAtEnd: false,
    uiTheme: "playful",
    description:
      "Short 3–5 word sentences, either-or choices, playful riddles & visual topic cards.",
  },
  {
    id: "6-8",
    label: "6–8 Years (Primary Starters)",
    shortLabel: "6–8 yrs",
    avatarCategory: "animal",
    defaultAvatar: "dino",
    showSubtitlesByDefault: true,
    showSummaryAtEnd: false,
    uiTheme: "playful",
    description:
      "Complete simple sentences, daily Q&A, mini roleplay, gentle recasting.",
  },
  {
    id: "9-12",
    label: "9–12 Years (Daily Speaking Mentor)",
    shortLabel: "9–12 yrs",
    avatarCategory: "teacher",
    defaultAvatar: "teacher_emma",
    showSubtitlesByDefault: true,
    showSummaryAtEnd: true,
    uiTheme: "modern",
    description:
      "Friendly young teacher, school stories, roleplay adventures, end-of-session takeaways.",
  },
  {
    id: "13+",
    label: "13+ & Adults (Fluency Partner)",
    shortLabel: "13+ / Adult",
    avatarCategory: "teacher",
    defaultAvatar: "teacher_leo",
    showSubtitlesByDefault: true,
    showSummaryAtEnd: true,
    uiTheme: "modern",
    description:
      "Natural daily English fluency partner, native phrasing tips & end-of-session review.",
  },
];

export const AVATARS: Record<AvatarId, AvatarDefinition> = {
  puppy: {
    id: "puppy",
    name: "Buddy",
    displayRole: "Playful Puppy",
    category: "animal",
    defaultVoice: "Leda",
    accentColor: "#F59E0B",
    bgGradient: "from-amber-100 via-orange-50 to-yellow-100",
    personalityNote:
      "You are Buddy the cheerful puppy! You love high-fives, wagging your tail, and playful woofs.",
    imagePath: "/avatars/animal-puppy.png",
    visemeAtlasPath: "/avatars/atlases/puppy_visemes.webp",
    frames: {
      idle: "/avatars/frames/puppy/idle.jpg",
      "mouth-small": "/avatars/frames/puppy/mouth-small.jpg",
      "mouth-wide": "/avatars/animal-puppy.png",
      "mouth-round": "/avatars/frames/puppy/mouth-round.jpg",
      blink: "/avatars/frames/puppy/blink.jpg",
      thinking: "/avatars/frames/puppy/thinking.jpg",
      happy: "/avatars/frames/puppy/happy.jpg",
    },
  },
  kitty: {
    id: "kitty",
    name: "Mimi",
    displayRole: "Sweet Kitty",
    category: "animal",
    defaultVoice: "Zephyr",
    accentColor: "#EC4899",
    bgGradient: "from-pink-100 via-rose-50 to-amber-50",
    personalityNote:
      "You are Mimi the gentle, curious kitty! You are warm, encouraging, and occasionally add a cute soft meow.",
    imagePath: "/avatars/animal-kitty.png",
    visemeAtlasPath: "/avatars/atlases/kitty_visemes.webp",
    frames: {
      idle: "/avatars/animal-kitty.png",
      "mouth-small": "/avatars/frames/kitty/mouth-small.jpg",
      "mouth-wide": "/avatars/frames/kitty/mouth-wide.jpg",
      "mouth-round": "/avatars/frames/kitty/mouth-round.jpg",
      blink: "/avatars/frames/kitty/blink.jpg",
      thinking: "/avatars/frames/kitty/thinking.jpg",
      happy: "/avatars/frames/kitty/happy.jpg",
    },
  },
  bear: {
    id: "bear",
    name: "Bobo",
    displayRole: "Cozy Bear",
    category: "animal",
    defaultVoice: "Charon",
    accentColor: "#B45309",
    bgGradient: "from-orange-100 via-amber-50 to-emerald-50",
    personalityNote:
      "You are Bobo the friendly teddy bear! You speak calmly, patiently, and give big cozy encouragement.",
    imagePath: "/avatars/animal-bear.png",
    visemeAtlasPath: "/avatars/atlases/bear_visemes.webp",
    frames: {
      idle: "/avatars/animal-bear.png",
      "mouth-small": "/avatars/frames/bear/mouth-small.jpg",
      "mouth-wide": "/avatars/frames/bear/mouth-wide.jpg",
      "mouth-round": "/avatars/frames/bear/mouth-round.jpg",
      blink: "/avatars/frames/bear/blink.jpg",
      thinking: "/avatars/frames/bear/thinking.jpg",
      happy: "/avatars/frames/bear/happy.jpg",
    },
  },
  dino: {
    id: "dino",
    name: "Pip",
    displayRole: "Funny Dino",
    category: "animal",
    defaultVoice: "Kore",
    accentColor: "#10B981",
    bgGradient: "from-emerald-100 via-teal-50 to-sky-100",
    personalityNote:
      "You are Pip the silly baby dinosaur! You love fun facts, adventures, and giggling with kids.",
    imagePath: "/avatars/animal-dino.png",
    visemeAtlasPath: "/avatars/atlases/dino_visemes.webp",
    frames: {
      idle: "/avatars/frames/dino/idle.jpg",
      "mouth-small": "/avatars/frames/dino/mouth-small.jpg",
      "mouth-wide": "/avatars/animal-dino.png",
      "mouth-round": "/avatars/frames/dino/mouth-round.jpg",
      blink: "/avatars/frames/dino/blink.jpg",
      thinking: "/avatars/frames/dino/thinking.jpg",
      happy: "/avatars/frames/dino/happy.jpg",
    },
  },
  teacher_emma: {
    id: "teacher_emma",
    name: "Teacher Emma",
    displayRole: "English Teacher",
    category: "teacher",
    defaultVoice: "Aoede",
    accentColor: "#4F46E5",
    bgGradient: "from-slate-50 via-indigo-50/70 to-sky-50",
    personalityNote:
      "You are Teacher Emma, a warm, modern, encouraging young English teacher who makes daily conversation feel effortless and fun.",
    imagePath: "/avatars/teacher-emma.png",
    visemeAtlasPath: "/avatars/atlases/teacher_emma_visemes.webp",
    modelPath: "/models/teacher-emma.glb",
    frames: {
      idle: "/avatars/teacher-emma.png",
      "mouth-small": "/avatars/frames/teacher_emma/mouth-small.jpg",
      "mouth-wide": "/avatars/frames/teacher_emma/mouth-wide.jpg",
      "mouth-round": "/avatars/frames/teacher_emma/mouth-round.jpg",
      blink: "/avatars/frames/teacher_emma/blink.jpg",
      thinking: "/avatars/frames/teacher_emma/thinking.jpg",
      happy: "/avatars/frames/teacher_emma/happy.jpg",
    },
  },
  teacher_leo: {
    id: "teacher_leo",
    name: "Teacher Leo",
    displayRole: "English Coach",
    category: "teacher",
    defaultVoice: "Charon",
    accentColor: "#0284C7",
    bgGradient: "from-slate-50 via-sky-50/80 to-indigo-50",
    personalityNote:
      "You are Teacher Leo, an energetic, approachable young English speaking coach who keeps conversations lively, natural, and confidence-building.",
    imagePath: "/avatars/teacher-leo.png",
    visemeAtlasPath: "/avatars/atlases/teacher_leo_visemes.webp",
    modelPath: "/models/teacher-leo.glb",
    frames: {
      idle: "/avatars/teacher-leo.png",
      "mouth-small": "/avatars/frames/teacher_leo/mouth-small.jpg",
      "mouth-wide": "/avatars/frames/teacher_leo/mouth-wide.jpg",
      "mouth-round": "/avatars/frames/teacher_leo/mouth-round.jpg",
      blink: "/avatars/frames/teacher_leo/blink.jpg",
      thinking: "/avatars/frames/teacher_leo/thinking.jpg",
      happy: "/avatars/frames/teacher_leo/happy.jpg",
    },
  },
};

export const GEMINI_VOICES: { id: GeminiVoiceName; label: string }[] = [
  { id: "Puck", label: "Puck (Upbeat & Playful)" },
  { id: "Zephyr", label: "Zephyr (Bright & Clear)" },
  { id: "Charon", label: "Charon (Warm & Calm)" },
  { id: "Fenrir", label: "Fenrir (Excitable & Fun)" },
  { id: "Aoede", label: "Aoede (Warm Female Teacher)" },
  { id: "Orus", label: "Orus (Energetic Male Coach)" },
  { id: "Kore", label: "Kore (Clear & Firm)" },
  { id: "Leda", label: "Leda (Soft & Friendly)" },
];

export function getAgeGroupProfile(ageGroup: AgeGroup): AgeGroupProfile {
  return AGE_GROUPS.find((g) => g.id === ageGroup) ?? AGE_GROUPS[3];
}

export function getAllAvatars(): AvatarDefinition[] {
  return Object.values(AVATARS);
}

/**
 * Returns ALL 6 AI avatars for every age group (no age lock),
 * ordering the age group's recommended category first for quick selection.
 */
export function getAvatarsForAgeGroup(ageGroup: AgeGroup): AvatarDefinition[] {
  const preferredCategory: AvatarCategory =
    getAgeGroupProfile(ageGroup).avatarCategory;
  const all = Object.values(AVATARS);
  return [
    ...all.filter((a) => a.category === preferredCategory),
    ...all.filter((a) => a.category !== preferredCategory),
  ];
}

export function resolveAvatarForAccount(
  ageGroup: AgeGroup,
  requestedAvatar?: AvatarId | null
): AvatarDefinition {
  if (requestedAvatar && AVATARS[requestedAvatar]) {
    return AVATARS[requestedAvatar];
  }
  const defaultId = getAgeGroupProfile(ageGroup).defaultAvatar;
  return AVATARS[defaultId] ?? AVATARS.teacher_emma;
}

export function resolveVoiceForAvatar(
  avatar: AvatarDefinition,
  voiceOverride?: GeminiVoiceName | null
): GeminiVoiceName {
  return voiceOverride ?? avatar.defaultVoice;
}
