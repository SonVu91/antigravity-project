import { describe, expect, it } from 'vitest';
import {
  loadCompanyProfile,
  loadLatestProjectFromDb,
  saveCompanyProfile,
  saveProjectToDb,
} from '../storage';
import { createDefaultProject } from '../schema';

describe('storage.ts — Offline IndexedDB (Dexie)', () => {
  it('persists and reloads a v1.4 project and company profile', async () => {
    const proj = createDefaultProject();
    proj.meta.name = 'Căn hộ 1205 - Test Offline';
    await saveProjectToDb(proj);

    const loaded = await loadLatestProjectFromDb();
    expect(loaded).not.toBeNull();
    expect(loaded?.meta.name).toBe('Căn hộ 1205 - Test Offline');
    expect(loaded?.schemaVersion).toBe('1.4');

    await saveCompanyProfile({
      companyName: 'NỘI THẤT ABC',
      phone: '0909123456',
      website: 'abc.vn',
      defaultSurveyor: 'Anh Sơn',
    });
    const profile = await loadCompanyProfile();
    expect(profile.companyName).toBe('NỘI THẤT ABC');
    expect(profile.defaultSurveyor).toBe('Anh Sơn');
  });
});
