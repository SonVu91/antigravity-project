import { describe, expect, it } from 'vitest';
import {
  applyDiagonalSkew,
  evaluateDiagonal,
  evaluateMeasureExpression,
  updateWallLength,
} from '../solver';
import { createRectRoom } from '../schema';
import { distanceMm, getWallLengthMm } from '../geometry';

describe('solver.ts — Lock-Aware Constraint Solver, Diagonals & Keypad Math', () => {
  it('evaluates quick laser +/- expressions safely', () => {
    expect(evaluateMeasureExpression('2450 + 1150')).toBe(3600);
    expect(evaluateMeasureExpression('3600 - 110 + 50')).toBe(3540);
    expect(evaluateMeasureExpression('  900  ')).toBe(900);
    expect(evaluateMeasureExpression('abc')).toBeNull();
  });

  it('expands opposite unlocked parallel wall to keep rectangle closed at 0mm', () => {
    const room = createRectRoom('R', 3600, 4200);
    const wallA = room.walls[0];
    const res = updateWallLength(room, wallA.id, 4000);
    expect(res.lockedConflict).toBe(false);
    expect(res.discrepancyMm).toBe(0);
    expect(getWallLengthMm(res.room, res.room.walls[0])).toBe(4000);
    // Opposite bottom wall C should also now be 4000
    expect(getWallLengthMm(res.room, res.room.walls[2])).toBe(4000);
  });

  it('reports discrepancy without distorting geometry when opposite wall is locked', () => {
    const room = createRectRoom('R', 3600, 4200);
    room.walls[2].locked = true; // Lock bottom wall C
    const res = updateWallLength(room, room.walls[0].id, 3620);
    expect(res.lockedConflict).toBe(true);
    expect(res.discrepancyMm).toBe(20);
    // Geometry stays 3600 while measuredTotal records 3620
    expect(getWallLengthMm(res.room, res.room.walls[0])).toBe(3600);
    expect(res.room.walls[0].measuredTotal).toBe(3620);
  });

  it('evaluates diagonal deviation and applies optional skew triangulation to 0mm', () => {
    const room = createRectRoom('R', 3000, 4000); // True diagonal is 5000mm
    const diagId = 'd1';
    room.diagonals.push({
      id: diagId,
      vStart: room.vertices[0].id,
      vEnd: room.vertices[2].id,
      measuredLength: 5150,
      applied: false,
    });
    const ev = evaluateDiagonal(room, room.diagonals[0]);
    expect(ev.geometricLengthMm).toBe(5000);
    expect(ev.diffMm).toBe(150);
    expect(ev.isOutOfSquare).toBe(true);
    expect(ev.estimatedAngleDeg).toBeGreaterThan(90);

    const skewed = applyDiagonalSkew(room, diagId);
    expect(skewed.diagonals[0].applied).toBe(true);
    const newDiag = distanceMm(skewed.vertices[0], skewed.vertices[2]);
    expect(Math.abs(newDiag - 5150)).toBeLessThanOrEqual(2);
  });
});
