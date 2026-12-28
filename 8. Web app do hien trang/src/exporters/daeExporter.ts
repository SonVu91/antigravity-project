import type { ProjectData, RoomData } from '../core/schema';
import {
  alignRoomToDatumAxis,
  computeOuterWallQuad,
  computeSafeInnerRect90,
  getBoundingBox,
  getColumnWorldRect,
  getPointOnWall,
  getRoomInnerContourPoints,
  getWallArcGeometry,
  getWallLengthMm,
  getWallOutwardNormal,
  getWallUnitVector,
  getWallVertices,
  isWallCurved,
} from '../core/geometry';

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

interface MeshAccumulator {
  positions: number[];
  triangles: number[];
}

function createMesh(): MeshAccumulator {
  return { positions: [], triangles: [] };
}

function addQuadOutward(mesh: MeshAccumulator, p0: Vec3, p1: Vec3, p2: Vec3, p3: Vec3) {
  const base = mesh.positions.length / 3;
  mesh.positions.push(p0.x, p0.y, p0.z, p1.x, p1.y, p1.z, p2.x, p2.y, p2.z, p3.x, p3.y, p3.z);
  mesh.triangles.push(base, base + 1, base + 2, base, base + 2, base + 3);
}

/**
 * Adds a clean closed 3D prism (6 outward-facing quads, CCW winding = no reversed faces in SketchUp)
 * from a 4-point base footprint [a, b, c, d] in Z-up right-handed coords.
 */
function addPrism(
  mesh: MeshAccumulator,
  base4: { x: number; y: number }[],
  zBottom: number,
  zTop: number
) {
  if (base4.length !== 4 || zTop <= zBottom) return;
  // Ensure base4 is CCW in XY (Z-up) so top face normal points +Z and side normals point outward
  let signed = 0;
  for (let i = 0; i < 4; i++) {
    const p = base4[i];
    const q = base4[(i + 1) % 4];
    signed += p.x * q.y - q.x * p.y;
  }
  const pts = signed < 0 ? [...base4].reverse() : base4;

  const b = pts.map((p) => ({ x: p.x, y: p.y, z: zBottom }));
  const t = pts.map((p) => ({ x: p.x, y: p.y, z: zTop }));

  // Top face (+Z)
  addQuadOutward(mesh, t[0], t[1], t[2], t[3]);
  // Bottom face (-Z)
  addQuadOutward(mesh, b[3], b[2], b[1], b[0]);
  // 4 Side faces
  for (let i = 0; i < 4; i++) {
    const next = (i + 1) % 4;
    addQuadOutward(mesh, b[i], b[next], t[next], t[i]);
  }
}

/**
 * Adds a clean closed 3D cylinder (24 segments by default, matching SketchUp native circles,
 * outward-facing normals so 0 reversed faces occur).
 */
function addCylinder(
  mesh: MeshAccumulator,
  cx: number,
  cy: number,
  radius: number,
  zBottom: number,
  zTop: number,
  segments = 24
) {
  if (radius <= 0 || zTop <= zBottom || segments < 8) return;
  const ring: { x: number; y: number }[] = [];
  for (let i = 0; i < segments; i++) {
    const ang = (i / segments) * Math.PI * 2;
    ring.push({ x: cx + Math.cos(ang) * radius, y: cy + Math.sin(ang) * radius });
  }
  // Top cap (+Z)
  const topCenter = mesh.positions.length / 3;
  mesh.positions.push(cx, cy, zTop);
  const topRingBase = mesh.positions.length / 3;
  for (const p of ring) mesh.positions.push(p.x, p.y, zTop);
  for (let i = 0; i < segments; i++) {
    mesh.triangles.push(topCenter, topRingBase + i, topRingBase + ((i + 1) % segments));
  }
  // Bottom cap (-Z)
  const botCenter = mesh.positions.length / 3;
  mesh.positions.push(cx, cy, zBottom);
  const botRingBase = mesh.positions.length / 3;
  for (const p of ring) mesh.positions.push(p.x, p.y, zBottom);
  for (let i = 0; i < segments; i++) {
    mesh.triangles.push(botCenter, botRingBase + ((i + 1) % segments), botRingBase + i);
  }
  // Side faces
  for (let i = 0; i < segments; i++) {
    const next = (i + 1) % segments;
    addQuadOutward(
      mesh,
      { x: ring[i].x, y: ring[i].y, z: zBottom },
      { x: ring[next].x, y: ring[next].y, z: zBottom },
      { x: ring[next].x, y: ring[next].y, z: zTop },
      { x: ring[i].x, y: ring[i].y, z: zTop }
    );
  }
}

function addFloorPolygon(mesh: MeshAccumulator, verts: { x: number; y: number }[], thickness = 120) {
  if (verts.length < 3) return;
  // Convert to CCW in Z-up XY
  let signed = 0;
  for (let i = 0; i < verts.length; i++) {
    const p = verts[i];
    const q = verts[(i + 1) % verts.length];
    signed += p.x * q.y - q.x * p.y;
  }
  const ccw = signed < 0 ? [...verts].reverse() : verts;

  // Fan triangulation for top (z=0) & bottom (z=-thickness)
  const topBase = mesh.positions.length / 3;
  for (const p of ccw) mesh.positions.push(p.x, p.y, 0);
  for (let i = 1; i < ccw.length - 1; i++) {
    mesh.triangles.push(topBase, topBase + i, topBase + i + 1);
  }

  const botBase = mesh.positions.length / 3;
  for (const p of ccw) mesh.positions.push(p.x, p.y, -thickness);
  for (let i = 1; i < ccw.length - 1; i++) {
    mesh.triangles.push(botBase, botBase + i + 1, botBase + i);
  }

  // Side rim
  for (let i = 0; i < ccw.length; i++) {
    const next = (i + 1) % ccw.length;
    addQuadOutward(
      mesh,
      { x: ccw[i].x, y: ccw[i].y, z: -thickness },
      { x: ccw[next].x, y: ccw[next].y, z: -thickness },
      { x: ccw[next].x, y: ccw[next].y, z: 0 },
      { x: ccw[i].x, y: ccw[i].y, z: 0 }
    );
  }
}

function buildRoomGeometries(rawRoom: RoomData, offsetX: number) {
  // Always align room so Datum Wall lies strictly along SketchUp Red Axis (+X, 0°)
  const room = alignRoomToDatumAxis(rawRoom);
  const ceilH = room.ceilingHeight || 2700;
  // Screen (x, y) -> SketchUp Z-up (x + offsetX, -y, z)
  const to3D = (x: number, y: number) => ({ x: offsetX + x, y: -y });

  const safeBoxMesh = createMesh();
  const floorMesh = createMesh();
  const wallMesh = createMesh();
  const colMesh = createMesh();
  const beamMesh = createMesh();
  const curtainMesh = createMesh();
  const mepMesh = createMesh();

  // 00_KhungVuong_AnToan (thin 20mm guide frame at floor level for CNC 90° reference)
  const safeRect = computeSafeInnerRect90(room.vertices);
  if (safeRect && safeRect.width > 100 && safeRect.height > 100) {
    const t = 20;
    const { x, y, width: w, height: h } = safeRect;
    addPrism(safeBoxMesh, [to3D(x, y), to3D(x + w, y), to3D(x + w, y + t), to3D(x, y + t)], 0, 10);
    addPrism(safeBoxMesh, [to3D(x, y + h - t), to3D(x + w, y + h - t), to3D(x + w, y + h), to3D(x, y + h)], 0, 10);
    addPrism(safeBoxMesh, [to3D(x, y), to3D(x + t, y), to3D(x + t, y + h), to3D(x, y + h)], 0, 10);
    addPrism(safeBoxMesh, [to3D(x + w - t, y), to3D(x + w, y), to3D(x + w, y + h), to3D(x + w - t, y + h)], 0, 10);
  }

  // 01_San (traces curved walls smoothly)
  const floorContour = getRoomInnerContourPoints(room, 16);
  addFloorPolygon(
    floorMesh,
    (floorContour.length >= 3 ? floorContour : room.vertices).map((v) => to3D(v.x, v.y)),
    120
  );

  // 02_Tuong (straight & curved walls with clean cutouts for openings!)
  room.walls.forEach((wall, idx) => {
    const ends = getWallVertices(room, wall);
    if (!ends) return;
    const wLen = getWallLengthMm(room, wall);
    const u = getWallUnitVector(ends.start, ends.end);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    const arc = isWallCurved(wall) ? getWallArcGeometry(room, wall) : null;

    const addCurvedWallSpan = (sOff: number, eOff: number, z0: number, z1: number) => {
      if (!arc || eOff <= sOff || z1 <= z0) return;
      const fracSpan = (eOff - sOff) / Math.max(1, arc.arcLength);
      const totalSegs = Math.max(12, Math.min(36, Math.round((arc.sweepRad / Math.PI) * 24)));
      const subSegs = Math.max(2, Math.round(totalSegs * fracSpan));
      for (let i = 0; i < subSegs; i++) {
        const d0 = sOff + ((eOff - sOff) * i) / subSegs;
        const d1 = sOff + ((eOff - sOff) * (i + 1)) / subSegs;
        const p0Info = getPointOnWall(room, wall, d0);
        const p1Info = getPointOnWall(room, wall, d1);
        if (!p0Info || !p1Info) continue;
        const p0 = p0Info.point;
        const p1 = p1Info.point;
        const p2 = {
          x: p1.x + p1Info.outwardNormal.x * wall.thickness,
          y: p1.y + p1Info.outwardNormal.y * wall.thickness,
        };
        const p3 = {
          x: p0.x + p0Info.outwardNormal.x * wall.thickness,
          y: p0.y + p0Info.outwardNormal.y * wall.thickness,
        };
        addPrism(wallMesh, [to3D(p0.x, p0.y), to3D(p1.x, p1.y), to3D(p2.x, p2.y), to3D(p3.x, p3.y)], z0, z1);
      }
    };

    if (wall.openings.length === 0) {
      if (arc) {
        addCurvedWallSpan(0, wLen, 0, ceilH);
      } else {
        const quad = computeOuterWallQuad(room, idx).map((p) => to3D(p.x, p.y));
        addPrism(wallMesh, quad, 0, ceilH);
      }
    } else {
      const sorted = [...wall.openings].sort((a, b) => a.offsetFromStart - b.offsetFromStart);
      const makeSegment = (sOff: number, eOff: number, z0: number, z1: number) => {
        if (eOff <= sOff || z1 <= z0) return;
        if (arc) {
          addCurvedWallSpan(sOff, eOff, z0, z1);
          return;
        }
        const p0 = { x: ends.start.x + u.x * sOff, y: ends.start.y + u.y * sOff };
        const p1 = { x: ends.start.x + u.x * eOff, y: ends.start.y + u.y * eOff };
        const p2 = { x: p1.x + outN.x * wall.thickness, y: p1.y + outN.y * wall.thickness };
        const p3 = { x: p0.x + outN.x * wall.thickness, y: p0.y + outN.y * wall.thickness };
        addPrism(wallMesh, [to3D(p0.x, p0.y), to3D(p1.x, p1.y), to3D(p2.x, p2.y), to3D(p3.x, p3.y)], z0, z1);
      };

      let cursor = 0;
      for (const op of sorted) {
        const s = Math.max(cursor, Math.min(wLen, op.offsetFromStart));
        const e = Math.max(s, Math.min(wLen, op.offsetFromStart + op.width));
        if (s > cursor) makeSegment(cursor, s, 0, ceilH);
        // Sill below window (C1)
        if (op.sillHeight > 0) makeSegment(s, e, 0, Math.min(ceilH, op.sillHeight));
        // Lintel above door/window
        const topOp = op.sillHeight + op.height;
        if (topOp < ceilH) makeSegment(s, e, topOp, ceilH);
        cursor = e;
      }
      if (cursor < wLen) makeSegment(cursor, wLen, 0, ceilH);
    }

    // 04_DamTran
    for (const b of wall.beams) {
      const p0 = { x: ends.start.x + u.x * b.offsetFromStart, y: ends.start.y + u.y * b.offsetFromStart };
      const p1 = { x: p0.x + u.x * b.length, y: p0.y + u.y * b.length };
      const p2 = { x: p1.x - outN.x * b.depth, y: p1.y - outN.y * b.depth };
      const p3 = { x: p0.x - outN.x * b.depth, y: p0.y - outN.y * b.depth };
      addPrism(beamMesh, [to3D(p0.x, p0.y), to3D(p1.x, p1.y), to3D(p2.x, p2.y), to3D(p3.x, p3.y)], ceilH - b.dropHeight, ceilH);
    }

    // 05_HopRem
    for (const cb of wall.curtainBoxes) {
      const p0 = { x: ends.start.x + u.x * cb.offsetFromStart, y: ends.start.y + u.y * cb.offsetFromStart };
      const p1 = { x: p0.x + u.x * cb.length, y: p0.y + u.y * cb.length };
      const p2 = { x: p1.x - outN.x * cb.width, y: p1.y - outN.y * cb.width };
      const p3 = { x: p0.x - outN.x * cb.width, y: p0.y - outN.y * cb.width };
      addPrism(curtainMesh, [to3D(p0.x, p0.y), to3D(p1.x, p1.y), to3D(p2.x, p2.y), to3D(p3.x, p3.y)], ceilH - cb.depth, ceilH);
    }

    // 06_MEP_Markers (small 80x80x40mm boxes on wall face — straight or curved)
    for (const pt of wall.mepPoints) {
      const ptInfo = getPointOnWall(room, wall, pt.offsetFromStart);
      const cx = ptInfo
        ? ptInfo.point.x - ptInfo.outwardNormal.x * 20
        : ends.start.x + u.x * pt.offsetFromStart - outN.x * 20;
      const cy = ptInfo
        ? ptInfo.point.y - ptInfo.outwardNormal.y * 20
        : ends.start.y + u.y * pt.offsetFromStart - outN.y * 20;
      addPrism(
        mepMesh,
        [to3D(cx - 40, cy - 40), to3D(cx + 40, cy - 40), to3D(cx + 40, cy + 40), to3D(cx - 40, cy + 40)],
        Math.max(0, pt.elevationZ - 40),
        pt.elevationZ + 40
      );
    }
  });

  // 06_MEP_Markers — Free interior / ceiling / floor MEP points
  for (const pt of room.mepPoints || []) {
    const z0 = Math.max(0, pt.elevationZ - 40);
    const z1 = Math.max(z0 + 40, pt.elevationZ + 40);
    addPrism(
      mepMesh,
      [to3D(pt.x - 45, pt.y - 45), to3D(pt.x + 45, pt.y - 45), to3D(pt.x + 45, pt.y + 45), to3D(pt.x - 45, pt.y + 45)],
      z0,
      z1
    );
  }

  // 03_Cot (rectangular prisms or 24-segment cylinders for round columns)
  for (const col of room.columns) {
    const rect = getColumnWorldRect(room, col);
    if (col.shape === 'round') {
      const center = to3D(rect.x + rect.w / 2, rect.y + rect.h / 2);
      addCylinder(colMesh, center.x, center.y, col.width / 2, 0, ceilH, 24);
    } else {
      addPrism(
        colMesh,
        [
          to3D(rect.x, rect.y),
          to3D(rect.x + rect.w, rect.y),
          to3D(rect.x + rect.w, rect.y + rect.h),
          to3D(rect.x, rect.y + rect.h),
        ],
        0,
        ceilH
      );
    }
  }

  return [
    { name: '00_KhungVuong_AnToan', mesh: safeBoxMesh },
    { name: '01_San', mesh: floorMesh },
    { name: '02_Tuong', mesh: wallMesh },
    { name: '03_Cot', mesh: colMesh },
    { name: '04_DamTran', mesh: beamMesh },
    { name: '05_HopRem', mesh: curtainMesh },
    { name: '06_MEP_Markers', mesh: mepMesh },
  ].filter((g) => g.mesh.triangles.length > 0);
}

export function exportRoomsToDae(
  project: ProjectData,
  scope: 'room' | 'project',
  activeRoomId: string
): string {
  const rooms =
    scope === 'project'
      ? project.rooms
      : project.rooms.filter((r) => r.roomId === activeRoomId);

  const geometriesXml: string[] = [];
  const nodesXml: string[] = [];

  let offsetX = 0;
  rooms.forEach((room, rIdx) => {
    if (room.vertices.length < 3) return;
    const groups = buildRoomGeometries(room, offsetX);
    const box = getBoundingBox(room.vertices);
    const roomPrefix = `Room_${rIdx + 1}`;

    for (const g of groups) {
      const geoId = `${roomPrefix}_${g.name}_geo`;
      const posId = `${geoId}_pos`;
      const vertId = `${geoId}_verts`;
      const count = g.mesh.positions.length;
      const triCount = g.mesh.triangles.length / 3;

      geometriesXml.push(`
    <geometry id="${geoId}" name="${roomPrefix}_${g.name}">
      <mesh>
        <source id="${posId}">
          <float_array id="${posId}_array" count="${count}">${g.mesh.positions.map((n) => Number(n.toFixed(2))).join(' ')}</float_array>
          <technique_common>
            <accessor source="#${posId}_array" count="${count / 3}" stride="3">
              <param name="X" type="float"/>
              <param name="Y" type="float"/>
              <param name="Z" type="float"/>
            </accessor>
          </technique_common>
        </source>
        <vertices id="${vertId}">
          <input semantic="POSITION" source="#${posId}"/>
        </vertices>
        <triangles count="${triCount}">
          <input semantic="VERTEX" source="#${vertId}" offset="0"/>
          <p>${g.mesh.triangles.join(' ')}</p>
        </triangles>
      </mesh>
    </geometry>`);

      nodesXml.push(`
      <node id="${roomPrefix}_${g.name}" name="${roomPrefix}_${g.name}" type="NODE">
        <instance_geometry url="#${geoId}"/>
      </node>`);
    }

    offsetX += box.width + 2000;
  });

  return `<?xml version="1.0" encoding="utf-8"?>
<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
  <asset>
    <contributor>
      <authoring_tool>Site-Survey Pro v1.4</authoring_tool>
    </contributor>
    <created>${new Date().toISOString()}</created>
    <modified>${new Date().toISOString()}</modified>
    <unit meter="0.001" name="millimeter"/>
    <up_axis>Z_UP</up_axis>
  </asset>
  <library_geometries>${geometriesXml.join('')}
  </library_geometries>
  <library_visual_scenes>
    <visual_scene id="SiteSurveyScene" name="SiteSurveyScene">${nodesXml.join('')}
    </visual_scene>
  </library_visual_scenes>
  <scene>
    <instance_visual_scene url="#SiteSurveyScene"/>
  </scene>
</COLLADA>`;
}
