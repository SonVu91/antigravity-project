import type { RoomData } from './schema';
import { getWallLengthMm, isPolygonSelfIntersecting } from './geometry';
import { evaluateDiagonal } from './solver';

export type ValidationSeverity = 'error' | 'warning';

export interface ValidationIssue {
  id: string;
  severity: ValidationSeverity;
  code:
    | 'missing_ceiling'
    | 'wall_discrepancy'
    | 'opening_overflow'
    | 'opening_overlap'
    | 'opening_column_clash'
    | 'self_intersection'
    | 'diagonal_deviation'
    | 'empty_room';
  message: string;
  targetWallId?: string;
  targetOpeningId?: string;
}

export function validateRoom(room: RoomData): ValidationIssue[] {
  const issues: ValidationIssue[] = [];

  if (room.vertices.length < 3 || room.walls.length < 3) {
    issues.push({
      id: `${room.roomId}-empty`,
      severity: 'error',
      code: 'empty_room',
      message: 'Phòng chưa có chu vi tường khép kín.',
    });
    return issues;
  }

  if (room.ceilingHeight <= 0) {
    issues.push({
      id: `${room.roomId}-ceiling`,
      severity: 'error',
      code: 'missing_ceiling',
      message: 'Thiếu chiều cao trần (Trần: ___).',
    });
  }

  if (isPolygonSelfIntersecting(room.vertices)) {
    issues.push({
      id: `${room.roomId}-self-intersect`,
      severity: 'error',
      code: 'self_intersection',
      message: 'Chu vi phòng bị tự cắt nhau — cần chỉnh lại đỉnh tường.',
    });
  }

  for (const wall of room.walls) {
    const geomLen = getWallLengthMm(room, wall);
    if (wall.measuredTotal !== undefined) {
      const diff = wall.measuredTotal - geomLen;
      if (Math.abs(diff) > 5) {
        const sign = diff > 0 ? '+' : '';
        issues.push({
          id: `${wall.id}-discrepancy`,
          severity: 'error',
          code: 'wall_discrepancy',
          targetWallId: wall.id,
          message: `Tường ${wall.label} lệch tổng đo: ${sign}${diff} mm (hình học ${geomLen} / đo ${wall.measuredTotal}).`,
        });
      }
    }

    // Check openings overflow & overlap
    const sorted = [...wall.openings].sort((a, b) => a.offsetFromStart - b.offsetFromStart);
    for (let i = 0; i < sorted.length; i++) {
      const op = sorted[i];
      if (op.offsetFromStart < 0 || op.offsetFromStart + op.width > geomLen + 1) {
        issues.push({
          id: `${op.id}-overflow`,
          severity: 'error',
          code: 'opening_overflow',
          targetWallId: wall.id,
          targetOpeningId: op.id,
          message: `Cửa trên tường ${wall.label} vượt quá chiều dài tường (${geomLen} mm).`,
        });
      }
      if (op.sillHeight + op.height > room.ceilingHeight && room.ceilingHeight > 0) {
        issues.push({
          id: `${op.id}-height-overflow`,
          severity: 'warning',
          code: 'opening_overflow',
          targetWallId: wall.id,
          targetOpeningId: op.id,
          message: `Cửa trên tường ${wall.label} cao hơn trần (${op.sillHeight + op.height} > ${room.ceilingHeight} mm).`,
        });
      }
      if (i > 0) {
        const prev = sorted[i - 1];
        if (prev.offsetFromStart + prev.width > op.offsetFromStart) {
          issues.push({
            id: `${op.id}-overlap`,
            severity: 'error',
            code: 'opening_overlap',
            targetWallId: wall.id,
            targetOpeningId: op.id,
            message: `Hai cửa trên tường ${wall.label} bị chồng lấn lên nhau.`,
          });
        }
      }
    }
  }

  for (const diag of room.diagonals) {
    if (diag.applied) continue;
    const ev = evaluateDiagonal(room, diag);
    if (ev.isOutOfSquare) {
      const sign = ev.diffMm > 0 ? '+' : '';
      issues.push({
        id: `${diag.id}-diag`,
        severity: 'warning',
        code: 'diagonal_deviation',
        message: `Đường chéo lệch ${sign}${ev.diffMm} mm${
          ev.estimatedAngleDeg ? ` (~${ev.estimatedAngleDeg}°)` : ''
        } so với góc vuông 90°.`,
      });
    }
  }

  return issues;
}
