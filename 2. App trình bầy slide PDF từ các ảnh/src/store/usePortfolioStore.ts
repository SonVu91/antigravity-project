import { create } from 'zustand';
import {
  deleteProjectAndMedia,
  duplicateProjectInDb,
  listProjectSummaries,
  loadAllProjectsFromDb,
  loadProjectFromDb,
  saveProjectToDb,
} from '../db/database';
import type {
  CameraPin,
  ContentLayoutId,
  FloorPlan,
  LayoutId,
  PageImageSlot,
  PageType,
  PortfolioPage,
  PortfolioProject,
  ProjectSettings,
  ProjectSummary,
} from '../types/portfolio';
import { createBlankProject, createStarterDemoProject } from '../utils/demoProject';
import { clearMediaUrlCache } from '../utils/imageProcessor';
import { findPreviousCameraPin } from '../utils/pageInheritance';

const MAX_HISTORY = 40;
let saveDebounceTimer: ReturnType<typeof setTimeout> | null = null;

function createEmptySlot(): PageImageSlot {
  return {
    id: crypto.randomUUID(),
    fitMode: 'cover',
    zoom: 1,
    offsetX: 0,
    offsetY: 0,
  };
}

export function requiredSlotCountForLayout(layoutId: LayoutId): number {
  switch (layoutId) {
    case 'cover-1':
    case 'divider-1':
    case 'divider-2':
      return 0;
    case 'cover-2':
    case 'cover-3':
      return 1;
    case 'divider-3':
      return 3;
    case 'content-1':
    case 'content-2':
      return 1;
    case 'content-3':
      return 2;
    case 'content-4':
      return 3;
    default:
      return 1;
  }
}

function ensureSlotCount(slots: PageImageSlot[], count: number): PageImageSlot[] {
  const next = [...slots];
  while (next.length < count) {
    next.push(createEmptySlot());
  }
  return next;
}

export interface BatchRoomInput {
  roomName: string;
  floorPlanId?: string;
  contentLayout: ContentLayoutId;
  imageIds: string[];
}

interface PortfolioStoreState {
  initialized: boolean;
  isSaving: boolean;
  lastSavedAt: number | null;
  projectsMeta: ProjectSummary[];
  activeProject: PortfolioProject | null;
  selectedPageId: string | null;
  selectedSlotIndex: number;
  past: PortfolioProject[];
  future: PortfolioProject[];

  // Lifecycle
  initializeApp: () => Promise<void>;
  refreshProjectList: () => Promise<void>;

  // Project Management
  switchProject: (projectId: string) => Promise<void>;
  createNewProject: (name?: string) => Promise<void>;
  loadDemoProject: () => Promise<void>;
  duplicateCurrentProject: () => Promise<void>;
  deleteProject: (projectId: string) => Promise<void>;
  openImportedProject: (project: PortfolioProject) => Promise<void>;
  renameActiveProject: (name: string) => void;

  // Selection
  selectPage: (pageId: string) => void;
  selectSlot: (slotIndex: number) => void;

  // Undo / Redo
  undo: () => void;
  redo: () => void;

  // Settings & Floor Plans
  updateSettings: (patch: Partial<ProjectSettings>) => void;
  addFloorPlan: (fp: FloorPlan) => void;
  renameFloorPlan: (floorPlanId: string, name: string) => void;
  removeFloorPlan: (floorPlanId: string) => void;

  // Pages
  addPage: (type: PageType, afterPageId?: string) => void;
  duplicatePage: (pageId: string) => void;
  deletePage: (pageId: string) => void;
  reorderPages: (oldIndex: number, newIndex: number) => void;
  updatePage: (pageId: string, patch: Partial<PortfolioPage>) => void;
  changePageLayout: (pageId: string, layoutId: LayoutId) => void;

  // Image Slots & Camera Pin
  updateSlot: (pageId: string, slotIndex: number, patch: Partial<PageImageSlot>) => void;
  assignImageToSlot: (pageId: string, slotIndex: number, imageId: string | undefined) => void;
  updateCameraPin: (pageId: string, patch: Partial<CameraPin>) => void;
  copyPinFromPreviousPage: (pageId: string) => boolean;

  // Batch Auto-Generate
  applyBatchGenerate: (rooms: BatchRoomInput[], mode: 'replace' | 'append') => void;
}

export const usePortfolioStore = create<PortfolioStoreState>((set, get) => {
  const schedulePersist = (project: PortfolioProject) => {
    set({ isSaving: true });
    if (saveDebounceTimer) clearTimeout(saveDebounceTimer);
    saveDebounceTimer = setTimeout(async () => {
      try {
        await saveProjectToDb(project);
        const summaries = await listProjectSummaries();
        set({ isSaving: false, lastSavedAt: Date.now(), projectsMeta: summaries });
      } catch (err) {
        console.error('Lỗi lưu dự án vào IndexedDB:', err);
        set({ isSaving: false });
      }
    }, 280);
  };

  const commitProjectChange = (
    updater: (draft: PortfolioProject) => PortfolioProject,
    options?: { recordHistory?: boolean; nextSelectedPageId?: string },
  ) => {
    const current = get().activeProject;
    if (!current) return;

    const recordHistory = options?.recordHistory ?? true;
    const updated: PortfolioProject = {
      ...updater(structuredClone(current)),
      updatedAt: Date.now(),
    };

    const nextPast = recordHistory
      ? [...get().past.slice(-(MAX_HISTORY - 1)), current]
      : get().past;

    set({
      activeProject: updated,
      past: nextPast,
      future: recordHistory ? [] : get().future,
      selectedPageId: options?.nextSelectedPageId ?? get().selectedPageId,
    });

    schedulePersist(updated);
  };

  return {
    initialized: false,
    isSaving: false,
    lastSavedAt: null,
    projectsMeta: [],
    activeProject: null,
    selectedPageId: null,
    selectedSlotIndex: 0,
    past: [],
    future: [],

    initializeApp: async () => {
      if (get().initialized) return;
      const existing = await loadAllProjectsFromDb();
      let active: PortfolioProject;
      if (existing.length > 0) {
        active = existing[0];
      } else {
        active = await createStarterDemoProject();
      }
      const summaries = await listProjectSummaries();
      set({
        initialized: true,
        activeProject: active,
        selectedPageId: active.pages[0]?.id ?? null,
        selectedSlotIndex: 0,
        projectsMeta: summaries,
        lastSavedAt: active.updatedAt,
        past: [],
        future: [],
      });
    },

    refreshProjectList: async () => {
      const summaries = await listProjectSummaries();
      set({ projectsMeta: summaries });
    },

    switchProject: async (projectId: string) => {
      const target = await loadProjectFromDb(projectId);
      if (!target) return;
      clearMediaUrlCache();
      set({
        activeProject: target,
        selectedPageId: target.pages[0]?.id ?? null,
        selectedSlotIndex: 0,
        past: [],
        future: [],
        lastSavedAt: target.updatedAt,
      });
    },

    createNewProject: async (name?: string) => {
      const created = await createBlankProject(name || 'Dự án mới');
      const summaries = await listProjectSummaries();
      clearMediaUrlCache();
      set({
        activeProject: created,
        selectedPageId: created.pages[0]?.id ?? null,
        selectedSlotIndex: 0,
        projectsMeta: summaries,
        past: [],
        future: [],
        lastSavedAt: created.updatedAt,
      });
    },

    loadDemoProject: async () => {
      const demo = await createStarterDemoProject();
      const summaries = await listProjectSummaries();
      clearMediaUrlCache();
      set({
        activeProject: demo,
        selectedPageId: demo.pages[0]?.id ?? null,
        selectedSlotIndex: 0,
        projectsMeta: summaries,
        past: [],
        future: [],
        lastSavedAt: demo.updatedAt,
      });
    },

    duplicateCurrentProject: async () => {
      const current = get().activeProject;
      if (!current) return;
      const cloned = await duplicateProjectInDb(
        current,
        crypto.randomUUID(),
        `${current.name || current.settings.projectName} (Bản sao)`,
      );
      const summaries = await listProjectSummaries();
      clearMediaUrlCache();
      set({
        activeProject: cloned,
        selectedPageId: cloned.pages[0]?.id ?? null,
        selectedSlotIndex: 0,
        projectsMeta: summaries,
        past: [],
        future: [],
        lastSavedAt: cloned.updatedAt,
      });
    },

    deleteProject: async (projectId: string) => {
      await deleteProjectAndMedia(projectId);
      const remaining = await loadAllProjectsFromDb();
      let nextActive = get().activeProject;

      if (nextActive?.id === projectId) {
        clearMediaUrlCache();
        nextActive = remaining[0] ?? (await createBlankProject('Dự án mới'));
      }
      const summaries = await listProjectSummaries();
      set({
        activeProject: nextActive,
        selectedPageId: nextActive?.pages[0]?.id ?? null,
        selectedSlotIndex: 0,
        projectsMeta: summaries,
        past: [],
        future: [],
      });
    },

    openImportedProject: async (project: PortfolioProject) => {
      const summaries = await listProjectSummaries();
      clearMediaUrlCache();
      set({
        activeProject: project,
        selectedPageId: project.pages[0]?.id ?? null,
        selectedSlotIndex: 0,
        projectsMeta: summaries,
        past: [],
        future: [],
        lastSavedAt: project.updatedAt,
      });
    },

    renameActiveProject: (name: string) => {
      commitProjectChange((draft) => {
        draft.name = name;
        return draft;
      });
    },

    selectPage: (pageId: string) => {
      set({ selectedPageId: pageId, selectedSlotIndex: 0 });
    },

    selectSlot: (slotIndex: number) => {
      set({ selectedSlotIndex: slotIndex });
    },

    undo: () => {
      const { past, activeProject, future } = get();
      if (past.length === 0 || !activeProject) return;
      const previous = past[past.length - 1];
      const nextPast = past.slice(0, -1);
      const nextFuture = [activeProject, ...future].slice(0, MAX_HISTORY);

      const pageStillExists = previous.pages.some((p) => p.id === get().selectedPageId);
      set({
        activeProject: previous,
        past: nextPast,
        future: nextFuture,
        selectedPageId: pageStillExists ? get().selectedPageId : previous.pages[0]?.id ?? null,
      });
      schedulePersist(previous);
    },

    redo: () => {
      const { past, activeProject, future } = get();
      if (future.length === 0 || !activeProject) return;
      const next = future[0];
      const nextFuture = future.slice(1);
      const nextPast = [...past, activeProject].slice(-MAX_HISTORY);

      const pageStillExists = next.pages.some((p) => p.id === get().selectedPageId);
      set({
        activeProject: next,
        past: nextPast,
        future: nextFuture,
        selectedPageId: pageStillExists ? get().selectedPageId : next.pages[0]?.id ?? null,
      });
      schedulePersist(next);
    },

    updateSettings: (patch: Partial<ProjectSettings>) => {
      commitProjectChange((draft) => {
        draft.settings = { ...draft.settings, ...patch };
        return draft;
      });
    },

    addFloorPlan: (fp: FloorPlan) => {
      commitProjectChange((draft) => {
        draft.settings.floorPlans.push(fp);
        draft.settings.showFloorPlanBox = true;
        return draft;
      });
    },

    renameFloorPlan: (floorPlanId: string, name: string) => {
      commitProjectChange((draft) => {
        const target = draft.settings.floorPlans.find((f) => f.id === floorPlanId);
        if (target) target.name = name;
        return draft;
      });
    },

    removeFloorPlan: (floorPlanId: string) => {
      commitProjectChange((draft) => {
        draft.settings.floorPlans = draft.settings.floorPlans.filter((f) => f.id !== floorPlanId);
        for (const page of draft.pages) {
          if (page.floorPlanId === floorPlanId) {
            page.floorPlanId = undefined;
          }
        }
        return draft;
      });
    },

    addPage: (type: PageType, afterPageId?: string) => {
      const newPageId = crypto.randomUUID();
      commitProjectChange(
        (draft) => {
          const defaultLayout: LayoutId =
            type === 'cover' ? 'cover-1' : type === 'divider' ? 'divider-1' : 'content-1';
          const slotCount = requiredSlotCountForLayout(defaultLayout);

          const newPage: PortfolioPage = {
            id: newPageId,
            order: draft.pages.length,
            type,
            layoutId: defaultLayout,
            roomName: type === 'divider' ? 'KHÔNG GIAN MỚI' : '',
            subTitle: type === 'cover' ? 'PHƯƠNG ÁN PHỐI CẢNH 3D NỘI THẤT' : undefined,
            images: ensureSlotCount([], slotCount),
            cameraPin: type === 'content' ? { x: 50, y: 50, angle: 0, visible: true } : undefined,
            paddingMode: 'bleed',
          };

          const insertAfter = afterPageId ?? get().selectedPageId;
          const idx = insertAfter ? draft.pages.findIndex((p) => p.id === insertAfter) : -1;
          if (idx >= 0) {
            draft.pages.splice(idx + 1, 0, newPage);
          } else {
            draft.pages.push(newPage);
          }

          draft.pages.forEach((p, i) => {
            p.order = i;
          });
          return draft;
        },
        { nextSelectedPageId: newPageId },
      );
      set({ selectedSlotIndex: 0 });
    },

    duplicatePage: (pageId: string) => {
      const newPageId = crypto.randomUUID();
      commitProjectChange(
        (draft) => {
          const idx = draft.pages.findIndex((p) => p.id === pageId);
          if (idx < 0) return draft;
          const copy = structuredClone(draft.pages[idx]);
          copy.id = newPageId;
          copy.images = copy.images.map((s) => ({ ...s, id: crypto.randomUUID() }));
          draft.pages.splice(idx + 1, 0, copy);
          draft.pages.forEach((p, i) => {
            p.order = i;
          });
          return draft;
        },
        { nextSelectedPageId: newPageId },
      );
    },

    deletePage: (pageId: string) => {
      const current = get().activeProject;
      if (!current || current.pages.length <= 1) return;
      const idx = current.pages.findIndex((p) => p.id === pageId);
      const nextSelected =
        current.pages[idx + 1]?.id ?? current.pages[idx - 1]?.id ?? current.pages[0]?.id;

      commitProjectChange(
        (draft) => {
          draft.pages = draft.pages.filter((p) => p.id !== pageId);
          draft.pages.forEach((p, i) => {
            p.order = i;
          });
          return draft;
        },
        { nextSelectedPageId: get().selectedPageId === pageId ? nextSelected : get().selectedPageId ?? undefined },
      );
    },

    reorderPages: (oldIndex: number, newIndex: number) => {
      if (oldIndex === newIndex) return;
      commitProjectChange((draft) => {
        const [moved] = draft.pages.splice(oldIndex, 1);
        if (!moved) return draft;
        draft.pages.splice(newIndex, 0, moved);
        draft.pages.forEach((p, i) => {
          p.order = i;
        });
        return draft;
      });
    },

    updatePage: (pageId: string, patch: Partial<PortfolioPage>) => {
      commitProjectChange((draft) => {
        const target = draft.pages.find((p) => p.id === pageId);
        if (target) {
          Object.assign(target, patch);
        }
        return draft;
      });
    },

    changePageLayout: (pageId: string, layoutId: LayoutId) => {
      commitProjectChange((draft) => {
        const target = draft.pages.find((p) => p.id === pageId);
        if (!target) return draft;
        target.layoutId = layoutId;
        const needed = requiredSlotCountForLayout(layoutId);
        target.images = ensureSlotCount(target.images, needed);
        if (layoutId === 'content-3') {
          target.splitOrientation = target.splitOrientation ?? 'horizontal';
          target.splitRatio = target.splitRatio ?? '50-50';
        }
        return draft;
      });
      set({ selectedSlotIndex: 0 });
    },

    updateSlot: (pageId: string, slotIndex: number, patch: Partial<PageImageSlot>) => {
      commitProjectChange((draft) => {
        const target = draft.pages.find((p) => p.id === pageId);
        if (!target) return draft;
        target.images = ensureSlotCount(target.images, slotIndex + 1);
        target.images[slotIndex] = { ...target.images[slotIndex], ...patch };
        return draft;
      });
    },

    assignImageToSlot: (pageId: string, slotIndex: number, imageId: string | undefined) => {
      commitProjectChange((draft) => {
        const target = draft.pages.find((p) => p.id === pageId);
        if (!target) return draft;
        target.images = ensureSlotCount(target.images, slotIndex + 1);
        target.images[slotIndex] = {
          ...target.images[slotIndex],
          imageId,
          zoom: 1,
          offsetX: 0,
          offsetY: 0,
        };
        return draft;
      });
    },

    updateCameraPin: (pageId: string, patch: Partial<CameraPin>) => {
      commitProjectChange((draft) => {
        const target = draft.pages.find((p) => p.id === pageId);
        if (!target) return draft;
        const currentPin = target.cameraPin ?? { x: 50, y: 50, angle: 0, visible: true };
        target.cameraPin = { ...currentPin, ...patch };
        return draft;
      });
    },

    copyPinFromPreviousPage: (pageId: string) => {
      const current = get().activeProject;
      if (!current) return false;
      const idx = current.pages.findIndex((p) => p.id === pageId);
      if (idx <= 0) return false;
      const prevPin = findPreviousCameraPin(current.pages, idx);
      if (!prevPin) return false;

      commitProjectChange((draft) => {
        const target = draft.pages.find((p) => p.id === pageId);
        if (target) {
          target.cameraPin = { ...prevPin, visible: true };
        }
        return draft;
      });
      return true;
    },

    applyBatchGenerate: (rooms: BatchRoomInput[], mode: 'replace' | 'append') => {
      const generatedPages: PortfolioPage[] = [];

      if (mode === 'replace') {
        const firstImageId = rooms.find((r) => r.imageIds.length > 0)?.imageIds[0];
        generatedPages.push({
          id: crypto.randomUUID(),
          order: 0,
          type: 'cover',
          layoutId: 'cover-1',
          roomName: '',
          subTitle: 'PHƯƠNG ÁN PHỐI CẢNH 3D NỘI THẤT',
          images: [
            {
              ...createEmptySlot(),
              imageId: firstImageId,
            },
          ],
          paddingMode: 'bleed',
        });
      }

      for (const room of rooms) {
        const roomTitle = room.roomName.trim() || 'KHÔNG GIAN MỚI';
        generatedPages.push({
          id: crypto.randomUUID(),
          order: 0,
          type: 'divider',
          layoutId: 'divider-1',
          roomName: roomTitle,
          floorPlanId: room.floorPlanId,
          images: [createEmptySlot(), createEmptySlot(), createEmptySlot()],
          paddingMode: 'bleed',
        });

        const perPage =
          room.contentLayout === 'content-3'
            ? 2
            : room.contentLayout === 'content-4'
              ? 3
              : 1;

        if (room.imageIds.length === 0) {
          generatedPages.push({
            id: crypto.randomUUID(),
            order: 0,
            type: 'content',
            layoutId: room.contentLayout,
            roomName: roomTitle,
            images: ensureSlotCount([], perPage),
            cameraPin: { x: 50, y: 50, angle: 0, visible: true },
            paddingMode: room.contentLayout === 'content-3' || room.contentLayout === 'content-4' ? 'framed' : 'bleed',
            splitOrientation: room.contentLayout === 'content-3' ? 'horizontal' : undefined,
            splitRatio: room.contentLayout === 'content-3' ? '50-50' : undefined,
          });
          continue;
        }

        for (let i = 0; i < room.imageIds.length; i += perPage) {
          const chunk = room.imageIds.slice(i, i + perPage);
          const slots = ensureSlotCount(
            chunk.map((imgId) => ({
              ...createEmptySlot(),
              imageId: imgId,
            })),
            perPage,
          );

          generatedPages.push({
            id: crypto.randomUUID(),
            order: 0,
            type: 'content',
            layoutId: room.contentLayout,
            roomName: roomTitle,
            images: slots,
            cameraPin: { x: 50, y: 50, angle: 0, visible: true },
            paddingMode: room.contentLayout === 'content-3' || room.contentLayout === 'content-4' ? 'framed' : 'bleed',
            splitOrientation: room.contentLayout === 'content-3' ? 'horizontal' : undefined,
            splitRatio: room.contentLayout === 'content-3' ? '50-50' : undefined,
          });
        }
      }

      if (generatedPages.length === 0) return;

      commitProjectChange(
        (draft) => {
          if (mode === 'replace') {
            draft.pages = generatedPages;
          } else {
            draft.pages.push(...generatedPages);
          }
          draft.pages.forEach((p, idx) => {
            p.order = idx;
          });
          return draft;
        },
        { nextSelectedPageId: generatedPages[0].id },
      );
    },
  };
});
