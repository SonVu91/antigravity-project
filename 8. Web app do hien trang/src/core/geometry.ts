import { v4 as uuidv4 } from 'uuid';
import type { ColumnItem, ProjectData, RoomData, Vertex, Wall } from './schema';

export interface Point2D {
  x: number;
  y: number;
}

export function distanceMm(a: Point2D, b: Point2D): number {
  return Math.round(Math.hypot(b.x - a.x, b.y - a.y));
}

export function distanceFloat(a: Point2D, b: Point2D): number {
  return Math.hypot(b.x - a.x, b.y - a.y);
}

/**
 * Signed area in screen coordinates (+X right, +Y down).
 * Positive => Clockwise (CW) inner-face polygon.
 */
export function signedAreaScreen(points: Point2D[]): number {
  if (points.length < 3) return 0;
  let sum = 0;
  for (let i = 0; i < points.length; i++) {
    const p1 = points[i];
    const p2 = points[(i + 1) % points.length];
    sum += p1.x * p2.y - p2.x * p1.y;
  }
  return sum / 2;
}

/**
 * Ensure vertices follow clockwise (CW) winding in screen coordinates (+X right, +Y down),
 * so every wall's start -> end goes left-to-right when viewed from inside the room,
 * and outward normal is always (uy, -ux).
 */
export function ensureClockwise<T extends Point2D>(points: T[]): T[] {
  if (points.length < 3) return [...points];
  return signedAreaScreen(points) < 0 ? [...points].reverse() : [...points];
}

export function getWallVertices(room: RoomData, wall: Wall): { start: Vertex; end: Vertex } | null {
  const start = room.vertices.find((v) => v.id === wall.startVertexId);
  const end = room.vertices.find((v) => v.id === wall.endVertexId);
  if (!start || !end) return null;
  return { start, end };
}

export function getWallLengthMm(room: RoomData, wall: Wall): number {
  const ends = getWallVertices(room, wall);
  if (!ends) return 0;
  return distanceMm(ends.start, ends.end);
}

/**
 * Outward unit normal for a CW inner-face wall in screen coordinates (+X right, +Y down).
 */
export function getWallOutwardNormal(start: Point2D, end: Point2D): Point2D {
  const len = Math.hypot(end.x - start.x, end.y - start.y);
  if (len < 1e-6) return { x: 0, y: -1 };
  const ux = (end.x - start.x) / len;
  const uy = (end.y - start.y) / len;
  return { x: uy === 0 ? 0 : uy, y: ux === 0 ? 0 : -ux };
}

export function getWallUnitVector(start: Point2D, end: Point2D): Point2D {
  const len = Math.hypot(end.x - start.x, end.y - start.y);
  if (len < 1e-6) return { x: 1, y: 0 };
  return { x: (end.x - start.x) / len, y: (end.y - start.y) / len };
}

/**
 * Intersect two infinite lines defined by (p1, d1) and (p2, d2).
 */
function intersectLines(p1: Point2D, d1: Point2D, p2: Point2D, d2: Point2D): Point2D | null {
  const cross = d1.x * d2.y - d1.y * d2.x;
  if (Math.abs(cross) < 1e-5) return null;
  const dx = p2.x - p1.x;
  const dy = p2.y - p1.y;
  const t = (dx * d2.y - dy * d2.x) / cross;
  return { x: p1.x + t * d1.x, y: p1.y + t * d1.y };
}

/**
 * Computes the 4-corner polygon (in mm) of a wall pushed OUTWARD by its thickness,
 * mitered cleanly with adjacent walls so 2D, DXF, and SketchUp have 0mm gaps.
 */
export function computeOuterWallQuad(room: RoomData, wallIndex: number): Point2D[] {
  const n = room.walls.length;
  if (n < 3) return [];
  const wall = room.walls[wallIndex];
  const prevWall = room.walls[(wallIndex - 1 + n) % n];
  const nextWall = room.walls[(wallIndex + 1) % n];

  const curEnds = getWallVertices(room, wall);
  const prevEnds = getWallVertices(room, prevWall);
  const nextEnds = getWallVertices(room, nextWall);
  if (!curEnds || !prevEnds || !nextEnds) return [];

  const curN = getWallOutwardNormal(curEnds.start, curEnds.end);
  const curU = getWallUnitVector(curEnds.start, curEnds.end);
  const curOutStart = {
    x: curEnds.start.x + curN.x * wall.thickness,
    y: curEnds.start.y + curN.y * wall.thickness,
  };
  const curOutEnd = {
    x: curEnds.end.x + curN.x * wall.thickness,
    y: curEnds.end.y + curN.y * wall.thickness,
  };

  const prevN = getWallOutwardNormal(prevEnds.start, prevEnds.end);
  const prevU = getWallUnitVector(prevEnds.start, prevEnds.end);
  const prevOutEnd = {
    x: prevEnds.end.x + prevN.x * prevWall.thickness,
    y: prevEnds.end.y + prevN.y * prevWall.thickness,
  };

  const nextN = getWallOutwardNormal(nextEnds.start, nextEnds.end);
  const nextU = getWallUnitVector(nextEnds.start, nextEnds.end);
  const nextOutStart = {
    x: nextEnds.start.x + nextN.x * nextWall.thickness,
    y: nextEnds.start.y + nextN.y * nextWall.thickness,
  };

  const miterStart = intersectLines(prevOutEnd, prevU, curOutStart, curU) ?? curOutStart;
  const miterEnd = intersectLines(curOutEnd, curU, nextOutStart, nextU) ?? curOutEnd;

  // Guard extreme miters on very sharp acute angles
  const maxMiter = Math.max(wall.thickness, prevWall.thickness, nextWall.thickness) * 3;
  const safeStart =
    distanceFloat(miterStart, curEnds.start) > maxMiter ? curOutStart : miterStart;
  const safeEnd =
    distanceFloat(miterEnd, curEnds.end) > maxMiter ? curOutEnd : miterEnd;

  return [
    { x: curEnds.start.x, y: curEnds.start.y },
    { x: curEnds.end.x, y: curEnds.end.y },
    safeEnd,
    safeStart,
  ];
}

/**
 * Net interior area in square meters (m²), subtracting columns/shafts inside the room.
 */
export function computeRoomNetAreaM2(room: RoomData): number {
  const grossMm2 = Math.abs(signedAreaScreen(room.vertices));
  let columnDeductionMm2 = 0;
  for (const col of room.columns) {
    columnDeductionMm2 += col.width * col.depth;
  }
  const netMm2 = Math.max(0, grossMm2 - columnDeductionMm2);
  return Math.round((netMm2 / 1_000_000) * 100) / 100;
}

export function computeRoomCentroid(vertices: Point2D[]): Point2D {
  if (vertices.length === 0) return { x: 0, y: 0 };
  let area = 0;
  let cx = 0;
  let cy = 0;
  for (let i = 0; i < vertices.length; i++) {
    const p1 = vertices[i];
    const p2 = vertices[(i + 1) % vertices.length];
    const cross = p1.x * p2.y - p2.x * p1.y;
    area += cross;
    cx += (p1.x + p2.x) * cross;
    cy += (p1.y + p2.y) * cross;
  }
  area *= 0.5;
  if (Math.abs(area) < 1e-3) {
    const sx = vertices.reduce((acc, p) => acc + p.x, 0) / vertices.length;
    const sy = vertices.reduce((acc, p) => acc + p.y, 0) / vertices.length;
    return { x: sx, y: sy };
  }
  return { x: cx / (6 * area), y: cy / (6 * area) };
}

export function getBoundingBox(points: Point2D[]): {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
  width: number;
  height: number;
} {
  if (points.length === 0) {
    return { minX: 0, minY: 0, maxX: 0, maxY: 0, width: 0, height: 0 };
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const p of points) {
    if (p.x < minX) minX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.x > maxX) maxX = p.x;
    if (p.y > maxY) maxY = p.y;
  }
  return { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY };
}

// --- Ramer-Douglas-Peucker simplification ---
function perpendicularDistance(point: Point2D, lineStart: Point2D, lineEnd: Point2D): number {
  const dx = lineEnd.x - lineStart.x;
  const dy = lineEnd.y - lineStart.y;
  const lenSq = dx * dx + dy * dy;
  if (lenSq < 1e-6) return distanceFloat(point, lineStart);
  const t = Math.max(0, Math.min(1, ((point.x - lineStart.x) * dx + (point.y - lineStart.y) * dy) / lenSq));
  const projX = lineStart.x + t * dx;
  const projY = lineStart.y + t * dy;
  return Math.hypot(point.x - projX, point.y - projY);
}

export function simplifyRDP(points: Point2D[], epsilon: number): Point2D[] {
  if (points.length <= 2) return [...points];
  let maxDist = 0;
  let index = 0;
  const end = points.length - 1;
  for (let i = 1; i < end; i++) {
    const dist = perpendicularDistance(points[i], points[0], points[end]);
    if (dist > maxDist) {
      maxDist = dist;
      index = i;
    }
  }
  if (maxDist > epsilon) {
    const left = simplifyRDP(points.slice(0, index + 1), epsilon);
    const right = simplifyRDP(points.slice(index), epsilon);
    return [...left.slice(0, -1), ...right];
  }
  return [points[0], points[end]];
}

/**
 * Converts a raw freehand stroke (in mm) into a clean closed CW polygon.
 * When freeAngleMode is false, segments within snapAngleDeg (default 15°) of H/V are snapped
 * to exact 90° and closed cleanly at 0mm.
 */
export function freehandToPolygon(
  rawPoints: Point2D[],
  options: { freeAngleMode?: boolean; snapAngleDeg?: number; roundGridMm?: number } = {}
): Vertex[] {
  const { freeAngleMode = false, snapAngleDeg = 15, roundGridMm = 50 } = options;
  if (rawPoints.length < 3) return [];

  const bbox = getBoundingBox(rawPoints);
  const diag = Math.hypot(bbox.width, bbox.height);
  if (diag < 200) return [];

  const epsilon = Math.max(80, diag * 0.035);
  let pts = simplifyRDP(rawPoints, epsilon);

  // Drop closing duplicate if near start
  if (pts.length > 3 && distanceFloat(pts[0], pts[pts.length - 1]) < Math.max(250, diag * 0.12)) {
    pts = pts.slice(0, -1);
  }
  if (pts.length < 3) return [];

  if (!freeAngleMode) {
    const snapRad = (snapAngleDeg * Math.PI) / 180;
    const snapped: Point2D[] = [{ ...pts[0] }];
    for (let i = 1; i < pts.length; i++) {
      const prev = snapped[snapped.length - 1];
      const cur = pts[i];
      const dx = cur.x - prev.x;
      const dy = cur.y - prev.y;
      const angle = Math.atan2(dy, dx);
      // Distance to nearest multiple of PI/2
      const nearestRight = Math.round(angle / (Math.PI / 2)) * (Math.PI / 2);
      if (Math.abs(angle - nearestRight) <= snapRad) {
        const isHorizontal = Math.abs(Math.cos(nearestRight)) > 0.5;
        if (isHorizontal) {
          snapped.push({ x: cur.x, y: prev.y });
        } else {
          snapped.push({ x: prev.x, y: cur.y });
        }
      } else {
        snapped.push({ ...cur });
      }
    }

    // Close cleanly if the closing edge is near horizontal or vertical
    if (snapped.length >= 4) {
      const first = snapped[0];
      const last = snapped[snapped.length - 1];
      const prevLast = snapped[snapped.length - 2];
      const dx = first.x - last.x;
      const dy = first.y - last.y;
      const closeAngle = Math.atan2(dy, dx);
      const nearestRight = Math.round(closeAngle / (Math.PI / 2)) * (Math.PI / 2);
      if (Math.abs(closeAngle - nearestRight) <= snapRad) {
        const isClosingHorizontal = Math.abs(Math.cos(nearestRight)) > 0.5;
        if (isClosingHorizontal) {
          last.y = first.y;
          // Keep prevLast->last orthogonal if it was vertical
          if (Math.abs(last.x - prevLast.x) < 1) {
            // already vertical
          }
        } else {
          last.x = first.x;
        }
      }
    }
    pts = snapped;
  }

  // Merge collinear consecutive vertices
  const cleaned: Point2D[] = [];
  for (let i = 0; i < pts.length; i++) {
    const prev = pts[(i - 1 + pts.length) % pts.length];
    const cur = pts[i];
    const next = pts[(i + 1) % pts.length];
    if (distanceFloat(prev, cur) < 50) continue;
    const v1x = cur.x - prev.x;
    const v1y = cur.y - prev.y;
    const v2x = next.x - cur.x;
    const v2y = next.y - cur.y;
    const cross = Math.abs(v1x * v2y - v1y * v2x);
    const lenProd = Math.hypot(v1x, v1y) * Math.hypot(v2x, v2y);
    if (lenProd > 0 && cross / lenProd < 0.02) {
      continue; // collinear
    }
    cleaned.push(cur);
  }

  if (cleaned.length < 3) return [];

  // Normalize origin to (0, 0) & round to grid
  const cw = ensureClockwise(cleaned);
  const box = getBoundingBox(cw);
  return cw.map((p) => ({
    id: uuidv4(),
    x: Math.round((p.x - box.minX) / roundGridMm) * roundGridMm,
    y: Math.round((p.y - box.minY) / roundGridMm) * roundGridMm,
  }));
}

/**
 * Snaps a candidate point during click-by-click Polyline room drawing.
 * - Rounds to roundGridMm (default 50mm).
 * - When freeAngleMode is false, locks to exact horizontal or vertical relative to `prev`,
 *   and also snaps to align with `firstPt.x` / `firstPt.y` within `alignTolMm` for effortless 90° closure.
 */
export function snapPolylinePoint(
  prev: Point2D | null,
  rawPt: Point2D,
  firstPt: Point2D | null = null,
  options: { freeAngleMode?: boolean; roundGridMm?: number; alignTolMm?: number } = {}
): { point: Point2D; alignedAxis?: 'x' | 'y' } {
  const { freeAngleMode = false, roundGridMm = 50, alignTolMm = 200 } = options;
  const round = (v: number) => Math.round(v / roundGridMm) * roundGridMm;

  if (!prev) {
    return { point: { x: round(rawPt.x), y: round(rawPt.y) } };
  }

  let x = round(rawPt.x);
  let y = round(rawPt.y);
  let alignedAxis: 'x' | 'y' | undefined;

  if (!freeAngleMode) {
    const dx = Math.abs(rawPt.x - prev.x);
    const dy = Math.abs(rawPt.y - prev.y);
    if (dx >= dy) {
      y = prev.y;
      if (firstPt && Math.abs(x - firstPt.x) <= alignTolMm) {
        x = firstPt.x;
        alignedAxis = 'x';
      }
    } else {
      x = prev.x;
      if (firstPt && Math.abs(y - firstPt.y) <= alignTolMm) {
        y = firstPt.y;
        alignedAxis = 'y';
      }
    }
  } else if (firstPt) {
    if (Math.abs(x - firstPt.x) <= alignTolMm / 2) {
      x = firstPt.x;
      alignedAxis = 'x';
    } else if (Math.abs(y - firstPt.y) <= alignTolMm / 2) {
      y = firstPt.y;
      alignedAxis = 'y';
    }
  }

  return { point: { x, y }, alignedAxis };
}

/**
 * Converts user-placed Polyline vertices into a clean closed CW room polygon.
 * Merges duplicate/collinear vertices, snaps near-orthogonal closing edge when ortho mode is active,
 * normalizes origin to (0, 0), and enforces minimum polygon size.
 */
export function finalizePolylineToPolygon(
  points: Point2D[],
  options: { freeAngleMode?: boolean; snapAngleDeg?: number; roundGridMm?: number } = {}
): Vertex[] {
  const { freeAngleMode = false, snapAngleDeg = 15, roundGridMm = 50 } = options;
  if (points.length < 3) return [];

  const pts = points.map((p) => ({ ...p }));

  // Drop closing duplicate if last point equals/nearly equals first
  if (pts.length > 3 && distanceFloat(pts[0], pts[pts.length - 1]) < 50) {
    pts.pop();
  }
  if (pts.length < 3) return [];

  // Cleanly align closing edge if ortho mode is on and closing edge is within snapAngleDeg of H/V
  if (!freeAngleMode && pts.length >= 4) {
    const first = pts[0];
    const last = pts[pts.length - 1];
    const prevLast = pts[pts.length - 2];
    const dx = first.x - last.x;
    const dy = first.y - last.y;
    const closeAngle = Math.atan2(dy, dx);
    const nearestRight = Math.round(closeAngle / (Math.PI / 2)) * (Math.PI / 2);
    const snapRad = (snapAngleDeg * Math.PI) / 180;
    if (Math.abs(closeAngle - nearestRight) <= snapRad) {
      const isClosingHorizontal = Math.abs(Math.cos(nearestRight)) > 0.5;
      if (isClosingHorizontal && Math.abs(last.x - prevLast.x) < 1) {
        last.y = first.y;
      } else if (!isClosingHorizontal && Math.abs(last.y - prevLast.y) < 1) {
        last.x = first.x;
      }
    }
  }

  // Merge consecutive duplicate/collinear vertices
  const cleaned: Point2D[] = [];
  for (let i = 0; i < pts.length; i++) {
    const prev = pts[(i - 1 + pts.length) % pts.length];
    const cur = pts[i];
    const next = pts[(i + 1) % pts.length];
    if (distanceFloat(prev, cur) < 50) continue;
    const v1x = cur.x - prev.x;
    const v1y = cur.y - prev.y;
    const v2x = next.x - cur.x;
    const v2y = next.y - cur.y;
    const cross = Math.abs(v1x * v2y - v1y * v2x);
    const lenProd = Math.hypot(v1x, v1y) * Math.hypot(v2x, v2y);
    if (lenProd > 0 && cross / lenProd < 0.02) {
      continue;
    }
    cleaned.push(cur);
  }

  if (cleaned.length < 3) return [];
  const bbox = getBoundingBox(cleaned);
  if (Math.hypot(bbox.width, bbox.height) < 200) return [];
  if (Math.abs(signedAreaScreen(cleaned)) < 10_000) return [];

  const cw = ensureClockwise(cleaned);
  // Rotate vertex order so Wall A always starts at the top-left corner (min y, then min x)
  let topLeftIdx = 0;
  for (let i = 1; i < cw.length; i++) {
    if (
      cw[i].y < cw[topLeftIdx].y - 1 ||
      (Math.abs(cw[i].y - cw[topLeftIdx].y) <= 1 && cw[i].x < cw[topLeftIdx].x)
    ) {
      topLeftIdx = i;
    }
  }
  const rotated = [...cw.slice(topLeftIdx), ...cw.slice(0, topLeftIdx)];
  const cwBox = getBoundingBox(rotated);
  return rotated.map((p) => ({
    id: uuidv4(),
    x: Math.round((p.x - cwBox.minX) / roundGridMm) * roundGridMm,
    y: Math.round((p.y - cwBox.minY) / roundGridMm) * roundGridMm,
  }));
}

// --- Self-intersection check ---
function ccw(a: Point2D, b: Point2D, c: Point2D): number {
  return (c.y - a.y) * (b.x - a.x) - (b.y - a.y) * (c.x - a.x);
}

export function segmentsStrictlyIntersect(a: Point2D, b: Point2D, c: Point2D, d: Point2D): boolean {
  const d1 = ccw(a, b, c);
  const d2 = ccw(a, b, d);
  const d3 = ccw(c, d, a);
  const d4 = ccw(c, d, b);
  return ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0));
}

export function isPolygonSelfIntersecting(vertices: Point2D[]): boolean {
  const n = vertices.length;
  if (n < 4) return false;
  for (let i = 0; i < n; i++) {
    const a = vertices[i];
    const b = vertices[(i + 1) % n];
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue; // adjacent
      const c = vertices[j];
      const d = vertices[(j + 1) % n];
      if (segmentsStrictlyIntersect(a, b, c, d)) return true;
    }
  }
  return false;
}

export interface WallDetailSegment {
  start: number;
  end: number;
  length: number;
  kind: 'wall' | 'door' | 'window' | 'column';
  itemId?: string;
  /** For 'wall' gap segments: adjacent feature that can be shifted when user edits this segment */
  adjacentItemId?: string;
  adjacentItemKind?: 'door' | 'window' | 'column';
  adjacentSide?: 'before_item' | 'after_item';
}

/**
 * Computes the inner detail dimension chain along a wall (0 -> wallLen),
 * breaking at every door, window, and column attached to this wall,
 * with item references so clicking any detail dim opens Keypad editing directly.
 */
export function computeWallDetailSegments(room: RoomData, wall: Wall): WallDetailSegment[] {
  const wallLen = getWallLengthMm(room, wall);
  if (wallLen <= 0) return [];

  const features: { id: string; start: number; end: number; kind: 'door' | 'window' | 'column' }[] = [];
  for (const op of wall.openings) {
    const s = Math.max(0, Math.min(wallLen, Math.round(op.offsetFromStart)));
    const e = Math.max(s, Math.min(wallLen, Math.round(op.offsetFromStart + op.width)));
    if (e > s) features.push({ id: op.id, start: s, end: e, kind: op.type });
  }
  for (const col of room.columns) {
    if (col.attachedWallId === wall.id && col.offsetFromStart !== undefined) {
      const s = Math.max(0, Math.min(wallLen, Math.round(col.offsetFromStart)));
      const e = Math.max(s, Math.min(wallLen, Math.round(col.offsetFromStart + col.width)));
      if (e > s) features.push({ id: col.id, start: s, end: e, kind: 'column' });
    }
  }

  if (features.length === 0) return [];

  features.sort((a, b) => a.start - b.start);

  const segments: WallDetailSegment[] = [];
  let cursor = 0;
  for (let i = 0; i < features.length; i++) {
    const f = features[i];
    if (f.start > cursor) {
      segments.push({
        start: cursor,
        end: f.start,
        length: f.start - cursor,
        kind: 'wall',
        adjacentItemId: f.id,
        adjacentItemKind: f.kind,
        adjacentSide: 'before_item',
      });
    }
    const segStart = Math.max(cursor, f.start);
    if (f.end > segStart) {
      segments.push({
        start: segStart,
        end: f.end,
        length: f.end - segStart,
        kind: f.kind,
        itemId: f.id,
      });
      cursor = f.end;
    }
  }
  if (cursor < wallLen) {
    const lastF = features[features.length - 1];
    segments.push({
      start: cursor,
      end: wallLen,
      length: wallLen - cursor,
      kind: 'wall',
      adjacentItemId: lastF.id,
      adjacentItemKind: lastF.kind,
      adjacentSide: 'after_item',
    });
  }
  return segments;
}

export interface WorldRect {
  x: number;
  y: number;
  w: number;
  h: number;
  corners: Point2D[];
}

/**
 * Computes the exact 0mm world rectangle & 4 corners for a column/shaft.
 * - If attachedWallId is set: col.width = width along wall, col.depth = protrusion into room,
 *   col.offsetFromStart = distance from wall's start vertex -> always flush 0mm against inner wall face!
 * - If freestanding: uses col.x, col.y, col.width (X), col.depth (Y) directly.
 */
export function getColumnWorldRect(room: RoomData, col: ColumnItem): WorldRect {
  if (col.attachedWallId) {
    const wall = room.walls.find((w) => w.id === col.attachedWallId);
    const ends = wall ? getWallVertices(room, wall) : null;
    if (wall && ends) {
      const u = getWallUnitVector(ends.start, ends.end);
      const outN = getWallOutwardNormal(ends.start, ends.end);
      const inN = { x: -outN.x, y: -outN.y };
      const off = col.offsetFromStart ?? 0;

      const p0 = { x: ends.start.x + u.x * off, y: ends.start.y + u.y * off };
      const p1 = { x: p0.x + u.x * col.width, y: p0.y + u.y * col.width };
      const p2 = { x: p1.x + inN.x * col.depth, y: p1.y + inN.y * col.depth };
      const p3 = { x: p0.x + inN.x * col.depth, y: p0.y + inN.y * col.depth };
      const box = getBoundingBox([p0, p1, p2, p3]);
      return {
        x: Math.round(box.minX),
        y: Math.round(box.minY),
        w: Math.round(box.width),
        h: Math.round(box.height),
        corners: [p0, p1, p2, p3],
      };
    }
  }

  const p0 = { x: col.x, y: col.y };
  const p1 = { x: col.x + col.width, y: col.y };
  const p2 = { x: col.x + col.width, y: col.y + col.depth };
  const p3 = { x: col.x, y: col.y + col.depth };
  return { x: col.x, y: col.y, w: col.width, h: col.depth, corners: [p0, p1, p2, p3] };
}

/**
 * Snaps a column point (center or top-left) to the nearest wall inner face if within thresholdMm.
 * Returns updated ColumnItem fields (attachedWallId, offsetFromStart, x, y).
 */
export function snapColumnToNearestWall(
  room: RoomData,
  pointMm: Point2D,
  colWidth: number,
  colDepth: number,
  thresholdMm = 500
): { attachedWallId?: string; offsetFromStart?: number; x: number; y: number } {
  let bestWallId: string | undefined;
  let bestDist = thresholdMm;
  let bestOffset = 0;

  for (const wall of room.walls) {
    const ends = getWallVertices(room, wall);
    if (!ends) continue;
    const wLen = getWallLengthMm(room, wall);
    if (wLen < 100) continue;

    const u = getWallUnitVector(ends.start, ends.end);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    const inN = { x: -outN.x, y: -outN.y };

    const relX = pointMm.x - ends.start.x;
    const relY = pointMm.y - ends.start.y;
    const along = relX * u.x + relY * u.y;
    const inwardDist = relX * inN.x + relY * inN.y;

    if (along >= -200 && along <= wLen + 200 && inwardDist >= -150 && Math.abs(inwardDist) < bestDist) {
      bestDist = Math.abs(inwardDist);
      bestWallId = wall.id;
      let rawOff = Math.round(along - colWidth / 2);
      // Corner magnetic snap within 250mm
      if (rawOff < 250) rawOff = 0;
      else if (wLen - (rawOff + colWidth) < 250) rawOff = Math.max(0, wLen - colWidth);
      bestOffset = Math.max(0, Math.min(Math.max(0, wLen - colWidth), Math.round(rawOff / 10) * 10));
    }
  }

  if (bestWallId) {
    const tempCol: ColumnItem = {
      id: 'tmp',
      kind: 'column',
      x: 0,
      y: 0,
      width: colWidth,
      depth: colDepth,
      rotationDeg: 0,
      attachedWallId: bestWallId,
      offsetFromStart: bestOffset,
      label: '',
    };
    const rect = getColumnWorldRect(room, tempCol);
    return {
      attachedWallId: bestWallId,
      offsetFromStart: bestOffset,
      x: rect.x,
      y: rect.y,
    };
  }

  return {
    attachedWallId: undefined,
    offsetFromStart: undefined,
    x: Math.round((pointMm.x - colWidth / 2) / 10) * 10,
    y: Math.round((pointMm.y - colDepth / 2) / 10) * 10,
  };
}

export interface ColumnRayHit {
  origin: Point2D;
  hit: Point2D;
  distanceMm: number;
}

export interface ColumnFourWayRays {
  left: ColumnRayHit | null;
  right: ColumnRayHit | null;
  top: ColumnRayHit | null;
  bottom: ColumnRayHit | null;
}

function rayIntersectSegment(
  origin: Point2D,
  dir: Point2D,
  a: Point2D,
  b: Point2D
): { t: number; point: Point2D } | null {
  const vx = b.x - a.x;
  const vy = b.y - a.y;
  const denom = dir.x * vy - dir.y * vx;
  if (Math.abs(denom) < 1e-6) return null;
  const dx = a.x - origin.x;
  const dy = a.y - origin.y;
  const t = (dx * vy - dy * vx) / denom;
  const u = (dx * dir.y - dy * dir.x) / denom;
  if (t >= -1e-3 && u >= -1e-4 && u <= 1 + 1e-4) {
    const safeT = Math.max(0, t);
    return {
      t: safeT,
      point: { x: origin.x + dir.x * safeT, y: origin.y + dir.y * safeT },
    };
  }
  return null;
}

/**
 * Casts 4 perpendicular laser rays (left, right, top, bottom) from the 4 faces
 * of a freestanding column to the nearest room wall or other column obstacle.
 */
export function computeColumnFourWayRays(room: RoomData, col: ColumnItem): ColumnFourWayRays {
  const rect = getColumnWorldRect(room, col);
  const segments: [Point2D, Point2D][] = [];

  for (const wall of room.walls) {
    const ends = getWallVertices(room, wall);
    if (ends) segments.push([ends.start, ends.end]);
  }
  for (const other of room.columns) {
    if (other.id === col.id) continue;
    const oRect = getColumnWorldRect(room, other);
    const c = oRect.corners;
    for (let i = 0; i < 4; i++) {
      segments.push([c[i], c[(i + 1) % 4]]);
    }
  }

  const cast = (origin: Point2D, dir: Point2D): ColumnRayHit | null => {
    let bestT = Infinity;
    let bestHit: Point2D | null = null;
    for (const [a, b] of segments) {
      const res = rayIntersectSegment(origin, dir, a, b);
      if (res && res.t < bestT) {
        bestT = res.t;
        bestHit = res.point;
      }
    }
    if (!bestHit || !Number.isFinite(bestT)) return null;
    return {
      origin,
      hit: { x: Math.round(bestHit.x), y: Math.round(bestHit.y) },
      distanceMm: Math.round(bestT),
    };
  };

  const midY = rect.y + rect.h / 2;
  const midX = rect.x + rect.w / 2;

  return {
    left: cast({ x: rect.x, y: midY }, { x: -1, y: 0 }),
    right: cast({ x: rect.x + rect.w, y: midY }, { x: 1, y: 0 }),
    top: cast({ x: midX, y: rect.y }, { x: 0, y: -1 }),
    bottom: cast({ x: midX, y: rect.y + rect.h }, { x: 0, y: 1 }),
  };
}

/**
 * Casts 4 perpendicular laser rays (left, right, top, bottom) from a point (e.g. freestanding MEP point)
 * to the nearest room wall or column obstacle.
 */
export function computePointFourWayRays(room: RoomData, pt: Point2D): ColumnFourWayRays {
  const segments: [Point2D, Point2D][] = [];
  for (const wall of room.walls) {
    const ends = getWallVertices(room, wall);
    if (ends) segments.push([ends.start, ends.end]);
  }
  for (const col of room.columns) {
    const oRect = getColumnWorldRect(room, col);
    const c = oRect.corners;
    for (let i = 0; i < 4; i++) {
      segments.push([c[i], c[(i + 1) % 4]]);
    }
  }

  const cast = (dir: Point2D): ColumnRayHit | null => {
    let bestT = Infinity;
    let bestHit: Point2D | null = null;
    for (const [a, b] of segments) {
      const res = rayIntersectSegment(pt, dir, a, b);
      if (res && res.t < bestT) {
        bestT = res.t;
        bestHit = res.point;
      }
    }
    if (!bestHit || !Number.isFinite(bestT)) return null;
    return {
      origin: pt,
      hit: { x: Math.round(bestHit.x), y: Math.round(bestHit.y) },
      distanceMm: Math.round(bestT),
    };
  };

  return {
    left: cast({ x: -1, y: 0 }),
    right: cast({ x: 1, y: 0 }),
    top: cast({ x: 0, y: -1 }),
    bottom: cast({ x: 0, y: 1 }),
  };
}

/**
 * Snaps a clicked/dragged MEP point (in world mm) to the nearest wall inner face
 * if within `inwardThresholdMm` (default 450mm inside, or up to wall.thickness + 220mm outside).
 * Otherwise returns free interior coordinates { x, y } so users can place ceiling lights / floor drains.
 */
export function snapMepToNearestWall(
  room: RoomData,
  pointMm: Point2D,
  inwardThresholdMm = 450
): { wallId?: string; offsetFromStart?: number; x: number; y: number } {
  let bestWallId: string | undefined;
  let bestDist = Infinity;
  let bestOffset = 0;

  for (const wall of room.walls) {
    const ends = getWallVertices(room, wall);
    if (!ends) continue;
    const wLen = getWallLengthMm(room, wall);
    if (wLen < 50) continue;

    const u = getWallUnitVector(ends.start, ends.end);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    const inN = { x: -outN.x, y: -outN.y };

    const relX = pointMm.x - ends.start.x;
    const relY = pointMm.y - ends.start.y;
    const along = relX * u.x + relY * u.y;
    const inwardDist = relX * inN.x + relY * inN.y; // >0 inside room, <0 outward into/beyond wall

    const maxOutward = wall.thickness + 220;
    if (
      along >= -180 &&
      along <= wLen + 180 &&
      inwardDist <= inwardThresholdMm &&
      inwardDist >= -maxOutward
    ) {
      const absDist = Math.abs(inwardDist);
      if (absDist < bestDist) {
        bestDist = absDist;
        bestWallId = wall.id;
        const clampedAlong = Math.max(0, Math.min(wLen, Math.round(along / 10) * 10));
        bestOffset = clampedAlong;
      }
    }
  }

  if (bestWallId) {
    const wall = room.walls.find((w) => w.id === bestWallId)!;
    const ends = getWallVertices(room, wall)!;
    const u = getWallUnitVector(ends.start, ends.end);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    return {
      wallId: bestWallId,
      offsetFromStart: bestOffset,
      x: Math.round(ends.start.x + u.x * bestOffset - outN.x * 90),
      y: Math.round(ends.start.y + u.y * bestOffset - outN.y * 90),
    };
  }

  return {
    wallId: undefined,
    offsetFromStart: undefined,
    x: Math.round(pointMm.x / 10) * 10,
    y: Math.round(pointMm.y / 10) * 10,
  };
}

/**
 * Computes interior angle (in degrees, 0..360) at each vertex of a CW polygon in screen coords.
 */
export function computeVertexAnglesDeg(vertices: Point2D[]): number[] {
  const n = vertices.length;
  if (n < 3) return [];
  const angles: number[] = [];
  for (let i = 0; i < n; i++) {
    const prev = vertices[(i - 1 + n) % n];
    const cur = vertices[i];
    const next = vertices[(i + 1) % n];
    const v1x = prev.x - cur.x;
    const v1y = prev.y - cur.y;
    const v2x = next.x - cur.x;
    const v2y = next.y - cur.y;
    const len1 = Math.hypot(v1x, v1y);
    const len2 = Math.hypot(v2x, v2y);
    if (len1 < 1e-6 || len2 < 1e-6) {
      angles.push(90);
      continue;
    }
    // For CW polygon in screen coords (+X right, +Y down):
    // Interior angle going from edge(cur->next) to edge(cur->prev) counter-clockwise
    const dot = (v1x * v2x + v1y * v2y) / (len1 * len2);
    const cross = v2x * v1y - v2y * v1x;
    let deg = (Math.acos(Math.max(-1, Math.min(1, dot))) * 180) / Math.PI;
    if (cross < 0) deg = 360 - deg;
    angles.push(Math.round(deg * 10) / 10);
  }
  return angles;
}

/**
 * Returns a copy of the room rigidly translated and rotated so that the Datum Wall
 * (room.datumWallId or first wall A) starts at (0,0) and lies EXACTLY along the +X axis (0°),
 * guaranteeing zero axis rotation when opened in SketchUp or AutoCAD.
 */
export function alignRoomToDatumAxis(room: RoomData): RoomData {
  if (room.vertices.length < 3 || room.walls.length === 0) return room;
  const datumWall =
    (room.datumWallId ? room.walls.find((w) => w.id === room.datumWallId) : undefined) ||
    room.walls[0];
  const ends = getWallVertices(room, datumWall);
  if (!ends) return room;

  const theta = Math.atan2(ends.end.y - ends.start.y, ends.end.x - ends.start.x);
  const cos = Math.cos(-theta);
  const sin = Math.sin(-theta);
  const ox = ends.start.x;
  const oy = ends.start.y;

  const xform = (p: Point2D): Point2D => {
    const dx = p.x - ox;
    const dy = p.y - oy;
    return {
      x: Math.round((dx * cos - dy * sin) * 10) / 10,
      y: Math.round((dx * sin + dy * cos) * 10) / 10,
    };
  };

  const nextVertices = room.vertices.map((v) => ({ ...v, ...xform(v) }));
  const nextFloorLevels = room.floorLevels.map((fl) => ({ ...fl, ...xform(fl) }));
  const nextColumns = room.columns.map((c) => {
    if (c.attachedWallId) return { ...c };
    const p = xform({ x: c.x, y: c.y });
    return { ...c, x: Math.round(p.x), y: Math.round(p.y) };
  });
  const nextRoomMep = (room.mepPoints || []).map((m) => {
    const p = xform({ x: m.x, y: m.y });
    return { ...m, x: Math.round(p.x), y: Math.round(p.y) };
  });

  return {
    ...room,
    vertices: nextVertices,
    floorLevels: nextFloorLevels,
    columns: nextColumns,
    mepPoints: nextRoomMep,
  };
}

export interface SafeInnerRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * Computes the largest axis-aligned 90° rectangle strictly inscribed inside a polygon
 * (the "Safe Inner Box" for CNC furniture layout when walls are skewed/non-orthogonal).
 */
export function computeSafeInnerRect90(vertices: Point2D[]): SafeInnerRect | null {
  if (vertices.length < 3) return null;
  const box = getBoundingBox(vertices);
  if (box.width < 100 || box.height < 100) return null;

  // Compute horizontal interior interval [xMin, xMax] at a given y using scanline intersections
  const getHorizontalSpan = (y: number): [number, number] | null => {
    const xs: number[] = [];
    const n = vertices.length;
    for (let i = 0; i < n; i++) {
      const a = vertices[i];
      const b = vertices[(i + 1) % n];
      if ((a.y <= y && b.y > y) || (b.y <= y && a.y > y)) {
        const t = (y - a.y) / (b.y - a.y);
        xs.push(a.x + t * (b.x - a.x));
      }
    }
    if (xs.length < 2) return null;
    xs.sort((u, v) => u - v);
    // Find widest interior span (even-odd pairs)
    let bestSpan: [number, number] = [xs[0], xs[1]];
    for (let i = 0; i + 1 < xs.length; i += 2) {
      if (xs[i + 1] - xs[i] > bestSpan[1] - bestSpan[0]) {
        bestSpan = [xs[i], xs[i + 1]];
      }
    }
    return bestSpan;
  };

  // Sample 24 Y-levels across the polygon height
  const steps = 24;
  const eps = 1;
  const ys: number[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    ys.push(box.minY + eps + t * (box.height - 2 * eps));
  }

  const spans = ys.map((y) => ({ y, span: getHorizontalSpan(y) })).filter((s) => s.span !== null) as {
    y: number;
    span: [number, number];
  }[];
  if (spans.length < 2) return null;

  let bestArea = 0;
  let bestRect: SafeInnerRect | null = null;

  for (let i = 0; i < spans.length; i++) {
    let minX = -Infinity;
    let maxX = Infinity;
    for (let j = i; j < spans.length; j++) {
      minX = Math.max(minX, spans[j].span[0]);
      maxX = Math.min(maxX, spans[j].span[1]);
      if (maxX <= minX) break;
      if (j > i) {
        const w = maxX - minX;
        const h = spans[j].y - spans[i].y;
        const area = w * h;
        if (area > bestArea) {
          bestArea = area;
          bestRect = {
            x: Math.round(minX),
            y: Math.round(spans[i].y - eps),
            width: Math.round(w),
            height: Math.round(h + 2 * eps),
          };
        }
      }
    }
  }

  return bestRect;
}

export type GeometryDisplayMode = 'ortho' | 'skew';

/**
 * Non-destructively derives a clean 90° orthogonalized view of a room when mode === 'ortho',
 * preserving every wall's real skewed length in `measuredTotal` so discrepancy badges
 * like `4200 [Đo: 5000 | +800]` appear cleanly without losing any real-world measurement.
 * When mode === 'skew', returns the original room untouched.
 */
export function getRoomForDisplayMode(room: RoomData, mode: GeometryDisplayMode): RoomData {
  if (mode === 'skew' || room.vertices.length < 3) return room;

  const angles = computeVertexAnglesDeg(room.vertices);
  const alreadyOrtho = angles.every(
    (deg) => Math.abs(deg - 90) <= 0.2 || Math.abs(deg - 270) <= 0.2
  );
  if (alreadyOrtho) return room;

  // Record each wall's true skewed/measured length before orthogonalizing
  const trueMeasuredByWall = new Map<string, number>();
  for (const w of room.walls) {
    const geomLen = getWallLengthMm(room, w);
    trueMeasuredByWall.set(w.id, w.measuredTotal ?? geomLen);
  }

  let orthoVertices: Vertex[];

  if (room.vertices.length === 4 && room.walls.length === 4) {
    // 4-wall room (trapezoid / parallelogram): clean 90° rectangle using safe min width & height
    const w0 = getWallLengthMm(room, room.walls[0]);
    const w1 = getWallLengthMm(room, room.walls[1]);
    const w2 = getWallLengthMm(room, room.walls[2]);
    const w3 = getWallLengthMm(room, room.walls[3]);
    const rectW = Math.min(w0, w2);
    const rectH = Math.min(w1, w3);
    const ox = room.vertices[0].x;
    const oy = room.vertices[0].y;
    orthoVertices = [
      { ...room.vertices[0], x: ox, y: oy },
      { ...room.vertices[1], x: ox + rectW, y: oy },
      { ...room.vertices[2], x: ox + rectW, y: oy + rectH },
      { ...room.vertices[3], x: ox, y: oy + rectH },
    ];
  } else {
    // General N-vertex polygon: snap each edge to nearest H/V axis and close cleanly
    const snapped: Vertex[] = [{ ...room.vertices[0] }];
    for (let i = 1; i < room.vertices.length; i++) {
      const prevOrig = room.vertices[i - 1];
      const curOrig = room.vertices[i];
      const prevSnap = snapped[i - 1];
      const dx = curOrig.x - prevOrig.x;
      const dy = curOrig.y - prevOrig.y;
      if (Math.abs(dx) >= Math.abs(dy)) {
        snapped.push({ ...curOrig, x: Math.round(prevSnap.x + dx), y: prevSnap.y });
      } else {
        snapped.push({ ...curOrig, x: prevSnap.x, y: Math.round(prevSnap.y + dy) });
      }
    }
    // Close last vertex cleanly against vertex 0
    if (snapped.length >= 4) {
      const first = snapped[0];
      const last = snapped[snapped.length - 1];
      if (Math.abs(first.x - last.x) < Math.abs(first.y - last.y)) {
        last.x = first.x;
      } else {
        last.y = first.y;
      }
    }
    orthoVertices = snapped;
  }

  const nextWalls = room.walls.map((w) => ({
    ...w,
    measuredTotal: trueMeasuredByWall.get(w.id) ?? w.measuredTotal,
  }));

  return {
    ...room,
    vertices: orthoVertices,
    walls: nextWalls,
  };
}

export function getProjectForDisplayMode(
  project: ProjectData,
  mode: GeometryDisplayMode
): ProjectData {
  if (mode === 'skew') return project;
  return {
    ...project,
    rooms: project.rooms.map((r) => getRoomForDisplayMode(r, mode)),
  };
}

/**
 * TCVN / ISO AutoCAD standard dimension text rotation angle in [-90°, +90°):
 * - Horizontal walls -> 0° (reads left-to-right)
 * - Vertical walls -> -90° (reads bottom-to-top, head facing left)
 * - Slanted walls -> exact parallel angle in [-90°, +90°) (e.g., +45° or -60°)
 */
export function getCadDimTextRotationDeg(ux: number, uy: number): number {
  let deg = (Math.atan2(uy, ux) * 180) / Math.PI;
  if (deg >= 89.5) deg -= 180;
  else if (deg < -90.5) deg += 180;
  const rounded = Math.round(deg * 10) / 10;
  return rounded === 0 ? 0 : rounded;
}

