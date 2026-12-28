import React from 'react';
import {
  AlertTriangle,
  Lock,
  Trash2,
  Unlock,
  Wand2,
} from 'lucide-react';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import { getWallLengthMm } from '../../core/geometry';
import { evaluateDiagonal } from '../../core/solver';
import {
  DOOR_SUBTYPE_LABELS,
  MEP_LABELS,
  WINDOW_SUBTYPE_LABELS,
  type DoorSubType,
  type MepCategory,
  type SwingDirection,
  type WindowSubType,
} from '../../core/schema';

export const InspectorPanel: React.FC = () => {
  const room = useActiveRoom();
  const selected = useSurveyStore((s) => s.selected);
  const setSelected = useSurveyStore((s) => s.setSelected);
  const openKeypad = useSurveyStore((s) => s.openKeypad);
  const toggleWallLock = useSurveyStore((s) => s.toggleWallLock);
  const updateWallProps = useSurveyStore((s) => s.updateWallProps);
  const updateOpening = useSurveyStore((s) => s.updateOpening);
  const deleteOpening = useSurveyStore((s) => s.deleteOpening);
  const updateColumn = useSurveyStore((s) => s.updateColumn);
  const deleteColumn = useSurveyStore((s) => s.deleteColumn);
  const updateMepPoint = useSurveyStore((s) => s.updateMepPoint);
  const deleteMepPoint = useSurveyStore((s) => s.deleteMepPoint);
  const updateFloorLevel = useSurveyStore((s) => s.updateFloorLevel);
  const deleteFloorLevel = useSurveyStore((s) => s.deleteFloorLevel);
  const deleteBeam = useSurveyStore((s) => s.deleteBeam);
  const deleteCurtainBox = useSurveyStore((s) => s.deleteCurtainBox);
  const applyDiagonalToGeometry = useSurveyStore((s) => s.applyDiagonalToGeometry);
  const deleteDiagonal = useSurveyStore((s) => s.deleteDiagonal);
  const setCeilingHeight = useSurveyStore((s) => s.setCeilingHeight);

  if (!room) return null;

  if (!selected) {
    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="font-bold uppercase tracking-wide opacity-60">Thông số phòng</div>
        <div
          className="rounded-xl border p-3 space-y-2"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <div className="flex items-center justify-between">
            <span className="opacity-75">Tên phòng</span>
            <span className="font-bold">{room.name}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="opacity-75">Cao độ trần</span>
            <button
              type="button"
              onClick={() =>
                openKeypad({
                  kind: 'ceiling_height',
                  label: 'Chiều cao trần (mm)',
                  initialValue: room.ceilingHeight,
                })
              }
              className="rounded-lg border px-2.5 py-1 font-mono font-bold text-sky-400"
              style={{ borderColor: 'var(--border-color)' }}
            >
              {room.ceilingHeight} mm
            </button>
          </div>
          <div className="flex items-center justify-between">
            <span className="opacity-75">Số bức tường</span>
            <span className="font-mono font-bold">{room.walls.length}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="opacity-75">Cột / Hộp KT</span>
            <span className="font-mono font-bold">{room.columns.length}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="opacity-75">Đường chéo đo</span>
            <span className="font-mono font-bold">{room.diagonals.length}</span>
          </div>
        </div>

        {/* Diagonals list with quick Apply Skew */}
        {room.diagonals.length > 0 && (
          <div className="space-y-2">
            <div className="font-bold uppercase tracking-wide opacity-60">Kiểm tra đường chéo</div>
            {room.diagonals.map((d, idx) => {
              const ev = evaluateDiagonal(room, d);
              return (
                <div
                  key={d.id}
                  className="rounded-xl border p-2.5 space-y-1.5"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold">Chéo #{idx + 1}</span>
                    <button
                      type="button"
                      onClick={() => deleteDiagonal(d.id)}
                      className="text-red-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="flex items-center justify-between font-mono">
                    <span>Hình học: {ev.geometricLengthMm}</span>
                    <button
                      type="button"
                      onClick={() =>
                        openKeypad({
                          kind: 'diagonal_length',
                          itemId: d.id,
                          label: `Đường chéo #${idx + 1} đo thực tế (mm)`,
                          initialValue: d.measuredLength,
                        })
                      }
                      className="font-bold text-sky-400 underline"
                    >
                      Đo: {d.measuredLength} mm
                    </button>
                  </div>
                  {ev.isOutOfSquare && !d.applied && (
                    <div className="space-y-1.5">
                      <div className="flex items-center gap-1 text-amber-400">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                        <span>
                          Lệch {ev.diffMm > 0 ? '+' : ''}
                          {ev.diffMm} mm {ev.estimatedAngleDeg ? `(~${ev.estimatedAngleDeg}°)` : ''}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => applyDiagonalToGeometry(d.id)}
                        className="flex w-full items-center justify-center gap-1 rounded-lg bg-amber-600 py-1.5 font-semibold text-white"
                      >
                        <Wand2 className="h-3.5 w-3.5" /> Áp dụng nắn méo hình học
                      </button>
                    </div>
                  )}
                  {d.applied && (
                    <div className="text-emerald-400 font-semibold">Đã nắn góc xéo theo thực tế</div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Quick wall list */}
        <div className="space-y-1.5">
          <div className="font-bold uppercase tracking-wide opacity-60">Danh sách tường</div>
          {room.walls.map((w) => {
            const len = getWallLengthMm(room, w);
            return (
              <button
                key={w.id}
                type="button"
                onClick={() => setSelected({ kind: 'wall', id: w.id })}
                className="flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left hover:border-sky-400"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <span className="font-bold">
                  Tường {w.label} {w.locked ? '🔒' : ''}
                </span>
                <span className="font-mono text-sky-400">
                  {len} mm (dày {w.thickness})
                </span>
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={() => setCeilingHeight(room.ceilingHeight || 2700)}
          className="hidden"
        >
          sync
        </button>
      </div>
    );
  }

  // WALL SELECTED
  if (selected.kind === 'wall') {
    const wall = room.walls.find((w) => w.id === selected.id);
    if (!wall) return null;
    const geomLen = getWallLengthMm(room, wall);
    const diff = (wall.measuredTotal ?? geomLen) - geomLen;

    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-sm font-bold">Tường {wall.label}</span>
          <button
            type="button"
            onClick={() => setSelected(null)}
            className="opacity-70 hover:opacity-100"
          >
            Đóng
          </button>
        </div>

        <div
          className="space-y-2 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <div className="flex items-center justify-between">
            <span>Chiều dài lọt lòng</span>
            <button
              type="button"
              onClick={() =>
                openKeypad({
                  kind: 'wall_length',
                  wallId: wall.id,
                  label: `Chiều dài Tường ${wall.label} (mm)`,
                  initialValue: wall.measuredTotal ?? geomLen,
                  allowLock: true,
                  locked: wall.locked,
                })
              }
              className="rounded-lg bg-sky-600 px-3 py-1.5 font-mono font-bold text-white"
            >
              {geomLen} mm
            </button>
          </div>

          {Math.abs(diff) > 0 && (
            <div className="rounded-lg bg-red-500/15 px-2.5 py-1.5 font-mono text-red-400">
              Sai số: {diff > 0 ? '+' : ''}
              {diff} mm / {geomLen} ({wall.measuredTotal})
            </div>
          )}

          <div className="flex items-center justify-between">
            <span>Độ dày tường (đẩy ngoài)</span>
            <button
              type="button"
              onClick={() =>
                openKeypad({
                  kind: 'wall_thickness',
                  wallId: wall.id,
                  label: `Độ dày Tường ${wall.label} (mm)`,
                  initialValue: wall.thickness,
                })
              }
              className="rounded-lg border px-3 py-1 font-mono font-bold"
              style={{ borderColor: 'var(--border-color)' }}
            >
              {wall.thickness} mm
            </button>
          </div>

          <div className="flex items-center justify-between pt-1">
            <span>Khóa kích thước (Lock)</span>
            <button
              type="button"
              onClick={() => toggleWallLock(wall.id)}
              className={`flex items-center gap-1 rounded-lg border px-3 py-1.5 font-semibold ${
                wall.locked ? 'border-amber-400 bg-amber-500/20 text-amber-400' : ''
              }`}
              style={wall.locked ? undefined : { borderColor: 'var(--border-color)' }}
            >
              {wall.locked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
              {wall.locked ? 'Đã khóa' : 'Chưa khóa'}
            </button>
          </div>

          <label className="flex items-center justify-between pt-1">
            <span>Tường mặt tiền / ngoài trời</span>
            <input
              type="checkbox"
              checked={wall.isFacade}
              onChange={(e) => updateWallProps(wall.id, { isFacade: e.target.checked })}
              className="h-4 w-4 accent-sky-500"
            />
          </label>
        </div>

        {/* Beams & Curtain boxes on this wall */}
        {wall.beams.length > 0 && (
          <div className="space-y-1">
            <div className="font-bold opacity-70">Dầm trần ({wall.beams.length})</div>
            {wall.beams.map((b) => (
              <div
                key={b.id}
                className="flex items-center justify-between rounded-lg border px-2.5 py-1.5"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <span className="font-mono">
                  Dầm: H={b.dropHeight} × Sâu {b.depth}
                </span>
                <button
                  type="button"
                  onClick={() => deleteBeam(wall.id, b.id)}
                  className="text-red-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}

        {wall.curtainBoxes.length > 0 && (
          <div className="space-y-1">
            <div className="font-bold opacity-70">Hộp rèm ({wall.curtainBoxes.length})</div>
            {wall.curtainBoxes.map((cb) => (
              <div
                key={cb.id}
                className="flex items-center justify-between rounded-lg border px-2.5 py-1.5"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <span className="font-mono">
                  Rèm: R={cb.width} × Sâu {cb.depth}
                </span>
                <button
                  type="button"
                  onClick={() => deleteCurtainBox(wall.id, cb.id)}
                  className="text-red-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // OPENING SELECTED
  if (selected.kind === 'opening' && selected.wallId) {
    const wall = room.walls.find((w) => w.id === selected.wallId);
    const op = wall?.openings.find((o) => o.id === selected.id);
    if (!wall || !op) return null;

    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-sm font-bold">
            {op.type === 'door' ? 'Cửa đi' : 'Cửa sổ'} — Tường {wall.label}
          </span>
          <button
            type="button"
            onClick={() => deleteOpening(wall.id, op.id)}
            className="flex items-center gap-1 rounded-lg bg-red-600/20 px-2 py-1 text-red-400"
          >
            <Trash2 className="h-3.5 w-3.5" /> Xóa
          </button>
        </div>

        <div
          className="space-y-2 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <label className="block">
            <span className="opacity-70">Loại cửa</span>
            <select
              value={op.subType}
              onChange={(e) =>
                updateOpening(wall.id, op.id, {
                  subType: e.target.value as DoorSubType | WindowSubType,
                  hasLeaf: e.target.value !== 'opening_no_leaf',
                })
              }
              className="mt-1 w-full rounded-lg border px-2 py-2 font-semibold"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            >
              {op.type === 'door'
                ? Object.entries(DOOR_SUBTYPE_LABELS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))
                : Object.entries(WINDOW_SUBTYPE_LABELS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
            </select>
          </label>

          {op.type === 'door' && op.subType === 'single_swing' && (
            <label className="block">
              <span className="opacity-70">Chiều mở cánh</span>
              <select
                value={op.swingDirection}
                onChange={(e) =>
                  updateOpening(wall.id, op.id, {
                    swingDirection: e.target.value as SwingDirection,
                  })
                }
                className="mt-1 w-full rounded-lg border px-2 py-2"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              >
                <option value="inward_right">Mở vào trong — Phải</option>
                <option value="inward_left">Mở vào trong — Trái</option>
                <option value="outward_right">Mở ra ngoài — Phải</option>
                <option value="outward_left">Mở ra ngoài — Trái</option>
              </select>
            </label>
          )}

          <div className="grid grid-cols-2 gap-2 pt-1">
            <button
              type="button"
              onClick={() =>
                openKeypad({
                  kind: 'opening_offset',
                  wallId: wall.id,
                  itemId: op.id,
                  label: 'Cách mép trái tường (mm)',
                  initialValue: op.offsetFromStart,
                })
              }
              className="rounded-lg border p-2 text-left"
              style={{ borderColor: 'var(--border-color)' }}
            >
              <div className="opacity-60">Cách mép trái</div>
              <div className="font-mono text-sm font-bold text-sky-400">{op.offsetFromStart} mm</div>
            </button>
            <button
              type="button"
              onClick={() =>
                openKeypad({
                  kind: 'opening_width',
                  wallId: wall.id,
                  itemId: op.id,
                  label: 'Chiều rộng cửa (mm)',
                  initialValue: op.width,
                })
              }
              className="rounded-lg border p-2 text-left"
              style={{ borderColor: 'var(--border-color)' }}
            >
              <div className="opacity-60">Rộng (W)</div>
              <div className="font-mono text-sm font-bold text-sky-400">{op.width} mm</div>
            </button>
            {op.type === 'window' && (
              <button
                type="button"
                onClick={() =>
                  openKeypad({
                    kind: 'opening_sill',
                    wallId: wall.id,
                    itemId: op.id,
                    label: 'Cao bệ cửa sổ C1 (mm)',
                    initialValue: op.sillHeight,
                  })
                }
                className="rounded-lg border p-2 text-left"
                style={{ borderColor: 'var(--border-color)' }}
              >
                <div className="opacity-60">Bệ cửa (C1)</div>
                <div className="font-mono text-sm font-bold text-amber-400">{op.sillHeight} mm</div>
              </button>
            )}
            <button
              type="button"
              onClick={() =>
                openKeypad({
                  kind: 'opening_height',
                  wallId: wall.id,
                  itemId: op.id,
                  label: op.type === 'door' ? 'Cao cửa đi C (mm)' : 'Cao cánh cửa sổ C2 (mm)',
                  initialValue: op.height,
                })
              }
              className="rounded-lg border p-2 text-left"
              style={{ borderColor: 'var(--border-color)' }}
            >
              <div className="opacity-60">{op.type === 'door' ? 'Cao cửa (C)' : 'Cao cánh (C2)'}</div>
              <div className="font-mono text-sm font-bold text-emerald-400">{op.height} mm</div>
            </button>
          </div>
        </div>
      </div>
    );
  }

  // COLUMN SELECTED
  if (selected.kind === 'column') {
    const col = room.columns.find((c) => c.id === selected.id);
    if (!col) return null;
    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-sm font-bold">{col.label}</span>
          <button
            type="button"
            onClick={() => deleteColumn(col.id)}
            className="flex items-center gap-1 rounded-lg bg-red-600/20 px-2 py-1 text-red-400"
          >
            <Trash2 className="h-3.5 w-3.5" /> Xóa
          </button>
        </div>
        <div
          className="space-y-2 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <label className="block">
            <span className="opacity-70">Phân loại</span>
            <select
              value={col.kind}
              onChange={(e) =>
                updateColumn(col.id, { kind: e.target.value as 'column' | 'shaft' })
              }
              className="mt-1 w-full rounded-lg border px-2 py-1.5"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            >
              <option value="column">Cột kết cấu</option>
              <option value="shaft">Hộp kỹ thuật (KT)</option>
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label>
              <span className="opacity-70">Rộng X (mm)</span>
              <input
                type="number"
                value={col.width}
                onChange={(e) =>
                  updateColumn(col.id, { width: Math.max(50, Number(e.target.value) || 200) })
                }
                className="mt-1 w-full rounded-lg border px-2 py-1.5 font-mono"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              />
            </label>
            <label>
              <span className="opacity-70">Sâu Y (mm)</span>
              <input
                type="number"
                value={col.depth}
                onChange={(e) =>
                  updateColumn(col.id, { depth: Math.max(50, Number(e.target.value) || 200) })
                }
                className="mt-1 w-full rounded-lg border px-2 py-1.5 font-mono"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              />
            </label>
          </div>
          <label className="block">
            <span className="opacity-70">Nhãn</span>
            <input
              type="text"
              value={col.label}
              onChange={(e) => updateColumn(col.id, { label: e.target.value })}
              className="mt-1 w-full rounded-lg border px-2 py-1.5"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            />
          </label>
        </div>
      </div>
    );
  }

  // MEP POINT SELECTED
  if (selected.kind === 'mep' && selected.wallId) {
    const wall = room.walls.find((w) => w.id === selected.wallId);
    const pt = wall?.mepPoints.find((m) => m.id === selected.id);
    if (!wall || !pt) return null;
    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-sm font-bold">Điểm Điện Nước — Tường {wall.label}</span>
          <button
            type="button"
            onClick={() => deleteMepPoint(wall.id, pt.id)}
            className="flex items-center gap-1 rounded-lg bg-red-600/20 px-2 py-1 text-red-400"
          >
            <Trash2 className="h-3.5 w-3.5" /> Xóa
          </button>
        </div>
        <div
          className="space-y-2 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <label className="block">
            <span className="opacity-70">Loại thiết bị MEP</span>
            <select
              value={pt.category}
              onChange={(e) =>
                updateMepPoint(wall.id, pt.id, { category: e.target.value as MepCategory })
              }
              className="mt-1 w-full rounded-lg border px-2 py-1.5"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            >
              {Object.entries(MEP_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  [{v.short}] {v.name}
                </option>
              ))}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label>
              <span className="opacity-70">Cách mép trái (mm)</span>
              <input
                type="number"
                value={pt.offsetFromStart}
                onChange={(e) =>
                  updateMepPoint(wall.id, pt.id, { offsetFromStart: Math.max(0, Number(e.target.value) || 0) })
                }
                className="mt-1 w-full rounded-lg border px-2 py-1.5 font-mono"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              />
            </label>
            <label>
              <span className="opacity-70">Cao độ sàn Z (mm)</span>
              <input
                type="number"
                value={pt.elevationZ}
                onChange={(e) =>
                  updateMepPoint(wall.id, pt.id, { elevationZ: Math.max(0, Number(e.target.value) || 0) })
                }
                className="mt-1 w-full rounded-lg border px-2 py-1.5 font-mono"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              />
            </label>
          </div>
          <label className="block">
            <span className="opacity-70">Ghi chú</span>
            <input
              type="text"
              value={pt.note}
              onChange={(e) => updateMepPoint(wall.id, pt.id, { note: e.target.value })}
              className="mt-1 w-full rounded-lg border px-2 py-1.5"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            />
          </label>
        </div>
      </div>
    );
  }

  // FLOOR LEVEL (COS) SELECTED
  if (selected.kind === 'cos') {
    const fl = room.floorLevels.find((f) => f.id === selected.id);
    if (!fl) return null;
    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-sm font-bold">Chênh cốt sàn (Cos)</span>
          <button
            type="button"
            onClick={() => deleteFloorLevel(fl.id)}
            className="flex items-center gap-1 rounded-lg bg-red-600/20 px-2 py-1 text-red-400"
          >
            <Trash2 className="h-3.5 w-3.5" /> Xóa
          </button>
        </div>
        <div
          className="space-y-2 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <label className="block">
            <span className="opacity-70">Cao độ chênh (mm, VD: -30, 0, +15)</span>
            <input
              type="number"
              value={fl.value}
              onChange={(e) => {
                const v = Number(e.target.value) || 0;
                const label = v === 0 ? 'Cos ±0.000' : `Cos ${v > 0 ? '+' : ''}${(v / 1000).toFixed(3)}`;
                updateFloorLevel(fl.id, { value: v, label });
              }}
              className="mt-1 w-full rounded-lg border px-2 py-1.5 font-mono"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            />
          </label>
          <label className="block">
            <span className="opacity-70">Nhãn hiển thị</span>
            <input
              type="text"
              value={fl.label}
              onChange={(e) => updateFloorLevel(fl.id, { label: e.target.value })}
              className="mt-1 w-full rounded-lg border px-2 py-1.5"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            />
          </label>
        </div>
      </div>
    );
  }

  return null;
};
