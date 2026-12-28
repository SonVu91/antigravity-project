import type { DiagonalCheck, RoomData } from './schema';
import {
  clampArcSagitta,
  computeWallArcGeometry,
  distanceFloat,
  distanceMm,
  getWallUnitVector,
  getWallVertices,
  isWallCurved,
} from './geometry';

/**
 * Safely evaluates simple laser addition/subtraction expressions like "2450 + 1150 - 100".
 * Returns rounded integer mm or null if invalid / non-positive.
 */
export function evaluateMeasureExpression(raw: string): number | null {
  const cleaned = raw.replace(/\s+/g, '');
  if (!cleaned || !/^[0-9+\-.]+$/.test(cleaned)) return null;
  const tokens = cleaned.match(/[+-]?[0-9]+(?:\.[0-9]+)?/g);
  if (!tokens || tokens.join('') !== cleaned) return null;
  let total = 0;
  for (const t of tokens) {
    const num = Number(t);
    if (!Number.isFinite(num)) return null;
    total += num;
  }
  const rounded = Math.round(total);
  return rounded >= 0 ? rounded : null;
}

export interface WallUpdateResult {
  room: RoomData;
  discrepancyMm: number;
  lockedConflict: boolean;
}

/**
 * Lock-aware Constraint Solver:
 * - For horizontal/vertical walls, shifts downstream vertices so the polygon stays closed & orthogonal.
 * - If an opposite parallel wall is locked, preserves geometry, records measuredTotal, and flags discrepancy.
 * - For angled walls, shifts endVertex along the wall's direction vector.
 */
export function updateWallLength(
  room: RoomData,
  wallId: string,
  newLengthMm: number
): WallUpdateResult {
  const wallIndex = room.walls.findIndex((w) => w.id === wallId);
  if (wallIndex === -1 || newLengthMm <= 0) {
    return { room, discrepancyMm: 0, lockedConflict: false };
  }
  const wall = room.walls[wallIndex];
  const ends = getWallVertices(room, wall);
  if (!ends) return { room, discrepancyMm: 0, lockedConflict: false };

  const currentLen = distanceMm(ends.start, ends.end);
  const delta = newLengthMm - currentLen;

  if (delta === 0) {
    const walls = room.walls.map((w) =>
      w.id === wallId ? { ...w, measuredTotal: newLengthMm, lengthMeasured: true } : w
    );
    return { room: { ...room, walls }, discrepancyMm: 0, lockedConflict: false };
  }

  const dx = ends.end.x - ends.start.x;
  const dy = ends.end.y - ends.start.y;
  const isHorizontal = Math.abs(dy) <= 2;
  const isVertical = Math.abs(dx) <= 2;

  if (isHorizontal || isVertical) {
    const axis: 'x' | 'y' = isHorizontal ? 'x' : 'y';
    const dir = (isHorizontal ? Math.sign(dx) : Math.sign(dy)) || 1;
    const shift = delta * dir;
    const pivotCoord = ends.end[axis];

    // Identify all vertices on the same side as endVertex relative to startVertex
    const startCoord = ends.start[axis];
    const movingIds = new Set<string>();
    for (const v of room.vertices) {
      if (dir > 0 ? v[axis] >= pivotCoord - 2 && v[axis] > startCoord + 2 : v[axis] <= pivotCoord + 2 && v[axis] < startCoord - 2) {
        movingIds.add(v.id);
      }
    }
    movingIds.add(ends.end.id);

    // Check if any OTHER locked wall parallel to this wall would be stretched/compressed
    let lockedConflict = false;
    for (const other of room.walls) {
      if (other.id === wall.id || !other.locked) continue;
      const sMoves = movingIds.has(other.startVertexId);
      const eMoves = movingIds.has(other.endVertexId);
      if (sMoves !== eMoves) {
        lockedConflict = true;
        break;
      }
    }

    if (lockedConflict) {
      const walls = room.walls.map((w) =>
        w.id === wallId ? { ...w, measuredTotal: newLengthMm, lengthMeasured: true } : w
      );
      return {
        room: { ...room, walls },
        discrepancyMm: delta,
        lockedConflict: true,
      };
    }

    const nextVertices = room.vertices.map((v) =>
      movingIds.has(v.id) ? { ...v, [axis]: Math.round(v[axis] + shift) } : v
    );

    const nextRoomBase: RoomData = { ...room, vertices: nextVertices };
    const nextWalls = room.walls.map((w) => {
      if (w.id === wallId) {
        return { ...w, measuredTotal: newLengthMm, lengthMeasured: true };
      }
      // Keep unlocked parallel walls' measuredTotal synced with their new geometry,
      // and keep them unmeasured so the surveyor doesn't mistake solver auto-resize for laser measurement.
      const sMoves = movingIds.has(w.startVertexId);
      const eMoves = movingIds.has(w.endVertexId);
      if (sMoves !== eMoves && !w.locked) {
        const wEnds = getWallVertices(nextRoomBase, w);
        if (wEnds) {
          if (isWallCurved(w)) {
            const chord = distanceFloat(wEnds.start, wEnds.end);
            const clampedSag = clampArcSagitta(chord, w.arcSagitta ?? 0);
            const arc = computeWallArcGeometry(wEnds.start, wEnds.end, clampedSag);
            return {
              ...w,
              arcSagitta: clampedSag,
              measuredTotal: arc ? Math.round(arc.arcLength) : distanceMm(wEnds.start, wEnds.end),
              lengthMeasured: false,
            };
          }
          return { ...w, measuredTotal: distanceMm(wEnds.start, wEnds.end), lengthMeasured: false };
        }
      }
      return w;
    });

    return {
      room: { ...nextRoomBase, walls: nextWalls },
      discrepancyMm: 0,
      lockedConflict: false,
    };
  }

  // Free-angle wall: extend endVertex along unit vector
  const u = getWallUnitVector(ends.start, ends.end);
  const nextVertices = room.vertices.map((v) =>
    v.id === ends.end.id
      ? { ...v, x: Math.round(ends.start.x + u.x * newLengthMm), y: Math.round(ends.start.y + u.y * newLengthMm) }
      : v
  );
  const nextWalls = room.walls.map((w) =>
    w.id === wallId ? { ...w, measuredTotal: newLengthMm, lengthMeasured: true } : w
  );
  return {
    room: { ...room, vertices: nextVertices, walls: nextWalls },
    discrepancyMm: 0,
    lockedConflict: false,
  };
}

export interface DiagonalEvaluation {
  geometricLengthMm: number;
  measuredLengthMm: number;
  diffMm: number;
  estimatedAngleDeg: number | null;
  isOutOfSquare: boolean;
}

export function evaluateDiagonal(room: RoomData, diag: DiagonalCheck): DiagonalEvaluation {
  const vA = room.vertices.find((v) => v.id === diag.vStart);
  const vC = room.vertices.find((v) => v.id === diag.vEnd);
  if (!vA || !vC) {
    return {
      geometricLengthMm: 0,
      measuredLengthMm: diag.measuredLength,
      diffMm: 0,
      estimatedAngleDeg: null,
      isOutOfSquare: false,
    };
  }
  const geomLen = distanceMm(vA, vC);
  const diffMm = Math.round(diag.measuredLength - geomLen);

  // If there is a single vertex B between vStart and vEnd, compute angle at B via Law of Cosines
  const idxA = room.vertices.findIndex((v) => v.id === diag.vStart);
  const idxC = room.vertices.findIndex((v) => v.id === diag.vEnd);
  const n = room.vertices.length;
  let estimatedAngleDeg: number | null = null;
  if (idxA !== -1 && idxC !== -1 && n >= 3) {
    let midIdx = -1;
    if ((idxA + 2) % n === idxC) midIdx = (idxA + 1) % n;
    else if ((idxC + 2) % n === idxA) midIdx = (idxC + 1) % n;
    if (midIdx !== -1) {
      const vB = room.vertices[midIdx];
      const a = distanceFloat(vA, vB);
      const b = distanceFloat(vB, vC);
      const c = diag.measuredLength;
      if (a > 1 && b > 1 && c < a + b && c > Math.abs(a - b)) {
        const cosAngle = (a * a + b * b - c * c) / (2 * a * b);
        const clamped = Math.max(-1, Math.min(1, cosAngle));
        estimatedAngleDeg = Math.round((Math.acos(clamped) * 180) / Math.PI * 10) / 10;
      }
    }
  }

  return {
    geometricLengthMm: geomLen,
    measuredLengthMm: diag.measuredLength,
    diffMm,
    estimatedAngleDeg,
    isOutOfSquare: Math.abs(diffMm) > 10,
  };
}

/**
 * Applies diagonal triangulation to skew the corner between vStart and vEnd
 * so the geometric distance matches diag.measuredLength to 0mm.
 */
export function applyDiagonalSkew(room: RoomData, diagonalId: string): RoomData {
  const diag = room.diagonals.find((d) => d.id === diagonalId);
  if (!diag) return room;
  const idxA = room.vertices.findIndex((v) => v.id === diag.vStart);
  const idxC = room.vertices.findIndex((v) => v.id === diag.vEnd);
  const n = room.vertices.length;
  if (idxA === -1 || idxC === -1) return room;

  let midIdx = -1;
  if ((idxA + 2) % n === idxC) midIdx = (idxA + 1) % n;
  else if ((idxC + 2) % n === idxA) midIdx = (idxC + 1) % n;
  if (midIdx === -1) return room;

  const vA = room.vertices[idxA];
  const vB = room.vertices[midIdx];
  const vC = room.vertices[idxC];

  const lenAB = distanceFloat(vA, vB);
  const lenBC = distanceFloat(vB, vC);
  const targetAC = diag.measuredLength;

  if (targetAC >= lenAB + lenBC || targetAC <= Math.abs(lenAB - lenBC)) {
    return room; // Impossible triangle
  }

  // Compute new angle at B using Law of Cosines
  const cosB = (lenAB * lenAB + lenBC * lenBC - targetAC * targetAC) / (2 * lenAB * lenBC);
  const targetAngleB = Math.acos(Math.max(-1, Math.min(1, cosB)));

  // Current angle of BA and BC
  const angBA = Math.atan2(vA.y - vB.y, vA.x - vB.x);
  const angBC = Math.atan2(vC.y - vB.y, vC.x - vB.x);
  // Keep same orientation sign (CW)
  const cross = (vA.x - vB.x) * (vC.y - vB.y) - (vA.y - vB.y) * (vC.x - vB.x);
  const sign = cross >= 0 ? 1 : -1;
  const newAngBC = angBA + sign * targetAngleB;

  const newCx = Math.round(vB.x + Math.cos(newAngBC) * lenBC);
  const newCy = Math.round(vB.y + Math.sin(newAngBC) * lenBC);

  const nextVertices = room.vertices.map((v, i) =>
    i === idxC ? { ...v, x: newCx, y: newCy } : v
  );

  // If 4-vertex room (parallelogram skew), keep opposite wall CD parallel if not locked
  if (n === 4) {
    const idxD = [0, 1, 2, 3].find((i) => i !== idxA && i !== midIdx && i !== idxC)!;
    const dxShift = newCx - vC.x;
    const dyShift = newCy - vC.y;
    nextVertices[idxD] = {
      ...nextVertices[idxD],
      x: Math.round(nextVertices[idxD].x + dxShift),
      y: Math.round(nextVertices[idxD].y + dyShift),
    };
  }

  const nextDiagonals = room.diagonals.map((d) =>
    d.id === diagonalId ? { ...d, applied: true } : d
  );

  return {
    ...room,
    vertices: nextVertices,
    diagonals: nextDiagonals,
  };
}

/**
 * Skew/Trapezoid builder: stretches/shrinks ONLY the selected wall to match its
 * measuredTotal (moving only endVertex along the wall's unit vector), keeping
 * the opposite wall intact so real non-90° trapezoidal rooms are modeled accurately.
 */
export function applyWallSkewToMeasured(room: RoomData, wallId: string): RoomData {
  const wall = room.walls.find((w) => w.id === wallId);
  if (!wall || !wall.measuredTotal || wall.measuredTotal <= 0) return room;
  const ends = getWallVertices(room, wall);
  if (!ends) return room;

  const targetLen = wall.measuredTotal;
  const u = getWallUnitVector(ends.start, ends.end);
  const newEndX = Math.round(ends.start.x + u.x * targetLen);
  const newEndY = Math.round(ends.start.y + u.y * targetLen);

  const nextVertices = room.vertices.map((v) =>
    v.id === ends.end.id ? { ...v, x: newEndX, y: newEndY } : v
  );
  const baseRoom: RoomData = { ...room, vertices: nextVertices };
  const nextWalls = room.walls.map((w) => {
    if (w.id === wallId) {
      return { ...w, measuredTotal: targetLen, lengthMeasured: true };
    }
    if (w.startVertexId === ends.end.id || w.endVertexId === ends.end.id) {
      const wEnds = getWallVertices(baseRoom, w);
      if (wEnds) {
        return { ...w, measuredTotal: distanceMm(wEnds.start, wEnds.end), lengthMeasured: false };
      }
    }
    return w;
  });

  return { ...baseRoom, walls: nextWalls };
}
