export const APP_VERSION: string =
  typeof __APP_VERSION__ !== 'undefined' ? __APP_VERSION__ : '1.3.1';
export const BUILD_ID: string =
  typeof __BUILD_ID__ !== 'undefined' ? __BUILD_ID__ : 'dev';

const RELOAD_GUARD_KEY = 'ips_reloaded_build_id';

export interface VersionCheckResult {
  status: 'up-to-date' | 'updating' | 'offline';
  currentVersion: string;
  remoteVersion?: string;
}

async function clearPwaCachesAndReload(targetBuildId: string): Promise<void> {
  try {
    sessionStorage.setItem(RELOAD_GUARD_KEY, targetBuildId);
  } catch {
    // ignore
  }

  try {
    if ('serviceWorker' in navigator) {
      const regs = await navigator.serviceWorker.getRegistrations();
      await Promise.all(regs.map((r) => r.unregister()));
    }
  } catch {
    // ignore
  }

  try {
    if ('caches' in window) {
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => caches.delete(k)));
    }
  } catch {
    // ignore
  }

  // Force clean reload from network
  const url = new URL(window.location.href);
  url.searchParams.set('v', targetBuildId);
  window.location.replace(url.toString());
}

/**
 * Checks `./version.json` directly from the network (bypassing SW and HTTP cache).
 * If a newer build is deployed, clears stale PWA caches and reloads immediately.
 */
export async function checkForAppUpdate(options?: { forceReload?: boolean }): Promise<VersionCheckResult> {
  if (import.meta.env.DEV) {
    return { status: 'up-to-date', currentVersion: APP_VERSION };
  }

  try {
    const base = import.meta.env.BASE_URL || '/';
    const versionUrl = `${base.endsWith('/') ? base : `${base}/`}version.json?t=${Date.now()}`;
    const res = await fetch(versionUrl, {
      cache: 'no-store',
      headers: { 'Cache-Control': 'no-cache' },
    });
    if (!res.ok) {
      return { status: 'offline', currentVersion: APP_VERSION };
    }
    const data = (await res.json()) as { version?: string; buildId?: string };
    if (!data.buildId || data.buildId === BUILD_ID) {
      return {
        status: 'up-to-date',
        currentVersion: APP_VERSION,
        remoteVersion: data.version,
      };
    }

    // Prevent infinite reload loop if CDN is temporarily inconsistent
    const lastReloaded = (() => {
      try {
        return sessionStorage.getItem(RELOAD_GUARD_KEY);
      } catch {
        return null;
      }
    })();

    if (!options?.forceReload && lastReloaded === data.buildId) {
      return {
        status: 'up-to-date',
        currentVersion: APP_VERSION,
        remoteVersion: data.version,
      };
    }

    await clearPwaCachesAndReload(data.buildId);
    return {
      status: 'updating',
      currentVersion: APP_VERSION,
      remoteVersion: data.version,
    };
  } catch {
    return { status: 'offline', currentVersion: APP_VERSION };
  }
}

/**
 * Installs automatic update listeners:
 * 1. Immediately checks version.json on page load
 * 2. Re-checks whenever user returns to the tab or reconnects online
 * 3. Reloads cleanly when a new Service Worker takes control
 */
export function setupAutoUpdateMonitor(): void {
  if (import.meta.env.DEV || typeof window === 'undefined') return;

  // Clean up any temporary ?v=... query param after reload
  try {
    const url = new URL(window.location.href);
    if (url.searchParams.has('v')) {
      url.searchParams.delete('v');
      window.history.replaceState({}, '', url.toString());
    }
  } catch {
    // ignore
  }

  let swReloading = false;
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (swReloading) return;
      swReloading = true;
      window.location.reload();
    });
  }

  void checkForAppUpdate();

  let lastCheckAt = Date.now();
  const throttledCheck = () => {
    const now = Date.now();
    if (now - lastCheckAt < 15_000) return;
    lastCheckAt = now;
    void checkForAppUpdate();
  };

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      throttledCheck();
    }
  });
  window.addEventListener('online', throttledCheck);
}
