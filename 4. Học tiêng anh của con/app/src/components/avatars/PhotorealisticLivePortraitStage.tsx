"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import type { AudioVisemeMetrics, AvatarDefinition } from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { ZERO_AUDIO_METRICS } from "@/lib/live/audio-player";
import {
  computeArkitFaceState,
  computeBlinkWeight,
} from "@/lib/three/arkit-face-driver";
import {
  detectAvatarEmotion,
  type AvatarEmotion,
} from "@/lib/three/emotion-engine";
import {
  PORTRAIT_LANDMARKS,
  VISEME_ATLAS_CROPS,
} from "@/lib/three/portrait-landmarks";
import { SharpVisemeTransitionController } from "@/lib/three/viseme-transition";
import { LivePortrait25DStage } from "./LivePortrait25DStage";

interface PhotorealisticLivePortraitStageProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  audioMetrics: AudioVisemeMetrics;
  getAudioMetrics?: () => AudioVisemeMetrics;
  micLevel: number;
  latestAssistantText?: string | null;
  width?: number;
  height?: number;
}

// Exact normalized mouth+chin+neck crop box matching scripts/build-viseme-atlas.mjs (on 1024x1024 base)
const ATLAS_CROP_U0 = 320 / 1024;
const ATLAS_CROP_V0 = 424 / 1024; // top-down Y
const ATLAS_CROP_W = 384 / 1024;
const ATLAS_CROP_H = 344 / 1024;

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

uniform sampler2D uBaseTex;
uniform sampler2D uAtlasTex;
uniform sampler2D uBlinkTex;

uniform vec2 uParallax;    // x: yaw turn, y: pitch nod
uniform float uRoll;       // subtle head roll in radians
uniform float uBreath;     // subtle vertical breathing offset
uniform float uBlink;      // 0..1 eye blink weight
uniform float uJawDrop;    // 0..1 continuous 60fps geometric jaw descent
uniform float uLipStretch; // -1..1 continuous 60fps horizontal lip stretch/round
uniform float uBrowLift;   // 0..1 subtle eyebrow lift
uniform float uSmile;      // 0..1 gentle cheek/smile vitality
uniform float uEyeWide;    // 0..1 subtle eye opening on surprised/attentive
uniform vec2 uGaze;        // subtle eye micro-saccade (-1..1)

uniform float uPrevViseme; // previous viseme slot (0..14)
uniform float uCurrViseme; // current sharp viseme slot (0..14)
uniform float uVisemeMix;  // 0..1 fast 22ms micro-dissolve (almost always 1.0 = razor sharp!)

uniform vec4 uFace;        // cx, cy (top-down), rx, ry
uniform vec4 uMouth;       // cx, cy (top-down), rx, ry
uniform vec4 uLeftEye;     // cx, cy (top-down), rx, ry
uniform vec4 uRightEye;    // cx, cy (top-down), rx, ry
uniform vec4 uBrows;       // cx, cy (top-down), rx, ry
uniform vec4 uAtlasCrop;   // u0, v0 (top-down), w, h

// Sample a single slot (0..14) from the 5x3 Mouth Sprite Atlas using top-down local UV (0..1)
vec3 sampleAtlasSlot(float slotIdx, vec2 localTopDown) {
  float idx = clamp(floor(slotIdx + 0.5), 0.0, 14.0);
  float col = mod(idx, 5.0);
  float row = floor(idx / 5.0);
  vec2 safeLocal = clamp(localTopDown, vec2(0.004), vec2(0.996));
  float u = (col + safeLocal.x) / 5.0;
  float vTopDown = (row + safeLocal.y) / 3.0;
  return texture2D(uAtlasTex, vec2(u, 1.0 - vTopDown)).rgb;
}

float ellipseMask(vec2 pTopDown, vec4 e, float inner, float outer) {
  vec2 d = (pTopDown - e.xy) / e.zw;
  float r = length(d);
  return 1.0 - smoothstep(inner, outer, r);
}

void main() {
  // Convert WebGL bottom-up UV to top-down image coordinates (0..1)
  vec2 p = vec2(vUv.x, 1.0 - vUv.y);

  // 1. Procedural 3D Depth Map separating Face/Head > Full Shoulders > Pastel Studio Backdrop
  float headDepth = ellipseMask(p, vec4(uFace.x, uFace.y - 0.02, uFace.z * 1.28, uFace.w * 1.24), 0.45, 1.15);
  float lowerShoulders = smoothstep(0.62, 0.78, p.y) * 0.42;
  float bodyDepth = max(headDepth, lowerShoulders);

  // Subtle head roll around neck pivot (0.5, 0.74), smoothly weighted to the head
  vec2 pivot = vec2(0.5, 0.74);
  float rollAngle = uRoll * headDepth * 0.55;
  float cr = cos(rollAngle);
  float sr = sin(rollAngle);
  vec2 rel = p - pivot;
  vec2 pRot = pivot + vec2(rel.x * cr - rel.y * sr, rel.x * sr + rel.y * cr);

  // Clean 3D parallax displacement + gentle chest/shoulder breathing
  vec2 pDisplaced = pRot;
  pDisplaced.x -= uParallax.x * bodyDepth * 0.0085;
  pDisplaced.y -= uParallax.y * bodyDepth * 0.0065;
  pDisplaced.y += uBreath * bodyDepth * 0.0055;

  // Subtle eyebrow lift on questions/thinking/surprised/emphasis
  float browMask = ellipseMask(pDisplaced, uBrows, 0.25, 1.0);
  pDisplaced.y += uBrowLift * browMask * 0.0052;

  // Subtle eye micro-saccades & surprised eye widening strictly inside the irises
  float eyeMaskL = ellipseMask(pDisplaced, vec4(uLeftEye.xy, uLeftEye.zw * 0.72), 0.15, 1.0);
  float eyeMaskR = ellipseMask(pDisplaced, vec4(uRightEye.xy, uRightEye.zw * 0.72), 0.15, 1.0);
  float irisMask = clamp(max(eyeMaskL, eyeMaskR), 0.0, 1.0);
  pDisplaced.x -= uGaze.x * irisMask * 0.0022;
  pDisplaced.y += uGaze.y * irisMask * 0.0018;
  // Slight vertical eye opening on "surprised"
  float upperLidL = smoothstep(uLeftEye.y + 0.004, uLeftEye.y - uLeftEye.w * 0.8, pDisplaced.y) * eyeMaskL;
  float upperLidR = smoothstep(uRightEye.y + 0.004, uRightEye.y - uRightEye.w * 0.8, pDisplaced.y) * eyeMaskR;
  pDisplaced.y += uEyeWide * max(upperLidL, upperLidR) * 0.0032;

  // Clamp safely inside portrait texture (textures uploaded in native sRGB -> true bright colors!)
  vec2 baseSample = clamp(pDisplaced, vec2(0.002), vec2(0.998));
  vec3 color = texture2D(uBaseTex, vec2(baseSample.x, 1.0 - baseSample.y)).rgb;

  // Lively specular eye catchlight shimmer (tiny studio gleam in upper-left iris)
  float glintL = 1.0 - smoothstep(0.0, 0.0055, length(baseSample - (uLeftEye.xy + vec2(-0.007, -0.005) + uGaze * 0.0025)));
  float glintR = 1.0 - smoothstep(0.0, 0.0055, length(baseSample - (uRightEye.xy + vec2(-0.007, -0.005) + uGaze * 0.0025)));
  color += vec3(0.11) * max(glintL, glintR) * (1.0 - uBlink);

  // 2. Razor-Sharp Single-Viseme + Continuous 60fps Geometric GPU Mouth & Jaw Morphing
  // Zero 3-frame ghosting: 1 crisp photo at a time + smooth geometric jaw-drop & lip-stretch
  vec2 mouthP = pDisplaced;
  float lipFocus = ellipseMask(mouthP, vec4(uMouth.x, uMouth.y + 0.004, uMouth.z * 1.15, uMouth.w * 1.18), 0.15, 1.0);
  float lowerChinWeight = smoothstep(uMouth.y - 0.015, uMouth.y + 0.075, mouthP.y) *
                          (1.0 - smoothstep(0.0, uMouth.z * 1.38, abs(mouthP.x - uMouth.x))) *
                          (1.0 - smoothstep(uMouth.y + 0.085, uMouth.y + 0.165, mouthP.y));

  // Subtle anti-double-warp jaw follow-through & horizontal lip shaping (keeps Disney/Pixar teeth & lips crisp)
  mouthP.y -= uJawDrop * lowerChinWeight * 0.0062;
  mouthP.x -= (mouthP.x - uMouth.x) * uLipStretch * lipFocus * 0.036;

  vec2 rawLocalAtlas = (pDisplaced - uAtlasCrop.xy) / uAtlasCrop.zw;
  vec2 localAtlas = (mouthP - uAtlasCrop.xy) / uAtlasCrop.zw;
  if (rawLocalAtlas.x > 0.01 && rawLocalAtlas.x < 0.99 && rawLocalAtlas.y > 0.01 && rawLocalAtlas.y < 0.99) {
    // Full-coverage superellipse mask evaluated on un-warped base coordinates so wide smile
    // corners & the entire lowered chin (down to y=0.704) are 100% replaced with zero clipping,
    // staying safely below the eyes (y>=0.471) and feathering smoothly onto the neck & cheeks.
    vec2 patchCenter = vec2(0.5, 0.56);
    vec2 patchHalf = vec2(0.45, 0.39);
    vec2 q = abs((rawLocalAtlas - patchCenter) / patchHalf);
    float superDist = pow(pow(q.x, 2.6) + pow(q.y, 2.6), 1.0 / 2.6);
    float mMask = 1.0 - smoothstep(0.78, 0.99, superDist);
    if (mMask > 0.001) {
      vec3 currMouth = sampleAtlasSlot(uCurrViseme, localAtlas);
      vec3 mouthColor = currMouth;
      if (uVisemeMix < 0.995) {
        vec3 prevMouth = sampleAtlasSlot(uPrevViseme, localAtlas);
        mouthColor = mix(prevMouth, currMouth, uVisemeMix);
      }
      color = mix(color, mouthColor, mMask);
    }
  }

  // 3. Independent Crisp Eye Blink Layer (strictly masked over left & right eyes)
  if (uBlink > 0.01) {
    float eyeL = ellipseMask(baseSample, vec4(uLeftEye.xy, uLeftEye.zw * 1.08), 0.55, 1.0);
    float eyeR = ellipseMask(baseSample, vec4(uRightEye.xy, uRightEye.zw * 1.08), 0.55, 1.0);
    float eyeMask = clamp(max(eyeL, eyeR), 0.0, 1.0);
    if (eyeMask > 0.001) {
      vec3 blinkColor = texture2D(uBlinkTex, vec2(baseSample.x, 1.0 - baseSample.y)).rgb;
      color = mix(color, blinkColor, eyeMask * uBlink);
    }
  }

  // 4. Studio FaceTime brightness lift (+7% clean exposure & subtle warm clarity on native sRGB)
  color = clamp(color * (1.068 + uSmile * 0.015) + vec3(0.014, 0.013, 0.011), 0.0, 1.0);

  gl_FragColor = vec4(color, 1.0);
}
`;

export function PhotorealisticLivePortraitStage({
  avatar,
  state,
  audioMetrics,
  getAudioMetrics,
  micLevel,
  latestAssistantText,
  width = 292,
  height = 322,
}: PhotorealisticLivePortraitStageProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "fallback">(
    avatar.visemeAtlasPath && avatar.imagePath ? "loading" : "fallback"
  );
  const [activeEmotionUI, setActiveEmotionUI] = useState<AvatarEmotion>("friendly");

  const stateRef = useRef<LiveConnectionState>(state);
  const audioRef = useRef<AudioVisemeMetrics>(audioMetrics);
  const getAudioRef = useRef<(() => AudioVisemeMetrics) | undefined>(
    getAudioMetrics
  );
  const micRef = useRef<number>(micLevel);
  const emotionRef = useRef<AvatarEmotion>("friendly");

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

  // Contextual 4-emotion detection from AI transcript (friendly / happy / thinking / surprised)
  const lastTextRef = useRef<string | null>(null);
  useEffect(() => {
    if (!latestAssistantText || latestAssistantText === lastTextRef.current) return;
    lastTextRef.current = latestAssistantText;
    const detected = detectAvatarEmotion(latestAssistantText);
    if (detected !== "friendly") {
      emotionRef.current = detected;
      setActiveEmotionUI(detected);
      const timer = setTimeout(() => {
        emotionRef.current = "friendly";
        setActiveEmotionUI("friendly");
      }, 3000);
      return () => clearTimeout(timer);
    }
  }, [latestAssistantText]);

  useEffect(() => {
    lastTextRef.current = null;
    emotionRef.current = "friendly";
    setActiveEmotionUI("friendly");
  }, [avatar.id]);

  // WebGL Photorealistic LivePortrait Shader lifecycle
  useEffect(() => {
    const baseUrl = avatar.frames.idle || avatar.imagePath;
    const atlasUrl = avatar.visemeAtlasPath;
    const blinkUrl = avatar.frames.blink || baseUrl;
    const container = mountRef.current;

    if (!baseUrl || !atlasUrl || !blinkUrl || !container) {
      setStatus("fallback");
      return;
    }

    setStatus("loading");
    let disposed = false;
    let rafId: number | null = null;
    let renderer: THREE.WebGLRenderer | null = null;
    const loadedTextures: THREE.Texture[] = [];

    try {
      const isCompactDevice =
        typeof window !== "undefined" &&
        (window.innerWidth <= 1024 ||
          /Android|iPhone|iPad/i.test(navigator.userAgent));
      const maxDpr = isCompactDevice ? 2 : 2.5;

      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxDpr));
      renderer.setSize(width, height, false);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      renderer.domElement.style.display = "block";
      renderer.domElement.style.objectFit = "cover";

      container.innerHTML = "";
      container.appendChild(renderer.domElement);

      const handleContextLost = (ev: Event) => {
        ev.preventDefault();
        if (!disposed) setStatus("fallback");
      };
      renderer.domElement.addEventListener("webglcontextlost", handleContextLost);

      const scene = new THREE.Scene();
      const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

      const lm = PORTRAIT_LANDMARKS[avatar.id];
      const loader = new THREE.TextureLoader();

      // IMPORTANT: Use NoColorSpace so custom ShaderMaterial samples native sRGB directly
      // without linearizing & darkening midtones by ~2.2x!
      const loadTex = (url: string) =>
        new Promise<THREE.Texture>((resolve, reject) => {
          loader.load(
            url,
            (tex) => {
              tex.colorSpace = THREE.NoColorSpace;
              tex.minFilter = THREE.LinearFilter;
              tex.magFilter = THREE.LinearFilter;
              tex.generateMipmaps = false;
              tex.wrapS = THREE.ClampToEdgeWrapping;
              tex.wrapT = THREE.ClampToEdgeWrapping;
              loadedTextures.push(tex);
              resolve(tex);
            },
            undefined,
            reject
          );
        });

      Promise.all([loadTex(baseUrl), loadTex(atlasUrl), loadTex(blinkUrl)])
        .then(([baseTex, atlasTex, blinkTex]) => {
          if (disposed || !renderer) return;

          const uniforms = {
            uBaseTex: { value: baseTex },
            uAtlasTex: { value: atlasTex },
            uBlinkTex: { value: blinkTex },
            uParallax: { value: new THREE.Vector2(0, 0) },
            uRoll: { value: 0 },
            uBreath: { value: 0 },
            uBlink: { value: 0 },
            uJawDrop: { value: 0 },
            uLipStretch: { value: 0 },
            uBrowLift: { value: 0 },
            uSmile: { value: 0 },
            uEyeWide: { value: 0 },
            uGaze: { value: new THREE.Vector2(0, 0) },
            uPrevViseme: { value: 0 },
            uCurrViseme: { value: 0 },
            uVisemeMix: { value: 1 },
            uFace: {
              value: new THREE.Vector4(
                lm.face.cx,
                lm.face.cy,
                lm.face.rx,
                lm.face.ry
              ),
            },
            uMouth: {
              value: new THREE.Vector4(
                lm.mouth.cx,
                lm.mouth.cy,
                lm.mouth.rx,
                lm.mouth.ry
              ),
            },
            uLeftEye: {
              value: new THREE.Vector4(
                lm.leftEye.cx,
                lm.leftEye.cy,
                lm.leftEye.rx,
                lm.leftEye.ry
              ),
            },
            uRightEye: {
              value: new THREE.Vector4(
                lm.rightEye.cx,
                lm.rightEye.cy,
                lm.rightEye.rx,
                lm.rightEye.ry
              ),
            },
            uBrows: {
              value: new THREE.Vector4(
                lm.brows.cx,
                lm.brows.cy,
                lm.brows.rx,
                lm.brows.ry
              ),
            },
            uAtlasCrop: {
              value: (() => {
                const crop = VISEME_ATLAS_CROPS[avatar.id] ?? {
                  u0: ATLAS_CROP_U0,
                  v0: ATLAS_CROP_V0,
                  w: ATLAS_CROP_W,
                  h: ATLAS_CROP_H,
                };
                return new THREE.Vector4(crop.u0, crop.v0, crop.w, crop.h);
              })(),
            },
          };

          const geometry = new THREE.PlaneGeometry(2, 2);
          const material = new THREE.ShaderMaterial({
            uniforms,
            vertexShader: VERTEX_SHADER,
            fragmentShader: FRAGMENT_SHADER,
            depthTest: false,
            depthWrite: false,
          });
          const quad = new THREE.Mesh(geometry, material);
          scene.add(quad);

          renderer.render(scene, camera);
          setStatus("ready");

          // Smooth 60fps direct-GPU loop (zero React re-renders per frame)
          const visemeCtrl = new SharpVisemeTransitionController();
          let prevMs = performance.now();
          let smoothYaw = 0;
          let smoothPitch = 0;
          let smoothRoll = 0;
          let smoothJaw = 0;
          let smoothBrow = 0;
          let smoothSmile = 0;
          let smoothEyeWide = 0;
          let smoothGazeX = 0;
          let smoothGazeY = 0;

          const animate = (nowMs: number) => {
            if (disposed || !renderer) return;
            const dt = Math.min(0.05, Math.max(0.004, (nowMs - prevMs) / 1000));
            prevMs = nowMs;
            const timeSec = nowMs / 1000;

            const liveAudio = getAudioRef.current
              ? getAudioRef.current()
              : audioRef.current ?? ZERO_AUDIO_METRICS;
            const blinkWeight = computeBlinkWeight(timeSec);

            const face = computeArkitFaceState({
              state: stateRef.current,
              audio: liveAudio,
              micLevel: micRef.current,
              isHappyActive: emotionRef.current === "happy",
              mood: emotionRef.current,
              timeSec,
              blinkWeight,
            });

            const lipAlpha = 1 - Math.exp(-dt * 28); // Crisp 60fps jaw response
            const poseAlpha = 1 - Math.exp(-dt * 7.5); // Smooth natural head motion

            const visemeState = visemeCtrl.update(
              face.visemes,
              liveAudio.amplitude,
              nowMs
            );

            // Zero out jaw-drop warp when lips are firmly closed (sil or PP) so P/B/M closures stay crisp
            const isClosedMouth =
              visemeState.currSlot === 0 || visemeState.currSlot === 1;
            const targetJaw = isClosedMouth ? 0 : face.jawOpen;

            smoothYaw += (face.pose.headYaw * 8.5 - smoothYaw) * poseAlpha;
            smoothPitch += (face.pose.headPitch * 7.5 - smoothPitch) * poseAlpha;
            smoothRoll += (face.pose.headRoll * 0.65 - smoothRoll) * poseAlpha;
            smoothJaw += (targetJaw - smoothJaw) * lipAlpha;
            smoothBrow += (face.browLift - smoothBrow) * poseAlpha;
            smoothSmile +=
              ((emotionRef.current === "happy" ? 1 : face.mouthSmile * 0.4) -
                smoothSmile) *
              poseAlpha;
            smoothEyeWide +=
              ((face.blendshapes.eyeWideLeft ?? 0) - smoothEyeWide) * poseAlpha;
            smoothGazeX += (face.eyeGazeX - smoothGazeX) * poseAlpha;
            smoothGazeY += (face.eyeGazeY - smoothGazeY) * poseAlpha;

            uniforms.uParallax.value.set(smoothYaw, smoothPitch);
            uniforms.uRoll.value = smoothRoll;
            uniforms.uBreath.value = Math.sin(timeSec * 1.55);
            uniforms.uBlink.value = blinkWeight;
            uniforms.uJawDrop.value = smoothJaw;
            uniforms.uLipStretch.value = visemeState.lipStretch;
            uniforms.uBrowLift.value = smoothBrow;
            uniforms.uSmile.value = smoothSmile;
            uniforms.uEyeWide.value = smoothEyeWide;
            uniforms.uGaze.value.set(smoothGazeX, smoothGazeY);
            uniforms.uPrevViseme.value = visemeState.prevSlot;
            uniforms.uCurrViseme.value = visemeState.currSlot;
            uniforms.uVisemeMix.value = visemeState.blend;

            renderer.render(scene, camera);
            rafId = requestAnimationFrame(animate);
          };

          rafId = requestAnimationFrame(animate);
        })
        .catch(() => {
          if (!disposed) setStatus("fallback");
        });

      return () => {
        disposed = true;
        if (rafId !== null) cancelAnimationFrame(rafId);
        renderer?.domElement.removeEventListener(
          "webglcontextlost",
          handleContextLost
        );
        for (const tex of loadedTextures) tex.dispose();
        renderer?.dispose();
        container.innerHTML = "";
      };
    } catch {
      setStatus("fallback");
      return () => {
        disposed = true;
      };
    }
  }, [
    avatar.frames.blink,
    avatar.frames.idle,
    avatar.id,
    avatar.imagePath,
    avatar.visemeAtlasPath,
    height,
    width,
  ]);

  if (status === "fallback") {
    return (
      <LivePortrait25DStage
        avatar={avatar}
        state={state}
        audioMetrics={audioMetrics}
        getAudioMetrics={getAudioMetrics}
        micLevel={micLevel}
        latestAssistantText={latestAssistantText}
        width={width}
        height={height}
      />
    );
  }

  const isSpeaking = state === "speaking" || audioMetrics.amplitude >= 0.04;
  const isListening = state === "listening";
  const isThinking = state === "thinking" || state === "connecting";

  const ringClass = isSpeaking
    ? "ring-4 ring-indigo-400/75 shadow-indigo-500/25"
    : isListening
    ? "ring-4 ring-emerald-400/70 shadow-emerald-500/20"
    : isThinking
    ? "ring-4 ring-amber-300/65 shadow-amber-400/20"
    : "ring-2 ring-white/90 shadow-slate-900/15";

  return (
    <div
      className="relative flex flex-col items-center select-none"
      style={{ width }}
    >
      {/* Bright Studio Photorealistic Video Call Stage */}
      <div
        className={`relative overflow-hidden rounded-[2rem] bg-indigo-50 shadow-2xl transition-all duration-300 ${ringClass}`}
        style={{ width, height }}
      >
        {/* Instant base portrait visible ONLY while WebGL textures warm up (~100ms, zero blank screen) */}
        {status !== "ready" && (avatar.frames.idle || avatar.imagePath) && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={avatar.frames.idle || avatar.imagePath}
            alt={avatar.name}
            className="pointer-events-none absolute inset-0 h-full w-full object-cover"
          />
        )}

        {/* WebGL LivePortrait Canvas */}
        <div
          ref={mountRef}
          className={`relative z-10 h-full w-full transition-opacity duration-300 ${
            status === "ready" ? "opacity-100" : "opacity-0"
          }`}
        />

        {/* Video-Call Live Status Pill */}
        <div className="pointer-events-none absolute top-3 left-3 z-20 flex items-center gap-1.5 rounded-full bg-slate-900/40 px-2.5 py-1 text-[11px] font-semibold text-white backdrop-blur-md">
          <span
            className={`h-2 w-2 rounded-full ${
              isSpeaking
                ? "animate-pulse bg-indigo-300"
                : isListening
                ? "animate-pulse bg-emerald-300"
                : isThinking
                ? "animate-pulse bg-amber-300"
                : "bg-emerald-300"
            }`}
          />
          <span>
            {isSpeaking
              ? "Speaking"
              : isListening
              ? "Listening"
              : isThinking
              ? "Thinking"
              : "Live HD"}
          </span>
        </div>

        {/* Contextual Emotion Pill (positioned neatly below status pill so top-right stays free for HD/3D toggle) */}
        {activeEmotionUI !== "friendly" && status === "ready" && (
          <div className="pointer-events-none absolute top-11 left-3 z-20 rounded-full bg-white/90 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700 shadow-sm backdrop-blur">
            {activeEmotionUI === "happy"
              ? "✨ Great!"
              : activeEmotionUI === "surprised"
              ? "😮 Wow!"
              : "🤔 Thinking"}
          </div>
        )}

        {/* Light, Translucent Bottom Nameplate + Reactive Voice Bars (keeps portrait bright) */}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 flex items-end justify-between bg-gradient-to-t from-slate-900/35 via-slate-900/10 to-transparent px-4 pt-6 pb-3 text-white">
          <div className="drop-shadow-sm">
            <p className="text-sm leading-tight font-bold tracking-tight">
              {avatar.name}
            </p>
            <p className="text-[11px] font-medium text-white/90">
              {avatar.displayRole}
            </p>
          </div>
          {isSpeaking && (
            <div className="flex items-end gap-0.5" aria-hidden="true">
              {[0.55, 0.95, 0.7, 1.0, 0.6].map((h, i) => (
                <span
                  key={i}
                  className="w-1 rounded-full bg-white/90 transition-all duration-75"
                  style={{
                    height: `${Math.max(
                      4,
                      Math.round((6 + audioMetrics.amplitude * 14) * h)
                    )}px`,
                  }}
                />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
