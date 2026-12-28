import React, { useEffect, useState } from 'react';
import { Check, Delete, Lock, Unlock, X } from 'lucide-react';
import { useSurveyStore } from '../../store/useSurveyStore';
import { evaluateMeasureExpression } from '../../core/solver';

const QUICK_PRESETS = [110, 200, 900, 2100, 2200, 2700];

export const KeypadSheet: React.FC = () => {
  const target = useSurveyStore((s) => s.keypadTarget);
  const closeKeypad = useSurveyStore((s) => s.closeKeypad);
  const setWallLength = useSurveyStore((s) => s.setWallLength);
  const setWallThickness = useSurveyStore((s) => s.setWallThickness);
  const toggleWallLock = useSurveyStore((s) => s.toggleWallLock);
  const setCeilingHeight = useSurveyStore((s) => s.setCeilingHeight);
  const updateOpening = useSurveyStore((s) => s.updateOpening);
  const updateDiagonalLength = useSurveyStore((s) => s.updateDiagonalLength);

  const [expr, setExpr] = useState('');
  const [locked, setLocked] = useState(false);

  useEffect(() => {
    if (target) {
      setExpr(target.initialValue > 0 ? String(target.initialValue) : '');
      setLocked(Boolean(target.locked));
    }
  }, [target]);

  if (!target) return null;

  const evaluated = evaluateMeasureExpression(expr);

  const appendChar = (ch: string) => {
    setExpr((prev) => {
      if ((ch === '+' || ch === '-') && (prev === '' || prev.endsWith('+') || prev.endsWith('-'))) {
        return prev;
      }
      return prev + ch;
    });
  };

  const handleConfirm = () => {
    if (evaluated === null) return;
    switch (target.kind) {
      case 'wall_length':
        if (target.wallId) setWallLength(target.wallId, evaluated);
        break;
      case 'wall_thickness':
        if (target.wallId) setWallThickness(target.wallId, evaluated);
        break;
      case 'ceiling_height':
        setCeilingHeight(evaluated);
        break;
      case 'opening_width':
        if (target.wallId && target.itemId)
          updateOpening(target.wallId, target.itemId, { width: evaluated });
        break;
      case 'opening_offset':
        if (target.wallId && target.itemId)
          updateOpening(target.wallId, target.itemId, { offsetFromStart: evaluated });
        break;
      case 'opening_height':
        if (target.wallId && target.itemId)
          updateOpening(target.wallId, target.itemId, { height: evaluated });
        break;
      case 'opening_sill':
        if (target.wallId && target.itemId)
          updateOpening(target.wallId, target.itemId, { sillHeight: evaluated });
        break;
      case 'diagonal_length':
        if (target.itemId) updateDiagonalLength(target.itemId, evaluated);
        break;
    }
    closeKeypad();
  };

  return (
    <div className="fixed inset-x-0 bottom-0 z-50 flex justify-center bg-black/40 p-2 sm:p-4">
      <div
        data-testid="keypad-sheet"
        className="w-full max-w-md rounded-2xl border p-3 shadow-2xl"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
      >
        {/* Top bar */}
        <div className="mb-2 flex items-center justify-between">
          <div>
            <div className="text-xs font-semibold opacity-70">{target.label}</div>
            <div className="flex items-baseline gap-2">
              <span data-testid="keypad-expr" className="font-mono text-2xl font-bold">
                {expr || '0'}
              </span>
              {expr.includes('+') || expr.includes('-') ? (
                <span data-testid="keypad-eval" className="font-mono text-base font-bold text-sky-400">
                  = {evaluated ?? '...'} mm
                </span>
              ) : (
                <span className="text-xs opacity-60">mm</span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {target.allowLock && target.wallId && (
              <button
                type="button"
                onClick={() => {
                  toggleWallLock(target.wallId!);
                  setLocked((v) => !v);
                }}
                className={`touch-btn flex items-center gap-1 rounded-xl border px-3 text-xs font-bold ${
                  locked ? 'border-amber-400 bg-amber-500/20 text-amber-400' : ''
                }`}
                style={locked ? undefined : { borderColor: 'var(--border-color)' }}
              >
                {locked ? <Lock className="h-4 w-4" /> : <Unlock className="h-4 w-4" />}
                <span>{locked ? 'Đã khóa' : 'Khóa'}</span>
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
              onClick={() => setExpr(String(val))}
              className="shrink-0 rounded-lg border px-3 py-1.5 font-mono text-xs font-bold active:scale-95"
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
            onClick={() => setExpr((p) => p.slice(0, -1))}
            aria-label="Xóa ký tự"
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
            onClick={() => setExpr('')}
            className="touch-btn rounded-xl border text-sm font-bold text-red-400 active:scale-95"
            style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
          >
            C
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
