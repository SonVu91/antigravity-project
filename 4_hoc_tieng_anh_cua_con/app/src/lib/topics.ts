import type { AgeGroup, QuickTopic } from "./types";

const TODDLER_TOPICS: QuickTopic[] = [
  {
    id: "animals",
    title: "Animals",
    emoji: "🐶",
    promptCue: "Let's talk about cute animals and make fun animal sounds together!",
    colorClass: "bg-amber-100 hover:bg-amber-200 border-amber-300 text-amber-900",
  },
  {
    id: "colors",
    title: "Colors",
    emoji: "🌈",
    promptCue: "Let's play a super simple color game! Ask me about red, blue, or yellow.",
    colorClass: "bg-sky-100 hover:bg-sky-200 border-sky-300 text-sky-900",
  },
  {
    id: "fruits",
    title: "Yummy Fruits",
    emoji: "🍌",
    promptCue: "Let's talk about yummy fruits like apple, banana, and orange!",
    colorClass: "bg-emerald-100 hover:bg-emerald-200 border-emerald-300 text-emerald-900",
  },
  {
    id: "toys",
    title: "My Toys",
    emoji: "🚗",
    promptCue: "Let's talk about fun toys like cars, balls, and teddy bears!",
    colorClass: "bg-pink-100 hover:bg-pink-200 border-pink-300 text-pink-900",
  },
];

const PRIMARY_TOPICS: QuickTopic[] = [
  {
    id: "morning",
    title: "My Day",
    emoji: "☀️",
    promptCue: "Ask me about my day today — what I did, ate, or played!",
    colorClass: "bg-amber-100 hover:bg-amber-200 border-amber-300 text-amber-900",
  },
  {
    id: "zoo",
    title: "At the Zoo",
    emoji: "🦁",
    promptCue: "Let's pretend we are visiting a zoo! Ask me what animals we see.",
    colorClass: "bg-emerald-100 hover:bg-emerald-200 border-emerald-300 text-emerald-900",
  },
  {
    id: "shop",
    title: "Ice Cream Shop",
    emoji: "🍦",
    promptCue: "Let's do a fun mini roleplay! You are the ice cream shop helper and I am buying ice cream.",
    colorClass: "bg-pink-100 hover:bg-pink-200 border-pink-300 text-pink-900",
  },
  {
    id: "story",
    title: "Mini Story",
    emoji: "📖",
    promptCue: "Tell me a short interactive adventure story and let me choose what happens next!",
    colorClass: "bg-sky-100 hover:bg-sky-200 border-sky-300 text-sky-900",
  },
];

const MENTOR_TOPICS: QuickTopic[] = [
  {
    id: "school_day",
    title: "My Day at School",
    emoji: "🎒",
    promptCue: "Ask me about my day at school, my friends, and what was interesting today.",
    colorClass: "bg-white hover:bg-indigo-50 border-slate-200 text-slate-800",
  },
  {
    id: "roleplay",
    title: "Roleplay Adventure",
    emoji: "🎭",
    promptCue: "Start a fun real-life roleplay scenario with me (like ordering food at a café, traveling, or shopping).",
    colorClass: "bg-white hover:bg-indigo-50 border-slate-200 text-slate-800",
  },
  {
    id: "story_collab",
    title: "Story Co-Writer",
    emoji: "✨",
    promptCue: "Let's create an exciting story together! Start with 2 sentences and ask me what happens next.",
    colorClass: "bg-white hover:bg-indigo-50 border-slate-200 text-slate-800",
  },
  {
    id: "fun_facts",
    title: "Fun Facts & Debate",
    emoji: "🚀",
    promptCue: "Ask me a fun thought-provoking question or friendly 'would you rather' debate topic.",
    colorClass: "bg-white hover:bg-indigo-50 border-slate-200 text-slate-800",
  },
];

const ADULT_TOPICS: QuickTopic[] = [
  {
    id: "daily_chat",
    title: "Daily Catch-Up",
    emoji: "☕",
    promptCue: "Let's have a relaxed natural daily catch-up conversation about how my day is going.",
    colorClass: "bg-white hover:bg-sky-50 border-slate-200 text-slate-800",
  },
  {
    id: "real_life",
    title: "Real-Life Roleplay",
    emoji: "✈️",
    promptCue: "Let's practice a practical real-life scenario such as travel, dining, or meeting new people.",
    colorClass: "bg-white hover:bg-sky-50 border-slate-200 text-slate-800",
  },
  {
    id: "work_study",
    title: "Work & Study",
    emoji: "💼",
    promptCue: "Let's discuss goals, projects, or something interesting I am learning or working on.",
    colorClass: "bg-white hover:bg-sky-50 border-slate-200 text-slate-800",
  },
  {
    id: "opinion",
    title: "Hot Topic & Opinion",
    emoji: "💡",
    promptCue: "Bring up an interesting everyday topic or light debate so I can practice expressing opinions fluently.",
    colorClass: "bg-white hover:bg-sky-50 border-slate-200 text-slate-800",
  },
];

export function getQuickTopicsForAgeGroup(ageGroup: AgeGroup): QuickTopic[] {
  switch (ageGroup) {
    case "2-3":
    case "4-5":
      return TODDLER_TOPICS;
    case "6-8":
      return PRIMARY_TOPICS;
    case "9-12":
      return MENTOR_TOPICS;
    case "13+":
      return ADULT_TOPICS;
  }
}
