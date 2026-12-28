import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './index.css';

// Auto-fresh PWA update check: when online, pressing F5 or reopening always loads the newest build
async function checkForLatestBuild() {
  if (import.meta.env.DEV || typeof window === 'undefined' || !navigator.onLine) return;

  const RELOAD_KEY = 'ssp_reloaded_build_id';
  let reloading = false;
  const triggerSafeReload = (targetBuildId: string) => {
    if (reloading) return;
    try {
      if (sessionStorage.getItem(RELOAD_KEY) === targetBuildId) return;
      sessionStorage.setItem(RELOAD_KEY, targetBuildId);
    } catch {
      // ignore storage errors
    }
    reloading = true;
    window.location.reload();
  };

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      triggerSafeReload(`sw-${Date.now()}`);
    });
    navigator.serviceWorker.getRegistrations().then((regs) => {
      regs.forEach((r) => r.update().catch(() => {}));
    });
  }

  try {
    const res = await fetch(`/version.json?t=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) return;
    const remote = (await res.json()) as { buildId?: string };
    if (remote?.buildId && remote.buildId !== __BUILD_ID__) {
      if ('serviceWorker' in navigator) {
        const regs = await navigator.serviceWorker.getRegistrations();
        await Promise.all(regs.map((r) => r.unregister().catch(() => {})));
      }
      if ('caches' in window) {
        const keys = await caches.keys();
        await Promise.all(keys.map((k) => caches.delete(k).catch(() => {})));
      }
      triggerSafeReload(remote.buildId);
    }
  } catch {
    // Offline or network error — keep running offline PWA seamlessly
  }
}

void checkForLatestBuild();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
