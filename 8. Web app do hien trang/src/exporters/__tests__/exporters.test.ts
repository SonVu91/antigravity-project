import { describe, expect, it } from 'vitest';
import { createDefaultProject } from '../../core/schema';
import { exportRoomsToDxf } from '../dxfExporter';
import { exportRoomsToDae } from '../daeExporter';
import { exportProjectToZip, importProjectFromZip } from '../zipBackup';
import { exportProjectToPdf } from '../pdfExporter';

describe('Exporters — DXF (1:1 mm), DAE 3D, PDF A4 & ZIP', () => {
  it('exports valid AutoCAD DXF R2000 with $INSUNITS=4 and all 9 standard layers', () => {
    const proj = createDefaultProject();
    const room = proj.rooms[0];
    room.columns.push({
      id: 'col1',
      kind: 'column',
      x: 0,
      y: 0,
      width: 220,
      depth: 400,
      rotationDeg: 0,
      label: 'C1',
    });
    const dxf = exportRoomsToDxf(proj, 'room', room.roomId);

    expect(dxf).toContain('AC1015');
    expect(dxf).toContain('$INSUNITS\r\n70\r\n4');
    for (const layer of [
      '00_KHUNG_VUONG_90',
      '01_TUONG',
      '02_COT_HOPKT',
      '03_CUA_DI',
      '04_CUA_SO',
      '05_DAM_REM',
      '06_MEP_DIEN_NUOC',
      '07_DIM',
      '08_TEXT',
      '09_MAT_DUNG',
    ]) {
      expect(dxf).toContain(layer);
    }
    // Check exact 0mm dimension value present
    expect(dxf).toContain('3600');
    expect(dxf).toContain('4200');
  });

  it('exports both wall-mounted and free interior MEP points to DXF and DAE', () => {
    const proj = createDefaultProject();
    const room = proj.rooms[0];
    room.walls[0].mepPoints.push({
      id: 'm1',
      category: 'outlet',
      offsetFromStart: 1200,
      elevationZ: 300,
      note: 'Ổ cắm',
    });
    room.mepPoints.push({
      id: 'm2',
      category: 'light_point',
      x: 1800,
      y: 2100,
      elevationZ: 2700,
      note: 'Đèn trần',
    });

    const dxf = exportRoomsToDxf(proj, 'room', room.roomId);
    expect(dxf).toContain('OUTLET Z+300');
    expect(dxf).toContain('LIGHT_POINT Z+2700');

    const dae = exportRoomsToDae(proj, 'room', room.roomId);
    expect(dae).toContain('06_MEP_Markers');
  });

  it('exports valid COLLADA 1.4.1 .dae in millimeters with Z_UP and separate solid groups', () => {
    const proj = createDefaultProject();
    const room = proj.rooms[0];
    room.columns.push({
      id: 'col1',
      kind: 'column',
      x: 0,
      y: 0,
      width: 220,
      depth: 400,
      rotationDeg: 0,
      label: 'C1',
    });
    const dae = exportRoomsToDae(proj, 'room', room.roomId);
    expect(dae).toContain('<unit meter="0.001" name="millimeter"/>');
    expect(dae).toContain('<up_axis>Z_UP</up_axis>');
    expect(dae).toContain('00_KhungVuong_AnToan');
    expect(dae).toContain('01_San');
    expect(dae).toContain('02_Tuong');
    expect(dae).toContain('03_Cot');
  });

  it('round-trips a project via .survey.zip cleanly', async () => {
    const proj = createDefaultProject();
    proj.meta.name = 'Zip Roundtrip Test';
    const blob = await exportProjectToZip(proj);
    expect(blob.size).toBeGreaterThan(100);

    const restored = await importProjectFromZip(blob);
    expect(restored.meta.name).toBe('Zip Roundtrip Test');
    expect(restored.rooms[0].walls.length).toBe(4);
  });

  it('generates a non-empty PDF A4 Blob offline', async () => {
    const proj = createDefaultProject();
    const pdfBlob = await exportProjectToPdf(
      proj,
      {
        companyName: 'CONG TY NOI THAT TEST',
        phone: '0909000111',
        website: 'test.vn',
        defaultSurveyor: 'KTV',
      },
      'room',
      proj.rooms[0].roomId
    );
    expect(pdfBlob.size).toBeGreaterThan(1000);
  });

  it('exports curved walls (Native DXF ARC + segmented 3D DAE) and round columns (Native DXF CIRCLE + 24-seg cylinder)', async () => {
    const proj = createDefaultProject();
    const room = proj.rooms[0];
    // Curve top wall A (3600mm chord, +500mm outward sagitta)
    room.walls[0].arcSagitta = 500;
    room.walls[0].arcMeasured = true;
    // Add round column Ø500 in room center
    room.columns.push({
      id: 'rc-exp',
      kind: 'column',
      shape: 'round',
      x: 1550,
      y: 1850,
      width: 500,
      depth: 500,
      rotationDeg: 0,
      label: 'Cột tròn',
    });

    const dxf = exportRoomsToDxf(proj, 'room', room.roomId);
    // Native AutoCAD ARC for curved wall & Native CIRCLE for round column
    expect(dxf).toContain('0\r\nARC\r\n8\r\n01_TUONG');
    expect(dxf).toContain('0\r\nCIRCLE\r\n8\r\n02_COT_HOPKT');
    expect(dxf).toContain('R');
    expect(dxf).toContain('D500');

    const dae = exportRoomsToDae(proj, 'room', room.roomId);
    expect(dae).toContain('02_Tuong');
    expect(dae).toContain('03_Cot');
    expect(dae.length).toBeGreaterThan(5000);

    const pdfBlob = await exportProjectToPdf(
      proj,
      {
        companyName: 'CONG TY NOI THAT TEST',
        phone: '',
        website: '',
        defaultSurveyor: 'KTV',
      },
      'room',
      room.roomId
    );
    expect(pdfBlob.size).toBeGreaterThan(1000);
  });
});
