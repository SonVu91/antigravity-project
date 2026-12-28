import type { RoomData, Wall } from './schema';
import {
  computeOuterWallPolygon,
  computeWallDetailSegments,
  getBoundingBox,
  getCadDimTextRotationDeg,
  getWallArcGeometry,
  getWallLengthMm,
  getWallOutwardNormal,
  getWallUnitVector,
  getWallVertices,
  isWallCurved,
  type Point2D,
} from './geometry';

import {
  isColumnFieldMeasured,
  isDetailGapMeasured,
  isOpeningFieldMeasured,
  isWallLengthMeasured,
} from './measurement';

export type CadSide = 'top' | 'bottom' | 'left' | 'right';
export type CadDimTier = 'detail' | 'wall' | 'overall';

export interface CadDimSegment {
  id: string;
  tier: CadDimTier;
  side: CadSide | 'slanted';
  /** Start & end points ON the aligned dimension line */
  p1: Point2D;
  p2: Point2D;
  /** Outward unit normal of the dim line (points away from room) */
  outN: Point2D;
  /** TCVN upright rotation angle in [-90°, +90°) */
  textRot: number;
  lengthMm: number;
  label: string;
  /** Whether this dimension has been laser-measured / confirmed by the user */
  measured: boolean;
  isError?: boolean;
  /** Interactive click metadata */
  wallId?: string;
  wallLabel?: string;
  isDatum?: boolean;
  detailKind?: 'wall' | 'door' | 'window' | 'column';
  itemId?: string;
  adjacentItemId?: string;
  adjacentItemKind?: 'door' | 'window' | 'column';
  adjacentSide?: 'before_item' | 'after_item';
}

export interface CadWallBadge {
  wallId: string;
  label: string;
  isDatum: boolean;
  x: number;
  y: number;
}

export interface CadDimLayout {
  segments: CadDimSegment[];
  badges: CadWallBadge[];
  outerBox: { minX: number; minY: number; maxX: number; maxY: number; width: number; height: number };
}

function getRoomOuterBox(room: RoomData) {
  const allPts: Point2D[] = [];
  room.walls.forEach((_, idx) => {
    const poly = computeOuterWallPolygon(room, idx);
    allPts.push(...poly);
  });
  return getBoundingBox(allPts.length > 0 ? allPts : room.vertices);
}

/**
 * Builds clean, CAD-standard "Bằng dim" (aligned 3-tier exterior dim chains) +
 * "Cắt dim" (uniform cut extension lines & 45° architectural ticks) for all 4 orthogonal faces
 * (top, bottom, left, right), while keeping slanted walls on parallel aligned dims.
 */
export function buildAlignedCadDimChains(room: RoomData): CadDimLayout {
  const outerBox = getRoomOuterBox(room);
  const segments: CadDimSegment[] = [];
  const badges: CadWallBadge[] = [];

  if (room.walls.length === 0 || room.vertices.length < 3) {
    return { segments, badges, outerBox };
  }

  const datumWallId = room.datumWallId || room.walls[0]?.id;

  type SideWallEntry = {
    wall: Wall;
    startCoord: number;
    endCoord: number;
    wallLen: number;
    reversedAlongAxis: boolean;
  };

  const sideGroups: Record<CadSide, SideWallEntry[]> = {
    top: [],
    bottom: [],
    left: [],
    right: [],
  };
  const slantedWalls: Wall[] = [];

  for (const wall of room.walls) {
    const ends = getWallVertices(room, wall);
    if (!ends) continue;
    const wallLen = getWallLengthMm(room, wall);
    if (wallLen < 1) continue;

    // Curved walls have dedicated radial R + arc S dims; emit only their outer badge here
    if (isWallCurved(wall)) {
      const arc = getWallArcGeometry(room, wall);
      if (arc) {
        const outN = getWallOutwardNormal(ends.start, ends.end);
        const badgeDist = (arc.sagitta > 0 ? wall.thickness : 0) + 460;
        badges.push({
          wallId: wall.id,
          label: wall.label,
          isDatum: wall.id === datumWallId,
          x: Math.round(arc.midPoint.x + outN.x * badgeDist),
          y: Math.round(arc.midPoint.y + outN.y * badgeDist),
        });
      }
      continue;
    }

    const outN = getWallOutwardNormal(ends.start, ends.end);

    if (outN.y < -0.98) {
      const s = Math.min(ends.start.x, ends.end.x);
      const e = Math.max(ends.start.x, ends.end.x);
      sideGroups.top.push({ wall, startCoord: s, endCoord: e, wallLen, reversedAlongAxis: ends.end.x < ends.start.x });
    } else if (outN.y > 0.98) {
      const s = Math.min(ends.start.x, ends.end.x);
      const e = Math.max(ends.start.x, ends.end.x);
      sideGroups.bottom.push({ wall, startCoord: s, endCoord: e, wallLen, reversedAlongAxis: ends.end.x < ends.start.x });
    } else if (outN.x > 0.98) {
      const s = Math.min(ends.start.y, ends.end.y);
      const e = Math.max(ends.start.y, ends.end.y);
      sideGroups.right.push({ wall, startCoord: s, endCoord: e, wallLen, reversedAlongAxis: ends.end.y < ends.start.y });
    } else if (outN.x < -0.98) {
      const s = Math.min(ends.start.y, ends.end.y);
      const e = Math.max(ends.start.y, ends.end.y);
      sideGroups.left.push({ wall, startCoord: s, endCoord: e, wallLen, reversedAlongAxis: ends.end.y < ends.start.y });
    } else {
      slantedWalls.push(wall);
    }
  }

  const TIER_GAP = 330;
  const FIRST_OFFSET = 320;
  const BADGE_GAP = 310;

  // Build aligned chains for each of the 4 orthogonal faces
  (['top', 'bottom', 'left', 'right'] as CadSide[]).forEach((side) => {
    const entries = sideGroups[side];
    if (entries.length === 0) return;

    entries.sort((a, b) => a.startCoord - b.startCoord);

    const isHoriz = side === 'top' || side === 'bottom';
    const outN: Point2D =
      side === 'top'
        ? { x: 0, y: -1 }
        : side === 'bottom'
          ? { x: 0, y: 1 }
          : side === 'right'
            ? { x: 1, y: 0 }
            : { x: -1, y: 0 };
    const textRot = isHoriz ? 0 : -90;

    const lineCoordAt = (offset: number) => {
      if (side === 'top') return outerBox.minY - offset;
      if (side === 'bottom') return outerBox.maxY + offset;
      if (side === 'right') return outerBox.maxX + offset;
      return outerBox.minX - offset;
    };

    const makePt = (along: number, lineCoord: number): Point2D =>
      isHoriz ? { x: along, y: lineCoord } : { x: lineCoord, y: along };

    // Check if any wall on this side has detail dims (openings or attached columns)
    const detailByWall = new Map<string, ReturnType<typeof computeWallDetailSegments>>();
    let sideHasDetail = false;
    for (const entry of entries) {
      const dets = computeWallDetailSegments(room, entry.wall);
      detailByWall.set(entry.wall.id, dets);
      if (dets.length > 1) sideHasDetail = true;
    }

    let currentOffset = FIRST_OFFSET;

    // TIER 1: Aligned Detail Dim Chain (only if side has openings/columns)
    if (sideHasDetail) {
      const c1 = lineCoordAt(currentOffset);
      for (const entry of entries) {
        const dets = detailByWall.get(entry.wall.id) || [];
        if (dets.length > 1) {
          dets.forEach((seg, sIdx) => {
            const a1 = entry.reversedAlongAxis
              ? entry.endCoord - seg.end
              : entry.startCoord + seg.start;
            const a2 = entry.reversedAlongAxis
              ? entry.endCoord - seg.start
              : entry.startCoord + seg.end;
            let segMeasured = isWallLengthMeasured(entry.wall);
            if ((seg.kind === 'door' || seg.kind === 'window') && seg.itemId) {
              const op = entry.wall.openings.find((o) => o.id === seg.itemId);
              segMeasured = op ? isOpeningFieldMeasured(op, 'width') : true;
            } else if (seg.kind === 'column' && seg.itemId) {
              const col = room.columns.find((c) => c.id === seg.itemId);
              segMeasured = col ? isColumnFieldMeasured(col, 'width') : true;
            } else if (seg.kind === 'wall') {
              segMeasured = isDetailGapMeasured(
                room,
                entry.wall,
                seg.adjacentItemKind,
                seg.adjacentItemId,
                seg.adjacentSide
              );
            }
            segments.push({
              id: `cad-det-${entry.wall.id}-${sIdx}`,
              tier: 'detail',
              side,
              p1: makePt(a1, c1),
              p2: makePt(a2, c1),
              outN,
              textRot,
              lengthMm: seg.length,
              label: String(seg.length),
              measured: segMeasured,
              wallId: entry.wall.id,
              wallLabel: entry.wall.label,
              detailKind: seg.kind,
              itemId: seg.itemId,
              adjacentItemId: seg.adjacentItemId,
              adjacentItemKind: seg.adjacentItemKind,
              adjacentSide: seg.adjacentSide,
            });
          });
        } else {
          segments.push({
            id: `cad-det-full-${entry.wall.id}`,
            tier: 'detail',
            side,
            p1: makePt(entry.startCoord, c1),
            p2: makePt(entry.endCoord, c1),
            outN,
            textRot,
            lengthMm: entry.wallLen,
            label: String(entry.wallLen),
            measured: isWallLengthMeasured(entry.wall),
            wallId: entry.wall.id,
            wallLabel: entry.wall.label,
            detailKind: 'wall',
          });
        }
      }
      currentOffset += TIER_GAP;
    }

    // TIER 2: Aligned Wall Segments Chain (Bằng dim tất cả các đoạn tường trên cùng mặt)
    const c2 = lineCoordAt(currentOffset);
    for (const entry of entries) {
      const w = entry.wall;
      const diff = (w.measuredTotal ?? entry.wallLen) - entry.wallLen;
      const label =
        diff !== 0
          ? `${entry.wallLen} [Đo: ${w.measuredTotal} | ${diff > 0 ? '+' : ''}${diff}]`
          : `${entry.wallLen}${w.locked ? ' 🔒' : ''}`;
      segments.push({
        id: `cad-wall-${w.id}`,
        tier: 'wall',
        side,
        p1: makePt(entry.startCoord, c2),
        p2: makePt(entry.endCoord, c2),
        outN,
        textRot,
        lengthMm: entry.wallLen,
        label,
        measured: isWallLengthMeasured(w),
        isError: Math.abs(diff) > 5,
        wallId: w.id,
        wallLabel: w.label,
        isDatum: w.id === datumWallId,
      });
    }
    currentOffset += TIER_GAP;

    // TIER 3: Overall Side Span Dim (when >= 2 walls share this face, e.g., alcove / L / U room)
    if (entries.length >= 2) {
      const minAlong = entries[0].startCoord;
      const maxAlong = entries[entries.length - 1].endCoord;
      const overallLen = Math.round(maxAlong - minAlong);
      if (overallLen > 0) {
        const c3 = lineCoordAt(currentOffset);
        const allMeasured = entries.every((e) => isWallLengthMeasured(e.wall));
        segments.push({
          id: `cad-overall-${side}`,
          tier: 'overall',
          side,
          p1: makePt(minAlong, c3),
          p2: makePt(maxAlong, c3),
          outN,
          textRot,
          lengthMm: overallLen,
          label: String(overallLen),
          measured: allMeasured,
        });
        currentOffset += TIER_GAP;
      }
    }

    // Wall Label Badges aligned cleanly outside the outermost dim tier!
    const badgeLine = lineCoordAt(currentOffset - TIER_GAP + BADGE_GAP);
    let lastBadgeAlong = -Infinity;
    for (const entry of entries) {
      let alongMid = (entry.startCoord + entry.endCoord) / 2;
      // Prevent adjacent short wall badges from touching each other
      if (alongMid - lastBadgeAlong < 290) {
        alongMid = lastBadgeAlong + 290;
      }
      lastBadgeAlong = alongMid;
      const pos = makePt(alongMid, badgeLine);
      badges.push({
        wallId: entry.wall.id,
        label: entry.wall.label,
        isDatum: entry.wall.id === datumWallId,
        x: pos.x,
        y: pos.y,
      });
    }
  });

  // Slanted walls: keep crisp parallel CAD dims with TCVN rotation & 45° ticks
  for (const wall of slantedWalls) {
    const ends = getWallVertices(room, wall);
    if (!ends) continue;
    const wallLen = getWallLengthMm(room, wall);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    const u = getWallUnitVector(ends.start, ends.end);
    const textRot = getCadDimTextRotationDeg(u.x, u.y);
    const dets = computeWallDetailSegments(room, wall);
    const hasDetail = dets.length > 1;
    let off = wall.thickness + FIRST_OFFSET;

    if (hasDetail) {
      dets.forEach((seg, sIdx) => {
        const p1 = {
          x: ends.start.x + u.x * seg.start + outN.x * off,
          y: ends.start.y + u.y * seg.start + outN.y * off,
        };
        const p2 = {
          x: ends.start.x + u.x * seg.end + outN.x * off,
          y: ends.start.y + u.y * seg.end + outN.y * off,
        };
        let segMeasured = isWallLengthMeasured(wall);
        if ((seg.kind === 'door' || seg.kind === 'window') && seg.itemId) {
          const op = wall.openings.find((o) => o.id === seg.itemId);
          segMeasured = op ? isOpeningFieldMeasured(op, 'width') : true;
        } else if (seg.kind === 'column' && seg.itemId) {
          const col = room.columns.find((c) => c.id === seg.itemId);
          segMeasured = col ? isColumnFieldMeasured(col, 'width') : true;
        } else if (seg.kind === 'wall') {
          segMeasured = isDetailGapMeasured(
            room,
            wall,
            seg.adjacentItemKind,
            seg.adjacentItemId,
            seg.adjacentSide
          );
        }
        segments.push({
          id: `cad-sdet-${wall.id}-${sIdx}`,
          tier: 'detail',
          side: 'slanted',
          p1,
          p2,
          outN,
          textRot,
          lengthMm: seg.length,
          label: String(seg.length),
          measured: segMeasured,
          wallId: wall.id,
          wallLabel: wall.label,
          detailKind: seg.kind,
          itemId: seg.itemId,
          adjacentItemId: seg.adjacentItemId,
          adjacentItemKind: seg.adjacentItemKind,
          adjacentSide: seg.adjacentSide,
        });
      });
      off += TIER_GAP;
    }

    const diff = (wall.measuredTotal ?? wallLen) - wallLen;
    const label =
      diff !== 0
        ? `${wallLen} [Đo: ${wall.measuredTotal} | ${diff > 0 ? '+' : ''}${diff}]`
        : `${wallLen}${wall.locked ? ' 🔒' : ''}`;
    const p1 = { x: ends.start.x + outN.x * off, y: ends.start.y + outN.y * off };
    const p2 = { x: ends.end.x + outN.x * off, y: ends.end.y + outN.y * off };
    segments.push({
      id: `cad-swall-${wall.id}`,
      tier: 'wall',
      side: 'slanted',
      p1,
      p2,
      outN,
      textRot,
      lengthMm: wallLen,
      label,
      measured: isWallLengthMeasured(wall),
      isError: Math.abs(diff) > 5,
      wallId: wall.id,
      wallLabel: wall.label,
      isDatum: wall.id === datumWallId,
    });

    const bOff = off + BADGE_GAP;
    badges.push({
      wallId: wall.id,
      label: wall.label,
      isDatum: wall.id === datumWallId,
      x: (ends.start.x + ends.end.x) / 2 + outN.x * bOff,
      y: (ends.start.y + ends.end.y) / 2 + outN.y * bOff,
    });
  }

  return { segments, badges, outerBox };
}
