import { jsPDF } from 'jspdf';
import type { CompanyProfile, ProjectData, RoomData } from '../core/schema';
import {
  computeOuterWallQuad,
  computeRoomNetAreaM2,
  getBoundingBox,
  getWallLengthMm,
  getWallOutwardNormal,
  getWallUnitVector,
  getWallVertices,
} from '../core/geometry';
import { loadBlobFromDb } from '../core/storage';
import { renderAnnotatedPhotoDataUrl } from '../core/media';

/**
 * Strips Vietnamese diacritics for built-in jsPDF Helvetica fallback
 * while keeping crisp, readable technical labels (100% offline, zero font corruption).
 */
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

function drawPlanVectorOnPdf(doc: jsPDF, room: RoomData, x: number, y: number, w: number, h: number) {
  // Border box
  doc.setDrawColor(180, 180, 180);
  doc.setLineWidth(0.3);
  doc.rect(x, y, w, h);

  if (room.vertices.length < 3) return;
  const box = getBoundingBox(room.vertices);
  const padMm = 900;
  const scale = Math.min(w / Math.max(1000, box.width + padMm * 2), h / Math.max(1000, box.height + padMm * 2));
  const cx = (box.minX + box.maxX) / 2;
  const cy = (box.minY + box.maxY) / 2;
  const toPdf = (px: number, py: number) => ({
    x: x + w / 2 + (px - cx) * scale,
    y: y + h / 2 + (py - cy) * scale,
  });

  // Walls (filled dark gray, crisp vector lines)
  room.walls.forEach((wall, idx) => {
    const ends = getWallVertices(room, wall);
    if (!ends) return;
    const quad = computeOuterWallQuad(room, idx).map((p) => toPdf(p.x, p.y));
    doc.setFillColor(70, 85, 105);
    doc.setDrawColor(20, 20, 20);
    doc.setLineWidth(0.3);
    doc.lines(
      [
        [quad[1].x - quad[0].x, quad[1].y - quad[0].y],
        [quad[2].x - quad[1].x, quad[2].y - quad[1].y],
        [quad[3].x - quad[2].x, quad[3].y - quad[2].y],
      ],
      quad[0].x,
      quad[0].y,
      [1, 1],
      'FD',
      true
    );

    const geomLen = getWallLengthMm(room, wall);
    const outN = getWallOutwardNormal(ends.start, ends.end);
    const u = getWallUnitVector(ends.start, ends.end);

    // Openings
    for (const op of wall.openings) {
      const ox1 = ends.start.x + u.x * op.offsetFromStart;
      const oy1 = ends.start.y + u.y * op.offsetFromStart;
      const ox2 = ox1 + u.x * op.width;
      const oy2 = oy1 + u.y * op.width;
      const p1 = toPdf(ox1, oy1);
      const p2 = toPdf(ox2, oy2);
      doc.setDrawColor(op.type === 'door' ? 37 : 6, op.type === 'door' ? 99 : 182, op.type === 'door' ? 235 : 212);
      doc.setLineWidth(0.7);
      doc.line(p1.x, p1.y, p2.x, p2.y);
    }

    // Dim text outside wall
    const dMid = toPdf(
      (ends.start.x + ends.end.x) / 2 + outN.x * (wall.thickness + 380),
      (ends.start.y + ends.end.y) / 2 + outN.y * (wall.thickness + 380)
    );
    doc.setFontSize(7);
    doc.setTextColor(30, 30, 30);
    doc.text(`${wall.label}: ${geomLen}`, dMid.x, dMid.y, { align: 'center' });
  });

  // Columns
  for (const col of room.columns) {
    const tl = toPdf(col.x, col.y);
    doc.setFillColor(100, 116, 139);
    doc.setDrawColor(15, 23, 42);
    doc.setLineWidth(0.3);
    doc.rect(tl.x, tl.y, col.width * scale, col.depth * scale, 'FD');
  }

  // Ceiling height in center
  doc.setFontSize(8);
  doc.setTextColor(0, 0, 0);
  doc.text(`Tran: ${room.ceilingHeight} mm`, x + w / 2, y + h / 2, { align: 'center' });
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

    // Header Title Block
    doc.setFillColor(15, 23, 42);
    doc.rect(10, 10, 190, 22, 'F');
    if (logoDataUrl) {
      try {
        doc.addImage(logoDataUrl, 'PNG', 13, 12, 18, 18);
      } catch {
        // Ignore invalid logo format
      }
    }
    const textX = logoDataUrl ? 35 : 14;
    doc.setTextColor(255, 255, 255);
    doc.setFontSize(11);
    doc.text(toAsciiSafe(companyProfile.companyName || 'SITE-SURVEY PRO'), textX, 18);
    doc.setFontSize(8);
    doc.text(
      toAsciiSafe(
        `PHIEU KHAO SAT HIEN TRANG (Don vi: mm) | ${companyProfile.phone || ''} ${companyProfile.website || ''}`
      ),
      textX,
      24
    );
    doc.text(toAsciiSafe(`Ngay: ${project.meta.date} | KTV: ${project.meta.surveyor}`), textX, 29);

    // Project & Room Meta Box
    doc.setTextColor(15, 23, 42);
    doc.setDrawColor(200, 200, 200);
    doc.rect(10, 35, 190, 18);
    doc.setFontSize(9);
    doc.text(toAsciiSafe(`Cong trinh: ${project.meta.name}`), 13, 41);
    doc.text(toAsciiSafe(`Khach hang: ${project.meta.client || '-'}`), 115, 41);
    doc.text(toAsciiSafe(`Dia chi: ${project.meta.address || '-'}`), 13, 47);
    const area = computeRoomNetAreaM2(room);
    doc.text(
      toAsciiSafe(`Phong: ${room.name} | Dien tich lot long: ${area.toFixed(2)} m2 | Tran: ${room.ceilingHeight} mm`),
      13,
      51.5
    );

    // 2D Floor Plan Vector
    drawPlanVectorOnPdf(doc, room, 10, 56, 190, 112);

    // Wall Summary Table
    let y = 174;
    doc.setFontSize(9);
    doc.setTextColor(15, 23, 42);
    doc.text('BANG TONG HOP KICH THUOC TUONG & CUA (mm)', 10, y);
    y += 4;
    doc.setFillColor(241, 245, 249);
    doc.rect(10, y, 190, 6, 'F');
    doc.setFontSize(7.5);
    doc.text('Tuong', 12, y + 4.2);
    doc.text('Dai (mm)', 28, y + 4.2);
    doc.text('Day', 50, y + 4.2);
    doc.text('Cua di / Cua so (W x C / C1-C2)', 65, y + 4.2);
    doc.text('MEP / Dam / Rem', 148, y + 4.2);
    y += 6;

    for (const w of room.walls) {
      if (y > 275) {
        doc.addPage();
        y = 18;
      }
      const len = getWallLengthMm(room, w);
      const opText =
        w.openings
          .map((o) =>
            o.type === 'door'
              ? `CD ${o.width}x${o.height}`
              : `CS ${o.width} (C1:${o.sillHeight}/C2:${o.height})`
          )
          .join(', ') || '-';
      const extraText = `MEP:${w.mepPoints.length} Dam:${w.beams.length} Rem:${w.curtainBoxes.length}`;
      doc.setDrawColor(226, 232, 240);
      doc.rect(10, y, 190, 6);
      doc.text(w.label, 14, y + 4.2);
      doc.text(String(len), 28, y + 4.2);
      doc.text(String(w.thickness), 50, y + 4.2);
      doc.text(toAsciiSafe(opText).slice(0, 48), 65, y + 4.2);
      doc.text(extraText, 148, y + 4.2);
      y += 6;
    }

    // Annotated Site Photos Page (if any wall has photos)
    const wallPhotos: { wallLabel: string; blobKey: string; annotations: typeof room.walls[0]['photos'][0]['annotations'] }[] = [];
    for (const w of room.walls) {
      for (const p of w.photos) {
        wallPhotos.push({ wallLabel: w.label, blobKey: p.blobKey, annotations: p.annotations });
      }
    }

    if (wallPhotos.length > 0) {
      doc.addPage();
      doc.setFontSize(10);
      doc.setTextColor(15, 23, 42);
      doc.text(toAsciiSafe(`ANH HIEN TRANG THUC TE — ${room.name}`), 10, 16);
      let px = 10;
      let py = 22;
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
