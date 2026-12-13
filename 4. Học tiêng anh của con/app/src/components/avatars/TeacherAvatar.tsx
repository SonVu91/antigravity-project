"use client";

import React from "react";
import type { AudioVisemeMetrics, AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { AnimatedPortraitAvatar } from "./AnimatedPortraitAvatar";

interface TeacherAvatarProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  amplitude: number; // 0..1 speaker amplitude
  audioMetrics?: AudioVisemeMetrics;
  micLevel: number; // 0..1 mic input level
  latestAssistantText?: string | null;
  size?: number;
}

export function TeacherAvatar({
  avatar,
  state,
  amplitude,
  audioMetrics,
  micLevel,
  latestAssistantText,
  size = 240,
}: TeacherAvatarProps) {
  const resolvedMetrics: AudioVisemeMetrics = audioMetrics ?? {
    amplitude,
    lowEnergy: 0,
    midEnergy: amplitude,
    highEnergy: 0,
  };

  const statusLabel =
    state === "connecting"
      ? "Connecting..."
      : state === "speaking"
      ? "Speaking"
      : state === "thinking"
      ? "Thinking..."
      : state === "listening"
      ? "Listening"
      : state === "error"
      ? "Offline"
      : "Ready to talk";

  const statusDotClass =
    state === "speaking"
      ? "bg-indigo-500 animate-pulse"
      : state === "listening"
      ? "bg-emerald-500 animate-pulse"
      : state === "thinking" || state === "connecting"
      ? "bg-amber-500 animate-bounce"
      : state === "error"
      ? "bg-rose-500"
      : "bg-slate-400";

  return (
    <div className="flex flex-col items-center gap-3 select-none">
      <AnimatedPortraitAvatar
        avatar={avatar}
        state={state}
        audioMetrics={resolvedMetrics}
        micLevel={micLevel}
        latestAssistantText={latestAssistantText}
        size={size}
        variant="teacher"
      />

      {/* Status pill */}
      <div className="inline-flex items-center gap-2 rounded-full border border-slate-200/80 bg-white/90 px-3.5 py-1 text-xs font-semibold text-slate-700 shadow-sm backdrop-blur">
        <span className={`h-2 w-2 rounded-full ${statusDotClass}`} />
        <span>{statusLabel}</span>
      </div>
    </div>
  );
}
