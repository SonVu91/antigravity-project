"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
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
import { LivePortrait25DStage } from "./LivePortrait25DStage";

interface TalkingHead3DStageProps {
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
  hasOculusVisemes: boolean;
}

interface RigBones {
  head: THREE.Object3D | null;
  headRest: THREE.Euler;
  neck: THREE.Object3D | null;
  neckRest: THREE.Euler;
  spine: THREE.Object3D | null;
  spineRest: THREE.Euler;
  leftEye: THREE.Object3D | null;
  leftEyeRest: THREE.Euler;
  rightEye: THREE.Object3D | null;
  rightEyeRest: THREE.Euler;
  rootBaseY: number;
}

const ARKIT_MOUTH_OVERLAP_KEYS = new Set([
  "jawOpen",
  "mouthOpen",
  "mouthFunnel",
  "mouthPucker",
  "mouthClose",
  "mouthPressLeft",
  "mouthPressRight",
  "mouthRollLower",
  "mouthRollUpper",
  "mouthStretchLeft",
  "mouthStretchRight",
  "mouthUpperUpLeft",
  "mouthUpperUpRight",
  "mouthLowerDownLeft",
  "mouthLowerDownRight",
  "mouthShrugUpper",
]);

function findBone(
  root: THREE.Object3D,
  patterns: RegExp[]
): THREE.Object3D | null {
  let found: THREE.Object3D | null = null;
  for (const rx of patterns) {
    root.traverse((obj) => {
      if (found) return;
      if (obj.name && rx.test(obj.name)) {
        found = obj;
      }
    });
    if (found) return found;
  }
  return null;
}

function relaxArmsIfTPose(root: THREE.Object3D): void {
  const leftArm = findBone(root, [
    /(^|:|_|\.)LeftArm$/i,
    /LeftUpperArm/i,
    /mixamorigLeftArm/i,
  ]);
  const rightArm = findBone(root, [
    /(^|:|_|\.)RightArm$/i,
    /RightUpperArm/i,
    /mixamorigRightArm/i,
  ]);
  const leftFore = findBone(root, [/(^|:|_|\.)LeftForeArm$/i, /LeftLowerArm/i]);
  const rightFore = findBone(root, [/(^|:|_|\.)RightForeArm$/i, /RightLowerArm/i]);

  if (leftArm && leftFore) {
    const pA = new THREE.Vector3();
    const pB = new THREE.Vector3();
    leftArm.getWorldPosition(pA);
    leftFore.getWorldPosition(pB);
    const dir = pB.sub(pA).normalize();
    // If arm is sticking out nearly horizontally (T-pose), lower it naturally
    if (Math.abs(dir.x) > 0.72 && dir.y > -0.4) {
      leftArm.rotation.z -= 1.05;
      leftArm.rotation.x += 0.08;
    }
  }
  if (rightArm && rightFore) {
    const pA = new THREE.Vector3();
    const pB = new THREE.Vector3();
    rightArm.getWorldPosition(pA);
    rightFore.getWorldPosition(pB);
    const dir = pB.sub(pA).normalize();
    if (Math.abs(dir.x) > 0.72 && dir.y > -0.4) {
      rightArm.rotation.z += 1.05;
      rightArm.rotation.x += 0.08;
    }
  }
}

function frameCameraToHeadAndShoulders(
  model: THREE.Object3D,
  camera: THREE.PerspectiveCamera,
  bones: RigBones
): void {
  model.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(model);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  // Determine head/eye focal point in world space
  let focusY = box.max.y - size.y * 0.14;
  let focusX = center.x;
  let focusZ = center.z;

  if (bones.leftEye && bones.rightEye) {
    const le = new THREE.Vector3();
    const re = new THREE.Vector3();
    bones.leftEye.getWorldPosition(le);
    bones.rightEye.getWorldPosition(re);
    focusX = (le.x + re.x) * 0.5;
    focusY = (le.y + re.y) * 0.5 - size.y * 0.025;
    focusZ = (le.z + re.z) * 0.5;
  } else if (bones.head) {
    const hp = new THREE.Vector3();
    bones.head.getWorldPosition(hp);
    focusX = hp.x;
    focusY = hp.y + size.y * 0.015;
    focusZ = hp.z;
  }

  // Portrait framing: head + shoulders neatly centered with comfortable headroom like HeyGen/FaceTime
  const refHeight = Math.max(0.4, size.y);
  const camDist = refHeight * 0.48;
  camera.position.set(focusX, focusY + refHeight * 0.022, focusZ + camDist);
  camera.lookAt(focusX, focusY - refHeight * 0.006, focusZ);
  camera.near = Math.max(0.05, camDist * 0.1);
  camera.far = camDist * 20;
  camera.updateProjectionMatrix();
}

/**
 * Applies photorealistic studio PBR material shading for Avaturn / ARKit .glb avatars:
 * - Skin meshes -> MeshPhysicalMaterial with warm subsurface sheen (#ffb8a0) & micro-specularity
 * - Eye/cornea meshes -> glossy clearcoat 1.0 with crisp studio catchlights
 * - Hair/brow/lash meshes -> soft anisotropic-like sheen + clean alpha rendering
 * - Teeth/mouth interior -> subtle wet specular highlight
 */
function applyCinematicMaterials(
  root: THREE.Object3D,
  maxAnisotropy = 4
): void {
  const targetAnisotropy = Math.min(8, Math.max(1, maxAnisotropy));

  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (!mesh.isMesh || !mesh.material) return;

    const meshName = (mesh.name || "").toLowerCase();
    const upgradeOne = (mat: THREE.Material): THREE.Material => {
      const matName = (mat.name || "").toLowerCase();
      const std = mat as THREE.MeshStandardMaterial;

      if (std.isMeshStandardMaterial) {
        if (std.map) std.map.anisotropy = targetAnisotropy;
        if (std.normalMap) std.normalMap.anisotropy = targetAnisotropy;
        if (std.roughnessMap) std.roughnessMap.anisotropy = targetAnisotropy;
      }

      const isHairOrLash =
        /hair|brow|eyebrow|lash|eyelash|beard|mustache/i.test(meshName) ||
        /hair|brow|eyebrow|lash|eyelash|beard|mustache/i.test(matName);
      const isEye =
        !isHairOrLash &&
        (/eye|cornea|iris|sclera|eyeleft|eyeright/i.test(meshName) ||
          /eye|cornea|iris|sclera/i.test(matName));
      const isTeethOrMouth =
        /teeth|tooth|tongue|gums|mouth_interior/i.test(meshName) ||
        /teeth|tooth|tongue|gums/i.test(matName);
      const isGarmentOrProp =
        /cloth|shirt|top|outfit|jacket|blazer|sweater|glasses|shoe|pant|bottom/i.test(
          meshName
        ) ||
        /cloth|shirt|top|outfit|jacket|blazer|sweater|glasses/i.test(matName);
      const isSkin =
        !isEye &&
        !isHairOrLash &&
        !isTeethOrMouth &&
        !isGarmentOrProp &&
        (/head|skin|face|body|neck|wolf3d_head|avatarhead|avaturn/i.test(
          meshName
        ) ||
          /skin|head|face|body/i.test(matName));

      if (isEye && std.isMeshStandardMaterial) {
        const glossy = new THREE.MeshPhysicalMaterial({
          name: std.name,
          color: std.color.clone(),
          map: std.map,
          normalMap: std.normalMap,
          roughness: 0.04,
          metalness: 0.0,
          ior: 1.38,
          clearcoat: 1.0,
          clearcoatRoughness: 0.04,
          envMapIntensity: 1.65,
          transparent: std.transparent,
          opacity: std.opacity,
        });
        std.dispose();
        return glossy;
      }

      if (isTeethOrMouth && std.isMeshStandardMaterial) {
        const teeth = new THREE.MeshPhysicalMaterial({
          name: std.name,
          color: std.color.clone(),
          map: std.map,
          normalMap: std.normalMap,
          roughnessMap: std.roughnessMap,
          roughness: 0.24,
          metalness: 0.0,
          clearcoat: 0.35,
          clearcoatRoughness: 0.22,
          envMapIntensity: 1.0,
        });
        std.dispose();
        return teeth;
      }

      if (isHairOrLash && std.isMeshStandardMaterial) {
        const isLash = /lash|eyelash/i.test(meshName) || /lash|eyelash/i.test(matName);
        const hair = new THREE.MeshPhysicalMaterial({
          name: std.name,
          color: std.color.clone(),
          map: std.map,
          normalMap: std.normalMap,
          normalScale: std.normalScale?.clone(),
          roughnessMap: std.roughnessMap,
          aoMap: std.aoMap,
          alphaMap: std.alphaMap,
          roughness: isLash ? 0.62 : 0.52,
          metalness: 0.0,
          sheen: isLash ? 0.05 : 0.28,
          sheenRoughness: 0.45,
          sheenColor: new THREE.Color("#f5e6d8"),
          envMapIntensity: 0.85,
          side: THREE.DoubleSide,
          transparent: std.transparent || Boolean(std.alphaMap),
          alphaTest: std.transparent || std.alphaMap ? Math.max(std.alphaTest || 0, 0.12) : std.alphaTest,
          depthWrite: !(isLash && std.transparent),
        });
        std.dispose();
        return hair;
      }

      if (isSkin && std.isMeshStandardMaterial) {
        const skin = new THREE.MeshPhysicalMaterial({
          name: std.name,
          color: std.color.clone(),
          map: std.map,
          normalMap: std.normalMap,
          normalScale: std.normalScale?.clone(),
          roughnessMap: std.roughnessMap,
          aoMap: std.aoMap,
          roughness: 0.44,
          metalness: 0.0,
          ior: 1.4,
          sheen: 0.34,
          sheenRoughness: 0.58,
          sheenColor: new THREE.Color("#ffb8a0"),
          clearcoat: 0.06,
          clearcoatRoughness: 0.45,
          envMapIntensity: 0.92,
        });
        std.dispose();
        return skin;
      }

      return mat;
    };

    if (Array.isArray(mesh.material)) {
      mesh.material = mesh.material.map(upgradeOne);
    } else {
      mesh.material = upgradeOne(mesh.material);
    }
  });
}

function disposeThreeObject(obj: THREE.Object3D): void {
  obj.traverse((child) => {
    const mesh = child as THREE.Mesh;
    if (mesh.geometry) {
      mesh.geometry.dispose();
    }
    if (mesh.material) {
      const mats = Array.isArray(mesh.material)
        ? mesh.material
        : [mesh.material];
      for (const mat of mats) {
        const std = mat as THREE.MeshStandardMaterial;
        std.map?.dispose();
        std.normalMap?.dispose();
        std.roughnessMap?.dispose();
        std.metalnessMap?.dispose();
        std.aoMap?.dispose();
        std.alphaMap?.dispose();
        std.emissiveMap?.dispose();
        mat.dispose();
      }
    }
  });
}

export function TalkingHead3DStage({
  avatar,
  state,
  audioMetrics,
  getAudioMetrics,
  micLevel,
  latestAssistantText,
  width = 292,
  height = 322,
}: TalkingHead3DStageProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "fallback">(
    avatar.modelPath ? "loading" : "fallback"
  );
  const [activeEmotionUI, setActiveEmotionUI] = useState<AvatarEmotion>("friendly");

  const stateRef = useRef<LiveConnectionState>(state);
  const audioRef = useRef<AudioVisemeMetrics>(audioMetrics);
  const getAudioRef = useRef<(() => AudioVisemeMetrics) | undefined>(getAudioMetrics);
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

  // Detect contextual 4-emotion state from AI transcript (friendly / happy / thinking / surprised)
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

  // Three.js WebGL lifecycle
  useEffect(() => {
    const modelUrl = avatar.modelPath;
    const container = mountRef.current;
    if (!modelUrl || !container) {
      setStatus("fallback");
      return;
    }

    setStatus("loading");
    let disposed = false;
    let rafId: number | null = null;
    let renderer: THREE.WebGLRenderer | null = null;
    let pmremGenerator: THREE.PMREMGenerator | null = null;
    let envRT: THREE.WebGLRenderTarget | null = null;
    let loadedModel: THREE.Object3D | null = null;

    try {
      const isCompactDevice =
        typeof window !== "undefined" &&
        (window.innerWidth <= 1024 || /Android|iPhone|iPad/i.test(navigator.userAgent));
      const maxDpr = isCompactDevice ? 1.5 : 2;

      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxDpr));
      renderer.setSize(width, height, false);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.06;
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      renderer.domElement.style.display = "block";

      container.innerHTML = "";
      container.appendChild(renderer.domElement);

      const handleContextLost = (ev: Event) => {
        ev.preventDefault();
        if (!disposed) setStatus("fallback");
      };
      renderer.domElement.addEventListener("webglcontextlost", handleContextLost);

      const scene = new THREE.Scene();

      // Subtle soft studio environment for realistic skin shading & eye catchlights
      pmremGenerator = new THREE.PMREMGenerator(renderer);
      const roomEnv = new RoomEnvironment();
      envRT = pmremGenerator.fromScene(roomEnv, 0.04);
      scene.environment = envRT.texture;
      if ("environmentIntensity" in scene) {
        (scene as THREE.Scene & { environmentIntensity: number }).environmentIntensity = 0.55;
      }
      roomEnv.dispose();

      // 3-Point Photorealistic Studio Portrait Lighting
      const hemi = new THREE.HemisphereLight(0xe0f2fe, 0xfde6d8, 0.82);
      scene.add(hemi);

      const keyLight = new THREE.DirectionalLight(0xfff6ee, 1.85);
      keyLight.position.set(2.1, 2.8, 3.8);
      scene.add(keyLight);

      const fillLight = new THREE.DirectionalLight(0xdbeafe, 0.55);
      fillLight.position.set(-2.4, 1.4, 2.6);
      scene.add(fillLight);

      const rimLight = new THREE.DirectionalLight(0xffffff, 1.18);
      rimLight.position.set(-1.8, 2.4, -3.0);
      scene.add(rimLight);

      // Portrait 26-degree lens avoids wide-angle facial distortion
      const camera = new THREE.PerspectiveCamera(26, width / height, 0.05, 25);
      camera.position.set(0, 1.55, 0.72);
      camera.lookAt(0, 1.5, 0);

      const morphMeshes: MorphMeshEntry[] = [];
      let rigBones: RigBones | null = null;

      const loader = new GLTFLoader();
      loader.setMeshoptDecoder(MeshoptDecoder);
      const maxAnisotropy = renderer.capabilities.getMaxAnisotropy();
      loader.load(
        modelUrl,
        (gltf) => {
          if (disposed) {
            disposeThreeObject(gltf.scene);
            return;
          }

          loadedModel = gltf.scene;
          applyCinematicMaterials(loadedModel, maxAnisotropy);
          scene.add(loadedModel);

          // Collect all morph-target meshes
          loadedModel.traverse((obj) => {
            const mesh = obj as THREE.Mesh;
            if (mesh.isMesh && mesh.morphTargetDictionary && mesh.morphTargetInfluences) {
              const dict = mesh.morphTargetDictionary;
              const hasOculusVisemes =
                "viseme_aa" in dict || "viseme_O" in dict || "viseme_E" in dict;
              morphMeshes.push({
                mesh,
                dict,
                influences: mesh.morphTargetInfluences,
                hasOculusVisemes,
              });
            }
          });

          // Relax T-pose shoulders if needed before framing
          loadedModel.updateMatrixWorld(true);
          relaxArmsIfTPose(loadedModel);
          loadedModel.updateMatrixWorld(true);

          const head = findBone(loadedModel, [/(^|:|_|\.)Head$/i, /Head/i]);
          const neck = findBone(loadedModel, [/(^|:|_|\.)Neck2?$/i, /Neck/i]);
          const spine = findBone(loadedModel, [/(^|:|_|\.)Spine2$/i, /Spine1$/i, /Spine/i]);
          const leftEye = findBone(loadedModel, [/(^|:|_|\.)LeftEye$/i, /Eye_L/i]);
          const rightEye = findBone(loadedModel, [/(^|:|_|\.)RightEye$/i, /Eye_R/i]);

          rigBones = {
            head,
            headRest: head ? head.rotation.clone() : new THREE.Euler(),
            neck,
            neckRest: neck ? neck.rotation.clone() : new THREE.Euler(),
            spine,
            spineRest: spine ? spine.rotation.clone() : new THREE.Euler(),
            leftEye,
            leftEyeRest: leftEye ? leftEye.rotation.clone() : new THREE.Euler(),
            rightEye,
            rightEyeRest: rightEye ? rightEye.rotation.clone() : new THREE.Euler(),
            rootBaseY: loadedModel.position.y,
          };

          frameCameraToHeadAndShoulders(loadedModel, camera, rigBones);

          // Render initial frame cleanly before crossfading in
          renderer?.render(scene, camera);
          setStatus("ready");

          // 60fps direct WebGL loop (zero React re-renders per frame)
          let prevMs = performance.now();
          let smoothPitch = 0;
          let smoothYaw = 0;
          let smoothRoll = 0;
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

            // Smooth exponential damping factors
            const fastAlpha = 1 - Math.exp(-dt * 26); // Crisp lip-sync & blinks
            const softAlpha = 1 - Math.exp(-dt * 9); // Natural head/gaze/brows

            // Apply 15 Oculus Visemes + 52 ARKit Blendshapes without double-opening the jaw
            for (let m = 0; m < morphMeshes.length; m++) {
              const entry = morphMeshes[m];
              const { dict, influences, hasOculusVisemes } = entry;

              for (const key in dict) {
                const idx = dict[key];
                let target = face.blendshapes[key] ?? 0;

                // Prevent double-opening jaw on models that contain both Oculus visemes and ARKit mouth morphs
                if (hasOculusVisemes && ARKIT_MOUTH_OVERLAP_KEYS.has(key)) {
                  if (key === "jawOpen" || key === "mouthOpen") {
                    target *= 0.22; // Subtle chin follow-through only
                  } else if (key === "mouthPucker" || key === "mouthFunnel") {
                    target *= 0.2;
                  } else {
                    target = 0;
                  }
                }

                const isFast =
                  key.startsWith("viseme_") ||
                  key.startsWith("eyeBlink") ||
                  key === "jawOpen";
                const alpha = isFast ? fastAlpha : softAlpha;
                influences[idx] += (target - influences[idx]) * alpha;
              }
            }

            // Apply smooth skeletal head, neck, eye & breathing pose relative to rest pose
            if (rigBones && loadedModel) {
              smoothPitch += (face.pose.headPitch - smoothPitch) * softAlpha;
              smoothYaw += (face.pose.headYaw - smoothYaw) * softAlpha;
              smoothRoll += (face.pose.headRoll - smoothRoll) * softAlpha;
              smoothGazeX += (face.eyeGazeX - smoothGazeX) * softAlpha;
              smoothGazeY += (face.eyeGazeY - smoothGazeY) * softAlpha;

              if (rigBones.head) {
                rigBones.head.rotation.set(
                  rigBones.headRest.x + smoothPitch,
                  rigBones.headRest.y + smoothYaw,
                  rigBones.headRest.z + smoothRoll
                );
              }
              if (rigBones.neck) {
                rigBones.neck.rotation.set(
                  rigBones.neckRest.x + smoothPitch * 0.38,
                  rigBones.neckRest.y + smoothYaw * 0.32,
                  rigBones.neckRest.z + smoothRoll * 0.25
                );
              }
              if (rigBones.spine) {
                rigBones.spine.rotation.x =
                  rigBones.spineRest.x + face.pose.spinePitch;
              }
              // Subtle eye-bone tracking for models with eye rigs (complements eyeLook* morphs)
              if (rigBones.leftEye) {
                rigBones.leftEye.rotation.set(
                  rigBones.leftEyeRest.x - smoothGazeY * 0.16,
                  rigBones.leftEyeRest.y + smoothGazeX * 0.22,
                  rigBones.leftEyeRest.z
                );
              }
              if (rigBones.rightEye) {
                rigBones.rightEye.rotation.set(
                  rigBones.rightEyeRest.x - smoothGazeY * 0.16,
                  rigBones.rightEyeRest.y + smoothGazeX * 0.22,
                  rigBones.rightEyeRest.z
                );
              }
              loadedModel.position.y = rigBones.rootBaseY + face.pose.breathY;
            }

            renderer.render(scene, camera);
            rafId = requestAnimationFrame(animate);
          };

          rafId = requestAnimationFrame(animate);
        },
        undefined,
        () => {
          if (!disposed) setStatus("fallback");
        }
      );

      return () => {
        disposed = true;
        if (rafId !== null) cancelAnimationFrame(rafId);
        renderer?.domElement.removeEventListener(
          "webglcontextlost",
          handleContextLost
        );
        if (loadedModel) disposeThreeObject(loadedModel);
        envRT?.dispose();
        pmremGenerator?.dispose();
        renderer?.dispose();
        container.innerHTML = "";
      };
    } catch {
      setStatus("fallback");
      return () => {
        disposed = true;
      };
    }
  }, [avatar.modelPath, height, width]);

  // Automatic fallback to 2.5D portrait if WebGL or model loading fails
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
    ? "ring-4 ring-indigo-400/70 shadow-indigo-500/25"
    : isListening
    ? "ring-4 ring-emerald-400/65 shadow-emerald-500/20"
    : isThinking
    ? "ring-4 ring-amber-300/60 shadow-amber-400/20"
    : "ring-2 ring-white/80 shadow-slate-900/15";

  return (
    <div
      className="relative flex flex-col items-center select-none"
      style={{ width }}
    >
      {/* Video Call Head & Shoulders Stage */}
      <div
        className={`relative overflow-hidden rounded-[2rem] shadow-2xl transition-all duration-300 ${ringClass}`}
        style={{
          width,
          height,
          background:
            "radial-gradient(circle at 50% 24%, #eef2ff 0%, #dbeafe 42%, #cbd5e1 100%)",
        }}
      >
        {/* Soft Studio Bokeh Backdrop */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "radial-gradient(circle at 22% 18%, rgba(255,255,255,0.85) 0%, transparent 45%), radial-gradient(circle at 82% 28%, rgba(165,180,252,0.45) 0%, transparent 48%), radial-gradient(circle at 50% 95%, rgba(30,41,59,0.28) 0%, transparent 55%)",
          }}
        />

        {/* Instant 2.5D Portrait visible while 3D GLB loads (zero blank screen) */}
        {status === "loading" && (
          <div className="absolute inset-0 z-10 flex items-center justify-center">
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
          </div>
        )}

        {/* Three.js WebGL Canvas */}
        <div
          ref={mountRef}
          className={`relative z-20 h-full w-full transition-opacity duration-500 ${
            status === "ready" ? "opacity-100" : "opacity-0"
          }`}
        />

        {/* Subtle Video-Call Status Badge */}
        <div className="pointer-events-none absolute top-3 left-3 z-30 flex items-center gap-1.5 rounded-full bg-slate-900/55 px-2.5 py-1 text-[11px] font-semibold text-white backdrop-blur-md">
          <span
            className={`h-2 w-2 rounded-full ${
              isSpeaking
                ? "animate-pulse bg-indigo-400"
                : isListening
                ? "animate-pulse bg-emerald-400"
                : isThinking
                ? "animate-pulse bg-amber-300"
                : "bg-sky-300"
            }`}
          />
          <span>
            {status === "loading"
              ? "Loading 3D…"
              : isSpeaking
              ? "Speaking"
              : isListening
              ? "Listening"
              : isThinking
              ? "Thinking"
              : "Live 3D"}
          </span>
        </div>

        {/* Contextual Emotion Pill (positioned below status pill so top-right stays free for HD/3D toggle) */}
        {activeEmotionUI !== "friendly" && status === "ready" && (
          <div className="pointer-events-none absolute top-11 left-3 z-30 rounded-full bg-white/90 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700 shadow-sm backdrop-blur">
            {activeEmotionUI === "happy"
              ? "✨ Great!"
              : activeEmotionUI === "surprised"
              ? "😮 Wow!"
              : "🤔 Thinking"}
          </div>
        )}

        {/* Bottom Gradient Nameplate (FaceTime / HeyGen style) */}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-30 flex items-end justify-between bg-gradient-to-t from-slate-950/65 via-slate-950/20 to-transparent px-4 pt-8 pb-3 text-white">
          <div>
            <p className="text-sm leading-tight font-bold tracking-tight">
              {avatar.name}
            </p>
            <p className="text-[11px] font-medium text-white/80">
              {avatar.displayRole}
            </p>
          </div>
          {isSpeaking && (
            <div className="flex items-end gap-0.5" aria-hidden="true">
              {[0.55, 0.95, 0.7, 1.0, 0.6].map((h, i) => (
                <span
                  key={i}
                  className="w-1 rounded-full bg-indigo-300 transition-all duration-75"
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
