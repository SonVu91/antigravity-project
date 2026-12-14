import type { LabelLanguageMode } from '../types/portfolio';

export interface LabelText {
  primary: string;
  secondary?: string;
}

export interface LabelDictionary {
  cover: {
    investor: LabelText;
    location: LabelText;
    scope: LabelText;
    studio: LabelText;
  };
  content: {
    investor: LabelText;
    space: LabelText;
    keyPlan: LabelText;
    materialNotes: LabelText;
  };
}

const LABELS_BY_MODE: Record<LabelLanguageMode, LabelDictionary> = {
  vi: {
    cover: {
      investor: { primary: 'CHỦ ĐẦU TƯ' },
      location: { primary: 'ĐỊA ĐIỂM' },
      scope: { primary: 'HẠNG MỤC' },
      studio: { primary: 'ĐƠN VỊ THIẾT KẾ' },
    },
    content: {
      investor: { primary: 'CHỦ ĐẦU TƯ' },
      space: { primary: 'KHÔNG GIAN' },
      keyPlan: { primary: 'VỊ TRÍ MẶT BẰNG' },
      materialNotes: { primary: 'GHI CHÚ VẬT LIỆU' },
    },
  },
  en: {
    cover: {
      investor: { primary: 'INVESTOR' },
      location: { primary: 'LOCATION' },
      scope: { primary: 'SCOPE' },
      studio: { primary: 'DESIGN STUDIO' },
    },
    content: {
      investor: { primary: 'INVESTOR' },
      space: { primary: 'SPACE / ZONE' },
      keyPlan: { primary: 'KEY PLAN' },
      materialNotes: { primary: 'MATERIAL NOTES' },
    },
  },
  bilingual: {
    cover: {
      investor: { primary: 'CHỦ ĐẦU TƯ', secondary: 'INVESTOR' },
      location: { primary: 'ĐỊA ĐIỂM', secondary: 'LOCATION' },
      scope: { primary: 'HẠNG MỤC', secondary: 'SCOPE' },
      studio: { primary: 'ĐƠN VỊ THIẾT KẾ', secondary: 'DESIGN STUDIO' },
    },
    content: {
      investor: { primary: 'CHỦ ĐẦU TƯ', secondary: 'INVESTOR' },
      space: { primary: 'KHÔNG GIAN', secondary: 'SPACE' },
      keyPlan: { primary: 'VỊ TRÍ MẶT BẰNG', secondary: 'KEY PLAN' },
      materialNotes: { primary: 'GHI CHÚ VẬT LIỆU', secondary: 'MATERIAL NOTES' },
    },
  },
};

export function getLabels(mode: LabelLanguageMode): LabelDictionary {
  return LABELS_BY_MODE[mode];
}

export function normalizeSpaces(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

export function formatArchitecturalTitle(text: string): string {
  return normalizeSpaces(text).toLocaleUpperCase('vi-VN');
}

export function removeVietnameseDiacritics(input: string): string {
  return input
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D');
}

export function sanitizeFilenameSegment(input: string): string {
  const cleaned = removeVietnameseDiacritics(normalizeSpaces(input))
    .replace(/[<>:"/\\|?*]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return cleaned || 'Untitled';
}

export function buildExportFilename(
  projectName: string,
  investorName: string,
  date: Date = new Date(),
  extension: 'pdf' | 'zip' = 'pdf',
): string {
  const yy = String(date.getFullYear()).slice(-2);
  const mm = String(date.getMonth() + 1).padStart(2, '0');
  const dd = String(date.getDate()).padStart(2, '0');
  const project = sanitizeFilenameSegment(projectName || 'Ho So Thiet Ke');
  const investor = sanitizeFilenameSegment(investorName || 'Khach Hang');
  return `${yy}${mm}${dd} - ${project} - ${investor}.${extension}`;
}
