export type AvatarEmotion = "friendly" | "happy" | "thinking" | "surprised";

const EMOTION_TAG_REGEX = /\[(friendly|happy|encouraging|thinking|surprised)\]/gi;

const SURPRISED_REGEX =
  /\b(wow|whoa|woah|oh really|no way|unbelievable|incredible|guess what|oh my|surprise|surprising|amazing!)\b|!\s*\?/i;

const HAPPY_REGEX =
  /\b(great job|good job|awesome|fantastic|wonderful|brilliant|excellent|well done|proud of you|yay|hooray|bravo|high five|love that|super|nice work|spot on|perfect)\b/i;

const THINKING_REGEX =
  /\b(hmm+|let'?s see|let me think|i wonder|interesting question|what do you think|how about|why do you)\b|\?\s*$/i;

/**
 * Strips optional bracketed emotion tags (e.g. [happy], [thinking], [surprised])
 * so subtitles always display clean natural English text.
 */
export function stripEmotionTags(text: string): string {
  return text.replace(EMOTION_TAG_REGEX, "").replace(/\s{2,}/g, " ").trim();
}

/**
 * Detects contextual emotion from AI tutor text safely without requiring
 * Gemini Live Native Audio to speak bracket tags aloud.
 * Explicit bracket tags (if present) take priority, followed by natural English cues.
 */
export function detectAvatarEmotion(
  text: string | null | undefined
): AvatarEmotion {
  if (!text || !text.trim()) return "friendly";

  // 1. Check explicit optional tags first
  const tagMatches = [...text.matchAll(EMOTION_TAG_REGEX)];
  if (tagMatches.length > 0) {
    const lastTag = tagMatches[tagMatches.length - 1][1].toLowerCase();
    if (lastTag === "happy" || lastTag === "encouraging") return "happy";
    if (lastTag === "thinking") return "thinking";
    if (lastTag === "surprised") return "surprised";
    return "friendly";
  }

  // 2. Natural conversational English cue detection
  const clean = text.trim();
  if (SURPRISED_REGEX.test(clean)) return "surprised";
  if (HAPPY_REGEX.test(clean)) return "happy";
  if (THINKING_REGEX.test(clean)) return "thinking";

  return "friendly";
}
