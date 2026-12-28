import React from 'react';
import { Lock, Plus, Trash2, Unlock } from 'lucide-react';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import { getWallArcGeometry, getWallLengthMm, isWallCurved } from '../../core/geometry';
import {
  isCeilingMeasured,
  isMepFieldMeasured,
  isOpeningFieldMeasured,
  isWallLengthMeasured,
} from '../../core/measurement';
import {
  DOOR_SUBTYPE_LABELS,
  MEP_LABELS,
  WINDOW_SUBTYPE_LABELS,
  type DoorSubType,
  type MepCategory,
  type WindowSubType,
} from '../../core/schema';

export const MatrixView: React.FC = () => {
  const room = useActiveRoom();
  const setCeilingHeight = useSurveyStore((s) => s.setCeilingHeight);
  const setWallLength = useSurveyStore((s) => s.setWallLength);
  const setWallThickness = useSurveyStore((s) => s.setWallThickness);
  const setWallArcSagitta = useSurveyStore((s) => s.setWallArcSagitta);
  const setWallArcRadius = useSurveyStore((s) => s.setWallArcRadius);
  const toggleWallLock = useSurveyStore((s) => s.toggleWallLock);
  const addOpening = useSurveyStore((s) => s.addOpening);
  const updateOpening = useSurveyStore((s) => s.updateOpening);
  const deleteOpening = useSurveyStore((s) => s.deleteOpening);
  const addBeam = useSurveyStore((s) => s.addBeam);
  const deleteBeam = useSurveyStore((s) => s.deleteBeam);
  const addCurtainBox = useSurveyStore((s) => s.addCurtainBox);
  const deleteCurtainBox = useSurveyStore((s) => s.deleteCurtainBox);
  const addColumn = useSurveyStore((s) => s.addColumn);
  const updateColumn = useSurveyStore((s) => s.updateColumn);
  const deleteColumn = useSurveyStore((s) => s.deleteColumn);
  const addMepPoint = useSurveyStore((s) => s.addMepPoint);
  const updateMepPoint = useSurveyStore((s) => s.updateMepPoint);
  const deleteMepPoint = useSurveyStore((s) => s.deleteMepPoint);
  const addRoomMepPoint = useSurveyStore((s) => s.addRoomMepPoint);
  const updateRoomMepPoint = useSurveyStore((s) => s.updateRoomMepPoint);
  const deleteRoomMepPoint = useSurveyStore((s) => s.deleteRoomMepPoint);

  if (!room) return null;

  return (
    <div className="h-full overflow-auto p-3 sm:p-4">
      <div className="mx-auto max-w-6xl space-y-5">
        {/* Room Summary Bar */}
        <div
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          <div>
            <h2 className="text-base font-bold">Bảng Ma trận nhập liệu — {room.name}</h2>
            <p className="text-xs opacity-70">
              Hỗ trợ gõ nhanh bằng bàn phím rời (Tab / Enter / Ctrl+Z). Mọi thay đổi cập nhật tức thì sang Mặt bằng & Mặt đứng.
            </p>
          </div>
          <label className="flex items-center gap-2 text-xs font-bold">
            <span>
              Cao độ trần (mm){!isCeilingMeasured(room) && <span className="ml-1 text-amber-400">(~chưa đo)</span>}:
            </span>
            <input
              type="number"
              value={room.ceilingHeight}
              onChange={(e) => setCeilingHeight(Number(e.target.value) || 0)}
              data-testid="matrix-ceiling-input"
              className={`w-24 rounded-lg border px-2.5 py-2 font-mono text-sm ${
                isCeilingMeasured(room)
                  ? 'font-bold text-sky-400'
                  : 'italic opacity-65 text-amber-300'
              }`}
              style={{
                backgroundColor: 'var(--bg-app)',
                borderColor: isCeilingMeasured(room) ? 'var(--border-color)' : '#f59e0b',
              }}
            />
          </label>
        </div>

        {/* Walls Matrix Table */}
        <div
          className="overflow-x-auto rounded-xl border"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          <table className="w-full min-w-[760px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b opacity-75" style={{ borderColor: 'var(--border-color)' }}>
                <th className="p-2.5">Tường</th>
                <th className="p-2.5">Dài lọt lòng (mm)</th>
                <th className="p-2.5">Dày (mm)</th>
                <th className="p-2.5">Khóa</th>
                <th className="p-2.5">Cửa đi / Cửa sổ (W • C1 / C2)</th>
                <th className="p-2.5">Dầm / Hộp rèm / MEP</th>
              </tr>
            </thead>
            <tbody>
              {room.walls.map((w) => {
                const geomLen = getWallLengthMm(room, w);
                const diff = (w.measuredTotal ?? geomLen) - geomLen;
                return (
                  <tr
                    key={w.id}
                    className="border-b align-top"
                    style={{ borderColor: 'var(--border-color)' }}
                  >
                    <td className="p-2.5">
                      <span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-sky-600 font-bold text-white">
                        {w.label}
                      </span>
                    </td>

                    <td className="p-2.5">
                      <div className="flex items-center gap-1">
                        {!isWallLengthMeasured(w) && (
                          <span title="Chưa đo thực tế" className="font-mono text-xs italic text-amber-400">
                            ~
                          </span>
                        )}
                        <input
                          type="number"
                          defaultValue={w.measuredTotal ?? geomLen}
                          key={`${w.id}-${geomLen}-${w.measuredTotal}-${w.lengthMeasured}`}
                          onBlur={(e) => {
                            const val = Number(e.target.value);
                            if (val > 0 && (val !== geomLen || !isWallLengthMeasured(w))) {
                              setWallLength(w.id, val);
                            }
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                          }}
                          data-testid={`matrix-wall-len-${w.label}`}
                          className={`w-24 rounded-lg border px-2 py-1.5 font-mono text-sm ${
                            isWallLengthMeasured(w) ? 'font-bold' : 'italic opacity-65'
                          }`}
                          style={{
                            backgroundColor: 'var(--bg-app)',
                            borderColor: isWallLengthMeasured(w) ? 'var(--border-color)' : '#f59e0b',
                          }}
                        />
                      </div>
                      {diff !== 0 && (
                        <div className="mt-1 font-mono text-[11px] font-bold text-amber-400">
                          {geomLen} [Đo: {w.measuredTotal} | {diff > 0 ? '+' : ''}
                          {diff}]
                        </div>
                      )}
                      {isWallCurved(w) && (() => {
                        const arc = getWallArcGeometry(room, w);
                        if (!arc) return null;
                        return (
                          <div className="mt-1.5 space-y-1 rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-1.5 text-[10px]">
                            <div className="font-bold text-cyan-400">
                              ⌒ Cung tròn ({arc.sagitta > 0 ? 'Lồi' : 'Lõm'}) • L={Math.round(arc.chordLength)}
                            </div>
                            <div className="flex items-center gap-1">
                              <span className="opacity-75">h:</span>
                              <input
                                type="number"
                                defaultValue={Math.round(arc.absSagitta)}
                                key={`${w.id}-sag-${Math.round(arc.absSagitta)}`}
                                onBlur={(e) => {
                                  const v = Number(e.target.value);
                                  if (Number.isFinite(v) && v >= 0) {
                                    setWallArcSagitta(w.id, v * (arc.sagitta >= 0 ? 1 : -1), true);
                                  }
                                }}
                                className="w-14 rounded border px-1 py-0.5 font-mono"
                                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                              />
                              <span className="opacity-75">R:</span>
                              <input
                                type="number"
                                defaultValue={Math.round(arc.radius)}
                                key={`${w.id}-rad-${Math.round(arc.radius)}`}
                                onBlur={(e) => {
                                  const v = Number(e.target.value);
                                  if (Number.isFinite(v) && v >= 50) {
                                    setWallArcRadius(w.id, v, arc.sagitta >= 0 ? 1 : -1, true);
                                  }
                                }}
                                className="w-16 rounded border px-1 py-0.5 font-mono"
                                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                              />
                            </div>
                          </div>
                        );
                      })()}
                    </td>

                    <td className="p-2.5">
                      <input
                        type="number"
                        value={w.thickness}
                        onChange={(e) => setWallThickness(w.id, Number(e.target.value) || 110)}
                        className="w-20 rounded-lg border px-2 py-1.5 font-mono text-sm"
                        style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                      />
                    </td>

                    <td className="p-2.5">
                      <button
                        type="button"
                        onClick={() => toggleWallLock(w.id)}
                        className={`flex h-9 w-9 items-center justify-center rounded-lg border ${
                          w.locked ? 'border-amber-400 bg-amber-500/20 text-amber-400' : 'opacity-60'
                        }`}
                        style={w.locked ? undefined : { borderColor: 'var(--border-color)' }}
                      >
                        {w.locked ? <Lock className="h-4 w-4" /> : <Unlock className="h-4 w-4" />}
                      </button>
                    </td>

                    <td className="p-2.5 space-y-2">
                      {w.openings.map((op) => (
                        <div
                          key={op.id}
                          className="flex flex-wrap items-center gap-1.5 rounded-lg border p-2"
                          style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                        >
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-bold text-white ${
                              op.type === 'door' ? 'bg-blue-600' : 'bg-cyan-600'
                            }`}
                          >
                            {op.type === 'door' ? 'Cửa đi' : 'Cửa sổ'}
                          </span>
                          <select
                            value={op.subType}
                            onChange={(e) =>
                              updateOpening(w.id, op.id, {
                                subType: e.target.value as DoorSubType | WindowSubType,
                              })
                            }
                            className="rounded border px-1.5 py-1 text-[11px]"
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
                          <label className="flex items-center gap-1">
                            <span className="opacity-60">L:</span>
                            <input
                              type="number"
                              value={op.offsetFromStart}
                              onChange={(e) =>
                                updateOpening(w.id, op.id, {
                                  offsetFromStart: Math.max(0, Number(e.target.value) || 0),
                                  measuredFields: { offsetLeft: true },
                                })
                              }
                              className={`w-16 rounded border px-1 py-0.5 font-mono ${
                                isOpeningFieldMeasured(op, 'position') ? 'font-bold' : 'italic opacity-65'
                              }`}
                              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                            />
                          </label>
                          <label className="flex items-center gap-1">
                            <span className="opacity-60">W:</span>
                            <input
                              type="number"
                              value={op.width}
                              onChange={(e) =>
                                updateOpening(w.id, op.id, {
                                  width: Math.max(100, Number(e.target.value) || 900),
                                  measuredFields: { width: true },
                                })
                              }
                              className={`w-16 rounded border px-1 py-0.5 font-mono ${
                                isOpeningFieldMeasured(op, 'width') ? 'font-bold' : 'italic opacity-65'
                              }`}
                              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                            />
                          </label>
                          {op.type === 'window' && (
                            <label className="flex items-center gap-1">
                              <span className="opacity-60">C1:</span>
                              <input
                                type="number"
                                value={op.sillHeight}
                                onChange={(e) =>
                                  updateOpening(w.id, op.id, {
                                    sillHeight: Math.max(0, Number(e.target.value) || 0),
                                    measuredFields: { sill: true },
                                  })
                                }
                                className={`w-16 rounded border px-1 py-0.5 font-mono ${
                                  isOpeningFieldMeasured(op, 'sill') ? 'font-bold' : 'italic opacity-65'
                                }`}
                                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                              />
                            </label>
                          )}
                          <label className="flex items-center gap-1">
                            <span className="opacity-60">{op.type === 'door' ? 'C:' : 'C2:'}</span>
                            <input
                              type="number"
                              value={op.height}
                              onChange={(e) =>
                                updateOpening(w.id, op.id, {
                                  height: Math.max(200, Number(e.target.value) || 2200),
                                  measuredFields: { height: true },
                                })
                              }
                              className={`w-16 rounded border px-1 py-0.5 font-mono ${
                                isOpeningFieldMeasured(op, 'height') ? 'font-bold' : 'italic opacity-65'
                              }`}
                              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                            />
                          </label>
                          <button
                            type="button"
                            onClick={() => deleteOpening(w.id, op.id)}
                            className="ml-auto text-red-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ))}

                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() =>
                            addOpening(w.id, {
                              type: 'door',
                              subType: 'single_swing',
                              offsetFromStart: 300,
                              width: 900,
                              sillHeight: 0,
                              height: 2200,
                              swingDirection: 'inward_right',
                              hasLeaf: true,
                            })
                          }
                          className="flex items-center gap-1 rounded-lg border border-blue-500/50 px-2 py-1 text-[11px] font-semibold text-blue-400"
                        >
                          <Plus className="h-3 w-3" /> Cửa đi
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            addOpening(w.id, {
                              type: 'window',
                              subType: 'casement',
                              offsetFromStart: 600,
                              width: 1400,
                              sillHeight: 900,
                              height: 1400,
                              swingDirection: 'none',
                              hasLeaf: true,
                            })
                          }
                          className="flex items-center gap-1 rounded-lg border border-cyan-500/50 px-2 py-1 text-[11px] font-semibold text-cyan-400"
                        >
                          <Plus className="h-3 w-3" /> Cửa sổ
                        </button>
                      </div>
                    </td>

                    <td className="p-2.5 space-y-1.5">
                      <div className="flex flex-wrap gap-1">
                        <button
                          type="button"
                          onClick={() =>
                            addBeam(w.id, {
                              offsetFromStart: 0,
                              length: geomLen,
                              dropHeight: 350,
                              depth: 220,
                            })
                          }
                          className="rounded border border-purple-500/50 px-2 py-0.5 text-[11px] text-purple-400"
                        >
                          + Dầm ({w.beams.length})
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            addCurtainBox(w.id, {
                              offsetFromStart: 0,
                              length: geomLen,
                              width: 180,
                              depth: 180,
                            })
                          }
                          className="rounded border border-cyan-500/50 px-2 py-0.5 text-[11px] text-cyan-400"
                        >
                          + Rèm ({w.curtainBoxes.length})
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            addMepPoint(w.id, {
                              category: 'outlet',
                              offsetFromStart: Math.round(geomLen / 2),
                              elevationZ: MEP_LABELS.outlet.defaultZ,
                              note: MEP_LABELS.outlet.name,
                            })
                          }
                          className="rounded border border-amber-500/50 px-2 py-0.5 text-[11px] text-amber-400"
                        >
                          + MEP ({w.mepPoints.length})
                        </button>
                      </div>
                      {w.beams.map((b) => (
                        <div key={b.id} className="flex items-center justify-between text-[11px] text-purple-300">
                          <span>Dầm H{b.dropHeight}×{b.depth}</span>
                          <button type="button" onClick={() => deleteBeam(w.id, b.id)} className="text-red-400">
                            ×
                          </button>
                        </div>
                      ))}
                      {w.curtainBoxes.map((cb) => (
                        <div key={cb.id} className="flex items-center justify-between text-[11px] text-cyan-300">
                          <span>Rèm {cb.width}×{cb.depth}</span>
                          <button type="button" onClick={() => deleteCurtainBox(w.id, cb.id)} className="text-red-400">
                            ×
                          </button>
                        </div>
                      ))}
                      {w.mepPoints.length > 0 && (
                        <div className="space-y-1 pt-1">
                          {w.mepPoints.map((m) => (
                            <div
                              key={m.id}
                              className="flex flex-wrap items-center gap-1 rounded border p-1 text-[11px]"
                              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                            >
                              <select
                                value={m.category}
                                onChange={(e) => {
                                  const nextCat = e.target.value as MepCategory;
                                  updateMepPoint(w.id, m.id, {
                                    category: nextCat,
                                    elevationZ: MEP_LABELS[nextCat].defaultZ,
                                    note: MEP_LABELS[nextCat].name,
                                  });
                                }}
                                className="rounded px-1 py-0.5 text-[10px] font-bold text-white"
                                style={{ backgroundColor: MEP_LABELS[m.category].color }}
                              >
                                {Object.entries(MEP_LABELS).map(([k, v]) => (
                                  <option
                                    key={k}
                                    value={k}
                                    style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }}
                                  >
                                    {v.short}
                                  </option>
                                ))}
                              </select>
                              <span className="opacity-60">L:</span>
                              <input
                                type="number"
                                value={m.offsetFromStart}
                                onChange={(e) =>
                                  updateMepPoint(w.id, m.id, {
                                    offsetFromStart: Math.max(0, Number(e.target.value) || 0),
                                    measuredFields: { position: true },
                                  })
                                }
                                className={`w-14 rounded border px-1 py-0.5 font-mono ${
                                  isMepFieldMeasured(m, 'position') ? 'font-bold' : 'italic opacity-65'
                                }`}
                                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                              />
                              <span className="opacity-60">Z:</span>
                              <input
                                type="number"
                                value={m.elevationZ}
                                onChange={(e) =>
                                  updateMepPoint(w.id, m.id, {
                                    elevationZ: Math.max(0, Number(e.target.value) || 0),
                                    measuredFields: { elevationZ: true },
                                  })
                                }
                                className={`w-14 rounded border px-1 py-0.5 font-mono ${
                                  isMepFieldMeasured(m, 'elevationZ') ? 'font-bold' : 'italic opacity-65'
                                }`}
                                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                              />
                              <button
                                type="button"
                                onClick={() => deleteMepPoint(w.id, m.id)}
                                className="ml-auto text-red-400"
                              >
                                ×
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Columns / Utility Shafts Section */}
        <div
          className="rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-bold">Cột & Hộp kỹ thuật ({room.columns.length})</h3>
            <button
              type="button"
              onClick={() =>
                addColumn({
                  kind: 'column',
                  x: 0,
                  y: 0,
                  width: 220,
                  depth: 400,
                  rotationDeg: 0,
                  label: `Cột ${room.columns.length + 1}`,
                })
              }
              className="flex items-center gap-1 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" /> Thêm Cột / KT
            </button>
          </div>
          {room.columns.length === 0 ? (
            <p className="text-xs opacity-60">Chưa có cột hoặc hộp kỹ thuật nào trong phòng.</p>
          ) : (
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {room.columns.map((c) => (
                <div
                  key={c.id}
                  className="flex items-center gap-2 rounded-lg border p-2 text-xs"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  <input
                    type="text"
                    value={c.label}
                    onChange={(e) => updateColumn(c.id, { label: e.target.value })}
                    className="w-20 rounded border px-1.5 py-1 font-bold"
                    style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                  />
                  <input
                    type="number"
                    value={c.width}
                    onChange={(e) => updateColumn(c.id, { width: Math.max(50, Number(e.target.value) || 200) })}
                    className="w-16 rounded border px-1.5 py-1 font-mono"
                    style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                  />
                  <span>×</span>
                  <input
                    type="number"
                    value={c.depth}
                    onChange={(e) => updateColumn(c.id, { depth: Math.max(50, Number(e.target.value) || 200) })}
                    className="w-16 rounded border px-1.5 py-1 font-mono"
                    style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                  />
                  <button type="button" onClick={() => deleteColumn(c.id)} className="ml-auto text-red-400">
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Free Interior / Ceiling / Floor MEP Section */}
        <div
          className="rounded-xl border p-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-bold">
              Điện nước giữa phòng / Trần / Sàn ({room.mepPoints?.length ?? 0})
            </h3>
            <button
              type="button"
              onClick={() =>
                addRoomMepPoint({
                  category: 'light_point',
                  x: 1800,
                  y: 2100,
                  elevationZ: room.ceilingHeight || 2700,
                  note: MEP_LABELS.light_point.name,
                })
              }
              className="flex items-center gap-1 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" /> Thêm MEP giữa phòng
            </button>
          </div>
          {!room.mepPoints || room.mepPoints.length === 0 ? (
            <p className="text-xs opacity-60">
              Chưa có điểm điện nước tự do (đầu chờ đèn trần, thoát sàn, ổ cắm sàn...).
            </p>
          ) : (
            <div className="grid gap-2 sm:grid-cols-2">
              {room.mepPoints.map((pt) => (
                <div
                  key={pt.id}
                  className="flex flex-wrap items-center gap-1.5 rounded-lg border p-2 text-xs"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  <select
                    value={pt.category}
                    onChange={(e) => {
                      const nextCat = e.target.value as MepCategory;
                      updateRoomMepPoint(pt.id, {
                        category: nextCat,
                        elevationZ:
                          nextCat === 'light_point'
                            ? room.ceilingHeight || 2700
                            : nextCat === 'water_drain'
                              ? 0
                              : MEP_LABELS[nextCat].defaultZ,
                        note: MEP_LABELS[nextCat].name,
                      });
                    }}
                    className="rounded px-1.5 py-1 text-[11px] font-bold text-white"
                    style={{ backgroundColor: MEP_LABELS[pt.category].color }}
                  >
                    {Object.entries(MEP_LABELS).map(([k, v]) => (
                      <option
                        key={k}
                        value={k}
                        style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }}
                      >
                        [{v.short}] {v.name}
                      </option>
                    ))}
                  </select>
                  <label className="flex items-center gap-1">
                    <span className="opacity-60">X:</span>
                    <input
                      type="number"
                      value={pt.x}
                      onChange={(e) => updateRoomMepPoint(pt.id, { x: Number(e.target.value) || 0 })}
                      className="w-16 rounded border px-1 py-0.5 font-mono"
                      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                    />
                  </label>
                  <label className="flex items-center gap-1">
                    <span className="opacity-60">Y:</span>
                    <input
                      type="number"
                      value={pt.y}
                      onChange={(e) => updateRoomMepPoint(pt.id, { y: Number(e.target.value) || 0 })}
                      className="w-16 rounded border px-1 py-0.5 font-mono"
                      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                    />
                  </label>
                  <label className="flex items-center gap-1">
                    <span className="opacity-60">Z:</span>
                    <input
                      type="number"
                      value={pt.elevationZ}
                      onChange={(e) =>
                        updateRoomMepPoint(pt.id, { elevationZ: Math.max(0, Number(e.target.value) || 0) })
                      }
                      className="w-16 rounded border px-1 py-0.5 font-mono"
                      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => deleteRoomMepPoint(pt.id)}
                    className="ml-auto text-red-400"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
