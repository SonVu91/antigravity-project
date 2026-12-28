import { describe, expect, it } from 'vitest';
import {
  alignRoomToDatumAxis,
  computeArcSagittaFromThreePoints,
  computeColumnFourWayRays,
  computeOuterWallPolygon,
  computeOuterWallQuad,
  computePointFourWayRays,
  computeRoomNetAreaM2,
  computeSafeInnerRect90,
  computeVertexAnglesDeg,
  computeWallArcGeometry,
  computeWallDetailSegments,
  ensureClockwise,
  filletRoomCorner,
  finalizePolylineToPolygon,
  freehandToPolygon,
  freehandToPolygonWithArcs,
  getCadDimTextRotationDeg,
  getColumnWorldRect,
  getPointOnWall,
  getRoomForDisplayMode,
  getWallLengthMm,
  getWallOutwardNormal,
  isPolygonSelfIntersecting,
  radiusFromSagitta,
  sagittaFromRadius,
  signedAreaScreen,
  snapColumnToNearestWall,
  snapMepToNearestWall,
  snapPolylinePoint,
} from '../geometry';
import { createLShapeRoom, createRectRoom } from '../schema';

describe('geometry.ts — Inner-Face CW & Freehand-to-Ortho', () => {
  it('normalizes CCW polygons to CW in screen coordinates', () => {
    const ccw = [
      { x: 0, y: 0 },
      { x: 0, y: 4000 },
      { x: 3000, y: 4000 },
      { x: 3000, y: 0 },
    ];
    expect(signedAreaScreen(ccw)).toBeLessThan(0);
    const cw = ensureClockwise(ccw);
    expect(signedAreaScreen(cw)).toBeGreaterThan(0);
  });

  it('computes outward normal pointing outside for every wall of a CW room', () => {
    const room = createRectRoom('Test', 3600, 4200);
    // Top wall: (0,0)->(3600,0) => outward normal (0, -1)
    expect(getWallOutwardNormal(room.vertices[0], room.vertices[1])).toEqual({ x: 0, y: -1 });
    // Right wall: (3600,0)->(3600,4200) => outward normal (1, 0)
    expect(getWallOutwardNormal(room.vertices[1], room.vertices[2])).toEqual({ x: 1, y: 0 });
    // Bottom wall: (3600,4200)->(0,4200) => outward normal (0, 1)
    expect(getWallOutwardNormal(room.vertices[2], room.vertices[3])).toEqual({ x: 0, y: 1 });
    // Left wall: (0,4200)->(0,0) => outward normal (-1, 0)
    expect(getWallOutwardNormal(room.vertices[3], room.vertices[0])).toEqual({ x: -1, y: 0 });
  });

  it('extrudes outer wall quad outward by exact wall thickness with 0mm corner miter', () => {
    const room = createRectRoom('Test', 3600, 4200);
    room.walls[0].thickness = 200; // Top wall
    room.walls[1].thickness = 110; // Right wall
    room.walls[3].thickness = 110; // Left wall
    const quad = computeOuterWallQuad(room, 0);
    expect(quad).toHaveLength(4);
    // Inner start (0,0), inner end (3600,0)
    expect(quad[0]).toEqual({ x: 0, y: 0 });
    expect(quad[1]).toEqual({ x: 3600, y: 0 });
    // Outer mitered end: x = 3600 + 110 = 3710, y = -200
    expect(Math.round(quad[2].x)).toBe(3710);
    expect(Math.round(quad[2].y)).toBe(-200);
    // Outer mitered start: x = -110, y = -200
    expect(Math.round(quad[3].x)).toBe(-110);
    expect(Math.round(quad[3].y)).toBe(-200);
  });

  it('computes net interior area accurately for Rect, L-shape, and deducts columns', () => {
    const rect = createRectRoom('R', 3600, 4200);
    expect(computeRoomNetAreaM2(rect)).toBe(15.12);

    rect.columns.push({
      id: 'c1',
      kind: 'column',
      x: 0,
      y: 0,
      width: 500,
      depth: 400,
      rotationDeg: 0,
      label: 'C1',
    });
    // 15.12 - 0.20 = 14.92
    expect(computeRoomNetAreaM2(rect)).toBe(14.92);

    const lRoom = createLShapeRoom('L');
    // 4.5*2.4 + 2.4*1.8 = 10.8 + 4.32 = 15.12
    expect(computeRoomNetAreaM2(lRoom)).toBe(15.12);
  });

  it('snaps a rough freehand rectangle within <15 deg into an exact orthogonal CW polygon', () => {
    const roughStroke = [
      { x: 100, y: 100 },
      { x: 1900, y: 150 },
      { x: 3700, y: 200 },
      { x: 3650, y: 2200 },
      { x: 3600, y: 4200 },
      { x: 1800, y: 4150 },
      { x: 120, y: 4100 },
      { x: 110, y: 2100 },
      { x: 105, y: 120 },
    ];
    const poly = freehandToPolygon(roughStroke, { freeAngleMode: false, roundGridMm: 50 });
    expect(poly.length).toBe(4);
    expect(signedAreaScreen(poly)).toBeGreaterThan(0);
    // Top edge should be perfectly horizontal (y equal)
    expect(poly[0].y).toBe(poly[1].y);
    // Right edge perfectly vertical (x equal)
    expect(poly[1].x).toBe(poly[2].x);
  });

  it('detects self-intersecting bowtie polygons', () => {
    const bowtie = [
      { x: 0, y: 0 },
      { x: 3000, y: 3000 },
      { x: 3000, y: 0 },
      { x: 0, y: 3000 },
    ];
    expect(isPolygonSelfIntersecting(bowtie)).toBe(true);
    expect(isPolygonSelfIntersecting(createRectRoom().vertices)).toBe(false);
  });

  it('snaps a column flush (0mm) to the nearest wall and breaks wall detail dimensions cleanly', () => {
    const room = createRectRoom('SnapTest', 4000, 4200);
    // Wall D is left wall: (0, 4200) -> (0, 0). Click near x=180, y=2100 -> should snap flush to x=0!
    const snapped = snapColumnToNearestWall(room, { x: 180, y: 2100 }, 400, 220, 500);
    expect(snapped.attachedWallId).toBe(room.walls[3].id);
    expect(snapped.x).toBe(0); // Flush 0mm against Wall D!

    room.columns.push({
      id: 'c-snap',
      kind: 'column',
      width: 400,
      depth: 220,
      rotationDeg: 0,
      label: 'Cột 1',
      ...snapped,
    });

    const worldRect = getColumnWorldRect(room, room.columns[0]);
    expect(worldRect.x).toBe(0); // 0mm gap
    expect(worldRect.w).toBe(220); // Protrusion into room along +X
    expect(worldRect.h).toBe(400); // Width along Wall D

    const detailSegs = computeWallDetailSegments(room, room.walls[3]);
    expect(detailSegs.length).toBe(3);
    expect(detailSegs.reduce((acc, s) => acc + s.length, 0)).toBe(4200);
    expect(detailSegs[1].kind).toBe('column');
    expect(detailSegs[1].length).toBe(400);
  });

  it('casts 4-way laser rays from a freestanding column to exact wall hit points (Rect & L-Shape)', () => {
    const rect = createRectRoom('Rect', 3600, 4200);
    rect.columns.push({
      id: 'c-mid',
      kind: 'column',
      x: 1600,
      y: 1150,
      width: 400,
      depth: 220,
      rotationDeg: 0,
      label: 'Cột 1',
    });
    const rays = computeColumnFourWayRays(rect, rect.columns[0]);
    expect(rays.left?.distanceMm).toBe(1600);
    expect(rays.right?.distanceMm).toBe(1600); // 3600 - 1600 - 400 = 1600
    expect(rays.top?.distanceMm).toBe(1150);
    expect(rays.bottom?.distanceMm).toBe(2830); // 4200 - 1150 - 220 = 2830

    // L-shape room: top-right wing ends at y=2400 (x from 2400 to 4500)
    const lRoom = createLShapeRoom('L');
    lRoom.columns.push({
      id: 'c-l',
      kind: 'column',
      x: 3000,
      y: 1000,
      width: 300,
      depth: 300,
      rotationDeg: 0,
      label: 'Cột L',
    });
    const lRays = computeColumnFourWayRays(lRoom, lRoom.columns[0]);
    expect(lRays.left?.distanceMm).toBe(3000);
    expect(lRays.right?.distanceMm).toBe(1200); // 4500 - 3000 - 300 = 1200
    expect(lRays.top?.distanceMm).toBe(1000);
    expect(lRays.bottom?.distanceMm).toBe(1100); // Hits L-inner shelf at y=2400: 2400 - 1000 - 300 = 1100!
  });

  it('aligns any skewed room to its Datum Wall at 0 deg and computes Safe 90-deg Inner Box', () => {
    const room = createRectRoom('Skewed', 3600, 4200);
    // Rotate entire room artificially by ~12 deg and skew bottom-right corner
    room.vertices[0] = { ...room.vertices[0], x: 200, y: 100 };
    room.vertices[1] = { ...room.vertices[1], x: 3720, y: 850 };
    room.vertices[2] = { ...room.vertices[2], x: 2950, y: 4950 };
    room.vertices[3] = { ...room.vertices[3], x: -670, y: 4200 };
    room.datumWallId = room.walls[0].id;

    const aligned = alignRoomToDatumAxis(room);
    // Datum wall A must start at (0,0) and end at y=0 (exact 0° Red Axis!)
    expect(aligned.vertices[0].x).toBe(0);
    expect(aligned.vertices[0].y).toBe(0);
    expect(Math.abs(aligned.vertices[1].y)).toBeLessThanOrEqual(0.5);

    const safeBox = computeSafeInnerRect90(aligned.vertices);
    expect(safeBox).not.toBeNull();
    expect(safeBox!.width).toBeGreaterThan(2500);
    expect(safeBox!.height).toBeGreaterThan(3000);

    const angles = computeVertexAnglesDeg(aligned.vertices);
    expect(angles).toHaveLength(4);
    expect(angles.some((a) => Math.abs(a - 90) > 0.5)).toBe(true);
  });

  it('toggles non-destructively between ortho (90 deg + discrepancy) and skew (real trapezoid) modes', () => {
    const room = createRectRoom('Toggle', 3600, 4200);
    // Make it a real trapezoid: Wall B = 5000, Wall D = 4200
    room.vertices[2] = { ...room.vertices[2], y: 5000 };
    room.walls[1].measuredTotal = 5000;

    // In 'ortho' mode: all 4 angles become 90°, Wall B geom becomes 4200 while measuredTotal stays 5000 (+800 diff!)
    const ortho = getRoomForDisplayMode(room, 'ortho');
    expect(computeVertexAnglesDeg(ortho.vertices)).toEqual([90, 90, 90, 90]);
    expect(getWallLengthMm(ortho, ortho.walls[1])).toBe(4200);
    expect(ortho.walls[1].measuredTotal).toBe(5000);

    // Original room in 'skew' mode is 100% untouched!
    const skew = getRoomForDisplayMode(room, 'skew');
    expect(getWallLengthMm(skew, skew.walls[1])).toBe(5000);
  });

  it('computes TCVN/ISO CAD dimension text angles in [-90, +90) for horizontal, vertical, and slanted walls', () => {
    expect(getCadDimTextRotationDeg(1, 0)).toBe(0); // Top horizontal
    expect(getCadDimTextRotationDeg(-1, 0)).toBe(0); // Bottom horizontal
    expect(getCadDimTextRotationDeg(0, 1)).toBe(-90); // Right vertical -> reads bottom-to-top (-90°)
    expect(getCadDimTextRotationDeg(0, -1)).toBe(-90); // Left vertical -> reads bottom-to-top (-90°)
    expect(getCadDimTextRotationDeg(Math.SQRT1_2, Math.SQRT1_2)).toBe(45); // Slanted 45° (5644)
    expect(getCadDimTextRotationDeg(0.5, -Math.sqrt(3) / 2)).toBe(-60); // Slanted -60° (1636)
  });

  it('snaps MEP points near walls (wide 450mm hit zone) and allows free interior placement with 4-way rays', () => {
    const room = createRectRoom('MepTest', 3600, 4200);
    // Near Wall A (top wall, y=0): clicking at (1500, 260) should snap to Wall A at offset 1500
    const nearTop = snapMepToNearestWall(room, { x: 1500, y: 260 }, 450);
    expect(nearTop.wallId).toBe(room.walls[0].id);
    expect(nearTop.offsetFromStart).toBe(1500);

    // Near Wall B (right wall, x=3600): clicking slightly outside on wall thickness (3690, 2000) still snaps!
    const onWallB = snapMepToNearestWall(room, { x: 3690, y: 2000 }, 450);
    expect(onWallB.wallId).toBe(room.walls[1].id);
    expect(onWallB.offsetFromStart).toBe(2000);

    // Center of room (1800, 2100): far from all walls -> free interior point!
    const center = snapMepToNearestWall(room, { x: 1800, y: 2100 }, 450);
    expect(center.wallId).toBeUndefined();
    expect(center.x).toBe(1800);
    expect(center.y).toBe(2100);

    const rays = computePointFourWayRays(room, { x: 1800, y: 2100 });
    expect(rays.left?.distanceMm).toBe(1800);
    expect(rays.right?.distanceMm).toBe(1800);
    expect(rays.top?.distanceMm).toBe(2100);
    expect(rays.bottom?.distanceMm).toBe(2100);
  });

  it('snaps polyline points orthogonally with first-vertex alignment and finalizes a clean CW room', () => {
    // Ortho horizontal snap from (500, 500) toward (3620, 610) -> (3600, 500)
    const p2 = snapPolylinePoint({ x: 500, y: 500 }, { x: 3620, y: 610 }, null, {
      freeAngleMode: false,
      roundGridMm: 50,
    });
    expect(p2.point).toEqual({ x: 3600, y: 500 });

    // Moving horizontally back toward first vertex X=500 within alignTolMm snaps exactly to x=500
    const p4 = snapPolylinePoint({ x: 3600, y: 4000 }, { x: 590, y: 4030 }, { x: 500, y: 500 }, {
      freeAngleMode: false,
      roundGridMm: 50,
      alignTolMm: 200,
    });
    expect(p4.point).toEqual({ x: 500, y: 4000 });
    expect(p4.alignedAxis).toBe('x');

    // Finalize CCW points with an extra collinear midpoint -> clean 4-vertex CW polygon normalized to (0,0)
    const finalized = finalizePolylineToPolygon(
      [
        { x: 500, y: 500 },
        { x: 500, y: 4000 },
        { x: 2000, y: 4000 }, // collinear midpoint
        { x: 3600, y: 4000 },
        { x: 3600, y: 500 },
      ],
      { freeAngleMode: false, roundGridMm: 50 }
    );
    expect(finalized).toHaveLength(4);
    expect(signedAreaScreen(finalized)).toBeGreaterThan(0);
    expect(finalized[0].x).toBe(0);
    expect(finalized[0].y).toBe(0);
  });

  it('converts between sagitta (h) and radius (R) accurately and computes curved wall arc geometry', () => {
    // Chord L = 2000, sagitta h = 500 -> R = 2000^2/(8*500) + 250 = 1000 + 250 = 1250
    const r = radiusFromSagitta(2000, 500);
    expect(r).toBeCloseTo(1250, 5);
    expect(sagittaFromRadius(2000, 1250, 1)).toBe(500);
    expect(sagittaFromRadius(2000, 1250, -1)).toBe(-500);
    // Radius smaller than half-chord is impossible -> returns null
    expect(sagittaFromRadius(2000, 900, 1)).toBeNull();

    // Top horizontal wall (0,0) -> (2000,0) with outward bulge +500 -> apex at (1000, -500)
    const arcOut = computeWallArcGeometry({ x: 0, y: 0 }, { x: 2000, y: 0 }, 500);
    expect(arcOut).not.toBeNull();
    expect(arcOut!.radius).toBeCloseTo(1250, 2);
    expect(arcOut!.midPoint.x).toBeCloseTo(1000, 1);
    expect(arcOut!.midPoint.y).toBeCloseTo(-500, 1);
    expect(arcOut!.arcLength).toBeGreaterThan(2000);

    // Outward bulge increases room area by circular segment area; round column deducts pi*r^2
    const room = createRectRoom('ArcArea', 2000, 2000);
    expect(computeRoomNetAreaM2(room)).toBe(4);
    room.walls[0].arcSagitta = 500;
    const areaWithArc = computeRoomNetAreaM2(room);
    const expectedSegM2 = (0.5 * 1250 * 1250 * (arcOut!.sweepRad - Math.sin(arcOut!.sweepRad))) / 1_000_000;
    expect(areaWithArc).toBeCloseTo(4 + expectedSegM2, 2);

    // Point on curved wall at mid-arc matches apex; outer polygon has dense points
    const midPt = getPointOnWall(room, room.walls[0], arcOut!.arcLength / 2);
    expect(midPt).not.toBeNull();
    expect(midPt!.point.x).toBeCloseTo(1000, 1);
    expect(midPt!.point.y).toBeCloseTo(-500, 1);
    const outerPoly = computeOuterWallPolygon(room, 0, 16);
    expect(outerPoly.length).toBe(34);

    // Round column Ø1000 deducts pi * 0.5^2 ≈ 0.79 m²
    const rectRoom = createRectRoom('RoundCol', 3000, 3000);
    rectRoom.columns.push({
      id: 'rc1',
      kind: 'column',
      shape: 'round',
      x: 1000,
      y: 1000,
      width: 1000,
      depth: 1000,
      rotationDeg: 0,
      label: 'Cột tròn',
    });
    expect(computeRoomNetAreaM2(rectRoom)).toBeCloseTo(9 - Math.PI * 0.25, 2);
  });

  it('fillets a 90° room corner into a tangent curved wall of exact radius R', () => {
    const room = createRectRoom('FilletTest', 3600, 4200);
    // Fillet top-right corner (vertex index 1 at (3600, 0)) with R = 500
    const res = filletRoomCorner(room, room.vertices[1].id, 500);
    expect(res.error).toBeUndefined();
    expect(res.newWallId).toBeDefined();
    expect(res.room.vertices).toHaveLength(5);
    expect(res.room.walls).toHaveLength(5);

    const wallA = res.room.walls[0];
    const filletWall = res.room.walls[1];
    const wallC = res.room.walls[2];
    expect(getWallLengthMm(res.room, wallA)).toBe(3100);
    expect(getWallLengthMm(res.room, wallC)).toBe(3700);
    expect(filletWall.arcSagitta).toBeGreaterThan(0);

    const arc = computeWallArcGeometry(res.room.vertices[1], res.room.vertices[2], filletWall.arcSagitta);
    expect(arc).not.toBeNull();
    expect(arc!.radius).toBeCloseTo(500, 0);
    // Quarter-circle arc length = (pi/2)*500 ≈ 785 mm
    expect(getWallLengthMm(res.room, filletWall)).toBeCloseTo(785, -1);
  });

  it('computes 3-point arc sagitta and detects curved walls in freehand strokes', () => {
    // 3-point arc through (0,0) -> (1000,-500) -> (2000,0) => sagitta = +500
    const sag = computeArcSagittaFromThreePoints({ x: 0, y: 0 }, { x: 1000, y: -500 }, { x: 2000, y: 0 });
    expect(sag).toBe(500);

    // Build a D-shaped freehand stroke: straight left, bottom, right, and semicircular top arc
    const stroke: { x: number; y: number }[] = [];
    // Top arc from (0,0) to (3000,0) bulging upward (R=1500, center=(1500,0))
    for (let i = 0; i <= 24; i++) {
      const ang = Math.PI + (i / 24) * Math.PI;
      stroke.push({ x: 1500 + Math.cos(ang) * 1500, y: Math.sin(ang) * 1500 });
    }
    // Right wall down to (3000, 3000)
    for (let i = 1; i <= 15; i++) stroke.push({ x: 3000, y: i * 200 });
    // Bottom wall left to (0, 3000)
    for (let i = 1; i <= 15; i++) stroke.push({ x: 3000 - i * 200, y: 3000 });
    // Left wall up to (0, 0)
    for (let i = 1; i <= 15; i++) stroke.push({ x: 0, y: 3000 - i * 200 });

    const res = freehandToPolygonWithArcs(stroke, { freeAngleMode: false });
    expect(res.vertices.length).toBeGreaterThanOrEqual(4);
    expect(res.wallSagittas.some((s) => Math.abs(s) >= 200)).toBe(true);
  });
});
