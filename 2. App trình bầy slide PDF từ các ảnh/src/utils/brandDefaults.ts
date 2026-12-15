import { getMediaRecord, saveMediaRecord } from '../db/database';
import type {
  FontPairingId,
  LabelLanguageMode,
  MediaRecord,
  ProjectSettings,
  ThemeId,
} from '../types/portfolio';

const BRAND_DEFAULTS_KEY = 'ips_brand_defaults_v1';

export interface SavedBrandDefaults {
  projectName: string;
  coverTitleFontSize?: number;
  investorName: string;
  address: string;
  scope: string;
  documentCode: string;
  studioName: string;
  logoScale: number;
  showStudioNameWithLogo: boolean;
  labelLanguage: LabelLanguageMode;
  theme: ThemeId;
  fontPairing: FontPairingId;
  showFloorPlanBox: boolean;
  showPageNumbers: boolean;
  logoDataUrl?: string;
  logoMimeType?: string;
  logoFileName?: string;
  logoWidth?: number;
  logoHeight?: number;
  savedAt: number;
}

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Không thể đọc dữ liệu logo'));
    reader.readAsDataURL(blob);
  });
}

function dataUrlToBlob(dataUrl: string, fallbackMime = 'image/png'): Blob {
  const [header, base64] = dataUrl.split(',');
  const mimeMatch = header?.match(/data:([^;]+);base64/);
  const mime = mimeMatch?.[1] || fallbackMime;
  const binary = atob(base64 || '');
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: mime });
}

export function loadBrandDefaults(): SavedBrandDefaults | null {
  try {
    const raw = localStorage.getItem(BRAND_DEFAULTS_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as SavedBrandDefaults;
    if (!parsed || typeof parsed !== 'object') return null;
    return parsed;
  } catch {
    return null;
  }
}

export function hasSavedBrandDefaults(): boolean {
  return loadBrandDefaults() !== null;
}

export function clearBrandDefaults(): void {
  try {
    localStorage.removeItem(BRAND_DEFAULTS_KEY);
  } catch {
    // ignore
  }
}

/**
 * Saves current project's brand/cover settings (including the uploaded logo image!)
 * into localStorage so every newly created project starts with the user's exact setup.
 */
export async function saveBrandDefaultsFromSettings(settings: ProjectSettings): Promise<SavedBrandDefaults> {
  const payload: SavedBrandDefaults = {
    projectName: settings.projectName,
    coverTitleFontSize: settings.coverTitleFontSize ?? 60,
    investorName: settings.investorName,
    address: settings.address,
    scope: settings.scope,
    documentCode: settings.documentCode,
    studioName: settings.studioName,
    logoScale: settings.logoScale ?? 1,
    showStudioNameWithLogo: settings.showStudioNameWithLogo ?? true,
    labelLanguage: settings.labelLanguage,
    theme: settings.theme,
    fontPairing: settings.fontPairing,
    showFloorPlanBox: settings.showFloorPlanBox,
    showPageNumbers: settings.showPageNumbers,
    savedAt: Date.now(),
  };

  if (settings.studioLogoId) {
    const logoRec = await getMediaRecord(settings.studioLogoId);
    if (logoRec) {
      payload.logoDataUrl = await blobToDataUrl(logoRec.blob);
      payload.logoMimeType = logoRec.mimeType;
      payload.logoFileName = logoRec.fileName;
      payload.logoWidth = logoRec.width;
      payload.logoHeight = logoRec.height;
    }
  }

  try {
    localStorage.setItem(BRAND_DEFAULTS_KEY, JSON.stringify(payload));
  } catch {
    // If logo is too large for localStorage quota, save text defaults without logoDataUrl
    const fallbackPayload = { ...payload };
    delete fallbackPayload.logoDataUrl;
    localStorage.setItem(BRAND_DEFAULTS_KEY, JSON.stringify(fallbackPayload));
  }

  return payload;
}

/**
 * Applies saved user brand defaults (and clones saved logo into IndexedDB for the new projectId).
 */
export async function applyBrandDefaultsToSettings(
  projectId: string,
  baseSettings: ProjectSettings,
): Promise<ProjectSettings> {
  const saved = loadBrandDefaults();
  if (!saved) return baseSettings;

  let studioLogoId = baseSettings.studioLogoId;
  if (saved.logoDataUrl) {
    try {
      const blob = dataUrlToBlob(saved.logoDataUrl, saved.logoMimeType || 'image/png');
      const newLogoId = crypto.randomUUID();
      const record: MediaRecord = {
        id: newLogoId,
        projectId,
        blob,
        thumbBlob: blob,
        width: saved.logoWidth || 600,
        height: saved.logoHeight || 600,
        mimeType: saved.logoMimeType || blob.type || 'image/png',
        fileName: saved.logoFileName || 'studio-logo.png',
        createdAt: Date.now(),
      };
      await saveMediaRecord(record);
      studioLogoId = newLogoId;
    } catch {
      // Ignore corrupt logo data and continue with text defaults
    }
  }

  return {
    ...baseSettings,
    projectName: saved.projectName || baseSettings.projectName,
    coverTitleFontSize: saved.coverTitleFontSize ?? baseSettings.coverTitleFontSize ?? 60,
    investorName: saved.investorName || baseSettings.investorName,
    address: saved.address || baseSettings.address,
    scope: saved.scope || baseSettings.scope,
    documentCode: saved.documentCode || baseSettings.documentCode,
    studioName: saved.studioName || baseSettings.studioName,
    logoScale: saved.logoScale ?? baseSettings.logoScale ?? 1,
    showStudioNameWithLogo: saved.showStudioNameWithLogo ?? true,
    labelLanguage: saved.labelLanguage || baseSettings.labelLanguage,
    theme: saved.theme || baseSettings.theme,
    fontPairing: saved.fontPairing || baseSettings.fontPairing,
    showFloorPlanBox: saved.showFloorPlanBox ?? baseSettings.showFloorPlanBox,
    showPageNumbers: saved.showPageNumbers ?? baseSettings.showPageNumbers,
    studioLogoId,
  };
}
