export interface LabelBoxInput {
  id: string;
  x: number; // Center X (home position, in mm)
  y: number; // Center Y (home position, in mm)
  width: number;
  height: number;
  priority: number; // Higher = stays put; lower = repels away
  fixed?: boolean; // True for physical obstacles like columns
}

interface PlacedBox {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

function overlaps(a: PlacedBox, b: PlacedBox, pad: number): boolean {
  return (
    Math.abs(a.x - b.x) < (a.width + b.width) / 2 + pad &&
    Math.abs(a.y - b.y) < (a.height + b.height) / 2 + pad
  );
}

/**
 * Deterministic AABB Auto-Repel Label Layout Solver:
 * - Always starts from each label's canonical Home Position (x, y).
 * - If a lower-priority label collides with any higher-priority label or fixed obstacle,
 *   it shifts to the nearest collision-free spiral offset.
 * - When the obstacle moves away, the Home Position is clear again, so the label
 *   automatically returns to its exact original Home Position!
 */
export function resolveLabelCollisions(
  items: LabelBoxInput[],
  padMm = 45
): Record<string, { x: number; y: number }> {
  const sorted = [...items].sort((a, b) => {
    if (Boolean(b.fixed) !== Boolean(a.fixed)) return b.fixed ? 1 : -1;
    return b.priority - a.priority;
  });

  const placed: PlacedBox[] = [];
  const result: Record<string, { x: number; y: number }> = {};

  const dirs: [number, number][] = [
    [0, -1],
    [0, 1],
    [-1, 0],
    [1, 0],
    [1, -1],
    [-1, -1],
    [1, 1],
    [-1, 1],
  ];

  for (const item of sorted) {
    if (item.fixed) {
      placed.push({ id: item.id, x: item.x, y: item.y, width: item.width, height: item.height });
      result[item.id] = { x: item.x, y: item.y };
      continue;
    }

    const homeBox: PlacedBox = {
      id: item.id,
      x: item.x,
      y: item.y,
      width: item.width,
      height: item.height,
    };

    const hitsAny = (candidate: PlacedBox) => placed.some((p) => overlaps(candidate, p, padMm));

    if (!hitsAny(homeBox)) {
      placed.push(homeBox);
      result[item.id] = { x: item.x, y: item.y };
      continue;
    }

    // Search outward in concentric rings for the closest collision-free spot
    let best: PlacedBox = homeBox;
    let found = false;
    const stepX = Math.max(140, item.width * 0.45);
    const stepY = Math.max(120, item.height * 0.75);

    for (let ring = 1; ring <= 8 && !found; ring++) {
      for (const [dx, dy] of dirs) {
        const cand: PlacedBox = {
          id: item.id,
          x: Math.round(item.x + dx * stepX * ring),
          y: Math.round(item.y + dy * stepY * ring),
          width: item.width,
          height: item.height,
        };
        if (!hitsAny(cand)) {
          best = cand;
          found = true;
          break;
        }
      }
    }

    placed.push(best);
    result[item.id] = { x: best.x, y: best.y };
  }

  return result;
}
