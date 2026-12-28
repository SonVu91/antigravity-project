import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Circle, Group, Layer, Line, Rect, Stage, Text, Arc } from 'react-konva';
import type Konva from 'konva';
import {
  Box,
  Compass,
  DoorOpen,
  Maximize2,
  MousePointer2,
  Pencil,
  Ruler,
  SlidersHorizontal,
  Square,
  TriangleRight,
  Zap,
} from 'lucide-react';
import { useActiveRoom, useSurveyStore, type PlanTool } from '../../store/useSurveyStore';
import {
  computeOuterWallQuad,
  computeRoomCentroid,
  distanceMm,
  freehandToPolygon,
  getBoundingBox,
  getWallLengthMm,
  getWallOutwardNormal,
  getWallUnitVector,
  getWallVertices,
  type Point2D,
} from '../../core/geometry';
import { validateRoom } from '../../core/validator';
import { evaluateDiagonal } from '../../core/solver';
import {
  DOOR_SUBTYPE_LABELS,
  MEP_LABELS,
  WINDOW_SUBTYPE_LABELS,
  type DoorSubType,
  type MepCategory,
  type WindowSubType,
} from '../../core/schema';
import { InspectorPanel } from './InspectorPanel';

const TOOLS: { id: PlanTool; label: string; icon: React.ReactNode; archOnly?: boolean }[] = [
  { id: 'select', label: 'Chọn', icon: <MousePointer2 className="h-4 w-4" /> },
  { id: 'freehand', label: 'Vẽ phác', icon: <Pencil className="h-4 w-4" />, archOnly: true },
  { id: 'door', label: 'Cửa đi', icon: <DoorOpen className="h-4 w-4" />, archOnly: true },
  { id: 'window', label: 'Cửa sổ', icon: <Square className="h-4 w-4" />, archOnly: true },
  { id: 'column', label: 'Cột/KT', icon: <Box className="h-4 w-4" />, archOnly: true },
  { id: 'cos', label: 'Cos', icon: <Compass className="h-4 w-4" />, archOnly: true },
  { id: 'beam', label: 'Dầm', icon: <SlidersHorizontal className="h-4 w-4" />, archOnly: true },
  { id: 'curtain', label: 'Rèm', icon: <Maximize2 className="h-4 w-4" />, archOnly: true },
  { id: 'diagonal', label: 'Chéo', icon: <TriangleRight className="h-4 w-4" />, archOnly: true },
];

export const PlanCanvas: React.FC = () => {
  const room = useActiveRoom();
  const activeLayer = useSurveyStore((s) => s.activeLayer);
  const activeTool = useSurveyStore((s) => s.activeTool);
  const activeMepCategory = useSurveyStore((s) => s.activeMepCategory);
  const activeDoorSubType = useSurveyStore((s) => s.activeDoorSubType);
  const activeWindowSubType = useSurveyStore((s) => s.activeWindowSubType);
  const freeAngleMode = useSurveyStore((s) => s.freeAngleMode);
  const palmRejection = useSurveyStore((s) => s.palmRejection);
  const theme = useSurveyStore((s) => s.theme);
  const selected = useSurveyStore((s) => s.selected);
  const lastSolverWarning = useSurveyStore((s) => s.lastSolverWarning);

  const setActiveTool = useSurveyStore((s) => s.setActiveTool);
  const setActiveMepCategory = useSurveyStore((s) => s.setActiveMepCategory);
  const setActiveDoorSubType = useSurveyStore((s) => s.setActiveDoorSubType);
  const setActiveWindowSubType = useSurveyStore((s) => s.setActiveWindowSubType);
  const toggleFreeAngleMode = useSurveyStore((s) => s.toggleFreeAngleMode);
  const setSelected = useSurveyStore((s) => s.setSelected);
  const openKeypad = useSurveyStore((s) => s.openKeypad);
  const clearSolverWarning = useSurveyStore((s) => s.clearSolverWarning);
  const applyRoomTemplate = useSurveyStore((s) => s.applyRoomTemplate);
  const replaceRoomPolygon = useSurveyStore((s) => s.replaceRoomPolygon);
  const addOpening = useSurveyStore((s) => s.addOpening);
  const addColumn = useSurveyStore((s) => s.addColumn);
  const updateColumn = useSurveyStore((s) => s.updateColumn);
  const addBeam = useSurveyStore((s) => s.addBeam);
  const addCurtainBox = useSurveyStore((s) => s.addCurtainBox);
  const addFloorLevel = useSurveyStore((s) => s.addFloorLevel);
  const addDiagonal = useSurveyStore((s) => s.addDiagonal);
  const addMepPoint = useSurveyStore((s) => s.addMepPoint);

  const containerRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<Konva.Stage>(null);

  const [size, setSize] = useState({ width: 0, height: 0 });
  const [scale, setScale] = useState(0.11); // px per mm
  const [stagePos, setStagePos] = useState({ x: 140, y: 120 });

  // Freehand stroke state
  const [freehandPts, setFreehandPts] = useState<Point2D[]>([]);
  const isDrawingRef = useRef(false);

  // S-Pen hover preview & side-button pan
  const [penHoverMm, setPenHoverMm] = useState<Point2D | null>(null);
  const isPanningRef = useRef(false);
  const lastPanPosRef = useRef<Point2D | null>(null);
  const lastPinchDistRef = useRef<number | null>(null);

  // Diagonal 2-vertex picking
  const [diagFirstVertexId, setDiagFirstVertexId] = useState<string | null>(null);

  // Observe container size (handles Samsung Multi-Window, rotation, & viewport resize)
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      const w = Math.floor(rect.width);
      const h = Math.floor(rect.height);
      if (w > 0 && h > 0) {
        setSize((prev) => (prev.width === w && prev.height === h ? prev : { width: w, height: h }));
      }
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    window.addEventListener('resize', measure);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, []);

  const fitToView = useCallback(() => {
    if (!room || room.vertices.length === 0 || size.width === 0 || size.height === 0) return;
    const box = getBoundingBox(room.vertices);
    const padMm = 1400;
    const totalW = Math.max(1000, box.width + padMm * 2);
    const totalH = Math.max(1000, box.height + padMm * 2);
    const s = Math.min(size.width / totalW, size.height / totalH);
    const clampedScale = Math.max(0.03, Math.min(0.4, s));
    const centerX = (box.minX + box.maxX) / 2;
    const centerY = (box.minY + box.maxY) / 2;
    setScale(clampedScale);
    setStagePos({
      x: size.width / 2 - centerX * clampedScale,
      y: size.height / 2 - centerY * clampedScale,
    });
  }, [room, size.width, size.height]);

  // Fit on initial mount, room change, or viewport resize (rotation / Multi-Window)
  useEffect(() => {
    fitToView();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room?.roomId, size.width, size.height]);

  const issues = useMemo(() => (room ? validateRoom(room) : []), [room]);
  const errorWallIds = useMemo(
    () => new Set(issues.filter((i) => i.targetWallId).map((i) => i.targetWallId!)),
    [issues]
  );

  const screenToWorldMm = useCallback(
    (clientX: number, clientY: number): Point2D => {
      const rect = containerRef.current?.getBoundingClientRect();
      const sx = clientX - (rect?.left ?? 0);
      const sy = clientY - (rect?.top ?? 0);
      return {
        x: Math.round((sx - stagePos.x) / scale),
        y: Math.round((sy - stagePos.y) / scale),
      };
    },
    [stagePos, scale]
  );

  // Project a point onto a wall segment to get offsetFromStart in mm
  const projectOntoWall = (wallIdx: number, worldPt: Point2D): number => {
    if (!room) return 0;
    const w = room.walls[wallIdx];
    const ends = getWallVertices(room, w);
    if (!ends) return 0;
    const u = getWallUnitVector(ends.start, ends.end);
    const len = getWallLengthMm(room, w);
    const t = (worldPt.x - ends.start.x) * u.x + (worldPt.y - ends.start.y) * u.y;
    return Math.max(0, Math.min(len, Math.round(t)));
  };

  // Handle clicking/tapping on a specific wall
  const handleWallTap = (wallId: string, wallIdx: number, evt: Konva.KonvaEventObject<MouseEvent | TouchEvent | Event>) => {
    if (!room) return;
    evt.cancelBubble = true;
    const wall = room.walls[wallIdx];
    const stage = stageRef.current;
    const ptr = stage?.getPointerPosition();
    const worldPt: Point2D = ptr
      ? { x: Math.round((ptr.x - stagePos.x) / scale), y: Math.round((ptr.y - stagePos.y) / scale) }
      : { x: 0, y: 0 };
    const wallLen = getWallLengthMm(room, wall);
    const offset = projectOntoWall(wallIdx, worldPt);

    if (activeLayer === 'mep' || activeTool === 'mep') {
      const meta = MEP_LABELS[activeMepCategory];
      const id = addMepPoint(wallId, {
        category: activeMepCategory,
        offsetFromStart: offset,
        elevationZ: meta.defaultZ,
        note: meta.name,
      });
      setSelected({ kind: 'mep', id, wallId });
      return;
    }

    if (activeTool === 'door') {
      const width = activeDoorSubType === 'double_swing' ? 1400 : 900;
      const id = addOpening(wallId, {
        type: 'door',
        subType: activeDoorSubType,
        offsetFromStart: Math.max(0, Math.round(offset - width / 2)),
        width,
        sillHeight: 0,
        height: 2200,
        swingDirection: activeDoorSubType === 'single_swing' ? 'inward_right' : 'none',
        hasLeaf: activeDoorSubType !== 'opening_no_leaf',
      });
      setSelected({ kind: 'opening', id, wallId });
      return;
    }

    if (activeTool === 'window') {
      const width = 1400;
      const id = addOpening(wallId, {
        type: 'window',
        subType: activeWindowSubType,
        offsetFromStart: Math.max(0, Math.round(offset - width / 2)),
        width,
        sillHeight: 900,
        height: 1400,
        swingDirection: 'none',
        hasLeaf: activeWindowSubType !== 'fixed_glass',
      });
      setSelected({ kind: 'opening', id, wallId });
      return;
    }

    if (activeTool === 'beam') {
      addBeam(wallId, {
        offsetFromStart: 0,
        length: wallLen,
        dropHeight: 350,
        depth: 220,
      });
      setSelected({ kind: 'wall', id: wallId });
      return;
    }

    if (activeTool === 'curtain') {
      addCurtainBox(wallId, {
        offsetFromStart: 0,
        length: wallLen,
        width: 180,
        depth: 180,
      });
      setSelected({ kind: 'wall', id: wallId });
      return;
    }

    // Default: select wall and open 1-hand Keypad for fast length entry
    setSelected({ kind: 'wall', id: wallId });
    openKeypad({
      kind: 'wall_length',
      wallId: wall.id,
      label: `Chiều dài Tường ${wall.label} (mm)`,
      initialValue: wall.measuredTotal ?? wallLen,
      allowLock: true,
      locked: wall.locked,
    });
  };

  // W3C Pointer Events on canvas wrapper for Palm Rejection, S-Pen Hover, S-Pen Side Button & Freehand
  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    // Ignore touch when Palm Rejection is enabled (except 2-finger pinch handled via touch events)
    if (palmRejection && e.pointerType === 'touch') {
      return;
    }

    // S-Pen side button (buttons === 32 or button === 5) or middle mouse -> Pan
    if (e.buttons === 32 || e.button === 5 || e.button === 1) {
      isPanningRef.current = true;
      lastPanPosRef.current = { x: e.clientX, y: e.clientY };
      return;
    }

    if (activeTool === 'freehand') {
      const pt = screenToWorldMm(e.clientX, e.clientY);
      isDrawingRef.current = true;
      setFreehandPts([pt]);
      return;
    }

    if (activeTool === 'column' && room) {
      const pt = screenToWorldMm(e.clientX, e.clientY);
      const colW = 220;
      const colD = 400;
      // Snap to nearest corner if within 450mm
      let snappedX = pt.x - colW / 2;
      let snappedY = pt.y - colD / 2;
      for (const v of room.vertices) {
        if (Math.hypot(pt.x - v.x, pt.y - v.y) < 450) {
          const box = getBoundingBox(room.vertices);
          snappedX = v.x >= (box.minX + box.maxX) / 2 ? v.x - colW : v.x;
          snappedY = v.y >= (box.minY + box.maxY) / 2 ? v.y - colD : v.y;
          break;
        }
      }
      const id = addColumn({
        kind: 'column',
        x: Math.round(snappedX),
        y: Math.round(snappedY),
        width: colW,
        depth: colD,
        rotationDeg: 0,
        label: `Cột ${room.columns.length + 1}`,
      });
      setSelected({ kind: 'column', id });
      return;
    }

    if (activeTool === 'cos' && room) {
      const pt = screenToWorldMm(e.clientX, e.clientY);
      const id = addFloorLevel({
        x: pt.x,
        y: pt.y,
        value: 0,
        label: 'Cos ±0.000',
      });
      setSelected({ kind: 'cos', id });
      return;
    }
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === 'pen') {
      setPenHoverMm(screenToWorldMm(e.clientX, e.clientY));
    } else if (penHoverMm) {
      setPenHoverMm(null);
    }

    if (isPanningRef.current && lastPanPosRef.current) {
      const dx = e.clientX - lastPanPosRef.current.x;
      const dy = e.clientY - lastPanPosRef.current.y;
      setStagePos((p) => ({ x: p.x + dx, y: p.y + dy }));
      lastPanPosRef.current = { x: e.clientX, y: e.clientY };
      return;
    }

    if (isDrawingRef.current && activeTool === 'freehand') {
      if (palmRejection && e.pointerType === 'touch') return;
      const pt = screenToWorldMm(e.clientX, e.clientY);
      setFreehandPts((prev) => {
        const last = prev[prev.length - 1];
        if (!last || Math.hypot(pt.x - last.x, pt.y - last.y) > 40) {
          return [...prev, pt];
        }
        return prev;
      });
    }
  };

  const handlePointerUp = () => {
    if (isPanningRef.current) {
      isPanningRef.current = false;
      lastPanPosRef.current = null;
      return;
    }
    if (isDrawingRef.current && activeTool === 'freehand') {
      isDrawingRef.current = false;
      if (freehandPts.length >= 4) {
        const poly = freehandToPolygon(freehandPts, { freeAngleMode, snapAngleDeg: 15, roundGridMm: 50 });
        if (poly.length >= 3) {
          replaceRoomPolygon(poly);
          setActiveTool('select');
          setTimeout(fitToView, 50);
        }
      }
      setFreehandPts([]);
    }
  };

  // Multi-touch Pinch-Zoom & 2-Finger Pan
  const handleTouchMove = (e: React.TouchEvent<HTMLDivElement>) => {
    if (e.touches.length === 2) {
      e.preventDefault();
      const t1 = e.touches[0];
      const t2 = e.touches[1];
      const dist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
      const mid = { x: (t1.clientX + t2.clientX) / 2, y: (t1.clientY + t2.clientY) / 2 };

      if (lastPinchDistRef.current !== null && lastPanPosRef.current !== null) {
        const factor = dist / lastPinchDistRef.current;
        const rect = containerRef.current?.getBoundingClientRect();
        const midX = mid.x - (rect?.left ?? 0);
        const midY = mid.y - (rect?.top ?? 0);
        const newScale = Math.max(0.025, Math.min(0.6, scale * factor));
        const dx = mid.x - lastPanPosRef.current.x;
        const dy = mid.y - lastPanPosRef.current.y;
        setStagePos((p) => ({
          x: midX - ((midX - p.x) / scale) * newScale + dx,
          y: midY - ((midY - p.y) / scale) * newScale + dy,
        }));
        setScale(newScale);
      }
      lastPinchDistRef.current = dist;
      lastPanPosRef.current = mid;
    }
  };

  const handleTouchEnd = () => {
    lastPinchDistRef.current = null;
    lastPanPosRef.current = null;
  };

  const handleWheel = (e: Konva.KonvaEventObject<WheelEvent>) => {
    e.evt.preventDefault();
    const stage = stageRef.current;
    if (!stage) return;
    const pointer = stage.getPointerPosition();
    if (!pointer) return;
    const scaleBy = 1.1;
    const newScale = Math.max(
      0.025,
      Math.min(0.6, e.evt.deltaY < 0 ? scale * scaleBy : scale / scaleBy)
    );
    setStagePos({
      x: pointer.x - ((pointer.x - stagePos.x) / scale) * newScale,
      y: pointer.y - ((pointer.y - stagePos.y) / scale) * newScale,
    });
    setScale(newScale);
  };

  const isSunlight = theme === 'sunlight';
  const archOpacity = activeLayer === 'mep' ? 0.3 : 1;
  const wallFill = isSunlight ? '#1e293b' : '#475569';
  const wallStroke = isSunlight ? '#000000' : '#e2e8f0';
  const dimText = isSunlight ? '#000000' : '#cbd5e1';
  const centroid = useMemo(() => (room ? computeRoomCentroid(room.vertices) : { x: 0, y: 0 }), [room]);

  if (!room) return null;

  return (
    <div className="flex h-full w-full flex-col overflow-hidden lg:flex-row">
      {/* Main Canvas Area */}
      <div className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Tool Strip */}
        <div
          className="no-scrollbar flex shrink-0 items-center gap-1.5 overflow-x-auto border-b px-2 py-1.5"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          {activeLayer === 'architecture' ? (
            <>
              {TOOLS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => {
                    setActiveTool(t.id);
                    setDiagFirstVertexId(null);
                  }}
                  data-testid={`tool-${t.id}`}
                  className={`touch-btn flex shrink-0 items-center gap-1.5 rounded-xl border px-3 text-xs font-semibold transition ${
                    activeTool === t.id
                      ? 'border-sky-400 bg-sky-600 text-white shadow'
                      : ''
                  }`}
                  style={
                    activeTool === t.id
                      ? undefined
                      : { backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }
                  }
                >
                  {t.icon}
                  <span>{t.label}</span>
                </button>
              ))}

              {/* Sub-options for Freehand / Door / Window */}
              {activeTool === 'freehand' && (
                <button
                  type="button"
                  onClick={toggleFreeAngleMode}
                  className={`touch-btn ml-1 shrink-0 rounded-xl border px-3 text-xs font-bold ${
                    freeAngleMode ? 'border-amber-400 bg-amber-600 text-white' : 'border-emerald-500/60 text-emerald-400'
                  }`}
                >
                  {freeAngleMode ? 'Góc tự do' : 'Tự nắn 90°'}
                </button>
              )}

              {activeTool === 'door' && (
                <select
                  value={activeDoorSubType}
                  onChange={(e) => setActiveDoorSubType(e.target.value as DoorSubType)}
                  className="h-[44px] shrink-0 rounded-xl border px-2 text-xs font-semibold"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  {Object.entries(DOOR_SUBTYPE_LABELS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              )}

              {activeTool === 'window' && (
                <select
                  value={activeWindowSubType}
                  onChange={(e) => setActiveWindowSubType(e.target.value as WindowSubType)}
                  className="h-[44px] shrink-0 rounded-xl border px-2 text-xs font-semibold"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  {Object.entries(WINDOW_SUBTYPE_LABELS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              )}
            </>
          ) : (
            /* MEP Category Palette */
            <div className="flex items-center gap-1.5">
              <span className="flex items-center gap-1 px-1 text-xs font-bold text-amber-400">
                <Zap className="h-4 w-4" /> Chạm tường đặt MEP:
              </span>
              {(Object.keys(MEP_LABELS) as MepCategory[]).map((cat) => {
                const m = MEP_LABELS[cat];
                return (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setActiveMepCategory(cat)}
                    className={`touch-btn flex shrink-0 items-center gap-1 rounded-xl border px-2.5 text-xs font-bold ${
                      activeMepCategory === cat ? 'ring-2 ring-white' : 'opacity-80'
                    }`}
                    style={{
                      backgroundColor: activeMepCategory === cat ? m.color : 'var(--bg-app)',
                      borderColor: m.color,
                      color: activeMepCategory === cat ? '#fff' : undefined,
                    }}
                  >
                    <span>{m.short}</span>
                    <span className="hidden sm:inline">{m.name}</span>
                  </button>
                );
              })}
            </div>
          )}

          <div className="ml-auto flex shrink-0 items-center gap-1 pl-2">
            <button
              type="button"
              onClick={fitToView}
              title="Căn giữa bản vẽ"
              className="touch-btn flex items-center gap-1 rounded-xl border px-2.5 text-xs font-semibold"
              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
            >
              <Ruler className="h-4 w-4" />
              <span className="hidden sm:inline">Vừa khung</span>
            </button>
          </div>
        </div>

        {/* Solver Warning Toast */}
        {lastSolverWarning && (
          <div className="absolute left-3 right-3 top-14 z-30 flex items-center justify-between rounded-xl border border-amber-500 bg-amber-950/90 px-3 py-2 text-xs text-amber-200 shadow-lg">
            <span>{lastSolverWarning}</span>
            <button type="button" onClick={clearSolverWarning} className="ml-2 font-bold underline">
              OK
            </button>
          </div>
        )}

        {/* Contextual Hint Bar */}
        {activeTool !== 'select' && (
          <div className="pointer-events-none absolute bottom-3 left-1/2 z-20 -translate-x-1/2 rounded-full bg-sky-600/95 px-4 py-1.5 text-xs font-semibold text-white shadow-lg">
            {activeTool === 'freehand' && 'Vẽ 1 nét bao quanh phòng — thả tay sẽ tự nắn vuông 90°'}
            {activeTool === 'door' && 'Chạm trực tiếp vào bức tường để đặt Cửa đi'}
            {activeTool === 'window' && 'Chạm trực tiếp vào bức tường để đặt Cửa sổ (C1/C2)'}
            {activeTool === 'column' && 'Chạm góc tường hoặc trong phòng để đặt Cột / Hộp KT'}
            {activeTool === 'cos' && 'Chạm vị trí sàn để đặt mốc Cos cao độ'}
            {activeTool === 'beam' && 'Chạm vào bức tường để gắn Dầm trần'}
            {activeTool === 'curtain' && 'Chạm vào bức tường để gắn Hộp rèm'}
            {activeTool === 'diagonal' &&
              (diagFirstVertexId
                ? 'Chọn đỉnh góc thứ 2 để đo đường chéo'
                : 'Chọn đỉnh góc thứ 1 để bắt đầu đo đường chéo')}
            {activeTool === 'mep' && `Chạm vào bức tường để đặt ${MEP_LABELS[activeMepCategory].name}`}
          </div>
        )}

        {/* Quick Templates Overlay when room has no walls */}
        {room.vertices.length < 3 && (
          <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 p-4">
            <div className="text-sm font-bold">Phòng trống — Chọn mẫu nhanh hoặc dùng công cụ "Vẽ phác"</div>
            <div className="flex flex-wrap justify-center gap-2">
              {([
                ['rect', 'Mẫu Chữ nhật (3.6 × 4.2m)'],
                ['L', 'Mẫu Chữ L'],
                ['U', 'Mẫu Chữ U'],
              ] as const).map(([tpl, label]) => (
                <button
                  key={tpl}
                  type="button"
                  onClick={() => {
                    applyRoomTemplate(tpl);
                    setTimeout(fitToView, 50);
                  }}
                  className="touch-btn rounded-xl bg-sky-600 px-4 text-xs font-bold text-white shadow"
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Konva Stage Container */}
        <div
          ref={containerRef}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onTouchMove={handleTouchMove}
          onTouchEnd={handleTouchEnd}
          className="relative min-h-0 min-w-0 flex-1 overflow-hidden touch-none"
          style={{ backgroundColor: 'var(--canvas-bg)' }}
        >
          {size.width > 0 && size.height > 0 && (
            <div className="absolute inset-0">
              <Stage
            ref={stageRef}
            width={size.width}
            height={size.height}
            scaleX={scale}
            scaleY={scale}
            x={stagePos.x}
            y={stagePos.y}
            draggable={activeTool === 'select' && !palmRejection}
            onDragEnd={(e) => {
              if (e.target === stageRef.current) {
                setStagePos({ x: e.target.x(), y: e.target.y() });
              }
            }}
            onWheel={handleWheel}
          >
            {/* Grid & Room Floor Layer */}
            <Layer>
              {/* Room Interior Floor Polygon */}
              {room.vertices.length >= 3 && (
                <Line
                  points={room.vertices.flatMap((v) => [v.x, v.y])}
                  closed
                  fill={isSunlight ? '#f8fafc' : '#111827'}
                  opacity={archOpacity}
                />
              )}

              {/* Architecture: Walls, Openings, Beams, Curtain Boxes, Dims */}
              <Group opacity={archOpacity}>
                {room.walls.map((wall, idx) => {
                  const ends = getWallVertices(room, wall);
                  if (!ends) return null;
                  const quad = computeOuterWallQuad(room, idx);
                  const geomLen = getWallLengthMm(room, wall);
                  const outN = getWallOutwardNormal(ends.start, ends.end);
                  const u = getWallUnitVector(ends.start, ends.end);
                  const isSel = selected?.kind === 'wall' && selected.id === wall.id;
                  const hasErr = errorWallIds.has(wall.id);
                  const diff = (wall.measuredTotal ?? geomLen) - geomLen;

                  // Dimension line offset outside wall
                  const dimOff = wall.thickness + 380;
                  const dStart = { x: ends.start.x + outN.x * dimOff, y: ends.start.y + outN.y * dimOff };
                  const dEnd = { x: ends.end.x + outN.x * dimOff, y: ends.end.y + outN.y * dimOff };
                  const dMid = { x: (dStart.x + dEnd.x) / 2, y: (dStart.y + dEnd.y) / 2 };

                  // Wall Label inside room near midpoint
                  const labelPos = {
                    x: (ends.start.x + ends.end.x) / 2 - outN.x * 240,
                    y: (ends.start.y + ends.end.y) / 2 - outN.y * 240,
                  };

                  return (
                    <Group key={wall.id}>
                      {/* Thick Outer Wall Polygon */}
                      <Line
                        points={quad.flatMap((p) => [p.x, p.y])}
                        closed
                        fill={hasErr ? '#ef4444' : isSel ? '#0284c7' : wallFill}
                        stroke={isSel ? '#38bdf8' : wallStroke}
                        strokeWidth={Math.max(12, 2 / scale)}
                        onClick={(e) => handleWallTap(wall.id, idx, e)}
                        onTap={(e) => handleWallTap(wall.id, idx, e)}
                      />

                      {/* Beams (Dashed purple line inside room) */}
                      {wall.beams.map((b) => {
                        const bx1 = ends.start.x + u.x * b.offsetFromStart;
                        const by1 = ends.start.y + u.y * b.offsetFromStart;
                        const bx2 = bx1 + u.x * b.length;
                        const by2 = by1 + u.y * b.length;
                        const inN = { x: -outN.x * b.depth, y: -outN.y * b.depth };
                        return (
                          <Line
                            key={b.id}
                            points={[bx1, by1, bx2, by2, bx2 + inN.x, by2 + inN.y, bx1 + inN.x, by1 + inN.y]}
                            closed
                            stroke="#a855f7"
                            strokeWidth={Math.max(14, 1.8 / scale)}
                            dash={[80, 50]}
                            fill="rgba(168,85,247,0.12)"
                          />
                        );
                      })}

                      {/* Curtain Boxes (Cyan dashed strip inside room) */}
                      {wall.curtainBoxes.map((cb) => {
                        const cx1 = ends.start.x + u.x * cb.offsetFromStart;
                        const cy1 = ends.start.y + u.y * cb.offsetFromStart;
                        const cx2 = cx1 + u.x * cb.length;
                        const cy2 = cy1 + u.y * cb.length;
                        const inN = { x: -outN.x * cb.width, y: -outN.y * cb.width };
                        return (
                          <Line
                            key={cb.id}
                            points={[cx1, cy1, cx2, cy2, cx2 + inN.x, cy2 + inN.y, cx1 + inN.x, cy1 + inN.y]}
                            closed
                            stroke="#06b6d4"
                            strokeWidth={Math.max(12, 1.5 / scale)}
                            dash={[45, 35]}
                            fill="rgba(6,182,212,0.15)"
                          />
                        );
                      })}

                      {/* Openings (Doors & Windows) */}
                      {wall.openings.map((op) => {
                        const ox1 = ends.start.x + u.x * op.offsetFromStart;
                        const oy1 = ends.start.y + u.y * op.offsetFromStart;
                        const ox2 = ox1 + u.x * op.width;
                        const oy2 = oy1 + u.y * op.width;
                        const outX = outN.x * wall.thickness;
                        const outY = outN.y * wall.thickness;
                        const opSelected = selected?.kind === 'opening' && selected.id === op.id;
                        const angleDeg = (Math.atan2(u.y, u.x) * 180) / Math.PI;
                        const midX = (ox1 + ox2) / 2 - outN.x * 460;
                        const midY = (oy1 + oy2) / 2 - outN.y * 460;

                        return (
                          <Group
                            key={op.id}
                            onClick={(e) => {
                              e.cancelBubble = true;
                              setSelected({ kind: 'opening', id: op.id, wallId: wall.id });
                            }}
                            onTap={(e) => {
                              e.cancelBubble = true;
                              setSelected({ kind: 'opening', id: op.id, wallId: wall.id });
                            }}
                          >
                            {/* Opening cutout */}
                            <Line
                              points={[ox1, oy1, ox2, oy2, ox2 + outX, oy2 + outY, ox1 + outX, oy1 + outY]}
                              closed
                              fill={isSunlight ? '#ffffff' : '#0b1120'}
                              stroke={
                                opSelected
                                  ? '#f59e0b'
                                  : op.type === 'door'
                                    ? '#3b82f6'
                                    : '#06b6d4'
                              }
                              strokeWidth={Math.max(14, 2 / scale)}
                            />
                            {/* Door swing arc */}
                            {op.type === 'door' && op.subType === 'single_swing' && (
                              <Arc
                                x={ox1}
                                y={oy1}
                                innerRadius={0}
                                outerRadius={op.width}
                                angle={90}
                                rotation={angleDeg}
                                stroke="#3b82f6"
                                strokeWidth={Math.max(10, 1.2 / scale)}
                                dash={[40, 30]}
                              />
                            )}
                            {/* Window center glass line */}
                            {op.type === 'window' && (
                              <Line
                                points={[
                                  ox1 + outX * 0.5,
                                  oy1 + outY * 0.5,
                                  ox2 + outX * 0.5,
                                  oy2 + outY * 0.5,
                                ]}
                                stroke="#06b6d4"
                                strokeWidth={Math.max(16, 2.2 / scale)}
                              />
                            )}
                            {/* Vietnam convention label (C: 2200 or C1/C2) */}
                            <Text
                              x={midX - 380}
                              y={midY - 70}
                              width={760}
                              align="center"
                              text={
                                op.type === 'door'
                                  ? `${op.width} • C:${op.height}`
                                  : `${op.width} • C1:${op.sillHeight} C2:${op.height}`
                              }
                              fontSize={Math.max(95, 11 / scale)}
                              fontStyle="bold"
                              fill={op.type === 'door' ? '#60a5fa' : '#22d3ee'}
                            />
                          </Group>
                        );
                      })}

                      {/* Outer Total Dimension Line */}
                      <Line
                        points={[dStart.x, dStart.y, dEnd.x, dEnd.y]}
                        stroke={Math.abs(diff) > 5 ? '#ef4444' : dimText}
                        strokeWidth={Math.max(8, 1.2 / scale)}
                      />
                      {/* Extension ticks */}
                      <Line
                        points={[ends.start.x + outN.x * wall.thickness, ends.start.y + outN.y * wall.thickness, dStart.x, dStart.y]}
                        stroke={dimText}
                        strokeWidth={Math.max(6, 0.8 / scale)}
                        opacity={0.5}
                      />
                      <Line
                        points={[ends.end.x + outN.x * wall.thickness, ends.end.y + outN.y * wall.thickness, dEnd.x, dEnd.y]}
                        stroke={dimText}
                        strokeWidth={Math.max(6, 0.8 / scale)}
                        opacity={0.5}
                      />
                      <Text
                        x={dMid.x - 500}
                        y={dMid.y - 80}
                        width={1000}
                        align="center"
                        text={
                          Math.abs(diff) > 5
                            ? `${diff > 0 ? '+' : ''}${diff} / ${geomLen} (${wall.measuredTotal})`
                            : `${geomLen}${wall.locked ? ' 🔒' : ''}`
                        }
                        fontSize={Math.max(120, 13 / scale)}
                        fontStyle="bold"
                        fill={Math.abs(diff) > 5 ? '#ef4444' : dimText}
                        onClick={(e) => handleWallTap(wall.id, idx, e)}
                        onTap={(e) => handleWallTap(wall.id, idx, e)}
                      />

                      {/* Wall Label Badge (A, B, C...) */}
                      <Circle
                        x={labelPos.x}
                        y={labelPos.y}
                        radius={Math.max(110, 12 / scale)}
                        fill={isSel ? '#0284c7' : isSunlight ? '#000000' : '#334155'}
                        stroke={wallStroke}
                        strokeWidth={Math.max(8, 1 / scale)}
                      />
                      <Text
                        x={labelPos.x - 100}
                        y={labelPos.y - Math.max(65, 7 / scale)}
                        width={200}
                        align="center"
                        text={wall.label}
                        fontSize={Math.max(115, 12 / scale)}
                        fontStyle="bold"
                        fill="#ffffff"
                      />
                    </Group>
                  );
                })}

                {/* Columns / Utility Shafts */}
                {room.columns.map((col) => {
                  const isColSel = selected?.kind === 'column' && selected.id === col.id;
                  return (
                    <Group
                      key={col.id}
                      x={col.x}
                      y={col.y}
                      draggable={activeTool === 'select'}
                      onDragEnd={(e) => {
                        updateColumn(col.id, {
                          x: Math.round(e.target.x()),
                          y: Math.round(e.target.y()),
                        });
                      }}
                      onClick={(e) => {
                        e.cancelBubble = true;
                        setSelected({ kind: 'column', id: col.id });
                      }}
                      onTap={(e) => {
                        e.cancelBubble = true;
                        setSelected({ kind: 'column', id: col.id });
                      }}
                    >
                      <Rect
                        width={col.width}
                        height={col.depth}
                        fill={col.kind === 'shaft' ? '#64748b' : '#334155'}
                        stroke={isColSel ? '#f59e0b' : wallStroke}
                        strokeWidth={Math.max(14, 2 / scale)}
                      />
                      <Line
                        points={[0, 0, col.width, col.depth]}
                        stroke={wallStroke}
                        strokeWidth={Math.max(8, 1 / scale)}
                        opacity={0.5}
                      />
                      <Line
                        points={[col.width, 0, 0, col.depth]}
                        stroke={wallStroke}
                        strokeWidth={Math.max(8, 1 / scale)}
                        opacity={0.5}
                      />
                      <Text
                        x={0}
                        y={col.depth + 40}
                        text={`${col.label} (${col.width}×${col.depth})`}
                        fontSize={Math.max(95, 10 / scale)}
                        fontStyle="bold"
                        fill={dimText}
                      />
                    </Group>
                  );
                })}

                {/* Floor Levels (Cos) */}
                {room.floorLevels.map((fl) => (
                  <Group
                    key={fl.id}
                    x={fl.x}
                    y={fl.y}
                    onClick={(e) => {
                      e.cancelBubble = true;
                      setSelected({ kind: 'cos', id: fl.id });
                    }}
                    onTap={(e) => {
                      e.cancelBubble = true;
                      setSelected({ kind: 'cos', id: fl.id });
                    }}
                  >
                    <Circle
                      radius={Math.max(80, 9 / scale)}
                      stroke="#10b981"
                      strokeWidth={Math.max(10, 1.5 / scale)}
                    />
                    <Text
                      x={110}
                      y={-60}
                      text={fl.label}
                      fontSize={Math.max(105, 11 / scale)}
                      fontStyle="bold"
                      fill="#10b981"
                    />
                  </Group>
                ))}

                {/* Diagonals */}
                {room.diagonals.map((d) => {
                  const v1 = room.vertices.find((v) => v.id === d.vStart);
                  const v2 = room.vertices.find((v) => v.id === d.vEnd);
                  if (!v1 || !v2) return null;
                  const ev = evaluateDiagonal(room, d);
                  return (
                    <Group key={d.id}>
                      <Line
                        points={[v1.x, v1.y, v2.x, v2.y]}
                        stroke={ev.isOutOfSquare && !d.applied ? '#f59e0b' : '#10b981'}
                        strokeWidth={Math.max(12, 1.6 / scale)}
                        dash={[90, 60]}
                      />
                      <Text
                        x={(v1.x + v2.x) / 2 - 450}
                        y={(v1.y + v2.y) / 2 - 70}
                        width={900}
                        align="center"
                        text={`Chéo: ${d.measuredLength} (${ev.diffMm >= 0 ? '+' : ''}${ev.diffMm})`}
                        fontSize={Math.max(105, 11 / scale)}
                        fontStyle="bold"
                        fill={ev.isOutOfSquare && !d.applied ? '#f59e0b' : '#10b981'}
                      />
                    </Group>
                  );
                })}

                {/* Room Center Ceiling Height Label */}
                {room.vertices.length >= 3 && (
                  <Text
                    x={centroid.x - 600}
                    y={centroid.y - 90}
                    width={1200}
                    align="center"
                    text={room.ceilingHeight > 0 ? `Trần: ${room.ceilingHeight}` : 'Trần: ___'}
                    fontSize={Math.max(145, 16 / scale)}
                    fontStyle="bold"
                    fill={room.ceilingHeight > 0 ? (isSunlight ? '#000000' : '#f8fafc') : '#ef4444'}
                    onClick={() =>
                      openKeypad({
                        kind: 'ceiling_height',
                        label: 'Chiều cao trần (mm)',
                        initialValue: room.ceilingHeight,
                      })
                    }
                    onTap={() =>
                      openKeypad({
                        kind: 'ceiling_height',
                        label: 'Chiều cao trần (mm)',
                        initialValue: room.ceilingHeight,
                      })
                    }
                  />
                )}
              </Group>

              {/* Vertex Pickers for Diagonal Tool */}
              {activeTool === 'diagonal' &&
                room.vertices.map((v, i) => (
                  <Circle
                    key={v.id}
                    x={v.x}
                    y={v.y}
                    radius={Math.max(120, 14 / scale)}
                    fill={diagFirstVertexId === v.id ? '#f59e0b' : '#38bdf8'}
                    stroke="#ffffff"
                    strokeWidth={Math.max(14, 2 / scale)}
                    onClick={(e) => {
                      e.cancelBubble = true;
                      if (!diagFirstVertexId) {
                        setDiagFirstVertexId(v.id);
                      } else if (diagFirstVertexId !== v.id) {
                        const v1 = room.vertices.find((vx) => vx.id === diagFirstVertexId);
                        const initDist = v1 ? distanceMm(v1, v) : 5000;
                        const diagId = addDiagonal(diagFirstVertexId, v.id, initDist);
                        setDiagFirstVertexId(null);
                        setActiveTool('select');
                        openKeypad({
                          kind: 'diagonal_length',
                          itemId: diagId,
                          label: `Đo đường chéo góc #${i + 1} (mm)`,
                          initialValue: initDist,
                        });
                      }
                    }}
                    onTap={(e) => {
                      e.cancelBubble = true;
                      if (!diagFirstVertexId) {
                        setDiagFirstVertexId(v.id);
                      } else if (diagFirstVertexId !== v.id) {
                        const v1 = room.vertices.find((vx) => vx.id === diagFirstVertexId);
                        const initDist = v1 ? distanceMm(v1, v) : 5000;
                        const diagId = addDiagonal(diagFirstVertexId, v.id, initDist);
                        setDiagFirstVertexId(null);
                        setActiveTool('select');
                        openKeypad({
                          kind: 'diagonal_length',
                          itemId: diagId,
                          label: `Đo đường chéo góc #${i + 1} (mm)`,
                          initialValue: initDist,
                        });
                      }
                    }}
                  />
                ))}

              {/* MEP Layer (Always sharp, highlighted in MEP mode) */}
              {room.walls.map((wall) => {
                const ends = getWallVertices(room, wall);
                if (!ends) return null;
                const u = getWallUnitVector(ends.start, ends.end);
                const outN = getWallOutwardNormal(ends.start, ends.end);
                return wall.mepPoints.map((pt) => {
                  const meta = MEP_LABELS[pt.category];
                  const mx = ends.start.x + u.x * pt.offsetFromStart - outN.x * 90;
                  const my = ends.start.y + u.y * pt.offsetFromStart - outN.y * 90;
                  const isMepSel = selected?.kind === 'mep' && selected.id === pt.id;
                  return (
                    <Group
                      key={pt.id}
                      x={mx}
                      y={my}
                      onClick={(e) => {
                        e.cancelBubble = true;
                        setSelected({ kind: 'mep', id: pt.id, wallId: wall.id });
                      }}
                      onTap={(e) => {
                        e.cancelBubble = true;
                        setSelected({ kind: 'mep', id: pt.id, wallId: wall.id });
                      }}
                    >
                      <Circle
                        radius={Math.max(105, 11 / scale)}
                        fill={meta.color}
                        stroke={isMepSel ? '#ffffff' : '#0f172a'}
                        strokeWidth={Math.max(14, 2 / scale)}
                      />
                      <Text
                        x={-90}
                        y={-55}
                        width={180}
                        align="center"
                        text={meta.short}
                        fontSize={Math.max(90, 9 / scale)}
                        fontStyle="bold"
                        fill="#ffffff"
                      />
                      <Text
                        x={-220}
                        y={120}
                        width={440}
                        align="center"
                        text={`Z+${pt.elevationZ}`}
                        fontSize={Math.max(85, 9 / scale)}
                        fontStyle="bold"
                        fill={meta.color}
                      />
                    </Group>
                  );
                });
              })}

              {/* Freehand Stroke Preview */}
              {freehandPts.length > 1 && (
                <Line
                  points={freehandPts.flatMap((p) => [p.x, p.y])}
                  stroke="#38bdf8"
                  strokeWidth={Math.max(24, 3 / scale)}
                  lineCap="round"
                  lineJoin="round"
                />
              )}

              {/* S-Pen / Apple Pencil Hover Preview Reticle */}
              {penHoverMm && (
                <Group x={penHoverMm.x} y={penHoverMm.y}>
                  <Circle
                    radius={Math.max(70, 8 / scale)}
                    stroke="#38bdf8"
                    strokeWidth={Math.max(10, 1.2 / scale)}
                  />
                  <Text
                    x={100}
                    y={-80}
                    text={`${penHoverMm.x}, ${penHoverMm.y}`}
                    fontSize={Math.max(95, 10 / scale)}
                    fill="#38bdf8"
                  />
                </Group>
              )}
            </Layer>
          </Stage>
            </div>
          )}
        </div>
      </div>

      {/* Split-View Right Inspector Panel (Tablet Landscape / Desktop) */}
      <aside
        className="hidden w-72 shrink-0 overflow-y-auto border-l lg:block xl:w-80"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
      >
        <InspectorPanel />
      </aside>
    </div>
  );
};
