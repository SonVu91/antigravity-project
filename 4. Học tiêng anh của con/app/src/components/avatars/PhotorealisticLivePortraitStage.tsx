"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import type {
  AudioVisemeMetrics,
  AvatarDefinition,
  OculusVisemeWeights,
} from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { ZERO_AUDIO_METRICS } from "@/lib/live/audio-player";
import {
  createSilentVisemes,
  OCULUS_VISEME_KEYS,
} from "@/lib/live/pcm-viseme-analyzer";
import {
  computeArkitFaceState,
  computeBlinkWeight,
} from "@/lib/three/arkit-face-driver";
import {
  detectConversationalMood,
  type ConversationalMood,
} from "@/lib/three/live-portrait-driver";
import { PORTRAIT_LANDMARKS } from "@/lib/three/portrait-landmarks";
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

// Exact normalized mouth+chin crop box matching scripts/build-viseme-atlas.mjs (on 1024x1024 base)
const ATLAS_CROP_U0 = 320 / 1024;
const ATLAS_CROP_V0 = 424 / 1024; // top-down Y
const ATLAS_CROP_W = 384 / 1024;
const ATLAS_CROP_H = 288 / 1024;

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

uniform vec2 uParallax;   // x: yaw turn, y: pitch nod
uniform float uRoll;      // subtle head roll in radians
uniform float uBreath;    // subtle vertical breathing offset
uniform float uBlink;     // 0..1 eye blink weight
uniform float uJawDrop;   // 0..1 continuous micro-jaw descent
uniform float uBrowLift;  // 0..1 subtle eyebrow lift
uniform float uSmile;     // 0..1 gentle cheek/smile glow

uniform vec3 uVisemeIdx;  // top 3 active viseme slot indices (0..14)
uniform vec3 uVisemeW;    // normalized weights for top 3 visemes (sum = 1)

uniform vec4 uFace;       // cx, cy (top-down), rx, ry
uniform vec4 uMouth;      // cx, cy (top-down), rx, ry
uniform vec4 uLeftEye;    // cx, cy (top-down), rx, ry
uniform vec4 uRightEye;   // cx, cy (top-down), rx, ry
uniform vec4 uBrows;      // cx, cy (top-down), rx, ry
uniform vec4 uAtlasCrop;  // u0, v0 (top-down), w, h

// Sample a single slot (0..14) from the 5x3 Mouth Sprite Atlas using top-down local UV (0..1)
vec3 sampleAtlasSlot(float slotIdx, vec2 localTopDown) {
  float idx = clamp(floor(slotIdx + 0.5), 0.0, 14.0);
  float col = mod(idx, 5.0);
  float row = floor(idx / 5.0);
  // Inset slightly by 1px to avoid bleeding across neighboring atlas tiles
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
  // Extending shoulder depth smoothly across the full lower frame prevents any edge stretching at sweater boundaries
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

  // Clean 3D parallax displacement + gentle chest/shoulder breathing (zero shoulder edge smearing)
  vec2 pDisplaced = pRot;
  pDisplaced.x -= uParallax.x * bodyDepth * 0.0085;
  pDisplaced.y -= uParallax.y * bodyDepth * 0.0065;
  pDisplaced.y += uBreath * bodyDepth * 0.0055;

  // Subtle eyebrow lift on questions/curiosity/emphasis
  float browMask = ellipseMask(pDisplaced, uBrows, 0.25, 1.0);
  pDisplaced.y += uBrowLift * browMask * 0.0042;

  // Clamp safely inside portrait texture
  vec2 baseSample = clamp(pDisplaced, vec2(0.002), vec2(0.998));
  vec3 color = texture2D(uBaseTex, vec2(baseSample.x, 1.0 - baseSample.y)).rgb;

  // 2. 15-Oculus-Viseme Photorealistic Mouth Blending + Continuous Micro-Jaw Warp
  // Strictly inside the feathered mouth+chin region so eyes, glasses, nose & hair stay 100% razor-sharp
  vec2 mouthP = pDisplaced;
  float lowerChinWeight = smoothstep(uMouth.y - 0.02, uMouth.y + 0.09, mouthP.y) *
                          (1.0 - smoothstep(0.0, uMouth.z * 1.45, abs(mouthP.x - uMouth.x))) *
                          (1.0 - smoothstep(uMouth.y + 0.08, uMouth.y + 0.17, mouthP.y));
  // Subtle organic vertical jaw descent between visemes for silky 60fps transitions
  mouthP.y -= uJawDrop * lowerChinWeight * 0.0095;

  vec2 localAtlas = (mouthP - uAtlasCrop.xy) / uAtlasCrop.zw;
  if (localAtlas.x > 0.01 && localAtlas.x < 0.99 && localAtlas.y > 0.01 && localAtlas.y < 0.99) {
    // Feathered elliptical mouth+chin mask well inside the atlas patch boundaries
    float mMask = ellipseMask(
      mouthP,
      vec4(uMouth.x, uMouth.y + 0.018, uAtlasCrop.z * 0.42, uAtlasCrop.w * 0.42),
      0.48,
      0.96
    );
    if (mMask > 0.001) {
      vec3 c0 = sampleAtlasSlot(uVisemeIdx.x, localAtlas);
      vec3 c1 = sampleAtlasSlot(uVisemeIdx.y, localAtlas);
      vec3 c2 = sampleAtlasSlot(uVisemeIdx.z, localAtlas);
      vec3 mouthColor = c0 * uVisemeW.x + c1 * uVisemeW.y + c2 * uVisemeW.z;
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

  // 4. Subtle warm vitality lift when smiling/praising
  color *= 1.0 + uSmile * 0.018;

  gl_FragColor = vec4(color, 1.0);
}
`;

function pickTopThreeVisemes(weights: OculusVisemeWeights): {
  indices: [number, number, number];
  values: [number, number, number];
} {
  let i0 = 0;
  let v0 = -1;
  let i1 = 0;
  let v1 = -1;
  let i2 = 0;
  let v2 = -1;

  for (let i = 0; i < OCULUS_VISEME_KEYS.length; i++) {
    const w = weights[OCULUS_VISEME_KEYS[i]] ?? 0;
    if (w > v0) {
      i2 = i1;
      v2 = v1;
      i1 = i0;
      v1 = v0;
      i0 = i;
      v0 = w;
    } else if (w > v1) {
      i2 = i1;
      v2 = v1;
      i1 = i;
      v1 = w;
    } else if (w > v2) {
      i2 = i;
      v2 = w;
    }
  }

  const w0 = Math.pow(Math.max(0, v0), 1.35);
  const w1 = Math.pow(Math.max(0, v1), 1.35);
  const w2 = Math.pow(Math.max(0, v2), 1.6) * 0.35;
  const sum = w0 + w1 + w2;
  if (sum <= 0.0001) {
    return { indices: [0, 0, 0], values: [1, 0, 0] };
  }
  return {
    indices: [i0, i1, i2],
    values: [w0 / sum, w1 / sum, w2 / sum],
  };
}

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
  const [activeMoodUI, setActiveMoodUI] = useState<ConversationalMood>("neutral");

  const stateRef = useRef<LiveConnectionState>(state);
  const audioRef = useRef<AudioVisemeMetrics>(audioMetrics);
  const getAudioRef = useRef<(() => AudioVisemeMetrics) | undefined>(
    getAudioMetrics
  );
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

  // Conversational mood detection from AI transcript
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

  // WebGL Photorealistic LivePortrait Shader lifecycle
  useEffect(() => {
    const baseUrl = avatar.imagePath;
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

      const loadTex = (url: string) =>
        new Promise<THREE.Texture>((resolve, reject) => {
          loader.load(
            url,
            (tex) => {
              tex.colorSpace = THREE.SRGBColorSpace;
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
            uBrowLift: { value: 0 },
            uSmile: { value: 0 },
            uVisemeIdx: { value: new THREE.Vector3(0, 0, 0) },
            uVisemeW: { value: new THREE.Vector3(1, 0, 0) },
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
              value: new THREE.Vector4(
                ATLAS_CROP_U0,
                ATLAS_CROP_V0,
                ATLAS_CROP_W,
                ATLAS_CROP_H
              ),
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
          let prevMs = performance.now();
          let smoothYaw = 0;
          let smoothPitch = 0;
          let smoothRoll = 0;
          let smoothJaw = 0;
          let smoothBrow = 0;
          let smoothSmile = 0;
          const smoothVisemes: OculusVisemeWeights = createSilentVisemes();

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
              isHappyActive: moodRef.current === "happy",
              mood: moodRef.current,
              timeSec,
              blinkWeight,
            });

            const lipAlpha = 1 - Math.exp(-dt * 28); // Crisp 60fps lip-sync
            const poseAlpha = 1 - Math.exp(-dt * 7.5); // Smooth natural head motion

            for (const key of OCULUS_VISEME_KEYS) {
              smoothVisemes[key] += (face.visemes[key] - smoothVisemes[key]) * lipAlpha;
            }
            const top3 = pickTopThreeVisemes(smoothVisemes);

            smoothYaw += (face.pose.headYaw * 8.5 - smoothYaw) * poseAlpha;
            smoothPitch += (face.pose.headPitch * 7.5 - smoothPitch) * poseAlpha;
            smoothRoll += (face.pose.headRoll * 0.65 - smoothRoll) * poseAlpha;
            smoothJaw += (face.jawOpen - smoothJaw) * lipAlpha;
            smoothBrow += (face.browLift - smoothBrow) * poseAlpha;
            smoothSmile +=
              ((moodRef.current === "happy" ? 1 : face.mouthSmile * 0.4) -
                smoothSmile) *
              poseAlpha;

            uniforms.uParallax.value.set(smoothYaw, smoothPitch);
            uniforms.uRoll.value = smoothRoll;
            uniforms.uBreath.value = Math.sin(timeSec * 1.55);
            uniforms.uBlink.value = blinkWeight;
            uniforms.uJawDrop.value = smoothJaw;
            uniforms.uBrowLift.value = smoothBrow;
            uniforms.uSmile.value = smoothSmile;
            uniforms.uVisemeIdx.value.set(
              top3.indices[0],
              top3.indices[1],
              top3.indices[2]
            );
            uniforms.uVisemeW.value.set(
              top3.values[0],
              top3.values[1],
              top3.values[2]
            );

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
  }, [avatar.frames.blink, avatar.id, avatar.imagePath, avatar.visemeAtlasPath, height, width]);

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
    : "ring-2 ring-white/85 shadow-slate-900/15";

  return (
    <div
      className="relative flex flex-col items-center select-none"
      style={{ width }}
    >
      {/* Photorealistic Video Call Stage (keeps original studio pastel backdrop razor-sharp) */}
      <div
        className={`relative overflow-hidden rounded-[2rem] bg-indigo-100 shadow-2xl transition-all duration-300 ${ringClass}`}
        style={{ width, height }}
      >
        {/* Instant base portrait visible ONLY while WebGL textures warm up (~100ms, zero blank screen) */}
        {status !== "ready" && avatar.imagePath && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={avatar.imagePath}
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
        <div className="pointer-events-none absolute top-3 left-3 z-20 flex items-center gap-1.5 rounded-full bg-slate-900/50 px-2.5 py-1 text-[11px] font-semibold text-white backdrop-blur-md">
          <span
            className={`h-2 w-2 rounded-full ${
              isSpeaking
                ? "animate-pulse bg-indigo-400"
                : isListening
                ? "animate-pulse bg-emerald-400"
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

        {/* Conversational Mood Badge */}
        {activeMoodUI !== "neutral" && status === "ready" && (
          <div className="pointer-events-none absolute top-3 right-3 z-20 rounded-full bg-white/85 px-2.5 py-0.5 text-xs font-bold text-indigo-700 shadow-sm backdrop-blur">
            {activeMoodUI === "happy" ? "✨ Great!" : "🤔 Curious"}
          </div>
        )}

        {/* FaceTime / HeyGen Bottom Nameplate + Reactive Voice Bars */}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 flex items-end justify-between bg-gradient-to-t from-slate-950/60 via-slate-950/15 to-transparent px-4 pt-8 pb-3 text-white">
          <div>
            <p className="text-sm leading-tight font-bold tracking-tight">
              {avatar.name}
            </p>
            <p className="text-[11px] font-medium text-white/85">
              {avatar.displayRole}
            </p>
          </div>
          {isSpeaking && (
            <div className="flex items-end gap-0.5" aria-hidden="true">
              {[0.55, 0.95, 0.7, 1.0, 0.6].map((h, i) => (
                <span
                  key={i}
                  className="w-1 rounded-full bg-indigo-200 transition-all duration-75"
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
