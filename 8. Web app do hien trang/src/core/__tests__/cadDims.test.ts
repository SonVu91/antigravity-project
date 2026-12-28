import { describe, expect, it } from 'vitest';
import { buildAlignedCadDimChains } from '../cadDims';
import { createLShapeRoom, createRectRoom } from '../schema';

describe('cadDims.ts — Bằng Dim 3 Lớp & Cắt Dim Chuẩn TCVN', () => {
  it('aligns all walls on the same face onto a single straight dim line and generates overall dim', () => {
    // L-shape room has 2 right-facing walls (x=4500 and x=2400) and 2 bottom-facing walls (y=2400 and y=4200)
    const lRoom = createLShapeRoom('L');
    const layout = buildAlignedCadDimChains(lRoom);

    const rightWallDims = layout.segments.filter((s) => s.side === 'right' && s.tier === 'wall');
    expect(rightWallDims).toHaveLength(2);
    // Both right-facing walls must share the EXACT SAME aligned X coordinate ("Bằng dim"!)
    expect(rightWallDims[0].p1.x).toBe(rightWallDims[1].p1.x);
    expect(rightWallDims[0].textRot).toBe(-90);

    // Must auto-generate overall dim on right side (4200mm) and bottom side (4500mm)
    const rightOverall = layout.segments.find((s) => s.side === 'right' && s.tier === 'overall');
    expect(rightOverall?.lengthMm).toBe(4200);

    const bottomOverall = layout.segments.find((s) => s.side === 'bottom' && s.tier === 'overall');
    expect(bottomOverall?.lengthMm).toBe(4500);
  });

  it('keeps slanted trapezoid walls on parallel CAD dims with TCVN rotation', () => {
    const room = createRectRoom('Trap', 3600, 4200);
    room.vertices[2] = { ...room.vertices[2], y: 5000 }; // Slant bottom wall C
    const layout = buildAlignedCadDimChains(room);
    const slanted = layout.segments.filter((s) => s.side === 'slanted' && s.tier === 'wall');
    expect(slanted).toHaveLength(1);
    expect(slanted[0].lengthMm).toBe(3688);
    expect(Math.abs(slanted[0].textRot)).toBeGreaterThan(5);
  });
});
