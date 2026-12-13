"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import type {
  AudioVisemeMetrics,
  AvatarDefinition,
  AvatarFrameKey,
} from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { ZERO_AUDIO_METRICS } from "@/lib/live/audio-player";
import { PORTRAIT_LANDMARKS } from "@/lib/three/portrait-landmarks";
import {
  computeLivePortraitState,
  detectConversationalMood,
  type ConversationalMood,
  type LivePortraitUniformState,
} from "@/lib/three/live-portrait-driver";
import { AnimatedPortraitAvatar } from "./AnimatedPortraitAvatar";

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

const VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`;

const FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  varying vec2 vUv;

  uniform sampler2D uTexIdle;
  uniform sampler2D uTexSmall;
  uniform sampler2D uTexWide;
  uniform sampler2D uTexRound;
  uniform sampler2D uTexBlink;
  uniform sampler2D uTexThinking;
  uniform sampler2D uTexHappy;

  uniform float uAspect;
  uniform float uWIdle;
  uniform float uWSmall;
  uniform float uWWide;
  uniform float uWRound;
  uniform float uBlink;
  uniform float uThinking;
  uniform float uHappy;
  uniform float uJawDrop;
  uniform float uBrowLift;
  uniform float uCheekGlow;
  uniform float uParallaxX;
  uniform float uParallaxY;
  uniform float uTiltRad;
  uniform float uBreathScale;

  // vec4(cx, cy_from_bottom, rx, ry)
  uniform vec4 uFace;
  uniform vec4 uMouth;
  uniform vec4 uLeftEye;
  uniform vec4 uRightEye;
  uniform vec4 uBrows;
  uniform vec4 uLeftCheek;
  uniform vec4 uRightCheek;

  float ellipseMask(vec2 uv, vec4 e, float feather) {
    vec2 d = (uv - e.xy) / e.zw;
    float r = length(d);
    return 1.0 - smoothstep(1.0 - feather, 1.0, r);
  }

  void main() {
    // 1. Aspect-ratio safe cover crop + 4.5% overscan so parallax/tilt never reveals borders
    vec2 centered = vUv - 0.5;
    if (uAspect < 1.0) {
      centered.x *= uAspect;
    } else {
      centered.y /= uAspect;
    }

    // Subtle organic breathing scale & roll tilt
    centered /= (uBreathScale * 1.045);
    float ct = cos(uTiltRad);
    float st = sin(uTiltRad);
    centered = mat2(ct, -st, st, ct) * centered;

    vec2 uv = centered + 0.5;

    // 2. 2.5D Volumetric depth dome parallax (face shifts more than background/shoulders)
    float faceDome = ellipseMask(uv, uFace, 0.92);
    float headDepth = pow(faceDome, 1.25);
    vec2 parallaxOffset = vec2(uParallaxX * 0.015, -uParallaxY * 0.013) * headDepth;
    uv -= parallaxOffset;

    // 3. Subtle continuous GPU jaw-drop & eyebrow-lift micro-warps
    vec4 jawZone = vec4(uMouth.x, uMouth.y - uMouth.w * 0.48, uMouth.z * 1.15, uMouth.w * 1.1);
    float jawMask = ellipseMask(uv, jawZone, 0.85);
    uv.y += jawMask * uJawDrop * 0.011;

    float browMask = ellipseMask(uv, uBrows, 0.85);
    uv.y -= browMask * uBrowLift * 0.0085;

    uv = clamp(uv, 0.001, 0.999);

    // 4. Sample pixel-aligned portrait layers
    vec3 cIdle = texture2D(uTexIdle, uv).rgb;
    vec3 cSmall = texture2D(uTexSmall, uv).rgb;
    vec3 cWide = texture2D(uTexWide, uv).rgb;
    vec3 cRound = texture2D(uTexRound, uv).rgb;

    // Continuous 60fps 4-channel lip-sync mouth blend
    vec3 cMouth = cIdle * uWIdle + cSmall * uWSmall + cWide * uWWide + cRound * uWRound;
    float mouthMask = ellipseMask(uv, uMouth, 0.55);
    vec3 color = mix(cIdle, cMouth, mouthMask);

    // 5. Independent eye expression layer (thinking gaze + smooth 60fps blink even while speaking!)
    float eyeMask = max(
      ellipseMask(uv, uLeftEye, 0.45),
      ellipseMask(uv, uRightEye, 0.45)
    );

    if (uThinking > 0.005) {
      vec3 cThink = texture2D(uTexThinking, uv).rgb;
      color = mix(color, cThink, eyeMask * uThinking);
    }

    if (uBlink > 0.005) {
      vec3 cBlink = texture2D(uTexBlink, uv).rgb;
      color = mix(color, cBlink, eyeMask * uBlink);
    }

    // 6. Warm happy / praise Duchenne smile cheeks & smiling eyes
    if (uHappy > 0.005) {
      vec3 cHappy = texture2D(uTexHappy, uv).rgb;
      float cheekMask = max(
        ellipseMask(uv, uLeftCheek, 0.75),
        ellipseMask(uv, uRightCheek, 0.75)
      );
      float happyZone = max(cheekMask, eyeMask * 0.55 * (1.0 - uBlink));
      color = mix(color, cHappy, happyZone * uHappy * 0.85);
    }

    // Subtle rosy warmth on cheeks when beaming
    if (uCheekGlow > 0.01) {
      float blush = max(
        ellipseMask(uv, uLeftCheek, 0.85),
        ellipseMask(uv, uRightCheek, 0.85)
      );
      color = mix(color, vec3(1.0, 0.62, 0.66), blush * uCheekGlow * 0.09);
    }

    gl_FragColor = vec4(color, 1.0);
  }
`;

function toUvVec4(m: { cx: number; cy: number; rx: number; ry: number }): THREE.Vector4 {
  return new THREE.Vector4(m.cx, 1 - m.cy, m.rx, m.ry);
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * Math.min(1, Math.max(0, t));
}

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
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);
  const [ready, setReady] = useState(false);

  const stateRef = useRef<LiveConnectionState>(state);
  const audioRef = useRef<AudioVisemeMetrics>(audioMetrics);
  const getAudioRef = useRef<(() => AudioVisemeMetrics) | undefined>(getAudioMetrics);
  const micRef = useRef<number>(micLevel);
  const moodRef = useRef<ConversationalMood>("neutral");
  const [activeMoodUI, setActiveMoodUI] = useState<ConversationalMood>("neutral");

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
  }, [avatar.id]);

  // Main Three.js 2.5D GLSL Shader lifecycle
  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    setReady(false);
    setWebglFailed(false);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

    const landmarks = PORTRAIT_LANDMARKS[avatar.id];
    const loader = new THREE.TextureLoader();
    let disposed = false;

    const frameKeys: AvatarFrameKey[] = [
      "idle",
      "mouth-small",
      "mouth-wide",
      "mouth-round",
      "blink",
      "thinking",
      "happy",
    ];

    const loadedTextures: THREE.Texture[] = [];
    const textureByUrl = new Map<string, THREE.Texture>();
    let loadedCount = 0;
    const uniqueUrls = Array.from(
      new Set(frameKeys.map((k) => avatar.frames[k] || avatar.imagePath || "/avatars/animal-puppy.png"))
    );

    const getTex = (key: AvatarFrameKey): THREE.Texture => {
      const url = avatar.frames[key] || avatar.imagePath || "/avatars/animal-puppy.png";
      let tex = textureByUrl.get(url);
      if (!tex) {
        tex = loader.load(
          url,
          () => {
            if (disposed) return;
            loadedCount += 1;
            if (loadedCount >= uniqueUrls.length) {
              setReady(true);
            }
          },
          undefined,
          () => {
            if (!disposed) setWebglFailed(true);
          }
        );
        tex.colorSpace = THREE.NoColorSpace;
        tex.minFilter = THREE.LinearFilter;
        tex.magFilter = THREE.LinearFilter;
        tex.generateMipmaps = false;
        textureByUrl.set(url, tex);
        loadedTextures.push(tex);
      }
      return tex;
    };

    const uniforms = {
      uTexIdle: { value: getTex("idle") },
      uTexSmall: { value: getTex("mouth-small") },
      uTexWide: { value: getTex("mouth-wide") },
      uTexRound: { value: getTex("mouth-round") },
      uTexBlink: { value: getTex("blink") },
      uTexThinking: { value: getTex("thinking") },
      uTexHappy: { value: getTex("happy") },
      uAspect: { value: width / height },
      uWIdle: { value: 1 },
      uWSmall: { value: 0 },
      uWWide: { value: 0 },
      uWRound: { value: 0 },
      uBlink: { value: 0 },
      uThinking: { value: 0 },
      uHappy: { value: 0 },
      uJawDrop: { value: 0 },
      uBrowLift: { value: 0 },
      uCheekGlow: { value: 0 },
      uParallaxX: { value: 0 },
      uParallaxY: { value: 0 },
      uTiltRad: { value: 0 },
      uBreathScale: { value: 1 },
      uFace: { value: toUvVec4(landmarks.face) },
      uMouth: { value: toUvVec4(landmarks.mouth) },
      uLeftEye: { value: toUvVec4(landmarks.leftEye) },
      uRightEye: { value: toUvVec4(landmarks.rightEye) },
      uBrows: { value: toUvVec4(landmarks.brows) },
      uLeftCheek: { value: toUvVec4(landmarks.leftCheek) },
      uRightCheek: { value: toUvVec4(landmarks.rightCheek) },
    };

    const geometry = new THREE.PlaneGeometry(2, 2);
    const material = new THREE.ShaderMaterial({
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      uniforms,
      depthWrite: false,
      depthTest: false,
    });
    const quad = new THREE.Mesh(geometry, material);
    scene.add(quad);

    const smooth: LivePortraitUniformState = {
      wIdle: 1,
      wSmall: 0,
      wWide: 0,
      wRound: 0,
      blink: 0,
      thinking: 0,
      happy: 0,
      jawDrop: 0,
      browLift: 0,
      cheekGlow: 0,
      parallaxX: 0,
      parallaxY: 0,
      tiltRad: 0,
      breathScale: 1,
    };

    let rafId = 0;
    const clock = new THREE.Clock();
    const startMs = performance.now();

    const animate = () => {
      if (disposed) return;
      rafId = requestAnimationFrame(animate);

      const dt = Math.min(0.05, clock.getDelta() || 0.016);
      const timeSec = (performance.now() - startMs) / 1000;
      const liveAudio = getAudioRef.current
        ? getAudioRef.current()
        : audioRef.current ?? ZERO_AUDIO_METRICS;

      const target = computeLivePortraitState({
        category: avatar.category,
        state: stateRef.current,
        audio: liveAudio,
        micLevel: micRef.current,
        mood: moodRef.current,
        timeSec,
      });

      // Fast spring for mouth & blink; smooth organic glide for head parallax & mood
      const fastT = 1 - Math.exp(-24 * dt);
      const midT = 1 - Math.exp(-12 * dt);
      const slowT = 1 - Math.exp(-6.5 * dt);

      smooth.wIdle = lerp(smooth.wIdle, target.wIdle, fastT);
      smooth.wSmall = lerp(smooth.wSmall, target.wSmall, fastT);
      smooth.wWide = lerp(smooth.wWide, target.wWide, fastT);
      smooth.wRound = lerp(smooth.wRound, target.wRound, fastT);
      smooth.jawDrop = lerp(smooth.jawDrop, target.jawDrop, fastT);
      smooth.blink = lerp(smooth.blink, target.blink, fastT);

      smooth.thinking = lerp(smooth.thinking, target.thinking, midT);
      smooth.happy = lerp(smooth.happy, target.happy, midT);
      smooth.browLift = lerp(smooth.browLift, target.browLift, midT);
      smooth.cheekGlow = lerp(smooth.cheekGlow, target.cheekGlow, midT);

      smooth.parallaxX = lerp(smooth.parallaxX, target.parallaxX, slowT);
      smooth.parallaxY = lerp(smooth.parallaxY, target.parallaxY, slowT);
      smooth.tiltRad = lerp(smooth.tiltRad, target.tiltRad, slowT);
      smooth.breathScale = lerp(smooth.breathScale, target.breathScale, slowT);

      uniforms.uWIdle.value = smooth.wIdle;
      uniforms.uWSmall.value = smooth.wSmall;
      uniforms.uWWide.value = smooth.wWide;
      uniforms.uWRound.value = smooth.wRound;
      uniforms.uBlink.value = smooth.blink;
      uniforms.uThinking.value = smooth.thinking;
      uniforms.uHappy.value = smooth.happy;
      uniforms.uJawDrop.value = smooth.jawDrop;
      uniforms.uBrowLift.value = smooth.browLift;
      uniforms.uCheekGlow.value = smooth.cheekGlow;
      uniforms.uParallaxX.value = smooth.parallaxX;
      uniforms.uParallaxY.value = smooth.parallaxY;
      uniforms.uTiltRad.value = smooth.tiltRad;
      uniforms.uBreathScale.value = smooth.breathScale;

      renderer.render(scene, camera);
    };

    rafId = requestAnimationFrame(animate);

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      geometry.dispose();
      material.dispose();
      loadedTextures.forEach((t) => t.dispose());
      renderer.dispose();
      container.innerHTML = "";
    };
  }, [avatar, width, height]);

  // Graceful fallback if WebGL is unavailable
  if (webglFailed) {
    return (
      <AnimatedPortraitAvatar
        avatar={avatar}
        state={state}
        audioMetrics={audioMetrics}
        micLevel={micLevel}
        latestAssistantText={latestAssistantText}
        size={Math.min(width, height)}
        variant={avatar.category}
      />
    );
  }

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
      data-avatar-mode="live-portrait-25d"
      data-avatar-ready={ready ? "true" : "false"}
      data-avatar-state={state}
    >
      {/* Modern Video-Call Rounded Stage Card */}
      <div
        className="relative h-full w-full overflow-hidden rounded-[2rem] border-4 border-white bg-slate-100 shadow-2xl transition-shadow duration-150"
        style={{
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
        {/* 60fps GLSL 2.5D Live-Portrait Canvas */}
        <div
          ref={mountRef}
          className={`h-full w-full transition-opacity duration-200 ${
            ready ? "opacity-100" : "opacity-0"
          }`}
        />

        {/* Instant studio preview until all textures are GPU-ready (<150ms) */}
        {!ready && avatar.imagePath && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={avatar.frames.idle || avatar.imagePath}
            alt={avatar.name}
            className="absolute inset-0 h-full w-full object-cover"
          />
        )}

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
