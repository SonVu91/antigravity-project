import { describe, expect, it } from 'vitest';
import { validateRoom } from '../validator';
import { createRectRoom } from '../schema';

describe('validator.ts — Real-time Room Validation', () => {
  it('returns 0 issues for a clean room', () => {
    const room = createRectRoom('Clean', 3600, 4200, 2700);
    expect(validateRoom(room)).toHaveLength(0);
  });

  it('detects missing ceiling height, wall discrepancy, and overlapping openings', () => {
    const room = createRectRoom('Bad', 3600, 4200, 0);
    room.walls[0].measuredTotal = 3650; // +50mm discrepancy
    room.walls[0].openings.push(
      {
        id: 'op1',
        type: 'door',
        subType: 'single_swing',
        offsetFromStart: 500,
        width: 900,
        sillHeight: 0,
        height: 2200,
        swingDirection: 'inward_right',
        hasLeaf: true,
      },
      {
        id: 'op2',
        type: 'window',
        subType: 'casement',
        offsetFromStart: 1200, // overlaps op1 (500+900=1400 > 1200)
        width: 1000,
        sillHeight: 900,
        height: 1400,
        swingDirection: 'none',
        hasLeaf: true,
      }
    );

    const issues = validateRoom(room);
    const codes = issues.map((i) => i.code);
    expect(codes).toContain('missing_ceiling');
    expect(codes).toContain('wall_discrepancy');
    expect(codes).toContain('opening_overlap');
  });
});
