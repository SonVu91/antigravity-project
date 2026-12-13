"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type {
  AnimalAvatarId,
  AudioVisemeMetrics,
  AvatarDefinition,
} from "@/lib/types";
import type { LiveConnectionState } from "@/lib/live/gemini-live-client";
import { ZERO_AUDIO_METRICS } from "@/lib/live/audio-player";
import { detectPositiveEmotion } from "@/lib/avatar-expression";
import {
  computeArkitFaceState,
  computeBlinkWeight,
} from "@/lib/three/arkit-face-driver";
import { buildAnimal3DRig, type Animal3DRig } from "@/lib/three/animal-3d-rig";
import { AnimatedPortraitAvatar } from "./AnimatedPortraitAvatar";

interface WebGLAvatarStageProps {
  avatar: AvatarDefinition;
  state: LiveConnectionState;
  audioMetrics: AudioVisemeMetrics;
  getAudioMetrics?: () => AudioVisemeMetrics;
  micLevel: number;
  latestAssistantText?: string | null;
  width?: number;
  height?: number;
}

interface MorphMeshEntry {
  mesh: THREE.Mesh;
  dict: Record<string, number>;
  influences: number[];
}

interface SkeletonRefs {
  head: THREE.Object3D | null;
  neck: THREE.Object3D | null;
  spine: THREE.Object3D | null;
  baseHeadRot: THREE.Euler;
  baseNeckRot: THREE.Euler;
  baseSpineRot: THREE.Euler;
  baseModelY: number;
}

const BACKDROP_GRADIENTS: Record<string, string> = {
  puppy: "radial-gradient(circle at 50% 35%, #FEF3C7 0%, #FDE68A 55%, #F59E0B33 100%)",
  kitty: "radial-gradient(circle at 50% 35%, #FCE7F3 0%, #FBCFE8 55%, #EC489928 100%)",
  bear: "radial-gradient(circle at 50% 35%, #FFEDD5 0%, #FED7AA 55%, #B4530928 100%)",
  dino: "radial-gradient(circle at 50% 35%, #D1FAE5 0%, #A7F3D0 55%, #10B98128 100%)",
  teacher_emma: "radial-gradient(circle at 50% 30%, #EEF2FF 0%, #DBEAFE 55%, #C7D2FE 100%)",
  teacher_leo: "radial-gradient(circle at 50% 30%, #E0F2FE 0%, #DBEAFE 55%, #CBD5E1 100%)",
};

export function WebGLAvatarStage({
  avatar,
  state,
  audioMetrics,
  getAudioMetrics,
  micLevel,
  latestAssistantText,
  width = 296,
  height = 326,
}: WebGLAvatarStageProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);
  const [modelReady, setModelReady] = useState(false);

  // Keep latest reactive props in refs so the 60fps WebGL loop never restarts on prop changes
  const stateRef = useRef<LiveConnectionState>(state);
  const audioRef = useRef<AudioVisemeMetrics>(audioMetrics);
  const getAudioRef = useRef<(() => AudioVisemeMetrics) | undefined>(getAudioMetrics);
  const micRef = useRef<number>(micLevel);
  const happyRef = useRef<boolean>(false);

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

  // Trigger joyful beaming expression when AI praises the learner
  const [isHappyUI, setIsHappyUI] = useState(false);
  const lastPraiseRef = useRef<string | null>(null);
  useEffect(() => {
    if (!latestAssistantText) return;
    if (
      latestAssistantText !== lastPraiseRef.current &&
      detectPositiveEmotion(latestAssistantText)
    ) {
      lastPraiseRef.current = latestAssistantText;
      happyRef.current = true;
      setIsHappyUI(true);
      const timer = setTimeout(() => {
        happyRef.current = false;
        setIsHappyUI(false);
      }, 2800);
      return () => clearTimeout(timer);
    }
  }, [latestAssistantText]);

  useEffect(() => {
    lastPraiseRef.current = null;
    happyRef.current = false;
    setIsHappyUI(false);
  }, [avatar.id]);

  // Main Three.js WebGL scene lifecycle
  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    setModelReady(false);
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
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.12;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(28, width / height, 0.05, 30);

    // 3-point warm studio video-call lighting
    const hemi = new THREE.HemisphereLight(0xfffaf2, 0xbcd0f0, 1.25);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xfff6eb, 1.65);
    keyLight.position.set(1.6, 2.2, 2.8);
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xdbeafe, 0.85);
    fillLight.position.set(-2.0, 1.2, 1.8);
    scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xffffff, 0.65);
    rimLight.position.set(0.2, 2.4, -2.2);
    scene.add(rimLight);

    let disposed = false;
    let rafId = 0;
    let animalRig: Animal3DRig | null = null;
    let teacherRoot: THREE.Object3D | null = null;
    const morphMeshes: MorphMeshEntry[] = [];
    let skeleton: SkeletonRefs | null = null;

    if (avatar.category === "animal") {
      // Stylized 3D Pixar-inspired animal rig with articulated jaw, eyes, lids, brows, ears
      animalRig = buildAnimal3DRig(avatar.id as AnimalAvatarId);
      scene.add(animalRig.root);
      camera.fov = 32;
      camera.position.set(0, 0.12, 3.68);
      camera.lookAt(0, 0.06, 0);
      camera.updateProjectionMatrix();
      setModelReady(true);
    } else if (avatar.modelPath) {
      // Realistic 3D Humanoid Teacher GLB with 52 ARKit facial blendshapes
      const loader = new GLTFLoader();
      loader.load(
        avatar.modelPath,
        (gltf) => {
          if (disposed) return;
          const model = gltf.scene;
          scene.add(model);
          teacherRoot = model;

          // Relax T-pose arms gently downward for a natural video-call posture
          const relaxBone = (
            namePattern: RegExp,
            rotX: number,
            rotZ: number
          ) => {
            model.traverse((obj) => {
              if (obj.name && namePattern.test(obj.name)) {
                obj.rotation.x += rotX;
                obj.rotation.z += rotZ;
              }
            });
          };
          relaxBone(/^(mixamorig)?LeftArm$/i, 0.12, 1.12);
          relaxBone(/^(mixamorig)?RightArm$/i, 0.12, -1.12);
          relaxBone(/^(mixamorig)?LeftShoulder$/i, 0, -0.08);
          relaxBone(/^(mixamorig)?RightShoulder$/i, 0, 0.08);

          // Collect all meshes with ARKit / Oculus Viseme morph targets
          let headBone: THREE.Object3D | null = null;
          let neckBone: THREE.Object3D | null = null;
          let spineBone: THREE.Object3D | null = null;
          let eyeBone: THREE.Object3D | null = null;

          model.traverse((obj) => {
            if (obj.name) {
              if (/^(mixamorig)?Head$/i.test(obj.name)) headBone = obj;
              else if (/^(mixamorig)?Neck$/i.test(obj.name)) neckBone = obj;
              else if (/^(mixamorig)?Spine2$/i.test(obj.name)) spineBone = obj;
              else if (/^(mixamorig)?LeftEye$/i.test(obj.name)) eyeBone = obj;
            }
            const mesh = obj as THREE.Mesh;
            if (
              mesh.isMesh &&
              mesh.morphTargetDictionary &&
              mesh.morphTargetInfluences
            ) {
              mesh.frustumCulled = false;
              morphMeshes.push({
                mesh,
                dict: mesh.morphTargetDictionary,
                influences: mesh.morphTargetInfluences,
              });
            }
          });

          model.updateMatrixWorld(true);

          // Auto-frame camera directly at the teacher's face & shoulders (FaceTime portrait)
          const focusPos = new THREE.Vector3();
          const targetObj = (eyeBone || headBone) as THREE.Object3D | null;
          if (targetObj) {
            targetObj.getWorldPosition(focusPos);
          } else {
            const box = new THREE.Box3().setFromObject(model);
            focusPos.set(
              (box.min.x + box.max.x) * 0.5,
              box.max.y - (box.max.y - box.min.y) * 0.12,
              (box.min.z + box.max.z) * 0.5
            );
          }

          camera.fov = 26;
          camera.position.set(focusPos.x, focusPos.y - 0.015, focusPos.z + 0.86);
          camera.lookAt(focusPos.x, focusPos.y - 0.035, focusPos.z);
          camera.updateProjectionMatrix();

          skeleton = {
            head: headBone,
            neck: neckBone,
            spine: spineBone,
            baseHeadRot: headBone
              ? (headBone as THREE.Object3D).rotation.clone()
              : new THREE.Euler(),
            baseNeckRot: neckBone
              ? (neckBone as THREE.Object3D).rotation.clone()
              : new THREE.Euler(),
            baseSpineRot: spineBone
              ? (spineBone as THREE.Object3D).rotation.clone()
              : new THREE.Euler(),
            baseModelY: model.position.y,
          };

          setModelReady(true);
        },
        undefined,
        (err) => {
          console.error("Failed to load 3D teacher GLB:", err);
          if (!disposed) setWebglFailed(true);
        }
      );
    }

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

      const blinkWeight = computeBlinkWeight(timeSec);
      const faceState = computeArkitFaceState({
        state: stateRef.current,
        audio: liveAudio,
        micLevel: micRef.current,
        isHappyActive: happyRef.current,
        timeSec,
        blinkWeight,
      });

      if (animalRig) {
        animalRig.applyFaceState(faceState, dt);
      }

      if (morphMeshes.length > 0) {
        const blendLerp = 1 - Math.exp(-20 * dt);
        for (const entry of morphMeshes) {
          for (const [name, targetWeight] of Object.entries(
            faceState.blendshapes
          )) {
            const idx = entry.dict[name];
            if (idx !== undefined) {
              const cur = entry.influences[idx] ?? 0;
              entry.influences[idx] = cur + (targetWeight - cur) * blendLerp;
            }
          }
        }
      }

      if (skeleton && teacherRoot) {
        const poseLerp = 1 - Math.exp(-8 * dt);
        teacherRoot.position.y =
          skeleton.baseModelY + faceState.pose.breathY;

        if (skeleton.head) {
          skeleton.head.rotation.x +=
            (skeleton.baseHeadRot.x +
              faceState.pose.headPitch -
              skeleton.head.rotation.x) *
            poseLerp;
          skeleton.head.rotation.y +=
            (skeleton.baseHeadRot.y +
              faceState.pose.headYaw -
              skeleton.head.rotation.y) *
            poseLerp;
          skeleton.head.rotation.z +=
            (skeleton.baseHeadRot.z +
              faceState.pose.headRoll -
              skeleton.head.rotation.z) *
            poseLerp;
        }
        if (skeleton.neck) {
          skeleton.neck.rotation.x +=
            (skeleton.baseNeckRot.x +
              faceState.pose.neckPitch -
              skeleton.neck.rotation.x) *
            poseLerp;
          skeleton.neck.rotation.y +=
            (skeleton.baseNeckRot.y +
              faceState.pose.neckYaw -
              skeleton.neck.rotation.y) *
            poseLerp;
        }
        if (skeleton.spine) {
          skeleton.spine.rotation.x +=
            (skeleton.baseSpineRot.x +
              faceState.pose.spinePitch -
              skeleton.spine.rotation.x) *
            poseLerp;
        }
      }

      renderer.render(scene, camera);
    };

    rafId = requestAnimationFrame(animate);

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      animalRig?.dispose();
      if (teacherRoot) {
        teacherRoot.traverse((obj) => {
          const mesh = obj as THREE.Mesh;
          if (mesh.isMesh) {
            mesh.geometry?.dispose();
            if (Array.isArray(mesh.material)) {
              mesh.material.forEach((m) => m.dispose());
            } else {
              mesh.material?.dispose();
            }
          }
        });
      }
      renderer.dispose();
      container.innerHTML = "";
    };
  }, [avatar.id, avatar.category, avatar.modelPath, width, height]);

  // Graceful fallback if WebGL is unavailable on the device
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
  const isSpeaking = state === "speaking" || amplitude >= 0.04;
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

  const glowSpread = isSpeaking
    ? Math.round(14 + amplitude * 24)
    : isListening
    ? Math.round(10 + micLevel * 18)
    : 6;

  return (
    <div
      className="relative select-none"
      style={{ width, height }}
      data-avatar-id={avatar.id}
      data-avatar-mode="webgl-3d"
      data-avatar-ready={modelReady ? "true" : "false"}
      data-avatar-state={state}
    >
      {/* Video-Call Rounded Stage Card */}
      <div
        className="relative h-full w-full overflow-hidden rounded-[2rem] border-4 border-white shadow-2xl transition-shadow duration-150"
        style={{
          background:
            BACKDROP_GRADIENTS[avatar.id] ?? BACKDROP_GRADIENTS.teacher_emma,
          boxShadow: isSpeaking
            ? `0 20px 45px -12px ${avatar.accentColor}55, 0 0 0 ${Math.max(
                2,
                Math.round(amplitude * 5)
              )}px ${avatar.accentColor}66`
            : isListening
            ? `0 20px 40px -12px #10B98144, 0 0 ${glowSpread}px #10B98140`
            : "0 20px 45px -15px rgba(15, 23, 42, 0.18)",
        }}
      >
        {/* WebGL 3D Canvas Mount */}
        <div
          ref={mountRef}
          className={`h-full w-full transition-opacity duration-300 ${
            modelReady ? "opacity-100" : "opacity-0"
          }`}
        />

        {/* Instant preview placeholder while GLB streams in */}
        {!modelReady && avatar.imagePath && (
          <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-100/70 backdrop-blur-xs">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={avatar.imagePath}
              alt={avatar.name}
              className="h-full w-full object-cover opacity-85"
            />
            <div className="absolute bottom-4 rounded-full bg-white/90 px-3.5 py-1.5 text-xs font-semibold text-slate-700 shadow-md backdrop-blur">
              Loading 3D {avatar.name}...
            </div>
          </div>
        )}

        {/* Live Video-Call Status Pill (top-left) */}
        <div className="pointer-events-none absolute left-3 top-3 z-20 inline-flex items-center gap-1.5 rounded-full bg-white/88 px-3 py-1 text-[11px] font-bold text-slate-700 shadow-sm backdrop-blur">
          <span className={`h-2 w-2 rounded-full ${statusDotClass}`} />
          <span>{statusText}</span>
        </div>

        {/* Subtle 3D Live badge (top-right) */}
        {isThinking ? (
          <div className="pointer-events-none absolute right-3 top-3 z-20 flex items-center gap-1 rounded-full bg-white/90 px-2.5 py-1.5 shadow-sm backdrop-blur">
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-400 [animation-delay:0ms]" />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-500 [animation-delay:140ms]" />
            <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-amber-400 [animation-delay:280ms]" />
          </div>
        ) : isHappyUI ? (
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
