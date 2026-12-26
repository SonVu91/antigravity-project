export type ExecutionMode = "pro_bridge" | "auto_api";

export type ToolMode =
  | "render_ai"
  | "inpaint_annotate"
  | "material_swap"
  | "relighting"
  | "multi_angle"
  | "floorplan_2d";

export type InputSourceType =
  | "3dsmax_clay"
  | "corona_draft"
  | "empty_room"
  | "hand_sketch"
  | "autocad_2d";

export type GeometryLock = "strict" | "balanced" | "creative";
export type Resolution = "1K" | "2K" | "4K" | "8K";
export type AspectRatioOption = "original" | "16:9" | "4:3" | "3:4" | "1:1";
export type LensOption = "24mm" | "35mm" | "50mm";
export type ThinkingLevel = "minimal" | "medium" | "high";

export type PresetImageModelId =
  | "gemini-nano-banana-3"
  | "gemini-3-pro-image-preview";

export type MaterialCategory =
  | "wood"
  | "stone"
  | "metal"
  | "fabric"
  | "glass"
  | "other";

export interface MaterialSwatch {
  id: string;
  name: string;
  code?: string;
  category: MaterialCategory;
  dataUrl: string;
  note?: string;
  createdAt: number;
}

export interface ReferencePartField {
  enabled: boolean;
  text: string;
}

export interface ReferenceFiveParts {
  geometry: ReferencePartField;
  materials: ReferencePartField;
  context: ReferencePartField;
  lighting: ReferencePartField;
  renderStyle: ReferencePartField;
}

export interface ReferenceImageItem {
  id: string;
  dataUrl: string;
  label?: string;
  isMasterAngle?: boolean;
  analysis?: ReferenceFiveParts;
}

export interface CanvasAnnotation {
  id: string;
  fromX: number; // normalized 0..1
  fromY: number;
  toX: number;
  toY: number;
  note: string;
}

export interface LightPin {
  id: string;
  x: number; // normalized 0..1
  y: number;
  kind: "warm_led" | "neutral_light" | "window_sun";
  label?: string;
}

export interface ProjectRecord {
  id: string;
  name: string;
  createdAt: number;
  updatedAt: number;
}

export interface RenderHistoryItem {
  id: string;
  projectId: string;
  parentId?: string;
  versionNumber: number;
  createdAt: number;
  toolMode: ToolMode;
  inputSourceType?: InputSourceType;
  executionMode: ExecutionMode;
  modelId?: string;
  prompt: string;
  sourceImageDataUrl: string;
  rootImageDataUrl?: string;
  resultImages: string[];
  resolution?: Resolution;
  estimatedCostUsd?: number;
}

export interface UserSettings {
  executionMode: ExecutionMode;
  modelId: string;
  customModelId: string;
  exchangeRate: number;
  apiKey: string;
}

export interface AnalyzeRequestPayload {
  imageBase64: string;
  mode: "suggest_prompt" | "extract_5_parts";
  roomType?: string;
}

export interface RenderRequestPayload {
  toolMode: ToolMode;
  inputSourceType?: InputSourceType;
  modelId?: string;
  prompt: string;
  sourceImageBase64: string;
  annotatedImageBase64?: string;
  maskImageBase64?: string;
  referenceImages?: Array<{
    dataUrl: string;
    label?: string;
    isMasterAngle?: boolean;
  }>;
  resolution: Resolution;
  aspectRatio?: AspectRatioOption;
  thinkingLevel: ThinkingLevel;
  count: number;
  geometryLock: GeometryLock;
}

export interface RenderApiSuccessResponse {
  images: string[];
  model: string;
  estimatedCostUsd: number;
  warnings?: string[];
}

export interface RenderApiErrorResponse {
  error: string;
  fallbackToProBridge?: boolean;
}

export interface ProjectBackupPayload {
  schemaVersion: 1;
  exportedAt: number;
  kind: "project" | "materials";
  project?: ProjectRecord;
  history?: RenderHistoryItem[];
  materials?: MaterialSwatch[];
}
