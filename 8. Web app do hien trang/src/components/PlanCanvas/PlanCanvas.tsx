import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Arc, Circle, Group, Layer, Line, Rect, Stage, Text } from 'react-konva';
import Konva from 'konva';

// Increase Konva drag threshold from 3px to 12px so Samsung S-Pen / Apple Pencil micro-jitter on glass
// never accidentally cancels taps/clicks on walls, doors, or dimension labels!
Konva.dragDistance = 12;
Konva.hitOnDragEnabled = true;
import {
  Box,
  Check,
  ChevronDown,
  ChevronUp,
  Compass,
  CornerUpLeft,
  DoorOpen,
  Maximize2,
  Minus,
  MousePointer2,
  Pencil,
  Plus,
  Ruler,
  SlidersHorizontal,
  Square,
  TriangleRight,
  X,
  Zap,
} from 'lucide-react';
import { useActiveRoom, useSurveyStore, type PlanTool } from '../../store/useSurveyStore';
import {
  computeArcSagittaFromThreePoints,
  computeColumnFourWayRays,
  computeOuterWallPolygon,
  computePointFourWayRays,
  computeRoomCentroid,
  computeSafeInnerRect90,
  computeVertexAnglesDeg,
  computeWallArcGeometry,
  distanceMm,
  finalizePolylineToPolygon,
  freehandToPolygonWithArcs,
  getBoundingBox,
  getColumnWorldRect,
  getPointOnWall,
  getRoomForDisplayMode,
  getRoomInnerContourPoints,
  getWallArcGeometry,
  getWallLengthMm,
  getWallOutwardNormal,
  getWallUnitVector,
  getWallVertices,
  isWallCurved,
  sampleWallArcPoints,
  signedAreaScreen,
  snapColumnToNearestWall,
  snapMepToNearestWall,
  snapPolylinePoint,
  type Point2D,
} from '../../core/geometry';
import { buildAlignedCadDimChains } from '../../core/cadDims';
import { resolveLabelCollisions, type LabelBoxInput } from '../../core/labelLayout';
import {
  formatDimValue,
  isCeilingMeasured,
  isColumnFieldMeasured,
  isMepFieldMeasured,
  isOpeningFieldMeasured,
  isWallArcMeasured,
} from '../../core/measurement';
import { validateRoom } from '../../core/validator';
import { evaluateDiagonal } from '../../core/solver';
import {
  DOOR_SUBTYPE_LABELS,
  getMepColor,
  MEP_LABELS,
  WINDOW_SUBTYPE_LABELS,
  type DoorSubType,
  type MepCategory,
  type WindowSubType,
} from '../../core/schema';
import { InspectorPanel } from './InspectorPanel';

const TOOLS: { id: PlanTool; label: string; icon: React.ReactNode }[] = [
  { id: 'select', label: 'Chọn', icon: <MousePointer2 className="h-4 w-4" /> },
  { id: 'freehand', label: 'Vẽ phác', icon: <Pencil className="h-4 w-4" /> },
  { id: 'door', label: 'Cửa đi', icon: <DoorOpen className="h-4 w-4" /> },
  { id: 'window', label: 'Cửa sổ', icon: <Square className="h-4 w-4" /> },
  { id: 'column', label: 'Cột/KT', icon: <Box className="h-4 w-4" /> },
  { id: 'cos', label: 'Cos', icon: <Compass className="h-4 w-4" /> },
  { id: 'beam', label: 'Dầm', icon: <SlidersHorizontal className="h-4 w-4" /> },
  { id: 'curtain', label: 'Rèm', icon: <Maximize2 className="h-4 w-4" /> },
  { id: 'diagonal', label: 'Chéo', icon: <TriangleRight className="h-4 w-4" /> },
];

export const PlanCanvas: React.FC = () => {
  const rawRoom = useActiveRoom();
  const geometryMode = useSurveyStore((s) => s.geometryMode);
  const setGeometryMode = useSurveyStore((s) => s.setGeometryMode);
  const room = useMemo(
    () => (rawRoom ? getRoomForDisplayMode(rawRoom, geometryMode) : undefined),
    [rawRoom, geometryMode]
  );
  const activeLayer = useSurveyStore((s) => s.activeLayer);
  const activeTool = useSurveyStore((s) => s.activeTool);
  const drawSubMode = useSurveyStore((s) => s.drawSubMode);
  const activeMepCategory = useSurveyStore((s) => s.activeMepCategory);
  const activeDoorSubType = useSurveyStore((s) => s.activeDoorSubType);
  const activeWindowSubType = useSurveyStore((s) => s.activeWindowSubType);
  const freeAngleMode = useSurveyStore((s) => s.freeAngleMode);
  const palmRejection = useSurveyStore((s) => s.palmRejection);
  const theme = useSurveyStore((s) => s.theme);
  const selected = useSurveyStore((s) => s.selected);
  const lastSolverWarning = useSurveyStore((s) => s.lastSolverWarning);

  const setActiveTool = useSurveyStore((s) => s.setActiveTool);
  const setDrawSubMode = useSurveyStore((s) => s.setDrawSubMode);
  const setActiveMepCategory = useSurveyStore((s) => s.setActiveMepCategory);
  const setActiveDoorSubType = useSurveyStore((s) => s.setActiveDoorSubType);
  const setActiveWindowSubType = useSurveyStore((s) => s.setActiveWindowSubType);
  const toggleFreeAngleMode = useSurveyStore((s) => s.toggleFreeAngleMode);
  const setSelected = useSurveyStore((s) => s.setSelected);
  const openKeypad = useSurveyStore((s) => s.openKeypad);
  const clearSolverWarning = useSurveyStore((s) => s.clearSolverWarning);
  const applyRoomTemplate = useSurveyStore((s) => s.applyRoomTemplate);
  const replaceRoomPolygon = useSurveyStore((s) => s.replaceRoomPolygon);
  const moveVertex = useSurveyStore((s) => s.moveVertex);
  const setWallArcSagitta = useSurveyStore((s) => s.setWallArcSagitta);
  const addOpening = useSurveyStore((s) => s.addOpening);
  const updateOpening = useSurveyStore((s) => s.updateOpening);
  const addColumn = useSurveyStore((s) => s.addColumn);
  const updateColumn = useSurveyStore((s) => s.updateColumn);
  const addBeam = useSurveyStore((s) => s.addBeam);
  const addCurtainBox = useSurveyStore((s) => s.addCurtainBox);
  const addFloorLevel = useSurveyStore((s) => s.addFloorLevel);
  const addDiagonal = useSurveyStore((s) => s.addDiagonal);
  const addMepPoint = useSurveyStore((s) => s.addMepPoint);
  const addRoomMepPoint = useSurveyStore((s) => s.addRoomMepPoint);
  const moveMepPoint = useSurveyStore((s) => s.moveMepPoint);

  const containerRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<Konva.Stage>(null);

  const [size, setSize] = useState({ width: 0, height: 0 });
  const [scale, setScale] = useState(0.09); // px per mm
  const [stagePos, setStagePos] = useState({ x: 140, y: 120 });

  // Freehand & Polyline drawing state
  const [freehandPts, setFreehandPts] = useState<Point2D[]>([]);
  const freehandPtsRef = useRef<Point2D[]>([]);
  const isDrawingRef = useRef(false);
  const [polyPts, setPolyPts] = useState<Point2D[]>([]);
  const [polySagittas, setPolySagittas] = useState<number[]>([]);
  const [polySegmentMode, setPolySegmentMode] = useState<'line' | 'arc'>('line');
  const [polyArcVia, setPolyArcVia] = useState<Point2D | null>(null);
  const [polyHover, setPolyHover] = useState<{
    point: Point2D;
    alignedAxis?: 'x' | 'y';
    nearClose: boolean;
  } | null>(null);
  const [drawFeedback, setDrawFeedback] = useState<string | null>(null);
  const drawFeedbackTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showDrawFeedback = useCallback((msg: string) => {
    setDrawFeedback(msg);
    if (drawFeedbackTimerRef.current) clearTimeout(drawFeedbackTimerRef.current);
    drawFeedbackTimerRef.current = setTimeout(() => setDrawFeedback(null), 3200);
  }, []);

  // S-Pen hover preview (imperative Konva refs -> 0 React re-renders at 120-240Hz S-Pen Air Hover!)
  const penHoverGroupRef = useRef<Konva.Group>(null);
  const penHoverTextRef = useRef<Konva.Text>(null);
  const lastPolyHoverKeyRef = useRef<string>('');
  const lastPointerTypeRef = useRef<string>('mouse');
  const isPanningRef = useRef(false);
  const lastPanPosRef = useRef<Point2D | null>(null);
  const lastPinchDistRef = useRef<number | null>(null);

  // Diagonal 2-vertex picking
  const [diagFirstVertexId, setDiagFirstVertexId] = useState<string | null>(null);
  // Collapsible toolbar on narrow mobile portrait screens
  const [mobileToolsCollapsed, setMobileToolsCollapsed] = useState(false);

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
    // Padding for 3-tier aligned CAD dims + outer A,B,C,D badges
    const padMm = 1750;
    const totalW = Math.max(1200, box.width + padMm * 2);
    const totalH = Math.max(1200, box.height + padMm * 2);
    const s = Math.min(size.width / totalW, size.height / totalH);
    const clampedScale = Math.max(0.025, Math.min(0.4, s));
    const centerX = (box.minX + box.maxX) / 2;
    const centerY = (box.minY + box.maxY) / 2;
    setScale(clampedScale);
    setStagePos({
      x: size.width / 2 - centerX * clampedScale,
      y: size.height / 2 - centerY * clampedScale,
    });
  }, [room, size.width, size.height]);

  // Fit on initial mount, room change, display mode change, or viewport resize
  useEffect(() => {
    fitToView();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room?.roomId, geometryMode, size.width, size.height]);

  // Reset in-progress drawing when switching room, tool, sub-mode, or layer
  useEffect(() => {
    isDrawingRef.current = false;
    freehandPtsRef.current = [];
    setFreehandPts([]);
    setPolyPts([]);
    setPolySagittas([]);
    setPolySegmentMode('line');
    setPolyArcVia(null);
    setPolyHover(null);
  }, [room?.roomId, activeTool, drawSubMode, activeLayer]);

  const closePolyline = useCallback(
    (closingSagitta = 0) => {
      if (polyPts.length < 3) {
        showDrawFeedback('Cần chấm ít nhất 3 góc để khép kín thành phòng.');
        return;
      }
      const hasArcs =
        Math.abs(closingSagitta) >= 10 || polySagittas.some((s) => Math.abs(s) >= 10);
      if (hasArcs) {
        const pts = polyPts.map((p) => ({ ...p }));
        const rawSags = pts.map((_, idx) =>
          idx < polySagittas.length ? polySagittas[idx] : closingSagitta
        );
        const wasCCW = signedAreaScreen(pts) < 0;
        let orderedPts = pts;
        let orderedSags = rawSags;
        if (wasCCW) {
          orderedPts = [...pts].reverse();
          const n = rawSags.length;
          orderedSags = Array.from({ length: n }, (_, i) => -rawSags[(n - 2 - i + n) % n]);
        }
        const box = getBoundingBox(orderedPts);
        const verts = orderedPts.map((p, i) => ({
          id: `v-${Date.now()}-${i}`,
          x: Math.round((p.x - box.minX) / 50) * 50,
          y: Math.round((p.y - box.minY) / 50) * 50,
        }));
        replaceRoomPolygon(verts, orderedSags);
        setPolyPts([]);
        setPolySagittas([]);
        setPolyArcVia(null);
        setPolySegmentMode('line');
        setPolyHover(null);
        setActiveTool('select');
        setTimeout(fitToView, 50);
        return;
      }
      const poly = finalizePolylineToPolygon(polyPts, {
        freeAngleMode,
        snapAngleDeg: 15,
        roundGridMm: 50,
      });
      if (poly.length >= 3) {
        replaceRoomPolygon(poly);
        setPolyPts([]);
        setPolySagittas([]);
        setPolyArcVia(null);
        setPolySegmentMode('line');
        setPolyHover(null);
        setActiveTool('select');
        setTimeout(fitToView, 50);
      } else {
        showDrawFeedback('Các góc quá gần hoặc thẳng hàng — hãy chấm rộng hơn để tạo phòng kín.');
      }
    },
    [polyPts, polySagittas, freeAngleMode, replaceRoomPolygon, setActiveTool, fitToView, showDrawFeedback]
  );

  const undoPolyPoint = useCallback(() => {
    if (polyArcVia) {
      setPolyArcVia(null);
      return;
    }
    setPolyPts((prev) => prev.slice(0, -1));
    setPolySagittas((prev) => prev.slice(0, -1));
  }, [polyArcVia]);

  const cancelPolyline = useCallback(() => {
    setPolyPts([]);
    setPolySagittas([]);
    setPolyArcVia(null);
    setPolySegmentMode('line');
    setPolyHover(null);
  }, []);

  // Keyboard shortcuts while drawing Polyline (Enter = close, Backspace/Ctrl+Z = undo point, Esc = cancel)
  useEffect(() => {
    if (activeTool !== 'freehand' || drawSubMode !== 'polyline' || polyPts.length === 0) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return;
      if (e.key === 'Enter') {
        e.preventDefault();
        closePolyline();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        cancelPolyline();
      } else if (e.key === 'Backspace' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z')) {
        e.preventDefault();
        e.stopPropagation();
        undoPolyPoint();
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [activeTool, drawSubMode, polyPts.length, closePolyline, undoPolyPoint, cancelPolyline]);

  const zoomBy = (factor: number) => {
    const cx = size.width / 2;
    const cy = size.height / 2;
    const newScale = Math.max(0.025, Math.min(0.6, scale * factor));
    setStagePos({
      x: cx - ((cx - stagePos.x) / scale) * newScale,
      y: cy - ((cy - stagePos.y) / scale) * newScale,
    });
    setScale(newScale);
  };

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

  const projectOntoWall = (wallIdx: number, worldPt: Point2D): number => {
    if (!room) return 0;
    const w = room.walls[wallIdx];
    const ends = getWallVertices(room, w);
    if (!ends) return 0;
    const u = getWallUnitVector(ends.start, ends.end);
    const len = getWallLengthMm(room, w);
    const t = (worldPt.x - ends.start.x) * u.x + (worldPt.y - ends.start.y) * u.y;
    return Math.max(0, Math.min(len, Math.round(t / 10) * 10));
  };

  const handleStageTap = (e: Konva.KonvaEventObject<MouseEvent | TouchEvent>) => {
    if (!room) return;
    if (activeLayer !== 'mep') return;
    if (palmRejection && lastPointerTypeRef.current === 'touch') {
      return;
    }

    if (activeTool === 'select') {
      if (e.target === stageRef.current) {
        setSelected(null);
      }
      return;
    }

    if (activeTool === 'mep') {
      const stage = stageRef.current;
      const ptr = stage?.getPointerPosition();
      if (!ptr) return;
      const worldPt: Point2D = {
        x: Math.round((ptr.x - stagePos.x) / scale),
        y: Math.round((ptr.y - stagePos.y) / scale),
      };
      const snapped = snapMepToNearestWall(room, worldPt, 450);
      const meta = MEP_LABELS[activeMepCategory];

      if (snapped.wallId) {
        const id = addMepPoint(snapped.wallId, {
          category: activeMepCategory,
          offsetFromStart: snapped.offsetFromStart ?? 0,
          elevationZ: meta.defaultZ,
          note: meta.name,
        });
        setSelected({ kind: 'mep', id, wallId: snapped.wallId });
      } else {
        const freeDefaultZ =
          activeMepCategory === 'light_point'
            ? room.ceilingHeight || 2700
            : activeMepCategory === 'water_drain'
              ? 0
              : meta.defaultZ;
        const id = addRoomMepPoint({
          category: activeMepCategory,
          x: snapped.x,
          y: snapped.y,
          elevationZ: freeDefaultZ,
          note: meta.name,
        });
        setSelected({ kind: 'mep', id });
      }
    }
  };

  const handleWallTap = (wallId: string, wallIdx: number, evt: Konva.KonvaEventObject<MouseEvent | TouchEvent | Event>) => {
    if (!room) return;
    if (palmRejection && lastPointerTypeRef.current === 'touch') return;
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
        offsetFromStart: Math.max(0, Math.round((offset - width / 2) / 10) * 10),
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
        offsetFromStart: Math.max(0, Math.round((offset - width / 2) / 10) * 10),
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
      setActiveTool('select');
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
      setActiveTool('select');
      return;
    }

    // Default: select wall and open 1-hand Keypad for length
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

  // W3C Pointer Events on canvas wrapper
  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    lastPointerTypeRef.current = e.pointerType;
    if (palmRejection && e.pointerType === 'touch') return;

    // S-Pen side button (buttons === 32 / 2 or button === 5 / 2) or middle mouse -> Pan
    if (e.buttons === 32 || e.button === 5 || e.button === 1 || (e.pointerType === 'pen' && (e.buttons === 2 || e.button === 2))) {
      e.preventDefault();
      isPanningRef.current = true;
      lastPanPosRef.current = { x: e.clientX, y: e.clientY };
      return;
    }

    if (activeTool === 'freehand') {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      if (e.pointerType === 'pen') e.preventDefault();

      if (drawSubMode === 'polyline') {
        const rawPt = screenToWorldMm(e.clientX, e.clientY);
        const prev = polyPts.length > 0 ? polyPts[polyPts.length - 1] : null;

        // Arc segment sub-mode (3-point arc: prev -> polyArcVia -> end)
        if (polySegmentMode === 'arc' && prev) {
          if (!polyArcVia) {
            const viaPt = {
              x: Math.round(rawPt.x / 50) * 50,
              y: Math.round(rawPt.y / 50) * 50,
            };
            if (Math.hypot(viaPt.x - prev.x, viaPt.y - prev.y) < 50) return;
            setPolyArcVia(viaPt);
            showDrawFeedback('Đã chấm đỉnh cung — chạm điểm cuối cung để hoàn tất đoạn cong.');
            return;
          }
          // Second click in arc mode: end point (or close back to polyPts[0])
          if (polyPts.length >= 2) {
            const distScreenPx = Math.hypot(rawPt.x - polyPts[0].x, rawPt.y - polyPts[0].y) * scale;
            if (distScreenPx <= 24) {
              const closingSag = computeArcSagittaFromThreePoints(prev, polyArcVia, polyPts[0]);
              closePolyline(closingSag);
              return;
            }
          }
          const endPt = {
            x: Math.round(rawPt.x / 50) * 50,
            y: Math.round(rawPt.y / 50) * 50,
          };
          if (Math.hypot(endPt.x - prev.x, endPt.y - prev.y) < 100) return;
          const sag = computeArcSagittaFromThreePoints(prev, polyArcVia, endPt);
          setPolyPts((cur) => [...cur, endPt]);
          setPolySagittas((cur) => [...cur, sag]);
          setPolyArcVia(null);
          setPolySegmentMode('line');
          return;
        }

        if (polyPts.length >= 3) {
          const distScreenPx = Math.hypot(rawPt.x - polyPts[0].x, rawPt.y - polyPts[0].y) * scale;
          if (distScreenPx <= 24) {
            closePolyline(0);
            return;
          }
        }
        const first = polyPts.length >= 2 ? polyPts[0] : null;
        const alignTolMm = Math.max(120, Math.round(18 / scale));
        const { point } = snapPolylinePoint(prev, rawPt, first, {
          freeAngleMode,
          roundGridMm: 50,
          alignTolMm,
        });
        if (prev && Math.hypot(point.x - prev.x, point.y - prev.y) < 50) return;
        setPolyPts((cur) => [...cur, point]);
        if (prev) setPolySagittas((cur) => [...cur, 0]);
        return;
      }

      // Freehand 1-stroke mode
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // Ignore if pointer capture is unsupported
      }
      const pt = screenToWorldMm(e.clientX, e.clientY);
      isDrawingRef.current = true;
      freehandPtsRef.current = [pt];
      setFreehandPts([pt]);
      return;
    }

    if (activeTool === 'column' && room) {
      const pt = screenToWorldMm(e.clientX, e.clientY);
      const colW = 400; // width along wall
      const colD = 220; // protrusion into room
      const snapped = snapColumnToNearestWall(room, pt, colW, colD, 550);
      const id = addColumn({
        kind: 'column',
        width: colW,
        depth: colD,
        rotationDeg: 0,
        label: `Cột ${room.columns.length + 1}`,
        ...snapped,
      });
      setSelected({ kind: 'column', id });
      setActiveTool('select');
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
      setActiveTool('select');
      return;
    }
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    // Update S-Pen Air Hover reticle imperatively on Konva layer (0 React re-renders!)
    if (e.pointerType === 'pen') {
      const hoverPt = screenToWorldMm(e.clientX, e.clientY);
      const grp = penHoverGroupRef.current;
      if (grp) {
        grp.position({ x: hoverPt.x, y: hoverPt.y });
        grp.visible(true);
        penHoverTextRef.current?.text(`${hoverPt.x}, ${hoverPt.y}`);
        grp.getLayer()?.batchDraw();
      }
    } else if (penHoverGroupRef.current?.visible()) {
      penHoverGroupRef.current.visible(false);
      penHoverGroupRef.current.getLayer()?.batchDraw();
    }

    if (isPanningRef.current && lastPanPosRef.current) {
      const dx = e.clientX - lastPanPosRef.current.x;
      const dy = e.clientY - lastPanPosRef.current.y;
      setStagePos((p) => ({ x: p.x + dx, y: p.y + dy }));
      lastPanPosRef.current = { x: e.clientX, y: e.clientY };
      return;
    }

    if (activeTool === 'freehand' && drawSubMode === 'polyline') {
      if (palmRejection && e.pointerType === 'touch') return;
      const rawPt = screenToWorldMm(e.clientX, e.clientY);
      let nextHover: { point: Point2D; alignedAxis?: 'x' | 'y'; nearClose: boolean };
      if (polyPts.length > 0) {
        const nearClose =
          polyPts.length >= 3 &&
          Math.hypot(rawPt.x - polyPts[0].x, rawPt.y - polyPts[0].y) * scale <= 24;
        if (nearClose) {
          nextHover = { point: polyPts[0], nearClose: true };
        } else {
          const prev = polyPts[polyPts.length - 1];
          const first = polyPts.length >= 2 ? polyPts[0] : null;
          const alignTolMm = Math.max(120, Math.round(18 / scale));
          const snapped = snapPolylinePoint(prev, rawPt, first, {
            freeAngleMode,
            roundGridMm: 50,
            alignTolMm,
          });
          nextHover = { ...snapped, nearClose: false };
        }
      } else {
        nextHover = { point: snapPolylinePoint(null, rawPt).point, nearClose: false };
      }
      const hoverKey = `${nextHover.point.x},${nextHover.point.y},${nextHover.alignedAxis ?? ''},${nextHover.nearClose}`;
      if (hoverKey !== lastPolyHoverKeyRef.current) {
        lastPolyHoverKeyRef.current = hoverKey;
        setPolyHover(nextHover);
      }
      return;
    }

    if (isDrawingRef.current && activeTool === 'freehand' && drawSubMode === 'freehand') {
      if (palmRejection && e.pointerType === 'touch') return;
      const pt = screenToWorldMm(e.clientX, e.clientY);
      const minStepMm = Math.max(30, 4 / scale);
      const prev = freehandPtsRef.current;
      const last = prev[prev.length - 1];
      if (!last || Math.hypot(pt.x - last.x, pt.y - last.y) > minStepMm) {
        const next = [...prev, pt];
        freehandPtsRef.current = next;
        setFreehandPts(next);
      }
    }
  };

  const finishFreehandStroke = (e?: React.PointerEvent<HTMLDivElement>) => {
    if (e) {
      try {
        if (e.currentTarget.hasPointerCapture(e.pointerId)) {
          e.currentTarget.releasePointerCapture(e.pointerId);
        }
      } catch {
        // Ignore
      }
    }
    if (isPanningRef.current) {
      isPanningRef.current = false;
      lastPanPosRef.current = null;
      return;
    }
    if (isDrawingRef.current && activeTool === 'freehand' && drawSubMode === 'freehand') {
      isDrawingRef.current = false;
      const pts = freehandPtsRef.current;
      freehandPtsRef.current = [];
      setFreehandPts([]);
      if (pts.length >= 4) {
        const res = freehandToPolygonWithArcs(pts, {
          freeAngleMode,
          snapAngleDeg: 15,
          roundGridMm: 50,
        });
        if (res.vertices.length >= 3) {
          replaceRoomPolygon(res.vertices, res.wallSagittas);
          setActiveTool('select');
          setTimeout(fitToView, 50);
          return;
        }
      }
      if (pts.length >= 2) {
        showDrawFeedback('Nét vẽ quá ngắn hoặc chưa đủ 3 góc — hãy vẽ rộng 1 vòng hoặc chuyển sang "Chấm góc".');
      }
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    finishFreehandStroke(e);
  };

  const handlePointerCancel = (e: React.PointerEvent<HTMLDivElement>) => {
    finishFreehandStroke(e);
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
  const canvasBg = isSunlight ? '#ffffff' : '#0b1120';
  const roomFloorFill = isSunlight ? '#f1f5f9' : '#111827';
  const archOpacity = activeLayer === 'mep' ? 0.3 : 1;
  const wallFill = isSunlight ? '#334155' : '#475569';
  const wallStroke = isSunlight ? '#020617' : '#e2e8f0';
  const dimLineCol = isSunlight ? '#334155' : '#64748b';
  const dimText = isSunlight ? '#020617' : '#e2e8f0';
  const detailDimText = isSunlight ? '#0369a1' : '#7dd3fc';
  const detailDoorDimText = isSunlight ? '#1d4ed8' : '#38bdf8';
  const detailColDimText = isSunlight ? '#b45309' : '#fbbf24';
  const doorStrokeCol = isSunlight ? '#1d4ed8' : '#3b82f6';
  const doorLabelCol = isSunlight ? '#1d4ed8' : '#60a5fa';
  const windowStrokeCol = isSunlight ? '#0e7490' : '#06b6d4';
  const windowLabelCol = isSunlight ? '#0e7490' : '#22d3ee';
  const beamStrokeCol = isSunlight ? '#6d28d9' : '#a855f7';
  const beamFillCol = isSunlight ? 'rgba(109,40,217,0.14)' : 'rgba(168,85,247,0.14)';
  const curtainStrokeCol = isSunlight ? '#0e7490' : '#06b6d4';
  const curtainFillCol = isSunlight ? 'rgba(14,116,144,0.14)' : 'rgba(6,182,212,0.16)';
  const safeGreenCol = isSunlight ? '#047857' : '#22c55e';
  const cosGreenCol = isSunlight ? '#047857' : '#10b981';
  const warnAmberCol = isSunlight ? '#b45309' : '#f59e0b';
  const previewBlueCol = isSunlight ? '#0369a1' : '#38bdf8';
  const previewLabelCol = isSunlight ? '#0369a1' : '#7dd3fc';
  const unmeasuredOpacity = isSunlight ? 0.68 : 0.44;
  const centroid = useMemo(() => (room ? computeRoomCentroid(room.vertices) : { x: 0, y: 0 }), [room]);
  const vertexAngles = useMemo(() => (room ? computeVertexAnglesDeg(room.vertices) : []), [room]);
  const datumWallId = room?.datumWallId || room?.walls[0]?.id;
  const hasNonOrthoCorner = useMemo(
    () => vertexAngles.some((deg) => Math.abs(deg - 90) > 0.2 && Math.abs(deg - 270) > 0.2),
    [vertexAngles]
  );
  const safeBox90 = useMemo(
    () => (room && hasNonOrthoCorner ? computeSafeInnerRect90(room.vertices) : null),
    [room, hasNonOrthoCorner]
  );
  const cadDims = useMemo(() => (room ? buildAlignedCadDimChains(room) : null), [room]);

  // Deterministic Auto-Repel Label Layout for Interior Labels (repels from columns & springs back to Home Position)
  const resolvedLabels = useMemo(() => {
    if (!room) return {} as Record<string, { x: number; y: number }>;
    const innerItems: LabelBoxInput[] = [];

    for (const col of room.columns) {
      const r = getColumnWorldRect(room, col);
      innerItems.push({
        id: `obs-col-${col.id}`,
        x: r.x + r.w / 2,
        y: r.y + r.h / 2,
        width: r.w + 40,
        height: r.h + 40,
        priority: 100,
        fixed: true,
      });
    }

    room.vertices.forEach((v, vIdx) => {
      const deg = vertexAngles[vIdx];
      if (deg === undefined || Math.abs(deg - 90) <= 0.2 || Math.abs(deg - 270) <= 0.2) return;
      const toCx = centroid.x - v.x;
      const toCy = centroid.y - v.y;
      const dist = Math.hypot(toCx, toCy) || 1;
      innerItems.push({
        id: `ang-${v.id}`,
        x: v.x + (toCx / dist) * 340,
        y: v.y + (toCy / dist) * 340,
        width: 440,
        height: 150,
        priority: 90,
      });
    });

    for (const wall of room.walls) {
      const ends = getWallVertices(room, wall);
      if (!ends) continue;
      const u = getWallUnitVector(ends.start, ends.end);
      const outN = getWallOutwardNormal(ends.start, ends.end);
      for (const op of wall.openings) {
        const ox1 = ends.start.x + u.x * op.offsetFromStart;
        const oy1 = ends.start.y + u.y * op.offsetFromStart;
        const ox2 = ox1 + u.x * op.width;
        const oy2 = oy1 + u.y * op.width;
        innerItems.push({
          id: `op-${op.id}`,
          x: (ox1 + ox2) / 2 - outN.x * 340,
          y: (oy1 + oy2) / 2 - outN.y * 340,
          width: 680,
          height: 220,
          priority: 80,
        });
      }
    }

    if (room.vertices.length >= 3) {
      innerItems.push({
        id: 'ceiling',
        x: centroid.x,
        y: centroid.y,
        width: 780,
        height: 200,
        priority: 70,
      });
    }

    for (const fl of room.floorLevels) {
      innerItems.push({
        id: `cos-${fl.id}`,
        x: fl.x + 260,
        y: fl.y,
        width: 680,
        height: 160,
        priority: 60,
      });
    }

    for (const col of room.columns) {
      const r = getColumnWorldRect(room, col);
      innerItems.push({
        id: `col-lbl-${col.id}`,
        x: r.x + r.w / 2,
        y: r.y + r.h + 115,
        width: 560,
        height: 150,
        priority: 55,
      });
      if (!col.attachedWallId) {
        const rays = computeColumnFourWayRays(room, col);
        for (const key of ['left', 'right', 'top', 'bottom'] as const) {
          const hit = rays[key];
          if (!hit || hit.distanceMm <= 0) continue;
          innerItems.push({
            id: `ray-${col.id}-${key}`,
            x: (hit.origin.x + hit.hit.x) / 2,
            y: (hit.origin.y + hit.hit.y) / 2,
            width: 280,
            height: 140,
            priority: 50,
          });
        }
      }
    }

    return resolveLabelCollisions(innerItems, 40);
  }, [room, centroid, vertexAngles]);

  if (!room) return null;

  return (
    <div className="flex h-full w-full flex-col overflow-hidden lg:flex-row">
      {/* Main Canvas Area */}
      <div className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        {/* Responsive Auto-Wrapping Tool Strip (Zero Hidden/Clipped Buttons on Desktop, Tablet & Phone) */}
        <div
          className="shrink-0 border-b px-2 py-1.5"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          {/* Mobile Collapse/Expand Header Strip (< 640px) */}
          <div className="mb-1 flex items-center justify-between gap-1.5 sm:hidden">
            <button
              type="button"
              onClick={() => setMobileToolsCollapsed((v) => !v)}
              data-testid="mobile-tools-toggle"
              className="flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-bold"
              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
            >
              {mobileToolsCollapsed ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronUp className="h-3.5 w-3.5" />}
              <span>{mobileToolsCollapsed ? 'Mở công cụ' : 'Thu gọn'}</span>
            </button>

            {activeLayer === 'architecture' && (
              <div
                className="flex h-8 items-center rounded-lg border p-0.5"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <button
                  type="button"
                  onClick={() => setGeometryMode('ortho')}
                  className={`h-full rounded-md px-2 text-[11px] font-semibold ${
                    geometryMode === 'ortho' ? 'bg-sky-600 text-white' : 'opacity-70'
                  }`}
                >
                  Vuông 90°
                </button>
                <button
                  type="button"
                  onClick={() => setGeometryMode('skew')}
                  className={`h-full rounded-md px-2 text-[11px] font-semibold ${
                    geometryMode === 'skew' ? 'bg-amber-600 text-white' : 'opacity-70'
                  }`}
                >
                  Xéo thực tế
                </button>
              </div>
            )}
          </div>

          <div
            className={`${
              mobileToolsCollapsed ? 'hidden sm:flex' : 'flex'
            } flex-wrap items-center gap-1.5`}
          >
            {activeLayer === 'architecture' ? (
              <>
                <div className="grid w-full grid-cols-5 gap-1 sm:flex sm:w-auto sm:flex-wrap sm:items-center sm:gap-1.5">
                  {TOOLS.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => {
                        setActiveTool(t.id);
                        setDiagFirstVertexId(null);
                      }}
                      data-testid={`tool-${t.id}`}
                      className={`flex min-h-[38px] flex-col items-center justify-center gap-0.5 rounded-xl border px-1.5 py-1 text-[10px] font-semibold transition sm:min-h-[40px] sm:flex-row sm:gap-1.5 sm:px-2.5 sm:text-xs ${
                        activeTool === t.id ? 'border-sky-400 bg-sky-600 text-white shadow' : ''
                      }`}
                      style={
                        activeTool === t.id
                          ? undefined
                          : { backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }
                      }
                    >
                      {t.icon}
                      <span className="truncate">{t.label}</span>
                    </button>
                  ))}
                </div>

                {activeTool === 'freehand' && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <div
                      className="flex h-[38px] shrink-0 items-center rounded-xl border p-0.5 sm:h-[40px]"
                      style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                    >
                      <button
                        type="button"
                        onClick={() => setDrawSubMode('polyline')}
                        data-testid="draw-submode-polyline"
                        className={`h-full rounded-lg px-2.5 text-xs font-semibold transition ${
                          drawSubMode === 'polyline'
                            ? 'bg-sky-600 text-white shadow'
                            : 'opacity-70 hover:opacity-100'
                        }`}
                      >
                        Chấm góc
                      </button>
                      <button
                        type="button"
                        onClick={() => setDrawSubMode('freehand')}
                        data-testid="draw-submode-freehand"
                        className={`h-full rounded-lg px-2.5 text-xs font-semibold transition ${
                          drawSubMode === 'freehand'
                            ? 'bg-sky-600 text-white shadow'
                            : 'opacity-70 hover:opacity-100'
                        }`}
                      >
                        Vẽ 1 nét
                      </button>
                    </div>
                    <button
                      type="button"
                      onClick={toggleFreeAngleMode}
                      className={`min-h-[38px] shrink-0 rounded-xl border px-3 text-xs font-bold sm:min-h-[40px] ${
                        freeAngleMode
                          ? 'border-amber-400 bg-amber-600 text-white'
                          : 'border-emerald-500/60 text-emerald-400'
                      }`}
                    >
                      {freeAngleMode ? 'Góc tự do' : 'Tự nắn 90°'}
                    </button>
                  </div>
                )}

                {activeTool === 'door' && (
                  <select
                    value={activeDoorSubType}
                    onChange={(e) => setActiveDoorSubType(e.target.value as DoorSubType)}
                    className="h-[38px] shrink-0 rounded-xl border px-2 text-xs font-semibold sm:h-[40px]"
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
                    className="h-[38px] shrink-0 rounded-xl border px-2 text-xs font-semibold sm:h-[40px]"
                    style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                  >
                    {Object.entries(WINDOW_SUBTYPE_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                )}

                {/* 2-Mode Geometry View Toggle (Tablet / Desktop) */}
                <div
                  className="ml-auto hidden h-[40px] shrink-0 items-center rounded-xl border p-0.5 sm:flex"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  <button
                    type="button"
                    onClick={() => setGeometryMode('ortho')}
                    data-testid="mode-ortho-btn"
                    title="Chế độ tường vuông 90° sạch sẽ, chỉ hiển thị số đo & sai số"
                    className={`h-full rounded-lg px-2.5 text-xs font-semibold transition ${
                      geometryMode === 'ortho' ? 'bg-sky-600 text-white shadow' : 'opacity-70 hover:opacity-100'
                    }`}
                  >
                    Vuông 90°
                  </button>
                  <button
                    type="button"
                    onClick={() => setGeometryMode('skew')}
                    data-testid="mode-skew-btn"
                    title="Chế độ tường xéo thực tế, hiển thị góc lệch & khung vuông 90° an toàn"
                    className={`h-full rounded-lg px-2.5 text-xs font-semibold transition ${
                      geometryMode === 'skew' ? 'bg-amber-600 text-white shadow' : 'opacity-70 hover:opacity-100'
                    }`}
                  >
                    Xéo thực tế
                  </button>
                </div>
              </>
            ) : (
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setActiveTool('select')}
                  data-testid="mep-select-btn"
                  className={`flex min-h-[38px] items-center gap-1 rounded-xl border px-2.5 text-xs font-bold transition ${
                    activeTool === 'select' ? 'border-sky-400 bg-sky-600 text-white shadow' : ''
                  }`}
                  style={
                    activeTool === 'select'
                      ? undefined
                      : { backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }
                  }
                >
                  <MousePointer2 className="h-3.5 w-3.5" />
                  <span>Chọn / Kéo</span>
                </button>
                <span className="flex items-center gap-1 px-1 text-xs font-bold text-amber-400">
                  <Zap className="h-4 w-4" /> Đặt MEP:
                </span>
                {(Object.keys(MEP_LABELS) as MepCategory[]).map((cat) => {
                  const m = MEP_LABELS[cat];
                  const isActiveCat = activeTool === 'mep' && activeMepCategory === cat;
                  return (
                    <button
                      key={cat}
                      type="button"
                      data-testid={`mep-cat-${cat}`}
                      onClick={() => setActiveMepCategory(cat)}
                      className={`flex min-h-[38px] items-center gap-1 rounded-xl border px-2.5 text-xs font-bold transition ${
                        isActiveCat ? 'ring-2 ring-white shadow' : 'opacity-80 hover:opacity-100'
                      }`}
                      style={{
                        backgroundColor: isActiveCat ? m.color : 'var(--bg-app)',
                        borderColor: m.color,
                        color: isActiveCat ? '#fff' : undefined,
                      }}
                    >
                      <span>{m.short}</span>
                      <span className="hidden sm:inline">{m.name}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Canvas Viewport Wrapper (isolated below Toolbar so overlays never block toolbar buttons) */}
        <div className="relative flex min-h-0 min-w-0 flex-1 overflow-hidden">
          {/* Solver Warning Toast */}
          {lastSolverWarning && (
            <div className="absolute left-3 right-3 top-3 z-30 flex items-center justify-between rounded-xl border border-amber-500 bg-amber-950/90 px-3 py-2 text-xs text-amber-200 shadow-lg">
              <span>{lastSolverWarning}</span>
              <button type="button" onClick={clearSolverWarning} className="ml-2 font-bold underline">
                OK
              </button>
            </div>
          )}

          {/* Draw Feedback Toast (e.g. stroke too small / fewer than 3 corners) */}
          {drawFeedback && (
            <div className="pointer-events-none absolute left-1/2 top-3 z-30 -translate-x-1/2 rounded-xl border border-amber-500/80 bg-amber-950/95 px-3.5 py-2 text-center text-xs font-semibold text-amber-200 shadow-lg">
              {drawFeedback}
            </div>
          )}

          {/* Non-blocking Quick Templates Bar when room has no walls & user hasn't started drawing */}
          {room.vertices.length < 3 && polyPts.length === 0 && freehandPts.length === 0 && (
            <div className="pointer-events-none absolute inset-x-0 top-3 z-20 flex justify-center px-3">
              <div
                data-testid="empty-room-quick-templates"
                className="pointer-events-auto flex flex-wrap items-center justify-center gap-2 rounded-2xl border px-3 py-2 shadow-xl backdrop-blur"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
              >
                <span className="text-xs font-bold opacity-85">
                  Phòng trống — Vẽ ngay bên dưới hoặc chọn mẫu:
                </span>
                {([
                  ['rect', 'Chữ nhật'],
                  ['L', 'Chữ L'],
                  ['U', 'Chữ U'],
                ] as const).map(([tpl, label]) => (
                  <button
                    key={tpl}
                    type="button"
                    onClick={() => {
                      applyRoomTemplate(tpl);
                      setActiveTool('select');
                      setTimeout(fitToView, 50);
                    }}
                    className="rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-bold text-white shadow hover:bg-sky-500 active:scale-95"
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Polyline Action Bar (Undo point / Close polygon / Cancel) */}
          {activeTool === 'freehand' && drawSubMode === 'polyline' && polyPts.length > 0 ? (
            <div
              data-testid="polyline-action-bar"
              className="absolute bottom-3 left-1/2 z-20 flex -translate-x-1/2 items-center gap-1.5 rounded-2xl border px-2.5 py-1.5 shadow-2xl backdrop-blur"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
            >
              <span className="hidden px-1.5 text-xs font-semibold opacity-75 sm:inline">
                {polyPts.length} góc
              </span>
              <div
                className="flex items-center rounded-xl border p-0.5"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <button
                  type="button"
                  data-testid="polyline-seg-line"
                  onClick={() => {
                    setPolySegmentMode('line');
                    setPolyArcVia(null);
                  }}
                  className={`h-8 rounded-lg px-2 text-[11px] font-bold transition ${
                    polySegmentMode === 'line' ? 'bg-sky-600 text-white' : 'opacity-70'
                  }`}
                >
                  Thẳng
                </button>
                <button
                  type="button"
                  data-testid="polyline-seg-arc"
                  onClick={() => {
                    setPolySegmentMode('arc');
                    setPolyArcVia(null);
                  }}
                  className={`h-8 rounded-lg px-2 text-[11px] font-bold transition ${
                    polySegmentMode === 'arc' ? 'bg-cyan-600 text-white' : 'opacity-70'
                  }`}
                >
                  ⌒ Cung tròn
                </button>
              </div>
              <button
                type="button"
                onClick={undoPolyPoint}
                data-testid="polyline-undo-btn"
                className="flex h-9 items-center gap-1 rounded-xl border px-2.5 text-xs font-semibold hover:border-sky-400"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <CornerUpLeft className="h-3.5 w-3.5" />
                <span>Lùi 1 điểm</span>
              </button>
              <button
                type="button"
                disabled={polyPts.length < 3}
                onClick={() => closePolyline(0)}
                data-testid="polyline-close-btn"
                className={`flex h-9 items-center gap-1 rounded-xl px-3 text-xs font-bold text-white shadow transition ${
                  polyPts.length >= 3
                    ? 'bg-emerald-600 hover:bg-emerald-500 active:scale-95'
                    : 'cursor-not-allowed bg-slate-600 opacity-50'
                }`}
              >
                <Check className="h-3.5 w-3.5" />
                <span>Khép kín</span>
              </button>
              <button
                type="button"
                onClick={cancelPolyline}
                data-testid="polyline-cancel-btn"
                className="flex h-9 items-center gap-1 rounded-xl border border-red-500/40 px-2.5 text-xs font-semibold text-red-400 hover:bg-red-500/15"
              >
                <X className="h-3.5 w-3.5" />
                <span>Hủy</span>
              </button>
            </div>
          ) : (
            activeTool !== 'select' && (
              <div className="pointer-events-none absolute bottom-3 left-1/2 z-20 max-w-[85vw] -translate-x-1/2 truncate rounded-full bg-sky-600/95 px-4 py-1.5 text-xs font-semibold text-white shadow-lg">
                {activeTool === 'freehand' &&
                  (drawSubMode === 'polyline'
                    ? 'Chấm từng góc trên mặt bằng — chạm lại điểm đầu (hoặc bấm Khép kín) để tạo phòng'
                    : 'Vẽ 1 nét bao quanh phòng — thả tay sẽ tự nắn vuông 90°')}
                {activeTool === 'door' && 'Chạm trực tiếp vào bức tường để đặt Cửa đi'}
                {activeTool === 'window' && 'Chạm trực tiếp vào bức tường để đặt Cửa sổ (C1/C2)'}
                {activeTool === 'column' && 'Chạm gần tường/góc để hít sát 0mm, hoặc chạm giữa phòng đặt cột độc lập'}
                {activeTool === 'cos' && 'Chạm vị trí sàn để đặt mốc Cos cao độ'}
                {activeTool === 'beam' && 'Chạm vào bức tường để gắn Dầm trần'}
                {activeTool === 'curtain' && 'Chạm vào bức tường để gắn Hộp rèm'}
                {activeTool === 'diagonal' &&
                  (diagFirstVertexId
                    ? 'Chọn đỉnh góc thứ 2 để đo đường chéo'
                    : 'Chọn đỉnh góc thứ 1 để bắt đầu đo đường chéo')}
                {activeTool === 'mep' &&
                  `Chạm gần tường để bám tường, hoặc chạm giữa phòng để đặt ${MEP_LABELS[activeMepCategory].name}`}
              </div>
            )
          )}

          {/* Floating Zoom & Fit-to-View Controls (Bottom-Right of Canvas) */}
          <div
            className="absolute bottom-3 right-3 z-20 flex flex-col gap-1 rounded-xl border p-1 shadow-xl backdrop-blur"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <button
              type="button"
              onClick={() => zoomBy(1.2)}
              title="Phóng to"
              className="flex h-9 w-9 items-center justify-center rounded-lg hover:bg-sky-500/20 active:scale-95"
            >
              <Plus className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => zoomBy(0.83)}
              title="Thu nhỏ"
              className="flex h-9 w-9 items-center justify-center rounded-lg hover:bg-sky-500/20 active:scale-95"
            >
              <Minus className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={fitToView}
              title="Căn giữa bản vẽ"
              data-testid="fit-view-btn"
              className="flex h-9 w-9 items-center justify-center rounded-lg text-sky-400 hover:bg-sky-500/20 active:scale-95"
            >
              <Ruler className="h-4 w-4" />
            </button>
          </div>

          {/* Konva Stage Container */}
          <div
            ref={containerRef}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerCancel}
            onPointerLeave={() => {
              setPolyHover(null);
              lastPolyHoverKeyRef.current = '';
              if (penHoverGroupRef.current?.visible()) {
                penHoverGroupRef.current.visible(false);
                penHoverGroupRef.current.getLayer()?.batchDraw();
              }
            }}
            onContextMenu={(e) => e.preventDefault()}
            onTouchMove={handleTouchMove}
            onTouchEnd={handleTouchEnd}
            className={`relative h-full w-full min-h-0 min-w-0 flex-1 overflow-hidden touch-none ${
              activeTool === 'freehand' ? 'cursor-crosshair' : ''
            }`}
            style={{ backgroundColor: canvasBg }}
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
                onClick={handleStageTap}
                onTap={handleStageTap}
                onWheel={handleWheel}
              >
                <Layer>
                  {/* Solid canvas backdrop painted directly onto <canvas> to defeat mobile Force Dark (Samsung Internet / Chrome Auto-Dark) */}
                  <Rect
                    x={-stagePos.x / Math.max(scale, 0.001) - (size.width * 4) / Math.max(scale, 0.001)}
                    y={-stagePos.y / Math.max(scale, 0.001) - (size.height * 4) / Math.max(scale, 0.001)}
                    width={(size.width * 9) / Math.max(scale, 0.001)}
                    height={(size.height * 9) / Math.max(scale, 0.001)}
                    fill={canvasBg}
                    listening={false}
                    perfectDrawEnabled={false}
                  />

                  {/* Room Interior Floor Polygon */}
                  {room.vertices.length >= 3 && (
                    <Line
                      points={getRoomInnerContourPoints(room, 16).flatMap((v) => [v.x, v.y])}
                      closed
                      fill={roomFloorFill}
                      opacity={archOpacity}
                      listening={false}
                    />
                  )}

                  {/* Safe 90° Inscribed Box Preview (shown automatically whenever room has a non-90° corner!) */}
                  {safeBox90 && (
                    <Group opacity={archOpacity} listening={false}>
                      <Rect
                        x={safeBox90.x}
                        y={safeBox90.y}
                        width={safeBox90.width}
                        height={safeBox90.height}
                        stroke={safeGreenCol}
                        strokeWidth={Math.max(12, 1.5 / scale)}
                        dash={[75, 50]}
                        fill={isSunlight ? 'rgba(4,120,87,0.08)' : 'rgba(34,197,94,0.06)'}
                      />
                      <Text
                        x={safeBox90.x + 80}
                        y={safeBox90.y + 70}
                        text={`Khung 90° an toàn: ${safeBox90.width} × ${safeBox90.height}`}
                        fontSize={Math.max(85, 9.5 / scale)}
                        fontStyle="bold"
                        fill={safeGreenCol}
                      />
                    </Group>
                  )}

                  {/* Architecture Group (non-interactive while in MEP layer so clicks never hit doors/windows!) */}
                  <Group opacity={archOpacity} listening={activeLayer !== 'mep'}>
                    {room.walls.map((wall, idx) => {
                      const ends = getWallVertices(room, wall);
                      if (!ends) return null;
                      const quad = computeOuterWallPolygon(room, idx);
                      const arc = getWallArcGeometry(room, wall);
                      const geomLen = getWallLengthMm(room, wall);
                      const outN = getWallOutwardNormal(ends.start, ends.end);
                      const u = getWallUnitVector(ends.start, ends.end);
                      const isSel = selected?.kind === 'wall' && selected.id === wall.id;
                      const hasErr = errorWallIds.has(wall.id);
                      const arcM = isWallArcMeasured(wall);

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

                          {/* Curved Wall Dims (Always show R + Arc Length S; when selected also show dashed Chord L + Sagitta h) */}
                          {arc && (() => {
                            const fs = Math.max(88, 10 / scale);
                            const rTxt = `R${formatDimValue(Math.round(arc.radius), arcM)}`;
                            const sTxt = `S=${formatDimValue(Math.round(arc.arcLength), arcM)}`;
                            // Short radial leader from arc.midPoint toward arc.center (clamped so it stays inside canvas)
                            const dirToCenterX = (arc.center.x - arc.midPoint.x) / arc.radius;
                            const dirToCenterY = (arc.center.y - arc.midPoint.y) / arc.radius;
                            const leaderLen = Math.min(arc.radius, Math.max(450, arc.chordLength * 0.35));
                            const rLineEnd = {
                              x: arc.midPoint.x + dirToCenterX * leaderLen,
                              y: arc.midPoint.y + dirToCenterY * leaderLen,
                            };
                            const rLabelPos = {
                              x: (arc.midPoint.x + rLineEnd.x) / 2,
                              y: (arc.midPoint.y + rLineEnd.y) / 2,
                            };
                            const sOffset = (arc.sagitta > 0 ? wall.thickness : 0) + 190;
                            const sLabelPos = {
                              x: arc.midPoint.x + outN.x * sOffset,
                              y: arc.midPoint.y + outN.y * sOffset,
                            };
                            const rPillW = Math.max(240, rTxt.length * fs * 0.7);
                            const sPillW = Math.max(260, sTxt.length * fs * 0.68);
                            const pillH = fs * 1.45;
                            const arcColor = isSunlight ? '#0e7490' : '#22d3ee';
                            const rColor = isSunlight ? '#b45309' : '#fbbf24';

                            return (
                              <Group opacity={arcM ? 1 : unmeasuredOpacity}>
                                {/* Radial leader & R pill */}
                                <Line
                                  points={[arc.midPoint.x, arc.midPoint.y, rLineEnd.x, rLineEnd.y]}
                                  stroke={rColor}
                                  strokeWidth={Math.max(10, 1.3 / scale)}
                                  dash={[55, 35]}
                                  listening={false}
                                />
                                <Circle
                                  x={rLineEnd.x}
                                  y={rLineEnd.y}
                                  radius={Math.max(22, 2.6 / scale)}
                                  fill={rColor}
                                  listening={false}
                                />
                                <Group
                                  onClick={(e) => {
                                    e.cancelBubble = true;
                                    setSelected({ kind: 'wall', id: wall.id });
                                    openKeypad({
                                      kind: 'wall_arc_radius',
                                      wallId: wall.id,
                                      label: `Bán kính R — Tường ${wall.label} (mm)`,
                                      initialValue: Math.round(arc.radius),
                                    });
                                  }}
                                  onTap={(e) => {
                                    e.cancelBubble = true;
                                    setSelected({ kind: 'wall', id: wall.id });
                                    openKeypad({
                                      kind: 'wall_arc_radius',
                                      wallId: wall.id,
                                      label: `Bán kính R — Tường ${wall.label} (mm)`,
                                      initialValue: Math.round(arc.radius),
                                    });
                                  }}
                                >
                                  <Rect
                                    x={rLabelPos.x - rPillW / 2}
                                    y={rLabelPos.y - pillH / 2}
                                    width={rPillW}
                                    height={pillH}
                                    cornerRadius={30}
                                    fill={canvasBg}
                                    stroke={rColor}
                                    strokeWidth={Math.max(8, 1 / scale)}
                                  />
                                  <Text
                                    x={rLabelPos.x - rPillW / 2}
                                    y={rLabelPos.y - fs * 0.52}
                                    width={rPillW}
                                    align="center"
                                    text={rTxt}
                                    fontSize={fs}
                                    fontStyle={arcM ? 'bold' : 'italic'}
                                    fill={rColor}
                                  />
                                </Group>

                                {/* Arc Length S pill */}
                                <Group
                                  onClick={(e) => {
                                    e.cancelBubble = true;
                                    setSelected({ kind: 'wall', id: wall.id });
                                    openKeypad({
                                      kind: 'wall_arc_sagitta',
                                      wallId: wall.id,
                                      label: `Độ võng h — Tường ${wall.label} (mm)`,
                                      initialValue: Math.round(arc.absSagitta),
                                    });
                                  }}
                                  onTap={(e) => {
                                    e.cancelBubble = true;
                                    setSelected({ kind: 'wall', id: wall.id });
                                    openKeypad({
                                      kind: 'wall_arc_sagitta',
                                      wallId: wall.id,
                                      label: `Độ võng h — Tường ${wall.label} (mm)`,
                                      initialValue: Math.round(arc.absSagitta),
                                    });
                                  }}
                                >
                                  <Rect
                                    x={sLabelPos.x - sPillW / 2}
                                    y={sLabelPos.y - pillH / 2}
                                    width={sPillW}
                                    height={pillH}
                                    cornerRadius={30}
                                    fill={canvasBg}
                                    stroke={arcColor}
                                    strokeWidth={Math.max(8, 1 / scale)}
                                  />
                                  <Text
                                    x={sLabelPos.x - sPillW / 2}
                                    y={sLabelPos.y - fs * 0.52}
                                    width={sPillW}
                                    align="center"
                                    text={sTxt}
                                    fontSize={fs}
                                    fontStyle={arcM ? 'bold' : 'italic'}
                                    fill={arcColor}
                                  />
                                </Group>

                                {/* Selected Curved Wall: dashed Chord L + Sagitta h */}
                                {isSel && (
                                  <Group>
                                    <Line
                                      points={[ends.start.x, ends.start.y, ends.end.x, ends.end.y]}
                                      stroke={arcColor}
                                      strokeWidth={Math.max(10, 1.3 / scale)}
                                      dash={[60, 40]}
                                      listening={false}
                                    />
                                    <Line
                                      points={[
                                        arc.chordMidPoint.x,
                                        arc.chordMidPoint.y,
                                        arc.midPoint.x,
                                        arc.midPoint.y,
                                      ]}
                                      stroke={arcColor}
                                      strokeWidth={Math.max(12, 1.6 / scale)}
                                      listening={false}
                                    />
                                    <Text
                                      x={arc.chordMidPoint.x - 240}
                                      y={arc.chordMidPoint.y + 30}
                                      width={480}
                                      align="center"
                                      text={`L=${Math.round(arc.chordLength)} | h=${Math.round(arc.absSagitta)}`}
                                      fontSize={Math.max(82, 9.2 / scale)}
                                      fontStyle="bold"
                                      fill={arcColor}
                                      onClick={(e) => {
                                        e.cancelBubble = true;
                                        openKeypad({
                                          kind: 'wall_arc_sagitta',
                                          wallId: wall.id,
                                          label: `Độ võng h — Tường ${wall.label} (mm)`,
                                          initialValue: Math.round(arc.absSagitta),
                                        });
                                      }}
                                    />
                                  </Group>
                                )}
                              </Group>
                            );
                          })()}

                          {/* Draggable Midpoint Arc Handle when Wall is Selected */}
                          {isSel && activeTool === 'select' && (() => {
                            const chordMid = {
                              x: (ends.start.x + ends.end.x) / 2,
                              y: (ends.start.y + ends.end.y) / 2,
                            };
                            const handlePos = arc ? arc.midPoint : chordMid;
                            return (
                              <Circle
                                x={handlePos.x}
                                y={handlePos.y}
                                radius={Math.max(55, 7 / scale)}
                                fill="#06b6d4"
                                stroke="#ffffff"
                                strokeWidth={Math.max(14, 2 / scale)}
                                draggable
                                onDragEnd={(e) => {
                                  const nx = e.target.x();
                                  const ny = e.target.y();
                                  const relX = nx - chordMid.x;
                                  const relY = ny - chordMid.y;
                                  const projSag = Math.round((relX * outN.x + relY * outN.y) / 10) * 10;
                                  setWallArcSagitta(
                                    wall.id,
                                    Math.abs(projSag) < 35 ? 0 : projSag,
                                    false
                                  );
                                }}
                                onClick={(e) => {
                                  e.cancelBubble = true;
                                }}
                              />
                            );
                          })()}

                          {/* Beams (clickable to edit in Inspector) */}
                          {wall.beams.map((b) => {
                            const bx1 = ends.start.x + u.x * b.offsetFromStart;
                            const by1 = ends.start.y + u.y * b.offsetFromStart;
                            const bx2 = bx1 + u.x * b.length;
                            const by2 = by1 + u.y * b.length;
                            const inN = { x: -outN.x * b.depth, y: -outN.y * b.depth };
                            return (
                              <Line
                                key={b.id}
                                points={[
                                  bx1,
                                  by1,
                                  bx2,
                                  by2,
                                  bx2 + inN.x,
                                  by2 + inN.y,
                                  bx1 + inN.x,
                                  by1 + inN.y,
                                ]}
                                closed
                                stroke={beamStrokeCol}
                                strokeWidth={Math.max(14, 1.8 / scale)}
                                dash={[80, 50]}
                                fill={beamFillCol}
                                onClick={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'wall', id: wall.id });
                                }}
                                onTap={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'wall', id: wall.id });
                                }}
                              />
                            );
                          })}

                          {/* Curtain Boxes (clickable to edit width/depth/length in Inspector) */}
                          {wall.curtainBoxes.map((cb) => {
                            const cx1 = ends.start.x + u.x * cb.offsetFromStart;
                            const cy1 = ends.start.y + u.y * cb.offsetFromStart;
                            const cx2 = cx1 + u.x * cb.length;
                            const cy2 = cy1 + u.y * cb.length;
                            const inN = { x: -outN.x * cb.width, y: -outN.y * cb.width };
                            return (
                              <Line
                                key={cb.id}
                                points={[
                                  cx1,
                                  cy1,
                                  cx2,
                                  cy2,
                                  cx2 + inN.x,
                                  cy2 + inN.y,
                                  cx1 + inN.x,
                                  cy1 + inN.y,
                                ]}
                                closed
                                stroke={curtainStrokeCol}
                                strokeWidth={Math.max(14, 1.8 / scale)}
                                dash={[45, 35]}
                                fill={curtainFillCol}
                                onClick={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'wall', id: wall.id });
                                }}
                                onTap={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'wall', id: wall.id });
                                }}
                              />
                            );
                          })}

                          {/* Openings (Doors & Windows — draggable along straight OR curved wall!) */}
                          {wall.openings.map((op) => {
                            const p1Info = getPointOnWall(room, wall, op.offsetFromStart);
                            const p2Info = getPointOnWall(room, wall, op.offsetFromStart + op.width);
                            const midInfo = getPointOnWall(room, wall, op.offsetFromStart + op.width / 2);
                            const ox1 = p1Info ? p1Info.point.x : ends.start.x + u.x * op.offsetFromStart;
                            const oy1 = p1Info ? p1Info.point.y : ends.start.y + u.y * op.offsetFromStart;
                            const ox2 = p2Info ? p2Info.point.x : ox1 + u.x * op.width;
                            const oy2 = p2Info ? p2Info.point.y : oy1 + u.y * op.width;
                            const localOutN = midInfo ? midInfo.outwardNormal : outN;
                            const localU = midInfo ? midInfo.tangent : u;
                            const outX = localOutN.x * wall.thickness;
                            const outY = localOutN.y * wall.thickness;
                            const opSelected = selected?.kind === 'opening' && selected.id === op.id;
                            const angleDeg = (Math.atan2(localU.y, localU.x) * 180) / Math.PI;
                            // Place opening label at Auto-Repel resolved position
                            const opPos = resolvedLabels[`op-${op.id}`] ?? {
                              x: (ox1 + ox2) / 2 - localOutN.x * 340,
                              y: (oy1 + oy2) / 2 - localOutN.y * 340,
                            };

                            return (
                              <Group
                                key={op.id}
                                draggable={activeTool === 'select'}
                                onDragEnd={(e) => {
                                  const dx = e.target.x();
                                  const dy = e.target.y();
                                  e.target.position({ x: 0, y: 0 });
                                  const deltaAlong = dx * u.x + dy * u.y;
                                  const nextOff = Math.max(
                                    0,
                                    Math.min(
                                      Math.max(0, geomLen - op.width),
                                      Math.round((op.offsetFromStart + deltaAlong) / 10) * 10
                                    )
                                  );
                                  updateOpening(wall.id, op.id, {
                                    offsetFromStart: nextOff,
                                    measuredFields: { offsetLeft: false, offsetRight: false },
                                  });
                                }}
                                onClick={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'opening', id: op.id, wallId: wall.id });
                                }}
                                onTap={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'opening', id: op.id, wallId: wall.id });
                                }}
                              >
                                <Line
                                  points={[
                                    ox1,
                                    oy1,
                                    ox2,
                                    oy2,
                                    ox2 + outX,
                                    oy2 + outY,
                                    ox1 + outX,
                                    oy1 + outY,
                                  ]}
                                  closed
                                  fill={canvasBg}
                                  stroke={
                                    opSelected
                                      ? warnAmberCol
                                      : op.type === 'door'
                                        ? doorStrokeCol
                                        : windowStrokeCol
                                  }
                                  strokeWidth={Math.max(16, 2.2 / scale)}
                                />
                                {op.type === 'door' && op.subType === 'single_swing' && (
                                  <Arc
                                    x={ox1}
                                    y={oy1}
                                    innerRadius={0}
                                    outerRadius={op.width}
                                    angle={90}
                                    rotation={angleDeg}
                                    stroke={doorStrokeCol}
                                    strokeWidth={Math.max(10, 1.2 / scale)}
                                    dash={[40, 30]}
                                  />
                                )}
                                {op.type === 'window' && (
                                  <Line
                                    points={[
                                      ox1 + outX * 0.5,
                                      oy1 + outY * 0.5,
                                      ox2 + outX * 0.5,
                                      oy2 + outY * 0.5,
                                    ]}
                                    stroke={windowStrokeCol}
                                    strokeWidth={Math.max(16, 2.2 / scale)}
                                  />
                                )}
                                {(() => {
                                  const wM = isOpeningFieldMeasured(op, 'width');
                                  const hM = isOpeningFieldMeasured(op, 'height');
                                  const sM = isOpeningFieldMeasured(op, 'sill');
                                  const allM = op.type === 'door' ? wM && hM : wM && hM && sM;
                                  return (
                                    <Text
                                      x={opPos.x - 420}
                                      y={opPos.y - 75}
                                      width={840}
                                      align="center"
                                      text={
                                        op.type === 'door'
                                          ? `${formatDimValue(op.width, wM)} • C:${formatDimValue(op.height, hM)}`
                                          : `${formatDimValue(op.width, wM)}\nC1:${formatDimValue(op.sillHeight, sM)} C2:${formatDimValue(op.height, hM)}`
                                      }
                                      fontSize={Math.max(88, 10.5 / scale)}
                                      fontStyle={allM ? 'bold' : 'italic'}
                                      opacity={allM ? 1 : unmeasuredOpacity}
                                      fill={op.type === 'door' ? doorLabelCol : windowLabelCol}
                                    />
                                  );
                                })()}
                              </Group>
                            );
                          })}
                        </Group>
                      );
                    })}

                    {/* BẰNG DIM + CẮT DIM CHUẨN TCVN (3-Tier Aligned Exterior Dims + 45° Architectural Ticks) */}
                    {cadDims &&
                      cadDims.segments.map((seg) => {
                        const midX = (seg.p1.x + seg.p2.x) / 2;
                        const midY = (seg.p1.y + seg.p2.y) / 2;
                        const extIn = 110;
                        const extOut = 65;
                        const tickHalf = 48;
                        // Unit vector along dim segment for 45° architectural ticks
                        const segDx = seg.p2.x - seg.p1.x;
                        const segDy = seg.p2.y - seg.p1.y;
                        const segLen = Math.hypot(segDx, segDy) || 1;
                        const sux = segDx / segLen;
                        const suy = segDy / segLen;
                        // 45° tick direction = normalize(u + outN)
                        const tx = (sux + seg.outN.x) * 0.7071 * tickHalf;
                        const ty = (suy + seg.outN.y) * 0.7071 * tickHalf;

                        const isDetail = seg.tier === 'detail';
                        const isOverall = seg.tier === 'overall';
                        const fs = isDetail
                          ? Math.max(86, 10 / scale)
                          : isOverall
                            ? Math.max(114, 13 / scale)
                            : Math.max(102, 11.5 / scale);
                        const lineColor = seg.isError ? '#ef4444' : dimLineCol;
                        const textColor = seg.isError
                          ? isSunlight
                            ? '#b91c1c'
                            : '#ef4444'
                          : isDetail
                            ? seg.detailKind === 'column'
                              ? detailColDimText
                              : seg.detailKind === 'wall'
                                ? detailDimText
                                : detailDoorDimText
                            : isOverall
                              ? isSunlight
                                ? '#020617'
                                : '#f8fafc'
                              : dimText;

                        const handleDimClick = (e: Konva.KonvaEventObject<MouseEvent | TouchEvent>) => {
                          e.cancelBubble = true;
                          if (seg.tier === 'detail' && seg.wallId) {
                            if ((seg.detailKind === 'door' || seg.detailKind === 'window') && seg.itemId) {
                              setSelected({ kind: 'opening', id: seg.itemId, wallId: seg.wallId });
                              openKeypad({
                                kind: 'opening_width',
                                wallId: seg.wallId,
                                itemId: seg.itemId,
                                label: `Chiều rộng ${seg.detailKind === 'door' ? 'Cửa đi' : 'Cửa sổ'} — Tường ${seg.wallLabel} (mm)`,
                                initialValue: seg.lengthMm,
                              });
                            } else if (seg.detailKind === 'column' && seg.itemId) {
                              setSelected({ kind: 'column', id: seg.itemId });
                              openKeypad({
                                kind: 'column_width',
                                itemId: seg.itemId,
                                label: `Rộng cột dọc Tường ${seg.wallLabel} (mm)`,
                                initialValue: seg.lengthMm,
                              });
                            } else if (seg.detailKind === 'wall' && seg.adjacentItemId) {
                              if (seg.adjacentItemKind === 'column') {
                                setSelected({ kind: 'column', id: seg.adjacentItemId });
                                openKeypad({
                                  kind: seg.adjacentSide === 'before_item' ? 'column_offset' : 'column_offset_right',
                                  itemId: seg.adjacentItemId,
                                  label: `Đoạn tường ${seg.adjacentSide === 'before_item' ? 'trái' : 'phải'} cột — Tường ${seg.wallLabel} (mm)`,
                                  initialValue: seg.lengthMm,
                                });
                              } else {
                                setSelected({ kind: 'opening', id: seg.adjacentItemId, wallId: seg.wallId });
                                openKeypad({
                                  kind: seg.adjacentSide === 'before_item' ? 'opening_offset' : 'opening_offset_right',
                                  wallId: seg.wallId,
                                  itemId: seg.adjacentItemId,
                                  label: `Đoạn tường ${seg.adjacentSide === 'before_item' ? 'trái' : 'phải'} cửa — Tường ${seg.wallLabel} (mm)`,
                                  initialValue: seg.lengthMm,
                                });
                              }
                            }
                          } else if (seg.tier === 'wall' && seg.wallId) {
                            const w = room.walls.find((x) => x.id === seg.wallId);
                            if (w) {
                              setSelected({ kind: 'wall', id: w.id });
                              openKeypad({
                                kind: 'wall_length',
                                wallId: w.id,
                                label: `Chiều dài Tường ${w.label} (mm)`,
                                initialValue: w.measuredTotal ?? seg.lengthMm,
                                allowLock: true,
                                locked: w.locked,
                              });
                            }
                          }
                        };

                        return (
                          <Group key={seg.id} onClick={handleDimClick} onTap={handleDimClick}>
                            {/* Main dim line */}
                            <Line
                              points={[seg.p1.x, seg.p1.y, seg.p2.x, seg.p2.y]}
                              stroke={lineColor}
                              strokeWidth={Math.max(7, (isOverall ? 1.3 : 1.0) / scale)}
                            />
                            {/* Uniform Cut Extension Lines ("Cắt dim") at p1 & p2 */}
                            <Line
                              points={[
                                seg.p1.x - seg.outN.x * extIn,
                                seg.p1.y - seg.outN.y * extIn,
                                seg.p1.x + seg.outN.x * extOut,
                                seg.p1.y + seg.outN.y * extOut,
                              ]}
                              stroke={lineColor}
                              strokeWidth={Math.max(6, 0.85 / scale)}
                              opacity={0.75}
                            />
                            <Line
                              points={[
                                seg.p2.x - seg.outN.x * extIn,
                                seg.p2.y - seg.outN.y * extIn,
                                seg.p2.x + seg.outN.x * extOut,
                                seg.p2.y + seg.outN.y * extOut,
                              ]}
                              stroke={lineColor}
                              strokeWidth={Math.max(6, 0.85 / scale)}
                              opacity={0.75}
                            />
                            {/* Crisp 45° Architectural Ticks ("Gạch chéo 45°") */}
                            <Line
                              points={[seg.p1.x - tx, seg.p1.y - ty, seg.p1.x + tx, seg.p1.y + ty]}
                              stroke={textColor}
                              strokeWidth={Math.max(12, 1.8 / scale)}
                              opacity={seg.measured ? 1 : unmeasuredOpacity}
                            />
                            <Line
                              points={[seg.p2.x - tx, seg.p2.y - ty, seg.p2.x + tx, seg.p2.y + ty]}
                              stroke={textColor}
                              strokeWidth={Math.max(12, 1.8 / scale)}
                              opacity={seg.measured ? 1 : unmeasuredOpacity}
                            />
                            {/* TCVN Text cleanly ABOVE the dim line (faded italic ~ when unmeasured!) */}
                            <Group x={midX} y={midY} rotation={seg.textRot}>
                              <Text
                                x={-600}
                                y={-fs * 1.18}
                                width={1200}
                                align="center"
                                text={seg.measured ? seg.label : `~${seg.label}`}
                                fontSize={fs}
                                fontStyle={seg.measured ? 'bold' : 'italic'}
                                opacity={seg.measured ? 1 : unmeasuredOpacity}
                                fill={textColor}
                              />
                            </Group>
                          </Group>
                        );
                      })}

                    {/* Aligned Wall Label Badges (A★, B, C, D...) cleanly outside the outermost dim tier */}
                    {cadDims &&
                      cadDims.badges.map((b) => {
                        const isSel = selected?.kind === 'wall' && selected.id === b.wallId;
                        return (
                          <Group
                            key={`badge-${b.wallId}`}
                            onClick={(e) => {
                              e.cancelBubble = true;
                              setSelected({ kind: 'wall', id: b.wallId });
                            }}
                            onTap={(e) => {
                              e.cancelBubble = true;
                              setSelected({ kind: 'wall', id: b.wallId });
                            }}
                          >
                            <Circle
                              x={b.x}
                              y={b.y}
                              radius={Math.max(110, 12.5 / scale)}
                              fill={isSel ? '#0284c7' : isSunlight ? '#000000' : '#334155'}
                              stroke={b.isDatum ? '#f59e0b' : wallStroke}
                              strokeWidth={Math.max(b.isDatum ? 16 : 8, (b.isDatum ? 2.2 : 1.2) / scale)}
                            />
                            <Text
                              x={b.x - 100}
                              y={b.y - Math.max(60, 6.5 / scale)}
                              width={200}
                              align="center"
                              text={b.isDatum ? `${b.label}★` : b.label}
                              fontSize={Math.max(102, 11 / scale)}
                              fontStyle="bold"
                              fill={b.isDatum ? '#fde68a' : '#ffffff'}
                            />
                          </Group>
                        );
                      })}

                    {/* Columns / Utility Shafts (Auto-snap flush 0mm on drag + 4-way laser rays when freestanding) */}
                    {room.columns.map((col) => {
                      const rect = getColumnWorldRect(room, col);
                      const isColSel = selected?.kind === 'column' && selected.id === col.id;
                      const rays = !col.attachedWallId ? computeColumnFourWayRays(room, col) : null;
                      const rayEntries: {
                        key: 'left' | 'right' | 'top' | 'bottom';
                        kind: 'column_ray_left' | 'column_ray_right' | 'column_ray_top' | 'column_ray_bottom';
                        label: string;
                      }[] = [
                        { key: 'left', kind: 'column_ray_left', label: 'Trái' },
                        { key: 'right', kind: 'column_ray_right', label: 'Phải' },
                        { key: 'top', kind: 'column_ray_top', label: 'Trên' },
                        { key: 'bottom', kind: 'column_ray_bottom', label: 'Dưới' },
                      ];
                      return (
                        <Group key={col.id}>
                          {/* 4-Way Laser Raycast Dims for Freestanding Column */}
                          {rays &&
                            rayEntries.map(({ key, kind, label }) => {
                              const hit = rays[key];
                              if (!hit || hit.distanceMm <= 0) return null;
                              const rPos = resolvedLabels[`ray-${col.id}-${key}`] ?? {
                                x: (hit.origin.x + hit.hit.x) / 2,
                                y: (hit.origin.y + hit.hit.y) / 2,
                              };
                              const mx = rPos.x;
                              const my = rPos.y;
                              const fs = Math.max(84, 9.5 / scale);
                              const colPosM = isColumnFieldMeasured(col, 'position');
                              const txt = formatDimValue(hit.distanceMm, colPosM);
                              const mw = Math.max(210, txt.length * fs * 0.72);
                              const mh = fs * 1.4;
                              return (
                                <Group
                                  key={`${col.id}-ray-${key}`}
                                  opacity={colPosM ? 1 : 0.48}
                                  onClick={(e) => {
                                    e.cancelBubble = true;
                                    setSelected({ kind: 'column', id: col.id });
                                    openKeypad({
                                      kind,
                                      itemId: col.id,
                                      label: `${col.label} — Bắn tia ${label} (mm)`,
                                      initialValue: hit.distanceMm,
                                    });
                                  }}
                                  onTap={(e) => {
                                    e.cancelBubble = true;
                                    setSelected({ kind: 'column', id: col.id });
                                    openKeypad({
                                      kind,
                                      itemId: col.id,
                                      label: `${col.label} — Bắn tia ${label} (mm)`,
                                      initialValue: hit.distanceMm,
                                    });
                                  }}
                                >
                                  <Line
                                    points={[hit.origin.x, hit.origin.y, hit.hit.x, hit.hit.y]}
                                    stroke={warnAmberCol}
                                    strokeWidth={Math.max(8, 1.1 / scale)}
                                    dash={[55, 35]}
                                    opacity={isColSel ? 0.95 : 0.72}
                                  />
                                  {/* Hit dot on target wall/column */}
                                  <Circle
                                    x={hit.hit.x}
                                    y={hit.hit.y}
                                    radius={Math.max(28, 3.5 / scale)}
                                    fill={warnAmberCol}
                                  />
                                  {/* Opaque pill behind ray distance */}
                                  <Rect
                                    x={mx - mw / 2}
                                    y={my - mh / 2}
                                    width={mw}
                                    height={mh}
                                    fill={canvasBg}
                                    stroke={warnAmberCol}
                                    strokeWidth={Math.max(5, 0.7 / scale)}
                                    cornerRadius={28}
                                  />
                                  <Text
                                    x={mx - mw / 2}
                                    y={my - fs * 0.52}
                                    width={mw}
                                    align="center"
                                    text={txt}
                                    fontSize={fs}
                                    fontStyle={colPosM ? 'bold' : 'italic'}
                                    fill={detailColDimText}
                                  />
                                </Group>
                              );
                            })}

                          <Group
                            x={rect.x}
                            y={rect.y}
                            draggable={activeTool === 'select'}
                            onDragEnd={(e) => {
                              const newX = e.target.x();
                              const newY = e.target.y();
                              const center = { x: newX + rect.w / 2, y: newY + rect.h / 2 };
                              const snapped = snapColumnToNearestWall(
                                room,
                                center,
                                col.width,
                                col.depth,
                                450
                              );
                              updateColumn(col.id, {
                                ...snapped,
                                measuredFields: { offsetLeft: false, offsetRight: false, position: false },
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
                            {col.shape === 'round' ? (
                              <>
                                <Circle
                                  x={rect.w / 2}
                                  y={rect.h / 2}
                                  radius={Math.max(20, rect.w / 2)}
                                  fill={col.kind === 'shaft' ? '#64748b' : '#334155'}
                                  stroke={isColSel ? '#f59e0b' : wallStroke}
                                  strokeWidth={Math.max(16, 2.2 / scale)}
                                />
                                <Line
                                  points={[rect.w * 0.15, rect.h / 2, rect.w * 0.85, rect.h / 2]}
                                  stroke={wallStroke}
                                  strokeWidth={Math.max(8, 1 / scale)}
                                  opacity={0.55}
                                />
                                <Line
                                  points={[rect.w / 2, rect.h * 0.15, rect.w / 2, rect.h * 0.85]}
                                  stroke={wallStroke}
                                  strokeWidth={Math.max(8, 1 / scale)}
                                  opacity={0.55}
                                />
                              </>
                            ) : (
                              <>
                                <Rect
                                  width={rect.w}
                                  height={rect.h}
                                  fill={col.kind === 'shaft' ? '#64748b' : '#334155'}
                                  stroke={isColSel ? '#f59e0b' : wallStroke}
                                  strokeWidth={Math.max(16, 2.2 / scale)}
                                />
                                <Line
                                  points={[0, 0, rect.w, rect.h]}
                                  stroke={wallStroke}
                                  strokeWidth={Math.max(8, 1 / scale)}
                                  opacity={0.5}
                                />
                                <Line
                                  points={[rect.w, 0, 0, rect.h]}
                                  stroke={wallStroke}
                                  strokeWidth={Math.max(8, 1 / scale)}
                                  opacity={0.5}
                                />
                              </>
                            )}
                            {(() => {
                              const cwM = isColumnFieldMeasured(col, 'width');
                              const cdM = col.shape === 'round' ? cwM : isColumnFieldMeasured(col, 'depth');
                              const colAllM = cwM && cdM;
                              const dimLabel =
                                col.shape === 'round'
                                  ? `${col.label} (Ø${formatDimValue(col.width, cwM)})`
                                  : `${col.label} (${formatDimValue(col.width, cwM)}×${formatDimValue(col.depth, cdM)})`;
                              return (
                                <Text
                                  x={(resolvedLabels[`col-lbl-${col.id}`]?.x ?? rect.x + rect.w / 2) - rect.x - (rect.w + 200) / 2}
                                  y={(resolvedLabels[`col-lbl-${col.id}`]?.y ?? rect.y + rect.h + 115) - rect.y - 60}
                                  width={rect.w + 200}
                                  align="center"
                                  text={dimLabel}
                                  fontSize={Math.max(88, 9.5 / scale)}
                                  fontStyle={colAllM ? 'bold' : 'italic'}
                                  opacity={colAllM ? 1 : unmeasuredOpacity}
                                  fill={detailColDimText}
                                />
                              );
                            })()}
                          </Group>
                        </Group>
                      );
                    })}

                    {/* Floor Levels (Cos — Auto-Repel positioned) */}
                    {room.floorLevels.map((fl) => {
                      const cosPos = resolvedLabels[`cos-${fl.id}`] ?? { x: fl.x + 260, y: fl.y };
                      return (
                        <Group
                          key={fl.id}
                          x={cosPos.x - 260}
                          y={cosPos.y}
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
                            stroke={cosGreenCol}
                            strokeWidth={Math.max(10, 1.5 / scale)}
                          />
                          <Text
                            x={110}
                            y={-60}
                            text={fl.label}
                            fontSize={Math.max(100, 11 / scale)}
                            fontStyle="bold"
                            fill={cosGreenCol}
                          />
                        </Group>
                      );
                    })}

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
                            stroke={ev.isOutOfSquare && !d.applied ? warnAmberCol : cosGreenCol}
                            strokeWidth={Math.max(12, 1.6 / scale)}
                            dash={[90, 60]}
                          />
                          <Text
                            x={(v1.x + v2.x) / 2 - 450}
                            y={(v1.y + v2.y) / 2 - 70}
                            width={900}
                            align="center"
                            text={`Chéo: ${d.measuredLength} (${ev.diffMm >= 0 ? '+' : ''}${ev.diffMm})`}
                            fontSize={Math.max(100, 11 / scale)}
                            fontStyle="bold"
                            fill={ev.isOutOfSquare && !d.applied ? warnAmberCol : cosGreenCol}
                          />
                        </Group>
                      );
                    })}

                    {/* Non-90° Corner Angle Indicators (Auto-Repel positioned) */}
                    {room.vertices.map((v, vIdx) => {
                      const deg = vertexAngles[vIdx];
                      if (deg === undefined || Math.abs(deg - 90) <= 0.2 || Math.abs(deg - 270) <= 0.2) {
                        return null;
                      }
                      const angPos = resolvedLabels[`ang-${v.id}`] ?? { x: v.x, y: v.y };
                      const fs = Math.max(85, 9.5 / scale);
                      return (
                        <Group key={`ang-${v.id}`}>
                          <Rect
                            x={angPos.x - 220}
                            y={angPos.y - fs * 0.7}
                            width={440}
                            height={fs * 1.4}
                            fill={isSunlight ? 'rgba(217,119,6,0.16)' : 'rgba(245,158,11,0.25)'}
                            stroke={warnAmberCol}
                            strokeWidth={Math.max(8, 1.0 / scale)}
                            cornerRadius={28}
                          />
                          <Text
                            x={angPos.x - 220}
                            y={angPos.y - fs * 0.5}
                            width={440}
                            align="center"
                            text={`${deg}°`}
                            fontSize={fs}
                            fontStyle="bold"
                            fill={detailColDimText}
                          />
                        </Group>
                      );
                    })}

                    {/* Room Center Ceiling Height Label (Auto-Repel positioned, faded italic ~ when unmeasured) */}
                    {room.vertices.length >= 3 && (() => {
                      const ceilM = isCeilingMeasured(room);
                      return (
                        <Text
                          x={(resolvedLabels.ceiling?.x ?? centroid.x) - 600}
                          y={(resolvedLabels.ceiling?.y ?? centroid.y) - 90}
                          width={1200}
                          align="center"
                          text={
                            room.ceilingHeight > 0
                              ? `Trần: ${formatDimValue(room.ceilingHeight, ceilM)}`
                              : 'Trần: ___'
                          }
                          fontSize={Math.max(140, 15.5 / scale)}
                          fontStyle={ceilM || room.ceilingHeight <= 0 ? 'bold' : 'italic'}
                          opacity={ceilM || room.ceilingHeight <= 0 ? 1 : unmeasuredOpacity}
                          fill={
                            room.ceilingHeight > 0
                              ? isSunlight
                                ? '#020617'
                                : '#f8fafc'
                              : isSunlight
                                ? '#b91c1c'
                                : '#ef4444'
                          }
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
                      );
                    })()}
                  </Group>

                  {/* Corner Vertex Handles: HIDDEN by default; only show 2 handles for the currently selected wall */}
                  {activeTool === 'select' &&
                    activeLayer === 'architecture' &&
                    selected?.kind === 'wall' &&
                    (() => {
                      const selWall = room.walls.find((w) => w.id === selected.id);
                      if (!selWall) return null;
                      const activeVIds = new Set([selWall.startVertexId, selWall.endVertexId]);
                      return room.vertices.map((v, vIdx) => {
                        if (!activeVIds.has(v.id)) return null;
                        return (
                          <Circle
                            key={`vh-${v.id}`}
                            x={v.x}
                            y={v.y}
                            radius={Math.max(65, 7 / scale)}
                            fill="#38bdf8"
                            stroke="#0f172a"
                            strokeWidth={Math.max(10, 1.5 / scale)}
                            opacity={0.9}
                            draggable
                            onDragEnd={(e) => {
                              let nx = Math.round(e.target.x() / 10) * 10;
                              let ny = Math.round(e.target.y() / 10) * 10;
                              const prevV =
                                room.vertices[(vIdx - 1 + room.vertices.length) % room.vertices.length];
                              const nextV = room.vertices[(vIdx + 1) % room.vertices.length];
                              if (Math.abs(nx - prevV.x) < 80) nx = prevV.x;
                              if (Math.abs(nx - nextV.x) < 80) nx = nextV.x;
                              if (Math.abs(ny - prevV.y) < 80) ny = prevV.y;
                              if (Math.abs(ny - nextV.y) < 80) ny = nextV.y;
                              moveVertex(v.id, nx, ny);
                            }}
                          />
                        );
                      });
                    })()}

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

                  {/* MEP Layer — Wall-Mounted Points (Draggable across walls or detach into room + live dims!) */}
                  {room.walls.map((wall) => {
                    const ends = getWallVertices(room, wall);
                    if (!ends) return null;
                    const wLen = getWallLengthMm(room, wall);
                    const u = getWallUnitVector(ends.start, ends.end);
                    const outN = getWallOutwardNormal(ends.start, ends.end);
                    return wall.mepPoints.map((pt) => {
                      const meta = MEP_LABELS[pt.category];
                      const mepCol = getMepColor(pt.category, isSunlight);
                      const ptInfo = getPointOnWall(room, wall, pt.offsetFromStart);
                      const localOutN = ptInfo ? ptInfo.outwardNormal : outN;
                      const mx = ptInfo
                        ? ptInfo.point.x - localOutN.x * 90
                        : ends.start.x + u.x * pt.offsetFromStart - outN.x * 90;
                      const my = ptInfo
                        ? ptInfo.point.y - localOutN.y * 90
                        : ends.start.y + u.y * pt.offsetFromStart - outN.y * 90;
                      const isMepSel =
                        selected?.kind === 'mep' && selected.id === pt.id && selected.wallId === wall.id;
                      const rightOff = Math.max(0, wLen - pt.offsetFromStart);
                      const guideOffset = 220;
                      const gx1 = ends.start.x - outN.x * guideOffset;
                      const gy1 = ends.start.y - outN.y * guideOffset;
                      const gmx = ends.start.x + u.x * pt.offsetFromStart - outN.x * guideOffset;
                      const gmy = ends.start.y + u.y * pt.offsetFromStart - outN.y * guideOffset;
                      const gx2 = ends.end.x - outN.x * guideOffset;
                      const gy2 = ends.end.y - outN.y * guideOffset;
                      const fs = Math.max(82, 9.2 / scale);
                      const mepPosM = isMepFieldMeasured(pt, 'position');
                      const mepZM = isMepFieldMeasured(pt, 'elevationZ');

                      return (
                        <Group key={pt.id}>
                          {/* Live Left / Right Distance Dims when selected */}
                          {isMepSel && (
                            <Group opacity={mepPosM ? 1 : 0.55}>
                              {pt.offsetFromStart > 0 && (
                                <Group
                                  onClick={(e) => {
                                    e.cancelBubble = true;
                                    openKeypad({
                                      kind: 'mep_offset',
                                      wallId: wall.id,
                                      itemId: pt.id,
                                      label: `MEP cách mép trái Tường ${wall.label} (mm)`,
                                      initialValue: pt.offsetFromStart,
                                    });
                                  }}
                                  onTap={(e) => {
                                    e.cancelBubble = true;
                                    openKeypad({
                                      kind: 'mep_offset',
                                      wallId: wall.id,
                                      itemId: pt.id,
                                      label: `MEP cách mép trái Tường ${wall.label} (mm)`,
                                      initialValue: pt.offsetFromStart,
                                    });
                                  }}
                                >
                                  <Line
                                    points={[gx1, gy1, gmx, gmy]}
                                    stroke={mepCol}
                                    strokeWidth={Math.max(8, 1.2 / scale)}
                                    dash={[45, 30]}
                                  />
                                  <Rect
                                    x={(gx1 + gmx) / 2 - 130}
                                    y={(gy1 + gmy) / 2 - fs * 0.7}
                                    width={260}
                                    height={fs * 1.4}
                                    fill={canvasBg}
                                    stroke={mepCol}
                                    strokeWidth={Math.max(5, 0.8 / scale)}
                                    cornerRadius={24}
                                  />
                                  <Text
                                    x={(gx1 + gmx) / 2 - 130}
                                    y={(gy1 + gmy) / 2 - fs * 0.5}
                                    width={260}
                                    align="center"
                                    text={formatDimValue(pt.offsetFromStart, mepPosM)}
                                    fontSize={fs}
                                    fontStyle={mepPosM ? 'bold' : 'italic'}
                                    fill={mepCol}
                                  />
                                </Group>
                              )}
                              {rightOff > 0 && (
                                <Group
                                  onClick={(e) => {
                                    e.cancelBubble = true;
                                    openKeypad({
                                      kind: 'mep_offset_right',
                                      wallId: wall.id,
                                      itemId: pt.id,
                                      label: `MEP cách mép phải Tường ${wall.label} (mm)`,
                                      initialValue: rightOff,
                                    });
                                  }}
                                  onTap={(e) => {
                                    e.cancelBubble = true;
                                    openKeypad({
                                      kind: 'mep_offset_right',
                                      wallId: wall.id,
                                      itemId: pt.id,
                                      label: `MEP cách mép phải Tường ${wall.label} (mm)`,
                                      initialValue: rightOff,
                                    });
                                  }}
                                >
                                  <Line
                                    points={[gmx, gmy, gx2, gy2]}
                                    stroke={mepCol}
                                    strokeWidth={Math.max(8, 1.2 / scale)}
                                    dash={[45, 30]}
                                  />
                                  <Rect
                                    x={(gmx + gx2) / 2 - 130}
                                    y={(gmy + gy2) / 2 - fs * 0.7}
                                    width={260}
                                    height={fs * 1.4}
                                    fill={canvasBg}
                                    stroke={mepCol}
                                    strokeWidth={Math.max(5, 0.8 / scale)}
                                    cornerRadius={24}
                                  />
                                  <Text
                                    x={(gmx + gx2) / 2 - 130}
                                    y={(gmy + gy2) / 2 - fs * 0.5}
                                    width={260}
                                    align="center"
                                    text={formatDimValue(rightOff, mepPosM)}
                                    fontSize={fs}
                                    fontStyle={mepPosM ? 'bold' : 'italic'}
                                    fill={mepCol}
                                  />
                                </Group>
                              )}
                            </Group>
                          )}

                          <Group
                            x={mx}
                            y={my}
                            draggable={activeTool === 'select' || activeLayer === 'mep'}
                            onDragEnd={(e) => {
                              e.cancelBubble = true;
                              const dropPt = { x: e.target.x(), y: e.target.y() };
                              const snapped = snapMepToNearestWall(room, dropPt, 450);
                              e.target.position({ x: snapped.x, y: snapped.y });
                              moveMepPoint(wall.id, pt.id, snapped);
                            }}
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
                              fill={mepCol}
                              stroke={isMepSel ? (isSunlight ? '#020617' : '#ffffff') : '#0f172a'}
                              strokeWidth={Math.max(isMepSel ? 22 : 14, (isMepSel ? 3 : 2) / scale)}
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
                            <Rect
                              x={-165}
                              y={110}
                              width={330}
                              height={Math.max(105, 11.5 / scale)}
                              fill={canvasBg}
                              stroke={mepCol}
                              strokeWidth={Math.max(5, 0.7 / scale)}
                              cornerRadius={24}
                              opacity={mepZM ? 0.96 : unmeasuredOpacity}
                            />
                            <Text
                              x={-165}
                              y={120}
                              width={330}
                              align="center"
                              text={mepZM ? `Z+${pt.elevationZ}` : `~Z+${pt.elevationZ}`}
                              fontSize={Math.max(85, 9 / scale)}
                              fontStyle={mepZM ? 'bold' : 'italic'}
                              opacity={mepZM ? 1 : unmeasuredOpacity}
                              fill={mepCol}
                            />
                          </Group>
                        </Group>
                      );
                    });
                  })}

                  {/* MEP Layer — Free Interior / Ceiling / Floor Points (Draggable + 4-way laser rays when selected!) */}
                  {(room.mepPoints || []).map((pt) => {
                    const meta = MEP_LABELS[pt.category];
                    const mepCol = getMepColor(pt.category, isSunlight);
                    const isMepSel = selected?.kind === 'mep' && selected.id === pt.id && !selected.wallId;
                    const rays = isMepSel ? computePointFourWayRays(room, { x: pt.x, y: pt.y }) : null;
                    const roomMepPosM = isMepFieldMeasured(pt, 'position');
                    const roomMepZM = isMepFieldMeasured(pt, 'elevationZ');
                    const rayEntries: {
                      key: 'left' | 'right' | 'top' | 'bottom';
                      kind: 'room_mep_ray_left' | 'room_mep_ray_right' | 'room_mep_ray_top' | 'room_mep_ray_bottom';
                      label: string;
                    }[] = [
                      { key: 'left', kind: 'room_mep_ray_left', label: 'Trái' },
                      { key: 'right', kind: 'room_mep_ray_right', label: 'Phải' },
                      { key: 'top', kind: 'room_mep_ray_top', label: 'Trên' },
                      { key: 'bottom', kind: 'room_mep_ray_bottom', label: 'Dưới' },
                    ];

                    return (
                      <Group key={pt.id}>
                        {rays &&
                          rayEntries.map(({ key, kind, label }) => {
                            const hit = rays[key];
                            if (!hit || hit.distanceMm <= 0) return null;
                            const mx = (hit.origin.x + hit.hit.x) / 2;
                            const my = (hit.origin.y + hit.hit.y) / 2;
                            const fs = Math.max(82, 9.2 / scale);
                            const txt = formatDimValue(hit.distanceMm, roomMepPosM);
                            const mw = Math.max(210, txt.length * fs * 0.72);
                            const mh = fs * 1.4;
                            return (
                              <Group
                                key={`${pt.id}-ray-${key}`}
                                opacity={roomMepPosM ? 1 : 0.55}
                                onClick={(e) => {
                                  e.cancelBubble = true;
                                  openKeypad({
                                    kind,
                                    itemId: pt.id,
                                    label: `${meta.name} — Khoảng cách tường ${label} (mm)`,
                                    initialValue: hit.distanceMm,
                                  });
                                }}
                                onTap={(e) => {
                                  e.cancelBubble = true;
                                  openKeypad({
                                    kind,
                                    itemId: pt.id,
                                    label: `${meta.name} — Khoảng cách tường ${label} (mm)`,
                                    initialValue: hit.distanceMm,
                                  });
                                }}
                              >
                                <Line
                                  points={[hit.origin.x, hit.origin.y, hit.hit.x, hit.hit.y]}
                                  stroke={mepCol}
                                  strokeWidth={Math.max(8, 1.1 / scale)}
                                  dash={[50, 35]}
                                  opacity={0.9}
                                />
                                <Circle
                                  x={hit.hit.x}
                                  y={hit.hit.y}
                                  radius={Math.max(24, 3 / scale)}
                                  fill={mepCol}
                                />
                                <Rect
                                  x={mx - mw / 2}
                                  y={my - mh / 2}
                                  width={mw}
                                  height={mh}
                                  fill={canvasBg}
                                  stroke={mepCol}
                                  strokeWidth={Math.max(5, 0.8 / scale)}
                                  cornerRadius={24}
                                />
                                <Text
                                  x={mx - mw / 2}
                                  y={my - fs * 0.52}
                                  width={mw}
                                  align="center"
                                  text={txt}
                                  fontSize={fs}
                                  fontStyle={roomMepPosM ? 'bold' : 'italic'}
                                  fill={mepCol}
                                />
                              </Group>
                            );
                          })}

                        <Group
                          x={pt.x}
                          y={pt.y}
                          draggable={activeTool === 'select' || activeLayer === 'mep'}
                          onDragEnd={(e) => {
                            e.cancelBubble = true;
                            const dropPt = { x: e.target.x(), y: e.target.y() };
                            const snapped = snapMepToNearestWall(room, dropPt, 450);
                            e.target.position({ x: snapped.x, y: snapped.y });
                            moveMepPoint(undefined, pt.id, snapped);
                          }}
                          onClick={(e) => {
                            e.cancelBubble = true;
                            setSelected({ kind: 'mep', id: pt.id });
                          }}
                          onTap={(e) => {
                            e.cancelBubble = true;
                            setSelected({ kind: 'mep', id: pt.id });
                          }}
                        >
                          {/* Dashed halo indicates free interior/ceiling/floor placement */}
                          <Circle
                            radius={Math.max(142, 15 / scale)}
                            stroke={mepCol}
                            strokeWidth={Math.max(8, 1.2 / scale)}
                            dash={[35, 25]}
                            opacity={0.85}
                          />
                          <Circle
                            radius={Math.max(105, 11 / scale)}
                            fill={mepCol}
                            stroke={isMepSel ? (isSunlight ? '#020617' : '#ffffff') : '#0f172a'}
                            strokeWidth={Math.max(isMepSel ? 22 : 14, (isMepSel ? 3 : 2) / scale)}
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
                          <Rect
                            x={-165}
                            y={125}
                            width={330}
                            height={Math.max(105, 11.5 / scale)}
                            fill={canvasBg}
                            stroke={mepCol}
                            strokeWidth={Math.max(5, 0.7 / scale)}
                            cornerRadius={24}
                            opacity={roomMepZM ? 0.96 : unmeasuredOpacity}
                          />
                          <Text
                            x={-165}
                            y={135}
                            width={330}
                            align="center"
                            text={roomMepZM ? `Z+${pt.elevationZ}` : `~Z+${pt.elevationZ}`}
                            fontSize={Math.max(85, 9 / scale)}
                            fontStyle={roomMepZM ? 'bold' : 'italic'}
                            opacity={roomMepZM ? 1 : unmeasuredOpacity}
                            fill={mepCol}
                          />
                        </Group>
                      </Group>
                    );
                  })}

                  {/* Freehand Stroke Preview */}
                  {freehandPts.length > 1 && (
                    <Line
                      points={freehandPts.flatMap((p) => [p.x, p.y])}
                      stroke={previewBlueCol}
                      strokeWidth={Math.max(24, 3 / scale)}
                      lineCap="round"
                      lineJoin="round"
                      listening={false}
                    />
                  )}

                  {/* Click-by-Click Polyline Preview */}
                  {activeTool === 'freehand' && drawSubMode === 'polyline' && (
                    <Group listening={false}>
                      {/* Alignment guide line to first vertex */}
                      {polyPts.length >= 2 && polyHover?.alignedAxis && !polyHover.nearClose && (
                        <Line
                          points={[polyPts[0].x, polyPts[0].y, polyHover.point.x, polyHover.point.y]}
                          stroke={safeGreenCol}
                          strokeWidth={Math.max(12, 1.4 / scale)}
                          dash={[60, 45]}
                          opacity={0.8}
                        />
                      )}

                      {/* Placed polyline edges (straight or curved arcs) */}
                      {polyPts.length > 1 &&
                        polyPts.slice(1).map((p, idx) => {
                          const prev = polyPts[idx];
                          const sag = polySagittas[idx] ?? 0;
                          const sampled = sampleWallArcPoints(prev, p, sag, 18);
                          return (
                            <Line
                              key={`poly-edge-${idx}`}
                              points={sampled.flatMap((pt) => [pt.x, pt.y])}
                              stroke={Math.abs(sag) >= 1 ? '#06b6d4' : previewBlueCol}
                              strokeWidth={Math.max(24, 3 / scale)}
                              lineCap="round"
                              lineJoin="round"
                            />
                          );
                        })}

                      {/* Pending 3-point arc via handle */}
                      {polyArcVia && (
                        <Circle
                          x={polyArcVia.x}
                          y={polyArcVia.y}
                          radius={Math.max(55, 6.5 / scale)}
                          fill="#06b6d4"
                          stroke="#ffffff"
                          strokeWidth={Math.max(14, 2 / scale)}
                        />
                      )}

                      {/* Length labels on placed segments */}
                      {polyPts.slice(1).map((p, idx) => {
                        const prev = polyPts[idx];
                        const sag = polySagittas[idx] ?? 0;
                        const arcPreview = computeWallArcGeometry(prev, p, sag);
                        const segLen = arcPreview ? Math.round(arcPreview.arcLength) : distanceMm(prev, p);
                        if (segLen < 100) return null;
                        const mid = arcPreview ? arcPreview.midPoint : { x: (prev.x + p.x) / 2, y: (prev.y + p.y) / 2 };
                        return (
                          <Text
                            key={`poly-len-${idx}`}
                            x={mid.x - 320}
                            y={mid.y - Math.max(140, 16 / scale)}
                            width={640}
                            align="center"
                            text={arcPreview ? `R${Math.round(arcPreview.radius)} • S=${segLen}` : `${segLen}`}
                            fontSize={Math.max(95, 11 / scale)}
                            fontStyle="bold"
                            fill={arcPreview ? '#06b6d4' : previewLabelCol}
                          />
                        );
                      })}

                      {/* Rubber-band preview segment from last point to cursor (straight or 3-pt arc) */}
                      {polyPts.length > 0 && polyHover && (() => {
                        const last = polyPts[polyPts.length - 1];
                        const hoverPt = polyHover.point;
                        const previewSag =
                          polySegmentMode === 'arc' && polyArcVia
                            ? computeArcSagittaFromThreePoints(last, polyArcVia, hoverPt)
                            : 0;
                        const previewArc = computeWallArcGeometry(last, hoverPt, previewSag);
                        const previewPts = previewArc
                          ? sampleWallArcPoints(last, hoverPt, previewSag, 18)
                          : [last, hoverPt];
                        const segLen = previewArc ? Math.round(previewArc.arcLength) : distanceMm(last, hoverPt);
                        const mid = previewArc
                          ? previewArc.midPoint
                          : { x: (last.x + hoverPt.x) / 2, y: (last.y + hoverPt.y) / 2 };
                        const previewCol = polyHover.nearClose
                          ? safeGreenCol
                          : previewArc
                            ? '#06b6d4'
                            : previewBlueCol;
                        return (
                          <Group>
                            <Line
                              points={previewPts.flatMap((pt) => [pt.x, pt.y])}
                              stroke={previewCol}
                              strokeWidth={Math.max(20, 2.5 / scale)}
                              dash={[70, 50]}
                            />
                            {segLen >= 50 && (
                              <Text
                                x={mid.x - 380}
                                y={mid.y - Math.max(150, 18 / scale)}
                                width={760}
                                align="center"
                                text={
                                  previewArc
                                    ? `R${Math.round(previewArc.radius)} • S=${segLen} mm`
                                    : `${segLen} mm`
                                }
                                fontSize={Math.max(105, 12 / scale)}
                                fontStyle="bold"
                                fill={previewCol}
                              />
                            )}
                          </Group>
                        );
                      })()}

                      {/* Placed vertices */}
                      {polyPts.map((p, idx) => {
                        const isFirstClosable = idx === 0 && polyPts.length >= 3;
                        const isCloseHot = isFirstClosable && polyHover?.nearClose;
                        return (
                          <Group key={`poly-v-${idx}`} x={p.x} y={p.y}>
                            {isFirstClosable && (
                              <Circle
                                radius={Math.max(110, (isCloseHot ? 18 : 13) / scale)}
                                stroke={safeGreenCol}
                                strokeWidth={Math.max(16, 2 / scale)}
                                fill={isCloseHot ? 'rgba(4,120,87,0.25)' : 'rgba(4,120,87,0.12)'}
                              />
                            )}
                            <Circle
                              radius={Math.max(55, 6 / scale)}
                              fill={isFirstClosable ? safeGreenCol : previewBlueCol}
                              stroke="#ffffff"
                              strokeWidth={Math.max(12, 1.5 / scale)}
                            />
                            {isCloseHot && (
                              <Text
                                x={-260}
                                y={-Math.max(220, 26 / scale)}
                                width={520}
                                align="center"
                                text="Khép kín"
                                fontSize={Math.max(100, 12 / scale)}
                                fontStyle="bold"
                                fill={safeGreenCol}
                              />
                            )}
                          </Group>
                        );
                      })}

                      {/* Starting cursor dot before first click */}
                      {polyPts.length === 0 && polyHover && (
                        <Circle
                          x={polyHover.point.x}
                          y={polyHover.point.y}
                          radius={Math.max(55, 6 / scale)}
                          stroke={previewBlueCol}
                          strokeWidth={Math.max(14, 1.8 / scale)}
                          fill="rgba(3,105,161,0.22)"
                        />
                      )}
                    </Group>
                  )}

                  {/* S-Pen / Apple Pencil Hover Preview Reticle (imperative, 0 React re-renders!) */}
                  <Group ref={penHoverGroupRef} visible={false} listening={false}>
                    <Circle
                      radius={Math.max(70, 8 / scale)}
                      stroke={previewBlueCol}
                      strokeWidth={Math.max(10, 1.2 / scale)}
                    />
                    <Text
                      ref={penHoverTextRef}
                      x={100}
                      y={-80}
                      text=""
                      fontSize={Math.max(95, 10 / scale)}
                      fill={previewBlueCol}
                    />
                  </Group>
                </Layer>
              </Stage>
            </div>
          )}
        </div>
        </div>
      </div>

      {/* Split-View Right Inspector Panel (Tablet Landscape / Desktop >= 1024px) */}
      <aside
        className="hidden w-72 shrink-0 overflow-y-auto border-l lg:block xl:w-80"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
      >
        <InspectorPanel />
      </aside>

      {/* Mobile Portrait Bottom Inspector Drawer (< 1024px when an element is selected) */}
      {selected && (
        <div
          data-testid="mobile-inspector-drawer"
          className="fixed inset-x-0 bottom-[52px] z-40 max-h-[46vh] overflow-y-auto rounded-t-2xl border-t shadow-2xl lg:hidden"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          <div className="sticky top-0 z-10 flex items-center justify-between border-b px-3 py-1.5" style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}>
            <span className="text-xs font-bold opacity-75">Thuộc tính đối tượng</span>
            <button
              type="button"
              onClick={() => setSelected(null)}
              className="flex h-8 w-8 items-center justify-center rounded-lg border"
              style={{ borderColor: 'var(--border-color)' }}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <InspectorPanel />
        </div>
      )}
    </div>
  );
};
