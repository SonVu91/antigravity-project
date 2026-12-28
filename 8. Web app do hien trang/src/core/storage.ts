import Dexie, { type Table } from 'dexie';
import {
  CompanyProfileSchema,
  ProjectDataSchema,
  type CompanyProfile,
  type ProjectData,
} from './schema';

export interface StoredProjectRecord {
  projectId: string;
  updatedAt: string;
  data: ProjectData;
}

export interface StoredBlobRecord {
  key: string;
  mimeType: string;
  blob: Blob;
  updatedAt: string;
}

export interface StoredSettingRecord {
  key: string;
  value: unknown;
}

class SiteSurveyDatabase extends Dexie {
  projects!: Table<StoredProjectRecord, string>;
  blobs!: Table<StoredBlobRecord, string>;
  settings!: Table<StoredSettingRecord, string>;

  constructor() {
    super('SiteSurveyProDB');
    this.version(1).stores({
      projects: 'projectId, updatedAt',
      blobs: 'key, updatedAt',
      settings: 'key',
    });
  }
}

export const db = new SiteSurveyDatabase();

export async function requestPersistentStorage(): Promise<boolean> {
  try {
    if (typeof navigator !== 'undefined' && navigator.storage?.persist) {
      return await navigator.storage.persist();
    }
  } catch {
    // Ignore unsupported environments
  }
  return false;
}

export async function saveProjectToDb(project: ProjectData): Promise<void> {
  await db.projects.put({
    projectId: project.projectId,
    updatedAt: new Date().toISOString(),
    data: project,
  });
}

export async function loadLatestProjectFromDb(): Promise<ProjectData | null> {
  const latest = await db.projects.orderBy('updatedAt').reverse().first();
  if (!latest) return null;
  const parsed = ProjectDataSchema.safeParse(latest.data);
  return parsed.success ? parsed.data : latest.data;
}

export async function listProjectsFromDb(): Promise<StoredProjectRecord[]> {
  return db.projects.orderBy('updatedAt').reverse().toArray();
}

export async function deleteProjectFromDb(projectId: string): Promise<void> {
  await db.projects.delete(projectId);
}

export async function saveBlobToDb(key: string, blob: Blob, mimeType?: string): Promise<void> {
  await db.blobs.put({
    key,
    mimeType: mimeType || blob.type || 'application/octet-stream',
    blob,
    updatedAt: new Date().toISOString(),
  });
}

export async function loadBlobFromDb(key: string): Promise<Blob | null> {
  const rec = await db.blobs.get(key);
  return rec ? rec.blob : null;
}

export async function deleteBlobFromDb(key: string): Promise<void> {
  await db.blobs.delete(key);
}

export async function saveCompanyProfile(profile: CompanyProfile): Promise<void> {
  await db.settings.put({ key: 'companyProfile', value: profile });
}

export async function loadCompanyProfile(): Promise<CompanyProfile> {
  const rec = await db.settings.get('companyProfile');
  if (!rec) return CompanyProfileSchema.parse({});
  const parsed = CompanyProfileSchema.safeParse(rec.value);
  return parsed.success ? parsed.data : CompanyProfileSchema.parse({});
}

export async function saveUiSetting<T>(key: string, value: T): Promise<void> {
  await db.settings.put({ key, value });
}

export async function loadUiSetting<T>(key: string, fallback: T): Promise<T> {
  const rec = await db.settings.get(key);
  return rec ? (rec.value as T) : fallback;
}
