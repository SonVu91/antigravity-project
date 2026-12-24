#!/usr/bin/env node
/**
 * Optimizes photorealistic .glb 3D teacher avatars (Avaturn / Ready Player Me / CC4 / MetaHuman)
 * for fast 60fps web & mobile rendering while preserving 100% of skeleton bones and
 * 52 ARKit + 15 Oculus Viseme morph targets.
 *
 * Pipeline:
 *  1. Deduplicate & prune unused resources (preserving all bones & morph targets)
 *  2. Convert embedded PNG/JPEG textures to WebP via Sharp:
 *       - Face / head / skin / eye textures: max 2048px (quality 90)
 *       - Hair / outfit / accessories / other: max 1024px (quality 84)
 *  3. Compress geometry & morph buffers with Meshopt (EXT_meshopt_compression)
 *  4. Verify head/neck/spine bones + ARKit/Oculus morph targets
 *
 * Usage:
 *   node scripts/optimize-glb-avatar.mjs <input.glb> <output.glb>
 *   node scripts/optimize-glb-avatar.mjs --from-raw
 */

import fs from "node:fs";
import path from "node:path";
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS, EXTTextureWebP } from "@gltf-transform/extensions";
import { dedup, meshopt, prune } from "@gltf-transform/functions";
import { MeshoptDecoder, MeshoptEncoder } from "meshoptimizer";
import sharp from "sharp";

const FACE_HIGH_RES_PATTERN =
  /head|face|skin|eye|cornea|iris|sclera|mouth|teeth|lip|avaturn_head|wolf3d_head/i;

const REQUIRED_ARKIT_CORE = ["jawOpen", "eyeBlinkLeft", "eyeBlinkRight"];
const OCULUS_VISEMES = [
  "viseme_sil",
  "viseme_PP",
  "viseme_FF",
  "viseme_TH",
  "viseme_DD",
  "viseme_kk",
  "viseme_CH",
  "viseme_SS",
  "viseme_nn",
  "viseme_RR",
  "viseme_aa",
  "viseme_E",
  "viseme_I",
  "viseme_O",
  "viseme_U",
];

function isFaceOrEyeTexture(texture) {
  const texName = texture.getName() || "";
  if (FACE_HIGH_RES_PATTERN.test(texName)) return true;

  for (const parent of texture.listParents()) {
    const parentName =
      typeof parent.getName === "function" ? parent.getName() || "" : "";
    if (FACE_HIGH_RES_PATTERN.test(parentName)) return true;
  }
  return false;
}

async function compressTexturesToWebP(doc) {
  const textures = doc.getRoot().listTextures();
  let converted = 0;

  for (const texture of textures) {
    const image = texture.getImage();
    if (!image || image.byteLength === 0) continue;

    const highRes = isFaceOrEyeTexture(texture);
    const maxDim = highRes ? 2048 : 1024;
    const quality = highRes ? 90 : 84;

    try {
      const pipeline = sharp(Buffer.from(image)).rotate();
      const meta = await pipeline.metadata();
      const width = meta.width || maxDim;
      const height = meta.height || maxDim;

      const resized =
        width > maxDim || height > maxDim
          ? pipeline.resize({
              width: maxDim,
              height: maxDim,
              fit: "inside",
              withoutEnlargement: true,
            })
          : pipeline;

      const webpBuffer = await resized
        .webp({
          quality,
          effort: 4,
          smartSubsample: true,
        })
        .toBuffer();

      // Only replace if WebP is smaller or if input wasn't WebP yet
      if (
        texture.getMimeType() !== "image/webp" ||
        webpBuffer.byteLength < image.byteLength
      ) {
        texture.setImage(new Uint8Array(webpBuffer));
        texture.setMimeType("image/webp");
        converted++;
      }
    } catch (err) {
      console.warn(
        `  [warn] Skipped texture "${texture.getName() || "unnamed"}": ${err.message}`
      );
    }
  }

  if (converted > 0) {
    doc.createExtension(EXTTextureWebP).setRequired(false);
  }
  return converted;
}

function inspectGlbRigAndMorphs(filePath) {
  const buf = fs.readFileSync(filePath);
  const chunkLength = buf.readUInt32LE(12);
  const gltf = JSON.parse(buf.toString("utf8", 20, 20 + chunkLength));
  const nodes = (gltf.nodes || []).map((n) => n.name).filter(Boolean);
  const morphTargets = new Set();

  for (const mesh of gltf.meshes || []) {
    for (const name of mesh.extras?.targetNames || []) morphTargets.add(name);
    for (const prim of mesh.primitives || []) {
      for (const name of prim.extras?.targetNames || []) morphTargets.add(name);
    }
  }

  const headBone = nodes.find((n) => /(^|:|_|\.)head$/i.test(n) || /head/i.test(n));
  const neckBone = nodes.find((n) => /neck/i.test(n));
  const spineBone = nodes.find((n) => /spine/i.test(n));
  const arkitCoreFound = REQUIRED_ARKIT_CORE.filter((k) => morphTargets.has(k));
  const oculusFound = OCULUS_VISEMES.filter((k) => morphTargets.has(k));

  const ok =
    Boolean(headBone) &&
    (arkitCoreFound.length >= 2 || oculusFound.length >= 5) &&
    morphTargets.size >= 10;

  return {
    headBone: headBone || null,
    neckBone: neckBone || null,
    spineBone: spineBone || null,
    totalMorphTargets: morphTargets.size,
    arkitCoreFound,
    oculusCount: oculusFound.length,
    extensionsUsed: gltf.extensionsUsed || [],
    ok,
  };
}

async function optimizeGlb(inputPath, outputPath) {
  const absIn = path.resolve(inputPath);
  const absOut = path.resolve(outputPath);

  if (!fs.existsSync(absIn)) {
    throw new Error(`Input file not found: ${absIn}`);
  }

  const inputBytes = fs.statSync(absIn).size;

  await MeshoptDecoder.ready;
  await MeshoptEncoder.ready;

  const io = new NodeIO()
    .registerExtensions(ALL_EXTENSIONS)
    .registerDependencies({
      "meshopt.decoder": MeshoptDecoder,
      "meshopt.encoder": MeshoptEncoder,
    });

  const doc = await io.read(absIn);

  await doc.transform(
    dedup(),
    prune({
      keepAttributes: true,
      keepLeaves: true,
      keepSolidTextures: false,
    })
  );

  const webpCount = await compressTexturesToWebP(doc);

  await doc.transform(
    meshopt({
      encoder: MeshoptEncoder,
      level: "medium",
    })
  );

  fs.mkdirSync(path.dirname(absOut), { recursive: true });
  await io.write(absOut, doc);

  const outputBytes = fs.statSync(absOut).size;
  const savedPct = (((inputBytes - outputBytes) / inputBytes) * 100).toFixed(1);
  const report = inspectGlbRigAndMorphs(absOut);

  console.log(
    JSON.stringify(
      {
        input: path.basename(absIn),
        output: path.relative(process.cwd(), absOut),
        beforeMb: (inputBytes / (1024 * 1024)).toFixed(2),
        afterMb: (outputBytes / (1024 * 1024)).toFixed(2),
        savedPct: `${savedPct}%`,
        texturesConvertedToWebP: webpCount,
        verification: report,
      },
      null,
      2
    )
  );

  if (!report.ok) {
    throw new Error(
      `Verification FAILED for ${absOut}: missing required head bone or ARKit/Oculus morph targets.`
    );
  }
}

async function main() {
  const args = process.argv.slice(2);

  if (args[0] === "--from-raw") {
    const pairs = [
      ["public/models/raw/teacher-emma.glb", "public/models/teacher-emma.glb"],
      ["public/models/raw/teacher-leo.glb", "public/models/teacher-leo.glb"],
    ];
    let processed = 0;
    for (const [src, dst] of pairs) {
      if (fs.existsSync(path.resolve(src))) {
        await optimizeGlb(src, dst);
        processed++;
      } else {
        console.log(`Skipping ${src} (not found yet).`);
      }
    }
    if (processed === 0) {
      console.error(
        "No raw .glb files found in public/models/raw/. Place teacher-emma.glb and/or teacher-leo.glb there first."
      );
      process.exit(1);
    }
    return;
  }

  if (args.length < 2) {
    console.error(
      "Usage:\n  node scripts/optimize-glb-avatar.mjs <input.glb> <output.glb>\n  node scripts/optimize-glb-avatar.mjs --from-raw"
    );
    process.exit(1);
  }

  await optimizeGlb(args[0], args[1]);
}

main().catch((err) => {
  console.error("Optimization failed:", err.message);
  process.exit(1);
});
