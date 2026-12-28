import React, { useEffect } from 'react';
import { FileOutput, Grid3X3, Image, Map } from 'lucide-react';
import { useSurveyStore, type ActiveTab } from './store/useSurveyStore';
import { useWakeLock } from './hooks/useWakeLock';
import { TopHeader } from './components/Header/TopHeader';
import { PlanCanvas } from './components/PlanCanvas/PlanCanvas';
import { MatrixView } from './components/MatrixView/MatrixView';
import { ElevationView } from './components/ElevationView/ElevationView';
import { ReportPreview } from './components/ReportPreview/ReportPreview';
import { KeypadSheet } from './components/KeypadSheet/KeypadSheet';

const TABS: { id: ActiveTab; label: string; short: string; icon: React.ReactNode }[] = [
  { id: 'plan', label: '① Mặt bằng', short: 'Mặt bằng', icon: <Map className="h-4 w-4" /> },
  { id: 'matrix', label: '② Ma trận', short: 'Ma trận', icon: <Grid3X3 className="h-4 w-4" /> },
  { id: 'elevation', label: '③ Mặt đứng & Ảnh', short: 'Mặt đứng', icon: <Image className="h-4 w-4" /> },
  { id: 'export', label: '④ Xuất file', short: 'Xuất file', icon: <FileOutput className="h-4 w-4" /> },
];

export default function App() {
  const activeTab = useSurveyStore((s) => s.activeTab);
  const theme = useSurveyStore((s) => s.theme);
  const setActiveTab = useSurveyStore((s) => s.setActiveTab);
  const hydrateFromDb = useSurveyStore((s) => s.hydrateFromDb);

  // Hydrate offline IndexedDB project + settings on mount
  useEffect(() => {
    hydrateFromDb();
  }, [hydrateFromDb]);

  // Apply Dark / High-Contrast Sunlight theme & opt-out mobile Force Dark (Samsung Internet / Chrome Auto-Dark)
  useEffect(() => {
    const isSunlight = theme === 'sunlight';
    document.documentElement.setAttribute('data-theme', theme);
    document.documentElement.style.colorScheme = isSunlight ? 'only light' : 'dark';

    let colorSchemeMeta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
    if (!colorSchemeMeta) {
      colorSchemeMeta = document.createElement('meta');
      colorSchemeMeta.name = 'color-scheme';
      document.head.appendChild(colorSchemeMeta);
    }
    colorSchemeMeta.content = isSunlight ? 'only light' : 'dark';

    let themeColorMeta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    if (!themeColorMeta) {
      themeColorMeta = document.createElement('meta');
      themeColorMeta.name = 'theme-color';
      document.head.appendChild(themeColorMeta);
    }
    themeColorMeta.content = isSunlight ? '#f1f5f9' : '#0f172a';
  }, [theme]);

  // Keep screen awake on Mobile / Samsung Tab / iPad while measuring
  useWakeLock(activeTab === 'plan' || activeTab === 'matrix');

  // Global keyboard shortcuts (Bluetooth / Book Cover Keyboard / PC)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isInput =
        target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);
      if (isInput) return;

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) useSurveyStore.temporal.getState().redo();
        else useSurveyStore.temporal.getState().undo();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        e.preventDefault();
        useSurveyStore.temporal.getState().redo();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <div
      className="app-workspace flex h-full w-full flex-col overflow-hidden"
      style={{ backgroundColor: 'var(--bg-app)', color: 'var(--text-primary)' }}
    >
      <TopHeader />

      {/* Main Content Area */}
      <main className="relative flex-1 overflow-hidden">
        {activeTab === 'plan' && <PlanCanvas />}
        {activeTab === 'matrix' && <MatrixView />}
        {activeTab === 'elevation' && <ElevationView />}
        {activeTab === 'export' && <ReportPreview />}
      </main>

      {/* Bottom 4-Tab Navigation Bar (Thumb-friendly >= 44px) */}
      <nav
        className="z-30 grid grid-cols-4 border-t"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
      >
        {TABS.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              data-testid={`tab-${tab.id}`}
              className={`touch-btn flex flex-col items-center justify-center gap-0.5 py-2 text-xs font-semibold transition sm:flex-row sm:gap-2 ${
                isActive ? '' : 'opacity-75 hover:opacity-100'
              }`}
              style={
                isActive
                  ? { borderTop: '2px solid var(--accent)', color: 'var(--accent)' }
                  : { borderTop: '2px solid transparent' }
              }
            >
              {tab.icon}
              <span className="hidden sm:inline">{tab.label}</span>
              <span className="text-[11px] sm:hidden">{tab.short}</span>
            </button>
          );
        })}
      </nav>

      {/* 1-Hand Custom Numeric Keypad Bottom Sheet */}
      <KeypadSheet />
    </div>
  );
}
