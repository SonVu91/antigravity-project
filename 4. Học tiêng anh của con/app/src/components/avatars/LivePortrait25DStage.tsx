"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type {
  AudioVisemeMetrics,
  AvatarDefinition,
  AvatarFrameKey,
} from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { ZERO_AUDIO_METRICS } from "@/lib/live/audio-player";
import {
  selectAvatarFrame,
  stepMouthFrameSequentially,
} from "@/lib/avatar-expression";
import { PORTRAIT_LANDMARKS } from "@/lib/three/portrait-landmarks";
import {
  computeLivePortraitState,
  detectConversationalMood,
  type ConversationalMood,
} from "@/lib/three/live-portrait-driver";

interface LivePortrait25DStageProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  audioMetrics: AudioVisemeMetrics;
  getAudioMetrics?: () => AudioVisemeMetrics;
  micLevel: number;
  latestAssistantText?: string | null;
  width?: number;
  height?: number;
}

const MOUTH_LAYER_KEYS: AvatarFrameKey[] = [
  "idle",
  "mouth-small",
  "mouth-wide",
  "mouth-round",
];

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * Math.min(1, Math.max(0, t));
}

/**
 * Razor-sharp HiDPI 2.5D Live-Portrait Renderer:
 * - Zero 50/50 multi-frame crossfade ghosting (1 crisp 1024px mouth frame at a time, ~75ms syllable hold)
 * - Zero UV stretching over nose/eyes/mouth (100% native Retina sharpness)
 * - Independent crisp 125ms eye-blink mask strictly over the eyes (can blink mid-sentence without blurring mouth)
 * - Original 1024px sharp eyes preserved during thinking/happy (expressed via rigid 3D perspective head pose + badges)
 * - Direct 60fps GPU transform loop with zero React re-renders per frame
 */
export function LivePortrait25DStage({
  avatar,
  state,
  audioMetrics,
  getAudioMetrics,
  micLevel,
  latestAssistantText,
  width = 292,
  height = 318,
}: LivePortrait25DStageProps) {
  const stageTransformRef = useRef<HTMLDivElement | null>(null);
  const blinkLayerRef = useRef<HTMLDivElement | null>(null);
  const mouthLayerRefs = useRef<Record<string, HTMLImageElement | null>>({});

  const [ready, setReady] = useState(false);
  const [activeMoodUI, setActiveMoodUI] = useState<ConversationalMood>("neutral");

  const stateRef = useRef<LiveConnectionState>(state);
  const audioRef = useRef<AudioVisemeMetrics>(audioMetrics);
  const getAudioRef = useRef<(() => AudioVisemeMetrics) | undefined>(getAudioMetrics);
  const micRef = useRef<number>(micLevel);
  const moodRef = useRef<ConversationalMood>("neutral");

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    audioRef.current = audioMetrics;
  }, [audioMetrics]);

  useEffect(() => {
    getAudioRef.current = getAudioMetrics;
  }, [getAudioMetrics]);

  useEffect(() => {
    micRef.current = micLevel;
  }, [micLevel]);

  // Detect conversational mood (happy praise / curious question) from AI transcript
  const lastTextRef = useRef<string | null>(null);
  useEffect(() => {
    if (!latestAssistantText || latestAssistantText === lastTextRef.current) return;
    lastTextRef.current = latestAssistantText;
    const detected = detectConversationalMood(latestAssistantText);
    if (detected !== "neutral") {
      moodRef.current = detected;
      setActiveMoodUI(detected);
      const timer = setTimeout(() => {
        moodRef.current = "neutral";
        setActiveMoodUI("neutral");
      }, 2800);
      return () => clearTimeout(timer);
    }
  }, [latestAssistantText]);

  useEffect(() => {
    lastTextRef.current = null;
    moodRef.current = "neutral";
    setActiveMoodUI("neutral");
    setReady(false);
  }, [avatar.id]);

  // Deduplicate the 4 crisp mouth layer URLs
  const uniqueMouthLayers = useMemo(() => {
    const byUrl = new Map<string, AvatarFrameKey[]>();
    for (const key of MOUTH_LAYER_KEYS) {
      const url = avatar.frames[key] || avatar.imagePath || "/avatars/animal-puppy.png";
      const list = byUrl.get(url);
      if (list) list.push(key);
      else byUrl.set(url, [key]);
    }
    return Array.from(byUrl.entries());
  }, [avatar]);

  const idleUrl = avatar.frames.idle || avatar.imagePath || "/avatars/animal-puppy.png";
  const blinkUrl = avatar.frames.blink || idleUrl;

  // Build crisp dual-eye CSS mask strictly covering left & right eyes (never touches nose or mouth)
  const eyeMaskStyle = useMemo(() => {
    const lm = PORTRAIT_LANDMARKS[avatar.id];
    const lx = (lm.leftEye.cx * 100).toFixed(2);
    const ly = (lm.leftEye.cy * 100).toFixed(2);
    const rx = (lm.rightEye.cx * 100).toFixed(2);
    const ry = (lm.rightEye.cy * 100).toFixed(2);
    const radX = (lm.leftEye.rx * 108).toFixed(2);
    const radY = (lm.leftEye.ry * 108).toFixed(2);
    const mask = `radial-gradient(ellipse ${radX}% ${radY}% at ${lx}% ${ly}%, #000 68%, transparent 100%), radial-gradient(ellipse ${radX}% ${radY}% at ${rx}% ${ry}%, #000 68%, transparent 100%)`;
    return {
      WebkitMaskImage: mask,
      maskImage: mask,
      WebkitMaskRepeat: "no-repeat",
      maskRepeat: "no-repeat",
    } as React.CSSProperties;
  }, [avatar.id]);

  // 60fps direct-DOM animation loop: crisp mouth frame switching + crisp 125ms blink + smooth 3D head pose
  useEffect(() => {
    let disposed = false;
    let rafId = 0;
    const startMs = performance.now();
    let prevMs = startMs;

    let currentMouthFrame: AvatarFrameKey = "idle";
    let lastMouthChangeMs = 0;
    let currentHoldMs = 130;
    let isCurrentlyBlinking = false;

    // Asymmetric envelope-smoothed audio metrics so micro-dips don't flap the mouth rapidly
    let smoothAmp = 0;
    let smoothLow = 0;
    let smoothMid = 0;
    let smoothHigh = 0;

    let smoothRotX = 0;
    let smoothRotY = 0;
    let smoothRotZ = 0;
    let smoothScale = 1.045;
    let smoothY = 0;

    const applyMouthVisibility = (frameKey: AvatarFrameKey) => {
      const targetUrl =
        avatar.frames[frameKey] || avatar.imagePath || "/avatars/animal-puppy.png";
      for (const [url] of uniqueMouthLayers) {
        const img = mouthLayerRefs.current[url];
        if (!img) continue;
        const active = url === targetUrl;
        img.style.opacity = active ? "1" : "0";
        img.style.zIndex = active ? "2" : url === idleUrl ? "1" : "0";
      }
    };

    // Ensure idle frame is visible immediately
    applyMouthVisibility("idle");
    if (blinkLayerRef.current) {
      blinkLayerRef.current.style.opacity = "0";
    }
    setReady(true);

    const tick = (nowMs: number) => {
      if (disposed) return;
      rafId = requestAnimationFrame(tick);

      const dt = Math.min(0.05, Math.max(0.004, (nowMs - prevMs) / 1000));
      prevMs = nowMs;
      const timeSec = (nowMs - startMs) / 1000;

      const liveAudio = getAudioRef.current
        ? getAudioRef.current()
        : audioRef.current ?? ZERO_AUDIO_METRICS;

      // Envelope smoothing: natural attack (~95ms) + gentle release (~170ms)
      const ampRate = liveAudio.amplitude > smoothAmp ? 11 : 6;
      const envT = 1 - Math.exp(-ampRate * dt);
      const bandT = 1 - Math.exp(-9 * dt);
      smoothAmp = lerp(smoothAmp, liveAudio.amplitude, envT);
      smoothLow = lerp(smoothLow, liveAudio.lowEnergy, bandT);
      smoothMid = lerp(smoothMid, liveAudio.midEnergy, bandT);
      smoothHigh = lerp(smoothHigh, liveAudio.highEnergy, bandT);

      const smoothedAudio: AudioVisemeMetrics = {
        amplitude: smoothAmp,
        lowEnergy: smoothLow,
        midEnergy: smoothMid,
        highEnergy: smoothHigh,
      };

      // 1. Connected, natural syllable-paced mouth progression (idle <-> mouth-small <-> wide/round)
      const rawMouth = selectAvatarFrame({
        state: stateRef.current,
        audio: smoothedAudio,
        isBlinking: false, // Blink is handled independently on the eye layer
        isHappyActive: moodRef.current === "happy",
      });

      const targetMouth: AvatarFrameKey =
        rawMouth === "mouth-small" ||
        rawMouth === "mouth-wide" ||
        rawMouth === "mouth-round"
          ? rawMouth
          : rawMouth === "happy"
          ? "mouth-wide"
          : "idle";

      if (
        targetMouth !== currentMouthFrame &&
        nowMs - lastMouthChangeMs >= currentHoldMs
      ) {
        const { nextFrame, isBridgeStep } = stepMouthFrameSequentially(
          currentMouthFrame,
          targetMouth
        );
        currentMouthFrame = nextFrame;
        lastMouthChangeMs = nowMs;
        // Brief 60ms glide through the intermediate bridge step; relaxed 130ms hold on main syllable shape
        currentHoldMs = isBridgeStep ? 60 : 130;
        applyMouthVisibility(currentMouthFrame);
      }

      // 2. Smooth 60fps rigid 3D perspective head pose + crisp 125ms independent blink
      const portraitState = computeLivePortraitState({
        category: avatar.category,
        state: stateRef.current,
        audio: smoothedAudio,
        micLevel: micRef.current,
        mood: moodRef.current,
        timeSec,
      });

      // Crisp binary blink threshold (>0.35 -> 100% closed for ~120ms, zero translucent ghost iris!)
      const shouldBlink = portraitState.blink > 0.35;
      if (shouldBlink !== isCurrentlyBlinking) {
        isCurrentlyBlinking = shouldBlink;
        if (blinkLayerRef.current) {
          blinkLayerRef.current.style.opacity = shouldBlink ? "1" : "0";
        }
      }

      // Rigid 3D perspective head motion (keeps every pixel 100% Retina sharp!)
      const isAnimal = avatar.category === "animal";
      const poseLerp = 1 - Math.exp(-7.5 * dt);
      const targetRotY = portraitState.parallaxX * (isAnimal ? 5.5 : 3.4);
      const targetRotX = -portraitState.parallaxY * (isAnimal ? 4.8 : 2.8);
      const targetRotZ = (portraitState.tiltRad * 180) / Math.PI;
      const targetScale = portraitState.breathScale * 1.045;
      const targetY = -portraitState.parallaxY * (isAnimal ? 3.2 : 1.8);

      smoothRotX = lerp(smoothRotX, targetRotX, poseLerp);
      smoothRotY = lerp(smoothRotY, targetRotY, poseLerp);
      smoothRotZ = lerp(smoothRotZ, targetRotZ, poseLerp);
      smoothScale = lerp(smoothScale, targetScale, poseLerp);
      smoothY = lerp(smoothY, targetY, poseLerp);

      if (stageTransformRef.current) {
        stageTransformRef.current.style.transform = `translate3d(0px, ${smoothY.toFixed(
          2
        )}px, 0px) rotateX(${smoothRotX.toFixed(2)}deg) rotateY(${smoothRotY.toFixed(
          2
        )}deg) rotateZ(${smoothRotZ.toFixed(2)}deg) scale(${smoothScale.toFixed(4)})`;
      }
    };

    rafId = requestAnimationFrame(tick);
    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
    };
  }, [avatar, uniqueMouthLayers, idleUrl]);

  const amplitude = audioMetrics.amplitude;
  const isSpeaking = state === "speaking" || amplitude >= 0.038;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  const statusText =
    state === "connecting"
      ? "Connecting..."
      : isSpeaking
      ? "Speaking"
      : isThinking
      ? "Thinking..."
      : isListening
      ? "Listening"
      : state === "error"
      ? "Offline"
      : "Ready";

  const statusDotClass = isSpeaking
    ? "bg-indigo-500 animate-pulse"
    : isListening
    ? "bg-emerald-500 animate-pulse"
    : isThinking
    ? "bg-amber-500 animate-bounce"
    : state === "error"
    ? "bg-rose-500"
    : "bg-slate-400";

  return (
    <div
      className="relative select-none"
      style={{ width, height }}
      data-avatar-id={avatar.id}
      data-avatar-mode="crisp-live-portrait"
      data-avatar-ready={ready ? "true" : "false"}
      data-avatar-state={state}
    >
      {/* Modern Video-Call Rounded Stage Card */}
      <div
        className="relative h-full w-full overflow-hidden rounded-[2rem] border-4 border-white bg-slate-100 shadow-2xl transition-shadow duration-150"
        style={{
          perspective: "900px",
          boxShadow: isSpeaking
            ? `0 20px 45px -12px ${avatar.accentColor}55, 0 0 0 ${Math.max(
                2,
                Math.round(amplitude * 5)
              )}px ${avatar.accentColor}66`
            : isListening
            ? `0 20px 40px -12px #10B98144, 0 0 ${Math.round(
                10 + micLevel * 18
              )}px #10B98144`
            : "0 20px 45px -15px rgba(15, 23, 42, 0.18)",
        }}
      >
        {/* Rigid 3D Perspective Portrait Layer (100% Native Retina Sharpness, Zero UV Blur) */}
        <div
          ref={stageTransformRef}
          className="relative flex h-full w-full items-center justify-center will-change-transform"
          style={{ transformStyle: "preserve-3d" }}
        >
          {/* Strict 1:1 square inner box so eye-mask % coordinates match 1:1 portrait pixels exactly */}
          <div
            className="relative shrink-0"
            style={{
              width: Math.max(width, height),
              height: Math.max(width, height),
            }}
          >
            {/* Preloaded 1024px crisp mouth layers — only 1 visible at 100% opacity at any moment */}
            {uniqueMouthLayers.map(([url, keys]) => {
              const isBase = url === idleUrl;
              return (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  key={url}
                  ref={(el) => {
                    mouthLayerRefs.current[url] = el;
                  }}
                  src={url}
                  alt={isBase ? avatar.name : ""}
                  aria-hidden={!isBase}
                  draggable={false}
                  loading="eager"
                  decoding="async"
                  data-frame-keys={keys.join(",")}
                  className="pointer-events-none absolute inset-0 h-full w-full object-cover transition-opacity duration-[45ms] ease-out"
                  style={{
                    opacity: isBase ? 1 : 0,
                    zIndex: isBase ? 2 : 0,
                  }}
                />
              );
            })}

            {/* Independent crisp 125ms Eye-Blink Overlay (strictly masked to eyes, never blurs nose/mouth) */}
            <div
              ref={blinkLayerRef}
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 z-10 h-full w-full"
              style={{
                opacity: 0,
                ...eyeMaskStyle,
              }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={blinkUrl}
                alt=""
                draggable={false}
                loading="eager"
                decoding="async"
                className="h-full w-full object-cover"
              />
            </div>
          </div>
        </div>

        {/* Top-left Live Status Pill */}
        <div className="pointer-events-none absolute left-3 top-3 z-20 inline-flex items-center gap-1.5 rounded-full bg-white/88 px-3 py-1 text-[11px] font-bold text-slate-700 shadow-sm backdrop-blur">
          <span className={`h-2 w-2 rounded-full ${statusDotClass}`} />
          <span>{statusText}</span>
        </div>

        {/* Top-right subtle expression badge */}
        {isThinking ? (
          <div className="pointer-events-none absolute right-3 top-3 z-20 flex items-center gap-1 rounded-full bg-white/90 px-2.5 py-1.5 shadow-sm backdrop-blur">
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-400 [animation-delay:0ms]" />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-500 [animation-delay:140ms]" />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-400 [animation-delay:280ms]" />
          </div>
        ) : activeMoodUI === "happy" ? (
          <div className="pointer-events-none absolute right-3 top-3 z-20 rounded-full bg-amber-400/95 px-2.5 py-1 text-[11px] font-extrabold text-white shadow-sm">
            ✦ Great!
          </div>
        ) : null}

        {/* Bottom Audio Visualizer Overlay when speaking or listening */}
        {(isSpeaking || isListening) && (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex h-12 items-end justify-center gap-1.5 bg-gradient-to-t from-slate-900/45 to-transparent pb-3">
            {[0.45, 0.85, 1, 0.8, 0.5].map((mult, i) => {
              const energy = isSpeaking ? amplitude : micLevel * 0.7;
              const barH = Math.max(5, Math.min(24, energy * 30 * mult));
              return (
                <span
                  key={i}
                  className={`w-1.5 rounded-full transition-all duration-75 ${
                    isSpeaking ? "bg-white/95" : "bg-emerald-300/95"
                  }`}
                  style={{ height: `${barH}px` }}
                />
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
