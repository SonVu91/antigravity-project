import { create } from 'zustand';
import { temporal } from 'zundo';
import { v4 as uuidv4 } from 'uuid';
import {
  buildWallsFromVertices,
  createDefaultProject,
  createLShapeRoom,
  createRectRoom,
  createUShapeRoom,
  MEP_LABELS,
  type Beam,
  type ColumnItem,
  type CompanyProfile,
  type CurtainBox,
  type DiagonalCheck,
  type DoorSubType,
  type FloorLevel,
  type MepCategory,
  type MepPoint,
  type Opening,
  type PhotoAnnotation,
  type PhotoItem,
  type ProjectData,
  type ProjectMeta,
  type RoomData,
  type Vertex,
  type VoiceNoteItem,
  type Wall,
  type WindowSubType,
} from '../core/schema';
import {
  applyDiagonalSkew,
  updateWallLength,
} from '../core/solver';
import {
  loadCompanyProfile,
  loadLatestProjectFromDb,
  loadUiSetting,
  requestPersistentStorage,
  saveCompanyProfile,
  saveProjectToDb,
  saveUiSetting,
} from '../core/storage';
import { getWallLengthMm } from '../core/geometry';

export type ActiveTab = 'plan' | 'matrix' | 'elevation' | 'export';
export type ActiveLayer = 'architecture' | 'mep';
export type PlanTool =
  | 'select'
  | 'freehand'
  | 'door'
  | 'window'
  | 'column'
  | 'cos'
  | 'beam'
  | 'curtain'
  | 'diagonal'
  | 'mep';
export type ThemeMode = 'dark' | 'sunlight';

export interface KeypadTarget {
  kind:
    | 'wall_length'
    | 'wall_thickness'
    | 'ceiling_height'
    | 'opening_width'
    | 'opening_offset'
    | 'opening_height'
    | 'opening_sill'
    | 'diagonal_length';
  wallId?: string;
  itemId?: string;
  label: string;
  initialValue: number;
  allowLock?: boolean;
  locked?: boolean;
}

export interface SelectedElement {
  kind: 'wall' | 'opening' | 'column' | 'mep' | 'cos' | 'beam' | 'curtain' | 'diagonal';
  id: string;
  wallId?: string;
}

interface SurveyState {
  project: ProjectData;
  activeRoomId: string;
  activeTab: ActiveTab;
  activeLayer: ActiveLayer;
  activeTool: PlanTool;
  activeMepCategory: MepCategory;
  activeDoorSubType: DoorSubType;
  activeWindowSubType: WindowSubType;
  freeAngleMode: boolean;
  palmRejection: boolean;
  theme: ThemeMode;
  storagePersisted: boolean;
  hydrated: boolean;
  selected: SelectedElement | null;
  keypadTarget: KeypadTarget | null;
  lastSolverWarning: string | null;
  companyProfile: CompanyProfile;

  // Lifecycle
  hydrateFromDb: () => Promise<void>;
  setProject: (project: ProjectData) => void;
  createNewProject: (name?: string) => void;
  updateProjectMeta: (patch: Partial<ProjectMeta>) => void;
  updateCompanyProfile: (patch: Partial<CompanyProfile>) => void;

  // UI toggles
  setActiveTab: (tab: ActiveTab) => void;
  setActiveLayer: (layer: ActiveLayer) => void;
  setActiveTool: (tool: PlanTool) => void;
  setActiveMepCategory: (cat: MepCategory) => void;
  setActiveDoorSubType: (sub: DoorSubType) => void;
  setActiveWindowSubType: (sub: WindowSubType) => void;
  toggleFreeAngleMode: () => void;
  togglePalmRejection: () => void;
  toggleTheme: () => void;
  setSelected: (sel: SelectedElement | null) => void;
  openKeypad: (target: KeypadTarget) => void;
  closeKeypad: () => void;
  clearSolverWarning: () => void;

  // Room CRUD
  selectRoom: (roomId: string) => void;
  addRoom: (template: 'rect' | 'L' | 'U' | 'empty', name?: string) => void;
  duplicateActiveRoom: () => void;
  renameRoom: (roomId: string, name: string) => void;
  deleteRoom: (roomId: string) => void;
  applyRoomTemplate: (template: 'rect' | 'L' | 'U') => void;
  replaceRoomPolygon: (vertices: Vertex[]) => void;
  setCeilingHeight: (heightMm: number) => void;

  // Wall operations
  setWallLength: (wallId: string, lengthMm: number) => void;
  setWallThickness: (wallId: string, thicknessMm: number) => void;
  toggleWallLock: (wallId: string) => void;
  updateWallProps: (wallId: string, patch: Partial<Pick<Wall, 'label' | 'thickness' | 'isFacade' | 'locked'>>) => void;

  // Openings (Door / Window)
  addOpening: (wallId: string, opening: Omit<Opening, 'id'>) => string;
  updateOpening: (wallId: string, openingId: string, patch: Partial<Opening>) => void;
  deleteOpening: (wallId: string, openingId: string) => void;

  // Columns / Shafts
  addColumn: (col: Omit<ColumnItem, 'id'>) => string;
  updateColumn: (colId: string, patch: Partial<ColumnItem>) => void;
  deleteColumn: (colId: string) => void;

  // Beams & Curtain boxes
  addBeam: (wallId: string, beam: Omit<Beam, 'id'>) => string;
  updateBeam: (wallId: string, beamId: string, patch: Partial<Beam>) => void;
  deleteBeam: (wallId: string, beamId: string) => void;

  addCurtainBox: (wallId: string, cb: Omit<CurtainBox, 'id'>) => string;
  updateCurtainBox: (wallId: string, cbId: string, patch: Partial<CurtainBox>) => void;
  deleteCurtainBox: (wallId: string, cbId: string) => void;

  // Floor Levels (Cos) & Diagonals
  addFloorLevel: (fl: Omit<FloorLevel, 'id'>) => string;
  updateFloorLevel: (flId: string, patch: Partial<FloorLevel>) => void;
  deleteFloorLevel: (flId: string) => void;

  addDiagonal: (vStart: string, vEnd: string, measuredLength: number) => string;
  updateDiagonalLength: (diagId: string, measuredLength: number) => void;
  applyDiagonalToGeometry: (diagId: string) => void;
  deleteDiagonal: (diagId: string) => void;

  // MEP Points
  addMepPoint: (wallId: string, point: Omit<MepPoint, 'id'>) => string;
  updateMepPoint: (wallId: string, mepId: string, patch: Partial<MepPoint>) => void;
  deleteMepPoint: (wallId: string, mepId: string) => void;

  // Photos & Voice notes
  addWallPhoto: (wallId: string, photo: Omit<PhotoItem, 'id'>) => string;
  updatePhotoCaption: (wallId: string, photoId: string, caption: string) => void;
  setPhotoAnnotations: (wallId: string, photoId: string, annotations: PhotoAnnotation[]) => void;
  deleteWallPhoto: (wallId: string, photoId: string) => void;

  addWallVoiceNote: (wallId: string, note: Omit<VoiceNoteItem, 'id'>) => string;
  deleteWallVoiceNote: (wallId: string, noteId: string) => void;
}

const initialProject = createDefaultProject();
let saveTimer: ReturnType<typeof setTimeout> | null = null;

function schedulePersistProject(project: ProjectData) {
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    saveProjectToDb(project).catch(() => {});
  }, 350);
}

function mapActiveRoom(
  state: SurveyState,
  updater: (room: RoomData) => RoomData
): { project: ProjectData } {
  const nextProject: ProjectData = {
    ...state.project,
    rooms: state.project.rooms.map((r) =>
      r.roomId === state.activeRoomId ? updater(r) : r
    ),
  };
  schedulePersistProject(nextProject);
  return { project: nextProject };
}

export const useSurveyStore = create<SurveyState>()(
  temporal(
    (set, get) => ({
      project: initialProject,
      activeRoomId: initialProject.rooms[0].roomId,
      activeTab: 'plan',
      activeLayer: 'architecture',
      activeTool: 'select',
      activeMepCategory: 'outlet',
      activeDoorSubType: 'single_swing',
      activeWindowSubType: 'casement',
      freeAngleMode: false,
      palmRejection: false,
      theme: 'dark',
      storagePersisted: false,
      hydrated: false,
      selected: null,
      keypadTarget: null,
      lastSolverWarning: null,
      companyProfile: {
        companyName: 'CÔNG TY THIẾT KẾ & THI CÔNG NỘI THẤT',
        phone: '',
        website: '',
        defaultSurveyor: 'Kỹ thuật viên',
      },

      hydrateFromDb: async () => {
        const persisted = await requestPersistentStorage();
        const [savedProject, companyProfile, savedTheme, savedPalm] = await Promise.all([
          loadLatestProjectFromDb(),
          loadCompanyProfile(),
          loadUiSetting<ThemeMode>('theme', 'dark'),
          loadUiSetting<boolean>('palmRejection', false),
        ]);
        if (savedProject && savedProject.rooms.length > 0) {
          set({
            project: savedProject,
            activeRoomId: savedProject.rooms[0].roomId,
            companyProfile,
            theme: savedTheme,
            palmRejection: savedPalm,
            storagePersisted: persisted,
            hydrated: true,
          });
        } else {
          await saveProjectToDb(get().project);
          set({
            companyProfile,
            theme: savedTheme,
            palmRejection: savedPalm,
            storagePersisted: persisted,
            hydrated: true,
          });
        }
      },

      setProject: (project) => {
        schedulePersistProject(project);
        set({
          project,
          activeRoomId: project.rooms[0]?.roomId ?? '',
          selected: null,
          keypadTarget: null,
        });
      },

      createNewProject: (name) => {
        const proj = createDefaultProject();
        if (name) proj.meta.name = name;
        proj.meta.surveyor = get().companyProfile.defaultSurveyor || 'Kỹ thuật viên';
        schedulePersistProject(proj);
        set({
          project: proj,
          activeRoomId: proj.rooms[0].roomId,
          selected: null,
          keypadTarget: null,
        });
      },

      updateProjectMeta: (patch) => {
        set((state) => {
          const next = { ...state.project, meta: { ...state.project.meta, ...patch } };
          schedulePersistProject(next);
          return { project: next };
        });
      },

      updateCompanyProfile: (patch) => {
        set((state) => {
          const next = { ...state.companyProfile, ...patch };
          saveCompanyProfile(next).catch(() => {});
          return { companyProfile: next };
        });
      },

      setActiveTab: (activeTab) => set({ activeTab, keypadTarget: null }),
      setActiveLayer: (activeLayer) =>
        set((s) => ({
          activeLayer,
          activeTool: activeLayer === 'mep' ? 'mep' : s.activeTool === 'mep' ? 'select' : s.activeTool,
        })),
      setActiveTool: (activeTool) => set({ activeTool }),
      setActiveMepCategory: (activeMepCategory) => set({ activeMepCategory, activeTool: 'mep', activeLayer: 'mep' }),
      setActiveDoorSubType: (activeDoorSubType) => set({ activeDoorSubType, activeTool: 'door' }),
      setActiveWindowSubType: (activeWindowSubType) => set({ activeWindowSubType, activeTool: 'window' }),
      toggleFreeAngleMode: () => set((s) => ({ freeAngleMode: !s.freeAngleMode })),
      togglePalmRejection: () =>
        set((s) => {
          const next = !s.palmRejection;
          saveUiSetting('palmRejection', next).catch(() => {});
          return { palmRejection: next };
        }),
      toggleTheme: () =>
        set((s) => {
          const next: ThemeMode = s.theme === 'dark' ? 'sunlight' : 'dark';
          saveUiSetting('theme', next).catch(() => {});
          return { theme: next };
        }),
      setSelected: (selected) => set({ selected }),
      openKeypad: (keypadTarget) => set({ keypadTarget }),
      closeKeypad: () => set({ keypadTarget: null }),
      clearSolverWarning: () => set({ lastSolverWarning: null }),

      selectRoom: (roomId) => set({ activeRoomId: roomId, selected: null, keypadTarget: null }),

      addRoom: (template, name) => {
        const count = get().project.rooms.length + 1;
        const roomName = name || `Phòng ${count}`;
        let newRoom: RoomData;
        if (template === 'L') newRoom = createLShapeRoom(roomName);
        else if (template === 'U') newRoom = createUShapeRoom(roomName);
        else if (template === 'empty') {
          newRoom = {
            roomId: uuidv4(),
            name: roomName,
            coordinateConvention: 'inner_face_cw',
            ceilingHeight: 2700,
            defaultWallThickness: 110,
            vertices: [],
            walls: [],
            columns: [],
            floorLevels: [],
            diagonals: [],
          };
        } else {
          newRoom = createRectRoom(roomName, 3600, 4200, 2700);
        }
        set((state) => {
          const next = { ...state.project, rooms: [...state.project.rooms, newRoom] };
          schedulePersistProject(next);
          return { project: next, activeRoomId: newRoom.roomId, selected: null };
        });
      },

      duplicateActiveRoom: () => {
        const state = get();
        const cur = state.project.rooms.find((r) => r.roomId === state.activeRoomId);
        if (!cur) return;
        const cloned: RoomData = JSON.parse(JSON.stringify(cur));
        cloned.roomId = uuidv4();
        cloned.name = `${cur.name} (Bản sao)`;
        set((s) => {
          const next = { ...s.project, rooms: [...s.project.rooms, cloned] };
          schedulePersistProject(next);
          return { project: next, activeRoomId: cloned.roomId, selected: null };
        });
      },

      renameRoom: (roomId, name) => {
        set((state) => {
          const next = {
            ...state.project,
            rooms: state.project.rooms.map((r) => (r.roomId === roomId ? { ...r, name } : r)),
          };
          schedulePersistProject(next);
          return { project: next };
        });
      },

      deleteRoom: (roomId) => {
        set((state) => {
          if (state.project.rooms.length <= 1) return state;
          const remaining = state.project.rooms.filter((r) => r.roomId !== roomId);
          const next = { ...state.project, rooms: remaining };
          schedulePersistProject(next);
          return {
            project: next,
            activeRoomId: state.activeRoomId === roomId ? remaining[0].roomId : state.activeRoomId,
            selected: null,
          };
        });
      },

      applyRoomTemplate: (template) => {
        set((state) =>
          mapActiveRoom(state, (room) => {
            const tpl =
              template === 'L'
                ? createLShapeRoom(room.name)
                : template === 'U'
                  ? createUShapeRoom(room.name)
                  : createRectRoom(room.name, 3600, 4200, room.ceilingHeight || 2700);
            return { ...tpl, roomId: room.roomId, name: room.name };
          })
        );
      },

      replaceRoomPolygon: (vertices) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            vertices,
            walls: buildWallsFromVertices(vertices, room.defaultWallThickness || 110),
            columns: [],
            diagonals: [],
          }))
        );
      },

      setCeilingHeight: (heightMm) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({ ...room, ceilingHeight: Math.max(0, Math.round(heightMm)) }))
        );
      },

      setWallLength: (wallId, lengthMm) => {
        let warning: string | null = null;
        set((state) => {
          const res = mapActiveRoom(state, (room) => {
            const solved = updateWallLength(room, wallId, Math.round(lengthMm));
            if (solved.lockedConflict) {
              const sign = solved.discrepancyMm > 0 ? '+' : '';
              warning = `Tường đối diện đã Khóa (Lock). Ghi nhận sai số thực tế: ${sign}${solved.discrepancyMm} mm.`;
            }
            return solved.room;
          });
          return { ...res, lastSolverWarning: warning };
        });
      },

      setWallThickness: (wallId, thicknessMm) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, thickness: Math.max(20, Math.round(thicknessMm)) } : w
            ),
          }))
        );
      },

      toggleWallLock: (wallId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) => (w.id === wallId ? { ...w, locked: !w.locked } : w)),
          }))
        );
      },

      updateWallProps: (wallId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) => (w.id === wallId ? { ...w, ...patch } : w)),
          }))
        );
      },

      addOpening: (wallId, opening) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) => {
              if (w.id !== wallId) return w;
              const wallLen = getWallLengthMm(room, w);
              const clampedWidth = Math.min(opening.width, Math.max(200, wallLen - 100));
              const clampedOffset = Math.max(0, Math.min(opening.offsetFromStart, Math.max(0, wallLen - clampedWidth)));
              return {
                ...w,
                openings: [
                  ...w.openings,
                  { ...opening, id, width: Math.round(clampedWidth), offsetFromStart: Math.round(clampedOffset) },
                ],
              };
            }),
          }))
        );
        return id;
      },

      updateOpening: (wallId, openingId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? {
                    ...w,
                    openings: w.openings.map((op) => (op.id === openingId ? { ...op, ...patch } : op)),
                  }
                : w
            ),
          }))
        );
      },

      deleteOpening: (wallId, openingId) => {
        set((state) => ({
          ...mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, openings: w.openings.filter((op) => op.id !== openingId) } : w
            ),
          })),
          selected: null,
        }));
      },

      addColumn: (col) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            columns: [...room.columns, { ...col, id }],
          }))
        );
        return id;
      },

      updateColumn: (colId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            columns: room.columns.map((c) => (c.id === colId ? { ...c, ...patch } : c)),
          }))
        );
      },

      deleteColumn: (colId) => {
        set((state) => ({
          ...mapActiveRoom(state, (room) => ({
            ...room,
            columns: room.columns.filter((c) => c.id !== colId),
          })),
          selected: null,
        }));
      },

      addBeam: (wallId, beam) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, beams: [...w.beams, { ...beam, id }] } : w
            ),
          }))
        );
        return id;
      },

      updateBeam: (wallId, beamId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? { ...w, beams: w.beams.map((b) => (b.id === beamId ? { ...b, ...patch } : b)) }
                : w
            ),
          }))
        );
      },

      deleteBeam: (wallId, beamId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, beams: w.beams.filter((b) => b.id !== beamId) } : w
            ),
          }))
        );
      },

      addCurtainBox: (wallId, cb) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, curtainBoxes: [...w.curtainBoxes, { ...cb, id }] } : w
            ),
          }))
        );
        return id;
      },

      updateCurtainBox: (wallId, cbId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? {
                    ...w,
                    curtainBoxes: w.curtainBoxes.map((c) => (c.id === cbId ? { ...c, ...patch } : c)),
                  }
                : w
            ),
          }))
        );
      },

      deleteCurtainBox: (wallId, cbId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, curtainBoxes: w.curtainBoxes.filter((c) => c.id !== cbId) } : w
            ),
          }))
        );
      },

      addFloorLevel: (fl) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            floorLevels: [...room.floorLevels, { ...fl, id }],
          }))
        );
        return id;
      },

      updateFloorLevel: (flId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            floorLevels: room.floorLevels.map((f) => (f.id === flId ? { ...f, ...patch } : f)),
          }))
        );
      },

      deleteFloorLevel: (flId) => {
        set((state) => ({
          ...mapActiveRoom(state, (room) => ({
            ...room,
            floorLevels: room.floorLevels.filter((f) => f.id !== flId),
          })),
          selected: null,
        }));
      },

      addDiagonal: (vStart, vEnd, measuredLength) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            diagonals: [
              ...room.diagonals,
              { id, vStart, vEnd, measuredLength: Math.round(measuredLength), applied: false },
            ],
          }))
        );
        return id;
      },

      updateDiagonalLength: (diagId, measuredLength) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            diagonals: room.diagonals.map((d) =>
              d.id === diagId ? { ...d, measuredLength: Math.round(measuredLength), applied: false } : d
            ),
          }))
        );
      },

      applyDiagonalToGeometry: (diagId) => {
        set((state) => mapActiveRoom(state, (room) => applyDiagonalSkew(room, diagId)));
      },

      deleteDiagonal: (diagId) => {
        set((state) => ({
          ...mapActiveRoom(state, (room) => ({
            ...room,
            diagonals: room.diagonals.filter((d) => d.id !== diagId),
          })),
          selected: null,
        }));
      },

      addMepPoint: (wallId, point) => {
        const id = uuidv4();
        const meta = MEP_LABELS[point.category];
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? {
                    ...w,
                    mepPoints: [
                      ...w.mepPoints,
                      {
                        ...point,
                        id,
                        elevationZ: point.elevationZ ?? meta.defaultZ,
                        note: point.note || meta.name,
                      },
                    ],
                  }
                : w
            ),
          }))
        );
        return id;
      },

      updateMepPoint: (wallId, mepId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? {
                    ...w,
                    mepPoints: w.mepPoints.map((m) => (m.id === mepId ? { ...m, ...patch } : m)),
                  }
                : w
            ),
          }))
        );
      },

      deleteMepPoint: (wallId, mepId) => {
        set((state) => ({
          ...mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, mepPoints: w.mepPoints.filter((m) => m.id !== mepId) } : w
            ),
          })),
          selected: null,
        }));
      },

      addWallPhoto: (wallId, photo) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, photos: [...w.photos, { ...photo, id }] } : w
            ),
          }))
        );
        return id;
      },

      updatePhotoCaption: (wallId, photoId, caption) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? {
                    ...w,
                    photos: w.photos.map((p) => (p.id === photoId ? { ...p, caption } : p)),
                  }
                : w
            ),
          }))
        );
      },

      setPhotoAnnotations: (wallId, photoId, annotations) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? {
                    ...w,
                    photos: w.photos.map((p) => (p.id === photoId ? { ...p, annotations } : p)),
                  }
                : w
            ),
          }))
        );
      },

      deleteWallPhoto: (wallId, photoId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, photos: w.photos.filter((p) => p.id !== photoId) } : w
            ),
          }))
        );
      },

      addWallVoiceNote: (wallId, note) => {
        const id = uuidv4();
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId ? { ...w, voiceNotes: [...w.voiceNotes, { ...note, id }] } : w
            ),
          }))
        );
        return id;
      },

      deleteWallVoiceNote: (wallId, noteId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? { ...w, voiceNotes: w.voiceNotes.filter((vn) => vn.id !== noteId) }
                : w
            ),
          }))
        );
      },
    }),
    {
      limit: 50,
      partialize: (state) => ({
        project: state.project,
        activeRoomId: state.activeRoomId,
      }),
    }
  )
);

export function useActiveRoom(): RoomData | undefined {
  return useSurveyStore((s) => s.project.rooms.find((r) => r.roomId === s.activeRoomId));
}
