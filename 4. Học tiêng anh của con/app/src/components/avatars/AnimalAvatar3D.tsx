"use client";

import React from "react";
import type { AudioVisemeMetrics, AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { LivePortrait25DStage } from "./LivePortrait25DStage";

interface AnimalAvatar3DProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  amplitude: number; // 0..1 speaker amplitude
  audioMetrics?: AudioVisemeMetrics;
  getAudioMetrics?: () => AudioVisemeMetrics;
  micLevel: number; // 0..1 mic input level
  latestAssistantText?: string | null;
  size?: number;
}

export function AnimalAvatar3D({
  avatar,
  state,
  amplitude,
  audioMetrics,
  getAudioMetrics,
  micLevel,
  latestAssistantText,
  size = 286,
}: AnimalAvatar3DProps) {
  const resolvedMetrics: AudioVisemeMetrics = audioMetrics ?? {
    amplitude,
    lowEnergy: 0,
    midEnergy: amplitude,
    highEnergy: 0,
  };

  return (
    <div className="flex flex-col items-center gap-2.5 select-none">
      <LivePortrait25DStage
        avatar={avatar}
        state={state}
        audioMetrics={resolvedMetrics}
        getAudioMetrics={getAudioMetrics}
        micLevel={micLevel}
        latestAssistantText={latestAssistantText}
        width={size}
        height={Math.round(size * 1.06)}
      />
    </div>
  );
}
