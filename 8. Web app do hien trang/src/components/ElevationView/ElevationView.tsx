import React, { useEffect, useRef, useState } from 'react';
import { Camera, Mic, Pencil, Square, Trash2, Volume2 } from 'lucide-react';
import { v4 as uuidv4 } from 'uuid';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import { getWallArcGeometry, getWallLengthMm } from '../../core/geometry';
import {
  formatDimValue,
  isBeamFieldMeasured,
  isCeilingMeasured,
  isColumnFieldMeasured,
  isMepFieldMeasured,
  isOpeningFieldMeasured,
  isWallLengthMeasured,
} from '../../core/measurement';
import { getMepColor, MEP_LABELS, type PhotoItem, type Wall } from '../../core/schema';
import { compressImageToWebP } from '../../core/media';
import { deleteBlobFromDb, loadBlobFromDb, saveBlobToDb } from '../../core/storage';
import { PhotoAnnotatorModal } from './PhotoAnnotatorModal';

const BlobThumbnail: React.FC<{ blobKey: string; count: number; onClick: () => void }> = ({
  blobKey,
  count,
  onClick,
}) => {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    let objUrl: string | null = null;
    loadBlobFromDb(blobKey).then((blob) => {
      if (blob && active) {
        objUrl = URL.createObjectURL(blob);
        setUrl(objUrl);
      }
    });
    return () => {
      active = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [blobKey]);

  return (
    <button
      type="button"
      onClick={onClick}
      className="group relative h-24 w-32 overflow-hidden rounded-xl border"
      style={{ borderColor: 'var(--border-color)' }}
    >
      {url ? (
        <img src={url} alt="Ảnh hiện trạng" className="h-full w-full object-cover" />
      ) : (
        <div className="flex h-full w-full items-center justify-center text-[10px] opacity-60">Đang tải...</div>
      )}
      <span className="absolute bottom-1 right-1 flex items-center gap-0.5 rounded bg-black/75 px-1.5 py-0.5 text-[10px] font-bold text-white">
        <Pencil className="h-2.5 w-2.5" /> {count > 0 ? count : 'Vẽ'}
      </span>
    </button>
  );
};

const AudioMemoPlayer: React.FC<{ blobKey: string; durationSec: number; onDelete: () => void }> = ({
  blobKey,
  durationSec,
  onDelete,
}) => {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    let objUrl: string | null = null;
    loadBlobFromDb(blobKey).then((blob) => {
      if (blob && active) {
        objUrl = URL.createObjectURL(blob);
        setUrl(objUrl);
      }
    });
    return () => {
      active = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [blobKey]);

  return (
    <div
      className="flex items-center gap-2 rounded-xl border px-2.5 py-1.5 text-xs"
      style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
    >
      <Volume2 className="h-4 w-4 text-sky-400" />
      {url ? (
        <audio src={url} controls className="h-7 max-w-[180px]" />
      ) : (
        <span className="opacity-60">{durationSec}s</span>
      )}
      <button type="button" onClick={onDelete} className="text-red-400">
        <Trash2 className="h-3.5 w-3.5" />
      </button>
    </div>
  );
};

export const ElevationView: React.FC = () => {
  const room = useActiveRoom();
  const theme = useSurveyStore((s) => s.theme);
  const openKeypad = useSurveyStore((s) => s.openKeypad);
  const addWallPhoto = useSurveyStore((s) => s.addWallPhoto);
  const setPhotoAnnotations = useSurveyStore((s) => s.setPhotoAnnotations);
  const deleteWallPhoto = useSurveyStore((s) => s.deleteWallPhoto);
  const addWallVoiceNote = useSurveyStore((s) => s.addWallVoiceNote);
  const deleteWallVoiceNote = useSurveyStore((s) => s.deleteWallVoiceNote);

  const [annotating, setAnnotating] = useState<{ wallId: string; photo: PhotoItem } | null>(null);
  const [recordingWallId, setRecordingWallId] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const recordStartRef = useRef<number>(0);

  if (!room) return null;

  const isSunlight = theme === 'sunlight';
  const ceilH = room.ceilingHeight || 2700;

  const handlePhotoUpload = async (wallId: string, files: FileList | null) => {
    if (!files || files.length === 0) return;
    for (const file of Array.from(files)) {
      const compressed = await compressImageToWebP(file, 1600, 0.8);
      const blobKey = `img_${uuidv4()}`;
      await saveBlobToDb(blobKey, compressed, compressed.type);
      addWallPhoto(wallId, {
        blobKey,
        caption: '',
        createdAt: new Date().toISOString(),
        annotations: [],
      });
    }
  };

  const toggleRecording = async (wallId: string) => {
    if (recordingWallId === wallId && recorderRef.current) {
      recorderRef.current.stop();
      setRecordingWallId(null);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      recordStartRef.current = Date.now();
      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: rec.mimeType || 'audio/webm' });
        const blobKey = `audio_${uuidv4()}`;
        await saveBlobToDb(blobKey, blob, blob.type);
        const dur = Math.max(1, Math.round((Date.now() - recordStartRef.current) / 1000));
        addWallVoiceNote(wallId, {
          blobKey,
          durationSec: dur,
          createdAt: new Date().toISOString(),
        });
      };
      recorderRef.current = rec;
      rec.start();
      setRecordingWallId(wallId);
    } catch {
      alert('Không thể mở micro trên thiết bị này. Vui lòng cấp quyền Micro.');
    }
  };

  const renderWallElevationSvg = (wall: Wall) => {
    const wallLen = Math.max(500, getWallLengthMm(room, wall));
    const padX = 500;
    const padTop = 380;
    const padBot = 360;
    const vbW = wallLen + padX * 2;
    const vbH = ceilH + padTop + padBot;
    const strokeCol = isSunlight ? '#020617' : '#e2e8f0';
    const textCol = isSunlight ? '#020617' : '#cbd5e1';
    const titleCol = isSunlight ? '#0369a1' : '#38bdf8';
    const beamStroke = isSunlight ? '#6d28d9' : '#a855f7';
    const beamText = isSunlight ? '#6d28d9' : '#c084fc';
    const curtainStroke = isSunlight ? '#0e7490' : '#06b6d4';
    const colStroke = isSunlight ? '#b45309' : '#f59e0b';
    const colText = isSunlight ? '#b45309' : '#fbbf24';
    const doorStroke = isSunlight ? '#1d4ed8' : '#3b82f6';
    const doorText = isSunlight ? '#1d4ed8' : '#60a5fa';
    const winStroke = isSunlight ? '#0e7490' : '#06b6d4';
    const winText = isSunlight ? '#0e7490' : '#22d3ee';
    const sillText = isSunlight ? '#b45309' : '#f59e0b';
    const unmeasuredOp = isSunlight ? 0.68 : 0.48;

    return (
      <svg
        viewBox={`0 0 ${vbW} ${vbH}`}
        className="w-full max-h-[260px] rounded-xl border"
        style={{
          backgroundColor: isSunlight ? '#ffffff' : '#0b1120',
          borderColor: 'var(--border-color)',
          colorScheme: isSunlight ? 'only light' : 'dark',
        }}
      >
        {/* Explicit SVG backdrop to defeat mobile Force Dark */}
        <rect x={0} y={0} width={vbW} height={vbH} fill={isSunlight ? '#ffffff' : '#0b1120'} />

        {/* Wall Outer Frame */}
        <rect
          x={padX}
          y={padTop}
          width={wallLen}
          height={ceilH}
          fill={isSunlight ? '#f1f5f9' : '#111827'}
          stroke={strokeCol}
          strokeWidth={22}
        />

        {/* Floor (±0) and Ceiling (+H) Reference Lines */}
        <text x={padX - 60} y={padTop + ceilH + 35} textAnchor="end" fontSize={125} fill={textCol} fontWeight="bold">
          ±0
        </text>
        <text
          x={padX - 60}
          y={padTop + 40}
          textAnchor="end"
          fontSize={125}
          fill={textCol}
          fontWeight={isCeilingMeasured(room) ? 'bold' : 'normal'}
          fontStyle={isCeilingMeasured(room) ? 'normal' : 'italic'}
          opacity={isCeilingMeasured(room) ? 1 : unmeasuredOp}
        >
          {isCeilingMeasured(room) ? `+${ceilH}` : `~+${ceilH}`}
        </text>
        <text x={padX + wallLen / 2} y={padTop - 110} textAnchor="middle" fontSize={155} fill={titleCol} fontWeight="bold">
          {(() => {
            const arc = getWallArcGeometry(room, wall);
            const base = `MẶT ĐỨNG TƯỜNG ${wall.label} — ${formatDimValue(wallLen, isWallLengthMeasured(wall))} × ${formatDimValue(ceilH, isCeilingMeasured(room))} mm`;
            return arc
              ? `${base}  [TRẢI CUNG R${Math.round(arc.radius)} | h=${Math.round(arc.absSagitta)}]`
              : base;
          })()}
        </text>

        {/* Ceiling Beams */}
        {wall.beams.map((b) => {
          const dropM = isBeamFieldMeasured(b, 'dropHeight');
          return (
            <g key={b.id}>
              <rect
                x={padX + b.offsetFromStart}
                y={padTop}
                width={b.length}
                height={b.dropHeight}
                fill={isSunlight ? 'rgba(109,40,217,0.16)' : 'rgba(168,85,247,0.25)'}
                stroke={beamStroke}
                strokeWidth={16}
                strokeDasharray="60 40"
              />
              <text
                x={padX + b.offsetFromStart + b.length / 2}
                y={padTop + b.dropHeight / 2 + 45}
                textAnchor="middle"
                fontSize={120}
                fill={beamText}
                fontWeight={dropM ? 'bold' : 'normal'}
                fontStyle={dropM ? 'normal' : 'italic'}
                opacity={dropM ? 1 : unmeasuredOp}
              >
                Dầm H={formatDimValue(b.dropHeight, dropM)}
              </text>
            </g>
          );
        })}

        {/* Curtain Boxes */}
        {wall.curtainBoxes.map((cb) => (
          <g key={cb.id}>
            <rect
              x={padX + cb.offsetFromStart}
              y={padTop}
              width={cb.length}
              height={cb.depth}
              fill={isSunlight ? 'rgba(14,116,144,0.16)' : 'rgba(6,182,212,0.22)'}
              stroke={curtainStroke}
              strokeWidth={14}
            />
          </g>
        ))}

        {/* Attached Columns / Shafts on this wall */}
        {room.columns
          .filter((c) => c.attachedWallId === wall.id && c.offsetFromStart !== undefined)
          .map((c) => {
            const wM = isColumnFieldMeasured(c, 'width');
            return (
              <g key={c.id}>
                <rect
                  x={padX + (c.offsetFromStart ?? 0)}
                  y={padTop}
                  width={c.width}
                  height={ceilH}
                  fill={isSunlight ? 'rgba(180,83,9,0.14)' : 'rgba(245,158,11,0.22)'}
                  stroke={colStroke}
                  strokeWidth={18}
                />
                <text
                  x={padX + (c.offsetFromStart ?? 0) + c.width / 2}
                  y={padTop + ceilH / 2}
                  textAnchor="middle"
                  fontSize={115}
                  fill={colText}
                  fontWeight={wM ? 'bold' : 'normal'}
                  fontStyle={wM ? 'normal' : 'italic'}
                  opacity={wM ? 1 : unmeasuredOp}
                >
                  {c.label} ({formatDimValue(c.width, wM)})
                </text>
              </g>
            );
          })}

        {/* Doors & Windows */}
        {wall.openings.map((op) => {
          const x = padX + op.offsetFromStart;
          const y = padTop + (ceilH - op.sillHeight - op.height);
          const isDoor = op.type === 'door';
          const wM = isOpeningFieldMeasured(op, 'width');
          const hM = isOpeningFieldMeasured(op, 'height');
          const sM = isOpeningFieldMeasured(op, 'sill');
          const dimAllM = wM && hM;
          return (
            <g
              key={op.id}
              className="cursor-pointer"
              onClick={() =>
                openKeypad({
                  kind: 'opening_height',
                  wallId: wall.id,
                  itemId: op.id,
                  label: isDoor ? `Cao cửa đi C — Tường ${wall.label}` : `Cao cánh cửa sổ C2 — Tường ${wall.label}`,
                  initialValue: op.height,
                })
              }
            >
              <rect
                x={x}
                y={y}
                width={op.width}
                height={op.height}
                fill={
                  isDoor
                    ? isSunlight
                      ? 'rgba(29,78,216,0.14)'
                      : 'rgba(59,130,246,0.22)'
                    : isSunlight
                      ? 'rgba(14,116,144,0.14)'
                      : 'rgba(6,182,212,0.22)'
                }
                stroke={isDoor ? doorStroke : winStroke}
                strokeWidth={20}
              />
              <text
                x={x + op.width / 2}
                y={y + op.height / 2}
                textAnchor="middle"
                fontSize={125}
                fill={isDoor ? doorText : winText}
                fontWeight={dimAllM ? 'bold' : 'normal'}
                fontStyle={dimAllM ? 'normal' : 'italic'}
                opacity={dimAllM ? 1 : unmeasuredOp}
              >
                {formatDimValue(op.width, wM)}×{formatDimValue(op.height, hM)}
              </text>
              {!isDoor && op.sillHeight > 0 && (
                <text
                  x={x + op.width / 2}
                  y={padTop + ceilH - op.sillHeight / 2 + 40}
                  textAnchor="middle"
                  fontSize={115}
                  fill={sillText}
                  fontWeight={sM ? 'bold' : 'normal'}
                  fontStyle={sM ? 'normal' : 'italic'}
                  opacity={sM ? 1 : unmeasuredOp}
                >
                  C1: {formatDimValue(op.sillHeight, sM)}
                </text>
              )}
            </g>
          );
        })}

        {/* MEP Points with Elevation Z (Clickable to edit Z directly!) */}
        {wall.mepPoints.map((pt) => {
          const meta = MEP_LABELS[pt.category];
          const mepCol = getMepColor(pt.category, isSunlight);
          const mx = padX + pt.offsetFromStart;
          const my = padTop + (ceilH - pt.elevationZ);
          const zM = isMepFieldMeasured(pt, 'elevationZ');
          return (
            <g
              key={pt.id}
              className="cursor-pointer"
              onClick={() =>
                openKeypad({
                  kind: 'mep_z',
                  wallId: wall.id,
                  itemId: pt.id,
                  label: `${meta.name} — Cao độ Z Tường ${wall.label} (mm)`,
                  initialValue: pt.elevationZ,
                })
              }
            >
              <circle cx={mx} cy={my} r={85} fill={mepCol} stroke="#fff" strokeWidth={14} />
              <text x={mx} y={my + 32} textAnchor="middle" fontSize={85} fill="#fff" fontWeight="bold">
                {meta.short}
              </text>
              <rect
                x={mx - 155}
                y={my - 210}
                width={310}
                height={115}
                rx={24}
                fill={isSunlight ? '#ffffff' : '#0b1120'}
                stroke={mepCol}
                strokeWidth={10}
                opacity={zM ? 1 : unmeasuredOp}
              />
              <text
                x={mx}
                y={my - 120}
                textAnchor="middle"
                fontSize={95}
                fill={mepCol}
                fontWeight={zM ? 'bold' : 'normal'}
                fontStyle={zM ? 'normal' : 'italic'}
                opacity={zM ? 1 : unmeasuredOp}
              >
                {zM ? `+${pt.elevationZ}` : `~+${pt.elevationZ}`}
              </text>
            </g>
          );
        })}
      </svg>
    );
  };

  return (
    <div className="h-full overflow-auto p-3 sm:p-4">
      <div className="mx-auto max-w-5xl space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-bold">Mặt đứng tự động & Ảnh thực tế — {room.name}</h2>
            <p className="text-xs opacity-70">
              Nhìn từ trong phòng ra (Trái → Phải). Chạm trực tiếp vào cửa hoặc ký hiệu Điện nước (MEP) trên mặt đứng để sửa nhanh cao độ.
            </p>
          </div>
        </div>

        {room.walls.map((wall) => (
          <section
            key={wall.id}
            className="space-y-3 rounded-2xl border p-3"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            {renderWallElevationSvg(wall)}

            {/* Photos + Voice Notes Strip */}
            <div className="flex flex-wrap items-center gap-2">
              <label className="touch-btn flex cursor-pointer items-center gap-1.5 rounded-xl bg-sky-600 px-3 text-xs font-bold text-white">
                <Camera className="h-4 w-4" />
                <span>+ Thêm ảnh thực tế</span>
                <input
                  type="file"
                  accept="image/*"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    handlePhotoUpload(wall.id, e.target.files);
                    e.target.value = '';
                  }}
                />
              </label>

              <button
                type="button"
                onClick={() => toggleRecording(wall.id)}
                className={`touch-btn flex items-center gap-1.5 rounded-xl border px-3 text-xs font-bold ${
                  recordingWallId === wall.id
                    ? 'animate-pulse border-red-500 bg-red-600 text-white'
                    : ''
                }`}
                style={
                  recordingWallId === wall.id
                    ? undefined
                    : { backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }
                }
              >
                {recordingWallId === wall.id ? (
                  <>
                    <Square className="h-4 w-4" /> Dừng ghi âm
                  </>
                ) : (
                  <>
                    <Mic className="h-4 w-4 text-amber-400" /> Ghi âm nhắc việc
                  </>
                )}
              </button>
            </div>

            {wall.photos.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {wall.photos.map((photo) => (
                  <div key={photo.id} className="relative">
                    <BlobThumbnail
                      blobKey={photo.blobKey}
                      count={photo.annotations.length}
                      onClick={() => setAnnotating({ wallId: wall.id, photo })}
                    />
                    <button
                      type="button"
                      onClick={() => {
                        deleteBlobFromDb(photo.blobKey).catch(() => {});
                        deleteWallPhoto(wall.id, photo.id);
                      }}
                      className="absolute -right-1.5 -top-1.5 flex h-6 w-6 items-center justify-center rounded-full bg-red-600 text-white shadow"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {wall.voiceNotes.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {wall.voiceNotes.map((vn) => (
                  <AudioMemoPlayer
                    key={vn.id}
                    blobKey={vn.blobKey}
                    durationSec={vn.durationSec}
                    onDelete={() => {
                      deleteBlobFromDb(vn.blobKey).catch(() => {});
                      deleteWallVoiceNote(wall.id, vn.id);
                    }}
                  />
                ))}
              </div>
            )}
          </section>
        ))}
      </div>

      {annotating && (
        <PhotoAnnotatorModal
          photo={annotating.photo}
          onSave={(anns) => setPhotoAnnotations(annotating.wallId, annotating.photo.id, anns)}
          onClose={() => setAnnotating(null)}
        />
      )}
    </div>
  );
};
