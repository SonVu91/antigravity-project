import { normalizeSpaces } from './labels';

export interface ParsedFolderGroup {
  id: string;
  folderKey: string;
  roomName: string;
  files: File[];
}

export interface FileLikeWithPath {
  name: string;
  type?: string;
  webkitRelativePath?: string;
}

const IMAGE_EXT_REGEX = /\.(jpe?g|png|webp|bmp|avif)$/i;

export function isSupportedImageFile(file: FileLikeWithPath): boolean {
  if (file.type && file.type.startsWith('image/')) return true;
  return IMAGE_EXT_REGEX.test(file.name);
}

/**
 * Cleans common numeric prefixes from folder names, e.g.:
 * "01. Phong Khach - Bep" -> "PHONG KHACH - BEP"
 * "02_Phong Ngu Master" -> "PHONG NGU MASTER"
 */
export function cleanRoomFolderName(folderName: string): string {
  const stripped = folderName
    .replace(/^\s*\d+\s*[-._)]\s*/u, '')
    .replace(/_/g, ' ');
  return normalizeSpaces(stripped || folderName).toLocaleUpperCase('vi-VN');
}

export function naturalCompare(a: string, b: string): number {
  return a.localeCompare(b, 'vi', { numeric: true, sensitivity: 'base' });
}

export function groupFilesBySubfolder<T extends FileLikeWithPath>(
  files: Iterable<T>,
): Array<{ folderKey: string; roomName: string; files: T[] }> {
  const buckets = new Map<string, T[]>();

  for (const file of files) {
    if (!isSupportedImageFile(file)) continue;
    const relPath = (file.webkitRelativePath || '').replace(/\\/g, '/');
    const parts = relPath.split('/').filter(Boolean);

    // If user picked parent folder: parts = [parent, subfolder, ..., filename]
    // If files are directly inside parent folder: parts = [parent, filename]
    let folderKey = 'KHÔNG GIAN CHÍNH';
    if (parts.length >= 3) {
      folderKey = parts[1];
    } else if (parts.length === 2) {
      folderKey = parts[0];
    }

    const list = buckets.get(folderKey) ?? [];
    list.push(file);
    buckets.set(folderKey, list);
  }

  return Array.from(buckets.entries())
    .sort(([keyA], [keyB]) => naturalCompare(keyA, keyB))
    .map(([folderKey, groupFiles]) => ({
      folderKey,
      roomName: cleanRoomFolderName(folderKey),
      files: groupFiles.sort((a, b) => naturalCompare(a.name, b.name)),
    }));
}
