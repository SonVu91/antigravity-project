import React from 'react';
import {
  AlertTriangle,
  CornerDownRight,
  Lock,
  Magnet,
  Scissors,
  Star,
  Trash2,
  Unlock,
  Unlink,
  Wand2,
} from 'lucide-react';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import {
  computeColumnFourWayRays,
  computePointFourWayRays,
  getColumnWorldRect,
  getWallArcGeometry,
  getWallChordLengthMm,
  getWallLengthMm,
  isWallCurved,
  snapMepToNearestWall,
} from '../../core/geometry';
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

const NumTile: React.FC<{
  label: string;
  value: number | string;
  unit?: string;
  accent?: string;
  testId?: string;
  onClick: () => void;
}> = ({ label, value, unit = 'mm', accent = 'text-sky-400', testId, onClick }) => (
  <button
    type="button"
    onClick={onClick}
    data-testid={testId}
    className="rounded-lg border p-2 text-left transition hover:border-sky-400 active:scale-95"
    style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
  >
    <div className="text-[11px] opacity-65">{label}</div>
    <div className={`font-mono text-sm font-bold ${accent}`}>
      {value} {unit}
    </div>
  </button>
);

export const InspectorPanel: React.FC = () => {
  const room = useActiveRoom();
  const selected = useSurveyStore((s) => s.selected);
  const setSelected = useSurveyStore((s) => s.setSelected);
  const openKeypad = useSurveyStore((s) => s.openKeypad);
  const toggleWallLock = useSurveyStore((s) => s.toggleWallLock);
  const applyWallSkew = useSurveyStore((s) => s.applyWallSkew);
  const setDatumWall = useSurveyStore((s) => s.setDatumWall);
  const updateWallProps = useSurveyStore((s) => s.updateWallProps);
  const splitWall = useSurveyStore((s) => s.splitWall);
  const addWallAlcove = useSurveyStore((s) => s.addWallAlcove);
  const setWallArcSagitta = useSurveyStore((s) => s.setWallArcSagitta);
  const updateOpening = useSurveyStore((s) => s.updateOpening);
  const deleteOpening = useSurveyStore((s) => s.deleteOpening);
  const updateColumn = useSurveyStore((s) => s.updateColumn);
  const snapColumnToWall = useSurveyStore((s) => s.snapColumnToWall);
  const detachColumnFromWall = useSurveyStore((s) => s.detachColumnFromWall);
  const deleteColumn = useSurveyStore((s) => s.deleteColumn);
  const updateMepPoint = useSurveyStore((s) => s.updateMepPoint);
  const deleteMepPoint = useSurveyStore((s) => s.deleteMepPoint);
  const updateRoomMepPoint = useSurveyStore((s) => s.updateRoomMepPoint);
  const deleteRoomMepPoint = useSurveyStore((s) => s.deleteRoomMepPoint);
  const moveMepPoint = useSurveyStore((s) => s.moveMepPoint);
  const activeLayer = useSurveyStore((s) => s.activeLayer);
  const updateFloorLevel = useSurveyStore((s) => s.updateFloorLevel);
  const deleteFloorLevel = useSurveyStore((s) => s.deleteFloorLevel);
  const deleteBeam = useSurveyStore((s) => s.deleteBeam);
  const deleteCurtainBox = useSurveyStore((s) => s.deleteCurtainBox);
  const applyDiagonalToGeometry = useSurveyStore((s) => s.applyDiagonalToGeometry);
  const deleteDiagonal = useSurveyStore((s) => s.deleteDiagonal);

  if (!room) return null;

  if (!selected) {
    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="font-bold uppercase tracking-wide opacity-60">Thông số phòng</div>
        <div
          className="space-y-2 rounded-xl border p-3"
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
        </div>

        {/* Diagonals list */}
        {room.diagonals.length > 0 && (
          <div className="space-y-2">
            <div className="font-bold uppercase tracking-wide opacity-60">Kiểm tra đường chéo</div>
            {room.diagonals.map((d, idx) => {
              const ev = evaluateDiagonal(room, d);
              return (
                <div
                  key={d.id}
                  className="space-y-1.5 rounded-xl border p-2.5"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold">Chéo #{idx + 1}</span>
                    <button type="button" onClick={() => deleteDiagonal(d.id)} className="text-red-400">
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
                  {d.applied && <div className="font-semibold text-emerald-400">Đã nắn góc xéo theo thực tế</div>}
                </div>
              );
            })}
          </div>
        )}

        {/* Quick MEP list when in MEP layer or when room has MEP points */}
        {(activeLayer === 'mep' ||
          (room.mepPoints && room.mepPoints.length > 0) ||
          room.walls.some((w) => w.mepPoints.length > 0)) && (
          <div className="space-y-1.5">
            <div className="font-bold uppercase tracking-wide text-amber-400">
              Điểm Điện nước ({room.walls.reduce((acc, w) => acc + w.mepPoints.length, 0) + (room.mepPoints?.length ?? 0)})
            </div>
            {room.walls.flatMap((w) =>
              w.mepPoints.map((pt) => {
                const meta = MEP_LABELS[pt.category];
                return (
                  <button
                    key={pt.id}
                    type="button"
                    onClick={() => setSelected({ kind: 'mep', id: pt.id, wallId: w.id })}
                    className="flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left hover:border-amber-400"
                    style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                  >
                    <span className="flex items-center gap-1.5 font-bold">
                      <span
                        className="inline-block rounded px-1.5 py-0.5 text-[10px] text-white"
                        style={{ backgroundColor: meta.color }}
                      >
                        {meta.short}
                      </span>
                      <span>Tường {w.label}</span>
                    </span>
                    <span className="font-mono text-[11px] opacity-80">
                      L:{pt.offsetFromStart} • Z+{pt.elevationZ}
                    </span>
                  </button>
                );
              })
            )}
            {(room.mepPoints || []).map((pt) => {
              const meta = MEP_LABELS[pt.category];
              return (
                <button
                  key={pt.id}
                  type="button"
                  onClick={() => setSelected({ kind: 'mep', id: pt.id })}
                  className="flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left hover:border-amber-400"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  <span className="flex items-center gap-1.5 font-bold">
                    <span
                      className="inline-block rounded px-1.5 py-0.5 text-[10px] text-white"
                      style={{ backgroundColor: meta.color }}
                    >
                      {meta.short}
                    </span>
                    <span>Giữa phòng</span>
                  </span>
                  <span className="font-mono text-[11px] opacity-80">
                    Z+{pt.elevationZ}
                  </span>
                </button>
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
      </div>
    );
  }

  // WALL SELECTED
  if (selected.kind === 'wall') {
    const wall = room.walls.find((w) => w.id === selected.id);
    if (!wall) return null;
    const geomLen = getWallLengthMm(room, wall);
    const measured = wall.measuredTotal ?? geomLen;
    const diff = measured - geomLen;
    const isDatum = (room.datumWallId || room.walls[0]?.id) === wall.id;

    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5 text-sm font-bold">
            Tường {wall.label}
            {isDatum && (
              <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-bold text-amber-400">
                ★ Chuẩn trục 0°
              </span>
            )}
          </span>
          <button type="button" onClick={() => setSelected(null)} className="opacity-70 hover:opacity-100">
            Đóng
          </button>
        </div>

        <div
          className="space-y-2 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <div className="grid grid-cols-2 gap-2">
            <NumTile
              label="Dài hình học (cộng đoạn)"
              value={geomLen}
              testId="inspector-wall-length"
              onClick={() =>
                openKeypad({
                  kind: 'wall_length',
                  wallId: wall.id,
                  label: `Chiều dài hình học Tường ${wall.label} (mm)`,
                  initialValue: geomLen,
                  allowLock: true,
                  locked: wall.locked,
                })
              }
            />
            <NumTile
              label="Tổng đo laser (thực tế)"
              value={measured}
              accent={diff !== 0 ? 'text-amber-400' : 'text-emerald-400'}
              testId="inspector-wall-measured"
              onClick={() =>
                openKeypad({
                  kind: 'wall_measured_total',
                  wallId: wall.id,
                  label: `Tổng đo laser thực tế Tường ${wall.label} (mm)`,
                  initialValue: measured,
                })
              }
            />
            <NumTile
              label="Độ dày tường"
              value={wall.thickness}
              onClick={() =>
                openKeypad({
                  kind: 'wall_thickness',
                  wallId: wall.id,
                  label: `Độ dày Tường ${wall.label} (mm)`,
                  initialValue: wall.thickness,
                })
              }
            />
            <button
              type="button"
              onClick={() => setDatumWall(wall.id)}
              data-testid="datum-wall-btn"
              className={`flex flex-col justify-center rounded-lg border p-2 text-left transition ${
                isDatum ? 'border-amber-400 bg-amber-500/15 text-amber-300' : 'hover:border-amber-400'
              }`}
              style={isDatum ? undefined : { backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            >
              <div className="flex items-center gap-1 text-[11px] font-bold">
                <Star className="h-3.5 w-3.5 fill-current" />
                {isDatum ? 'Tường chuẩn 0°' : 'Đặt chuẩn 0°'}
              </div>
              <div className="text-[10px] opacity-75">Chống xoay trục SU</div>
            </button>
          </div>

          {diff !== 0 && (
            <div className="space-y-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 p-2.5">
              <div className="font-mono text-amber-300">
                {geomLen} [Đo: {measured} | {diff > 0 ? '+' : ''}
                {diff} mm]
              </div>
              <button
                type="button"
                onClick={() => applyWallSkew(wall.id)}
                data-testid="apply-wall-skew-btn"
                className="flex w-full items-center justify-center gap-1 rounded-lg bg-amber-600 py-1.5 text-[11px] font-bold text-white shadow active:scale-95"
              >
                <Wand2 className="h-3.5 w-3.5" /> Áp dụng dựng tường xéo / hình thang
              </button>
            </div>
          )}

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

          {/* Wall geometry modifiers: Split / Alcove */}
          <div className="grid grid-cols-2 gap-1.5 border-t pt-2" style={{ borderColor: 'var(--border-color)' }}>
            <button
              type="button"
              onClick={() => splitWall(wall.id)}
              data-testid="split-wall-btn"
              className="flex items-center justify-center gap-1 rounded-lg border px-2 py-2 text-[11px] font-semibold hover:border-sky-400"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            >
              <Scissors className="h-3.5 w-3.5 text-sky-400" /> Chia đôi tường
            </button>
            <button
              type="button"
              onClick={() => addWallAlcove(wall.id)}
              data-testid="alcove-wall-btn"
              className="flex items-center justify-center gap-1 rounded-lg border px-2 py-2 text-[11px] font-semibold hover:border-sky-400"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            >
              <CornerDownRight className="h-3.5 w-3.5 text-emerald-400" /> Tạo hốc tường
            </button>
          </div>

          {/* Curved wall & Corner Fillet R controls */}
          {(() => {
            const curved = isWallCurved(wall);
            const arc = getWallArcGeometry(room, wall);
            const chord = getWallChordLengthMm(room, wall);
            const isOutward = (wall.arcSagitta ?? 0) >= 0;
            return (
              <div
                className="space-y-2 rounded-lg border p-2.5"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              >
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-bold text-cyan-400">
                    {curved ? '⌒ Tường cong (Cung tròn)' : '⌒ Uốn cong & Bo góc R'}
                  </span>
                  {curved ? (
                    <button
                      type="button"
                      data-testid="straighten-wall-btn"
                      onClick={() => setWallArcSagitta(wall.id, 0, true)}
                      className="rounded-md border border-slate-500 px-2 py-0.5 text-[10px] font-semibold hover:border-red-400 hover:text-red-400"
                    >
                      Duỗi thẳng
                    </button>
                  ) : (
                    <button
                      type="button"
                      data-testid="curve-wall-btn"
                      onClick={() =>
                        setWallArcSagitta(wall.id, Math.max(100, Math.min(400, Math.round(chord / 6))), false)
                      }
                      className="rounded-md bg-cyan-600 px-2.5 py-1 text-[10px] font-bold text-white"
                    >
                      + Uốn cong tường
                    </button>
                  )}
                </div>

                {curved && arc ? (
                  <>
                    <div className="grid grid-cols-2 gap-1.5">
                      <button
                        type="button"
                        onClick={() => setWallArcSagitta(wall.id, Math.abs(wall.arcSagitta ?? 200), true)}
                        className={`rounded-md py-1 text-[11px] font-bold ${
                          isOutward ? 'bg-cyan-600 text-white' : 'border border-slate-500 opacity-75'
                        }`}
                      >
                        Lồi ra ngoài (+)
                      </button>
                      <button
                        type="button"
                        onClick={() => setWallArcSagitta(wall.id, -Math.abs(wall.arcSagitta ?? 200), true)}
                        className={`rounded-md py-1 text-[11px] font-bold ${
                          !isOutward ? 'bg-cyan-600 text-white' : 'border border-slate-500 opacity-75'
                        }`}
                      >
                        Lõm vào trong (-)
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      <NumTile
                        label="Độ võng h (giữa cung)"
                        value={Math.round(arc.absSagitta)}
                        accent="text-cyan-400"
                        testId="wall-arc-sagitta-btn"
                        onClick={() =>
                          openKeypad({
                            kind: 'wall_arc_sagitta',
                            wallId: wall.id,
                            label: `Độ võng h — Tường ${wall.label} (mm)`,
                            initialValue: Math.round(arc.absSagitta),
                          })
                        }
                      />
                      <NumTile
                        label="Bán kính R"
                        value={Math.round(arc.radius)}
                        accent="text-amber-400"
                        testId="wall-arc-radius-btn"
                        onClick={() =>
                          openKeypad({
                            kind: 'wall_arc_radius',
                            wallId: wall.id,
                            label: `Bán kính R — Tường ${wall.label} (mm)`,
                            initialValue: Math.round(arc.radius),
                          })
                        }
                      />
                    </div>
                    <div className="flex items-center justify-between rounded bg-cyan-500/10 px-2 py-1 font-mono text-[10px] text-cyan-300">
                      <span>Dây cung L: {Math.round(arc.chordLength)}</span>
                      <span>Cung S: {Math.round(arc.arcLength)} mm</span>
                    </div>
                  </>
                ) : (
                  <div className="grid grid-cols-2 gap-1.5">
                    <button
                      type="button"
                      data-testid="fillet-start-btn"
                      onClick={() =>
                        openKeypad({
                          kind: 'vertex_fillet_radius',
                          itemId: wall.startVertexId,
                          label: `Bo góc R tại đầu Tường ${wall.label} (mm)`,
                          initialValue: 300,
                        })
                      }
                      className="rounded-lg border px-2 py-1.5 text-[10px] font-semibold hover:border-cyan-400"
                      style={{ borderColor: 'var(--border-color)' }}
                    >
                      Bo góc đầu (R)
                    </button>
                    <button
                      type="button"
                      data-testid="fillet-end-btn"
                      onClick={() =>
                        openKeypad({
                          kind: 'vertex_fillet_radius',
                          itemId: wall.endVertexId,
                          label: `Bo góc R tại cuối Tường ${wall.label} (mm)`,
                          initialValue: 300,
                        })
                      }
                      className="rounded-lg border px-2 py-1.5 text-[10px] font-semibold hover:border-cyan-400"
                      style={{ borderColor: 'var(--border-color)' }}
                    >
                      Bo góc cuối (R)
                    </button>
                  </div>
                )}
              </div>
            );
          })()}
        </div>

        {/* Editable Beams on this wall */}
        {wall.beams.length > 0 && (
          <div className="space-y-2">
            <div className="font-bold opacity-75">Dầm trần ({wall.beams.length})</div>
            {wall.beams.map((b, i) => (
              <div
                key={b.id}
                className="space-y-2 rounded-xl border p-2.5"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold text-purple-400">Dầm #{i + 1}</span>
                  <button type="button" onClick={() => deleteBeam(wall.id, b.id)} className="text-red-400">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  <NumTile
                    label="Hạ trần (H)"
                    value={b.dropHeight}
                    accent="text-purple-400"
                    onClick={() =>
                      openKeypad({
                        kind: 'beam_drop',
                        wallId: wall.id,
                        itemId: b.id,
                        label: `Chiều cao hạ dầm #${i + 1} (mm)`,
                        initialValue: b.dropHeight,
                      })
                    }
                  />
                  <NumTile
                    label="Nhô vào phòng (Sâu)"
                    value={b.depth}
                    accent="text-purple-400"
                    onClick={() =>
                      openKeypad({
                        kind: 'beam_depth',
                        wallId: wall.id,
                        itemId: b.id,
                        label: `Độ sâu dầm #${i + 1} (mm)`,
                        initialValue: b.depth,
                      })
                    }
                  />
                  <NumTile
                    label="Chiều dài (L)"
                    value={b.length}
                    onClick={() =>
                      openKeypad({
                        kind: 'beam_length',
                        wallId: wall.id,
                        itemId: b.id,
                        label: `Chiều dài dầm #${i + 1} (mm)`,
                        initialValue: b.length,
                      })
                    }
                  />
                  <NumTile
                    label="Cách mép trái"
                    value={b.offsetFromStart}
                    onClick={() =>
                      openKeypad({
                        kind: 'beam_offset',
                        wallId: wall.id,
                        itemId: b.id,
                        label: `Dầm #${i + 1} cách mép trái (mm)`,
                        initialValue: b.offsetFromStart,
                      })
                    }
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Editable Curtain Boxes on this wall */}
        {wall.curtainBoxes.length > 0 && (
          <div className="space-y-2">
            <div className="font-bold opacity-75">Hộp rèm ({wall.curtainBoxes.length})</div>
            {wall.curtainBoxes.map((cb, i) => (
              <div
                key={cb.id}
                className="space-y-2 rounded-xl border p-2.5"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold text-cyan-400">Hộp rèm #{i + 1}</span>
                  <button type="button" onClick={() => deleteCurtainBox(wall.id, cb.id)} className="text-red-400">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  <NumTile
                    label="Rộng (nhô vào)"
                    value={cb.width}
                    accent="text-cyan-400"
                    testId={`curtain-width-${i}`}
                    onClick={() =>
                      openKeypad({
                        kind: 'curtain_width',
                        wallId: wall.id,
                        itemId: cb.id,
                        label: `Rộng hộp rèm #${i + 1} (mm)`,
                        initialValue: cb.width,
                      })
                    }
                  />
                  <NumTile
                    label="Sâu (hạ trần)"
                    value={cb.depth}
                    accent="text-cyan-400"
                    testId={`curtain-depth-${i}`}
                    onClick={() =>
                      openKeypad({
                        kind: 'curtain_depth',
                        wallId: wall.id,
                        itemId: cb.id,
                        label: `Chiều sâu hộp rèm #${i + 1} (mm)`,
                        initialValue: cb.depth,
                      })
                    }
                  />
                  <NumTile
                    label="Chiều dài (L)"
                    value={cb.length}
                    onClick={() =>
                      openKeypad({
                        kind: 'curtain_length',
                        wallId: wall.id,
                        itemId: cb.id,
                        label: `Chiều dài hộp rèm #${i + 1} (mm)`,
                        initialValue: cb.length,
                      })
                    }
                  />
                  <NumTile
                    label="Cách mép trái"
                    value={cb.offsetFromStart}
                    onClick={() =>
                      openKeypad({
                        kind: 'curtain_offset',
                        wallId: wall.id,
                        itemId: cb.id,
                        label: `Hộp rèm #${i + 1} cách mép trái (mm)`,
                        initialValue: cb.offsetFromStart,
                      })
                    }
                  />
                </div>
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
    const wallLen = getWallLengthMm(room, wall);
    const rightOffset = Math.max(0, wallLen - op.offsetFromStart - op.width);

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
            <NumTile
              label="Cách mép trái"
              value={op.offsetFromStart}
              onClick={() =>
                openKeypad({
                  kind: 'opening_offset',
                  wallId: wall.id,
                  itemId: op.id,
                  label: 'Cách mép trái tường (mm)',
                  initialValue: op.offsetFromStart,
                })
              }
            />
            <NumTile
              label="Cách mép phải"
              value={rightOffset}
              onClick={() =>
                openKeypad({
                  kind: 'opening_offset_right',
                  wallId: wall.id,
                  itemId: op.id,
                  label: 'Cách mép phải tường (mm)',
                  initialValue: rightOffset,
                })
              }
            />
            <NumTile
              label="Rộng (W)"
              value={op.width}
              onClick={() =>
                openKeypad({
                  kind: 'opening_width',
                  wallId: wall.id,
                  itemId: op.id,
                  label: 'Chiều rộng cửa (mm)',
                  initialValue: op.width,
                })
              }
            />
            <NumTile
              label={op.type === 'door' ? 'Cao cửa (C)' : 'Cao cánh (C2)'}
              value={op.height}
              accent="text-emerald-400"
              onClick={() =>
                openKeypad({
                  kind: 'opening_height',
                  wallId: wall.id,
                  itemId: op.id,
                  label: op.type === 'door' ? 'Cao cửa đi C (mm)' : 'Cao cánh cửa sổ C2 (mm)',
                  initialValue: op.height,
                })
              }
            />
            {op.type === 'window' && (
              <NumTile
                label="Bệ cửa (C1)"
                value={op.sillHeight}
                accent="text-amber-400"
                onClick={() =>
                  openKeypad({
                    kind: 'opening_sill',
                    wallId: wall.id,
                    itemId: op.id,
                    label: 'Cao bệ cửa sổ C1 (mm)',
                    initialValue: op.sillHeight,
                  })
                }
              />
            )}
          </div>
        </div>
      </div>
    );
  }

  // COLUMN SELECTED
  if (selected.kind === 'column') {
    const col = room.columns.find((c) => c.id === selected.id);
    if (!col) return null;
    const attachedWall = col.attachedWallId
      ? room.walls.find((w) => w.id === col.attachedWallId)
      : undefined;
    const attachedWallLen = attachedWall ? getWallLengthMm(room, attachedWall) : 0;
    const colOffsetLeft = col.offsetFromStart ?? 0;
    const colOffsetRight = attachedWall ? Math.max(0, attachedWallLen - colOffsetLeft - col.width) : 0;
    const worldRect = getColumnWorldRect(room, col);
    const rays = !attachedWall ? computeColumnFourWayRays(room, col) : null;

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
          className="space-y-2.5 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          {/* Attachment status + 1-tap snap/detach */}
          <div className="flex items-center justify-between rounded-lg bg-sky-500/10 px-2.5 py-2">
            <span className="font-semibold text-sky-400">
              {attachedWall ? `Áp sát Tường ${attachedWall.label} (0 mm)` : 'Đứng độc lập giữa phòng'}
            </span>
            {attachedWall ? (
              <button
                type="button"
                onClick={() => detachColumnFromWall(col.id)}
                className="flex items-center gap-1 rounded-md border border-slate-500 px-2 py-1 text-[11px]"
              >
                <Unlink className="h-3 w-3" /> Tách ra
              </button>
            ) : (
              <button
                type="button"
                onClick={() => snapColumnToWall(col.id)}
                className="flex items-center gap-1 rounded-md bg-sky-600 px-2 py-1 text-[11px] font-bold text-white"
              >
                <Magnet className="h-3 w-3" /> Hít sát tường
              </button>
            )}
          </div>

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

          {/* Shape toggle: Rectangular vs Round (Ø) */}
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              data-testid="col-shape-rect"
              onClick={() => updateColumn(col.id, { shape: 'rect' })}
              className={`rounded-lg py-1.5 text-[11px] font-bold ${
                col.shape !== 'round' ? 'bg-sky-600 text-white' : 'border border-slate-500 opacity-75'
              }`}
            >
              ⬜ Vuông / CN
            </button>
            <button
              type="button"
              data-testid="col-shape-round"
              onClick={() =>
                updateColumn(col.id, { shape: 'round', width: col.width, depth: col.width })
              }
              className={`rounded-lg py-1.5 text-[11px] font-bold ${
                col.shape === 'round' ? 'bg-cyan-600 text-white' : 'border border-slate-500 opacity-75'
              }`}
            >
              ◯ Cột tròn (Ø)
            </button>
          </div>

          {/* All dimensions edited via 1-hand Keypad */}
          <div className="grid grid-cols-2 gap-2">
            {col.shape === 'round' ? (
              <>
                <NumTile
                  label={`Đường kính Ø (R=${Math.round(col.width / 2)})`}
                  value={col.width}
                  accent="text-cyan-400"
                  testId="col-width-btn"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_width',
                      itemId: col.id,
                      label: `${col.label} — Đường kính Ø (mm)`,
                      initialValue: col.width,
                    })
                  }
                />
                <NumTile
                  label="Nhập từ Chu vi C"
                  value={Math.round(col.width * Math.PI)}
                  accent="text-amber-400"
                  testId="col-circumference-btn"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_circumference',
                      itemId: col.id,
                      label: `${col.label} — Chu vi C (tự chia π ra Ø, mm)`,
                      initialValue: Math.round(col.width * Math.PI),
                    })
                  }
                />
              </>
            ) : (
              <>
                <NumTile
                  label={attachedWall ? 'Rộng dọc tường' : 'Rộng X'}
                  value={col.width}
                  testId="col-width-btn"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_width',
                      itemId: col.id,
                      label: attachedWall ? `${col.label} — Rộng dọc tường ${attachedWall.label} (mm)` : `${col.label} — Rộng X (mm)`,
                      initialValue: col.width,
                    })
                  }
                />
                <NumTile
                  label={attachedWall ? 'Nhô vào phòng' : 'Sâu Y'}
                  value={col.depth}
                  testId="col-depth-btn"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_depth',
                      itemId: col.id,
                      label: attachedWall ? `${col.label} — Nhô vào phòng (mm)` : `${col.label} — Sâu Y (mm)`,
                      initialValue: col.depth,
                    })
                  }
                />
              </>
            )}

            {attachedWall ? (
              <>
                <NumTile
                  label="Cách mép trái"
                  value={colOffsetLeft}
                  accent="text-amber-400"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_offset',
                      itemId: col.id,
                      label: `${col.label} cách mép trái tường ${attachedWall.label} (mm)`,
                      initialValue: colOffsetLeft,
                    })
                  }
                />
                <NumTile
                  label="Cách mép phải"
                  value={colOffsetRight}
                  accent="text-amber-400"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_offset_right',
                      itemId: col.id,
                      label: `${col.label} cách mép phải tường ${attachedWall.label} (mm)`,
                      initialValue: colOffsetRight,
                    })
                  }
                />
              </>
            ) : (
              <>
                <NumTile
                  label="Tia Trái (←)"
                  value={rays?.left ? rays.left.distanceMm : worldRect.x}
                  accent="text-amber-400"
                  testId="col-ray-left"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_ray_left',
                      itemId: col.id,
                      label: `${col.label} — Khoảng cách bắn tia Trái (mm)`,
                      initialValue: rays?.left ? rays.left.distanceMm : worldRect.x,
                    })
                  }
                />
                <NumTile
                  label="Tia Phải (→)"
                  value={rays?.right ? rays.right.distanceMm : 0}
                  accent="text-amber-400"
                  testId="col-ray-right"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_ray_right',
                      itemId: col.id,
                      label: `${col.label} — Khoảng cách bắn tia Phải (mm)`,
                      initialValue: rays?.right ? rays.right.distanceMm : 0,
                    })
                  }
                />
                <NumTile
                  label="Tia Trên (↑)"
                  value={rays?.top ? rays.top.distanceMm : worldRect.y}
                  accent="text-amber-400"
                  testId="col-ray-top"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_ray_top',
                      itemId: col.id,
                      label: `${col.label} — Khoảng cách bắn tia Trên (mm)`,
                      initialValue: rays?.top ? rays.top.distanceMm : worldRect.y,
                    })
                  }
                />
                <NumTile
                  label="Tia Dưới (↓)"
                  value={rays?.bottom ? rays.bottom.distanceMm : 0}
                  accent="text-amber-400"
                  testId="col-ray-bottom"
                  onClick={() =>
                    openKeypad({
                      kind: 'column_ray_bottom',
                      itemId: col.id,
                      label: `${col.label} — Khoảng cách bắn tia Dưới (mm)`,
                      initialValue: rays?.bottom ? rays.bottom.distanceMm : 0,
                    })
                  }
                />
              </>
            )}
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

  // MEP POINT SELECTED (Wall-mounted OR Free interior/ceiling/floor)
  if (selected.kind === 'mep') {
    if (selected.wallId) {
      const wall = room.walls.find((w) => w.id === selected.wallId);
      const pt = wall?.mepPoints.find((m) => m.id === selected.id);
      if (!wall || !pt) return null;
      const wallLen = getWallLengthMm(room, wall);
      const rightOff = Math.max(0, wallLen - pt.offsetFromStart);

      return (
        <div className="space-y-3 p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-sm font-bold">Điện nước — Tường {wall.label}</span>
            <button
              type="button"
              onClick={() => deleteMepPoint(wall.id, pt.id)}
              data-testid="delete-mep-btn"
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
                onChange={(e) => {
                  const nextCat = e.target.value as MepCategory;
                  const oldDefaultName = MEP_LABELS[pt.category].name;
                  const nextMeta = MEP_LABELS[nextCat];
                  updateMepPoint(wall.id, pt.id, {
                    category: nextCat,
                    elevationZ: nextMeta.defaultZ,
                    note: !pt.note || pt.note === oldDefaultName ? nextMeta.name : pt.note,
                  });
                }}
                className="mt-1 w-full rounded-lg border px-2 py-1.5"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              >
                {Object.entries(MEP_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>
                    [{v.short}] {v.name} (Z+{v.defaultZ})
                  </option>
                ))}
              </select>
            </label>
            <div className="grid grid-cols-2 gap-2">
              <NumTile
                label="Cách mép trái"
                value={pt.offsetFromStart}
                onClick={() =>
                  openKeypad({
                    kind: 'mep_offset',
                    wallId: wall.id,
                    itemId: pt.id,
                    label: 'MEP cách mép trái tường (mm)',
                    initialValue: pt.offsetFromStart,
                  })
                }
              />
              <NumTile
                label="Cách mép phải"
                value={rightOff}
                onClick={() =>
                  openKeypad({
                    kind: 'mep_offset_right',
                    wallId: wall.id,
                    itemId: pt.id,
                    label: 'MEP cách mép phải tường (mm)',
                    initialValue: rightOff,
                  })
                }
              />
              <NumTile
                label="Cao độ sàn (Z)"
                value={pt.elevationZ}
                accent="text-emerald-400"
                onClick={() =>
                  openKeypad({
                    kind: 'mep_z',
                    wallId: wall.id,
                    itemId: pt.id,
                    label: 'Cao độ cách mặt sàn Z (mm)',
                    initialValue: pt.elevationZ,
                  })
                }
              />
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

    // Free room interior / ceiling / floor MEP point
    const pt = (room.mepPoints || []).find((m) => m.id === selected.id);
    if (!pt) return null;
    const rays = computePointFourWayRays(room, { x: pt.x, y: pt.y });

    return (
      <div className="space-y-3 p-3 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-sm font-bold">Điện nước — Giữa phòng</span>
          <button
            type="button"
            onClick={() => deleteRoomMepPoint(pt.id)}
            data-testid="delete-mep-btn"
            className="flex items-center gap-1 rounded-lg bg-red-600/20 px-2 py-1 text-red-400"
          >
            <Trash2 className="h-3.5 w-3.5" /> Xóa
          </button>
        </div>
        <div
          className="space-y-2 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
        >
          <div className="flex items-center justify-between rounded-lg bg-amber-500/10 px-2.5 py-2">
            <span className="font-semibold text-amber-400">Đặt tự do (Trần / Sàn)</span>
            <button
              type="button"
              onClick={() => {
                const snapped = snapMepToNearestWall(room, { x: pt.x, y: pt.y }, 5000);
                if (snapped.wallId) moveMepPoint(undefined, pt.id, snapped);
              }}
              className="flex items-center gap-1 rounded-md bg-sky-600 px-2 py-1 text-[11px] font-bold text-white"
            >
              <Magnet className="h-3 w-3" /> Hít sát tường
            </button>
          </div>

          <label className="block">
            <span className="opacity-70">Loại thiết bị MEP</span>
            <select
              value={pt.category}
              onChange={(e) => {
                const nextCat = e.target.value as MepCategory;
                const oldDefaultName = MEP_LABELS[pt.category].name;
                const nextMeta = MEP_LABELS[nextCat];
                const nextZ =
                  nextCat === 'light_point'
                    ? room.ceilingHeight || 2700
                    : nextCat === 'water_drain'
                      ? 0
                      : nextMeta.defaultZ;
                updateRoomMepPoint(pt.id, {
                  category: nextCat,
                  elevationZ: nextZ,
                  note: !pt.note || pt.note === oldDefaultName ? nextMeta.name : pt.note,
                });
              }}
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
            <NumTile
              label="Tia Trái (←)"
              value={rays.left ? rays.left.distanceMm : pt.x}
              accent="text-amber-400"
              onClick={() =>
                openKeypad({
                  kind: 'room_mep_ray_left',
                  itemId: pt.id,
                  label: 'MEP cách tường Trái (mm)',
                  initialValue: rays.left ? rays.left.distanceMm : pt.x,
                })
              }
            />
            <NumTile
              label="Tia Phải (→)"
              value={rays.right ? rays.right.distanceMm : 0}
              accent="text-amber-400"
              onClick={() =>
                openKeypad({
                  kind: 'room_mep_ray_right',
                  itemId: pt.id,
                  label: 'MEP cách tường Phải (mm)',
                  initialValue: rays.right ? rays.right.distanceMm : 0,
                })
              }
            />
            <NumTile
              label="Tia Trên (↑)"
              value={rays.top ? rays.top.distanceMm : pt.y}
              accent="text-amber-400"
              onClick={() =>
                openKeypad({
                  kind: 'room_mep_ray_top',
                  itemId: pt.id,
                  label: 'MEP cách tường Trên (mm)',
                  initialValue: rays.top ? rays.top.distanceMm : pt.y,
                })
              }
            />
            <NumTile
              label="Tia Dưới (↓)"
              value={rays.bottom ? rays.bottom.distanceMm : 0}
              accent="text-amber-400"
              onClick={() =>
                openKeypad({
                  kind: 'room_mep_ray_bottom',
                  itemId: pt.id,
                  label: 'MEP cách tường Dưới (mm)',
                  initialValue: rays.bottom ? rays.bottom.distanceMm : 0,
                })
              }
            />
            <NumTile
              label="Cao độ sàn (Z)"
              value={pt.elevationZ}
              accent="text-emerald-400"
              onClick={() =>
                openKeypad({
                  kind: 'room_mep_z',
                  itemId: pt.id,
                  label: 'Cao độ cách mặt sàn Z (mm)',
                  initialValue: pt.elevationZ,
                })
              }
            />
            <div className="flex flex-col justify-center gap-1">
              <button
                type="button"
                onClick={() => updateRoomMepPoint(pt.id, { elevationZ: 0 })}
                className="rounded border px-2 py-1 text-[10px] font-bold hover:border-sky-400"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              >
                Mặt sàn (Z=0)
              </button>
              <button
                type="button"
                onClick={() => updateRoomMepPoint(pt.id, { elevationZ: room.ceilingHeight || 2700 })}
                className="rounded border px-2 py-1 text-[10px] font-bold hover:border-sky-400"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              >
                Mặt trần (Z={room.ceilingHeight || 2700})
              </button>
            </div>
          </div>

          <label className="block">
            <span className="opacity-70">Ghi chú</span>
            <input
              type="text"
              value={pt.note}
              onChange={(e) => updateRoomMepPoint(pt.id, { note: e.target.value })}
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
          <NumTile
            label="Chênh cốt sàn (VD: -30, 0, +15)"
            value={fl.value}
            accent="text-emerald-400"
            onClick={() =>
              openKeypad({
                kind: 'cos_value',
                itemId: fl.id,
                label: 'Chênh cốt sàn Cos (mm, nhập dấu - nếu hạ nền)',
                initialValue: fl.value,
                allowNegative: true,
              })
            }
          />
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
