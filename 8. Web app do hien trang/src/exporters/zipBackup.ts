import JSZip from 'jszip';
import { ProjectDataSchema, type ProjectData } from '../core/schema';
import { loadBlobFromDb, saveBlobToDb, saveProjectToDb } from '../core/storage';

export async function exportProjectToZip(project: ProjectData): Promise<Blob> {
  const zip = new JSZip();
  zip.file('project.json', JSON.stringify(project, null, 2));

  const photosFolder = zip.folder('photos');
  const audioFolder = zip.folder('audio');

  for (const room of project.rooms) {
    for (const wall of room.walls) {
      for (const p of wall.photos) {
        const blob = await loadBlobFromDb(p.blobKey);
        if (blob && photosFolder) {
          const ext = blob.type.includes('webp') ? 'webp' : 'jpg';
          photosFolder.file(`${p.blobKey}.${ext}`, blob);
        }
      }
      for (const vn of wall.voiceNotes) {
        const blob = await loadBlobFromDb(vn.blobKey);
        if (blob && audioFolder) {
          audioFolder.file(`${vn.blobKey}.webm`, blob);
        }
      }
    }
  }

  return zip.generateAsync({ type: 'blob', compression: 'DEFLATE' });
}

export async function importProjectFromZip(file: File | Blob): Promise<ProjectData> {
  const zip = await JSZip.loadAsync(file);
  const jsonEntry = zip.file('project.json');
  if (!jsonEntry) {
    throw new Error('File .survey.zip không hợp lệ (thiếu project.json).');
  }
  const rawJson = JSON.parse(await jsonEntry.async('string'));
  const parsed = ProjectDataSchema.parse(rawJson);

  // Restore photos & audio blobs into IndexedDB
  const photoEntries = zip.folder('photos');
  if (photoEntries) {
    const tasks: Promise<void>[] = [];
    photoEntries.forEach((relPath, entry) => {
      if (!entry.dir) {
        tasks.push(
          entry.async('blob').then((blob) => {
            const key = relPath.replace(/\.[^.]+$/, '');
            const mime = relPath.endsWith('.webp') ? 'image/webp' : 'image/jpeg';
            return saveBlobToDb(key, blob, mime);
          })
        );
      }
    });
    await Promise.all(tasks);
  }

  const audioEntries = zip.folder('audio');
  if (audioEntries) {
    const tasks: Promise<void>[] = [];
    audioEntries.forEach((relPath, entry) => {
      if (!entry.dir) {
        tasks.push(
          entry.async('blob').then((blob) => {
            const key = relPath.replace(/\.[^.]+$/, '');
            return saveBlobToDb(key, blob, 'audio/webm');
          })
        );
      }
    });
    await Promise.all(tasks);
  }

  await saveProjectToDb(parsed);
  return parsed;
}

/**
 * Uses Web Share API on Mobile/Tablet (Zalo / Quick Share / AirDrop) when available,
 * and falls back cleanly to browser file download on Desktop.
 */
export async function shareOrDownloadFile(
  blob: Blob,
  filename: string,
  mimeType?: string
): Promise<'shared' | 'downloaded'> {
  const type = mimeType || blob.type || 'application/octet-stream';
  try {
    if (typeof navigator !== 'undefined' && navigator.share && navigator.canShare) {
      const file = new File([blob], filename, { type });
      if (navigator.canShare({ files: [file] })) {
        await navigator.share({
          title: filename,
          files: [file],
        });
        return 'shared';
      }
    }
  } catch (err) {
    // User cancelled share or unsupported file type -> fall back to download
    if ((err as DOMException)?.name === 'AbortError') {
      return 'shared';
    }
  }

  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1500);
  return 'downloaded';
}
