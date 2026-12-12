"use client";

import React from "react";
import type { AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";

interface TeacherAvatarProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  amplitude: number; // 0..1 speaker amplitude
  micLevel: number; // 0..1 mic input level
  size?: number;
}

export function TeacherAvatar({
  avatar,
  state,
  amplitude,
  micLevel,
  size = 240,
}: TeacherAvatarProps) {
  const isSpeaking = state === "speaking" || amplitude > 0.05;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  const activeEnergy = isSpeaking
    ? Math.max(0.15, amplitude)
    : isListening
    ? Math.max(0.05, micLevel)
    : 0;

  const ringScale1 = 1 + activeEnergy * 0.14;
  const ringScale2 = 1 + activeEnergy * 0.24;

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
      <div
        className="relative flex items-center justify-center"
        style={{ width: size, height: size }}
      >
        {/* Outer reactive voice aura */}
        <div
          className="absolute inset-0 rounded-full transition-transform duration-100"
          style={{
            background: `radial-gradient(circle, ${avatar.accentColor}30 0%, ${avatar.accentColor}00 72%)`,
            transform: `scale(${ringScale2})`,
          }}
        />
        <div
          className="absolute inset-3 rounded-full border-2 transition-transform duration-75"
          style={{
            borderColor: isSpeaking
              ? avatar.accentColor
              : isListening
              ? "#10B981"
              : "#CBD5E1",
            opacity: isSpeaking || isListening ? 0.55 : 0.25,
            transform: `scale(${ringScale1})`,
          }}
        />

        {/* Portrait frame */}
        <div
          className={`relative z-10 overflow-hidden rounded-full border-4 border-white shadow-xl ${
            state === "idle" ? "animate-breathe" : ""
          }`}
          style={{ width: size - 28, height: size - 28 }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={avatar.imagePath || "/avatars/teacher-emma.png"}
            alt={avatar.name}
            className="h-full w-full object-cover"
          />

          {/* Subtle speaking visualizer bars overlay at bottom */}
          {(isSpeaking || isThinking) && (
            <div className="absolute inset-x-0 bottom-0 flex h-10 items-end justify-center gap-1 bg-gradient-to-t from-slate-900/55 to-transparent pb-2.5">
              {[0.55, 0.9, 1, 0.85, 0.5].map((mult, i) => {
                const barH = isThinking
                  ? 6 + ((i + 1) % 3) * 3
                  : Math.max(5, Math.min(24, amplitude * 28 * mult));
                return (
                  <span
                    key={i}
                    className="w-1.5 rounded-full bg-white/95 transition-all duration-75"
                    style={{ height: `${barH}px` }}
                  />
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Status pill */}
      <div className="inline-flex items-center gap-2 rounded-full border border-slate-200/80 bg-white/90 px-3.5 py-1 text-xs font-semibold text-slate-700 shadow-sm backdrop-blur">
        <span className={`h-2 w-2 rounded-full ${statusDotClass}`} />
        <span>{statusLabel}</span>
      </div>
    </div>
  );
}
