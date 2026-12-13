"use client";

import React from "react";
import type { AudioVisemeMetrics, AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { LivePortrait25DStage } from "./LivePortrait25DStage";
import { PhotorealisticLivePortraitStage } from "./PhotorealisticLivePortraitStage";
import { TalkingHead3DStage } from "./TalkingHead3DStage";

interface TeacherAvatarProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  amplitude: number; // 0..1 speaker amplitude
  audioMetrics?: AudioVisemeMetrics;
  getAudioMetrics?: () => AudioVisemeMetrics;
  micLevel: number; // 0..1 mic input level
  latestAssistantText?: string | null;
  size?: number;
}

export function TeacherAvatar({
  avatar,
  state,
  amplitude,
  audioMetrics,
  getAudioMetrics,
  micLevel,
  latestAssistantText,
  size = 292,
}: TeacherAvatarProps) {
  const resolvedMetrics: AudioVisemeMetrics = audioMetrics ?? {
    amplitude,
    lowEnergy: 0,
    midEnergy: amplitude,
    highEnergy: 0,
  };
  const stageHeight = Math.round(size * 1.08);

  return (
    <div className="flex flex-col items-center gap-2.5 select-none">
      {avatar.visemeAtlasPath ? (
        <PhotorealisticLivePortraitStage
          avatar={avatar}
          state={state}
          audioMetrics={resolvedMetrics}
          getAudioMetrics={getAudioMetrics}
          micLevel={micLevel}
          latestAssistantText={latestAssistantText}
          width={size}
          height={stageHeight}
        />
      ) : avatar.modelPath ? (
        <TalkingHead3DStage
          avatar={avatar}
          state={state}
          audioMetrics={resolvedMetrics}
          getAudioMetrics={getAudioMetrics}
          micLevel={micLevel}
          latestAssistantText={latestAssistantText}
          width={size}
          height={stageHeight}
        />
      ) : (
        <LivePortrait25DStage
          avatar={avatar}
          state={state}
          audioMetrics={resolvedMetrics}
          getAudioMetrics={getAudioMetrics}
          micLevel={micLevel}
          latestAssistantText={latestAssistantText}
          width={size}
          height={stageHeight}
        />
      )}
    </div>
  );
}
