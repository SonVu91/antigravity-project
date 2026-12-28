import React, { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, Check, Trash2, Type, X } from 'lucide-react';
import { v4 as uuidv4 } from 'uuid';
import type { PhotoAnnotation, PhotoItem } from '../../core/schema';
import { loadBlobFromDb } from '../../core/storage';

interface Props {
  photo: PhotoItem;
  onSave: (annotations: PhotoAnnotation[]) => void;
  onClose: () => void;
}

export const PhotoAnnotatorModal: React.FC<Props> = ({ photo, onSave, onClose }) => {
  const [imgUrl, setImgUrl] = useState<string | null>(null);
  const [annotations, setAnnotations] = useState<PhotoAnnotation[]>(photo.annotations);
  const [mode, setMode] = useState<'arrow' | 'text'>('arrow');
  const [color, setColor] = useState('#ef4444');
  const [draftArrow, setDraftArrow] = useState<{ x1: number; y1: number; x2: number; y2: number } | null>(null);
  const [textInput, setTextInput] = useState('');
  const [pendingTextPt, setPendingTextPt] = useState<{ x: number; y: number } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  useEffect(() => {
    let active = true;
    let url: string | null = null;
    loadBlobFromDb(photo.blobKey).then((blob) => {
      if (blob && active) {
        url = URL.createObjectURL(blob);
        setImgUrl(url);
      }
    });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [photo.blobKey]);

  const toNorm = (e: React.PointerEvent<SVGSVGElement>) => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect) return { x: 0, y: 0 };
    return {
      x: Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)),
    };
  };

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    const pt = toNorm(e);
    if (mode === 'arrow') {
      setDraftArrow({ x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y });
    } else {
      setPendingTextPt(pt);
      setTextInput('');
    }
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!draftArrow) return;
    const pt = toNorm(e);
    setDraftArrow((d) => (d ? { ...d, x2: pt.x, y2: pt.y } : null));
  };

  const handlePointerUp = () => {
    if (!draftArrow) return;
    if (Math.hypot(draftArrow.x2 - draftArrow.x1, draftArrow.y2 - draftArrow.y1) > 0.02) {
      setAnnotations((prev) => [
        ...prev,
        { id: uuidv4(), kind: 'arrow', ...draftArrow, color },
      ]);
    }
    setDraftArrow(null);
  };

  const commitText = () => {
    if (pendingTextPt && textInput.trim()) {
      setAnnotations((prev) => [
        ...prev,
        {
          id: uuidv4(),
          kind: 'text',
          x1: pendingTextPt.x,
          y1: pendingTextPt.y,
          text: textInput.trim(),
          color,
        },
      ]);
    }
    setPendingTextPt(null);
    setTextInput('');
  };

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-black/90 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-white">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setMode('arrow')}
            className={`touch-btn flex items-center gap-1 rounded-xl px-3 text-xs font-bold ${
              mode === 'arrow' ? 'bg-sky-600' : 'bg-slate-800'
            }`}
          >
            <ArrowUpRight className="h-4 w-4" /> Vẽ mũi tên
          </button>
          <button
            type="button"
            onClick={() => setMode('text')}
            className={`touch-btn flex items-center gap-1 rounded-xl px-3 text-xs font-bold ${
              mode === 'text' ? 'bg-sky-600' : 'bg-slate-800'
            }`}
          >
            <Type className="h-4 w-4" /> Ghi chữ
          </button>
          {['#ef4444', '#facc15', '#22c55e', '#38bdf8'].map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setColor(c)}
              className={`h-8 w-8 rounded-full border-2 ${color === c ? 'border-white scale-110' : 'border-transparent'}`}
              style={{ backgroundColor: c }}
            />
          ))}
          <button
            type="button"
            onClick={() => setAnnotations((prev) => prev.slice(0, -1))}
            className="touch-btn flex items-center gap-1 rounded-xl bg-slate-800 px-3 text-xs"
          >
            <Trash2 className="h-4 w-4" /> Xóa nét cuối
          </button>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              onSave(annotations);
              onClose();
            }}
            className="touch-btn flex items-center gap-1 rounded-xl bg-emerald-600 px-4 text-xs font-bold text-white"
          >
            <Check className="h-4 w-4" /> Lưu chú thích
          </button>
          <button
            type="button"
            onClick={onClose}
            className="touch-btn rounded-xl bg-slate-800 px-3 text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
      </div>

      <div className="relative flex flex-1 items-center justify-center overflow-hidden">
        {imgUrl && (
          <div className="relative max-h-full max-w-full">
            <img src={imgUrl} alt="Ảnh hiện trạng" className="max-h-[78vh] max-w-full rounded-lg object-contain" />
            <svg
              ref={svgRef}
              viewBox="0 0 1000 1000"
              preserveAspectRatio="none"
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              className="absolute inset-0 h-full w-full touch-none"
            >
              <defs>
                <marker id="arrowhead" markerWidth="10" markerHeight="7" refX="8" refY="3.5" orient="auto">
                  <polygon points="0 0, 10 3.5, 0 7" fill="#ef4444" />
                </marker>
              </defs>
              {annotations.map((ann) =>
                ann.kind === 'arrow' && ann.x2 !== undefined && ann.y2 !== undefined ? (
                  <line
                    key={ann.id}
                    x1={ann.x1 * 1000}
                    y1={ann.y1 * 1000}
                    x2={ann.x2 * 1000}
                    y2={ann.y2 * 1000}
                    stroke={ann.color}
                    strokeWidth="8"
                    markerEnd="url(#arrowhead)"
                  />
                ) : (
                  <text
                    key={ann.id}
                    x={ann.x1 * 1000}
                    y={ann.y1 * 1000}
                    fill={ann.color}
                    fontSize="36"
                    fontWeight="bold"
                    stroke="#000"
                    strokeWidth="2"
                  >
                    {ann.text}
                  </text>
                )
              )}
              {draftArrow && (
                <line
                  x1={draftArrow.x1 * 1000}
                  y1={draftArrow.y1 * 1000}
                  x2={draftArrow.x2 * 1000}
                  y2={draftArrow.y2 * 1000}
                  stroke={color}
                  strokeWidth="8"
                  strokeDasharray="14 8"
                />
              )}
            </svg>
          </div>
        )}
      </div>

      {pendingTextPt && (
        <div className="mt-2 flex items-center justify-center gap-2">
          <input
            type="text"
            autoFocus
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') commitText();
            }}
            placeholder="Nhập chú thích (VD: Hộp gen, Ống thoát...)"
            className="w-72 rounded-xl border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-white outline-none"
          />
          <button
            type="button"
            onClick={commitText}
            className="touch-btn rounded-xl bg-sky-600 px-4 text-xs font-bold text-white"
          >
            Thêm chữ
          </button>
        </div>
      )}
    </div>
  );
};
