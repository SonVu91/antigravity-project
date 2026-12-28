import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Arc, Circle, Group, Layer, Line, Rect, Stage, Text } from 'react-konva';
import type Konva from 'konva';
import {
  Box,
  ChevronDown,
  ChevronUp,
  Compass,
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
  computeColumnFourWayRays,
  computeOuterWallQuad,
  computeRoomCentroid,
  computeSafeInnerRect90,
  computeVertexAnglesDeg,
  computeWallDetailSegments,
  distanceMm,
  freehandToPolygon,
  getBoundingBox,
  getCadDimTextRotationDeg,
  getColumnWorldRect,
  getRoomForDisplayMode,
  getWallLengthMm,
  getWallOutwardNormal,
  getWallUnitVector,
  getWallVertices,
  snapColumnToNearestWall,
  type Point2D,
} from '../../core/geometry';
import { resolveLabelCollisions, type LabelBoxInput } from '../../core/labelLayout';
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
  const moveVertex = useSurveyStore((s) => s.moveVertex);
  const addOpening = useSurveyStore((s) => s.addOpening);
  const updateOpening = useSurveyStore((s) => s.updateOpening);
  const addColumn = useSurveyStore((s) => s.addColumn);
  const updateColumn = useSurveyStore((s) => s.updateColumn);
  const addBeam = useSurveyStore((s) => s.addBeam);
  const addCurtainBox = useSurveyStore((s) => s.addCurtainBox);
  const addFloorLevel = useSurveyStore((s) => s.addFloorLevel);
  const addDiagonal = useSurveyStore((s) => s.addDiagonal);
  const addMepPoint = useSurveyStore((s) => s.addMepPoint);
  const updateMepPoint = useSurveyStore((s) => s.updateMepPoint);

  const containerRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<Konva.Stage>(null);

  const [size, setSize] = useState({ width: 0, height: 0 });
  const [scale, setScale] = useState(0.09); // px per mm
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
    // Extra padding for 2-layer dims + outer A,B,C,D badges
    const padMm = 1650;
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
    if (palmRejection && e.pointerType === 'touch') return;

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
  const canvasBg = isSunlight ? '#ffffff' : '#0b1120';
  const archOpacity = activeLayer === 'mep' ? 0.3 : 1;
  const wallFill = isSunlight ? '#1e293b' : '#475569';
  const wallStroke = isSunlight ? '#000000' : '#e2e8f0';
  const dimLineCol = isSunlight ? '#334155' : '#64748b';
  const dimText = isSunlight ? '#000000' : '#e2e8f0';
  const detailDimText = isSunlight ? '#0369a1' : '#7dd3fc';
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

  // Two-pass Deterministic Auto-Repel Label Layout:
  // Pass 1: Interior labels (stay inside room, repel from columns)
  // Pass 2: Outer dims, wall badges & CAD Leader Callouts (Room BBox is a HARD FORBIDDEN ZONE -> never enters room!)
  const { resolvedLabels, leaderWallIds } = useMemo(() => {
    if (!room) {
      return {
        resolvedLabels: {} as Record<string, { x: number; y: number }>,
        leaderWallIds: new Set<string>(),
      };
    }

    const innerItems: LabelBoxInput[] = [];
    const outerItems: LabelBoxInput[] = [];
    const leaders = new Set<string>();
    const roomBox = getBoundingBox(room.vertices);

    // --- PASS 1: INTERIOR LABELS ---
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

    // --- PASS 2: OUTER LABELS (with HARD FORBIDDEN ZONE covering the entire room interior!) ---
    if (room.vertices.length >= 3) {
      outerItems.push({
        id: 'forbidden-room-interior',
        x: (roomBox.minX + roomBox.maxX) / 2,
        y: (roomBox.minY + roomBox.maxY) / 2,
        width: roomBox.width + 260,
        height: roomBox.height + 260,
        priority: 200,
        fixed: true,
      });
    }

    for (const wall of room.walls) {
      const ends = getWallVertices(room, wall);
      if (!ends) continue;
      const geomLen = getWallLengthMm(room, wall);
      const outN = getWallOutwardNormal(ends.start, ends.end);
      const u = getWallUnitVector(ends.start, ends.end);
      const rotRad = (getCadDimTextRotationDeg(u.x, u.y) * Math.PI) / 180;
      const absCos = Math.abs(Math.cos(rotRad));
      const absSin = Math.abs(Math.sin(rotRad));

      const detailSegs = computeWallDetailSegments(room, wall);
      const hasDetail = detailSegs.length > 1;
      const dimDetailOff = wall.thickness + 300;
      const dimTotalOff = wall.thickness + (hasDetail ? 660 : 380);
      const labelOuterOff = dimTotalOff + 340;

      const diff = (wall.measuredTotal ?? geomLen) - geomLen;
      const totalStr =
        diff !== 0
          ? `${geomLen} [Đo: ${wall.measuredTotal} | ${diff > 0 ? '+' : ''}${diff}]`
          : `${geomLen}`;
      const rawW = Math.max(380, totalStr.length * 75);
      const rawH = 175;
      const dMidX = (ends.start.x + ends.end.x) / 2 + outN.x * dimTotalOff;
      const dMidY = (ends.start.y + ends.end.y) / 2 + outN.y * dimTotalOff;

      // Detect cramped or recessed alcove walls -> pull out with a clean CAD Leader Callout!
      const isInsideBBox =
        dMidX > roomBox.minX - 60 &&
        dMidX < roomBox.maxX + 60 &&
        dMidY > roomBox.minY - 60 &&
        dMidY < roomBox.maxY + 60;
      const tooLongForWall = rawW > geomLen * 0.92;

      if (isInsideBBox || tooLongForWall) {
        leaders.add(wall.id);
        // Project landing point cleanly outside the nearest exterior side of roomBox
        const distTop = Math.abs(dMidY - roomBox.minY);
        const distBot = Math.abs(roomBox.maxY - dMidY);
        const distLeft = Math.abs(dMidX - roomBox.minX);
        const distRight = Math.abs(roomBox.maxX - dMidX);
        const minSide = Math.min(distTop, distBot, distLeft, distRight);

        const leaderText = `[${wall.label}] ${totalStr}`;
        const lw = Math.max(460, leaderText.length * 74);
        const lh = 190;
        let lx = dMidX;
        let ly = dMidY;
        const padOut = 920;

        if (minSide === distRight) {
          lx = roomBox.maxX + padOut + lw / 2;
          ly = dMidY;
        } else if (minSide === distLeft) {
          lx = roomBox.minX - padOut - lw / 2;
          ly = dMidY;
        } else if (minSide === distBot) {
          lx = dMidX;
          ly = roomBox.maxY + padOut;
        } else {
          lx = dMidX;
          ly = roomBox.minY - padOut;
        }

        outerItems.push({
          id: `leader-${wall.id}`,
          x: lx,
          y: ly,
          width: lw,
          height: lh,
          priority: 72,
        });
      } else {
        const aabbW = rawW * absCos + rawH * absSin;
        const aabbH = rawW * absSin + rawH * absCos;
        outerItems.push({
          id: `dim-tot-${wall.id}`,
          x: dMidX,
          y: dMidY,
          width: aabbW,
          height: aabbH,
          priority: 85,
        });

        outerItems.push({
          id: `wbadge-${wall.id}`,
          x: (ends.start.x + ends.end.x) / 2 + outN.x * labelOuterOff,
          y: (ends.start.y + ends.end.y) / 2 + outN.y * labelOuterOff,
          width: 260,
          height: 260,
          priority: 65,
        });
      }

      if (hasDetail) {
        detailSegs.forEach((seg, sIdx) => {
          const mx = ends.start.x + u.x * ((seg.start + seg.end) / 2) + outN.x * dimDetailOff;
          const my = ends.start.y + u.y * ((seg.start + seg.end) / 2) + outN.y * dimDetailOff;
          const dw = Math.max(200, String(seg.length).length * 68);
          const dh = 140;
          outerItems.push({
            id: `dim-det-${wall.id}-${sIdx}`,
            x: mx,
            y: my,
            width: dw * absCos + dh * absSin,
            height: dw * absSin + dh * absCos,
            priority: 78,
          });
        });
      }
    }

    const innerResolved = resolveLabelCollisions(innerItems, 40);
    const outerResolved = resolveLabelCollisions(outerItems, 50);
    return {
      resolvedLabels: { ...innerResolved, ...outerResolved },
      leaderWallIds: leaders,
    };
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
                      className={`flex min-h-[38px] items-center gap-1 rounded-xl border px-2.5 text-xs font-bold ${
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
          <div className="pointer-events-none absolute bottom-3 left-1/2 z-20 -translate-x-1/2 whitespace-nowrap rounded-full bg-sky-600/95 px-4 py-1.5 text-xs font-semibold text-white shadow-lg">
            {activeTool === 'freehand' && 'Vẽ 1 nét bao quanh phòng — thả tay sẽ tự nắn vuông 90°'}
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
          onTouchMove={handleTouchMove}
          onTouchEnd={handleTouchEnd}
          className="relative min-h-0 min-w-0 flex-1 overflow-hidden touch-none"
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
                onWheel={handleWheel}
              >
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

                  {/* Safe 90° Inscribed Box Preview (shown automatically whenever room has a non-90° corner!) */}
                  {safeBox90 && (
                    <Group opacity={archOpacity}>
                      <Rect
                        x={safeBox90.x}
                        y={safeBox90.y}
                        width={safeBox90.width}
                        height={safeBox90.height}
                        stroke="#22c55e"
                        strokeWidth={Math.max(12, 1.5 / scale)}
                        dash={[75, 50]}
                        fill="rgba(34,197,94,0.06)"
                      />
                      <Text
                        x={safeBox90.x + 80}
                        y={safeBox90.y + 70}
                        text={`Khung 90° an toàn: ${safeBox90.width} × ${safeBox90.height}`}
                        fontSize={Math.max(85, 9.5 / scale)}
                        fontStyle="bold"
                        fill="#22c55e"
                      />
                    </Group>
                  )}

                  {/* Architecture Group */}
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

                      // Detail dim chain (breaks at doors, windows, attached columns)
                      const detailSegs = computeWallDetailSegments(room, wall);
                      const hasDetail = detailSegs.length > 1;

                      // 2-Layer Dim Offsets OUTSIDE the wall:
                      // Layer 1 (Detail): wall.thickness + 300
                      // Layer 2 (Total):  wall.thickness + (hasDetail ? 660 : 380)
                      // Wall Label (A,B,C,D): placed cleanly OUTSIDE Layer 2 (+340) -> ZERO OVERLAP!
                      const dimDetailOff = wall.thickness + 300;
                      const dimTotalOff = wall.thickness + (hasDetail ? 660 : 380);
                      const labelOuterOff = dimTotalOff + 340;

                      const dStart = {
                        x: ends.start.x + outN.x * dimTotalOff,
                        y: ends.start.y + outN.y * dimTotalOff,
                      };
                      const dEnd = {
                        x: ends.end.x + outN.x * dimTotalOff,
                        y: ends.end.y + outN.y * dimTotalOff,
                      };
                      const dMid = { x: (dStart.x + dEnd.x) / 2, y: (dStart.y + dEnd.y) / 2 };

                      const labelPos = {
                        x: (ends.start.x + ends.end.x) / 2 + outN.x * labelOuterOff,
                        y: (ends.start.y + ends.end.y) / 2 + outN.y * labelOuterOff,
                      };

                      const totalLabelStr =
                        diff !== 0
                          ? `${geomLen} [Đo: ${wall.measuredTotal} | ${diff > 0 ? '+' : ''}${diff}]`
                          : `${geomLen}${wall.locked ? ' 🔒' : ''}`;
                      const fontSizeTotal = Math.max(110, 12.5 / scale);
                      const totalMaskW = Math.max(420, totalLabelStr.length * fontSizeTotal * 0.62);
                      const totalMaskH = fontSizeTotal * 1.45;
                      const isDatumWall = wall.id === datumWallId;
                      // TCVN / ISO AutoCAD standard angle in [-90°, +90°): vertical walls read bottom-to-top (-90°), slanted walls follow wall angle
                      const dimTextRot = getCadDimTextRotationDeg(u.x, u.y);
                      const resolvedTotalPos = resolvedLabels[`dim-tot-${wall.id}`] ?? dMid;
                      const resolvedBadgePos = resolvedLabels[`wbadge-${wall.id}`] ?? labelPos;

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
                                stroke="#a855f7"
                                strokeWidth={Math.max(14, 1.8 / scale)}
                                dash={[80, 50]}
                                fill="rgba(168,85,247,0.14)"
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
                                stroke="#06b6d4"
                                strokeWidth={Math.max(14, 1.8 / scale)}
                                dash={[45, 35]}
                                fill="rgba(6,182,212,0.16)"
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

                          {/* Openings (Doors & Windows — draggable along wall!) */}
                          {wall.openings.map((op) => {
                            const ox1 = ends.start.x + u.x * op.offsetFromStart;
                            const oy1 = ends.start.y + u.y * op.offsetFromStart;
                            const ox2 = ox1 + u.x * op.width;
                            const oy2 = oy1 + u.y * op.width;
                            const outX = outN.x * wall.thickness;
                            const outY = outN.y * wall.thickness;
                            const opSelected = selected?.kind === 'opening' && selected.id === op.id;
                            const angleDeg = (Math.atan2(u.y, u.x) * 180) / Math.PI;
                            // Place opening label at Auto-Repel resolved position
                            const opPos = resolvedLabels[`op-${op.id}`] ?? {
                              x: (ox1 + ox2) / 2 - outN.x * 340,
                              y: (oy1 + oy2) / 2 - outN.y * 340,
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
                                  updateOpening(wall.id, op.id, { offsetFromStart: nextOff });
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
                                      ? '#f59e0b'
                                      : op.type === 'door'
                                        ? '#3b82f6'
                                        : '#06b6d4'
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
                                    stroke="#3b82f6"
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
                                    stroke="#06b6d4"
                                    strokeWidth={Math.max(16, 2.2 / scale)}
                                  />
                                )}
                                <Text
                                  x={opPos.x - 420}
                                  y={opPos.y - 75}
                                  width={840}
                                  align="center"
                                  text={
                                    op.type === 'door'
                                      ? `${op.width} • C:${op.height}`
                                      : `${op.width}\nC1:${op.sillHeight} C2:${op.height}`
                                  }
                                  fontSize={Math.max(88, 10.5 / scale)}
                                  fontStyle="bold"
                                  fill={op.type === 'door' ? '#60a5fa' : '#22d3ee'}
                                />
                              </Group>
                            );
                          })}

                          {/* LAYER 1: Inner Detail Dimension Chain (when openings or attached columns exist) */}
                          {hasDetail && (
                            <Group>
                              <Line
                                points={[
                                  ends.start.x + outN.x * dimDetailOff,
                                  ends.start.y + outN.y * dimDetailOff,
                                  ends.end.x + outN.x * dimDetailOff,
                                  ends.end.y + outN.y * dimDetailOff,
                                ]}
                                stroke={dimLineCol}
                                strokeWidth={Math.max(6, 0.9 / scale)}
                              />
                              {detailSegs.map((seg, sIdx) => {
                                const sx = ends.start.x + u.x * seg.start + outN.x * dimDetailOff;
                                const sy = ends.start.y + u.y * seg.start + outN.y * dimDetailOff;
                                const ex = ends.start.x + u.x * seg.end + outN.x * dimDetailOff;
                                const ey = ends.start.y + u.y * seg.end + outN.y * dimDetailOff;
                                const detPos = resolvedLabels[`dim-det-${wall.id}-${sIdx}`] ?? { x: (sx + ex) / 2, y: (sy + ey) / 2 };
                                const mx = detPos.x;
                                const my = detPos.y;
                                const fs = Math.max(85, 10 / scale);
                                const txt = String(seg.length);
                                const mw = Math.max(200, txt.length * fs * 0.72);
                                const mh = fs * 1.35;
                                return (
                                  <Group key={`${wall.id}-det-${sIdx}`}>
                                    {/* Tick mark at segment start */}
                                    <Line
                                      points={[
                                        sx - outN.x * 70,
                                        sy - outN.y * 70,
                                        sx + outN.x * 70,
                                        sy + outN.y * 70,
                                      ]}
                                      stroke={dimLineCol}
                                      strokeWidth={Math.max(8, 1.1 / scale)}
                                    />
                                    {/* Rotated CAD-standard Detail Dim Pill — CLICKABLE to edit opening/column/gap directly! */}
                                    <Group
                                      x={mx}
                                      y={my}
                                      rotation={dimTextRot}
                                      onClick={(e) => {
                                        e.cancelBubble = true;
                                        if ((seg.kind === 'door' || seg.kind === 'window') && seg.itemId) {
                                          setSelected({ kind: 'opening', id: seg.itemId, wallId: wall.id });
                                          openKeypad({
                                            kind: 'opening_width',
                                            wallId: wall.id,
                                            itemId: seg.itemId,
                                            label: `Chiều rộng ${seg.kind === 'door' ? 'Cửa đi' : 'Cửa sổ'} — Tường ${wall.label} (mm)`,
                                            initialValue: seg.length,
                                          });
                                        } else if (seg.kind === 'column' && seg.itemId) {
                                          setSelected({ kind: 'column', id: seg.itemId });
                                          openKeypad({
                                            kind: 'column_width',
                                            itemId: seg.itemId,
                                            label: `Rộng cột dọc Tường ${wall.label} (mm)`,
                                            initialValue: seg.length,
                                          });
                                        } else if (seg.kind === 'wall' && seg.adjacentItemId) {
                                          if (seg.adjacentItemKind === 'column') {
                                            setSelected({ kind: 'column', id: seg.adjacentItemId });
                                            openKeypad({
                                              kind: seg.adjacentSide === 'before_item' ? 'column_offset' : 'column_offset_right',
                                              itemId: seg.adjacentItemId,
                                              label: `Đoạn tường ${seg.adjacentSide === 'before_item' ? 'trái' : 'phải'} cột — Tường ${wall.label} (mm)`,
                                              initialValue: seg.length,
                                            });
                                          } else {
                                            setSelected({ kind: 'opening', id: seg.adjacentItemId, wallId: wall.id });
                                            openKeypad({
                                              kind: seg.adjacentSide === 'before_item' ? 'opening_offset' : 'opening_offset_right',
                                              wallId: wall.id,
                                              itemId: seg.adjacentItemId,
                                              label: `Đoạn tường ${seg.adjacentSide === 'before_item' ? 'trái' : 'phải'} cửa — Tường ${wall.label} (mm)`,
                                              initialValue: seg.length,
                                            });
                                          }
                                        }
                                      }}
                                      onTap={(e) => {
                                        e.cancelBubble = true;
                                        if ((seg.kind === 'door' || seg.kind === 'window') && seg.itemId) {
                                          setSelected({ kind: 'opening', id: seg.itemId, wallId: wall.id });
                                          openKeypad({
                                            kind: 'opening_width',
                                            wallId: wall.id,
                                            itemId: seg.itemId,
                                            label: `Chiều rộng ${seg.kind === 'door' ? 'Cửa đi' : 'Cửa sổ'} — Tường ${wall.label} (mm)`,
                                            initialValue: seg.length,
                                          });
                                        } else if (seg.kind === 'column' && seg.itemId) {
                                          setSelected({ kind: 'column', id: seg.itemId });
                                          openKeypad({
                                            kind: 'column_width',
                                            itemId: seg.itemId,
                                            label: `Rộng cột dọc Tường ${wall.label} (mm)`,
                                            initialValue: seg.length,
                                          });
                                        } else if (seg.kind === 'wall' && seg.adjacentItemId) {
                                          if (seg.adjacentItemKind === 'column') {
                                            setSelected({ kind: 'column', id: seg.adjacentItemId });
                                            openKeypad({
                                              kind: seg.adjacentSide === 'before_item' ? 'column_offset' : 'column_offset_right',
                                              itemId: seg.adjacentItemId,
                                              label: `Đoạn tường ${seg.adjacentSide === 'before_item' ? 'trái' : 'phải'} cột — Tường ${wall.label} (mm)`,
                                              initialValue: seg.length,
                                            });
                                          } else {
                                            setSelected({ kind: 'opening', id: seg.adjacentItemId, wallId: wall.id });
                                            openKeypad({
                                              kind: seg.adjacentSide === 'before_item' ? 'opening_offset' : 'opening_offset_right',
                                              wallId: wall.id,
                                              itemId: seg.adjacentItemId,
                                              label: `Đoạn tường ${seg.adjacentSide === 'before_item' ? 'trái' : 'phải'} cửa — Tường ${wall.label} (mm)`,
                                              initialValue: seg.length,
                                            });
                                          }
                                        }
                                      }}
                                    >
                                      <Rect
                                        x={-mw / 2}
                                        y={-mh / 2}
                                        width={mw}
                                        height={mh}
                                        fill={canvasBg}
                                        cornerRadius={25}
                                      />
                                      <Text
                                        x={-mw / 2}
                                        y={-fs * 0.52}
                                        width={mw}
                                        align="center"
                                        text={txt}
                                        fontSize={fs}
                                        fontStyle="bold"
                                        fill={
                                          seg.kind === 'column'
                                            ? '#fbbf24'
                                            : seg.kind === 'wall'
                                              ? detailDimText
                                              : '#38bdf8'
                                        }
                                      />
                                    </Group>
                                  </Group>
                                );
                              })}
                            </Group>
                          )}

                          {/* LAYER 2: Outer Total Dimension Line + Masked Text */}
                          <Line
                            points={[dStart.x, dStart.y, dEnd.x, dEnd.y]}
                            stroke={Math.abs(diff) > 5 ? '#ef4444' : dimLineCol}
                            strokeWidth={Math.max(8, 1.2 / scale)}
                          />
                          <Line
                            points={[
                              ends.start.x + outN.x * wall.thickness,
                              ends.start.y + outN.y * wall.thickness,
                              dStart.x + outN.x * 60,
                              dStart.y + outN.y * 60,
                            ]}
                            stroke={dimLineCol}
                            strokeWidth={Math.max(6, 0.8 / scale)}
                            opacity={0.55}
                          />
                          <Line
                            points={[
                              ends.end.x + outN.x * wall.thickness,
                              ends.end.y + outN.y * wall.thickness,
                              dEnd.x + outN.x * 60,
                              dEnd.y + outN.y * 60,
                            ]}
                            stroke={dimLineCol}
                            strokeWidth={Math.max(6, 0.8 / scale)}
                            opacity={0.55}
                          />
                          {/* LAYER 2: Either CAD Leader Callout (for short/alcove walls) OR Inline Rotated Dim + Badge */}
                          {leaderWallIds.has(wall.id) ? (
                            (() => {
                              const leaderPos = resolvedLabels[`leader-${wall.id}`] ?? dMid;
                              const leaderText = `[${isDatumWall ? `${wall.label}★` : wall.label}] ${totalLabelStr}`;
                              const lw = Math.max(460, leaderText.length * fontSizeTotal * 0.62);
                              const lh = fontSizeTotal * 1.5;
                              const accentStroke = Math.abs(diff) > 5 ? '#ef4444' : isDatumWall ? '#f59e0b' : '#38bdf8';
                              return (
                                <Group
                                  onClick={(e) => handleWallTap(wall.id, idx, e)}
                                  onTap={(e) => handleWallTap(wall.id, idx, e)}
                                >
                                  {/* Origin dot on dim line */}
                                  <Circle
                                    x={dMid.x}
                                    y={dMid.y}
                                    radius={Math.max(28, 3.2 / scale)}
                                    fill={accentStroke}
                                  />
                                  {/* Leader line from dim midpoint out to clear exterior landing */}
                                  <Line
                                    points={[dMid.x, dMid.y, leaderPos.x, leaderPos.y]}
                                    stroke={accentStroke}
                                    strokeWidth={Math.max(8, 1.1 / scale)}
                                    dash={[45, 30]}
                                  />
                                  {/* Horizontal readable callout pill outside the room */}
                                  <Rect
                                    x={leaderPos.x - lw / 2}
                                    y={leaderPos.y - lh / 2}
                                    width={lw}
                                    height={lh}
                                    fill={canvasBg}
                                    stroke={accentStroke}
                                    strokeWidth={Math.max(10, 1.3 / scale)}
                                    cornerRadius={35}
                                  />
                                  <Text
                                    x={leaderPos.x - lw / 2}
                                    y={leaderPos.y - fontSizeTotal * 0.52}
                                    width={lw}
                                    align="center"
                                    text={leaderText}
                                    fontSize={fontSizeTotal}
                                    fontStyle="bold"
                                    fill={Math.abs(diff) > 5 ? '#ef4444' : dimText}
                                  />
                                </Group>
                              );
                            })()
                          ) : (
                            <>
                              {/* Rotated TCVN CAD Total Dim Pill (Auto-Repel positioned) */}
                              <Group
                                x={resolvedTotalPos.x}
                                y={resolvedTotalPos.y}
                                rotation={dimTextRot}
                                onClick={(e) => handleWallTap(wall.id, idx, e)}
                                onTap={(e) => handleWallTap(wall.id, idx, e)}
                              >
                                <Rect
                                  x={-totalMaskW / 2}
                                  y={-totalMaskH / 2}
                                  width={totalMaskW}
                                  height={totalMaskH}
                                  fill={canvasBg}
                                  cornerRadius={30}
                                />
                                <Text
                                  x={-totalMaskW / 2}
                                  y={-fontSizeTotal * 0.52}
                                  width={totalMaskW}
                                  align="center"
                                  text={totalLabelStr}
                                  fontSize={fontSizeTotal}
                                  fontStyle="bold"
                                  fill={Math.abs(diff) > 5 ? '#ef4444' : dimText}
                                />
                              </Group>

                              {/* Wall Label Badge (A, B, C, D) OUTSIDE Total Dim */}
                              <Group
                                onClick={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'wall', id: wall.id });
                                }}
                                onTap={(e) => {
                                  e.cancelBubble = true;
                                  setSelected({ kind: 'wall', id: wall.id });
                                }}
                              >
                                <Circle
                                  x={resolvedBadgePos.x}
                                  y={resolvedBadgePos.y}
                                  radius={Math.max(115, 13 / scale)}
                                  fill={isSel ? '#0284c7' : isSunlight ? '#000000' : '#334155'}
                                  stroke={isDatumWall ? '#f59e0b' : wallStroke}
                                  strokeWidth={Math.max(isDatumWall ? 16 : 8, (isDatumWall ? 2.2 : 1.2) / scale)}
                                />
                                <Text
                                  x={resolvedBadgePos.x - 100}
                                  y={resolvedBadgePos.y - Math.max(62, 6.8 / scale)}
                                  width={200}
                                  align="center"
                                  text={isDatumWall ? `${wall.label}★` : wall.label}
                                  fontSize={Math.max(105, 11.5 / scale)}
                                  fontStyle="bold"
                                  fill={isDatumWall ? '#fde68a' : '#ffffff'}
                                />
                              </Group>
                            </>
                          )}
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
                              const txt = String(hit.distanceMm);
                              const mw = Math.max(210, txt.length * fs * 0.72);
                              const mh = fs * 1.4;
                              return (
                                <Group
                                  key={`${col.id}-ray-${key}`}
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
                                    stroke="#f59e0b"
                                    strokeWidth={Math.max(8, 1.1 / scale)}
                                    dash={[55, 35]}
                                    opacity={isColSel ? 0.95 : 0.65}
                                  />
                                  {/* Hit dot on target wall/column */}
                                  <Circle
                                    x={hit.hit.x}
                                    y={hit.hit.y}
                                    radius={Math.max(28, 3.5 / scale)}
                                    fill="#f59e0b"
                                  />
                                  {/* Opaque pill behind ray distance */}
                                  <Rect
                                    x={mx - mw / 2}
                                    y={my - mh / 2}
                                    width={mw}
                                    height={mh}
                                    fill={canvasBg}
                                    stroke="#f59e0b"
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
                                    fontStyle="bold"
                                    fill="#fbbf24"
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
                              updateColumn(col.id, snapped);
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
                            <Text
                              x={(resolvedLabels[`col-lbl-${col.id}`]?.x ?? rect.x + rect.w / 2) - rect.x - (rect.w + 200) / 2}
                              y={(resolvedLabels[`col-lbl-${col.id}`]?.y ?? rect.y + rect.h + 115) - rect.y - 60}
                              width={rect.w + 200}
                              align="center"
                              text={`${col.label} (${col.width}×${col.depth})`}
                              fontSize={Math.max(88, 9.5 / scale)}
                              fontStyle="bold"
                              fill="#fbbf24"
                            />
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
                            stroke="#10b981"
                            strokeWidth={Math.max(10, 1.5 / scale)}
                          />
                          <Text
                            x={110}
                            y={-60}
                            text={fl.label}
                            fontSize={Math.max(100, 11 / scale)}
                            fontStyle="bold"
                            fill="#10b981"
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
                            fontSize={Math.max(100, 11 / scale)}
                            fontStyle="bold"
                            fill={ev.isOutOfSquare && !d.applied ? '#f59e0b' : '#10b981'}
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
                            fill="rgba(245,158,11,0.25)"
                            stroke="#f59e0b"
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
                            fill="#fbbf24"
                          />
                        </Group>
                      );
                    })}

                    {/* Room Center Ceiling Height Label (Auto-Repel positioned, springs back to center when clear) */}
                    {room.vertices.length >= 3 && (
                      <Text
                        x={(resolvedLabels.ceiling?.x ?? centroid.x) - 600}
                        y={(resolvedLabels.ceiling?.y ?? centroid.y) - 90}
                        width={1200}
                        align="center"
                        text={room.ceilingHeight > 0 ? `Trần: ${room.ceilingHeight}` : 'Trần: ___'}
                        fontSize={Math.max(140, 15.5 / scale)}
                        fontStyle="bold"
                        fill={
                          room.ceilingHeight > 0
                            ? isSunlight
                              ? '#000000'
                              : '#f8fafc'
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
                    )}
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

                  {/* MEP Layer (Draggable along wall!) */}
                  {room.walls.map((wall) => {
                    const ends = getWallVertices(room, wall);
                    if (!ends) return null;
                    const wLen = getWallLengthMm(room, wall);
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
                          draggable={activeTool === 'select' || activeLayer === 'mep'}
                          onDragEnd={(e) => {
                            const dx = e.target.x() - mx;
                            const dy = e.target.y() - my;
                            const deltaAlong = dx * u.x + dy * u.y;
                            const nextOff = Math.max(
                              0,
                              Math.min(wLen, Math.round((pt.offsetFromStart + deltaAlong) / 10) * 10)
                            );
                            updateMepPoint(wall.id, pt.id, { offsetFromStart: nextOff });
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
