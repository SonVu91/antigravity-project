import { jsPDF } from 'jspdf';
import { MEP_LABELS, type CompanyProfile, type ProjectData, type RoomData } from '../core/schema';
import {
  computeColumnFourWayRays,
  computeOuterWallPolygon,
  computeRoomNetAreaM2,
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
import {
  formatDimValue,
  isCeilingMeasured,
  isColumnFieldMeasured,
  isMepFieldMeasured,
  isOpeningFieldMeasured,
  isWallLengthMeasured,
} from '../core/measurement';
import { loadBlobFromDb } from '../core/storage';
import { renderAnnotatedPhotoDataUrl } from '../core/media';

function toAsciiSafe(str: string): string {
  return str
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D');
}

async function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

/**
 * Renders crisp Vietnamese text (100% full diacritics, 300 DPI) onto an offscreen canvas
 * and embeds it at exact mm coordinates in jsPDF. Falls back cleanly to ASCII in headless jsdom tests.
 */
function renderVietnameseBlock(
  doc: jsPDF,
  xMm: number,
  yMm: number,
  wMm: number,
  hMm: number,
  drawFn: (ctx: CanvasRenderingContext2D, pxW: number, pxH: number, pxPerMm: number) => void,
  fallbackFn?: () => void
) {
  try {
    if (typeof document !== 'undefined') {
      const pxPerMm = 10; // ~254 DPI crisp print quality
      const pxW = Math.max(10, Math.round(wMm * pxPerMm));
      const pxH = Math.max(10, Math.round(hMm * pxPerMm));
      const canvas = document.createElement('canvas');
      canvas.width = pxW;
      canvas.height = pxH;
      const ctx = canvas.getContext('2d');
      if (ctx) {
        drawFn(ctx, pxW, pxH, pxPerMm);
        const dataUrl = canvas.toDataURL('image/png');
        if (dataUrl.startsWith('data:image/png')) {
          doc.addImage(dataUrl, 'PNG', xMm, yMm, wMm, hMm);
          return;
        }
      }
    }
  } catch {
    // Fallback in non-canvas test environment
  }
  fallbackFn?.();
}

function drawPlanVectorOnPdf(doc: jsPDF, room: RoomData, x: number, y: number, w: number, h: number) {
  doc.setDrawColor(180, 180, 180);
  doc.setLineWidth(0.3);
  doc.rect(x, y, w, h);

  if (room.vertices.length < 3) return;
  const contourPts = getRoomInnerContourPoints(room, 16);
  const box = getBoundingBox(contourPts.length >= 3 ? contourPts : room.vertices);
  const padMm = 950;
  const scale = Math.min(w / Math.max(1000, box.width + padMm * 2), h / Math.max(1000, box.height + padMm * 2));
  const cx = (box.minX + box.maxX) / 2;
  const cy = (box.minY + box.maxY) / 2;
  const toPdf = (px: number, py: number) => ({
    x: x + w / 2 + (px - cx) * scale,
    y: y + h / 2 + (py - cy) * scale,
  });

  room.walls.forEach((wall, idx) => {
    const ends = getWallVertices(room, wall);
    if (!ends) return;
    const poly = computeOuterWallPolygon(room, idx, 16).map((p) => toPdf(p.x, p.y));
    if (poly.length >= 3) {
      doc.setFillColor(70, 85, 105);
      doc.setDrawColor(20, 20, 20);
      doc.setLineWidth(0.3);
      const segs: [number, number][] = [];
      for (let i = 1; i < poly.length; i++) {
        segs.push([poly[i].x - poly[i - 1].x, poly[i].y - poly[i - 1].y]);
      }
      doc.lines(segs, poly[0].x, poly[0].y, [1, 1], 'FD', true);
    }

    const geomLen = getWallLengthMm(room, wall);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    const u = getWallUnitVector(ends.start, ends.end);
    const arc = isWallCurved(wall) ? getWallArcGeometry(room, wall) : null;

    for (const op of wall.openings) {
      const p1Info = getPointOnWall(room, wall, op.offsetFromStart);
      const p2Info = getPointOnWall(room, wall, op.offsetFromStart + op.width);
      const ox1 = p1Info ? p1Info.point.x : ends.start.x + u.x * op.offsetFromStart;
      const oy1 = p1Info ? p1Info.point.y : ends.start.y + u.y * op.offsetFromStart;
      const ox2 = p2Info ? p2Info.point.x : ox1 + u.x * op.width;
      const oy2 = p2Info ? p2Info.point.y : oy1 + u.y * op.width;
      const p1 = toPdf(ox1, oy1);
      const p2 = toPdf(ox2, oy2);
      doc.setDrawColor(op.type === 'door' ? 37 : 6, op.type === 'door' ? 99 : 182, op.type === 'door' ? 235 : 212);
      doc.setLineWidth(0.7);
      doc.line(p1.x, p1.y, p2.x, p2.y);
    }

    const dMid = arc
      ? toPdf(
          arc.midPoint.x + outN.x * ((arc.sagitta > 0 ? wall.thickness : 0) + 420),
          arc.midPoint.y + outN.y * ((arc.sagitta > 0 ? wall.thickness : 0) + 420)
        )
      : toPdf(
          (ends.start.x + ends.end.x) / 2 + outN.x * (wall.thickness + 420),
          (ends.start.y + ends.end.y) / 2 + outN.y * (wall.thickness + 420)
        );
    const wallM = isWallLengthMeasured(wall);
    doc.setFontSize(7);
    doc.setTextColor(wallM ? 30 : 135, wallM ? 30 : 145, wallM ? 30 : 160);
    const wallLbl = arc
      ? `${wall.label}: R${Math.round(arc.radius)} S=${formatDimValue(geomLen, wallM)}`
      : `${wall.label}: ${formatDimValue(geomLen, wallM)}`;
    doc.text(wallLbl, dMid.x, dMid.y, { align: 'center' });

    // Wall-mounted MEP points (straight or curved)
    for (const pt of wall.mepPoints) {
      const ptInfo = getPointOnWall(room, wall, pt.offsetFromStart);
      const mp = ptInfo
        ? toPdf(ptInfo.point.x - ptInfo.outwardNormal.x * 90, ptInfo.point.y - ptInfo.outwardNormal.y * 90)
        : toPdf(
            ends.start.x + u.x * pt.offsetFromStart - outN.x * 90,
            ends.start.y + u.y * pt.offsetFromStart - outN.y * 90
          );
      const zM = isMepFieldMeasured(pt, 'elevationZ');
      doc.setFillColor(239, 68, 68);
      doc.setDrawColor(15, 23, 42);
      doc.setLineWidth(0.2);
      doc.circle(mp.x, mp.y, 1.4, 'FD');
      doc.setFontSize(5.5);
      doc.setTextColor(zM ? 185 : 148, zM ? 28 : 163, zM ? 28 : 184);
      doc.text(
        `${toAsciiSafe(MEP_LABELS[pt.category].short)} ${zM ? `Z+${pt.elevationZ}` : `~Z+${pt.elevationZ}`}`,
        mp.x,
        mp.y - 1.8,
        { align: 'center' }
      );
    }
  });

  // Free Interior / Ceiling / Floor MEP points
  for (const pt of room.mepPoints || []) {
    const mp = toPdf(pt.x, pt.y);
    const zM = isMepFieldMeasured(pt, 'elevationZ');
    doc.setFillColor(217, 119, 6);
    doc.setDrawColor(15, 23, 42);
    doc.setLineWidth(0.2);
    doc.circle(mp.x, mp.y, 1.6, 'FD');
    doc.setFontSize(5.5);
    doc.setTextColor(zM ? 180 : 148, zM ? 83 : 163, zM ? 9 : 184);
    doc.text(
      `${toAsciiSafe(MEP_LABELS[pt.category].short)} ${zM ? `Z+${pt.elevationZ}` : `~Z+${pt.elevationZ}`}`,
      mp.x,
      mp.y - 2.0,
      { align: 'center' }
    );
  }

  // Columns using exact 0mm world rect (rect or round circle) + 4-way rays for freestanding columns
  for (const col of room.columns) {
    const rect = getColumnWorldRect(room, col);
    const tl = toPdf(rect.x, rect.y);
    doc.setFillColor(100, 116, 139);
    doc.setDrawColor(15, 23, 42);
    doc.setLineWidth(0.3);
    if (col.shape === 'round') {
      const rPdf = (col.width / 2) * scale;
      const centerPdf = toPdf(rect.x + rect.w / 2, rect.y + rect.h / 2);
      doc.circle(centerPdf.x, centerPdf.y, rPdf, 'FD');
      doc.setFontSize(5.5);
      doc.setTextColor(30, 30, 30);
      doc.text(`D${col.width}`, centerPdf.x, centerPdf.y + rPdf + 2.2, { align: 'center' });
    } else {
      doc.rect(tl.x, tl.y, rect.w * scale, rect.h * scale, 'FD');
    }

    if (!col.attachedWallId) {
      const rays = computeColumnFourWayRays(room, col);
      const colPosM = isColumnFieldMeasured(col, 'position');
      doc.setDrawColor(217, 119, 6);
      doc.setLineWidth(0.25);
      doc.setFontSize(6);
      doc.setTextColor(colPosM ? 180 : 148, colPosM ? 83 : 163, colPosM ? 9 : 184);
      for (const hit of [rays.left, rays.right, rays.top, rays.bottom]) {
        if (!hit || hit.distanceMm <= 0) continue;
        const p1 = toPdf(hit.origin.x, hit.origin.y);
        const p2 = toPdf(hit.hit.x, hit.hit.y);
        doc.line(p1.x, p1.y, p2.x, p2.y);
        doc.text(
          formatDimValue(hit.distanceMm, colPosM),
          (p1.x + p2.x) / 2,
          (p1.y + p2.y) / 2 - 0.8,
          { align: 'center' }
        );
      }
    }
  }

  const ceilM = isCeilingMeasured(room);
  doc.setFontSize(8);
  doc.setTextColor(ceilM ? 0 : 135, ceilM ? 0 : 145, ceilM ? 0 : 160);
  doc.text(`Tran: ${formatDimValue(room.ceilingHeight, ceilM)} mm`, x + w / 2, y + h / 2, {
    align: 'center',
  });
}

export async function exportProjectToPdf(
  project: ProjectData,
  companyProfile: CompanyProfile,
  scope: 'room' | 'project',
  activeRoomId: string
): Promise<Blob> {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const rooms =
    scope === 'project'
      ? project.rooms
      : project.rooms.filter((r) => r.roomId === activeRoomId);

  let logoDataUrl: string | null = null;
  if (companyProfile.logoBlobKey) {
    const logoBlob = await loadBlobFromDb(companyProfile.logoBlobKey);
    if (logoBlob) logoDataUrl = await blobToDataUrl(logoBlob);
  }

  for (let rIdx = 0; rIdx < rooms.length; rIdx++) {
    const room = rooms[rIdx];
    if (rIdx > 0) doc.addPage();
    const area = computeRoomNetAreaM2(room);

    // Header Title Block (Full Vietnamese Unicode!)
    renderVietnameseBlock(
      doc,
      10,
      10,
      190,
      22,
      (ctx, w, h) => {
        ctx.fillStyle = '#0f172a';
        ctx.fillRect(0, 0, w, h);
        const textX = logoDataUrl ? 250 : 40;
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 42px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText(companyProfile.companyName || 'SITE-SURVEY PRO', textX, 75);
        ctx.fillStyle = '#cbd5e1';
        ctx.font = '30px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText(
          `PHIẾU KHẢO SÁT HIỆN TRẠNG NỘI THẤT (Đơn vị: mm)  ${companyProfile.phone ? '• ' + companyProfile.phone : ''}`,
          textX,
          132
        );
        ctx.fillStyle = '#94a3b8';
        ctx.font = '26px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText(
          `Ngày: ${project.meta.date}  |  Kỹ thuật viên: ${project.meta.surveyor}${companyProfile.website ? '  |  ' + companyProfile.website : ''}`,
          textX,
          184
        );
      },
      () => {
        doc.setFillColor(15, 23, 42);
        doc.rect(10, 10, 190, 22, 'F');
        doc.setTextColor(255, 255, 255);
        doc.setFontSize(11);
        doc.text(toAsciiSafe(companyProfile.companyName || 'SITE-SURVEY PRO'), 14, 18);
      }
    );

    if (logoDataUrl) {
      try {
        doc.addImage(logoDataUrl, 'PNG', 13, 12, 18, 18);
      } catch {
        // Ignore invalid logo format
      }
    }

    // Project & Room Meta Box (Full Vietnamese Unicode!)
    renderVietnameseBlock(
      doc,
      10,
      35,
      190,
      18,
      (ctx, w, h) => {
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, w, h);
        ctx.strokeStyle = '#cbd5e1';
        ctx.lineWidth = 3;
        ctx.strokeRect(2, 2, w - 4, h - 4);
        ctx.fillStyle = '#0f172a';
        ctx.font = 'bold 31px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText(`Công trình: ${project.meta.name}`, 30, 52);
        ctx.fillText(`Khách hàng: ${project.meta.client || '—'}`, 1050, 52);
        ctx.font = '29px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText(`Địa chỉ: ${project.meta.address || '—'}`, 30, 105);
        ctx.fillStyle = '#0369a1';
        ctx.font = 'bold 30px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText(
          `Phòng: ${room.name}   |   Diện tích lọt lòng: ${area.toFixed(2)} m²   |   Chiều cao trần: ${formatDimValue(room.ceilingHeight, isCeilingMeasured(room))} mm`,
          30,
          156
        );
      },
      () => {
        doc.setTextColor(15, 23, 42);
        doc.rect(10, 35, 190, 18);
        doc.setFontSize(9);
        doc.text(toAsciiSafe(`Cong trinh: ${project.meta.name} | Phong: ${room.name}`), 13, 44);
      }
    );

    // 2D Floor Plan Vector
    drawPlanVectorOnPdf(doc, room, 10, 56, 190, 110);

    // Wall Summary Table (Full Vietnamese Unicode!)
    const rowH = 7;
    const tableH = Math.min(115, 14 + room.walls.length * rowH);
    renderVietnameseBlock(
      doc,
      10,
      170,
      190,
      tableH,
      (ctx, w, h, pxPerMm) => {
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, w, h);
        ctx.fillStyle = '#0f172a';
        ctx.font = 'bold 32px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText('BẢNG TỔNG HỢP KÍCH THƯỚC TƯỜNG, CỬA & KỸ THUẬT (mm)', 0, 40);

        const yHead = 6 * pxPerMm;
        const rPx = rowH * pxPerMm;
        ctx.fillStyle = '#f1f5f9';
        ctx.fillRect(0, yHead, w, rPx);
        ctx.strokeStyle = '#cbd5e1';
        ctx.lineWidth = 2;
        ctx.strokeRect(1, yHead, w - 2, rPx);

        ctx.fillStyle = '#0f172a';
        ctx.font = 'bold 26px "Segoe UI", Roboto, Arial, sans-serif';
        ctx.fillText('Tường', 20, yHead + 46);
        ctx.fillText('Dài (mm)', 180, yHead + 46);
        ctx.fillText('Dày', 390, yHead + 46);
        ctx.fillText('Cửa đi / Cửa sổ (W × C / C1–C2)', 540, yHead + 46);
        ctx.fillText('MEP / Dầm / Rèm', 1420, yHead + 46);

        ctx.font = '25px "Segoe UI", Roboto, Arial, sans-serif';
        room.walls.forEach((wall, idx) => {
          const ry = yHead + (idx + 1) * rPx;
          if (ry + rPx > h) return;
          ctx.strokeStyle = '#e2e8f0';
          ctx.strokeRect(1, ry, w - 2, rPx);
          const len = getWallLengthMm(room, wall);
          const wallM = isWallLengthMeasured(wall);
          const diff = (wall.measuredTotal ?? len) - len;
          const lenStr =
            diff !== 0
              ? `${len} [Đo:${wall.measuredTotal}|${diff > 0 ? '+' : ''}${diff}]`
              : formatDimValue(len, wallM);
          const opText =
            wall.openings
              .map((o) => {
                const wStr = formatDimValue(o.width, isOpeningFieldMeasured(o, 'width'));
                const hStr = formatDimValue(o.height, isOpeningFieldMeasured(o, 'height'));
                const sStr = formatDimValue(o.sillHeight, isOpeningFieldMeasured(o, 'sill'));
                return o.type === 'door'
                  ? `CĐ ${wStr}×${hStr}`
                  : `CS ${wStr} (C1:${sStr}/C2:${hStr})`;
              })
              .join(', ') || '—';
          const extra = `MEP:${wall.mepPoints.length} • Dầm:${wall.beams.length} • Rèm:${wall.curtainBoxes.length}`;
          ctx.fillStyle = '#0f172a';
          ctx.fillText(wall.label, 35, ry + 46);
          ctx.fillStyle = diff !== 0 ? '#b45309' : wallM ? '#0f172a' : '#94a3b8';
          ctx.font = wallM ? '25px "Segoe UI", Roboto, Arial, sans-serif' : 'italic 25px "Segoe UI", Roboto, Arial, sans-serif';
          ctx.fillText(lenStr, 145, ry + 46);
          ctx.font = '25px "Segoe UI", Roboto, Arial, sans-serif';
          ctx.fillStyle = '#0f172a';
          ctx.fillText(String(wall.thickness), 415, ry + 46);
          ctx.fillText(opText.slice(0, 44), 540, ry + 46);
          ctx.fillText(extra, 1420, ry + 46);
        });
      },
      () => {
        doc.setFontSize(8);
        doc.text('BANG TONG HOP KICH THUOC TUONG (mm)', 10, 175);
      }
    );

    // Annotated Site Photos Page (if any wall has photos)
    const wallPhotos: {
      wallLabel: string;
      blobKey: string;
      annotations: typeof room.walls[0]['photos'][0]['annotations'];
    }[] = [];
    for (const w of room.walls) {
      for (const p of w.photos) {
        wallPhotos.push({ wallLabel: w.label, blobKey: p.blobKey, annotations: p.annotations });
      }
    }

    if (wallPhotos.length > 0) {
      doc.addPage();
      renderVietnameseBlock(
        doc,
        10,
        10,
        190,
        10,
        (ctx, w, h) => {
          ctx.fillStyle = '#ffffff';
          ctx.fillRect(0, 0, w, h);
          ctx.fillStyle = '#0f172a';
          ctx.font = 'bold 36px "Segoe UI", Roboto, Arial, sans-serif';
          ctx.fillText(`ẢNH HIỆN TRẠNG THỰC TẾ — ${room.name}`, 0, 62);
        },
        () => {
          doc.setFontSize(10);
          doc.text(toAsciiSafe(`ANH HIEN TRANG — ${room.name}`), 10, 16);
        }
      );

      let px = 10;
      let py = 24;
      const cellW = 92;
      const cellH = 68;
      for (const item of wallPhotos) {
        const blob = await loadBlobFromDb(item.blobKey);
        if (!blob) continue;
        try {
          const rendered = await renderAnnotatedPhotoDataUrl(blob, item.annotations, 900);
          const ratio = Math.min(cellW / rendered.width, (cellH - 6) / rendered.height);
          const drawW = rendered.width * ratio;
          const drawH = rendered.height * ratio;
          doc.rect(px, py, cellW, cellH);
          doc.addImage(rendered.dataUrl, 'JPEG', px + (cellW - drawW) / 2, py + 1, drawW, drawH);
          doc.setFontSize(7.5);
          doc.text(`Tuong ${item.wallLabel}`, px + 2, py + cellH - 1.5);
          if (px === 10) {
            px = 108;
          } else {
            px = 10;
            py += cellH + 6;
            if (py > 220) {
              doc.addPage();
              py = 20;
            }
          }
        } catch {
          // Skip broken image
        }
      }
    }
  }

  return doc.output('blob');
}
