import { DEFAULT_EXCHANGE_RATE, DEFAULT_IMAGE_MODEL } from "./presets";
import type {
  MaterialSwatch,
  ProjectBackupPayload,
  ProjectRecord,
  RenderHistoryItem,
  UserSettings,
} from "./types";

const DB_NAME = "ai-interior-studio-db";
const DB_VERSION = 1;
const STORE_PROJECTS = "projects";
const STORE_HISTORY = "history";
const STORE_MATERIALS = "materials";
const SETTINGS_KEY = "ai_interior_studio_settings_v1";

export const DEFAULT_USER_SETTINGS: UserSettings = {
  executionMode: "pro_bridge",
  modelId: DEFAULT_IMAGE_MODEL,
  customModelId: "",
  exchangeRate: DEFAULT_EXCHANGE_RATE,
  apiKey: "",
};

export function loadUserSettings(): UserSettings {
  if (typeof window === "undefined") return DEFAULT_USER_SETTINGS;
  try {
    const raw = window.localStorage.getItem(SETTINGS_KEY);
    if (!raw) return DEFAULT_USER_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<UserSettings>;
    return {
      executionMode: parsed.executionMode === "auto_api" ? "auto_api" : "pro_bridge",
      modelId: parsed.modelId || DEFAULT_IMAGE_MODEL,
      customModelId: parsed.customModelId || "",
      exchangeRate:
        typeof parsed.exchangeRate === "number" && parsed.exchangeRate > 0
          ? parsed.exchangeRate
          : DEFAULT_EXCHANGE_RATE,
      apiKey: parsed.apiKey || "",
    };
  } catch {
    return DEFAULT_USER_SETTINGS;
  }
}

export function saveUserSettings(settings: UserSettings): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    // Ignore storage quota errors
  }
}

function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("Trình duyệt không hỗ trợ IndexedDB."));
      return;
    }
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE_PROJECTS)) {
        db.createObjectStore(STORE_PROJECTS, { keyPath: "id" });
      }
      if (!db.objectStoreNames.contains(STORE_HISTORY)) {
        const store = db.createObjectStore(STORE_HISTORY, { keyPath: "id" });
        store.createIndex("by_project", "projectId", { unique: false });
      }
      if (!db.objectStoreNames.contains(STORE_MATERIALS)) {
        db.createObjectStore(STORE_MATERIALS, { keyPath: "id" });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("Lỗi mở IndexedDB."));
  });
}

async function runTransaction<T>(
  storeName: string,
  mode: IDBTransactionMode,
  executor: (store: IDBObjectStore) => IDBRequest<T>
): Promise<T> {
  const db = await openDatabase();
  return new Promise<T>((resolve, reject) => {
    const tx = db.transaction(storeName, mode);
    const store = tx.objectStore(storeName);
    const req = executor(store);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error("Lỗi thao tác IndexedDB."));
    tx.oncomplete = () => db.close();
  });
}

export async function listProjects(): Promise<ProjectRecord[]> {
  const items = await runTransaction<ProjectRecord[]>(STORE_PROJECTS, "readonly", (s) =>
    s.getAll()
  );
  return items.sort((a, b) => b.updatedAt - a.updatedAt);
}

export async function upsertProject(project: ProjectRecord): Promise<void> {
  await runTransaction(STORE_PROJECTS, "readwrite", (s) => s.put(project));
}

export async function deleteProjectAndHistory(projectId: string): Promise<void> {
  const items = await listHistoryByProject(projectId);
  await runTransaction(STORE_PROJECTS, "readwrite", (s) => s.delete(projectId));
  for (const item of items) {
    await runTransaction(STORE_HISTORY, "readwrite", (s) => s.delete(item.id));
  }
}

export async function listHistoryByProject(projectId: string): Promise<RenderHistoryItem[]> {
  const db = await openDatabase();
  return new Promise<RenderHistoryItem[]>((resolve, reject) => {
    const tx = db.transaction(STORE_HISTORY, "readonly");
    const store = tx.objectStore(STORE_HISTORY);
    const idx = store.index("by_project");
    const req = idx.getAll(projectId);
    req.onsuccess = () => {
      const results = (req.result as RenderHistoryItem[]).sort(
        (a, b) => b.createdAt - a.createdAt
      );
      resolve(results);
    };
    req.onerror = () => reject(req.error ?? new Error("Lỗi đọc lịch sử."));
    tx.oncomplete = () => db.close();
  });
}

export async function addHistoryItem(item: RenderHistoryItem): Promise<void> {
  await runTransaction(STORE_HISTORY, "readwrite", (s) => s.put(item));
}

export async function deleteHistoryItem(id: string): Promise<void> {
  await runTransaction(STORE_HISTORY, "readwrite", (s) => s.delete(id));
}

export async function listMaterialSwatches(): Promise<MaterialSwatch[]> {
  const items = await runTransaction<MaterialSwatch[]>(STORE_MATERIALS, "readonly", (s) =>
    s.getAll()
  );
  return items.sort((a, b) => b.createdAt - a.createdAt);
}

export async function upsertMaterialSwatch(swatch: MaterialSwatch): Promise<void> {
  await runTransaction(STORE_MATERIALS, "readwrite", (s) => s.put(swatch));
}

export async function deleteMaterialSwatch(id: string): Promise<void> {
  await runTransaction(STORE_MATERIALS, "readwrite", (s) => s.delete(id));
}

export async function exportProjectBackup(project: ProjectRecord): Promise<ProjectBackupPayload> {
  const history = await listHistoryByProject(project.id);
  return {
    schemaVersion: 1,
    exportedAt: Date.now(),
    kind: "project",
    project,
    history,
  };
}

export async function exportMaterialsBackup(): Promise<ProjectBackupPayload> {
  const materials = await listMaterialSwatches();
  return {
    schemaVersion: 1,
    exportedAt: Date.now(),
    kind: "materials",
    materials,
  };
}

export async function importBackupPayload(
  payload: ProjectBackupPayload
): Promise<{ importedKind: "project" | "materials"; count: number; project?: ProjectRecord }> {
  if (!payload || payload.schemaVersion !== 1) {
    throw new Error("Tệp sao lưu không đúng định dạng AI Interior Studio v1.");
  }

  if (payload.kind === "project" && payload.project) {
    const importedProject: ProjectRecord = {
      ...payload.project,
      updatedAt: Date.now(),
    };
    await upsertProject(importedProject);
    const items = Array.isArray(payload.history) ? payload.history : [];
    for (const item of items) {
      await addHistoryItem({ ...item, projectId: importedProject.id });
    }
    return { importedKind: "project", count: items.length, project: importedProject };
  }

  if (payload.kind === "materials" && Array.isArray(payload.materials)) {
    for (const swatch of payload.materials) {
      await upsertMaterialSwatch(swatch);
    }
    return { importedKind: "materials", count: payload.materials.length };
  }

  throw new Error("Không tìm thấy dữ liệu Công trình hoặc Kho Vật Liệu hợp lệ trong tệp JSON.");
}
