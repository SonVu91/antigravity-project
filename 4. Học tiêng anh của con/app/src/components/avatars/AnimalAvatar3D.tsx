"use client";

import React, { useEffect, useRef } from "react";
import type { AudioVisemeMetrics, AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { LivePortrait25DStage } from "./LivePortrait25DStage";
import { PhotorealisticLivePortraitStage } from "./PhotorealisticLivePortraitStage";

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
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const stateRef = useRef(state);
  const ampRef = useRef(amplitude);
  const getAudioRef = useRef(getAudioMetrics);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    ampRef.current = amplitude;
  }, [amplitude]);

  useEffect(() => {
    getAudioRef.current = getAudioMetrics;
  }, [getAudioMetrics]);

  // Spec Section 3.2: 60fps audio-reactive playful bounce & soft scale pulse for animal companions
  useEffect(() => {
    let disposed = false;
    let rafId = 0;
    let smoothAmp = 0;

    const tick = (nowMs: number) => {
      if (disposed) return;
      const liveAmp = getAudioRef.current
        ? getAudioRef.current().amplitude
        : ampRef.current;
      smoothAmp += (liveAmp - smoothAmp) * 0.22;

      const el = wrapperRef.current;
      if (el) {
        const t = nowMs / 1000;
        const isSpeaking = stateRef.current === "speaking" || smoothAmp >= 0.04;
        const bounceY = isSpeaking
          ? -Math.abs(Math.sin(t * 7.5)) * smoothAmp * 8.5
          : Math.sin(t * 1.8) * 2.0;
        const pulseScale = isSpeaking ? 1 + smoothAmp * 0.032 : 1;
        el.style.transform = `translate3d(0, ${bounceY.toFixed(
          2
        )}px, 0) scale(${pulseScale.toFixed(4)})`;
      }
      rafId = requestAnimationFrame(tick);
    };

    rafId = requestAnimationFrame(tick);
    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
    };
  }, []);

  const resolvedMetrics: AudioVisemeMetrics = audioMetrics ?? {
    amplitude,
    lowEnergy: 0,
    midEnergy: amplitude,
    highEnergy: 0,
  };

  return (
    <div className="flex flex-col items-center gap-2.5 select-none">
      <div ref={wrapperRef} className="will-change-transform">
        {avatar.visemeAtlasPath ? (
          <PhotorealisticLivePortraitStage
            avatar={avatar}
            state={state}
            audioMetrics={resolvedMetrics}
            getAudioMetrics={getAudioMetrics}
            micLevel={micLevel}
            latestAssistantText={latestAssistantText}
            width={size}
            height={Math.round(size * 1.06)}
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
            height={Math.round(size * 1.06)}
          />
        )}
      </div>
    </div>
  );
}
