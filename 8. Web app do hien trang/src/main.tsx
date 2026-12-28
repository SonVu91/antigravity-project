import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './index.css';
import { autoCheckAndUpdate, cleanVersionQueryParam } from './core/appVersion';

cleanVersionQueryParam();

if (!import.meta.env.DEV && typeof window !== 'undefined') {
  void autoCheckAndUpdate();

  // Re-check whenever user resumes the PWA / switches back to tab / regains network / returns from bfcache
  let lastCheckTs = Date.now();
  const throttledCheck = () => {
    const now = Date.now();
    if (now - lastCheckTs < 5000) return;
    lastCheckTs = now;
    void autoCheckAndUpdate();
  };

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') throttledCheck();
  });
  window.addEventListener('pageshow', (e) => {
    if (e.persisted) throttledCheck();
  });
  window.addEventListener('online', throttledCheck);

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      void autoCheckAndUpdate();
    });
  }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
