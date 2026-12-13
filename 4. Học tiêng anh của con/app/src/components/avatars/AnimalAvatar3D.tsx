"use client";

import React from "react";
import type { AudioVisemeMetrics, AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { AnimatedPortraitAvatar } from "./AnimatedPortraitAvatar";

interface AnimalAvatar3DProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  amplitude: number; // 0..1 speaker amplitude
  audioMetrics?: AudioVisemeMetrics;
  micLevel: number; // 0..1 mic input level
  latestAssistantText?: string | null;
  size?: number;
}

export function AnimalAvatar3D({
  avatar,
  state,
  amplitude,
  audioMetrics,
  micLevel,
  latestAssistantText,
  size = 260,
}: AnimalAvatar3DProps) {
  const resolvedMetrics: AudioVisemeMetrics = audioMetrics ?? {
    amplitude,
    lowEnergy: 0,
    midEnergy: amplitude,
    highEnergy: 0,
  };

  return (
    <div className="flex flex-col items-center gap-2.5 select-none">
      <AnimatedPortraitAvatar
        avatar={avatar}
        state={state}
        audioMetrics={resolvedMetrics}
        micLevel={micLevel}
        latestAssistantText={latestAssistantText}
        size={size}
        variant="animal"
      />
    </div>
  );
}
