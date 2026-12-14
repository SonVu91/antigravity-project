import { describe, expect, it } from 'vitest';
import type { PortfolioPage, ProjectSettings } from '../../types/portfolio';
import { findPreviousCameraPin, resolvePageContext } from '../pageInheritance';

const mockSettings: ProjectSettings = {
  projectName: 'HỒ SƠ THIẾT KẾ',
  investorName: 'Mr. Nguyễn Đình Diễn',
  address: 'THANH HOÁ',
  scope: 'Thiết kế Nội thất',
  documentDate: '12/2026',
  documentCode: 'HS-01',
  studioName: 'XHOME Design',
  floorPlans: [
    { id: 'fp-1', name: 'Tầng 1', imageId: 'img-fp-1' },
    { id: 'fp-2', name: 'Tầng 2', imageId: 'img-fp-2' },
  ],
  showFloorPlanBox: true,
  labelLanguage: 'vi',
  theme: 'x-luxury',
  fontPairing: 'sans-modern',
  showPageNumbers: true,
};

const samplePages: PortfolioPage[] = [
  {
    id: 'p-cover',
    order: 0,
    type: 'cover',
    layoutId: 'cover-1',
    roomName: '',
    images: [],
    paddingMode: 'bleed',
  },
  {
    id: 'p-div-1',
    order: 1,
    type: 'divider',
    layoutId: 'divider-3',
    roomName: 'PHÒNG KHÁCH - BẾP',
    floorPlanId: 'fp-1',
    images: [
      { id: 's1', fitMode: 'cover', zoom: 1, offsetX: 0, offsetY: 0 },
      { id: 's2', imageId: 'manual-override-2', fitMode: 'cover', zoom: 1, offsetX: 0, offsetY: 0 },
      { id: 's3', fitMode: 'cover', zoom: 1, offsetX: 0, offsetY: 0 },
    ],
    paddingMode: 'bleed',
  },
  {
    id: 'p-c-1',
    order: 2,
    type: 'content',
    layoutId: 'content-1',
    roomName: '',
    images: [{ id: 'c1', imageId: 'img-living-1', fitMode: 'cover', zoom: 1, offsetX: 0, offsetY: 0 }],
    cameraPin: { x: 20, y: 30, angle: 90, visible: true },
    paddingMode: 'bleed',
  },
  {
    id: 'p-c-2',
    order: 3,
    type: 'content',
    layoutId: 'content-3',
    roomName: 'GÓC BẾP RIÊNG',
    roomNameOverridden: true,
    floorPlanId: 'fp-2',
    floorPlanOverridden: true,
    images: [
      { id: 'c2', imageId: 'img-kitchen-1', fitMode: 'cover', zoom: 1, offsetX: 0, offsetY: 0 },
      { id: 'c3', imageId: 'img-kitchen-2', fitMode: 'cover', zoom: 1, offsetX: 0, offsetY: 0 },
    ],
    paddingMode: 'framed',
  },
  {
    id: 'p-div-2',
    order: 4,
    type: 'divider',
    layoutId: 'divider-2',
    roomName: 'PHÒNG NGỦ MASTER',
    floorPlanId: 'fp-2',
    images: [],
    paddingMode: 'bleed',
  },
];

describe('pageInheritance', () => {
  it('inherits room name and floor plan from nearest preceding divider', () => {
    const ctx = resolvePageContext(samplePages, 2, mockSettings);
    expect(ctx.roomName).toBe('PHÒNG KHÁCH - BẾP');
    expect(ctx.floorPlan?.id).toBe('fp-1');
    expect(ctx.pageNumber).toBe(3);
    expect(ctx.totalPages).toBe(5);
  });

  it('respects explicit roomName and floorPlan overrides on content pages', () => {
    const ctx = resolvePageContext(samplePages, 3, mockSettings);
    expect(ctx.roomName).toBe('GÓC BẾP RIÊNG');
    expect(ctx.inheritedRoomName).toBe('PHÒNG KHÁCH - BẾP');
    expect(ctx.floorPlan?.id).toBe('fp-2');
    expect(ctx.inheritedFloorPlan?.id).toBe('fp-1');
  });

  it('auto-populates divider-3 preview images from section content while preserving manual overrides', () => {
    const ctx = resolvePageContext(samplePages, 1, mockSettings);
    expect(ctx.sectionIndex).toBe(1);
    expect(ctx.dividerPreviewImageIds).toEqual([
      'img-living-1',
      'manual-override-2',
      'img-kitchen-2',
    ]);

    const div2Ctx = resolvePageContext(samplePages, 4, mockSettings);
    expect(div2Ctx.sectionIndex).toBe(2);
  });

  it('finds nearest previous visible camera pin', () => {
    const pin = findPreviousCameraPin(samplePages, 3);
    expect(pin).toEqual({ x: 20, y: 30, angle: 90, visible: true });
    expect(findPreviousCameraPin(samplePages, 1)).toBeUndefined();
  });
});
