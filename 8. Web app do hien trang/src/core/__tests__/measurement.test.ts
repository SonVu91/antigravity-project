import { describe, expect, it } from 'vitest';
import { createDefaultProject, createRectRoom } from '../schema';
import { updateWallLength } from '../solver';
import { buildAlignedCadDimChains } from '../cadDims';
import {
  collectUnmeasuredItems,
  formatDimValue,
  isCeilingMeasured,
  isDetailGapMeasured,
  isWallLengthMeasured,
} from '../measurement';

describe('measurement tracking (unmeasured ~ vs measured)', () => {
  it('initializes new rooms and walls as unmeasured', () => {
    const room = createRectRoom('Phòng mới', 3600, 4200, 2700);
    expect(isCeilingMeasured(room)).toBe(false);
    expect(room.walls.every((w) => !isWallLengthMeasured(w))).toBe(true);
    expect(formatDimValue(3600, false)).toBe('~3600');
    expect(formatDimValue(3600, true)).toBe('3600');

    const unmeasured = collectUnmeasuredItems(room);
    // 1 ceiling + 4 walls = 5
    expect(unmeasured.length).toBe(5);
  });

  it('treats legacy rooms without measurement flags as already measured (backward compatibility)', () => {
    const room = createRectRoom('Phòng cũ', 3600, 4200, 2700);
    delete room.ceilingMeasured;
    for (const w of room.walls) {
      delete w.lengthMeasured;
    }
    expect(isCeilingMeasured(room)).toBe(true);
    expect(room.walls.every((w) => isWallLengthMeasured(w))).toBe(true);
    expect(collectUnmeasuredItems(room).length).toBe(0);
  });

  it('solver marks ONLY the edited wall measured and keeps auto-resized opposite wall unmeasured', () => {
    const room = createRectRoom('Phòng test', 3600, 4200, 2700);
    const wallA = room.walls[0]; // top (horizontal)
    const wallC = room.walls[2]; // bottom (opposite horizontal)

    // Edit wall A from 3600 -> 3800
    const res1 = updateWallLength(room, wallA.id, 3800);
    expect(isWallLengthMeasured(res1.room.walls[0])).toBe(true);
    expect(isWallLengthMeasured(res1.room.walls[2])).toBe(false);

    // Confirming wall C with the exact same value (delta = 0) marks it measured!
    const res2 = updateWallLength(res1.room, wallC.id, 3800);
    expect(isWallLengthMeasured(res2.room.walls[2])).toBe(true);
  });

  it('auto-marks remaining detail gap measured when wall + opening width + one side offset are measured', () => {
    const proj = createDefaultProject();
    const room = proj.rooms[0];
    const wallA = room.walls[0];
    const door = wallA.openings[0];

    // Initially neither left nor right gap is measured
    expect(isDetailGapMeasured(room, wallA, 'door', door.id, 'before_item')).toBe(false);
    expect(isDetailGapMeasured(room, wallA, 'door', door.id, 'after_item')).toBe(false);

    // Measure left offset only -> left gap measured, right gap still unmeasured
    door.measuredFields = { ...door.measuredFields, offsetLeft: true };
    expect(isDetailGapMeasured(room, wallA, 'door', door.id, 'before_item')).toBe(true);
    expect(isDetailGapMeasured(room, wallA, 'door', door.id, 'after_item')).toBe(false);

    // Also measure wall length + door width -> right gap becomes mathematically measured!
    wallA.lengthMeasured = true;
    door.measuredFields = { ...door.measuredFields, width: true };
    expect(isDetailGapMeasured(room, wallA, 'door', door.id, 'after_item')).toBe(true);
  });

  it('propagates measured flag to CAD dim chains while keeping DXF labels clean without ~', () => {
    const proj = createDefaultProject();
    const room = proj.rooms[0];
    const layout1 = buildAlignedCadDimChains(room);

    // All wall dim labels stay clean (no ~), while measured === false
    const wallASeg1 = layout1.segments.find((s) => s.tier === 'wall' && s.wallId === room.walls[0].id);
    expect(wallASeg1).toBeDefined();
    expect(wallASeg1!.label).toBe('3600');
    expect(wallASeg1!.measured).toBe(false);

    // After measuring wall A, its segment becomes measured === true
    const updated = updateWallLength(room, room.walls[0].id, 3600).room;
    const layout2 = buildAlignedCadDimChains(updated);
    const wallASeg2 = layout2.segments.find((s) => s.tier === 'wall' && s.wallId === updated.walls[0].id);
    expect(wallASeg2!.measured).toBe(true);
  });
});
