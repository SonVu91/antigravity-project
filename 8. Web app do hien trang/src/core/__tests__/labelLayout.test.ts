import { describe, expect, it } from 'vitest';
import { resolveLabelCollisions } from '../labelLayout';
import { applyWallSkewToMeasured } from '../solver';
import { createRectRoom } from '../schema';
import { computeVertexAnglesDeg, getWallLengthMm } from '../geometry';

describe('labelLayout.ts & Trapezoid Wall Skew', () => {
  it('repels overlapping labels away from obstacles and springs back to Home Position when clear', () => {
    // Column obstacle directly on top of Ceiling label (1800, 2100)
    const withObstacle = resolveLabelCollisions([
      { id: 'col', x: 1800, y: 2100, width: 400, height: 220, priority: 100, fixed: true },
      { id: 'ceiling', x: 1800, y: 2100, width: 700, height: 180, priority: 70 },
    ]);
    // Ceiling label must have moved away from (1800, 2100)
    const distMoved = Math.hypot(
      withObstacle.ceiling.x - 1800,
      withObstacle.ceiling.y - 2100
    );
    expect(distMoved).toBeGreaterThan(100);

    // Move column far away -> Ceiling label MUST spring back to exact Home Position (1800, 2100)
    const afterMoveAway = resolveLabelCollisions([
      { id: 'col', x: 400, y: 400, width: 400, height: 220, priority: 100, fixed: true },
      { id: 'ceiling', x: 1800, y: 2100, width: 700, height: 180, priority: 70 },
    ]);
    expect(afterMoveAway.ceiling).toEqual({ x: 1800, y: 2100 });
  });

  it('skews only Wall B to 5000mm while keeping Wall D at 4200mm and producing non-90 deg corners', () => {
    const room = createRectRoom('Trap', 3600, 4200);
    room.walls[1].measuredTotal = 5000; // Wall B
    const skewed = applyWallSkewToMeasured(room, room.walls[1].id);

    expect(getWallLengthMm(skewed, skewed.walls[1])).toBe(5000); // Wall B = 5000
    expect(getWallLengthMm(skewed, skewed.walls[3])).toBe(4200); // Wall D stays 4200
    const angles = computeVertexAnglesDeg(skewed.vertices);
    // Bottom-right & bottom-left corners are now non-90° (~77.5° and ~102.5°)
    expect(angles.some((a) => Math.abs(a - 90) > 5)).toBe(true);
  });
});
