import type { AvatarId } from "../types";

export interface EllipseMask {
  cx: number; // 0..1 from left
  cy: number; // 0..1 from top (converted to WebGL UV y = 1 - cy in shader)
  rx: number; // normalized radius X
  ry: number; // normalized radius Y
}

export interface PortraitLandmarks {
  face: EllipseMask;
  mouth: EllipseMask;
  leftEye: EllipseMask;
  rightEye: EllipseMask;
  brows: EllipseMask;
  leftCheek: EllipseMask;
  rightCheek: EllipseMask;
}

/**
 * Exact normalized facial landmark coordinates (x: 0..1 left->right, y: 0..1 top->bottom)
 * calibrated to each of the 6 studio portrait images so GPU region blending (eyes, mouth,
 * brows, cheeks) and 2.5D depth parallax align seamlessly with zero artifacts.
 */
export const PORTRAIT_LANDMARKS: Record<AvatarId, PortraitLandmarks> = {
  puppy: {
    face: { cx: 0.5, cy: 0.45, rx: 0.34, ry: 0.36 },
    mouth: { cx: 0.5, cy: 0.625, rx: 0.2, ry: 0.12 },
    leftEye: { cx: 0.385, cy: 0.405, rx: 0.105, ry: 0.088 },
    rightEye: { cx: 0.618, cy: 0.405, rx: 0.105, ry: 0.088 },
    brows: { cx: 0.5, cy: 0.31, rx: 0.24, ry: 0.06 },
    leftCheek: { cx: 0.31, cy: 0.52, rx: 0.09, ry: 0.065 },
    rightCheek: { cx: 0.69, cy: 0.52, rx: 0.09, ry: 0.065 },
  },
  kitty: {
    face: { cx: 0.5, cy: 0.52, rx: 0.36, ry: 0.34 },
    mouth: { cx: 0.5, cy: 0.67, rx: 0.18, ry: 0.11 },
    leftEye: { cx: 0.365, cy: 0.505, rx: 0.11, ry: 0.098 },
    rightEye: { cx: 0.635, cy: 0.505, rx: 0.11, ry: 0.098 },
    brows: { cx: 0.5, cy: 0.39, rx: 0.24, ry: 0.06 },
    leftCheek: { cx: 0.27, cy: 0.61, rx: 0.09, ry: 0.065 },
    rightCheek: { cx: 0.73, cy: 0.61, rx: 0.09, ry: 0.065 },
  },
  bear: {
    face: { cx: 0.5, cy: 0.48, rx: 0.35, ry: 0.34 },
    mouth: { cx: 0.5, cy: 0.635, rx: 0.18, ry: 0.11 },
    leftEye: { cx: 0.375, cy: 0.482, rx: 0.1, ry: 0.084 },
    rightEye: { cx: 0.625, cy: 0.482, rx: 0.1, ry: 0.084 },
    brows: { cx: 0.5, cy: 0.37, rx: 0.24, ry: 0.06 },
    leftCheek: { cx: 0.29, cy: 0.58, rx: 0.09, ry: 0.065 },
    rightCheek: { cx: 0.71, cy: 0.58, rx: 0.09, ry: 0.065 },
  },
  dino: {
    face: { cx: 0.47, cy: 0.46, rx: 0.33, ry: 0.34 },
    mouth: { cx: 0.46, cy: 0.62, rx: 0.21, ry: 0.12 },
    leftEye: { cx: 0.315, cy: 0.405, rx: 0.105, ry: 0.098 },
    rightEye: { cx: 0.578, cy: 0.412, rx: 0.11, ry: 0.102 },
    brows: { cx: 0.45, cy: 0.295, rx: 0.24, ry: 0.06 },
    leftCheek: { cx: 0.24, cy: 0.52, rx: 0.085, ry: 0.06 },
    rightCheek: { cx: 0.65, cy: 0.53, rx: 0.09, ry: 0.065 },
  },
  teacher_emma: {
    face: { cx: 0.502, cy: 0.435, rx: 0.275, ry: 0.315 },
    mouth: { cx: 0.502, cy: 0.585, rx: 0.165, ry: 0.088 },
    leftEye: { cx: 0.397, cy: 0.392, rx: 0.088, ry: 0.056 },
    rightEye: { cx: 0.607, cy: 0.388, rx: 0.088, ry: 0.056 },
    brows: { cx: 0.502, cy: 0.326, rx: 0.21, ry: 0.042 },
    leftCheek: { cx: 0.365, cy: 0.495, rx: 0.075, ry: 0.055 },
    rightCheek: { cx: 0.635, cy: 0.495, rx: 0.075, ry: 0.055 },
  },
  teacher_leo: {
    face: { cx: 0.502, cy: 0.425, rx: 0.27, ry: 0.31 },
    mouth: { cx: 0.502, cy: 0.578, rx: 0.165, ry: 0.088 },
    leftEye: { cx: 0.415, cy: 0.379, rx: 0.082, ry: 0.052 },
    rightEye: { cx: 0.586, cy: 0.376, rx: 0.082, ry: 0.052 },
    brows: { cx: 0.501, cy: 0.316, rx: 0.20, ry: 0.042 },
    leftCheek: { cx: 0.375, cy: 0.485, rx: 0.072, ry: 0.052 },
    rightCheek: { cx: 0.625, cy: 0.485, rx: 0.072, ry: 0.052 },
  },
};

export interface VisemeAtlasCrop {
  u0: number;
  v0: number;
  w: number;
  h: number;
}

/**
 * Exact normalized mouth+chin+neck crop boxes matching scripts/build-viseme-atlas.mjs (on 1024x1024 base).
 */
export const VISEME_ATLAS_CROPS: Record<AvatarId, VisemeAtlasCrop> = {
  teacher_emma: { u0: 320 / 1024, v0: 424 / 1024, w: 384 / 1024, h: 344 / 1024 },
  teacher_leo: { u0: 320 / 1024, v0: 424 / 1024, w: 384 / 1024, h: 344 / 1024 },
  puppy: { u0: 256 / 1024, v0: 488 / 1024, w: 512 / 1024, h: 368 / 1024 },
  kitty: { u0: 256 / 1024, v0: 544 / 1024, w: 512 / 1024, h: 336 / 1024 },
  bear: { u0: 256 / 1024, v0: 512 / 1024, w: 512 / 1024, h: 352 / 1024 },
  dino: { u0: 216 / 1024, v0: 488 / 1024, w: 512 / 1024, h: 368 / 1024 },
};
