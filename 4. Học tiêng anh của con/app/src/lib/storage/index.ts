import { GoogleDriveStorage } from "./drive";
import { LocalFileStorage } from "./local";
import type { StorageAdapter } from "./types";

let cachedAdapter: StorageAdapter | null = null;

export function getStorage(): StorageAdapter {
  if (cachedAdapter) return cachedAdapter;

  const clientId = process.env.GOOGLE_CLIENT_ID?.trim();
  const clientSecret = process.env.GOOGLE_CLIENT_SECRET?.trim();
  const refreshToken = process.env.GOOGLE_REFRESH_TOKEN?.trim();
  const folderId = process.env.GOOGLE_DRIVE_FOLDER_ID?.trim();

  if (clientId && clientSecret && refreshToken && folderId) {
    cachedAdapter = new GoogleDriveStorage({
      clientId,
      clientSecret,
      refreshToken,
      folderId,
    });
  } else {
    cachedAdapter = new LocalFileStorage();
  }

  return cachedAdapter;
}
