import { useRef, useState, type CSSProperties, type DragEvent, type MouseEvent } from 'react';
import { ImagePlus } from 'lucide-react';
import type { PageImageSlot } from '../../../types/portfolio';
import { useMediaUrl } from '../../../utils/imageProcessor';

interface ImageSlotFrameProps {
  slot?: PageImageSlot;
  overrideImageId?: string;
  slotIndex: number;
  selected?: boolean;
  interactive?: boolean;
  preferThumb?: boolean;
  placeholderLabel?: string;
  accentColor?: string;
  bgColor?: string;
  style?: CSSProperties;
  onSelectSlot?: (slotIndex: number) => void;
  onDropFile?: (slotIndex: number, file: File) => void;
  onPanChange?: (slotIndex: number, offsetX: number, offsetY: number) => void;
}

export function ImageSlotFrame({
  slot,
  overrideImageId,
  slotIndex,
  selected = false,
  interactive = false,
  preferThumb = false,
  placeholderLabel = 'Kéo thả hoặc chọn ảnh phối cảnh',
  accentColor = '#C2A890',
  bgColor = '#22201E',
  style,
  onSelectSlot,
  onDropFile,
  onPanChange,
}: ImageSlotFrameProps) {
  const effectiveImageId = overrideImageId ?? slot?.imageId;
  const imageUrl = useMediaUrl(effectiveImageId, preferThumb);
  const [isDragOver, setIsDragOver] = useState(false);
  const dragStateRef = useRef<{
    startX: number;
    startY: number;
    origX: number;
    origY: number;
    rectW: number;
    rectH: number;
  } | null>(null);

  const fitMode = slot?.fitMode ?? 'contain';
  const zoom = slot?.zoom ?? 1;
  const offsetX = slot?.offsetX ?? 0;
  const offsetY = slot?.offsetY ?? 0;

  const isLightBg = (() => {
    const hex = bgColor.replace('#', '');
    if (hex.length !== 6) return false;
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    return (0.299 * r + 0.587 * g + 0.114 * b) > 155;
  })();

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    if (!interactive) return;
    e.preventDefault();
    e.stopPropagation();
    if (!isDragOver) setIsDragOver(true);
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    if (!interactive) return;
    e.preventDefault();
    e.stopPropagation();
    setIsDragOver(false);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    if (!interactive) return;
    e.preventDefault();
    e.stopPropagation();
    setIsDragOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file && onDropFile) {
      onSelectSlot?.(slotIndex);
      onDropFile(slotIndex, file);
    }
  };

  const handleMouseDown = (e: MouseEvent<HTMLDivElement>) => {
    if (!interactive) return;
    onSelectSlot?.(slotIndex);
    if (!imageUrl || fitMode !== 'cover' || !onPanChange) return;

    const rect = e.currentTarget.getBoundingClientRect();
    dragStateRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      origX: offsetX,
      origY: offsetY,
      rectW: Math.max(rect.width, 1),
      rectH: Math.max(rect.height, 1),
    };

    const handleMove = (ev: globalThis.MouseEvent) => {
      const st = dragStateRef.current;
      if (!st) return;
      const dxPct = ((ev.clientX - st.startX) / st.rectW) * 100;
      const dyPct = ((ev.clientY - st.startY) / st.rectH) * 100;
      const nextX = Math.max(-50, Math.min(50, Math.round((st.origX - dxPct) * 10) / 10));
      const nextY = Math.max(-50, Math.min(50, Math.round((st.origY - dyPct) * 10) / 10));
      onPanChange(slotIndex, nextX, nextY);
    };

    const handleUp = () => {
      dragStateRef.current = null;
      window.removeEventListener('mousemove', handleMove);
      window.removeEventListener('mouseup', handleUp);
    };

    window.addEventListener('mousemove', handleMove);
    window.addEventListener('mouseup', handleUp);
  };

  return (
    <div
      onClick={(e) => {
        if (!interactive) return;
        e.stopPropagation();
        onSelectSlot?.(slotIndex);
      }}
      onMouseDown={handleMouseDown}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      style={{
        position: 'relative',
        overflow: 'hidden',
        backgroundColor: bgColor,
        width: '100%',
        height: '100%',
        minWidth: 0,
        minHeight: 0,
        outline:
          interactive && isDragOver
            ? `4px dashed ${accentColor}`
            : interactive && selected
              ? `3px solid ${accentColor}`
              : 'none',
        outlineOffset: -3,
        cursor: interactive ? (imageUrl && fitMode === 'cover' ? 'grab' : 'pointer') : 'default',
        ...style,
      }}
    >
      {imageUrl ? (
        <img
          src={imageUrl}
          alt={slot?.caption || `Ảnh ${slotIndex + 1}`}
          draggable={false}
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            objectFit: fitMode,
            objectPosition: fitMode === 'cover' ? `${50 + offsetX}% ${50 + offsetY}%` : 'center center',
            transform: fitMode === 'cover' && zoom !== 1 ? `scale(${zoom})` : undefined,
            transformOrigin: `${50 + offsetX}% ${50 + offsetY}%`,
            display: 'block',
            userSelect: 'none',
          }}
        />
      ) : (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 14,
            color: isLightBg ? 'rgba(30,28,26,0.45)' : 'rgba(255,255,255,0.45)',
            border: isLightBg ? '2px dashed rgba(30,28,26,0.16)' : '2px dashed rgba(255,255,255,0.14)',
          }}
        >
          <ImagePlus size={44} strokeWidth={1.4} />
          <span style={{ fontSize: 18, letterSpacing: '0.06em', fontWeight: 500 }}>
            {placeholderLabel}
          </span>
        </div>
      )}

      {slot?.caption?.trim() && (
        <div
          style={{
            position: 'absolute',
            left: 20,
            bottom: 20,
            background: 'rgba(12, 12, 12, 0.65)',
            color: '#F5F5F4',
            padding: '8px 16px',
            borderRadius: 4,
            fontSize: 15,
            letterSpacing: '0.04em',
            backdropFilter: 'blur(6px)',
            maxWidth: '80%',
          }}
        >
          {slot.caption}
        </div>
      )}
    </div>
  );
}
