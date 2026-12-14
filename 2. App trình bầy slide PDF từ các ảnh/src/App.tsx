import { Loader2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { BatchGenerateModal } from './components/modals/BatchGenerateModal';
import { ExportPdfModal } from './components/modals/ExportPdfModal';
import { ProjectManagerModal } from './components/modals/ProjectManagerModal';
import { InspectorPanel } from './components/studio/InspectorPanel';
import { LiveCanvas } from './components/studio/LiveCanvas';
import { PageNavigator } from './components/studio/PageNavigator';
import { TopToolbar } from './components/studio/TopToolbar';
import { usePortfolioStore } from './store/usePortfolioStore';

interface ToastState {
  id: number;
  message: string;
  type: 'info' | 'success' | 'error';
}

export function App() {
  const initialized = usePortfolioStore((s) => s.initialized);
  const initializeApp = usePortfolioStore((s) => s.initializeApp);
  const undo = usePortfolioStore((s) => s.undo);
  const redo = usePortfolioStore((s) => s.redo);

  const [projectManagerOpen, setProjectManagerOpen] = useState(false);
  const [batchModalOpen, setBatchModalOpen] = useState(false);
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);

  const showToast = useCallback((message: string, type: 'info' | 'success' | 'error' = 'info') => {
    const id = Date.now();
    setToast({ id, message, type });
    setTimeout(() => {
      setToast((curr) => (curr?.id === id ? null : curr));
    }, 3400);
  }, []);

  useEffect(() => {
    initializeApp();
  }, [initializeApp]);

  // Global Keyboard Shortcuts: Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isEditingInput =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable);
      if (isEditingInput) return;

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) redo();
        else undo();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        e.preventDefault();
        redo();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [undo, redo]);

  if (!initialized) {
    return (
      <div className="h-screen w-screen bg-zinc-950 text-zinc-200 flex flex-col items-center justify-center gap-3">
        <Loader2 className="w-8 h-8 animate-spin text-amber-300" />
        <p className="text-sm text-zinc-400">Đang khởi tạo Interior Portfolio Studio...</p>
      </div>
    );
  }

  return (
    <div className="h-screen w-screen flex flex-col bg-zinc-950 text-zinc-100 overflow-hidden">
      <TopToolbar
        onOpenProjectManager={() => setProjectManagerOpen(true)}
        onOpenBatchModal={() => setBatchModalOpen(true)}
        onOpenExportPdf={() => setExportModalOpen(true)}
        onToast={showToast}
      />

      <div className="flex-1 min-h-0 flex overflow-hidden">
        <PageNavigator onOpenBatchModal={() => setBatchModalOpen(true)} />
        <LiveCanvas onToast={showToast} />
        <InspectorPanel onToast={showToast} />
      </div>

      <ProjectManagerModal
        open={projectManagerOpen}
        onClose={() => setProjectManagerOpen(false)}
        onToast={showToast}
      />

      <BatchGenerateModal
        open={batchModalOpen}
        onClose={() => setBatchModalOpen(false)}
        onToast={showToast}
      />

      <ExportPdfModal
        open={exportModalOpen}
        onClose={() => setExportModalOpen(false)}
        onToast={showToast}
      />

      {toast && (
        <div
          className={`fixed bottom-14 left-1/2 -translate-x-1/2 z-[60] px-4 py-2 rounded-xl border shadow-2xl text-xs font-medium backdrop-blur-md transition ${
            toast.type === 'success'
              ? 'bg-emerald-950/90 border-emerald-500/40 text-emerald-200'
              : toast.type === 'error'
                ? 'bg-red-950/90 border-red-500/40 text-red-200'
                : 'bg-zinc-900/95 border-zinc-700 text-zinc-100'
          }`}
        >
          {toast.message}
        </div>
      )}
    </div>
  );
}

export default App;
