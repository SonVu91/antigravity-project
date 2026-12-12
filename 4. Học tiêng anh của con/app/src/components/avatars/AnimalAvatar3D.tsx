"use client";

import React from "react";
import type { AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";

interface AnimalAvatar3DProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  amplitude: number; // 0..1 speaker amplitude
  micLevel: number; // 0..1 mic input level
  size?: number;
}

export function AnimalAvatar3D({
  avatar,
  state,
  amplitude,
  micLevel,
  size = 260,
}: AnimalAvatar3DProps) {
  const isSpeaking = state === "speaking" || amplitude > 0.05;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  const activeEnergy = isSpeaking
    ? Math.max(0.18, amplitude)
    : isListening
    ? Math.max(0.06, micLevel)
    : 0;

  const ringScale1 = 1 + activeEnergy * 0.14;
  const ringScale2 = 1 + activeEnergy * 0.25;
  const tiltDeg = isListening ? -3.5 : isThinking ? 3.5 : 0;
  const bounceScale = isSpeaking ? 1 + amplitude * 0.04 : 1;

  return (
    <div className="flex flex-col items-center gap-2.5 select-none">
      <div
        className="relative flex items-center justify-center"
        style={{ width: size, height: size }}
      >
        {/* Outer playful glowing voice halo */}
        <div
          className="absolute inset-0 rounded-full transition-transform duration-100"
          style={{
            background: `radial-gradient(circle, ${avatar.accentColor}40 0%, ${avatar.accentColor}00 72%)`,
            transform: `scale(${ringScale2})`,
          }}
        />
        <div
          className="absolute inset-3 rounded-full border-4 transition-transform duration-75"
          style={{
            borderColor: isSpeaking
              ? avatar.accentColor
              : isListening
              ? "#10B981"
              : "#FFFFFF",
            opacity: isSpeaking || isListening ? 0.7 : 0.55,
            transform: `scale(${ringScale1})`,
          }}
        />

        {/* 3D Pixar Animal Portrait Frame */}
        <div
          className={`relative z-10 overflow-hidden rounded-full border-[6px] border-white shadow-2xl ${
            state === "idle" ? "animate-float-slow" : ""
          }`}
          style={{
            width: size - 28,
            height: size - 28,
            transform: `rotate(${tiltDeg}deg) scale(${bounceScale})`,
            transition: "transform 160ms ease-out",
          }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={avatar.imagePath || "/avatars/animal-puppy.png"}
            alt={avatar.name}
            className="h-full w-full object-cover"
          />

          {/* Bouncing playful sound wave bars when speaking or thinking */}
          {(isSpeaking || isThinking) && (
            <div className="absolute inset-x-0 bottom-0 flex h-12 items-end justify-center gap-1.5 bg-gradient-to-t from-slate-900/50 to-transparent pb-3">
              {[0.55, 0.9, 1, 0.85, 0.55].map((mult, i) => {
                const barH = isThinking
                  ? 7 + ((i + 1) % 3) * 4
                  : Math.max(6, Math.min(26, amplitude * 30 * mult));
                return (
                  <span
                    key={i}
                    className="w-2 rounded-full bg-white shadow-xs transition-all duration-75"
                    style={{ height: `${barH}px` }}
                  />
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
