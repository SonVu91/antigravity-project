import { describe, expect, it } from 'vitest';
import { formatTodayDate } from '../dateUtils';
import {
  detectFloorKey,
  extractFloorPlanNameFromFile,
  findMatchingFloorPlanId,
} from '../floorPlanImporter';
import { classifyMaterialTone } from '../materialExtractor';

describe('dateUtils', () => {
  it('formats date as DD/MM/YYYY with leading zeros', () => {
    expect(formatTodayDate(new Date(2026, 0, 5))).toBe('05/01/2026');
    expect(formatTodayDate(new Date(2026, 11, 15))).toBe('15/12/2026');
  });
});

describe('floorPlanImporter', () => {
  it('cleans floor plan names from image and PDF filenames', () => {
    expect(extractFloorPlanNameFromFile('01_MB_Tang_1.png')).toBe('MB Tang 1');
    expect(extractFloorPlanNameFromFile('MatBang.pdf', 0, 3)).toBe('MatBang - T1');
    expect(extractFloorPlanNameFromFile('MatBang.pdf', 1, 3)).toBe('MatBang - T2');
  });

  it('detects canonical Vietnamese and English floor keys', () => {
    expect(detectFloorKey('Mặt bằng Tầng 1')).toBe('tang-1');
    expect(detectFloorKey('MB_T2_Master')).toBe('tang-2');
    expect(detectFloorKey('Lầu 3 - Phòng ngủ')).toBe('tang-3');
    expect(detectFloorKey('Tầng Trệt')).toBe('tret');
    expect(detectFloorKey('Tầng Tum - Sân thượng')).toBe('tum');
    expect(detectFloorKey('Phòng khách')).toBeNull();
  });

  it('matches rooms/subtitles to the corresponding floor plan', () => {
    const fps = [
      { id: 'fp-1', name: 'Tầng 1', imageId: 'img-1' },
      { id: 'fp-2', name: 'MB Tầng 2', imageId: 'img-2' },
      { id: 'fp-3', name: 'Tầng Tum', imageId: 'img-3' },
    ];
    expect(findMatchingFloorPlanId(['PHÒNG NGỦ MASTER', 'TẦNG 2 • NGHỈ NGƠI'], fps)).toBe('fp-2');
    expect(findMatchingFloorPlanId(['PHÒNG KHÁCH T1'], fps)).toBe('fp-1');
    expect(findMatchingFloorPlanId(['PHÒNG THỜ TẦNG TUM'], fps)).toBe('fp-3');
    expect(findMatchingFloorPlanId(['PHÒNG BẾP'], fps)).toBeUndefined();
  });
});

describe('materialExtractor tone classification', () => {
  it('classifies common architectural interior tones in Vietnamese', () => {
    expect(classifyMaterialTone(250, 249, 247)).toBe('Trắng sứ');
    expect(classifyMaterialTone(25, 25, 25)).toBe('Đen mờ');
    expect(classifyMaterialTone(75, 52, 36)).toBe('Gỗ óc chó');
    expect(classifyMaterialTone(145, 145, 145)).toBe('Xám xi măng');
  });
});
