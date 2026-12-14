#!/usr/bin/env node
/**
 * Builds pixel-aligned, border-color-matched 5x3 Oculus Viseme Mouth Sprite Atlases
 * (15 visemes: sil, PP, FF, TH, DD, kk, CH, SS, nn, RR, aa, E, I, O, U)
 * from high-res 1024x1024 teacher portraits for PhotorealisticLivePortraitStage.
 *
 * Usage:
 *   node scripts/build-viseme-atlas.mjs
 */

import fs from "node:fs";
import path from "node:path";
import sharp from "sharp";

const ROOT = path.resolve(process.cwd());
const PUBLIC_AVATARS = path.join(ROOT, "public", "avatars");
const ATLAS_OUT_DIR = path.join(PUBLIC_AVATARS, "atlases");

export const VISEME_ORDER = [
  "sil",
  "PP",
  "FF",
  "TH",
  "DD",
  "kk",
  "CH",
  "SS",
  "nn",
  "RR",
  "aa",
  "E",
  "I",
  "O",
  "U",
];

const BASE_SIZE = 1024;
const DEFAULT_CROP = { left: 320, top: 424, width: 384, height: 344 };
const ATLAS_COLS = 5;
const ATLAS_ROWS = 3;

const ANIMAL_SYNTH_RECIPES = {
  PP: { type: "blend", a: "sil", b: "E", wa: 0.88 },
  U: { type: "pucker", from: "O", pinchX: 0.16, pinchY: 0.08 },
  I: { type: "blend", a: "E", b: "sil", wa: 0.72 },
  SS: { type: "blend", a: "E", b: "sil", wa: 0.58 },
  FF: { type: "blend", a: "sil", b: "E", wa: 0.65 },
  TH: { type: "blend", a: "E", b: "sil", wa: 0.45 },
  DD: { type: "blend", a: "E", b: "aa", wa: 0.78 },
  nn: { type: "blend", a: "E", b: "sil", wa: 0.68 },
  kk: { type: "blend", a: "E", b: "aa", wa: 0.48 },
  CH: { type: "blend", a: "O", b: "E", wa: 0.62 },
  RR: { type: "blend", a: "O", b: "E", wa: 0.58 },
};

const AVATARS_TO_BUILD = [
  {
    id: "teacher_emma",
    crop: DEFAULT_CROP,
    basePath: path.join(PUBLIC_AVATARS, "teacher-emma.png"),
    framesDir: path.join(PUBLIC_AVATARS, "frames", "teacher_emma"),
    existingFallbacks: {
      sil: path.join(PUBLIC_AVATARS, "teacher-emma.png"),
      E: path.join(PUBLIC_AVATARS, "frames", "teacher_emma", "mouth-small.jpg"),
      aa: path.join(PUBLIC_AVATARS, "frames", "teacher_emma", "mouth-wide.jpg"),
      O: path.join(PUBLIC_AVATARS, "frames", "teacher_emma", "mouth-round.jpg"),
    },
    synthRecipes: {
      U: { type: "pucker", from: "O", pinchX: 0.14, pinchY: 0.08 },
      CH: { type: "blend", a: "RR", b: "O", wa: 0.62 },
      DD: { type: "blend", a: "nn", b: "E", wa: 0.55 },
      kk: { type: "blend", a: "E", b: "aa", wa: 0.52 },
      TH: { type: "blend", a: "FF", b: "SS", wa: 0.52 },
    },
  },
  {
    id: "teacher_leo",
    crop: DEFAULT_CROP,
    basePath: path.join(PUBLIC_AVATARS, "teacher-leo.png"),
    framesDir: path.join(PUBLIC_AVATARS, "frames", "teacher_leo"),
    existingFallbacks: {
      sil: path.join(PUBLIC_AVATARS, "teacher-leo.png"),
      I: path.join(PUBLIC_AVATARS, "teacher-leo.png"),
      E: path.join(PUBLIC_AVATARS, "frames", "teacher_leo", "mouth-small.jpg"),
      aa: path.join(PUBLIC_AVATARS, "frames", "teacher_leo", "mouth-wide.jpg"),
      O: path.join(PUBLIC_AVATARS, "frames", "teacher_leo", "mouth-round.jpg"),
    },
    synthRecipes: {
      U: { type: "pucker", from: "O", pinchX: 0.15, pinchY: 0.08 },
      RR: { type: "blend", a: "CH", b: "O", wa: 0.64 },
      DD: { type: "blend", a: "nn", b: "E", wa: 0.55 },
      kk: { type: "blend", a: "E", b: "aa", wa: 0.5 },
      FF: { type: "blend", a: "PP", b: "SS", wa: 0.48 },
      TH: { type: "blend", a: "SS", b: "nn", wa: 0.58 },
    },
  },
  {
    id: "puppy",
    crop: { left: 256, top: 488, width: 512, height: 368 },
    basePath: path.join(PUBLIC_AVATARS, "frames", "puppy", "idle.jpg"),
    framesDir: path.join(PUBLIC_AVATARS, "frames", "puppy"),
    existingFallbacks: {
      sil: path.join(PUBLIC_AVATARS, "frames", "puppy", "idle.jpg"),
      E: path.join(PUBLIC_AVATARS, "frames", "puppy", "mouth-small.jpg"),
      aa: path.join(PUBLIC_AVATARS, "animal-puppy.png"),
      O: path.join(PUBLIC_AVATARS, "frames", "puppy", "mouth-round.jpg"),
    },
    synthRecipes: ANIMAL_SYNTH_RECIPES,
  },
  {
    id: "kitty",
    crop: { left: 256, top: 544, width: 512, height: 336 },
    basePath: path.join(PUBLIC_AVATARS, "animal-kitty.png"),
    framesDir: path.join(PUBLIC_AVATARS, "frames", "kitty"),
    existingFallbacks: {
      sil: path.join(PUBLIC_AVATARS, "animal-kitty.png"),
      E: path.join(PUBLIC_AVATARS, "frames", "kitty", "mouth-small.jpg"),
      aa: path.join(PUBLIC_AVATARS, "frames", "kitty", "mouth-wide.jpg"),
      O: path.join(PUBLIC_AVATARS, "frames", "kitty", "mouth-round.jpg"),
    },
    synthRecipes: ANIMAL_SYNTH_RECIPES,
  },
  {
    id: "bear",
    crop: { left: 256, top: 512, width: 512, height: 352 },
    basePath: path.join(PUBLIC_AVATARS, "animal-bear.png"),
    framesDir: path.join(PUBLIC_AVATARS, "frames", "bear"),
    existingFallbacks: {
      sil: path.join(PUBLIC_AVATARS, "animal-bear.png"),
      E: path.join(PUBLIC_AVATARS, "frames", "bear", "mouth-small.jpg"),
      aa: path.join(PUBLIC_AVATARS, "frames", "bear", "mouth-wide.jpg"),
      O: path.join(PUBLIC_AVATARS, "frames", "bear", "mouth-round.jpg"),
    },
    synthRecipes: ANIMAL_SYNTH_RECIPES,
  },
  {
    id: "dino",
    crop: { left: 216, top: 488, width: 512, height: 368 },
    basePath: path.join(PUBLIC_AVATARS, "frames", "dino", "idle.jpg"),
    framesDir: path.join(PUBLIC_AVATARS, "frames", "dino"),
    existingFallbacks: {
      sil: path.join(PUBLIC_AVATARS, "frames", "dino", "idle.jpg"),
      E: path.join(PUBLIC_AVATARS, "frames", "dino", "mouth-small.jpg"),
      aa: path.join(PUBLIC_AVATARS, "animal-dino.png"),
      O: path.join(PUBLIC_AVATARS, "frames", "dino", "mouth-round.jpg"),
    },
    synthRecipes: ANIMAL_SYNTH_RECIPES,
  },
];

function resolveRealVisemeFile(teacher, key) {
  const visemeDir = path.join(teacher.framesDir, "visemes");
  for (const ext of [".png", ".jpg", ".jpeg", ".webp"]) {
    const candidate = path.join(visemeDir, `viseme_${key}${ext}`);
    if (fs.existsSync(candidate)) return candidate;
  }
  if (
    teacher.existingFallbacks[key] &&
    fs.existsSync(teacher.existingFallbacks[key])
  ) {
    return teacher.existingFallbacks[key];
  }
  return null;
}

async function loadRawRgb1024(filePath) {
  const { data } = await sharp(filePath)
    .resize(BASE_SIZE, BASE_SIZE, { fit: "cover" })
    .removeAlpha()
    .raw()
    .toBuffer({ resolveWithObject: true });
  return data;
}

function findBestAlignment(base, src) {
  const x0 = 330;
  const x1 = 694;
  const y0 = 320;
  const y1 = 448;

  const evalSad = (dx, dy, stride) => {
    let sum = 0;
    let count = 0;
    for (let y = y0; y < y1; y += stride) {
      const sy = y + dy;
      if (sy < 0 || sy >= BASE_SIZE) continue;
      for (let x = x0; x < x1; x += stride) {
        const sx = x + dx;
        if (sx < 0 || sx >= BASE_SIZE) continue;
        const bi = (y * BASE_SIZE + x) * 3;
        const si = (sy * BASE_SIZE + sx) * 3;
        sum +=
          Math.abs(base[bi] - src[si]) +
          Math.abs(base[bi + 1] - src[si + 1]) +
          Math.abs(base[bi + 2] - src[si + 2]);
        count++;
      }
    }
    return count > 0 ? sum / count : Number.POSITIVE_INFINITY;
  };

  let bestDx = 0;
  let bestDy = 0;
  let bestScore = evalSad(0, 0, 4);

  for (let dy = -18; dy <= 18; dy += 2) {
    for (let dx = -18; dx <= 18; dx += 2) {
      const score = evalSad(dx, dy, 4);
      if (score < bestScore) {
        bestScore = score;
        bestDx = dx;
        bestDy = dy;
      }
    }
  }

  const cDx = bestDx;
  const cDy = bestDy;
  bestScore = evalSad(cDx, cDy, 2);
  for (let dy = cDy - 2; dy <= cDy + 2; dy++) {
    for (let dx = cDx - 2; dx <= cDx + 2; dx++) {
      const score = evalSad(dx, dy, 2);
      if (score < bestScore) {
        bestScore = score;
        bestDx = dx;
        bestDy = dy;
      }
    }
  }

  return { dx: bestDx, dy: bestDy, sad: Number(bestScore.toFixed(2)) };
}

function extractAlignedColorMatchedPatch(base, src, dx, dy, crop) {
  const { left: cropLeft, top: cropTop, width: patchW, height: patchH } = crop;
  const patch = Buffer.alloc(patchW * patchH * 3);
  const border = 20;

  let baseSumR = 0;
  let baseSumG = 0;
  let baseSumB = 0;
  let srcSumR = 0;
  let srcSumG = 0;
  let srcSumB = 0;
  let borderCount = 0;

  for (let py = 0; py < patchH; py++) {
    const by = cropTop + py;
    const sy = Math.min(BASE_SIZE - 1, Math.max(0, by + dy));
    for (let px = 0; px < patchW; px++) {
      const bx = cropLeft + px;
      const sx = Math.min(BASE_SIZE - 1, Math.max(0, bx + dx));
      const bi = (by * BASE_SIZE + bx) * 3;
      const si = (sy * BASE_SIZE + sx) * 3;
      const pi = (py * patchW + px) * 3;

      patch[pi] = src[si];
      patch[pi + 1] = src[si + 1];
      patch[pi + 2] = src[si + 2];

      const isBorder =
        px < border ||
        px >= patchW - border ||
        py < border ||
        py >= patchH - border;
      if (isBorder) {
        baseSumR += base[bi];
        baseSumG += base[bi + 1];
        baseSumB += base[bi + 2];
        srcSumR += src[si];
        srcSumG += src[si + 1];
        srcSumB += src[si + 2];
        borderCount++;
      }
    }
  }

  if (borderCount > 0) {
    const gainR = Math.min(1.08, Math.max(0.92, baseSumR / Math.max(1, srcSumR)));
    const gainG = Math.min(1.08, Math.max(0.92, baseSumG / Math.max(1, srcSumG)));
    const gainB = Math.min(1.08, Math.max(0.92, baseSumB / Math.max(1, srcSumB)));

    for (let i = 0; i < patch.length; i += 3) {
      patch[i] = Math.min(255, Math.max(0, Math.round(patch[i] * gainR)));
      patch[i + 1] = Math.min(255, Math.max(0, Math.round(patch[i + 1] * gainG)));
      patch[i + 2] = Math.min(255, Math.max(0, Math.round(patch[i + 2] * gainB)));
    }
  }

  return patch;
}

function blendPatches(patchA, patchB, wa) {
  const wb = 1 - wa;
  const out = Buffer.alloc(patchA.length);
  for (let i = 0; i < out.length; i++) {
    out[i] = Math.min(255, Math.max(0, Math.round(patchA[i] * wa + patchB[i] * wb)));
  }
  return out;
}

/**
 * Applies a smooth localized lip-pucker pinch around the mouth center of patch O
 * to create a crisp tight-rounded "U" viseme with zero border distortion.
 */
function warpPuckerPatch(srcPatch, pinchX, pinchY, crop) {
  const { width: patchW, height: patchH } = crop;
  const out = Buffer.alloc(srcPatch.length);
  const cx = patchW * 0.5;
  const cy = patchH * 0.44;
  const rx = patchW * 0.34;
  const ry = patchH * 0.32;

  for (let y = 0; y < patchH; y++) {
    for (let x = 0; x < patchW; x++) {
      const nx = (x - cx) / rx;
      const ny = (y - cy) / ry;
      const r2 = nx * nx + ny * ny;
      const falloff = r2 < 1 ? Math.pow(1 - r2, 1.6) : 0;

      // Sampling slightly outward pulls lips inward into a tight rounded "U"
      const sx = x + (x - cx) * pinchX * falloff;
      const sy = y + (y - cy) * pinchY * falloff;

      const x0 = Math.min(patchW - 1, Math.max(0, Math.floor(sx)));
      const y0 = Math.min(patchH - 1, Math.max(0, Math.floor(sy)));
      const x1 = Math.min(patchW - 1, x0 + 1);
      const y1 = Math.min(patchH - 1, y0 + 1);
      const fx = Math.max(0, Math.min(1, sx - x0));
      const fy = Math.max(0, Math.min(1, sy - y0));

      const oi = (y * patchW + x) * 3;
      const i00 = (y0 * patchW + x0) * 3;
      const i10 = (y0 * patchW + x1) * 3;
      const i01 = (y1 * patchW + x0) * 3;
      const i11 = (y1 * patchW + x1) * 3;

      for (let c = 0; c < 3; c++) {
        const top = srcPatch[i00 + c] * (1 - fx) + srcPatch[i10 + c] * fx;
        const bot = srcPatch[i01 + c] * (1 - fx) + srcPatch[i11 + c] * fx;
        out[oi + c] = Math.min(255, Math.max(0, Math.round(top * (1 - fy) + bot * fy)));
      }
    }
  }
  return out;
}

async function buildAtlasForAvatar(avatarCfg) {
  const crop = avatarCfg.crop || DEFAULT_CROP;
  const baseRgb = await loadRawRgb1024(avatarCfg.basePath);
  const patchesByKey = new Map();
  const report = [];

  // Pass 1: Extract all real photorealistic/Pixar viseme patches
  for (const key of VISEME_ORDER) {
    const filePath = resolveRealVisemeFile(avatarCfg, key);
    if (!filePath) continue;
    const srcRgb =
      filePath === avatarCfg.basePath ? baseRgb : await loadRawRgb1024(filePath);
    const align =
      filePath === avatarCfg.basePath
        ? { dx: 0, dy: 0, sad: 0 }
        : findBestAlignment(baseRgb, srcRgb);

    const patchRgb = extractAlignedColorMatchedPatch(
      baseRgb,
      srcRgb,
      align.dx,
      align.dy,
      crop
    );
    patchesByKey.set(key, patchRgb);
    report.push({
      viseme: key,
      kind: "photo",
      source: path.relative(PUBLIC_AVATARS, filePath),
      dx: align.dx,
      dy: align.dy,
      sad: align.sad,
    });
  }

  // Pass 2: Synthesize remaining anatomical intermediates from real aligned patches
  for (const key of VISEME_ORDER) {
    if (patchesByKey.has(key)) continue;
    const recipe = avatarCfg.synthRecipes[key];
    let patchRgb = patchesByKey.get("sil");
    let desc = "fallback:sil";

    if (recipe?.type === "pucker" && patchesByKey.has(recipe.from)) {
      patchRgb = warpPuckerPatch(
        patchesByKey.get(recipe.from),
        recipe.pinchX,
        recipe.pinchY,
        crop
      );
      desc = `pucker(${recipe.from})`;
    } else if (
      recipe?.type === "blend" &&
      patchesByKey.has(recipe.a) &&
      patchesByKey.has(recipe.b)
    ) {
      patchRgb = blendPatches(
        patchesByKey.get(recipe.a),
        patchesByKey.get(recipe.b),
        recipe.wa
      );
      desc = `blend(${recipe.a}:${recipe.wa}+${recipe.b})`;
    }

    patchesByKey.set(key, patchRgb);
    report.push({
      viseme: key,
      kind: "synth",
      source: desc,
      dx: 0,
      dy: 0,
      sad: 0,
    });
  }

  const composites = [];
  for (let idx = 0; idx < VISEME_ORDER.length; idx++) {
    const key = VISEME_ORDER[idx];
    const patchPng = await sharp(patchesByKey.get(key), {
      raw: { width: crop.width, height: crop.height, channels: 3 },
    })
      .png()
      .toBuffer();

    const col = idx % ATLAS_COLS;
    const row = Math.floor(idx / ATLAS_COLS);
    composites.push({
      input: patchPng,
      left: col * crop.width,
      top: row * crop.height,
    });
  }

  fs.mkdirSync(ATLAS_OUT_DIR, { recursive: true });
  const outPath = path.join(ATLAS_OUT_DIR, `${avatarCfg.id}_visemes.webp`);

  await sharp({
    create: {
      width: ATLAS_COLS * crop.width,
      height: ATLAS_ROWS * crop.height,
      channels: 3,
      background: { r: 220, g: 220, b: 235 },
    },
  })
    .composite(composites)
    .webp({ quality: 90, effort: 5 })
    .toFile(outPath);

  const stat = fs.statSync(outPath);
  console.log(
    `\n=== Built ${avatarCfg.id} Atlas: ${path.relative(ROOT, outPath)} (${(
      stat.size / 1024
    ).toFixed(1)} KB) ===`
  );
  console.table(report);
}

async function main() {
  for (const avatarCfg of AVATARS_TO_BUILD) {
    await buildAtlasForAvatar(avatarCfg);
  }
}

main().catch((err) => {
  console.error("Failed to build viseme atlas:", err);
  process.exit(1);
});
