export const APP_VERSION =
  typeof __APP_VERSION__ !== 'undefined' ? __APP_VERSION__ : '1.11.1';
export const APP_BUILD_ID =
  typeof __BUILD_ID__ !== 'undefined' ? __BUILD_ID__ : 'dev';

export interface RemoteVersionInfo {
  version: string;
  buildId: string;
  builtAt?: string;
}

const RELOAD_GUARD_KEY = 'ssp_reloaded_build_id';
let isUpdating = false;

/**
 * Unregisters all Service Workers, clears all Workbox/Cache Storage caches,
 * and navigates to a cache-busted URL so iOS Safari, Android Chrome, and Samsung Internet
 * ALWAYS fetch the freshest HTML/JS bundle (never serving stale HTTP/bfcache/SW cache).
 */
export async function forceUpdateToLatest(targetBuildId?: string): Promise<void> {
  if (typeof window === 'undefined' || isUpdating) return;
  isUpdating = true;

  if (targetBuildId) {
    try {
      sessionStorage.setItem(RELOAD_GUARD_KEY, targetBuildId);
    } catch {
      // ignore storage errors
    }
  }

  try {
    if ('serviceWorker' in navigator) {
      const regs = await navigator.serviceWorker.getRegistrations();
      await Promise.all(regs.map((r) => r.unregister().catch(() => {})));
    }
  } catch {
    // ignore
  }

  try {
    if ('caches' in window) {
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => caches.delete(k).catch(() => {})));
    }
  } catch {
    // ignore
  }

  // Use replace with cache-busting query param to defeat mobile bfcache & disk cache
  const url = new URL(window.location.href);
  url.searchParams.set('_v', String(Date.now()));
  window.location.replace(url.toString());
}

/**
 * Cleans up the temporary `?_v=...` cache-busting query param from the URL bar after reload.
 */
export function cleanVersionQueryParam(): void {
  if (typeof window === 'undefined') return;
  try {
    const url = new URL(window.location.href);
    if (url.searchParams.has('_v')) {
      url.searchParams.delete('_v');
      window.history.replaceState({}, '', url.pathname + url.search + url.hash);
    }
  } catch {
    // ignore
  }
}

/**
 * Fetches `/version.json` directly from the network (never cached).
 * Returns `{ hasUpdate, remote }` or `null` if offline / unreachable.
 */
export async function checkRemoteVersion(): Promise<{
  hasUpdate: boolean;
  remote: RemoteVersionInfo;
} | null> {
  if (typeof window === 'undefined' || !navigator.onLine) return null;
  try {
    const res = await fetch(`/version.json?t=${Date.now()}`, {
      cache: 'no-store',
      headers: { 'Cache-Control': 'no-cache' },
    });
    if (!res.ok) return null;
    const remote = (await res.json()) as RemoteVersionInfo;
    if (!remote?.buildId) return null;
    return {
      hasUpdate: APP_BUILD_ID !== 'dev' && remote.buildId !== APP_BUILD_ID,
      remote,
    };
  } catch {
    return null;
  }
}

/**
 * Checks for a newer build and automatically updates + reloads when online.
 * Safe against infinite reload loops via sessionStorage guard.
 */
export async function autoCheckAndUpdate(): Promise<boolean> {
  if (import.meta.env.DEV || typeof window === 'undefined' || !navigator.onLine) {
    return false;
  }

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker
      .getRegistrations()
      .then((regs) => regs.forEach((r) => r.update().catch(() => {})))
      .catch(() => {});
  }

  const check = await checkRemoteVersion();
  if (!check || !check.hasUpdate) return false;

  try {
    if (sessionStorage.getItem(RELOAD_GUARD_KEY) === check.remote.buildId) {
      // Already attempted auto-reload for this buildId in this tab; notify UI so user can tap manually
      window.dispatchEvent(
        new CustomEvent('ssp:update-available', { detail: check.remote })
      );
      return true;
    }
  } catch {
    // ignore
  }

  await forceUpdateToLatest(check.remote.buildId);
  return true;
}
