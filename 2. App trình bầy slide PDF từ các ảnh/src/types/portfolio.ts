export type ThemeId = 'x-luxury' | 'modern-minimal' | 'neo-classic-gold';
export type LabelLanguageMode = 'vi' | 'en' | 'bilingual';
export type FontPairingId = 'sans-modern' | 'serif-luxury' | 'architect-clean';

export type PageType = 'cover' | 'divider' | 'content';
export type CoverLayoutId = 'cover-1' | 'cover-2' | 'cover-3';
export type DividerLayoutId = 'divider-1' | 'divider-2' | 'divider-3';
export type ContentLayoutId = 'content-1' | 'content-2' | 'content-3' | 'content-4';
export type LayoutId = CoverLayoutId | DividerLayoutId | ContentLayoutId;

export interface FloorPlan {
  id: string;
  name: string;
  imageId: string;
}

export interface MaterialSwatch {
  hex: string;
  label: string;
}

export interface ProjectSettings {
  projectName: string;
  coverTitleFontSize?: number; // 36 - 84 px (default 60)
  investorName: string;
  address: string;
  scope: string;
  documentDate: string;
  documentDateAuto?: boolean;
  documentCode: string;
  studioName: string;
  studioLogoId?: string;
  logoScale?: number; // 0.5 - 2.0 (default 1)
  showStudioNameWithLogo?: boolean; // default true
  floorPlans: FloorPlan[];
  showFloorPlanBox: boolean;
  labelLanguage: LabelLanguageMode;
  theme: ThemeId;
  fontPairing: FontPairingId;
  showPageNumbers: boolean;
}

export interface CameraPin {
  x: number; // 0 - 100 (%)
  y: number; // 0 - 100 (%)
  angle: number; // 0 - 360 degrees
  visible: boolean;
}

export interface PageImageSlot {
  id: string;
  imageId?: string;
  fitMode: 'cover' | 'contain';
  zoom: number; // 1 - 2
  offsetX: number; // -50 to 50 (%)
  offsetY: number; // -50 to 50 (%)
  caption?: string;
}

export interface PortfolioPage {
  id: string;
  order: number;
  type: PageType;
  layoutId: LayoutId;
  roomName: string;
  roomNameOverridden?: boolean;
  customInvestorName?: string;
  subTitle?: string;
  materialNotes?: string;
  materialSwatches?: MaterialSwatch[];
  floorPlanId?: string;
  floorPlanOverridden?: boolean;
  images: PageImageSlot[];
  cameraPin?: CameraPin;
  paddingMode: 'bleed' | 'framed';
  splitOrientation?: 'horizontal' | 'vertical';
  splitRatio?: '50-50' | '65-35';
}

export interface PortfolioProject {
  id: string;
  name: string;
  schemaVersion?: number;
  createdAt: number;
  updatedAt: number;
  settings: ProjectSettings;
  pages: PortfolioPage[];
}

export interface ProjectSummary {
  id: string;
  name: string;
  investorName: string;
  pageCount: number;
  updatedAt: number;
}

export interface MediaRecord {
  id: string;
  projectId: string;
  blob: Blob;
  thumbBlob?: Blob;
  width: number;
  height: number;
  mimeType: string;
  fileName: string;
  createdAt: number;
}

export type PdfExportPresetId = 'zalo-hd' | 'full-hd' | 'print-2k';

export interface PdfExportPreset {
  id: PdfExportPresetId;
  label: string;
  description: string;
  width: number;
  height: number;
  pixelRatio: number;
  jpegQuality: number;
}
