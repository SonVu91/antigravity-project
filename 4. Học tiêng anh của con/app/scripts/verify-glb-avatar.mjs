#!/usr/bin/env node
/**
 * Verifies that one or more .glb 3D avatar files contain valid GLB headers,
 * head/neck skeleton bones, and ARKit / Oculus Viseme morph targets for
 * TalkingHead3DStage.
 *
 * Usage:
 *   node scripts/verify-glb-avatar.mjs public/models/teacher-emma.glb public/models/teacher-leo.glb
 */

import fs from "node:fs";
import path from "node:path";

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

function parseGlbJson(filePath) {
  const buf = fs.readFileSync(filePath);
  if (buf.length < 20) {
    throw new Error("File is too small to be a valid GLB.");
  }
  const magic = buf.toString("ascii", 0, 4);
  if (magic !== "glTF") {
    throw new Error(`Invalid GLB magic header: "${magic}"`);
  }
  const version = buf.readUInt32LE(4);
  const chunkLength = buf.readUInt32LE(12);
  const chunkType = buf.readUInt32LE(16);
  if (chunkType !== 0x4e4f534a) {
    throw new Error("First GLB chunk is not JSON.");
  }
  const jsonText = buf.toString("utf8", 20, 20 + chunkLength);
  return { version, sizeBytes: buf.length, gltf: JSON.parse(jsonText) };
}

function inspectGlb(filePath) {
  const absPath = path.resolve(filePath);
  if (!fs.existsSync(absPath)) {
    throw new Error(`File not found: ${absPath}`);
  }
  const { version, sizeBytes, gltf } = parseGlbJson(absPath);
  const nodes = (gltf.nodes || []).map((n) => n.name).filter(Boolean);
  const morphTargets = new Set();

  for (const mesh of gltf.meshes || []) {
    const names = mesh.extras?.targetNames || [];
    for (const name of names) morphTargets.add(name);
    for (const prim of mesh.primitives || []) {
      const pNames = prim.extras?.targetNames || [];
      for (const name of pNames) morphTargets.add(name);
    }
  }

  const headBone = nodes.find((n) => /(^|:|_|\.)head$/i.test(n) || /head/i.test(n));
  const neckBone = nodes.find((n) => /neck/i.test(n));
  const spineBone = nodes.find((n) => /spine/i.test(n));
  const arkitCoreFound = REQUIRED_ARKIT_CORE.filter((k) => morphTargets.has(k));
  const oculusFound = OCULUS_VISEMES.filter((k) => morphTargets.has(k));

  const sizeMb = (sizeBytes / (1024 * 1024)).toFixed(2);
  const ok =
    Boolean(headBone) &&
    (arkitCoreFound.length >= 2 || oculusFound.length >= 5) &&
    morphTargets.size >= 10;

  return {
    file: path.basename(absPath),
    version,
    sizeMb,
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

const args = process.argv.slice(2);
if (args.length === 0) {
  console.error("Usage: node scripts/verify-glb-avatar.mjs <file1.glb> [file2.glb ...]");
  process.exit(1);
}

let allOk = true;
for (const file of args) {
  try {
    const report = inspectGlb(file);
    console.log(JSON.stringify(report, null, 2));
    if (!report.ok) {
      console.error(`FAIL: ${file} is missing required head bone or ARKit/Oculus morph targets.`);
      allOk = false;
    }
  } catch (err) {
    console.error(`ERROR inspecting ${file}:`, err.message);
    allOk = false;
  }
}

process.exit(allOk ? 0 : 1);
