import { describe, expect, it } from 'vitest';
import { CURRENT_SCHEMA_VERSION, migrateAndSyncProject } from '../../store/usePortfolioStore';
import type { PortfolioProject } from '../../types/portfolio';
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

describe('project v1 -> v2 migration', () => {
  it('migrates legacy starter defaults while preserving user images and custom data', () => {
    const legacy: PortfolioProject = {
      id: 'p1',
      name: 'Hồ sơ Mẫu',
      createdAt: 1,
      updatedAt: 1,
      settings: {
        projectName: 'HỒ SƠ THIẾT KẾ NỘI THẤT',
        investorName: 'Mr. Nguyễn Đình Diễn',
        address: 'THANH HOÁ',
        scope: 'Thiết kế Nội thất Trọn gói',
        documentDate: '12/2026',
        documentCode: 'HS-01',
        studioName: 'XHOME Design',
        studioLogoId: 'user-logo-1',
        floorPlans: [{ id: 'fp1', name: 'Tầng 1', imageId: 'fp-img-1' }],
        showFloorPlanBox: true,
        labelLanguage: 'vi',
        theme: 'x-luxury',
        fontPairing: 'sans-modern',
        showPageNumbers: true,
      },
      pages: [
        {
          id: 'pg1',
          order: 0,
          type: 'content',
          layoutId: 'content-1',
          roomName: 'PHÒNG KHÁCH',
          images: [{ id: 's1', imageId: 'user-img-1', fitMode: 'cover', zoom: 1.3, offsetX: 10, offsetY: -5 }],
          paddingMode: 'bleed',
        },
      ],
    };

    const { project, changed } = migrateAndSyncProject(legacy);
    expect(changed).toBe(true);
    expect(project.schemaVersion).toBe(CURRENT_SCHEMA_VERSION);
    expect(project.settings.projectName).toBe('HỒ SƠ THIẾT KẾ\nNỘI THẤT');
    expect(project.settings.coverTitleFontSize).toBe(60);
    expect(project.settings.studioName).toBe('3S DECOR');
    expect(project.settings.investorName).toBe('Mr. A');
    expect(project.settings.documentDateAuto).toBe(true);
    expect(project.settings.documentDate).toBe(formatTodayDate());
    expect(project.settings.studioLogoId).toBe('user-logo-1');
    expect(project.pages[0].images[0].imageId).toBe('user-img-1');
    expect(project.pages[0].images[0].fitMode).toBe('contain');
    expect(project.pages[0].images[0].zoom).toBe(1);

    // Running again after user edits should NOT overwrite user edits
    project.settings.investorName = 'Mrs. Lan';
    project.pages[0].images[0].fitMode = 'cover';
    const second = migrateAndSyncProject(project);
    expect(second.project.settings.investorName).toBe('Mrs. Lan');
    expect(second.project.pages[0].images[0].fitMode).toBe('cover');
  });
});
