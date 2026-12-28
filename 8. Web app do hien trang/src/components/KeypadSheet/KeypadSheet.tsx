import React, { useCallback, useEffect, useState } from 'react';
import { Check, Delete, Eraser, Lock, Unlock, X } from 'lucide-react';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import { evaluateMeasureExpression } from '../../core/solver';
import {
  computeColumnFourWayRays,
  computePointFourWayRays,
  getColumnWorldRect,
  getWallLengthMm,
} from '../../core/geometry';

const QUICK_PRESETS = [110, 180, 200, 350, 900, 2100, 2200, 2700];

function evaluateSignedExpression(raw: string, allowNegative: boolean): number | null {
  if (!allowNegative) return evaluateMeasureExpression(raw);
  const cleaned = raw.replace(/\s+/g, '');
  if (!cleaned || !/^[0-9+\-.]+$/.test(cleaned)) return null;
  const tokens = cleaned.match(/[+-]?[0-9]+(?:\.[0-9]+)?/g);
  if (!tokens || tokens.join('') !== cleaned) return null;
  let total = 0;
  for (const t of tokens) {
    const num = Number(t);
    if (!Number.isFinite(num)) return null;
    total += num;
  }
  return Math.round(total);
}

export const KeypadSheet: React.FC = () => {
  const room = useActiveRoom();
  const target = useSurveyStore((s) => s.keypadTarget);
  const closeKeypad = useSurveyStore((s) => s.closeKeypad);
  const setWallLength = useSurveyStore((s) => s.setWallLength);
  const setWallMeasuredTotal = useSurveyStore((s) => s.setWallMeasuredTotal);
  const setWallThickness = useSurveyStore((s) => s.setWallThickness);
  const setWallArcSagitta = useSurveyStore((s) => s.setWallArcSagitta);
  const setWallArcRadius = useSurveyStore((s) => s.setWallArcRadius);
  const filletVertex = useSurveyStore((s) => s.filletVertex);
  const toggleWallLock = useSurveyStore((s) => s.toggleWallLock);
  const setCeilingHeight = useSurveyStore((s) => s.setCeilingHeight);
  const updateOpening = useSurveyStore((s) => s.updateOpening);
  const updateDiagonalLength = useSurveyStore((s) => s.updateDiagonalLength);
  const updateBeam = useSurveyStore((s) => s.updateBeam);
  const updateCurtainBox = useSurveyStore((s) => s.updateCurtainBox);
  const updateColumn = useSurveyStore((s) => s.updateColumn);
  const updateMepPoint = useSurveyStore((s) => s.updateMepPoint);
  const updateRoomMepPoint = useSurveyStore((s) => s.updateRoomMepPoint);
  const updateFloorLevel = useSurveyStore((s) => s.updateFloorLevel);

  const [expr, setExpr] = useState('');
  const [isInitialSelected, setIsInitialSelected] = useState(true);
  const [locked, setLocked] = useState(false);

  useEffect(() => {
    if (target) {
      setExpr(target.initialValue !== 0 ? String(target.initialValue) : '');
      setIsInitialSelected(true);
      setLocked(Boolean(target.locked));
    }
  }, [target]);

  const evaluated = target ? evaluateSignedExpression(expr, Boolean(target.allowNegative)) : null;

  const appendChar = useCallback(
    (ch: string) => {
      const isOp = ch === '+' || ch === '-';
      setExpr((prev) => {
        if (isInitialSelected) {
          setIsInitialSelected(false);
          if (!isOp) {
            // Typing a new digit replaces the pre-selected old number immediately!
            return ch === '00' ? '0' : ch;
          }
          // Pressing + or - continues calculating from the existing number!
          return prev === '' ? (ch === '-' ? '-' : '') : prev + ch;
        }
        if (isOp && (prev === '' || prev.endsWith('+') || prev.endsWith('-'))) {
          if (ch === '-' && prev === '' && target?.allowNegative) return '-';
          return prev;
        }
        return prev + ch;
      });
    },
    [isInitialSelected, target?.allowNegative]
  );

  const clearAll = useCallback(() => {
    setExpr('');
    setIsInitialSelected(false);
  }, []);

  const backspace = useCallback(() => {
    setIsInitialSelected(false);
    setExpr((p) => p.slice(0, -1));
  }, []);

  const handleConfirm = useCallback(() => {
    if (!target || evaluated === null) return;
    const wall = target.wallId && room ? room.walls.find((w) => w.id === target.wallId) : undefined;
    const wallLen = wall && room ? getWallLengthMm(room, wall) : 0;

    switch (target.kind) {
      case 'wall_length':
        if (target.wallId && evaluated > 0) setWallLength(target.wallId, evaluated);
        break;
      case 'wall_measured_total':
        if (target.wallId && evaluated > 0) setWallMeasuredTotal(target.wallId, evaluated);
        break;
      case 'wall_thickness':
        if (target.wallId && evaluated >= 20) setWallThickness(target.wallId, evaluated);
        break;
      case 'wall_arc_sagitta':
        if (target.wallId) {
          const sign = (wall?.arcSagitta ?? 1) < 0 ? -1 : 1;
          setWallArcSagitta(
            target.wallId,
            target.allowNegative ? evaluated : Math.abs(evaluated) * sign,
            true
          );
        }
        break;
      case 'wall_arc_radius':
        if (target.wallId && evaluated >= 50) {
          const sign: 1 | -1 = (wall?.arcSagitta ?? 1) < 0 ? -1 : 1;
          setWallArcRadius(target.wallId, evaluated, sign, true);
        }
        break;
      case 'vertex_fillet_radius':
        if (target.itemId && evaluated >= 50) {
          filletVertex(target.itemId, evaluated);
        }
        break;
      case 'ceiling_height':
        setCeilingHeight(evaluated);
        break;
      case 'opening_width':
        if (target.wallId && target.itemId && evaluated >= 100)
          updateOpening(target.wallId, target.itemId, {
            width: evaluated,
            measuredFields: { width: true },
          });
        break;
      case 'opening_offset':
        if (target.wallId && target.itemId)
          updateOpening(target.wallId, target.itemId, {
            offsetFromStart: Math.max(0, evaluated),
            measuredFields: { offsetLeft: true },
          });
        break;
      case 'opening_offset_right':
        if (target.wallId && target.itemId && wall) {
          const op = wall.openings.find((o) => o.id === target.itemId);
          if (op) {
            const leftOff = Math.max(0, wallLen - op.width - evaluated);
            updateOpening(target.wallId, target.itemId, {
              offsetFromStart: leftOff,
              measuredFields: { offsetRight: true },
            });
          }
        }
        break;
      case 'opening_height':
        if (target.wallId && target.itemId && evaluated >= 100)
          updateOpening(target.wallId, target.itemId, {
            height: evaluated,
            measuredFields: { height: true },
          });
        break;
      case 'opening_sill':
        if (target.wallId && target.itemId)
          updateOpening(target.wallId, target.itemId, {
            sillHeight: Math.max(0, evaluated),
            measuredFields: { sill: true },
          });
        break;
      case 'diagonal_length':
        if (target.itemId && evaluated > 0) updateDiagonalLength(target.itemId, evaluated);
        break;
      case 'beam_drop':
        if (target.wallId && target.itemId && evaluated >= 20)
          updateBeam(target.wallId, target.itemId, {
            dropHeight: evaluated,
            measuredFields: { dropHeight: true },
          });
        break;
      case 'beam_depth':
        if (target.wallId && target.itemId && evaluated >= 20)
          updateBeam(target.wallId, target.itemId, {
            depth: evaluated,
            measuredFields: { depth: true },
          });
        break;
      case 'beam_length':
        if (target.wallId && target.itemId && evaluated >= 50)
          updateBeam(target.wallId, target.itemId, { length: evaluated });
        break;
      case 'beam_offset':
        if (target.wallId && target.itemId)
          updateBeam(target.wallId, target.itemId, { offsetFromStart: Math.max(0, evaluated) });
        break;
      case 'curtain_width':
        if (target.wallId && target.itemId && evaluated >= 20)
          updateCurtainBox(target.wallId, target.itemId, {
            width: evaluated,
            measuredFields: { width: true },
          });
        break;
      case 'curtain_depth':
        if (target.wallId && target.itemId && evaluated >= 20)
          updateCurtainBox(target.wallId, target.itemId, {
            depth: evaluated,
            measuredFields: { depth: true },
          });
        break;
      case 'curtain_length':
        if (target.wallId && target.itemId && evaluated >= 50)
          updateCurtainBox(target.wallId, target.itemId, { length: evaluated });
        break;
      case 'curtain_offset':
        if (target.wallId && target.itemId)
          updateCurtainBox(target.wallId, target.itemId, { offsetFromStart: Math.max(0, evaluated) });
        break;
      case 'column_width':
        if (target.itemId && evaluated >= 50)
          updateColumn(target.itemId, { width: evaluated, measuredFields: { width: true } });
        break;
      case 'column_depth':
        if (target.itemId && evaluated >= 50)
          updateColumn(target.itemId, { depth: evaluated, measuredFields: { depth: true } });
        break;
      case 'column_circumference':
        if (target.itemId && evaluated >= 150) {
          const diameter = Math.max(50, Math.round(evaluated / Math.PI));
          updateColumn(target.itemId, {
            shape: 'round',
            width: diameter,
            depth: diameter,
            measuredFields: { width: true, depth: true },
          });
        }
        break;
      case 'column_offset':
        if (target.itemId)
          updateColumn(target.itemId, {
            offsetFromStart: Math.max(0, evaluated),
            measuredFields: { offsetLeft: true, position: true },
          });
        break;
      case 'column_offset_right':
        if (target.itemId && room) {
          const col = room.columns.find((c) => c.id === target.itemId);
          const colWall = col?.attachedWallId
            ? room.walls.find((w) => w.id === col.attachedWallId)
            : undefined;
          if (col && colWall) {
            const cWallLen = getWallLengthMm(room, colWall);
            const leftOff = Math.max(0, cWallLen - col.width - evaluated);
            updateColumn(target.itemId, {
              offsetFromStart: leftOff,
              measuredFields: { offsetRight: true, position: true },
            });
          }
        }
        break;
      case 'column_x':
        if (target.itemId)
          updateColumn(target.itemId, { x: Math.max(0, evaluated), measuredFields: { position: true } });
        break;
      case 'column_y':
        if (target.itemId)
          updateColumn(target.itemId, { y: Math.max(0, evaluated), measuredFields: { position: true } });
        break;
      case 'column_ray_left':
      case 'column_ray_right':
      case 'column_ray_top':
      case 'column_ray_bottom':
        if (target.itemId && room) {
          const col = room.columns.find((c) => c.id === target.itemId);
          if (col) {
            const rect = getColumnWorldRect(room, col);
            const rays = computeColumnFourWayRays(room, col);
            if (target.kind === 'column_ray_left' && rays.left) {
              updateColumn(col.id, {
                x: Math.round(rays.left.hit.x + evaluated),
                measuredFields: { position: true },
              });
            } else if (target.kind === 'column_ray_right' && rays.right) {
              updateColumn(col.id, {
                x: Math.round(rays.right.hit.x - evaluated - rect.w),
                measuredFields: { position: true },
              });
            } else if (target.kind === 'column_ray_top' && rays.top) {
              updateColumn(col.id, {
                y: Math.round(rays.top.hit.y + evaluated),
                measuredFields: { position: true },
              });
            } else if (target.kind === 'column_ray_bottom' && rays.bottom) {
              updateColumn(col.id, {
                y: Math.round(rays.bottom.hit.y - evaluated - rect.h),
                measuredFields: { position: true },
              });
            }
          }
        }
        break;
      case 'mep_offset':
        if (target.wallId && target.itemId)
          updateMepPoint(target.wallId, target.itemId, {
            offsetFromStart: Math.max(0, evaluated),
            measuredFields: { position: true },
          });
        break;
      case 'mep_offset_right':
        if (target.wallId && target.itemId && wall) {
          const leftOff = Math.max(0, wallLen - evaluated);
          updateMepPoint(target.wallId, target.itemId, {
            offsetFromStart: leftOff,
            measuredFields: { position: true },
          });
        }
        break;
      case 'mep_z':
        if (target.wallId && target.itemId)
          updateMepPoint(target.wallId, target.itemId, {
            elevationZ: Math.max(0, evaluated),
            measuredFields: { elevationZ: true },
          });
        break;
      case 'room_mep_x':
        if (target.itemId)
          updateRoomMepPoint(target.itemId, {
            x: Math.round(evaluated),
            measuredFields: { position: true },
          });
        break;
      case 'room_mep_y':
        if (target.itemId)
          updateRoomMepPoint(target.itemId, {
            y: Math.round(evaluated),
            measuredFields: { position: true },
          });
        break;
      case 'room_mep_z':
        if (target.itemId)
          updateRoomMepPoint(target.itemId, {
            elevationZ: Math.max(0, evaluated),
            measuredFields: { elevationZ: true },
          });
        break;
      case 'room_mep_ray_left':
      case 'room_mep_ray_right':
      case 'room_mep_ray_top':
      case 'room_mep_ray_bottom':
        if (target.itemId && room) {
          const pt = (room.mepPoints || []).find((m) => m.id === target.itemId);
          if (pt) {
            const rays = computePointFourWayRays(room, { x: pt.x, y: pt.y });
            if (target.kind === 'room_mep_ray_left' && rays.left) {
              updateRoomMepPoint(pt.id, {
                x: Math.round(rays.left.hit.x + evaluated),
                measuredFields: { position: true },
              });
            } else if (target.kind === 'room_mep_ray_right' && rays.right) {
              updateRoomMepPoint(pt.id, {
                x: Math.round(rays.right.hit.x - evaluated),
                measuredFields: { position: true },
              });
            } else if (target.kind === 'room_mep_ray_top' && rays.top) {
              updateRoomMepPoint(pt.id, {
                y: Math.round(rays.top.hit.y + evaluated),
                measuredFields: { position: true },
              });
            } else if (target.kind === 'room_mep_ray_bottom' && rays.bottom) {
              updateRoomMepPoint(pt.id, {
                y: Math.round(rays.bottom.hit.y - evaluated),
                measuredFields: { position: true },
              });
            }
          }
        }
        break;
      case 'cos_value':
        if (target.itemId) {
          const label =
            evaluated === 0
              ? 'Cos ±0.000'
              : `Cos ${evaluated > 0 ? '+' : ''}${(evaluated / 1000).toFixed(3)}`;
          updateFloorLevel(target.itemId, { value: evaluated, label });
        }
        break;
    }
    closeKeypad();
  }, [
    target,
    evaluated,
    room,
    setWallLength,
    setWallMeasuredTotal,
    setWallThickness,
    setWallArcSagitta,
    setWallArcRadius,
    filletVertex,
    setCeilingHeight,
    updateOpening,
    updateDiagonalLength,
    updateBeam,
    updateCurtainBox,
    updateColumn,
    updateMepPoint,
    updateRoomMepPoint,
    updateFloorLevel,
    closeKeypad,
  ]);

  // Physical keyboard support (PC / Bluetooth / Samsung Book Cover Keyboard)
  useEffect(() => {
    if (!target) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key >= '0' && e.key <= '9') {
        e.preventDefault();
        appendChar(e.key);
      } else if (e.key === '+' || e.key === '-') {
        e.preventDefault();
        appendChar(e.key);
      } else if (e.key === 'Backspace') {
        e.preventDefault();
        backspace();
      } else if (e.key === 'Delete' || e.key.toLowerCase() === 'c') {
        e.preventDefault();
        clearAll();
      } else if (e.key === 'Enter') {
        e.preventDefault();
        handleConfirm();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        closeKeypad();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [target, appendChar, backspace, clearAll, handleConfirm, closeKeypad]);

  if (!target) return null;

  const hasOperator = expr.slice(1).includes('+') || expr.slice(1).includes('-');

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/45 p-2 sm:p-4"
      onClick={closeKeypad}
    >
      <div
        data-testid="keypad-sheet"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-2xl border p-3 shadow-2xl"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
      >
        {/* Top Display Bar */}
        <div className="mb-2 flex items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="truncate text-xs font-semibold opacity-75">{target.label}</div>
            <div className="mt-1 flex flex-wrap items-baseline gap-2">
              <span
                data-testid="keypad-expr"
                className={`rounded-lg px-1.5 font-mono text-2xl font-bold transition ${
                  isInitialSelected && expr ? 'bg-sky-500/25 text-sky-300 ring-1 ring-sky-400/50' : ''
                }`}
              >
                {expr || '0'}
              </span>
              {hasOperator ? (
                <span data-testid="keypad-eval" className="font-mono text-base font-bold text-sky-400">
                  = {evaluated ?? '...'} mm
                </span>
              ) : (
                <span className="text-xs opacity-60">mm</span>
              )}
            </div>
            {isInitialSelected && expr && (
              <div className="mt-0.5 text-[10px] text-sky-400">
                Gõ số mới để thay ngay • Bấm + / − để cộng trừ tiếp
              </div>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={clearAll}
              data-testid="keypad-clear-all"
              title="Xóa tất cả để nhập lại"
              className="touch-btn flex items-center gap-1 rounded-xl border border-red-500/50 bg-red-500/15 px-2.5 text-xs font-bold text-red-400 active:scale-95"
            >
              <Eraser className="h-4 w-4" />
              <span>Xóa hết</span>
            </button>
            {target.allowLock && target.wallId && (
              <button
                type="button"
                onClick={() => {
                  toggleWallLock(target.wallId!);
                  setLocked((v) => !v);
                }}
                className={`touch-btn flex items-center gap-1 rounded-xl border px-2.5 text-xs font-bold ${
                  locked ? 'border-amber-400 bg-amber-500/20 text-amber-400' : ''
                }`}
                style={locked ? undefined : { borderColor: 'var(--border-color)' }}
              >
                {locked ? <Lock className="h-4 w-4" /> : <Unlock className="h-4 w-4" />}
              </button>
            )}
            <button
              type="button"
              onClick={closeKeypad}
              className="touch-btn flex items-center justify-center rounded-xl border px-2.5"
              style={{ borderColor: 'var(--border-color)' }}
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Quick interior presets */}
        <div className="no-scrollbar mb-2 flex gap-1.5 overflow-x-auto pb-1">
          {QUICK_PRESETS.map((val) => (
            <button
              key={val}
              type="button"
              onClick={() => {
                setExpr(String(val));
                setIsInitialSelected(false);
              }}
              className="shrink-0 rounded-lg border px-2.5 py-1.5 font-mono text-xs font-bold active:scale-95"
              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
            >
              {val}
            </button>
          ))}
        </div>

        {/* 1-Hand Numpad with +/- */}
        <div className="grid grid-cols-4 gap-1.5">
          {['7', '8', '9'].map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => appendChar(k)}
              className="touch-btn rounded-xl border text-lg font-bold active:scale-95"
              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
            >
              {k}
            </button>
          ))}
          <button
            type="button"
            onClick={backspace}
            aria-label="Xóa 1 ký tự"
            className="touch-btn flex items-center justify-center rounded-xl border text-amber-400 active:scale-95"
            style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
          >
            <Delete className="h-5 w-5" />
          </button>

          {['4', '5', '6'].map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => appendChar(k)}
              className="touch-btn rounded-xl border text-lg font-bold active:scale-95"
              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
            >
              {k}
            </button>
          ))}
          <button
            type="button"
            onClick={() => appendChar('+')}
            className="touch-btn rounded-xl border bg-sky-600/20 text-xl font-bold text-sky-400 active:scale-95"
            style={{ borderColor: 'var(--border-color)' }}
          >
            +
          </button>

          {['1', '2', '3'].map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => appendChar(k)}
              className="touch-btn rounded-xl border text-lg font-bold active:scale-95"
              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
            >
              {k}
            </button>
          ))}
          <button
            type="button"
            onClick={() => appendChar('-')}
            className="touch-btn rounded-xl border bg-sky-600/20 text-xl font-bold text-sky-400 active:scale-95"
            style={{ borderColor: 'var(--border-color)' }}
          >
            −
          </button>

          <button
            type="button"
            onClick={clearAll}
            className="touch-btn rounded-xl border text-xs font-bold text-red-400 active:scale-95"
            style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
          >
            AC
          </button>
          <button
            type="button"
            onClick={() => appendChar('0')}
            className="touch-btn rounded-xl border text-lg font-bold active:scale-95"
            style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
          >
            0
          </button>
          <button
            type="button"
            onClick={() => appendChar('00')}
            className="touch-btn rounded-xl border text-base font-bold active:scale-95"
            style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
          >
            00
          </button>
          <button
            type="button"
            onClick={handleConfirm}
            disabled={evaluated === null}
            data-testid="keypad-confirm"
            className="touch-btn flex items-center justify-center rounded-xl bg-emerald-600 text-white font-bold disabled:opacity-40 active:scale-95"
          >
            <Check className="h-6 w-6" />
          </button>
        </div>
      </div>
    </div>
  );
};
