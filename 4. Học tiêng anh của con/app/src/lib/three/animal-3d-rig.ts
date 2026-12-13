import * as THREE from "three";
import type { AnimalAvatarId } from "../types";
import type { FaceDriverOutput } from "./arkit-face-driver";

export interface Animal3DRig {
  root: THREE.Group;
  applyFaceState: (state: FaceDriverOutput, deltaSec: number) => void;
  dispose: () => void;
}

interface Palette {
  fur: number;
  furLight: number;
  muzzle: number;
  innerEar: number;
  nose: number;
  iris: number;
  accessory: number;
  accessoryAccent: number;
  cheek: number;
}

const PALETTES: Record<AnimalAvatarId, Palette> = {
  puppy: {
    fur: 0xe8b06c,
    furLight: 0xf6d39d,
    muzzle: 0xf7dfc0,
    innerEar: 0xd18a4c,
    nose: 0x26201e,
    iris: 0x7c4319,
    accessory: 0xd93838,
    accessoryAccent: 0xb92222,
    cheek: 0xf78c8c,
  },
  kitty: {
    fur: 0xf3eadf,
    furLight: 0xfcf8f2,
    muzzle: 0xfffaf4,
    innerEar: 0xf5b3b8,
    nose: 0xe68496,
    iris: 0x2a8e8a,
    accessory: 0xf28db2,
    accessoryAccent: 0xd96692,
    cheek: 0xf79eb1,
  },
  bear: {
    fur: 0xb67b4b,
    furLight: 0xd4a072,
    muzzle: 0xe8cda9,
    innerEar: 0x915b32,
    nose: 0x3b271c,
    iris: 0x5c3114,
    accessory: 0xe7dcc8,
    accessoryAccent: 0xa6632c,
    cheek: 0xe88a7d,
  },
  dino: {
    fur: 0x78c499,
    furLight: 0xbce3bd,
    muzzle: 0x8ad1a8,
    innerEar: 0x52a8a4,
    nose: 0x3b7a5e,
    iris: 0x4c5928,
    accessory: 0x4b8fd1,
    accessoryAccent: 0x8f5b3a,
    cheek: 0xf2969c,
  },
};

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * Math.min(1, Math.max(0, t));
}

/**
 * Builds a studio-lit, articulated 3D Pixar-inspired animal character with:
 * - 60fps continuous jaw/mouth/tongue lip-sync
 * - 3D blinking eyelids & Duchenne happy squint
 * - Tracking 3D pupils & expressive 3D eyebrows
 * - Perking/wiggling 3D ears & organic head/body breathing
 */
export function buildAnimal3DRig(id: AnimalAvatarId): Animal3DRig {
  const pal = PALETTES[id];
  const root = new THREE.Group();
  const bodyGroup = new THREE.Group();
  const headPivot = new THREE.Group();
  headPivot.position.set(0, 0.25, 0);
  bodyGroup.add(headPivot);
  root.add(bodyGroup);

  const furMat = new THREE.MeshStandardMaterial({
    color: pal.fur,
    roughness: 0.72,
    metalness: 0.02,
  });
  const furLightMat = new THREE.MeshStandardMaterial({
    color: pal.furLight,
    roughness: 0.75,
    metalness: 0.02,
  });
  const muzzleMat = new THREE.MeshStandardMaterial({
    color: pal.muzzle,
    roughness: 0.68,
    metalness: 0.02,
  });
  const innerEarMat = new THREE.MeshStandardMaterial({
    color: pal.innerEar,
    roughness: 0.65,
  });
  const noseMat = new THREE.MeshPhysicalMaterial({
    color: pal.nose,
    roughness: 0.25,
    clearcoat: 0.65,
  });
  const scleraMat = new THREE.MeshPhysicalMaterial({
    color: 0xffffff,
    roughness: 0.14,
    clearcoat: 0.85,
  });
  const irisMat = new THREE.MeshPhysicalMaterial({
    color: pal.iris,
    roughness: 0.12,
    clearcoat: 0.9,
  });
  const pupilMat = new THREE.MeshStandardMaterial({
    color: 0x111116,
    roughness: 0.1,
  });
  const catchlightMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
  const mouthInsideMat = new THREE.MeshStandardMaterial({
    color: 0x4d1722,
    roughness: 0.85,
  });
  const tongueMat = new THREE.MeshStandardMaterial({
    color: 0xf27d8d,
    roughness: 0.55,
  });
  const cheekMat = new THREE.MeshStandardMaterial({
    color: pal.cheek,
    roughness: 0.8,
    transparent: true,
    opacity: 0.22,
  });
  const accMat = new THREE.MeshStandardMaterial({
    color: pal.accessory,
    roughness: 0.62,
  });
  const accAccentMat = new THREE.MeshStandardMaterial({
    color: pal.accessoryAccent,
    roughness: 0.58,
  });
  const browMat = new THREE.MeshStandardMaterial({
    color: id === "kitty" ? 0xd9c7b2 : id === "dino" ? 0x448063 : 0x6b4426,
    roughness: 0.75,
  });

  // --- Torso / Shoulders ---
  const torso = new THREE.Mesh(new THREE.SphereGeometry(0.68, 32, 24), furMat);
  torso.scale.set(1.06, 0.92, 0.82);
  torso.position.set(0, -0.78, -0.05);
  bodyGroup.add(torso);

  const belly = new THREE.Mesh(new THREE.SphereGeometry(0.48, 24, 20), furLightMat);
  belly.scale.set(0.95, 0.95, 0.55);
  belly.position.set(0, -0.82, 0.28);
  bodyGroup.add(belly);

  // --- Signature Neck Accessory ---
  if (id === "puppy" || id === "dino") {
    const bandana = new THREE.Mesh(
      new THREE.TorusGeometry(0.5, 0.11, 16, 36),
      accMat
    );
    bandana.rotation.x = Math.PI * 0.52;
    bandana.position.set(0, -0.34, 0.04);
    bodyGroup.add(bandana);

    const bandanaFront = new THREE.Mesh(
      new THREE.ConeGeometry(0.42, 0.48, 4),
      accMat
    );
    bandanaFront.rotation.x = Math.PI;
    bandanaFront.rotation.y = Math.PI * 0.25;
    bandanaFront.scale.set(1.15, 0.95, 0.42);
    bandanaFront.position.set(0, -0.58, 0.42);
    bodyGroup.add(bandanaFront);

    if (id === "dino") {
      // Cute brown backpack straps
      for (const side of [-1, 1]) {
        const strap = new THREE.Mesh(
          new THREE.TorusGeometry(0.32, 0.055, 10, 24, Math.PI * 0.95),
          accAccentMat
        );
        strap.position.set(side * 0.42, -0.68, 0.04);
        strap.rotation.y = side * 0.35;
        bodyGroup.add(strap);
      }
    }
  } else if (id === "bear") {
    const collar = new THREE.Mesh(
      new THREE.TorusGeometry(0.52, 0.12, 16, 36),
      accMat
    );
    collar.rotation.x = Math.PI * 0.5;
    collar.position.set(0, -0.35, 0.03);
    bodyGroup.add(collar);

    const bowCenter = new THREE.Mesh(
      new THREE.SphereGeometry(0.09, 16, 12),
      accAccentMat
    );
    bowCenter.position.set(0, -0.42, 0.52);
    bodyGroup.add(bowCenter);

    for (const side of [-1, 1]) {
      const wing = new THREE.Mesh(
        new THREE.ConeGeometry(0.14, 0.24, 16),
        accAccentMat
      );
      wing.rotation.z = side * Math.PI * 0.5;
      wing.scale.set(1, 1, 0.55);
      wing.position.set(side * 0.13, -0.42, 0.51);
      bodyGroup.add(wing);
    }
  }

  // --- Head ---
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.76, 36, 32), furMat);
  head.scale.set(
    id === "kitty" ? 1.08 : id === "dino" ? 0.96 : 1.02,
    id === "dino" ? 1.05 : 0.96,
    0.96
  );
  headPivot.add(head);

  // Cute dino dorsal crest spikes
  if (id === "dino") {
    const spikeConfigs = [
      { y: 0.78, z: -0.05, s: 0.22 },
      { y: 0.65, z: -0.35, s: 0.19 },
      { y: 0.42, z: -0.58, s: 0.16 },
    ];
    for (const sp of spikeConfigs) {
      const spike = new THREE.Mesh(
        new THREE.ConeGeometry(sp.s * 0.72, sp.s * 1.45, 16),
        innerEarMat
      );
      spike.position.set(0, sp.y, sp.z);
      spike.rotation.x = -0.35 - (0.78 - sp.y) * 0.9;
      headPivot.add(spike);
    }
  }

  // --- Articulated 3D Ears ---
  const leftEarPivot = new THREE.Group();
  const rightEarPivot = new THREE.Group();
  headPivot.add(leftEarPivot, rightEarPivot);

  if (id === "puppy") {
    leftEarPivot.position.set(-0.66, 0.28, -0.02);
    rightEarPivot.position.set(0.66, 0.28, -0.02);
    for (const [pivot, side] of [
      [leftEarPivot, -1],
      [rightEarPivot, 1],
    ] as const) {
      const ear = new THREE.Mesh(new THREE.SphereGeometry(0.28, 20, 18), innerEarMat);
      ear.scale.set(0.62, 1.45, 0.48);
      ear.position.set(side * 0.12, -0.28, 0.04);
      ear.rotation.z = side * 0.22;
      pivot.add(ear);
    }
  } else if (id === "kitty") {
    leftEarPivot.position.set(-0.48, 0.56, -0.02);
    rightEarPivot.position.set(0.48, 0.56, -0.02);
    for (const [pivot, side] of [
      [leftEarPivot, -1],
      [rightEarPivot, 1],
    ] as const) {
      const ear = new THREE.Mesh(new THREE.ConeGeometry(0.27, 0.52, 20), furMat);
      ear.scale.set(1, 1, 0.6);
      ear.position.set(side * 0.04, 0.18, 0);
      ear.rotation.z = -side * 0.28;
      pivot.add(ear);

      const inner = new THREE.Mesh(new THREE.ConeGeometry(0.17, 0.34, 16), innerEarMat);
      inner.scale.set(1, 1, 0.45);
      inner.position.set(side * 0.04, 0.16, 0.08);
      inner.rotation.z = -side * 0.28;
      pivot.add(inner);
    }
    // Pink bow on Mimi's right ear
    const bowGroup = new THREE.Group();
    bowGroup.position.set(0.02, 0.12, 0.14);
    bowGroup.rotation.z = -0.42;
    const bowKnot = new THREE.Mesh(new THREE.SphereGeometry(0.07, 14, 12), accAccentMat);
    bowGroup.add(bowKnot);
    for (const s of [-1, 1]) {
      const loop = new THREE.Mesh(new THREE.SphereGeometry(0.12, 14, 12), accMat);
      loop.scale.set(1.25, 0.78, 0.5);
      loop.position.set(s * 0.12, 0, 0);
      bowGroup.add(loop);
    }
    rightEarPivot.add(bowGroup);
  } else if (id === "bear") {
    leftEarPivot.position.set(-0.54, 0.56, -0.06);
    rightEarPivot.position.set(0.54, 0.56, -0.06);
    for (const pivot of [leftEarPivot, rightEarPivot]) {
      const ear = new THREE.Mesh(new THREE.SphereGeometry(0.25, 20, 18), furMat);
      ear.scale.set(1, 1, 0.62);
      pivot.add(ear);
      const inner = new THREE.Mesh(new THREE.SphereGeometry(0.15, 16, 14), innerEarMat);
      inner.scale.set(1, 1, 0.45);
      inner.position.set(0, 0, 0.08);
      pivot.add(inner);
    }
  }

  // --- Muzzle / Snout ---
  const muzzle = new THREE.Mesh(new THREE.SphereGeometry(0.32, 24, 20), muzzleMat);
  muzzle.scale.set(
    id === "dino" ? 1.45 : id === "kitty" ? 1.05 : 1.18,
    id === "dino" ? 0.85 : 0.78,
    0.85
  );
  muzzle.position.set(0, -0.14, 0.58);
  headPivot.add(muzzle);

  // Nose / Nostrils
  if (id === "dino") {
    for (const side of [-1, 1]) {
      const nostril = new THREE.Mesh(new THREE.SphereGeometry(0.045, 12, 10), noseMat);
      nostril.scale.set(1, 0.7, 0.6);
      nostril.position.set(side * 0.14, -0.03, 0.84);
      headPivot.add(nostril);
    }
  } else {
    const nose = new THREE.Mesh(new THREE.SphereGeometry(0.11, 20, 16), noseMat);
    nose.scale.set(id === "kitty" ? 0.9 : 1.25, id === "kitty" ? 0.68 : 0.82, 0.75);
    nose.position.set(0, -0.04, 0.83);
    headPivot.add(nose);
  }

  // Kitty whiskers
  if (id === "kitty") {
    const whiskerMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
    for (const side of [-1, 1]) {
      for (let i = -1; i <= 1; i++) {
        const w = new THREE.Mesh(
          new THREE.CylinderGeometry(0.006, 0.003, 0.42, 6),
          whiskerMat
        );
        w.rotation.z = Math.PI * 0.5 + side * (i * 0.14);
        w.rotation.y = -side * 0.25;
        w.position.set(side * 0.42, -0.14 + i * 0.06, 0.64);
        headPivot.add(w);
      }
    }
  }

  // --- Rosy Cheeks ---
  const cheeks: THREE.Mesh[] = [];
  for (const side of [-1, 1]) {
    const chk = new THREE.Mesh(new THREE.SphereGeometry(0.14, 16, 12), cheekMat);
    chk.scale.set(1.2, 0.75, 0.35);
    chk.position.set(side * 0.46, -0.14, 0.54);
    headPivot.add(chk);
    cheeks.push(chk);
  }

  // --- 3D Glossy Eyes + Tracking Pupils + Animated 3D Eyelids + Eyebrows ---
  const pupilGroups: THREE.Group[] = [];
  const upperLids: THREE.Mesh[] = [];
  const lowerLids: THREE.Mesh[] = [];
  const brows: THREE.Mesh[] = [];

  const eyeX = id === "kitty" ? 0.31 : 0.29;
  const eyeY = id === "kitty" ? 0.14 : 0.16;
  const eyeZ = 0.62;

  for (const side of [-1, 1]) {
    const eyeSocket = new THREE.Group();
    eyeSocket.position.set(side * eyeX, eyeY, eyeZ);
    headPivot.add(eyeSocket);

    const eyeball = new THREE.Mesh(new THREE.SphereGeometry(0.185, 24, 20), scleraMat);
    eyeball.scale.set(1, 1.04, 0.72);
    eyeSocket.add(eyeball);

    const pupilPivot = new THREE.Group();
    eyeSocket.add(pupilPivot);
    pupilGroups.push(pupilPivot);

    const iris = new THREE.Mesh(new THREE.SphereGeometry(0.125, 20, 16), irisMat);
    iris.scale.set(1, 1, 0.42);
    iris.position.set(0, 0, 0.11);
    pupilPivot.add(iris);

    const pupil = new THREE.Mesh(new THREE.SphereGeometry(0.082, 18, 14), pupilMat);
    pupil.scale.set(1, 1, 0.35);
    pupil.position.set(0, 0, 0.14);
    pupilPivot.add(pupil);

    // Big Pixar specular catchlights
    const glint1 = new THREE.Mesh(new THREE.SphereGeometry(0.032, 10, 10), catchlightMat);
    glint1.position.set(0.04, 0.045, 0.165);
    pupilPivot.add(glint1);
    const glint2 = new THREE.Mesh(new THREE.SphereGeometry(0.015, 8, 8), catchlightMat);
    glint2.position.set(-0.035, -0.03, 0.162);
    pupilPivot.add(glint2);

    // Upper blinking eyelid hemisphere
    const upperLid = new THREE.Mesh(
      new THREE.SphereGeometry(0.198, 22, 16, 0, Math.PI * 2, 0, Math.PI * 0.52),
      furMat
    );
    upperLid.scale.set(1.02, 1.04, 0.78);
    upperLid.rotation.x = -Math.PI * 0.48; // open by default
    eyeSocket.add(upperLid);
    upperLids.push(upperLid);

    // Lower happy-squint eyelid
    const lowerLid = new THREE.Mesh(
      new THREE.SphereGeometry(0.196, 22, 14, 0, Math.PI * 2, Math.PI * 0.5, Math.PI * 0.5),
      furMat
    );
    lowerLid.scale.set(1.02, 1.04, 0.78);
    lowerLid.rotation.x = Math.PI * 0.48; // open by default
    eyeSocket.add(lowerLid);
    lowerLids.push(lowerLid);

    // Expressive 3D eyebrow
    const brow = new THREE.Mesh(
      new THREE.CapsuleGeometry(0.028, 0.16, 8, 12),
      browMat
    );
    brow.rotation.z = Math.PI * 0.5 - side * 0.16;
    brow.position.set(side * eyeX, eyeY + 0.25, eyeZ + 0.04);
    headPivot.add(brow);
    brows.push(brow);
  }

  // --- Articulated 3D Mouth, Jaw & Tongue ---
  const mouthGroup = new THREE.Group();
  mouthGroup.position.set(0, -0.26, 0.76);
  headPivot.add(mouthGroup);

  // Dark mouth cavity that opens/rounds smoothly at 60fps
  const mouthCavity = new THREE.Mesh(
    new THREE.SphereGeometry(0.16, 22, 18),
    mouthInsideMat
  );
  mouthCavity.scale.set(1.15, 0.12, 0.42);
  mouthGroup.add(mouthCavity);

  // Cute rosy 3D tongue inside the mouth
  const tongue = new THREE.Mesh(
    new THREE.SphereGeometry(0.105, 16, 14),
    tongueMat
  );
  tongue.scale.set(1.0, 0.42, 0.65);
  tongue.position.set(0, -0.05, 0.035);
  mouthGroup.add(tongue);

  // Smiling lip arc (curves up nicely when smiling/idle)
  const smileArc = new THREE.Mesh(
    new THREE.TorusGeometry(0.16, 0.018, 10, 24, Math.PI * 0.85),
    noseMat
  );
  smileArc.rotation.z = Math.PI * 1.075;
  smileArc.position.set(0, 0.05, 0.05);
  mouthGroup.add(smileArc);

  // Smoothly interpolated internal state
  let curJaw = 0;
  let curRound = 0;
  let curSmile = 0.25;
  let curBlink = 0;
  let curPitch = 0;
  let curYaw = 0;
  let curRoll = 0;

  return {
    root,
    applyFaceState(face: FaceDriverOutput, deltaSec: number) {
      const dt = Math.min(0.05, Math.max(0.004, deltaSec));
      const fastLerp = 1 - Math.exp(-22 * dt);
      const smoothLerp = 1 - Math.exp(-10 * dt);

      curJaw = lerp(curJaw, face.jawOpen, fastLerp);
      curRound = lerp(curRound, face.mouthRound, fastLerp);
      curSmile = lerp(curSmile, face.mouthSmile, smoothLerp);
      curBlink = lerp(curBlink, face.blendshapes.eyeBlinkLeft ?? 0, fastLerp);
      curPitch = lerp(curPitch, face.pose.headPitch, smoothLerp);
      curYaw = lerp(curYaw, face.pose.headYaw, smoothLerp);
      curRoll = lerp(curRoll, face.pose.headRoll, smoothLerp);

      // Head & body breathing
      bodyGroup.position.y = face.pose.breathY * 2.2;
      headPivot.rotation.set(curPitch, curYaw, curRoll);

      // Continuous 60fps mouth lip-sync (open + round O + smile width)
      const mouthWidth = (1.15 + curSmile * 0.55) * (1 - curRound * 0.42);
      const mouthHeight = 0.08 + curJaw * 1.15 + curRound * 0.35;
      mouthCavity.scale.set(mouthWidth, mouthHeight, 0.42);
      mouthCavity.position.y = -curJaw * 0.055;

      // Show tongue naturally when mouth opens
      const tongueVis = Math.max(0, (curJaw - 0.1) * 1.25);
      tongue.visible = tongueVis > 0.02;
      tongue.scale.set(
        0.95 * (1 - curRound * 0.25),
        0.35 + tongueVis * 0.35,
        0.65
      );
      tongue.position.y = -0.04 - curJaw * 0.095;

      // Smile arc fades gently when mouth opens wide
      smileArc.scale.set(1 + curSmile * 0.3, 0.8 + curSmile * 0.55, 1);
      smileArc.position.y = 0.055 + curSmile * 0.03 - curJaw * 0.02;

      // Eyelids: smooth blink + Duchenne happy squint
      const squint = face.blendshapes.eyeSquintLeft ?? 0;
      for (const lid of upperLids) {
        // -Math.PI*0.48 = fully open, 0.02 = fully closed
        lid.rotation.x = lerp(-Math.PI * 0.48, 0.06, Math.max(curBlink, squint * 0.35));
      }
      for (const lid of lowerLids) {
        // Math.PI*0.48 = fully open, 0.12 = joyful squint up
        lid.rotation.x = lerp(Math.PI * 0.48, 0.14, Math.max(curBlink * 0.35, squint * 0.85));
      }

      // Eye gaze tracking
      for (const p of pupilGroups) {
        p.rotation.y = lerp(p.rotation.y, face.eyeGazeX * 0.38, smoothLerp);
        p.rotation.x = lerp(p.rotation.x, -face.eyeGazeY * 0.32, smoothLerp);
      }

      // Expressive eyebrows
      brows.forEach((b, idx) => {
        const side = idx === 0 ? -1 : 1;
        const lift = face.browLift * 0.075;
        b.position.y = eyeY + 0.25 + lift;
        b.rotation.z = Math.PI * 0.5 - side * (0.14 + face.browLift * 0.22);
      });

      // Rosy cheek glow on happy/praise
      cheekMat.opacity = lerp(cheekMat.opacity, 0.18 + (face.blendshapes.cheekSquintLeft ?? 0) * 0.42, smoothLerp);
      for (const c of cheeks) {
        c.position.y = -0.14 + curSmile * 0.045;
      }

      // Articulated 3D ear perking & joyful wiggle
      const earAngle = face.earPerk * 0.16;
      leftEarPivot.rotation.z = lerp(leftEarPivot.rotation.z, earAngle, smoothLerp);
      rightEarPivot.rotation.z = lerp(rightEarPivot.rotation.z, -earAngle, smoothLerp);
    },
    dispose() {
      root.traverse((obj) => {
        if ((obj as THREE.Mesh).isMesh) {
          const mesh = obj as THREE.Mesh;
          mesh.geometry.dispose();
          if (Array.isArray(mesh.material)) {
            mesh.material.forEach((m) => m.dispose());
          } else {
            mesh.material.dispose();
          }
        }
      });
    },
  };
}
