import type { FloorPlan, PortfolioPage, ProjectSettings } from '../types/portfolio';

export interface ResolvedPageContext {
  pageNumber: number;
  totalPages: number;
  investorName: string;
  roomName: string;
  inheritedRoomName: string;
  floorPlan?: FloorPlan;
  inheritedFloorPlan?: FloorPlan;
  sectionIndex: number; // 1-based index for dividers
  dividerPreviewImageIds: Array<string | undefined>; // Always length 3 for divider-3
}

/**
 * Resolves inherited metadata for a given page index:
 * - Room name inherited from the nearest preceding Divider (unless overridden).
 * - Floor plan inherited from the nearest preceding Divider (or first project floor plan).
 * - Divider sequential number (01, 02, 03...).
 * - Divider 03 preview strip images (auto-pulled from the first 3 images of Content pages
 *   in the section, with per-slot manual overrides taking precedence).
 */
export function resolvePageContext(
  pages: PortfolioPage[],
  pageIndex: number,
  settings: ProjectSettings,
): ResolvedPageContext {
  const page = pages[pageIndex];
  const totalPages = pages.length;

  let nearestDivider: PortfolioPage | undefined;
  let dividerCount = 0;

  for (let i = 0; i <= pageIndex; i++) {
    const candidate = pages[i];
    if (candidate?.type === 'divider') {
      dividerCount += 1;
      nearestDivider = candidate;
    }
  }

  const inheritedRoomName =
    nearestDivider?.roomName?.trim() || (page?.type === 'divider' ? page.roomName : 'KHÔNG GIAN CHÍNH');

  const roomName =
    page?.type === 'content'
      ? page.roomNameOverridden
        ? page.roomName
        : inheritedRoomName
      : page?.roomName || '';

  const defaultProjectFloorPlan = settings.floorPlans[0];
  const dividerFloorPlan = nearestDivider?.floorPlanId
    ? settings.floorPlans.find((fp) => fp.id === nearestDivider?.floorPlanId)
    : undefined;
  const inheritedFloorPlan = dividerFloorPlan ?? defaultProjectFloorPlan;

  let floorPlan: FloorPlan | undefined;
  if (page?.type === 'content') {
    if (page.floorPlanOverridden) {
      floorPlan = page.floorPlanId
        ? settings.floorPlans.find((fp) => fp.id === page.floorPlanId)
        : undefined;
    } else {
      floorPlan = inheritedFloorPlan;
    }
  } else if (page?.type === 'divider') {
    floorPlan = page.floorPlanId
      ? settings.floorPlans.find((fp) => fp.id === page.floorPlanId)
      : defaultProjectFloorPlan;
  }

  const autoPreviewIds: string[] = [];
  if (page?.type === 'divider') {
    for (let i = pageIndex + 1; i < pages.length; i++) {
      const next = pages[i];
      if (next.type === 'divider' || next.type === 'cover') break;
      if (next.type === 'content') {
        for (const slot of next.images) {
          if (slot.imageId) {
            autoPreviewIds.push(slot.imageId);
            if (autoPreviewIds.length >= 3) break;
          }
        }
      }
      if (autoPreviewIds.length >= 3) break;
    }
  }

  const dividerPreviewImageIds: Array<string | undefined> = [0, 1, 2].map((slotIdx) => {
    const manualId = page?.images[slotIdx]?.imageId;
    return manualId || autoPreviewIds[slotIdx];
  });

  const investorName = page?.customInvestorName?.trim() || settings.investorName;

  return {
    pageNumber: pageIndex + 1,
    totalPages,
    investorName,
    roomName,
    inheritedRoomName,
    floorPlan,
    inheritedFloorPlan,
    sectionIndex: dividerCount,
    dividerPreviewImageIds,
  };
}

export function findPreviousCameraPin(
  pages: PortfolioPage[],
  currentIndex: number,
) {
  for (let i = currentIndex - 1; i >= 0; i--) {
    const pin = pages[i]?.cameraPin;
    if (pin && pin.visible) {
      return { ...pin };
    }
  }
  return undefined;
}
