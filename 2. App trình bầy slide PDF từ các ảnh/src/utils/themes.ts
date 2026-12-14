import type { FontPairingId, ThemeId } from '../types/portfolio';

export interface ThemePalette {
  id: ThemeId;
  name: string;
  description: string;
  darkBg: string;
  darkBgGradient: string;
  surfaceBg: string;
  sidebarBg: string;
  accent: string;
  accentText: string;
  textOnDark: string;
  mutedOnDark: string;
  textOnLight: string;
  mutedOnLight: string;
  borderLight: string;
  borderDark: string;
  glassBg: string;
  glassBorder: string;
  swatches: [string, string, string];
}

export const THEMES: Record<ThemeId, ThemePalette> = {
  'x-luxury': {
    id: 'x-luxury',
    name: 'X-Luxury',
    description: 'Đen than, Nâu be ấm & Trắng tinh tế',
    darkBg: '#1A1A1A',
    darkBgGradient: 'linear-gradient(135deg, #121212 0%, #23201E 52%, #171514 100%)',
    surfaceBg: '#FFFFFF',
    sidebarBg: '#FBF9F7',
    accent: '#C2A890',
    accentText: '#1A1A1A',
    textOnDark: '#F8F6F3',
    mutedOnDark: '#B8ADA2',
    textOnLight: '#1A1A1A',
    mutedOnLight: '#6F665E',
    borderLight: '#E6DDD4',
    borderDark: 'rgba(194, 168, 144, 0.35)',
    glassBg: 'rgba(20, 18, 16, 0.72)',
    glassBorder: 'rgba(194, 168, 144, 0.35)',
    swatches: ['#1A1A1A', '#C2A890', '#FFFFFF'],
  },
  'modern-minimal': {
    id: 'modern-minimal',
    name: 'Modern Minimal',
    description: 'Trắng tinh, Xám nhạt & Đen mực kiến trúc',
    darkBg: '#111827',
    darkBgGradient: 'linear-gradient(135deg, #0F172A 0%, #1F2937 55%, #111827 100%)',
    surfaceBg: '#FFFFFF',
    sidebarBg: '#F4F4F5',
    accent: '#E4E4E7',
    accentText: '#111827',
    textOnDark: '#F9FAFB',
    mutedOnDark: '#9CA3AF',
    textOnLight: '#111827',
    mutedOnLight: '#52525B',
    borderLight: '#E4E4E7',
    borderDark: 'rgba(255, 255, 255, 0.2)',
    glassBg: 'rgba(17, 24, 39, 0.78)',
    glassBorder: 'rgba(255, 255, 255, 0.25)',
    swatches: ['#FFFFFF', '#E4E4E7', '#111827'],
  },
  'neo-classic-gold': {
    id: 'neo-classic-gold',
    name: 'Neo-Classic Gold',
    description: 'Xanh đen hoàng gia, Vàng đồng & Kem',
    darkBg: '#0F172A',
    darkBgGradient: 'linear-gradient(135deg, #091020 0%, #13203A 55%, #0D1526 100%)',
    surfaceBg: '#FAF8F5',
    sidebarBg: '#FAF8F5',
    accent: '#D4AF37',
    accentText: '#0F172A',
    textOnDark: '#FAF8F5',
    mutedOnDark: '#C9C2B3',
    textOnLight: '#0F172A',
    mutedOnLight: '#5B6270',
    borderLight: '#E7DFCE',
    borderDark: 'rgba(212, 175, 55, 0.35)',
    glassBg: 'rgba(15, 23, 42, 0.78)',
    glassBorder: 'rgba(212, 175, 55, 0.4)',
    swatches: ['#0F172A', '#D4AF37', '#FAF8F5'],
  },
};

export interface FontPairingConfig {
  id: FontPairingId;
  name: string;
  description: string;
  headingFamily: string;
  bodyFamily: string;
}

export const FONT_PAIRINGS: Record<FontPairingId, FontPairingConfig> = {
  'sans-modern': {
    id: 'sans-modern',
    name: 'Montserrat + Be Vietnam Pro',
    description: 'Hiện đại, sắc nét chuẩn nội thất',
    headingFamily: '"Montserrat", "Be Vietnam Pro", sans-serif',
    bodyFamily: '"Be Vietnam Pro", "Inter", sans-serif',
  },
  'serif-luxury': {
    id: 'serif-luxury',
    name: 'Playfair Display + Inter',
    description: 'Sang trọng, bán cổ điển & tạp chí',
    headingFamily: '"Playfair Display", Georgia, serif',
    bodyFamily: '"Inter", "Be Vietnam Pro", sans-serif',
  },
  'architect-clean': {
    id: 'architect-clean',
    name: 'Plus Jakarta Sans + Inter',
    description: 'Tối giản, cân bằng kỹ thuật kiến trúc',
    headingFamily: '"Plus Jakarta Sans", "Be Vietnam Pro", sans-serif',
    bodyFamily: '"Inter", "Be Vietnam Pro", sans-serif',
  },
};

export function getTheme(id: ThemeId): ThemePalette {
  return THEMES[id] ?? THEMES['x-luxury'];
}

export function getFontPairing(id: FontPairingId): FontPairingConfig {
  return FONT_PAIRINGS[id] ?? FONT_PAIRINGS['sans-modern'];
}
