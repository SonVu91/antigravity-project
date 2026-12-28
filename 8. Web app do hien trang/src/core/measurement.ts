import {
  MEP_LABELS,
  type Beam,
  type ColumnItem,
  type CurtainBox,
  type MepPoint,
  type Opening,
  type ProjectData,
  type RoomData,
  type RoomMepPoint,
  type Wall,
} from './schema';
import { getWallArcGeometry, getWallLengthMm, isWallCurved } from './geometry';

/**
 * Backward-compatible measurement helpers:
 * - Legacy saved objects where `measuredFields` / `lengthMeasured` / `ceilingMeasured` is `undefined`
 *   default to `true` (measured) so existing completed projects remain crisp.
 * - Newly created rooms & objects explicitly initialize these flags to `false`.
 */

export function isCeilingMeasured(room: RoomData): boolean {
  return room.ceilingMeasured !== false;
}

export function isWallLengthMeasured(wall: Wall): boolean {
  return wall.lengthMeasured !== false;
}

export function isWallArcMeasured(wall: Wall): boolean {
  if (!isWallCurved(wall)) return true;
  return wall.arcMeasured !== false;
}

export function isOpeningFieldMeasured(
  op: Opening,
  field: 'width' | 'height' | 'sill' | 'offsetLeft' | 'offsetRight' | 'position'
): boolean {
  if (!op.measuredFields) return true;
  if (field === 'position') {
    return Boolean(op.measuredFields.offsetLeft || op.measuredFields.offsetRight);
  }
  if (field === 'sill' && op.type === 'door') return true;
  return Boolean(op.measuredFields[field]);
}

export function isColumnFieldMeasured(
  col: ColumnItem,
  field: 'width' | 'depth' | 'offsetLeft' | 'offsetRight' | 'position'
): boolean {
  if (!col.measuredFields) return true;
  if (field === 'position') {
    if (col.attachedWallId) {
      return Boolean(col.measuredFields.offsetLeft || col.measuredFields.offsetRight || col.measuredFields.position);
    }
    return Boolean(col.measuredFields.position);
  }
  return Boolean(col.measuredFields[field]);
}

export function isBeamFieldMeasured(beam: Beam, field: 'dropHeight' | 'depth'): boolean {
  if (!beam.measuredFields) return true;
  return Boolean(beam.measuredFields[field]);
}

export function isCurtainFieldMeasured(cb: CurtainBox, field: 'width' | 'depth'): boolean {
  if (!cb.measuredFields) return true;
  return Boolean(cb.measuredFields[field]);
}

export function isMepFieldMeasured(
  pt: MepPoint | RoomMepPoint,
  field: 'position' | 'elevationZ'
): boolean {
  if (!pt.measuredFields) return true;
  return Boolean(pt.measuredFields[field]);
}

/**
 * Smart math check for detail wall gap segments next to an opening or attached column:
 * - Left gap (`before_item`) is measured if `offsetLeft` is measured, OR if
 *   `offsetRight` + `wall length` + `item width` are all measured (mathematically determined).
 * - Right gap (`after_item`) is measured if `offsetRight` is measured, OR if
 *   `offsetLeft` + `wall length` + `item width` are all measured.
 */
export function isDetailGapMeasured(
  room: RoomData,
  wall: Wall,
  adjacentItemKind: 'door' | 'window' | 'column' | undefined,
  adjacentItemId: string | undefined,
  adjacentSide: 'before_item' | 'after_item' | undefined
): boolean {
  if (!adjacentItemId || !adjacentSide) {
    return isWallLengthMeasured(wall);
  }
  const wallMeas = isWallLengthMeasured(wall);
  if (adjacentItemKind === 'column') {
    const col = room.columns.find((c) => c.id === adjacentItemId);
    if (!col) return wallMeas;
    const leftM = isColumnFieldMeasured(col, 'offsetLeft');
    const rightM = isColumnFieldMeasured(col, 'offsetRight');
    const wM = isColumnFieldMeasured(col, 'width');
    if (adjacentSide === 'before_item') {
      return leftM || (rightM && wallMeas && wM);
    }
    return rightM || (leftM && wallMeas && wM);
  }
  const op = wall.openings.find((o) => o.id === adjacentItemId);
  if (!op) return wallMeas;
  const leftM = isOpeningFieldMeasured(op, 'offsetLeft');
  const rightM = isOpeningFieldMeasured(op, 'offsetRight');
  const wM = isOpeningFieldMeasured(op, 'width');
  if (adjacentSide === 'before_item') {
    return leftM || (rightM && wallMeas && wM);
  }
  return rightM || (leftM && wallMeas && wM);
}

export function formatDimValue(value: number | string, measured: boolean): string {
  return measured ? String(value) : `~${value}`;
}

export interface UnmeasuredItem {
  id: string;
  roomId: string;
  roomName: string;
  category: 'wall' | 'ceiling' | 'opening' | 'column' | 'beam' | 'curtain' | 'mep';
  label: string;
  wallId?: string;
  itemId?: string;
  selectKind?: 'wall' | 'opening' | 'column' | 'mep';
  keypad: {
    kind:
      | 'wall_length'
      | 'wall_arc_sagitta'
      | 'wall_arc_radius'
      | 'ceiling_height'
      | 'opening_width'
      | 'opening_offset'
      | 'opening_height'
      | 'opening_sill'
      | 'column_width'
      | 'column_depth'
      | 'column_offset'
      | 'column_x'
      | 'beam_drop'
      | 'beam_depth'
      | 'curtain_width'
      | 'curtain_depth'
      | 'mep_offset'
      | 'mep_z'
      | 'room_mep_x'
      | 'room_mep_z';
    wallId?: string;
    itemId?: string;
    label: string;
    initialValue: number;
    allowLock?: boolean;
    locked?: boolean;
  };
}

export function collectUnmeasuredItems(room: RoomData): UnmeasuredItem[] {
  const items: UnmeasuredItem[] = [];
  if (room.vertices.length < 3) return items;

  if (!isCeilingMeasured(room)) {
    items.push({
      id: `${room.roomId}-ceiling`,
      roomId: room.roomId,
      roomName: room.name,
      category: 'ceiling',
      label: `Chiều cao trần (~${room.ceilingHeight} mm)`,
      keypad: {
        kind: 'ceiling_height',
        label: 'Chiều cao trần (mm)',
        initialValue: room.ceilingHeight,
      },
    });
  }

  for (const wall of room.walls) {
    const geomLen = getWallLengthMm(room, wall);
    if (!isWallLengthMeasured(wall)) {
      items.push({
        id: `${wall.id}-len`,
        roomId: room.roomId,
        roomName: room.name,
        category: 'wall',
        label: `Tường ${wall.label} — Chiều dài (~${wall.measuredTotal ?? geomLen} mm)`,
        wallId: wall.id,
        selectKind: 'wall',
        keypad: {
          kind: 'wall_length',
          wallId: wall.id,
          label: `Chiều dài Tường ${wall.label} (mm)`,
          initialValue: wall.measuredTotal ?? geomLen,
          allowLock: true,
          locked: wall.locked,
        },
      });
    }

    if (!isWallArcMeasured(wall)) {
      const arc = getWallArcGeometry(room, wall);
      items.push({
        id: `${wall.id}-arc`,
        roomId: room.roomId,
        roomName: room.name,
        category: 'wall',
        label: `Tường ${wall.label} — Độ võng cung h (~${Math.round(Math.abs(wall.arcSagitta ?? 0))} mm${arc ? ` / R${Math.round(arc.radius)}` : ''})`,
        wallId: wall.id,
        selectKind: 'wall',
        keypad: {
          kind: 'wall_arc_sagitta',
          wallId: wall.id,
          label: `Độ võng cung h — Tường ${wall.label} (mm)`,
          initialValue: Math.round(Math.abs(wall.arcSagitta ?? 0)),
        },
      });
    }

    wall.openings.forEach((op, idx) => {
      const kindName = op.type === 'door' ? 'Cửa đi' : 'Cửa sổ';
      const tag = `${kindName} #${idx + 1} (Tường ${wall.label})`;
      if (!isOpeningFieldMeasured(op, 'width')) {
        items.push({
          id: `${op.id}-w`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'opening',
          label: `${tag} — Rộng W (~${op.width} mm)`,
          wallId: wall.id,
          itemId: op.id,
          selectKind: 'opening',
          keypad: {
            kind: 'opening_width',
            wallId: wall.id,
            itemId: op.id,
            label: `Chiều rộng ${kindName} — Tường ${wall.label} (mm)`,
            initialValue: op.width,
          },
        });
      }
      if (!isOpeningFieldMeasured(op, 'position')) {
        items.push({
          id: `${op.id}-pos`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'opening',
          label: `${tag} — Vị trí mép L (~${op.offsetFromStart} mm)`,
          wallId: wall.id,
          itemId: op.id,
          selectKind: 'opening',
          keypad: {
            kind: 'opening_offset',
            wallId: wall.id,
            itemId: op.id,
            label: `${kindName} cách mép trái Tường ${wall.label} (mm)`,
            initialValue: op.offsetFromStart,
          },
        });
      }
      if (op.type === 'window' && !isOpeningFieldMeasured(op, 'sill')) {
        items.push({
          id: `${op.id}-c1`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'opening',
          label: `${tag} — Cao bệ C1 (~${op.sillHeight} mm)`,
          wallId: wall.id,
          itemId: op.id,
          selectKind: 'opening',
          keypad: {
            kind: 'opening_sill',
            wallId: wall.id,
            itemId: op.id,
            label: `Cao bệ cửa sổ C1 — Tường ${wall.label} (mm)`,
            initialValue: op.sillHeight,
          },
        });
      }
      if (!isOpeningFieldMeasured(op, 'height')) {
        items.push({
          id: `${op.id}-h`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'opening',
          label: `${tag} — Chiều cao ${op.type === 'door' ? 'C' : 'C2'} (~${op.height} mm)`,
          wallId: wall.id,
          itemId: op.id,
          selectKind: 'opening',
          keypad: {
            kind: 'opening_height',
            wallId: wall.id,
            itemId: op.id,
            label: `${op.type === 'door' ? 'Cao cửa đi C' : 'Cao cánh cửa sổ C2'} — Tường ${wall.label} (mm)`,
            initialValue: op.height,
          },
        });
      }
    });

    wall.beams.forEach((b, idx) => {
      if (!isBeamFieldMeasured(b, 'dropHeight')) {
        items.push({
          id: `${b.id}-drop`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'beam',
          label: `Dầm #${idx + 1} (Tường ${wall.label}) — Hạ trần H (~${b.dropHeight} mm)`,
          wallId: wall.id,
          selectKind: 'wall',
          keypad: {
            kind: 'beam_drop',
            wallId: wall.id,
            itemId: b.id,
            label: `Hạ trần Dầm — Tường ${wall.label} (mm)`,
            initialValue: b.dropHeight,
          },
        });
      }
      if (!isBeamFieldMeasured(b, 'depth')) {
        items.push({
          id: `${b.id}-depth`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'beam',
          label: `Dầm #${idx + 1} (Tường ${wall.label}) — Nhô sâu (~${b.depth} mm)`,
          wallId: wall.id,
          selectKind: 'wall',
          keypad: {
            kind: 'beam_depth',
            wallId: wall.id,
            itemId: b.id,
            label: `Bề dày Dầm — Tường ${wall.label} (mm)`,
            initialValue: b.depth,
          },
        });
      }
    });

    wall.curtainBoxes.forEach((cb, idx) => {
      if (!isCurtainFieldMeasured(cb, 'width')) {
        items.push({
          id: `${cb.id}-w`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'curtain',
          label: `Hộp rèm #${idx + 1} (Tường ${wall.label}) — Rộng (~${cb.width} mm)`,
          wallId: wall.id,
          selectKind: 'wall',
          keypad: {
            kind: 'curtain_width',
            wallId: wall.id,
            itemId: cb.id,
            label: `Rộng hộp rèm — Tường ${wall.label} (mm)`,
            initialValue: cb.width,
          },
        });
      }
      if (!isCurtainFieldMeasured(cb, 'depth')) {
        items.push({
          id: `${cb.id}-d`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'curtain',
          label: `Hộp rèm #${idx + 1} (Tường ${wall.label}) — Sâu (~${cb.depth} mm)`,
          wallId: wall.id,
          selectKind: 'wall',
          keypad: {
            kind: 'curtain_depth',
            wallId: wall.id,
            itemId: cb.id,
            label: `Sâu hộp rèm — Tường ${wall.label} (mm)`,
            initialValue: cb.depth,
          },
        });
      }
    });

    wall.mepPoints.forEach((pt) => {
      const meta = MEP_LABELS[pt.category];
      if (!isMepFieldMeasured(pt, 'position')) {
        items.push({
          id: `${pt.id}-pos`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'mep',
          label: `${meta.name} (Tường ${wall.label}) — Vị trí L (~${pt.offsetFromStart} mm)`,
          wallId: wall.id,
          itemId: pt.id,
          selectKind: 'mep',
          keypad: {
            kind: 'mep_offset',
            wallId: wall.id,
            itemId: pt.id,
            label: `${meta.name} cách mép trái Tường ${wall.label} (mm)`,
            initialValue: pt.offsetFromStart,
          },
        });
      }
      if (!isMepFieldMeasured(pt, 'elevationZ')) {
        items.push({
          id: `${pt.id}-z`,
          roomId: room.roomId,
          roomName: room.name,
          category: 'mep',
          label: `${meta.name} (Tường ${wall.label}) — Cao độ Z (~+${pt.elevationZ} mm)`,
          wallId: wall.id,
          itemId: pt.id,
          selectKind: 'mep',
          keypad: {
            kind: 'mep_z',
            wallId: wall.id,
            itemId: pt.id,
            label: `${meta.name} — Cao độ Z Tường ${wall.label} (mm)`,
            initialValue: pt.elevationZ,
          },
        });
      }
    });
  }

  for (const col of room.columns) {
    const isRound = col.shape === 'round';
    if (!isColumnFieldMeasured(col, 'width')) {
      items.push({
        id: `${col.id}-w`,
        roomId: room.roomId,
        roomName: room.name,
        category: 'column',
        label: isRound
          ? `${col.label} — Đường kính Ø (~${col.width} mm)`
          : `${col.label} — Rộng (~${col.width} mm)`,
        itemId: col.id,
        selectKind: 'column',
        keypad: {
          kind: 'column_width',
          itemId: col.id,
          label: isRound ? `Đường kính Ø ${col.label} (mm)` : `Chiều rộng ${col.label} (mm)`,
          initialValue: col.width,
        },
      });
    }
    if (!isRound && !isColumnFieldMeasured(col, 'depth')) {
      items.push({
        id: `${col.id}-d`,
        roomId: room.roomId,
        roomName: room.name,
        category: 'column',
        label: `${col.label} — Sâu (~${col.depth} mm)`,
        itemId: col.id,
        selectKind: 'column',
        keypad: {
          kind: 'column_depth',
          itemId: col.id,
          label: `Chiều sâu ${col.label} (mm)`,
          initialValue: col.depth,
        },
      });
    }
    if (!isColumnFieldMeasured(col, 'position')) {
      items.push({
        id: `${col.id}-pos`,
        roomId: room.roomId,
        roomName: room.name,
        category: 'column',
        label: col.attachedWallId
          ? `${col.label} — Vị trí áp tường (~${col.offsetFromStart ?? 0} mm)`
          : `${col.label} — Vị trí giữa phòng`,
        itemId: col.id,
        selectKind: 'column',
        keypad: col.attachedWallId
          ? {
              kind: 'column_offset',
              itemId: col.id,
              label: `Vị trí ${col.label} cách mép trái tường (mm)`,
              initialValue: col.offsetFromStart ?? 0,
            }
          : {
              kind: 'column_x',
              itemId: col.id,
              label: `Tọa độ X ${col.label} (mm)`,
              initialValue: col.x,
            },
      });
    }
  }

  for (const pt of room.mepPoints || []) {
    const meta = MEP_LABELS[pt.category];
    if (!isMepFieldMeasured(pt, 'position')) {
      items.push({
        id: `${pt.id}-pos`,
        roomId: room.roomId,
        roomName: room.name,
        category: 'mep',
        label: `${meta.name} (Giữa phòng) — Vị trí X/Y`,
        itemId: pt.id,
        selectKind: 'mep',
        keypad: {
          kind: 'room_mep_x',
          itemId: pt.id,
          label: `${meta.name} — Tọa độ X (mm)`,
          initialValue: pt.x,
        },
      });
    }
    if (!isMepFieldMeasured(pt, 'elevationZ')) {
      items.push({
        id: `${pt.id}-z`,
        roomId: room.roomId,
        roomName: room.name,
        category: 'mep',
        label: `${meta.name} (Giữa phòng) — Cao độ Z (~+${pt.elevationZ} mm)`,
        itemId: pt.id,
        selectKind: 'mep',
        keypad: {
          kind: 'room_mep_z',
          itemId: pt.id,
          label: `${meta.name} — Cao độ Z (mm)`,
          initialValue: pt.elevationZ,
        },
      });
    }
  }

  return items;
}

export function collectProjectUnmeasuredItems(
  project: ProjectData,
  scope: 'room' | 'project',
  activeRoomId: string
): UnmeasuredItem[] {
  const rooms =
    scope === 'project'
      ? project.rooms
      : project.rooms.filter((r) => r.roomId === activeRoomId);
  return rooms.flatMap((r) => collectUnmeasuredItems(r));
}
