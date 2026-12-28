import type { ProjectData, RoomData } from '../core/schema';
import {
  alignRoomToDatumAxis,
  computeColumnFourWayRays,
  computeOuterWallQuad,
  computeRoomNetAreaM2,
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
import { buildAlignedCadDimChains } from '../core/cadDims';

const LAYERS: { name: string; color: number; ltype: string }[] = [
  { name: '00_KHUNG_VUONG_90', color: 3, ltype: 'DASHED' },
  { name: '01_TUONG', color: 7, ltype: 'CONTINUOUS' },
  { name: '02_COT_HOPKT', color: 8, ltype: 'CONTINUOUS' },
  { name: '03_CUA_DI', color: 5, ltype: 'CONTINUOUS' },
  { name: '04_CUA_SO', color: 4, ltype: 'CONTINUOUS' },
  { name: '05_DAM_REM', color: 6, ltype: 'DASHED' },
  { name: '06_MEP_DIEN_NUOC', color: 1, ltype: 'CONTINUOUS' },
  { name: '07_DIM', color: 8, ltype: 'CONTINUOUS' },
  { name: '08_TEXT', color: 2, ltype: 'CONTINUOUS' },
  { name: '09_MAT_DUNG', color: 7, ltype: 'CONTINUOUS' },
];

class SimpleDxfBuilder {
  private entities: string[] = [];

  private push(code: number, value: string | number) {
    this.entities.push(`${code}\r\n${value}`);
  }

  addLine(layer: string, x1: number, y1: number, x2: number, y2: number) {
    this.push(0, 'LINE');
    this.push(8, layer);
    this.push(10, x1.toFixed(2));
    this.push(20, y1.toFixed(2));
    this.push(30, '0.0');
    this.push(11, x2.toFixed(2));
    this.push(21, y2.toFixed(2));
    this.push(31, '0.0');
  }

  addPolyline(layer: string, pts: { x: number; y: number }[], closed = true) {
    if (pts.length < 2) return;
    this.push(0, 'LWPOLYLINE');
    this.push(8, layer);
    this.push(90, pts.length);
    this.push(70, closed ? 1 : 0);
    for (const p of pts) {
      this.push(10, p.x.toFixed(2));
      this.push(20, p.y.toFixed(2));
    }
  }

  addCircle(layer: string, cx: number, cy: number, r: number) {
    this.push(0, 'CIRCLE');
    this.push(8, layer);
    this.push(10, cx.toFixed(2));
    this.push(20, cy.toFixed(2));
    this.push(30, '0.0');
    this.push(40, r.toFixed(2));
  }

  addArc(
    layer: string,
    cx: number,
    cy: number,
    r: number,
    startAngleDeg: number,
    endAngleDeg: number
  ) {
    const norm = (deg: number) => {
      let a = deg % 360;
      if (a < 0) a += 360;
      return a;
    };
    this.push(0, 'ARC');
    this.push(8, layer);
    this.push(10, cx.toFixed(2));
    this.push(20, cy.toFixed(2));
    this.push(30, '0.0');
    this.push(40, r.toFixed(2));
    this.push(50, norm(startAngleDeg).toFixed(3));
    this.push(51, norm(endAngleDeg).toFixed(3));
  }

  addText(layer: string, x: number, y: number, height: number, text: string) {
    this.push(0, 'TEXT');
    this.push(8, layer);
    this.push(10, x.toFixed(2));
    this.push(20, y.toFixed(2));
    this.push(30, '0.0');
    this.push(40, height.toFixed(2));
    this.push(1, text.replace(/\r?\n/g, ' '));
  }

  toDxfString(): string {
    const out: string[] = [];
    const add = (c: number, v: string | number) => out.push(`${c}\r\n${v}`);

    // HEADER — DXF R2000 (AC1015), Millimeters ($INSUNITS = 4)
    add(0, 'SECTION');
    add(2, 'HEADER');
    add(9, '$ACADVER');
    add(1, 'AC1015');
    add(9, '$DWGCODEPAGE');
    add(3, 'UTF-8');
    add(9, '$INSUNITS');
    add(70, 4); // 4 = Millimeters
    add(9, '$MEASUREMENT');
    add(70, 1); // Metric
    add(0, 'ENDSEC');

    // TABLES (LTYPE + LAYER)
    add(0, 'SECTION');
    add(2, 'TABLES');

    add(0, 'TABLE');
    add(2, 'LTYPE');
    add(70, 2);
    // CONTINUOUS
    add(0, 'LTYPE');
    add(2, 'CONTINUOUS');
    add(70, 0);
    add(3, 'Solid line');
    add(72, 65);
    add(73, 0);
    add(40, '0.0');
    // DASHED
    add(0, 'LTYPE');
    add(2, 'DASHED');
    add(70, 0);
    add(3, 'Dashed __ __ __');
    add(72, 65);
    add(73, 2);
    add(40, '150.0');
    add(49, '100.0');
    add(49, '-50.0');
    add(0, 'ENDTAB');

    add(0, 'TABLE');
    add(2, 'LAYER');
    add(70, LAYERS.length);
    for (const l of LAYERS) {
      add(0, 'LAYER');
      add(2, l.name);
      add(70, 0);
      add(62, l.color);
      add(6, l.ltype);
    }
    add(0, 'ENDTAB');
    add(0, 'ENDSEC');

    // ENTITIES
    add(0, 'SECTION');
    add(2, 'ENTITIES');
    out.push(...this.entities);
    add(0, 'ENDSEC');
    add(0, 'EOF');

    return out.join('\r\n') + '\r\n';
  }
}

function drawRoomInDxf(dxf: SimpleDxfBuilder, rawRoom: RoomData, originX: number, originY: number) {
  // Always align room so Datum Wall lies strictly along +X axis (0°) -> zero axis rotation
  const room = alignRoomToDatumAxis(rawRoom);
  // Screen Y is down; CAD Y is up => yCad = originY - yScreen
  const toCad = (x: number, y: number) => ({ x: originX + x, y: originY - y });

  const contourPts = getRoomInnerContourPoints(room, 16);
  const box = getBoundingBox(contourPts.length > 0 ? contourPts : room.vertices);
  const area = computeRoomNetAreaM2(room);

  // 0. Safe 90° Inscribed Box (00_KHUNG_VUONG_90)
  const safeBox = computeSafeInnerRect90(contourPts.length >= 3 ? contourPts : room.vertices);
  if (safeBox) {
    dxf.addPolyline(
      '00_KHUNG_VUONG_90',
      [
        toCad(safeBox.x, safeBox.y),
        toCad(safeBox.x + safeBox.width, safeBox.y),
        toCad(safeBox.x + safeBox.width, safeBox.y + safeBox.height),
        toCad(safeBox.x, safeBox.y + safeBox.height),
      ],
      true
    );
  }

  // Room Title
  dxf.addText(
    '08_TEXT',
    originX,
    originY + 600,
    180,
    `${room.name} — S=${area.toFixed(2)} m2 — Tran: ${room.ceilingHeight} mm`
  );

  // 1. Walls (01_TUONG) + Openings (03_CUA_DI / 04_CUA_SO) + Beams/Curtains (05_DAM_REM) + MEP (06_MEP_DIEN_NUOC) + Dims (07_DIM)
  room.walls.forEach((wall, idx) => {
    const ends = getWallVertices(room, wall);
    if (!ends) return;
    const arc = isWallCurved(wall) ? getWallArcGeometry(room, wall) : null;
    const geomLen = getWallLengthMm(room, wall);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    const u = getWallUnitVector(ends.start, ends.end);

    if (arc) {
      // Native AutoCAD ARC for inner & outer faces of curved wall + end caps
      const cCad = toCad(arc.center.x, arc.center.y);
      const sCadDeg = (-arc.startAngleRad * 180) / Math.PI;
      const eCadDeg = (-arc.endAngleRad * 180) / Math.PI;
      const ccwStart = arc.angleDir === 1 ? eCadDeg : sCadDeg;
      const ccwEnd = arc.angleDir === 1 ? sCadDeg : eCadDeg;
      const outerR =
        arc.sagitta > 0 ? arc.radius + wall.thickness : Math.max(20, arc.radius - wall.thickness);

      dxf.addArc('01_TUONG', cCad.x, cCad.y, arc.radius, ccwStart, ccwEnd);
      dxf.addArc('01_TUONG', cCad.x, cCad.y, outerR, ccwStart, ccwEnd);

      // End-cap lines connecting inner arc endpoints to outer arc endpoints
      const sInfo = getPointOnWall(room, wall, 0);
      const eInfo = getPointOnWall(room, wall, arc.arcLength);
      if (sInfo && eInfo) {
        const sIn = toCad(sInfo.point.x, sInfo.point.y);
        const sOut = toCad(
          sInfo.point.x + sInfo.outwardNormal.x * wall.thickness,
          sInfo.point.y + sInfo.outwardNormal.y * wall.thickness
        );
        const eIn = toCad(eInfo.point.x, eInfo.point.y);
        const eOut = toCad(
          eInfo.point.x + eInfo.outwardNormal.x * wall.thickness,
          eInfo.point.y + eInfo.outwardNormal.y * wall.thickness
        );
        dxf.addLine('01_TUONG', sIn.x, sIn.y, sOut.x, sOut.y);
        dxf.addLine('01_TUONG', eIn.x, eIn.y, eOut.x, eOut.y);
      }

      // Curved wall radial dim + R & S labels on 07_DIM
      const midCad = toCad(arc.midPoint.x, arc.midPoint.y);
      const dirToCenterX = (arc.center.x - arc.midPoint.x) / arc.radius;
      const dirToCenterY = (arc.center.y - arc.midPoint.y) / arc.radius;
      const leaderLen = Math.min(arc.radius, Math.max(450, arc.chordLength * 0.35));
      const rEndCad = toCad(
        arc.midPoint.x + dirToCenterX * leaderLen,
        arc.midPoint.y + dirToCenterY * leaderLen
      );
      dxf.addLine('07_DIM', midCad.x, midCad.y, rEndCad.x, rEndCad.y);
      dxf.addText(
        '07_DIM',
        (midCad.x + rEndCad.x) / 2,
        (midCad.y + rEndCad.y) / 2 + 40,
        110,
        `R${Math.round(arc.radius)}`
      );
      const sPosCad = toCad(
        arc.midPoint.x + outN.x * ((arc.sagitta > 0 ? wall.thickness : 0) + 220),
        arc.midPoint.y + outN.y * ((arc.sagitta > 0 ? wall.thickness : 0) + 220)
      );
      dxf.addText('07_DIM', sPosCad.x, sPosCad.y, 110, `S=${geomLen}`);

      // Wall label
      const lp = toCad(arc.midPoint.x - outN.x * 220, arc.midPoint.y - outN.y * 220);
      dxf.addText('08_TEXT', lp.x, lp.y, 130, wall.label);
    } else {
      const quad = computeOuterWallQuad(room, idx).map((p) => toCad(p.x, p.y));
      dxf.addPolyline('01_TUONG', quad, true);

      // Wall label
      const lp = toCad(
        (ends.start.x + ends.end.x) / 2 - outN.x * 220,
        (ends.start.y + ends.end.y) / 2 - outN.y * 220
      );
      dxf.addText('08_TEXT', lp.x, lp.y, 130, wall.label);
    }

    // Openings (supports both straight and curved walls!)
    for (const op of wall.openings) {
      const layer = op.type === 'door' ? '03_CUA_DI' : '04_CUA_SO';
      const p1Info = getPointOnWall(room, wall, op.offsetFromStart);
      const p2Info = getPointOnWall(room, wall, op.offsetFromStart + op.width);
      const midInfo = getPointOnWall(room, wall, op.offsetFromStart + op.width / 2);
      const ox1 = p1Info ? p1Info.point.x : ends.start.x + u.x * op.offsetFromStart;
      const oy1 = p1Info ? p1Info.point.y : ends.start.y + u.y * op.offsetFromStart;
      const ox2 = p2Info ? p2Info.point.x : ox1 + u.x * op.width;
      const oy2 = p2Info ? p2Info.point.y : oy1 + u.y * op.width;
      const localN1 = p1Info ? p1Info.outwardNormal : outN;
      const localN2 = p2Info ? p2Info.outwardNormal : outN;
      const localMidN = midInfo ? midInfo.outwardNormal : outN;
      const ox3 = ox2 + localN2.x * wall.thickness;
      const oy3 = oy2 + localN2.y * wall.thickness;
      const ox4 = ox1 + localN1.x * wall.thickness;
      const oy4 = oy1 + localN1.y * wall.thickness;
      dxf.addPolyline(layer, [toCad(ox1, oy1), toCad(ox2, oy2), toCad(ox3, oy3), toCad(ox4, oy4)], true);
      const mid = toCad(
        (midInfo ? midInfo.point.x : (ox1 + ox2) / 2) - localMidN.x * 260,
        (midInfo ? midInfo.point.y : (oy1 + oy2) / 2) - localMidN.y * 260
      );
      const label =
        op.type === 'door'
          ? `${op.width} C:${op.height}`
          : `${op.width} C1:${op.sillHeight} C2:${op.height}`;
      dxf.addText('08_TEXT', mid.x, mid.y, 95, label);
    }

    // Beams & Curtain boxes
    for (const b of wall.beams) {
      const bx1 = ends.start.x + u.x * b.offsetFromStart;
      const by1 = ends.start.y + u.y * b.offsetFromStart;
      const bx2 = bx1 + u.x * b.length;
      const by2 = by1 + u.y * b.length;
      const inX = -outN.x * b.depth;
      const inY = -outN.y * b.depth;
      dxf.addPolyline(
        '05_DAM_REM',
        [toCad(bx1, by1), toCad(bx2, by2), toCad(bx2 + inX, by2 + inY), toCad(bx1 + inX, by1 + inY)],
        true
      );
    }

    for (const cb of wall.curtainBoxes) {
      const cx1 = ends.start.x + u.x * cb.offsetFromStart;
      const cy1 = ends.start.y + u.y * cb.offsetFromStart;
      const cx2 = cx1 + u.x * cb.length;
      const cy2 = cy1 + u.y * cb.length;
      const inX = -outN.x * cb.width;
      const inY = -outN.y * cb.width;
      dxf.addPolyline(
        '05_DAM_REM',
        [toCad(cx1, cy1), toCad(cx2, cy2), toCad(cx2 + inX, cy2 + inY), toCad(cx1 + inX, cy1 + inY)],
        true
      );
    }

    // MEP Points (Wall-mounted — straight or curved)
    for (const pt of wall.mepPoints) {
      const ptInfo = getPointOnWall(room, wall, pt.offsetFromStart);
      const mp = ptInfo
        ? toCad(ptInfo.point.x - ptInfo.outwardNormal.x * 80, ptInfo.point.y - ptInfo.outwardNormal.y * 80)
        : toCad(
            ends.start.x + u.x * pt.offsetFromStart - outN.x * 80,
            ends.start.y + u.y * pt.offsetFromStart - outN.y * 80
          );
      dxf.addCircle('06_MEP_DIEN_NUOC', mp.x, mp.y, 65);
      dxf.addText('06_MEP_DIEN_NUOC', mp.x + 80, mp.y, 85, `${pt.category.toUpperCase()} Z+${pt.elevationZ}`);
    }
  });

  // Free Interior / Ceiling / Floor MEP Points
  for (const pt of room.mepPoints || []) {
    const mp = toCad(pt.x, pt.y);
    dxf.addCircle('06_MEP_DIEN_NUOC', mp.x, mp.y, 65);
    dxf.addCircle('06_MEP_DIEN_NUOC', mp.x, mp.y, 95);
    dxf.addText('06_MEP_DIEN_NUOC', mp.x + 110, mp.y, 85, `${pt.category.toUpperCase()} Z+${pt.elevationZ}`);
  }

  // 1b. Aligned 3-tier CAD dims ("Bằng dim" + "Cắt dim" + 45° ticks) on 07_DIM
  const cadDims = buildAlignedCadDimChains(room);
  for (const seg of cadDims.segments) {
    const p1 = toCad(seg.p1.x, seg.p1.y);
    const p2 = toCad(seg.p2.x, seg.p2.y);
    dxf.addLine('07_DIM', p1.x, p1.y, p2.x, p2.y);
    // Cut extension ticks
    const e1a = toCad(seg.p1.x - seg.outN.x * 110, seg.p1.y - seg.outN.y * 110);
    const e1b = toCad(seg.p1.x + seg.outN.x * 65, seg.p1.y + seg.outN.y * 65);
    const e2a = toCad(seg.p2.x - seg.outN.x * 110, seg.p2.y - seg.outN.y * 110);
    const e2b = toCad(seg.p2.x + seg.outN.x * 65, seg.p2.y + seg.outN.y * 65);
    dxf.addLine('07_DIM', e1a.x, e1a.y, e1b.x, e1b.y);
    dxf.addLine('07_DIM', e2a.x, e2a.y, e2b.x, e2b.y);
    const cleanLbl = seg.label.replace(/Đ/g, 'D').replace(/đ/g, 'd').replace(/🔒/g, '').trim();
    dxf.addText('07_DIM', (p1.x + p2.x) / 2, (p1.y + p2.y) / 2 + 45, 110, cleanLbl);
  }

  // 2. Columns / Shafts (02_COT_HOPKT) using exact 0mm world rect or Native CIRCLE for round columns
  for (const col of room.columns) {
    const rect = getColumnWorldRect(room, col);
    if (col.shape === 'round') {
      const center = toCad(rect.x + rect.w / 2, rect.y + rect.h / 2);
      const r = col.width / 2;
      dxf.addCircle('02_COT_HOPKT', center.x, center.y, r);
      // Crosshair lines inside round column
      dxf.addLine('02_COT_HOPKT', center.x - r * 0.7, center.y, center.x + r * 0.7, center.y);
      dxf.addLine('02_COT_HOPKT', center.x, center.y - r * 0.7, center.x, center.y + r * 0.7);
      dxf.addText('08_TEXT', center.x + r + 60, center.y, 95, `D${col.width}`);
    } else {
      const pts = [
        toCad(rect.x, rect.y),
        toCad(rect.x + rect.w, rect.y),
        toCad(rect.x + rect.w, rect.y + rect.h),
        toCad(rect.x, rect.y + rect.h),
      ];
      dxf.addPolyline('02_COT_HOPKT', pts, true);
      // Cross diagonal hatch lines
      dxf.addLine('02_COT_HOPKT', pts[0].x, pts[0].y, pts[2].x, pts[2].y);
      dxf.addLine('02_COT_HOPKT', pts[1].x, pts[1].y, pts[3].x, pts[3].y);
    }

    // 4-way laser dim rays for freestanding columns
    if (!col.attachedWallId) {
      const rays = computeColumnFourWayRays(room, col);
      for (const hit of [rays.left, rays.right, rays.top, rays.bottom]) {
        if (!hit || hit.distanceMm <= 0) continue;
        const p1 = toCad(hit.origin.x, hit.origin.y);
        const p2 = toCad(hit.hit.x, hit.hit.y);
        dxf.addLine('07_DIM', p1.x, p1.y, p2.x, p2.y);
        dxf.addText('07_DIM', (p1.x + p2.x) / 2, (p1.y + p2.y) / 2 + 40, 90, `${hit.distanceMm}`);
      }
    }
  }

  // 3. Unfolded Elevations placed side-by-side to the right of the floor plan (09_MAT_DUNG)
  const ceilH = room.ceilingHeight || 2700;
  let elevX = originX + box.maxX + 2000;
  const elevY = originY - box.maxY;

  for (const wall of room.walls) {
    const wLen = getWallLengthMm(room, wall);
    dxf.addPolyline(
      '09_MAT_DUNG',
      [
        { x: elevX, y: elevY },
        { x: elevX + wLen, y: elevY },
        { x: elevX + wLen, y: elevY + ceilH },
        { x: elevX, y: elevY + ceilH },
      ],
      true
    );
    dxf.addText('08_TEXT', elevX, elevY + ceilH + 180, 140, `MAT DUNG ${wall.label} (${wLen}x${ceilH})`);

    for (const op of wall.openings) {
      const layer = op.type === 'door' ? '03_CUA_DI' : '04_CUA_SO';
      const x1 = elevX + op.offsetFromStart;
      const y1 = elevY + op.sillHeight;
      dxf.addPolyline(
        layer,
        [
          { x: x1, y: y1 },
          { x: x1 + op.width, y: y1 },
          { x: x1 + op.width, y: y1 + op.height },
          { x: x1, y: y1 + op.height },
        ],
        true
      );
    }

    for (const b of wall.beams) {
      const x1 = elevX + b.offsetFromStart;
      const yTop = elevY + ceilH;
      dxf.addPolyline(
        '05_DAM_REM',
        [
          { x: x1, y: yTop - b.dropHeight },
          { x: x1 + b.length, y: yTop - b.dropHeight },
          { x: x1 + b.length, y: yTop },
          { x: x1, y: yTop },
        ],
        true
      );
    }

    for (const pt of wall.mepPoints) {
      dxf.addCircle('06_MEP_DIEN_NUOC', elevX + pt.offsetFromStart, elevY + pt.elevationZ, 55);
    }

    // Attached columns projected onto wall elevation (02_COT_HOPKT)
    for (const col of room.columns) {
      if (col.attachedWallId === wall.id && col.offsetFromStart !== undefined) {
        const cx1 = elevX + col.offsetFromStart;
        dxf.addPolyline(
          '02_COT_HOPKT',
          [
            { x: cx1, y: elevY },
            { x: cx1 + col.width, y: elevY },
            { x: cx1 + col.width, y: elevY + ceilH },
            { x: cx1, y: elevY + ceilH },
          ],
          true
        );
      }
    }

    elevX += wLen + 1200;
  }
}

export function exportRoomsToDxf(
  project: ProjectData,
  scope: 'room' | 'project',
  activeRoomId: string
): string {
  const dxf = new SimpleDxfBuilder();
  const rooms =
    scope === 'project'
      ? project.rooms
      : project.rooms.filter((r) => r.roomId === activeRoomId);

  let cursorY = 0;
  for (const room of rooms) {
    if (room.vertices.length < 3) continue;
    const box = getBoundingBox(room.vertices);
    drawRoomInDxf(dxf, room, 0, cursorY);
    cursorY -= Math.max(box.height, room.ceilingHeight || 2700) + 3500;
  }
  return dxf.toDxfString();
}
