import Dexie, { type Table } from 'dexie';
import type { MediaRecord, PortfolioProject, ProjectSummary } from '../types/portfolio';

class PortfolioDatabase extends Dexie {
  projects!: Table<PortfolioProject, string>;
  media!: Table<MediaRecord, string>;

  constructor() {
    super('InteriorPortfolioStudioDB');
    this.version(1).stores({
      projects: 'id, updatedAt, createdAt',
      media: 'id, projectId, createdAt',
    });
  }
}

export const db = new PortfolioDatabase();

export async function saveProjectToDb(project: PortfolioProject): Promise<void> {
  await db.projects.put(project);
}

export async function loadProjectFromDb(projectId: string): Promise<PortfolioProject | undefined> {
  return db.projects.get(projectId);
}

export async function loadAllProjectsFromDb(): Promise<PortfolioProject[]> {
  return db.projects.orderBy('updatedAt').reverse().toArray();
}

export async function listProjectSummaries(): Promise<ProjectSummary[]> {
  const all = await loadAllProjectsFromDb();
  return all.map((p) => ({
    id: p.id,
    name: p.name || p.settings.projectName,
    investorName: p.settings.investorName,
    pageCount: p.pages.length,
    updatedAt: p.updatedAt,
  }));
}

export async function deleteProjectAndMedia(projectId: string): Promise<void> {
  await db.transaction('rw', db.projects, db.media, async () => {
    await db.projects.delete(projectId);
    await db.media.where('projectId').equals(projectId).delete();
  });
}

export async function saveMediaRecord(record: MediaRecord): Promise<void> {
  await db.media.put(record);
}

export async function getMediaRecord(mediaId: string): Promise<MediaRecord | undefined> {
  return db.media.get(mediaId);
}

export async function getMediaByProject(projectId: string): Promise<MediaRecord[]> {
  return db.media.where('projectId').equals(projectId).toArray();
}

export async function duplicateProjectInDb(
  sourceProject: PortfolioProject,
  newProjectId: string,
  newName: string,
): Promise<PortfolioProject> {
  const sourceMedia = await getMediaByProject(sourceProject.id);
  const mediaIdMap = new Map<string, string>();
  const clonedMedia: MediaRecord[] = sourceMedia.map((m) => {
    const newId = crypto.randomUUID();
    mediaIdMap.set(m.id, newId);
    return {
      ...m,
      id: newId,
      projectId: newProjectId,
      createdAt: Date.now(),
    };
  });

  const remap = (id?: string) => (id ? mediaIdMap.get(id) ?? id : undefined);
  const now = Date.now();

  const clonedProject: PortfolioProject = {
    ...structuredClone(sourceProject),
    id: newProjectId,
    name: newName,
    createdAt: now,
    updatedAt: now,
    settings: {
      ...structuredClone(sourceProject.settings),
      studioLogoId: remap(sourceProject.settings.studioLogoId),
      floorPlans: sourceProject.settings.floorPlans.map((fp) => ({
        ...fp,
        imageId: remap(fp.imageId) ?? fp.imageId,
      })),
    },
    pages: sourceProject.pages.map((page) => ({
      ...structuredClone(page),
      images: page.images.map((slot) => ({
        ...slot,
        imageId: remap(slot.imageId),
      })),
    })),
  };

  await db.transaction('rw', db.projects, db.media, async () => {
    if (clonedMedia.length > 0) {
      await db.media.bulkPut(clonedMedia);
    }
    await db.projects.put(clonedProject);
  });

  return clonedProject;
}
