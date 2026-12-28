import { z } from 'zod';
import { v4 as uuidv4 } from 'uuid';

export const DoorSubTypeSchema = z.enum([
  'single_swing',
  'double_swing',
  'sliding',
  'opening_no_leaf',
]);
export type DoorSubType = z.infer<typeof DoorSubTypeSchema>;

export const WindowSubTypeSchema = z.enum([
  'casement',
  'sliding_window',
  'fixed_glass',
]);
export type WindowSubType = z.infer<typeof WindowSubTypeSchema>;

export const OpeningSubTypeSchema = z.union([DoorSubTypeSchema, WindowSubTypeSchema]);
export type OpeningSubType = z.infer<typeof OpeningSubTypeSchema>;

export const SwingDirectionSchema = z.enum([
  'inward_left',
  'inward_right',
  'outward_left',
  'outward_right',
  'none',
]);
export type SwingDirection = z.infer<typeof SwingDirectionSchema>;

export const MepCategorySchema = z.enum([
  'outlet',
  'switch',
  'water_supply',
  'water_drain',
  'ac_drain',
  'light_point',
  'network_tv',
]);
export type MepCategory = z.infer<typeof MepCategorySchema>;

export const VertexSchema = z.object({
  id: z.string(),
  x: z.number(),
  y: z.number(),
});
export type Vertex = z.infer<typeof VertexSchema>;

export const OpeningMeasuredFieldsSchema = z.object({
  offsetLeft: z.boolean().optional(),
  offsetRight: z.boolean().optional(),
  width: z.boolean().optional(),
  height: z.boolean().optional(),
  sill: z.boolean().optional(),
});
export type OpeningMeasuredFields = z.infer<typeof OpeningMeasuredFieldsSchema>;

export const OpeningSchema = z.object({
  id: z.string(),
  type: z.enum(['door', 'window']),
  subType: OpeningSubTypeSchema,
  offsetFromStart: z.number().min(0),
  width: z.number().positive(),
  sillHeight: z.number().min(0),
  height: z.number().positive(),
  swingDirection: SwingDirectionSchema.default('inward_right'),
  hasLeaf: z.boolean().default(true),
  note: z.string().optional(),
  measuredFields: OpeningMeasuredFieldsSchema.optional(),
});
export type Opening = z.infer<typeof OpeningSchema>;

export const BeamMeasuredFieldsSchema = z.object({
  dropHeight: z.boolean().optional(),
  depth: z.boolean().optional(),
});
export type BeamMeasuredFields = z.infer<typeof BeamMeasuredFieldsSchema>;

export const BeamSchema = z.object({
  id: z.string(),
  offsetFromStart: z.number().min(0),
  length: z.number().positive(),
  dropHeight: z.number().positive(),
  depth: z.number().positive(),
  note: z.string().optional(),
  measuredFields: BeamMeasuredFieldsSchema.optional(),
});
export type Beam = z.infer<typeof BeamSchema>;

export const CurtainMeasuredFieldsSchema = z.object({
  width: z.boolean().optional(),
  depth: z.boolean().optional(),
});
export type CurtainMeasuredFields = z.infer<typeof CurtainMeasuredFieldsSchema>;

export const CurtainBoxSchema = z.object({
  id: z.string(),
  offsetFromStart: z.number().min(0),
  length: z.number().positive(),
  width: z.number().positive(),
  depth: z.number().positive(),
  measuredFields: CurtainMeasuredFieldsSchema.optional(),
});
export type CurtainBox = z.infer<typeof CurtainBoxSchema>;

export const MepMeasuredFieldsSchema = z.object({
  position: z.boolean().optional(),
  elevationZ: z.boolean().optional(),
});
export type MepMeasuredFields = z.infer<typeof MepMeasuredFieldsSchema>;

export const MepPointSchema = z.object({
  id: z.string(),
  category: MepCategorySchema,
  offsetFromStart: z.number().min(0),
  elevationZ: z.number().min(0),
  note: z.string().default(''),
  measuredFields: MepMeasuredFieldsSchema.optional(),
});
export type MepPoint = z.infer<typeof MepPointSchema>;

export const RoomMepPointSchema = z.object({
  id: z.string(),
  category: MepCategorySchema,
  x: z.number(),
  y: z.number(),
  elevationZ: z.number().min(0),
  note: z.string().default(''),
  measuredFields: MepMeasuredFieldsSchema.optional(),
});
export type RoomMepPoint = z.infer<typeof RoomMepPointSchema>;

export const PhotoAnnotationSchema = z.object({
  id: z.string(),
  kind: z.enum(['arrow', 'text']),
  x1: z.number().min(0).max(1),
  y1: z.number().min(0).max(1),
  x2: z.number().min(0).max(1).optional(),
  y2: z.number().min(0).max(1).optional(),
  text: z.string().optional(),
  color: z.string().default('#ef4444'),
});
export type PhotoAnnotation = z.infer<typeof PhotoAnnotationSchema>;

export const PhotoItemSchema = z.object({
  id: z.string(),
  blobKey: z.string(),
  caption: z.string().default(''),
  createdAt: z.string(),
  annotations: z.array(PhotoAnnotationSchema).default([]),
});
export type PhotoItem = z.infer<typeof PhotoItemSchema>;

export const VoiceNoteItemSchema = z.object({
  id: z.string(),
  blobKey: z.string(),
  durationSec: z.number().min(0),
  createdAt: z.string(),
  transcript: z.string().optional(),
});
export type VoiceNoteItem = z.infer<typeof VoiceNoteItemSchema>;

export const WallSchema = z.object({
  id: z.string(),
  label: z.string(),
  startVertexId: z.string(),
  endVertexId: z.string(),
  thickness: z.number().positive().default(110),
  isFacade: z.boolean().default(false),
  measuredTotal: z.number().positive().optional(),
  lengthMeasured: z.boolean().optional(),
  /** Signed arc sagitta in mm (>0 bulges outward, <0 curves inward, 0/undefined = straight wall) */
  arcSagitta: z.number().optional(),
  /** Whether arc sagitta / radius has been laser-measured / confirmed */
  arcMeasured: z.boolean().optional(),
  locked: z.boolean().default(false),
  openings: z.array(OpeningSchema).default([]),
  beams: z.array(BeamSchema).default([]),
  curtainBoxes: z.array(CurtainBoxSchema).default([]),
  mepPoints: z.array(MepPointSchema).default([]),
  photos: z.array(PhotoItemSchema).default([]),
  voiceNotes: z.array(VoiceNoteItemSchema).default([]),
});
export type Wall = z.infer<typeof WallSchema>;

export const ColumnMeasuredFieldsSchema = z.object({
  width: z.boolean().optional(),
  depth: z.boolean().optional(),
  offsetLeft: z.boolean().optional(),
  offsetRight: z.boolean().optional(),
  position: z.boolean().optional(),
});
export type ColumnMeasuredFields = z.infer<typeof ColumnMeasuredFieldsSchema>;

export const ColumnShapeSchema = z.enum(['rect', 'round']);
export type ColumnShape = z.infer<typeof ColumnShapeSchema>;

export const ColumnItemSchema = z.object({
  id: z.string(),
  kind: z.enum(['column', 'shaft']).default('column'),
  shape: ColumnShapeSchema.default('rect').optional(),
  x: z.number(),
  y: z.number(),
  width: z.number().positive(),
  depth: z.number().positive(),
  rotationDeg: z.number().default(0),
  attachedWallId: z.string().optional(),
  offsetFromStart: z.number().min(0).optional(),
  label: z.string().default('Cột'),
  measuredFields: ColumnMeasuredFieldsSchema.optional(),
});
export type ColumnItem = z.infer<typeof ColumnItemSchema>;

export const FloorLevelSchema = z.object({
  id: z.string(),
  x: z.number(),
  y: z.number(),
  value: z.number(),
  label: z.string(),
});
export type FloorLevel = z.infer<typeof FloorLevelSchema>;

export const DiagonalCheckSchema = z.object({
  id: z.string(),
  vStart: z.string(),
  vEnd: z.string(),
  measuredLength: z.number().positive(),
  applied: z.boolean().default(false),
});
export type DiagonalCheck = z.infer<typeof DiagonalCheckSchema>;

export const RoomDataSchema = z.object({
  roomId: z.string(),
  name: z.string(),
  coordinateConvention: z.literal('inner_face_cw').default('inner_face_cw'),
  datumWallId: z.string().optional(),
  ceilingHeight: z.number().min(0).default(2700),
  ceilingMeasured: z.boolean().optional(),
  defaultWallThickness: z.number().positive().default(110),
  vertices: z.array(VertexSchema),
  walls: z.array(WallSchema),
  columns: z.array(ColumnItemSchema).default([]),
  floorLevels: z.array(FloorLevelSchema).default([]),
  diagonals: z.array(DiagonalCheckSchema).default([]),
  mepPoints: z.array(RoomMepPointSchema).default([]),
});
export type RoomData = z.infer<typeof RoomDataSchema>;

export const ProjectMetaSchema = z.object({
  name: z.string(),
  client: z.string().default(''),
  address: z.string().default(''),
  surveyor: z.string().default('Kỹ thuật viên'),
  date: z.string(),
  notes: z.string().default(''),
});
export type ProjectMeta = z.infer<typeof ProjectMetaSchema>;

export const ProjectDataSchema = z.object({
  schemaVersion: z.literal('1.4').default('1.4'),
  projectId: z.string(),
  meta: ProjectMetaSchema,
  rooms: z.array(RoomDataSchema),
});
export type ProjectData = z.infer<typeof ProjectDataSchema>;

export const CompanyProfileSchema = z.object({
  companyName: z.string().default('CÔNG TY THIẾT KẾ & THI CÔNG NỘI THẤT'),
  phone: z.string().default(''),
  website: z.string().default(''),
  defaultSurveyor: z.string().default('Kỹ thuật viên'),
  logoBlobKey: z.string().optional(),
});
export type CompanyProfile = z.infer<typeof CompanyProfileSchema>;

export function wallLabelForIndex(index: number): string {
  const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
  if (index < 26) return letters[index];
  const first = Math.floor(index / 26) - 1;
  const second = index % 26;
  return `${letters[first]}${letters[second]}`;
}

export function buildWallsFromVertices(
  vertices: Vertex[],
  defaultThickness = 110
): Wall[] {
  if (vertices.length < 3) return [];
  return vertices.map((v, idx) => {
    const next = vertices[(idx + 1) % vertices.length];
    const len = Math.round(Math.hypot(next.x - v.x, next.y - v.y));
    return {
      id: uuidv4(),
      label: wallLabelForIndex(idx),
      startVertexId: v.id,
      endVertexId: next.id,
      thickness: defaultThickness,
      isFacade: false,
      measuredTotal: len,
      lengthMeasured: false,
      locked: false,
      openings: [],
      beams: [],
      curtainBoxes: [],
      mepPoints: [],
      photos: [],
      voiceNotes: [],
    };
  });
}

export function createRectRoom(
  name = 'Phòng khách',
  width = 3600,
  height = 4200,
  ceilingHeight = 2700
): RoomData {
  const vertices: Vertex[] = [
    { id: uuidv4(), x: 0, y: 0 },
    { id: uuidv4(), x: width, y: 0 },
    { id: uuidv4(), x: width, y: height },
    { id: uuidv4(), x: 0, y: height },
  ];
  const walls = buildWallsFromVertices(vertices, 110);
  return {
    roomId: uuidv4(),
    name,
    coordinateConvention: 'inner_face_cw',
    ceilingHeight,
    ceilingMeasured: false,
    defaultWallThickness: 110,
    vertices,
    walls,
    columns: [],
    floorLevels: [
      {
        id: uuidv4(),
        x: Math.round(width / 2),
        y: Math.round(height / 2) + 450,
        value: 0,
        label: 'Cos ±0.000',
      },
    ],
    diagonals: [],
    mepPoints: [],
  };
}

export function createLShapeRoom(name = 'Phòng chữ L'): RoomData {
  const vertices: Vertex[] = [
    { id: uuidv4(), x: 0, y: 0 },
    { id: uuidv4(), x: 4500, y: 0 },
    { id: uuidv4(), x: 4500, y: 2400 },
    { id: uuidv4(), x: 2400, y: 2400 },
    { id: uuidv4(), x: 2400, y: 4200 },
    { id: uuidv4(), x: 0, y: 4200 },
  ];
  return {
    roomId: uuidv4(),
    name,
    coordinateConvention: 'inner_face_cw',
    ceilingHeight: 2700,
    ceilingMeasured: false,
    defaultWallThickness: 110,
    vertices,
    walls: buildWallsFromVertices(vertices, 110),
    columns: [],
    floorLevels: [],
    diagonals: [],
    mepPoints: [],
  };
}

export function createUShapeRoom(name = 'Phòng chữ U'): RoomData {
  const vertices: Vertex[] = [
    { id: uuidv4(), x: 0, y: 0 },
    { id: uuidv4(), x: 5200, y: 0 },
    { id: uuidv4(), x: 5200, y: 3800 },
    { id: uuidv4(), x: 3600, y: 3800 },
    { id: uuidv4(), x: 3600, y: 2000 },
    { id: uuidv4(), x: 1600, y: 2000 },
    { id: uuidv4(), x: 1600, y: 3800 },
    { id: uuidv4(), x: 0, y: 3800 },
  ];
  return {
    roomId: uuidv4(),
    name,
    coordinateConvention: 'inner_face_cw',
    ceilingHeight: 2700,
    ceilingMeasured: false,
    defaultWallThickness: 110,
    vertices,
    walls: buildWallsFromVertices(vertices, 110),
    columns: [],
    floorLevels: [],
    diagonals: [],
    mepPoints: [],
  };
}

export function createDefaultProject(): ProjectData {
  const today = new Date().toISOString().slice(0, 10);
  const room = createRectRoom('Phòng ngủ mẫu', 3600, 4200, 2700);
  // Seed a sample door on Wall A and a sample window on Wall B so the user sees Vietnam conventions immediately
  if (room.walls[0]) {
    room.walls[0].openings.push({
      id: uuidv4(),
      type: 'door',
      subType: 'single_swing',
      offsetFromStart: 400,
      width: 900,
      sillHeight: 0,
      height: 2200,
      swingDirection: 'inward_right',
      hasLeaf: true,
      measuredFields: {
        offsetLeft: false,
        offsetRight: false,
        width: false,
        height: false,
        sill: true,
      },
    });
  }
  if (room.walls[1]) {
    room.walls[1].openings.push({
      id: uuidv4(),
      type: 'window',
      subType: 'casement',
      offsetFromStart: 1200,
      width: 1600,
      sillHeight: 900,
      height: 1400,
      swingDirection: 'none',
      hasLeaf: true,
      measuredFields: {
        offsetLeft: false,
        offsetRight: false,
        width: false,
        height: false,
        sill: false,
      },
    });
  }
  return {
    schemaVersion: '1.4',
    projectId: uuidv4(),
    meta: {
      name: 'Công trình mới',
      client: '',
      address: '',
      surveyor: 'Kỹ thuật viên',
      date: today,
      notes: '',
    },
    rooms: [room],
  };
}

export const MEP_LABELS: Record<MepCategory, { name: string; short: string; color: string; defaultZ: number }> = {
  outlet: { name: 'Ổ cắm điện', short: 'ÔC', color: '#ef4444', defaultZ: 300 },
  switch: { name: 'Công tắc', short: 'CT', color: '#f97316', defaultZ: 1200 },
  water_supply: { name: 'Cấp nước', short: 'CN', color: '#0ea5e9', defaultZ: 600 },
  water_drain: { name: 'Thoát nước', short: 'TN', color: '#06b6d4', defaultZ: 450 },
  ac_drain: { name: 'Ống đồng / ĐH', short: 'ĐH', color: '#8b5cf6', defaultZ: 2350 },
  light_point: { name: 'Đầu chờ đèn', short: 'ĐN', color: '#eab308', defaultZ: 2100 },
  network_tv: { name: 'Tủ điện / Mạng / TV', short: 'TĐ', color: '#10b981', defaultZ: 1400 },
};

const MEP_SUNLIGHT_COLORS: Record<MepCategory, string> = {
  outlet: '#b91c1c',
  switch: '#c2410c',
  water_supply: '#0369a1',
  water_drain: '#0e7490',
  ac_drain: '#6d28d9',
  light_point: '#a16207',
  network_tv: '#047857',
};

export function getMepColor(category: MepCategory, isSunlight: boolean): string {
  return isSunlight ? MEP_SUNLIGHT_COLORS[category] : MEP_LABELS[category].color;
}

export const DOOR_SUBTYPE_LABELS: Record<DoorSubType, string> = {
  single_swing: '1 cánh mở quay',
  double_swing: '2 cánh mở quay',
  sliding: 'Cửa lùa',
  opening_no_leaf: 'Lỗ mở không cánh',
};

export const WINDOW_SUBTYPE_LABELS: Record<WindowSubType, string> = {
  casement: 'Cửa sổ mở quay',
  sliding_window: 'Cửa sổ lùa',
  fixed_glass: 'Vách kính cố định',
};
