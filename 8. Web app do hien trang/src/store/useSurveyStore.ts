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
  type RoomMepPoint,
  type Vertex,
  type VoiceNoteItem,
  type Wall,
  type WindowSubType,
} from '../core/schema';
import {
  applyDiagonalSkew,
  applyWallSkewToMeasured,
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
import {
  clampArcSagitta,
  computeWallArcGeometry,
  filletRoomCorner,
  getColumnWorldRect,
  getWallChordLengthMm,
  getWallLengthMm,
  getWallOutwardNormal,
  getWallUnitVector,
  getWallVertices,
  isWallCurved,
  sagittaFromRadius,
  snapColumnToNearestWall,
  type GeometryDisplayMode,
} from '../core/geometry';
import { wallLabelForIndex } from '../core/schema';

export type ActiveTab = 'plan' | 'matrix' | 'elevation' | 'export';
export type ActiveLayer = 'architecture' | 'mep';
export type DrawSubMode = 'polyline' | 'freehand';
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
    | 'wall_measured_total'
    | 'wall_thickness'
    | 'wall_arc_sagitta'
    | 'wall_arc_radius'
    | 'vertex_fillet_radius'
    | 'ceiling_height'
    | 'opening_width'
    | 'opening_offset'
    | 'opening_offset_right'
    | 'opening_height'
    | 'opening_sill'
    | 'diagonal_length'
    | 'beam_drop'
    | 'beam_depth'
    | 'beam_length'
    | 'beam_offset'
    | 'curtain_width'
    | 'curtain_depth'
    | 'curtain_length'
    | 'curtain_offset'
    | 'column_width'
    | 'column_depth'
    | 'column_circumference'
    | 'column_offset'
    | 'column_offset_right'
    | 'column_x'
    | 'column_y'
    | 'column_ray_left'
    | 'column_ray_right'
    | 'column_ray_top'
    | 'column_ray_bottom'
    | 'mep_offset'
    | 'mep_offset_right'
    | 'mep_z'
    | 'room_mep_x'
    | 'room_mep_y'
    | 'room_mep_z'
    | 'room_mep_ray_left'
    | 'room_mep_ray_right'
    | 'room_mep_ray_top'
    | 'room_mep_ray_bottom'
    | 'cos_value';
  wallId?: string;
  itemId?: string;
  label: string;
  initialValue: number;
  allowLock?: boolean;
  locked?: boolean;
  allowNegative?: boolean;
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
  drawSubMode: DrawSubMode;
  activeMepCategory: MepCategory;
  activeDoorSubType: DoorSubType;
  activeWindowSubType: WindowSubType;
  freeAngleMode: boolean;
  geometryMode: GeometryDisplayMode;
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
  createNewProject: (meta?: Partial<ProjectMeta> | string) => void;
  updateProjectMeta: (patch: Partial<ProjectMeta>) => void;
  updateCompanyProfile: (patch: Partial<CompanyProfile>) => void;

  // UI toggles
  setActiveTab: (tab: ActiveTab) => void;
  setActiveLayer: (layer: ActiveLayer) => void;
  setActiveTool: (tool: PlanTool) => void;
  setDrawSubMode: (mode: DrawSubMode) => void;
  setActiveMepCategory: (cat: MepCategory) => void;
  setActiveDoorSubType: (sub: DoorSubType) => void;
  setActiveWindowSubType: (sub: WindowSubType) => void;
  toggleFreeAngleMode: () => void;
  setGeometryMode: (mode: GeometryDisplayMode) => void;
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
  replaceRoomPolygon: (vertices: Vertex[], wallSagittas?: number[]) => void;
  setCeilingHeight: (heightMm: number) => void;

  // Wall operations
  setWallLength: (wallId: string, lengthMm: number) => void;
  setWallMeasuredTotal: (wallId: string, measuredMm: number) => void;
  setWallArcSagitta: (wallId: string, sagittaMm: number, measured?: boolean) => void;
  setWallArcRadius: (wallId: string, radiusMm: number, direction?: 1 | -1, measured?: boolean) => void;
  filletVertex: (vertexId: string, radiusMm: number) => void;
  applyWallSkew: (wallId: string) => void;
  setDatumWall: (wallId: string) => void;
  setWallThickness: (wallId: string, thicknessMm: number) => void;
  toggleWallLock: (wallId: string) => void;
  updateWallProps: (wallId: string, patch: Partial<Pick<Wall, 'label' | 'thickness' | 'isFacade' | 'locked'>>) => void;
  splitWall: (wallId: string) => void;
  addWallAlcove: (wallId: string, alcoveWidth?: number, alcoveDepth?: number) => void;
  moveVertex: (vertexId: string, x: number, y: number) => void;

  // Openings (Door / Window)
  addOpening: (wallId: string, opening: Omit<Opening, 'id'>) => string;
  updateOpening: (wallId: string, openingId: string, patch: Partial<Opening>) => void;
  deleteOpening: (wallId: string, openingId: string) => void;

  // Columns / Shafts
  addColumn: (col: Omit<ColumnItem, 'id'>) => string;
  updateColumn: (colId: string, patch: Partial<ColumnItem>) => void;
  snapColumnToWall: (colId: string) => void;
  detachColumnFromWall: (colId: string) => void;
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

  // MEP Points (wall-mounted & free room interior/ceiling)
  addMepPoint: (wallId: string, point: Omit<MepPoint, 'id'>) => string;
  updateMepPoint: (wallId: string, mepId: string, patch: Partial<MepPoint>) => void;
  deleteMepPoint: (wallId: string, mepId: string) => void;
  addRoomMepPoint: (point: Omit<RoomMepPoint, 'id'>) => string;
  updateRoomMepPoint: (mepId: string, patch: Partial<RoomMepPoint>) => void;
  deleteRoomMepPoint: (mepId: string) => void;
  moveMepPoint: (
    sourceWallId: string | undefined,
    mepId: string,
    target: { wallId?: string; offsetFromStart?: number; x: number; y: number }
  ) => void;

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
      drawSubMode: 'polyline',
      activeMepCategory: 'outlet',
      activeDoorSubType: 'single_swing',
      activeWindowSubType: 'casement',
      freeAngleMode: false,
      geometryMode: 'skew',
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

      createNewProject: (metaInput) => {
        const proj = createDefaultProject();
        if (typeof metaInput === 'string' && metaInput.trim()) {
          proj.meta.name = metaInput.trim();
        } else if (metaInput && typeof metaInput === 'object') {
          proj.meta = { ...proj.meta, ...metaInput };
        }
        if (!proj.meta.surveyor) {
          proj.meta.surveyor = get().companyProfile.defaultSurveyor || 'Kỹ thuật viên';
        }
        saveProjectToDb(proj).catch(() => {});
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
          selected: activeLayer === 'mep' && s.selected?.kind !== 'mep' ? null : s.selected,
        })),
      setActiveTool: (activeTool) => set({ activeTool }),
      setDrawSubMode: (drawSubMode) => set({ drawSubMode, activeTool: 'freehand', activeLayer: 'architecture' }),
      setActiveMepCategory: (activeMepCategory) => set({ activeMepCategory, activeTool: 'mep', activeLayer: 'mep' }),
      setActiveDoorSubType: (activeDoorSubType) => set({ activeDoorSubType, activeTool: 'door' }),
      setActiveWindowSubType: (activeWindowSubType) => set({ activeWindowSubType, activeTool: 'window' }),
      toggleFreeAngleMode: () => set((s) => ({ freeAngleMode: !s.freeAngleMode })),
      setGeometryMode: (geometryMode) => set({ geometryMode }),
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
            ceilingMeasured: false,
            defaultWallThickness: 110,
            vertices: [],
            walls: [],
            columns: [],
            floorLevels: [],
            diagonals: [],
            mepPoints: [],
          };
        } else {
          newRoom = createRectRoom(roomName, 3600, 4200, 2700);
        }
        set((state) => {
          const next = { ...state.project, rooms: [...state.project.rooms, newRoom] };
          schedulePersistProject(next);
          if (template === 'empty') {
            return {
              project: next,
              activeRoomId: newRoom.roomId,
              activeTab: 'plan',
              activeLayer: 'architecture',
              activeTool: 'freehand',
              drawSubMode: 'polyline',
              selected: null,
              keypadTarget: null,
            };
          }
          return { project: next, activeRoomId: newRoom.roomId, selected: null, keypadTarget: null };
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

      replaceRoomPolygon: (vertices, wallSagittas) => {
        set((state) =>
          mapActiveRoom(state, (room) => {
            const baseWalls = buildWallsFromVertices(vertices, room.defaultWallThickness || 110);
            const walls = baseWalls.map((w, idx) => {
              const rawSag = wallSagittas?.[idx] ?? 0;
              if (Math.abs(rawSag) < 1) return w;
              const start = vertices[idx];
              const end = vertices[(idx + 1) % vertices.length];
              const chord = Math.hypot(end.x - start.x, end.y - start.y);
              const clamped = clampArcSagitta(chord, rawSag);
              const arc = computeWallArcGeometry(start, end, clamped);
              return {
                ...w,
                arcSagitta: clamped,
                arcMeasured: false,
                measuredTotal: arc ? Math.round(arc.arcLength) : w.measuredTotal,
              };
            });
            return {
              ...room,
              vertices,
              walls,
              columns: [],
              diagonals: [],
            };
          })
        );
      },

      setCeilingHeight: (heightMm) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            ceilingHeight: Math.max(0, Math.round(heightMm)),
            ceilingMeasured: true,
          }))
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

      setWallMeasuredTotal: (wallId, measuredMm) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            walls: room.walls.map((w) =>
              w.id === wallId
                ? { ...w, measuredTotal: Math.max(1, Math.round(measuredMm)), lengthMeasured: true }
                : w
            ),
          }))
        );
      },

      applyWallSkew: (wallId) => {
        set((state) => ({
          ...mapActiveRoom(state, (room) => applyWallSkewToMeasured(room, wallId)),
          geometryMode: 'skew',
        }));
      },

      setDatumWall: (wallId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            datumWallId: wallId,
          }))
        );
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

      splitWall: (wallId) => {
        let warn: string | null = null;
        set((state) => {
          const res = mapActiveRoom(state, (room) => {
            const wIdx = room.walls.findIndex((w) => w.id === wallId);
            if (wIdx === -1) return room;
            const wall = room.walls[wIdx];
            const ends = getWallVertices(room, wall);
            if (!ends) return room;
            const wLen = getWallLengthMm(room, wall);
            if (wLen < 400) return room;

            // Choose split point safely outside any opening
            let splitOff = Math.round(wLen / 2);
            const blocking = wall.openings.find(
              (op) => splitOff > op.offsetFromStart && splitOff < op.offsetFromStart + op.width
            );
            if (blocking) {
              const leftChoice = blocking.offsetFromStart;
              const rightChoice = blocking.offsetFromStart + blocking.width;
              if (leftChoice >= 200) splitOff = leftChoice;
              else if (wLen - rightChoice >= 200) splitOff = rightChoice;
              else {
                warn = 'Không thể chia đôi tường vì cửa chiếm gần hết chiều dài tường.';
                return room;
              }
            }

            const u = getWallUnitVector(ends.start, ends.end);
            const midV: Vertex = {
              id: uuidv4(),
              x: Math.round(ends.start.x + u.x * splitOff),
              y: Math.round(ends.start.y + u.y * splitOff),
            };
            const startVIdx = room.vertices.findIndex((v) => v.id === wall.startVertexId);
            const nextVertices = [...room.vertices];
            nextVertices.splice(startVIdx + 1, 0, midV);

            const w1Openings = wall.openings.filter((op) => op.offsetFromStart + op.width <= splitOff + 1);
            const w2Openings = wall.openings
              .filter((op) => op.offsetFromStart >= splitOff - 1)
              .map((op) => ({ ...op, offsetFromStart: Math.max(0, Math.round(op.offsetFromStart - splitOff)) }));

            const w1Mep = wall.mepPoints.filter((m) => m.offsetFromStart <= splitOff);
            const w2Mep = wall.mepPoints
              .filter((m) => m.offsetFromStart > splitOff)
              .map((m) => ({ ...m, offsetFromStart: Math.max(0, Math.round(m.offsetFromStart - splitOff)) }));

            const w2Id = uuidv4();
            const w1: Wall = {
              ...wall,
              endVertexId: midV.id,
              measuredTotal: splitOff,
              lengthMeasured: false,
              locked: false,
              openings: w1Openings,
              mepPoints: w1Mep,
            };
            const w2: Wall = {
              id: w2Id,
              label: '',
              startVertexId: midV.id,
              endVertexId: wall.endVertexId,
              thickness: wall.thickness,
              isFacade: wall.isFacade,
              measuredTotal: wLen - splitOff,
              lengthMeasured: false,
              locked: false,
              openings: w2Openings,
              beams: [],
              curtainBoxes: [],
              mepPoints: w2Mep,
              photos: [],
              voiceNotes: [],
            };
            const nextWalls = [...room.walls];
            nextWalls.splice(wIdx, 1, w1, w2);
            const relabeled = nextWalls.map((w, i) => ({ ...w, label: wallLabelForIndex(i) }));
            return { ...room, vertices: nextVertices, walls: relabeled };
          });
          return { ...res, lastSolverWarning: warn };
        });
      },

      addWallAlcove: (wallId, alcoveWidth = 1000, alcoveDepth = 500) => {
        let warn: string | null = null;
        set((state) => {
          const res = mapActiveRoom(state, (room) => {
            const wIdx = room.walls.findIndex((w) => w.id === wallId);
            if (wIdx === -1) return room;
            const wall = room.walls[wIdx];
            const ends = getWallVertices(room, wall);
            if (!ends) return room;
            const wLen = getWallLengthMm(room, wall);
            if (wLen < 600) {
              warn = 'Đoạn tường quá ngắn (< 600mm) để tạo hốc tường.';
              return room;
            }

            // Find largest clear span NOT occupied by any door/window opening
            const sortedOps = [...wall.openings].sort((a, b) => a.offsetFromStart - b.offsetFromStart);
            const gaps: { start: number; end: number }[] = [];
            let cur = 0;
            for (const op of sortedOps) {
              if (op.offsetFromStart > cur) gaps.push({ start: cur, end: op.offsetFromStart });
              cur = Math.max(cur, op.offsetFromStart + op.width);
            }
            if (cur < wLen) gaps.push({ start: cur, end: wLen });

            let bestGap = { start: 0, end: 0 };
            for (const g of gaps) {
              if (g.end - g.start > bestGap.end - bestGap.start) bestGap = g;
            }
            const gapLen = bestGap.end - bestGap.start;
            if (gapLen < 500) {
              warn = 'Không đủ khoảng tường trống để tạo hốc (bị vướng cửa đi/cửa sổ). Hãy dịch cửa sang chỗ khác trước.';
              return room;
            }

            const margin = Math.min(150, Math.round(gapLen * 0.15));
            const avail = gapLen - margin * 2;
            const aw = Math.max(300, Math.min(alcoveWidth, avail));
            const ad = alcoveDepth;
            const sOff = Math.round(bestGap.start + (gapLen - aw) / 2);
            const eOff = sOff + aw;

            const u = getWallUnitVector(ends.start, ends.end);
            const outN = getWallOutwardNormal(ends.start, ends.end);

            const vA: Vertex = {
              id: uuidv4(),
              x: Math.round(ends.start.x + u.x * sOff),
              y: Math.round(ends.start.y + u.y * sOff),
            };
            const vB: Vertex = {
              id: uuidv4(),
              x: Math.round(vA.x + outN.x * ad),
              y: Math.round(vA.y + outN.y * ad),
            };
            const vC: Vertex = {
              id: uuidv4(),
              x: Math.round(ends.start.x + u.x * eOff + outN.x * ad),
              y: Math.round(ends.start.y + u.y * eOff + outN.y * ad),
            };
            const vD: Vertex = {
              id: uuidv4(),
              x: Math.round(ends.start.x + u.x * eOff),
              y: Math.round(ends.start.y + u.y * eOff),
            };

            const startVIdx = room.vertices.findIndex((v) => v.id === wall.startVertexId);
            const nextVertices = [...room.vertices];
            nextVertices.splice(startVIdx + 1, 0, vA, vB, vC, vD);

            // Safely redistribute openings & MEP points to wLeft (0..sOff) and wRight (eOff..wLen)
            const leftOpenings = wall.openings.filter((op) => op.offsetFromStart + op.width <= sOff + 1);
            const rightOpenings = wall.openings
              .filter((op) => op.offsetFromStart >= eOff - 1)
              .map((op) => ({ ...op, offsetFromStart: Math.max(0, Math.round(op.offsetFromStart - eOff)) }));

            const leftMep = wall.mepPoints.filter((m) => m.offsetFromStart <= sOff);
            const rightMep = wall.mepPoints
              .filter((m) => m.offsetFromStart >= eOff)
              .map((m) => ({ ...m, offsetFromStart: Math.max(0, Math.round(m.offsetFromStart - eOff)) }));

            const makeWall = (
              sv: string,
              ev: string,
              len: number,
              openings: Opening[] = [],
              mepPoints: MepPoint[] = []
            ): Wall => ({
              id: uuidv4(),
              label: '',
              startVertexId: sv,
              endVertexId: ev,
              thickness: wall.thickness,
              isFacade: wall.isFacade,
              measuredTotal: len,
              lengthMeasured: false,
              locked: false,
              openings,
              beams: [],
              curtainBoxes: [],
              mepPoints,
              photos: [],
              voiceNotes: [],
            });

            const newWalls = [
              {
                ...wall,
                endVertexId: vA.id,
                measuredTotal: sOff,
                lengthMeasured: false,
                locked: false,
                openings: leftOpenings,
                mepPoints: leftMep,
              },
              makeWall(vA.id, vB.id, ad),
              makeWall(vB.id, vC.id, aw),
              makeWall(vC.id, vD.id, ad),
              makeWall(vD.id, wall.endVertexId, wLen - eOff, rightOpenings, rightMep),
            ];
            const nextWalls = [...room.walls];
            nextWalls.splice(wIdx, 1, ...newWalls);
            const relabeled = nextWalls.map((w, i) => ({ ...w, label: wallLabelForIndex(i) }));
            return { ...room, vertices: nextVertices, walls: relabeled };
          });
          return { ...res, lastSolverWarning: warn };
        });
      },

      moveVertex: (vertexId, x, y) => {
        set((state) =>
          mapActiveRoom(state, (room) => {
            const nextVertices = room.vertices.map((v) =>
              v.id === vertexId ? { ...v, x: Math.round(x), y: Math.round(y) } : v
            );
            const baseRoom = { ...room, vertices: nextVertices };
            const nextWalls = room.walls.map((w) => {
              if (w.startVertexId === vertexId || w.endVertexId === vertexId) {
                if (isWallCurved(w)) {
                  const chord = getWallChordLengthMm(baseRoom, w);
                  const clamped = clampArcSagitta(chord, w.arcSagitta ?? 0);
                  const nextW = { ...w, arcSagitta: clamped, arcMeasured: false };
                  return { ...nextW, measuredTotal: getWallLengthMm(baseRoom, nextW), lengthMeasured: false };
                }
                return { ...w, measuredTotal: getWallLengthMm(baseRoom, w), lengthMeasured: false };
              }
              return w;
            });
            return { ...baseRoom, walls: nextWalls };
          })
        );
      },

      setWallArcSagitta: (wallId, sagittaMm, measured = true) => {
        set((state) =>
          mapActiveRoom(state, (room) => {
            const walls = room.walls.map((w) => {
              if (w.id !== wallId) return w;
              const chord = getWallChordLengthMm(room, w);
              const clamped = clampArcSagitta(chord, sagittaMm);
              const nextW: Wall = {
                ...w,
                arcSagitta: clamped === 0 ? undefined : clamped,
                arcMeasured: clamped === 0 ? undefined : measured,
              };
              const newLen = getWallLengthMm(room, nextW);
              return {
                ...nextW,
                measuredTotal: newLen,
              };
            });
            return { ...room, walls };
          })
        );
      },

      setWallArcRadius: (wallId, radiusMm, direction, measured = true) => {
        let warning: string | null = null;
        set((state) => {
          const res = mapActiveRoom(state, (room) => {
            const wall = room.walls.find((w) => w.id === wallId);
            if (!wall) return room;
            const chord = getWallChordLengthMm(room, wall);
            const dir: 1 | -1 = direction ?? ((wall.arcSagitta ?? 1) < 0 ? -1 : 1);
            const sag = sagittaFromRadius(chord, radiusMm, dir);
            if (sag === null) {
              warning = `Bán kính R${Math.round(radiusMm)} nhỏ hơn nửa dây cung (${Math.ceil(chord / 2)} mm).`;
              return room;
            }
            const walls = room.walls.map((w) => {
              if (w.id !== wallId) return w;
              const nextW: Wall = {
                ...w,
                arcSagitta: sag === 0 ? undefined : sag,
                arcMeasured: sag === 0 ? undefined : measured,
              };
              return {
                ...nextW,
                measuredTotal: getWallLengthMm(room, nextW),
              };
            });
            return { ...room, walls };
          });
          return { ...res, lastSolverWarning: warning };
        });
      },

      filletVertex: (vertexId, radiusMm) => {
        let warning: string | null = null;
        let createdWallId: string | undefined;
        set((state) => {
          const res = mapActiveRoom(state, (room) => {
            const filleted = filletRoomCorner(room, vertexId, radiusMm);
            if (filleted.error) {
              warning = filleted.error;
              return room;
            }
            createdWallId = filleted.newWallId;
            return filleted.room;
          });
          return {
            ...res,
            lastSolverWarning: warning,
            ...(createdWallId
              ? { selected: { kind: 'wall' as const, id: createdWallId } }
              : {}),
          };
        });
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
                  {
                    ...opening,
                    id,
                    width: Math.round(clampedWidth),
                    offsetFromStart: Math.round(clampedOffset),
                    measuredFields: opening.measuredFields ?? {
                      offsetLeft: false,
                      offsetRight: false,
                      width: false,
                      height: false,
                      sill: opening.type === 'door',
                    },
                  },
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
                    openings: w.openings.map((op) => {
                      if (op.id !== openingId) return op;
                      const mergedMeasured = patch.measuredFields
                        ? { ...(op.measuredFields ?? {}), ...patch.measuredFields }
                        : op.measuredFields;
                      return { ...op, ...patch, ...(mergedMeasured ? { measuredFields: mergedMeasured } : {}) };
                    }),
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
            columns: [
              ...room.columns,
              {
                ...col,
                id,
                measuredFields: col.measuredFields ?? {
                  width: false,
                  depth: false,
                  offsetLeft: false,
                  offsetRight: false,
                  position: false,
                },
              },
            ],
          }))
        );
        return id;
      },

      updateColumn: (colId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            columns: room.columns.map((c) => {
              if (c.id !== colId) return c;
              const mergedMeasured = patch.measuredFields
                ? { ...(c.measuredFields ?? {}), ...patch.measuredFields }
                : c.measuredFields;
              const merged = {
                ...c,
                ...patch,
                ...(mergedMeasured ? { measuredFields: mergedMeasured } : {}),
              };
              // Round columns always keep depth synced with width (diameter Ø)
              if (merged.shape === 'round') {
                const diameter = patch.width ?? patch.depth ?? merged.width;
                merged.width = diameter;
                merged.depth = diameter;
              }
              // Keep x, y synced with exact 0mm flush wall rect if attached to a wall
              if (merged.attachedWallId) {
                const wall = room.walls.find((w) => w.id === merged.attachedWallId);
                if (wall) {
                  const wLen = getWallLengthMm(room, wall);
                  const clampedOff = Math.max(
                    0,
                    Math.min(Math.max(0, wLen - merged.width), merged.offsetFromStart ?? 0)
                  );
                  merged.offsetFromStart = Math.round(clampedOff);
                  const rect = getColumnWorldRect(room, merged);
                  merged.x = rect.x;
                  merged.y = rect.y;
                }
              }
              return merged;
            }),
          }))
        );
      },

      snapColumnToWall: (colId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            columns: room.columns.map((c) => {
              if (c.id !== colId) return c;
              const rect = getColumnWorldRect(room, c);
              const center = { x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 };
              const snapped = snapColumnToNearestWall(room, center, c.width, c.depth, 5000);
              return { ...c, ...snapped };
            }),
          }))
        );
      },

      detachColumnFromWall: (colId) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            columns: room.columns.map((c) => {
              if (c.id !== colId) return c;
              const rect = getColumnWorldRect(room, c);
              return {
                ...c,
                attachedWallId: undefined,
                offsetFromStart: undefined,
                x: rect.x,
                y: rect.y,
                width: rect.w,
                depth: rect.h,
              };
            }),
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
              w.id === wallId
                ? {
                    ...w,
                    beams: [
                      ...w.beams,
                      {
                        ...beam,
                        id,
                        measuredFields: beam.measuredFields ?? { dropHeight: false, depth: false },
                      },
                    ],
                  }
                : w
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
                ? {
                    ...w,
                    beams: w.beams.map((b) => {
                      if (b.id !== beamId) return b;
                      const mergedMeasured = patch.measuredFields
                        ? { ...(b.measuredFields ?? {}), ...patch.measuredFields }
                        : b.measuredFields;
                      return { ...b, ...patch, ...(mergedMeasured ? { measuredFields: mergedMeasured } : {}) };
                    }),
                  }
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
              w.id === wallId
                ? {
                    ...w,
                    curtainBoxes: [
                      ...w.curtainBoxes,
                      {
                        ...cb,
                        id,
                        measuredFields: cb.measuredFields ?? { width: false, depth: false },
                      },
                    ],
                  }
                : w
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
                    curtainBoxes: w.curtainBoxes.map((c) => {
                      if (c.id !== cbId) return c;
                      const mergedMeasured = patch.measuredFields
                        ? { ...(c.measuredFields ?? {}), ...patch.measuredFields }
                        : c.measuredFields;
                      return { ...c, ...patch, ...(mergedMeasured ? { measuredFields: mergedMeasured } : {}) };
                    }),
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
        set((state) => ({
          ...mapActiveRoom(state, (room) => applyDiagonalSkew(room, diagId)),
          geometryMode: 'skew',
        }));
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
                        measuredFields: point.measuredFields ?? { position: false, elevationZ: false },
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
                    mepPoints: w.mepPoints.map((m) => {
                      if (m.id !== mepId) return m;
                      const mergedMeasured = patch.measuredFields
                        ? { ...(m.measuredFields ?? {}), ...patch.measuredFields }
                        : m.measuredFields;
                      return { ...m, ...patch, ...(mergedMeasured ? { measuredFields: mergedMeasured } : {}) };
                    }),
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

      addRoomMepPoint: (point) => {
        const id = uuidv4();
        const meta = MEP_LABELS[point.category];
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            mepPoints: [
              ...(room.mepPoints || []),
              {
                ...point,
                id,
                x: Math.round(point.x),
                y: Math.round(point.y),
                elevationZ: point.elevationZ ?? meta.defaultZ,
                note: point.note || meta.name,
                measuredFields: point.measuredFields ?? { position: false, elevationZ: false },
              },
            ],
          }))
        );
        return id;
      },

      updateRoomMepPoint: (mepId, patch) => {
        set((state) =>
          mapActiveRoom(state, (room) => ({
            ...room,
            mepPoints: (room.mepPoints || []).map((m) => {
              if (m.id !== mepId) return m;
              const mergedMeasured = patch.measuredFields
                ? { ...(m.measuredFields ?? {}), ...patch.measuredFields }
                : m.measuredFields;
              return { ...m, ...patch, ...(mergedMeasured ? { measuredFields: mergedMeasured } : {}) };
            }),
          }))
        );
      },

      deleteRoomMepPoint: (mepId) => {
        set((state) => ({
          ...mapActiveRoom(state, (room) => ({
            ...room,
            mepPoints: (room.mepPoints || []).filter((m) => m.id !== mepId),
          })),
          selected: null,
        }));
      },

      moveMepPoint: (sourceWallId, mepId, target) => {
        set((state) => {
          const res = mapActiveRoom(state, (room) => {
            // Find existing point data
            let existing:
              | { category: MepCategory; elevationZ: number; note: string; elevationZMeasured: boolean }
              | undefined;
            if (sourceWallId) {
              const srcWall = room.walls.find((w) => w.id === sourceWallId);
              const found = srcWall?.mepPoints.find((m) => m.id === mepId);
              if (found)
                existing = {
                  category: found.category,
                  elevationZ: found.elevationZ,
                  note: found.note,
                  elevationZMeasured: found.measuredFields ? Boolean(found.measuredFields.elevationZ) : true,
                };
            } else {
              const found = (room.mepPoints || []).find((m) => m.id === mepId);
              if (found)
                existing = {
                  category: found.category,
                  elevationZ: found.elevationZ,
                  note: found.note,
                  elevationZMeasured: found.measuredFields ? Boolean(found.measuredFields.elevationZ) : true,
                };
            }
            if (!existing) return room;

            // Remove from source
            const wallsWithout = sourceWallId
              ? room.walls.map((w) =>
                  w.id === sourceWallId ? { ...w, mepPoints: w.mepPoints.filter((m) => m.id !== mepId) } : w
                )
              : room.walls;
            const roomMepWithout = sourceWallId
              ? room.mepPoints || []
              : (room.mepPoints || []).filter((m) => m.id !== mepId);

            // Insert into target (dragged by hand => position becomes unmeasured)
            if (target.wallId) {
              return {
                ...room,
                walls: wallsWithout.map((w) =>
                  w.id === target.wallId
                    ? {
                        ...w,
                        mepPoints: [
                          ...w.mepPoints,
                          {
                            id: mepId,
                            category: existing!.category,
                            offsetFromStart: Math.max(0, Math.round(target.offsetFromStart ?? 0)),
                            elevationZ: existing!.elevationZ,
                            note: existing!.note,
                            measuredFields: { position: false, elevationZ: existing!.elevationZMeasured },
                          },
                        ],
                      }
                    : w
                ),
                mepPoints: roomMepWithout,
              };
            }

            return {
              ...room,
              walls: wallsWithout,
              mepPoints: [
                ...roomMepWithout,
                {
                  id: mepId,
                  category: existing.category,
                  x: Math.round(target.x),
                  y: Math.round(target.y),
                  elevationZ: existing.elevationZ,
                  note: existing.note,
                  measuredFields: { position: false, elevationZ: existing.elevationZMeasured },
                },
              ],
            };
          });

          return {
            ...res,
            selected: { kind: 'mep', id: mepId, wallId: target.wallId },
          };
        });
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
