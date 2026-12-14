# Technical Specification: 3D Talking Head System (Emma & Leo) & 2.5D Companion Upgrade

## 1. Overview & Objectives
- **Project:** AI English Listening & Speaking Tutor Web App (`antigravity-project-app`)
- **Goal:** Upgrade the 2 primary teachers (**Emma** and **Leo**) from static/2D images to expressive, real-time **3D Talking Heads** with ARKit 52 Blendshapes lip-sync, while retaining the existing 2D reference images as visual anchors and keeping the 4 animal companions in enhanced 2.5D motion for Phase 1.
- **Core Constraints:**
  - **Zero recurring API costs:** All rendering, audio analysis, viseme mapping, and animations must run 100% client-side in the browser.
  - **Performance:** Smooth 60fps rendering on mid-range mobile devices, tablets (Samsung Pad), and Windows PCs.
  - **Visual Aesthetic:** High-appeal stylized 3D (Donghua / Pixar-inspired smooth skin shading, glossy expressive eyes, soft 3-point studio lighting) matching the existing 2D portrait aesthetics of Emma and Leo.

---

## 2. Architecture & Tech Stack
- **3D Engine:** `three`, `@react-three/fiber`, `@react-three/drei`
- **3D Avatar Format:** `.glb` with embedded **52 ARKit Blendshapes** (Morph Targets) and standard Oculus/ARKit Visemes.
- **Real-Time Lip-Sync & Audio Analysis:** Client-side Web Audio API (`AudioContext` + `AnalyserNode`) integrated with open-source browser lip-sync library (`wawa-lipsync` or `TalkingHead` Three.js module) to drive visemes directly from TTS audio streams or Web Speech API.
- **Fallback / Asset Pipeline:** If `.glb` models are not yet placed in `/public/models/`, scaffold a clean asset loader with a Ready Player Me (`?morphTargets=ARKit`) integration guide and automatic fallback to the existing 2D portraits so the app never breaks during build.

---

## 3. Character & Asset Specifications

### 3.1. Primary Teachers: Emma & Leo (3D ARKit Talking Heads)
- **Reference Anchor:** Inspect the existing 2D portrait assets for **Emma** and **Leo** in the codebase (`public/` or `src/assets/`) to match their hair color, eye color, skin tone, clothing palette, and friendly teacher persona.
- **Target Model Paths:**
  - `public/models/emma.glb`
  - `public/models/leo.glb`
- **Model Requirements:**
  - Must support `?morphTargets=ARKit` (52 blendshapes: `jawOpen`, `mouthFunnel`, `mouthPucker`, `mouthSmileLeft/Right`, `eyeBlinkLeft/Right`, `browInnerUp`, `cheekSquintLeft/Right`, etc.).
  - Camera framing: Bust / Head-and-shoulders portrait framing (`FOV: 35–40`), centered inside the existing avatar container with transparent background (`alpha: true`) to blend seamlessly with the current UI background.

### 3.2. Animal Companions (4 Characters - Phase 1 Enhanced 2.5D)
- **Scope:** Retain current Pixar 2.5D portraits for the 4 animal characters to preserve fast initial load times and low VRAM usage.
- **Enhancement:** Add an audio-reactive 2.5D animation wrapper (subtle vertical bounce, scale pulse driven by real-time audio amplitude, and periodic CSS/Canvas blink effect) whenever an animal companion speaks.

---

## 4. Visual Styling & Cinematic Shading (Donghua / Stylized 3D Look)
To avoid the default "plastic" look of standard web 3D avatars, programmatically override the loaded `.glb` materials on mount:

1. **Skin Material Upgrade (`MeshPhysicalMaterial`):**
   - Traverse model meshes; identify skin/head materials.
   - Apply `MeshPhysicalMaterial` with `roughness: 0.45`, `metalness: 0.0`, `sheen: 0.35`, `sheenRoughness: 0.6`, and `sheenColor: "#ffb6a3"` (warm subsurface scattering simulation).
2. **Expressive Glossy Eyes:**
   - Identify eye/cornea meshes; set `roughness: 0.05`, `clearcoat: 1.0`, `clearcoatRoughness: 0.05`, and `envMapIntensity: 1.5` to create crisp, lively eye catchlights.
3. **3-Point Studio Lighting Setup:**
   - **Key Light:** Warm directional/spot light (`#fff5eb`, intensity `1.8`) positioned front-top-left (`[2, 3, 4]`).
   - **Fill Light:** Soft cool ambient/hemisphere light (`#dbeafe` sky / `#fce7f3` ground, intensity `0.9`) to soften facial shadows.
   - **Rim Light:** Back-edge directional light (`#ffffff`, intensity `1.2`, position `[-2, 2, -3]`) to separate hair and shoulders from the background.
   - **Environment:** Lightweight `<Environment preset="studio" />` (or local HDRI) with low blur for natural specular reflections.

---

## 5. Animation, Lip-Sync & Emotion State Machine

### 5.1. Real-Time Lip-Sync Engine (`useLipSync` Hook)
- Hook into the active speech output pipeline (existing TTS audio element / `AudioBuffer` / `SpeechSynthesis`).
- Extract real-time frequency bands (low/mid/high formants) and RMS volume at 60fps via `requestAnimationFrame`:
  - Map overall amplitude to `jawOpen` (clamped `0.0` – `0.75` for natural speech without jaw over-extension).
  - Map vowel formants to `mouthFunnel` (O/U sounds), `mouthPucker` (W/OO sounds), and `mouthSmileLeft` / `mouthSmileRight` (E/I sounds).
  - Apply exponential smoothing (`lerp` factor `0.35`) between frames to eliminate jitter.

### 5.2. Micro-Expressions & Idle Life (Procedural Animation)
Even when silent, Emma and Leo must feel alive:
- **Natural Blinking:** Randomized double/single eye blinks (`eyeBlinkLeft` & `eyeBlinkRight` -> `1.0` over `120ms`, back to `0.0`) every `2.5s – 5.5s`.
- **Subtle Breathing & Head Sway:** Gentle sinusoidal neck/head rotation (`±2°` pitch/yaw) and chest breathing cycle (`0.25 Hz`).
- **Eye Gaze / Micro-Saccades:** Subtle eye movement looking toward the user/camera with natural micro-adjustments.

### 5.3. Contextual Emotion Triggers
Parse optional emotion tags from AI tutor responses (e.g., `[happy]`, `[encouraging]`, `[thinking]`, `[surprised]`) and strip tags before TTS playback:
- `default / friendly`: Slight warm smile (`mouthSmileLeft/Right: 0.25`, `cheekSquintLeft/Right: 0.15`).
- `happy / encouraging`: Bright smile (`mouthSmileLeft/Right: 0.65`, `cheekSquintLeft/Right: 0.45`, `browOuterUp: 0.2`).
- `thinking`: Slight head tilt (`roll: 5°`), `browInnerUp: 0.35`, `eyeLookUpLeft: 0.3`.
- `surprised`: `browInnerUp: 0.6`, `browOuterUp: 0.5`, `eyeWideLeft/Right: 0.4`.

---

## 6. Implementation Tasks for AI Coding Agent (Antigravity)

1. **Inspect Existing Codebase:**
   - Locate existing avatar rendering components, TTS/voice playback logic, and the current 2D portrait files for Emma and Leo.
2. **Install Dependencies:**
   - Install `three`, `@types/three`, `@react-three/fiber`, `@react-three/drei`, and `wawa-lipsync` (or implement native Web Audio formant-to-ARKit mapper if lighter).
3. **Create 3D Avatar Component (`src/components/TeacherAvatar3D.tsx`):**
   - Load `emma.glb` or `leo.glb` using `useGLTF` with Draco compression support.
   - Apply the Donghua/Pixar skin and eye material overrides + 3-point studio lighting.
   - Implement the procedural idle loop (blinking, breathing, head sway) and emotion state interpolation.
   - Connect real-time audio stream to the ARKit blendshape morph targets.
4. **Create Asset Generation / Fallback Utility (`src/utils/avatarSetup.ts`):**
   - If `emma.glb` or `leo.glb` is missing in `public/models/`, gracefully fall back to rendering the existing 2D portrait image with an interactive UI badge/tooltip guiding the user on dropping the `.glb` files in place.
5. **Enhance 4 Animal Companions (`src/components/AnimalAvatar2D.tsx`):**
   - Wrap the 4 animal portraits in an audio-reactive motion container synced to speech volume.
6. **Verify & Optimize:**
   - Ensure WebGL context cleanup on component unmount (prevent memory leaks when switching characters).
   - Verify bundle size and Vercel build compatibility (`npm run build`).