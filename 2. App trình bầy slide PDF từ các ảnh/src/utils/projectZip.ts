import JSZip from 'jszip';
import { getMediaRecord, saveMediaRecord, saveProjectToDb } from '../db/database';
import type { MediaRecord, PortfolioProject } from '../types/portfolio';
import { buildExportFilename } from './labels';

interface ZipManifest {
  version: string;
  exportedAt: number;
  project: PortfolioProject;
  mediaIndex: Array<{
    id: string;
    fileName: string;
    zipPath: string;
    mimeType: string;
    width: number;
    height: number;
  }>;
}

function collectReferencedMediaIds(project: PortfolioProject): string[] {
  const set = new Set<string>();
  if (project.settings.studioLogoId) set.add(project.settings.studioLogoId);
  for (const fp of project.settings.floorPlans) {
    if (fp.imageId) set.add(fp.imageId);
  }
  for (const page of project.pages) {
    for (const slot of page.images) {
      if (slot.imageId) set.add(slot.imageId);
    }
  }
  return Array.from(set);
}

function mimeToExt(mime: string): string {
  if (mime.includes('png')) return 'png';
  if (mime.includes('svg')) return 'svg';
  if (mime.includes('webp')) return 'webp';
  return 'jpg';
}

export async function exportProjectToZip(project: PortfolioProject): Promise<string> {
  const zip = new JSZip();
  const mediaFolder = zip.folder('media');
  const mediaIds = collectReferencedMediaIds(project);
  const mediaIndex: ZipManifest['mediaIndex'] = [];

  for (const id of mediaIds) {
    const rec = await getMediaRecord(id);
    if (!rec) continue;
    const ext = mimeToExt(rec.mimeType);
    const zipPath = `media/${id}.${ext}`;
    mediaFolder?.file(`${id}.${ext}`, rec.blob);
    mediaIndex.push({
      id: rec.id,
      fileName: rec.fileName,
      zipPath,
      mimeType: rec.mimeType,
      width: rec.width,
      height: rec.height,
    });
  }

  const manifest: ZipManifest = {
    version: '1.2',
    exportedAt: Date.now(),
    project,
    mediaIndex,
  };

  zip.file('project.json', JSON.stringify(manifest, null, 2));
  const blob = await zip.generateAsync({ type: 'blob', compression: 'DEFLATE', compressionOptions: { level: 6 } });

  const fileName = buildExportFilename(
    project.settings.projectName || project.name,
    project.settings.investorName,
    new Date(),
    'zip',
  );

  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);

  return fileName;
}

export async function importProjectFromZip(file: File): Promise<PortfolioProject> {
  const zip = await JSZip.loadAsync(file);
  const projectJsonFile = zip.file('project.json');
  if (!projectJsonFile) {
    throw new Error('File .zip không hợp lệ: không tìm thấy project.json');
  }

  const rawText = await projectJsonFile.async('string');
  const manifest = JSON.parse(rawText) as ZipManifest;
  if (!manifest?.project?.settings || !Array.isArray(manifest?.project?.pages)) {
    throw new Error('Cấu trúc project.json trong file .zip không hợp lệ');
  }

  const newProjectId = crypto.randomUUID();
  const mediaIdMap = new Map<string, string>();
  const now = Date.now();

  for (const item of manifest.mediaIndex ?? []) {
    const entry = zip.file(item.zipPath);
    if (!entry) continue;
    const rawBlob = await entry.async('blob');
    const typedBlob = new Blob([rawBlob], { type: item.mimeType || 'image/jpeg' });
    const newMediaId = crypto.randomUUID();
    mediaIdMap.set(item.id, newMediaId);

    const record: MediaRecord = {
      id: newMediaId,
      projectId: newProjectId,
      blob: typedBlob,
      thumbBlob: typedBlob,
      width: item.width || 1920,
      height: item.height || 1080,
      mimeType: item.mimeType || 'image/jpeg',
      fileName: item.fileName || `${newMediaId}.jpg`,
      createdAt: now,
    };
    await saveMediaRecord(record);
  }

  const remap = (id?: string) => (id ? mediaIdMap.get(id) ?? id : undefined);
  const src = manifest.project;

  const importedProject: PortfolioProject = {
    ...src,
    id: newProjectId,
    name: `${src.name || src.settings.projectName} (Nhập)`,
    createdAt: now,
    updatedAt: now,
    settings: {
      ...src.settings,
      floorPlans: (src.settings.floorPlans ?? []).map((fp) => ({
        ...fp,
        imageId: remap(fp.imageId) ?? fp.imageId,
      })),
      studioLogoId: remap(src.settings.studioLogoId),
    },
    pages: src.pages.map((page, index) => ({
      ...page,
      id: crypto.randomUUID(),
      order: index,
      images: (page.images ?? []).map((slot) => ({
        ...slot,
        id: crypto.randomUUID(),
        fitMode: slot.fitMode ?? 'contain',
        imageId: remap(slot.imageId),
      })),
    })),
  };

  await saveProjectToDb(importedProject);
  return importedProject;
}
