"use client";

import React, { useEffect, useState } from "react";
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

type TeacherRenderMode = "hd" | "3d";
const STORAGE_KEY = "teacher_avatar_render_mode_v2";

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
  const canToggle = Boolean(avatar.visemeAtlasPath && avatar.modelPath);
  const [renderMode, setRenderMode] = useState<TeacherRenderMode>(
    avatar.modelPath ? "3d" : "hd"
  );

  // Restore saved 3D/HD preference client-side (defaulting to 3D GLB)
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === "3d" || saved === "hd") {
        setRenderMode(saved);
      }
    } catch {
      // Ignore storage access restrictions
    }
  }, []);

  const handleToggleMode = (next: TeacherRenderMode) => {
    setRenderMode(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Ignore storage access restrictions
    }
  };

  const resolvedMetrics: AudioVisemeMetrics = audioMetrics ?? {
    amplitude,
    lowEnergy: 0,
    midEnergy: amplitude,
    highEnergy: 0,
  };
  const stageHeight = Math.round(size * 1.08);
  const use3D = renderMode === "3d" && Boolean(avatar.modelPath);

  return (
    <div className="relative flex flex-col items-center gap-2.5 select-none">
      <div className="relative">
        {use3D ? (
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
        ) : avatar.visemeAtlasPath ? (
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

        {/* Compact HD / 3D Switcher Pill in top-right corner */}
        {canToggle && (
          <div
            className="absolute top-3 right-3 z-40 flex items-center rounded-full bg-slate-900/45 p-0.5 text-[10px] font-bold text-white shadow-sm backdrop-blur-md"
            role="group"
            aria-label="Switch avatar render mode"
          >
            <button
              type="button"
              onClick={() => handleToggleMode("3d")}
              className={`rounded-full px-2 py-0.5 transition ${
                renderMode === "3d"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-white/80 hover:text-white"
              }`}
            >
              3D
            </button>
            <button
              type="button"
              onClick={() => handleToggleMode("hd")}
              className={`rounded-full px-2 py-0.5 transition ${
                renderMode === "hd"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-white/80 hover:text-white"
              }`}
            >
              HD
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
