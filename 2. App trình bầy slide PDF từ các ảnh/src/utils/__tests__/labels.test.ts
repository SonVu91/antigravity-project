import { describe, expect, it } from 'vitest';
import {
  buildExportFilename,
  formatArchitecturalTitle,
  getLabels,
  normalizeSpaces,
  removeVietnameseDiacritics,
} from '../labels';

describe('labels & typography engine', () => {
  it('returns correct Vietnamese, English, and Bilingual labels without typos', () => {
    expect(getLabels('vi').cover.investor.primary).toBe('CHỦ ĐẦU TƯ');
    expect(getLabels('en').cover.investor.primary).toBe('INVESTOR');
    expect(getLabels('en').content.keyPlan.primary).toBe('KEY PLAN');
    expect(getLabels('bilingual').content.space).toEqual({
      primary: 'KHÔNG GIAN',
      secondary: 'SPACE',
    });
  });

  it('normalizes extra whitespace and uppercases Vietnamese room titles', () => {
    expect(normalizeSpaces('   Phòng   khách  -   Bếp  ')).toBe('Phòng khách - Bếp');
    expect(formatArchitecturalTitle('  phòng ngủ   master  ')).toBe('PHÒNG NGỦ MASTER');
  });

  it('strips Vietnamese diacritics accurately including đ/Đ', () => {
    expect(removeVietnameseDiacritics('Mr. Nguyễn Đình Diễn - Thanh Hoá')).toBe(
      'Mr. Nguyen Dinh Dien - Thanh Hoa',
    );
  });

  it('builds standardized PDF and ZIP filenames', () => {
    const fixedDate = new Date(2026, 11, 14); // 2026-12-14
    expect(
      buildExportFilename('Hồ sơ Thiết kế Nội thất', 'Mr. Nguyễn Đình Diễn', fixedDate, 'pdf'),
    ).toBe('261214 - Ho so Thiet ke Noi that - Mr. Nguyen Dinh Dien.pdf');

    expect(
      buildExportFilename('Biệt thự: Vinhomes?', 'Anh Đạt', fixedDate, 'zip'),
    ).toBe('261214 - Biet thu Vinhomes - Anh Dat.zip');
  });
});
