"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type {
  AudioVisemeMetrics,
  AvatarDefinition,
  AvatarFrameKey,
} from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import {
  computeHeadMotion,
  detectPositiveEmotion,
  selectAvatarFrame,
  stabilizeAvatarFrame,
} from "@/lib/avatar-expression";

const FRAME_KEYS: AvatarFrameKey[] = [
  "idle",
  "mouth-small",
  "mouth-wide",
  "mouth-round",
  "blink",
  "thinking",
  "happy",
];

interface AnimatedPortraitAvatarProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  audioMetrics: AudioVisemeMetrics;
  micLevel: number;
  latestAssistantText?: string | null;
  size: number;
  variant: "animal" | "teacher";
}

export function AnimatedPortraitAvatar({
  avatar,
  state,
  audioMetrics,
  micLevel,
  latestAssistantText,
  size,
  variant,
}: AnimatedPortraitAvatarProps) {
  const isAnimal = variant === "animal";
  const amplitude = audioMetrics.amplitude;
  const isSpeaking = state === "speaking" || amplitude >= 0.055;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  // Natural periodic eye blink (every 3.0s - 5.2s for 140ms)
  const [isBlinking, setIsBlinking] = useState(false);
  useEffect(() => {
    let blinkTimeout: ReturnType<typeof setTimeout> | null = null;
    let nextTimeout: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    const scheduleNextBlink = () => {
      const delayMs = 2900 + Math.random() * 2300;
      nextTimeout = setTimeout(() => {
        if (cancelled) return;
        setIsBlinking(true);
        blinkTimeout = setTimeout(() => {
          if (cancelled) return;
          setIsBlinking(false);
          scheduleNextBlink();
        }, 145);
      }, delayMs);
    };

    scheduleNextBlink();
    return () => {
      cancelled = true;
      if (blinkTimeout) clearTimeout(blinkTimeout);
      if (nextTimeout) clearTimeout(nextTimeout);
    };
  }, [avatar.id]);

  // Brief happy beaming expression window when AI praises/cheers the learner
  const [isHappyActive, setIsHappyActive] = useState(false);
  const lastPositiveTextRef = useRef<string | null>(null);
  useEffect(() => {
    if (!latestAssistantText) return;
    if (
      latestAssistantText !== lastPositiveTextRef.current &&
      detectPositiveEmotion(latestAssistantText)
    ) {
      lastPositiveTextRef.current = latestAssistantText;
      setIsHappyActive(true);
      const timer = setTimeout(() => setIsHappyActive(false), 2600);
      return () => clearTimeout(timer);
    }
  }, [latestAssistantText]);

  // Reset positive cue when switching avatars
  useEffect(() => {
    lastPositiveTextRef.current = null;
    setIsHappyActive(false);
  }, [avatar.id]);

  // Compute stabilized active frame (mouth viseme or facial expression)
  const frameRef = useRef<{ frame: AvatarFrameKey; changedAtMs: number }>({
    frame: "idle",
    changedAtMs: 0,
  });

  const candidateFrame = selectAvatarFrame({
    state,
    audio: audioMetrics,
    isBlinking,
    isHappyActive,
  });

  const nowMs = typeof performance !== "undefined" ? performance.now() : Date.now();
  const stabilized = stabilizeAvatarFrame({
    previousFrame: frameRef.current.frame,
    candidateFrame,
    lastChangeMs: frameRef.current.changedAtMs,
    nowMs,
  });
  frameRef.current = {
    frame: stabilized.frame,
    changedAtMs: stabilized.changedAtMs,
  };
  const activeFrame = stabilized.frame;

  // Deduplicate frame URLs so shared base/wide images are only mounted once
  const uniqueFrameEntries = useMemo(() => {
    const byUrl = new Map<string, AvatarFrameKey[]>();
    for (const key of FRAME_KEYS) {
      const url = avatar.frames[key] || avatar.imagePath || "/avatars/animal-puppy.png";
      const existing = byUrl.get(url);
      if (existing) {
        existing.push(key);
      } else {
        byUrl.set(url, [key]);
      }
    }
    return Array.from(byUrl.entries());
  }, [avatar]);

  const activeUrl =
    avatar.frames[activeFrame] || avatar.imagePath || "/avatars/animal-puppy.png";
  const idleUrl =
    avatar.frames.idle || avatar.imagePath || "/avatars/animal-puppy.png";

  const activeEnergy = isSpeaking
    ? Math.max(isAnimal ? 0.18 : 0.15, amplitude)
    : isListening
    ? Math.max(isAnimal ? 0.06 : 0.05, micLevel)
    : 0;

  const ringScale1 = 1 + activeEnergy * 0.14;
  const ringScale2 = 1 + activeEnergy * (isAnimal ? 0.25 : 0.24);

  const headMotion = computeHeadMotion({
    category: variant,
    state,
    amplitude,
    micLevel,
    isHappyActive,
  });

  const frameSize = size - 28;
  const idleAnimClass =
    state === "idle"
      ? isAnimal
        ? "animate-float-slow"
        : "animate-breathe"
      : "";

  return (
    <div
      className="relative flex items-center justify-center"
      style={{ width: size, height: size }}
      data-avatar-id={avatar.id}
      data-avatar-state={state}
      data-avatar-frame={activeFrame}
    >
      {/* Outer reactive voice halo */}
      <div
        className="absolute inset-0 rounded-full transition-transform duration-100"
        style={{
          background: `radial-gradient(circle, ${avatar.accentColor}${
            isAnimal ? "40" : "30"
          } 0%, ${avatar.accentColor}00 72%)`,
          transform: `scale(${ringScale2})`,
        }}
      />
      <div
        className={`absolute inset-3 rounded-full transition-transform duration-75 ${
          isAnimal ? "border-4" : "border-2"
        }`}
        style={{
          borderColor: isSpeaking
            ? avatar.accentColor
            : isListening
            ? "#10B981"
            : isAnimal
            ? "#FFFFFF"
            : "#CBD5E1",
          opacity: isSpeaking || isListening ? (isAnimal ? 0.72 : 0.58) : isAnimal ? 0.55 : 0.25,
          transform: `scale(${ringScale1})`,
        }}
      />

      {/* Animated Portrait Frame */}
      <div
        className={`relative z-10 overflow-hidden rounded-full border-white ${
          isAnimal ? "border-[6px] shadow-2xl" : "border-4 shadow-xl"
        } ${idleAnimClass}`}
        style={{
          width: frameSize,
          height: frameSize,
          transform: `translateY(${headMotion.translateY}px) rotate(${headMotion.tiltDeg}deg) scale(${headMotion.scale})`,
          transition: isSpeaking
            ? "transform 85ms ease-out"
            : "transform 180ms ease-out",
        }}
      >
        {/* Stacked preloaded expression & viseme layers for 0ms flicker-free switching */}
        {uniqueFrameEntries.map(([url, keys]) => {
          const isActive = url === activeUrl;
          const isBase = url === idleUrl;
          return (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              key={url}
              src={url}
              alt={isBase ? avatar.name : ""}
              aria-hidden={!isActive}
              draggable={false}
              loading="eager"
              decoding="async"
              data-frame-keys={keys.join(",")}
              className="pointer-events-none absolute inset-0 h-full w-full object-cover transition-opacity duration-75"
              style={{
                opacity: isActive ? 1 : isBase ? 1 : 0,
                zIndex: isActive ? 2 : isBase ? 1 : 0,
              }}
            />
          );
        })}

        {/* Subtle speaking / thinking visualizer bars at bottom */}
        {(isSpeaking || isThinking) && (
          <div
            className={`absolute inset-x-0 bottom-0 z-10 flex items-end justify-center bg-gradient-to-t from-slate-900/50 to-transparent ${
              isAnimal ? "h-12 gap-1.5 pb-3" : "h-10 gap-1 pb-2.5"
            }`}
          >
            {[0.55, 0.9, 1, 0.85, 0.55].map((mult, i) => {
              const barH = isThinking
                ? (isAnimal ? 7 : 6) + ((i + 1) % 3) * (isAnimal ? 4 : 3)
                : Math.max(
                    isAnimal ? 6 : 5,
                    Math.min(isAnimal ? 26 : 24, amplitude * (isAnimal ? 30 : 28) * mult)
                  );
              return (
                <span
                  key={i}
                  className={`${
                    isAnimal ? "w-2 bg-white shadow-xs" : "w-1.5 bg-white/95"
                  } rounded-full transition-all duration-75`}
                  style={{ height: `${barH}px` }}
                />
              );
            })}
          </div>
        )}
      </div>

      {/* Subtle contextual expression badges (thinking dots / happy sparkles) */}
      {isThinking && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute right-3 top-3 z-20 flex items-center gap-1 rounded-full bg-white/95 px-2.5 py-1.5 shadow-md ring-1 ring-slate-200/80"
        >
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-400 [animation-delay:0ms]" />
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-500 [animation-delay:140ms]" />
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-400 [animation-delay:280ms]" />
        </div>
      )}

      {activeFrame === "happy" && !isThinking && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 z-20"
        >
          <span className="absolute right-4 top-5 animate-pulse text-lg text-amber-400 drop-shadow-sm">
            ✦
          </span>
          <span className="absolute left-5 top-8 animate-pulse text-sm text-amber-300 drop-shadow-sm [animation-delay:180ms]">
            ✦
          </span>
        </div>
      )}
    </div>
  );
}
