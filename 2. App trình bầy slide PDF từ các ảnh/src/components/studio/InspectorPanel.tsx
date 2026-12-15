import {
  BookmarkCheck,
  CalendarCheck,
  Compass,
  Copy,
  Eye,
  EyeOff,
  Image as ImageIcon,
  LayoutGrid,
  Loader2,
  MapPin,
  Maximize,
  Palette,
  Plus,
  RefreshCw,
  RotateCcw,
  Settings2,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import { useRef, useState, type DragEvent, type MouseEvent } from 'react';
import { requiredSlotCountForLayout, usePortfolioStore } from '../../store/usePortfolioStore';
import type {
  FontPairingId,
  LabelLanguageMode,
  LayoutId,
  ThemeId,
} from '../../types/portfolio';
import {
  clearBrandDefaults,
  hasSavedBrandDefaults,
  saveBrandDefaultsFromSettings,
} from '../../utils/brandDefaults';
import { formatTodayDate } from '../../utils/dateUtils';
import {
  importFloorPlanFiles,
  importFloorPlanReplacement,
} from '../../utils/floorPlanImporter';
import { processAndStoreImage, useMediaUrl } from '../../utils/imageProcessor';
import {
  analyzeMaterialsWithGemini,
  getStoredGeminiApiKey,
  setStoredGeminiApiKey,
} from '../../utils/materialExtractor';
import { resolvePageContext } from '../../utils/pageInheritance';
import { FONT_PAIRINGS, THEMES } from '../../utils/themes';

type InspectorTab = 'global' | 'layout' | 'media';

const COVER_LAYOUT_OPTIONS: Array<{ id: LayoutId; name: string; desc: string }> = [
  { id: 'cover-1', name: 'Classic Band', desc: 'Nền tối + dải băng màu nhấn' },
  { id: 'cover-2', name: 'Full-Bleed Hero', desc: 'Ảnh tràn viền + chữ nổi' },
  { id: 'cover-3', name: 'Editorial Split', desc: 'Chia đôi 40% chữ / 60% ảnh' },
];

const DIVIDER_LAYOUT_OPTIONS: Array<{ id: LayoutId; name: string; desc: string }> = [
  { id: 'divider-1', name: 'Horizontal Band', desc: 'Dải băng ngang giữa trang' },
  { id: 'divider-2', name: 'Minimalist Numbered', desc: 'Số thứ tự lớn làm nền mờ' },
  { id: 'divider-3', name: 'Preview Strip', desc: 'Tên phòng + 3 ảnh xem trước' },
];

const CONTENT_LAYOUT_OPTIONS: Array<{ id: LayoutId; name: string; desc: string }> = [
  { id: 'content-1', name: 'Sidebar Info', desc: '72% ảnh lớn + 28% thông tin' },
  { id: 'content-2', name: 'Full-Bleed Card', desc: 'Tràn viền + thẻ Glassmorphism' },
  { id: 'content-3', name: '2-Image Split', desc: 'So sánh 2 góc nhìn' },
  { id: 'content-4', name: '3-Image Gallery', desc: '1 ảnh chính + 2 ảnh chi tiết' },
];

interface InspectorPanelProps {
  onToast: (message: string, type?: 'info' | 'success' | 'error') => void;
}

export function InspectorPanel({ onToast }: InspectorPanelProps) {
  const project = usePortfolioStore((s) => s.activeProject);
  const selectedPageId = usePortfolioStore((s) => s.selectedPageId);
  const selectedSlotIndex = usePortfolioStore((s) => s.selectedSlotIndex);
  const selectSlot = usePortfolioStore((s) => s.selectSlot);
  const updateSettings = usePortfolioStore((s) => s.updateSettings);
  const addFloorPlansAndAutoMatch = usePortfolioStore((s) => s.addFloorPlansAndAutoMatch);
  const replaceFloorPlanImage = usePortfolioStore((s) => s.replaceFloorPlanImage);
  const renameFloorPlan = usePortfolioStore((s) => s.renameFloorPlan);
  const removeFloorPlan = usePortfolioStore((s) => s.removeFloorPlan);
  const applyFitModeToAllPages = usePortfolioStore((s) => s.applyFitModeToAllPages);
  const autoExtractSwatchesForPage = usePortfolioStore((s) => s.autoExtractSwatchesForPage);
  const updatePage = usePortfolioStore((s) => s.updatePage);
  const changePageLayout = usePortfolioStore((s) => s.changePageLayout);
  const updateSlot = usePortfolioStore((s) => s.updateSlot);
  const assignImageToSlot = usePortfolioStore((s) => s.assignImageToSlot);
  const updateCameraPin = usePortfolioStore((s) => s.updateCameraPin);
  const copyPinFromPreviousPage = usePortfolioStore((s) => s.copyPinFromPreviousPage);

  const [activeTab, setActiveTab] = useState<InspectorTab>('global');
  const [geminiKey, setGeminiKey] = useState<string>(() => getStoredGeminiApiKey());
  const [showGeminiKey, setShowGeminiKey] = useState(false);
  const [isImportingFloorPlan, setIsImportingFloorPlan] = useState(false);
  const [floorPlanProgress, setFloorPlanProgress] = useState('');
  const [replacingFloorPlanId, setReplacingFloorPlanId] = useState<string | null>(null);
  const [isExtractingPage, setIsExtractingPage] = useState(false);
  const [isExtractingAll, setIsExtractingAll] = useState(false);
  const [extractAllProgress, setExtractAllProgress] = useState('');
  const [hasCustomDefaults, setHasCustomDefaults] = useState(() => hasSavedBrandDefaults());
  const [savingDefaults, setSavingDefaults] = useState(false);

  const logoInputRef = useRef<HTMLInputElement | null>(null);
  const floorPlanInputRef = useRef<HTMLInputElement | null>(null);
  const replaceFloorPlanInputRef = useRef<HTMLInputElement | null>(null);
  const slotImageInputRef = useRef<HTMLInputElement | null>(null);

  const pageIndex = project
    ? Math.max(
        0,
        project.pages.findIndex((p) => p.id === selectedPageId),
      )
    : 0;
  const page = project?.pages[pageIndex];
  const resolvedCtx = project && page ? resolvePageContext(project.pages, pageIndex, project.settings) : null;

  const activeFloorPlanUrl = useMediaUrl(resolvedCtx?.floorPlan?.imageId, false);
  const logoUrl = useMediaUrl(project?.settings.studioLogoId, true);

  if (!project || !page || !resolvedCtx) return null;

  const settings = project.settings;
  const slotCount = requiredSlotCountForLayout(page.layoutId);
  const safeSlotIdx = Math.min(selectedSlotIndex, Math.max(0, slotCount - 1));
  const currentSlot = page.images[safeSlotIdx];

  const handleUploadLogo = async (file: File) => {
    try {
      const rec = await processAndStoreImage(file, project.id, {
        maxEdge: 1200,
        preserveTransparency: true,
      });
      updateSettings({ studioLogoId: rec.id });
      onToast('Đã cập nhật logo thương hiệu', 'success');
    } catch (err) {
      onToast(`Lỗi tải logo: ${(err as Error).message}`, 'error');
    }
  };

  const handleUploadFloorPlans = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    if (files.length === 0 || isImportingFloorPlan) return;
    setIsImportingFloorPlan(true);
    setFloorPlanProgress('Đang xử lý mặt bằng...');
    try {
      const imported = await importFloorPlanFiles(files, project.id, (msg) =>
        setFloorPlanProgress(msg),
      );
      if (imported.length === 0) {
        onToast('Không tìm thấy file ảnh hoặc PDF hợp lệ', 'error');
        return;
      }
      const result = addFloorPlansAndAutoMatch(imported);
      const parts: string[] = [];
      if (result.added > 0) parts.push(`thêm ${result.added} mặt bằng`);
      if (result.updated > 0) parts.push(`cập nhật ${result.updated} mặt bằng`);
      if (result.matchedPages > 0) parts.push(`tự gắn cho ${result.matchedPages} phân khu/trang`);
      onToast(`Đã ${parts.join(', ')}`, 'success');
    } catch (err) {
      onToast(`Lỗi tải mặt bằng: ${(err as Error).message}`, 'error');
    } finally {
      setIsImportingFloorPlan(false);
      setFloorPlanProgress('');
    }
  };

  const handleReplaceFloorPlan = async (floorPlanId: string, file: File) => {
    setIsImportingFloorPlan(true);
    setFloorPlanProgress('Đang cập nhật mặt bằng...');
    try {
      const newImageId = await importFloorPlanReplacement(file, project.id);
      replaceFloorPlanImage(floorPlanId, newImageId);
      onToast('Đã cập nhật mặt bằng mới cho toàn bộ slide liên quan', 'success');
    } catch (err) {
      onToast(`Lỗi cập nhật mặt bằng: ${(err as Error).message}`, 'error');
    } finally {
      setIsImportingFloorPlan(false);
      setFloorPlanProgress('');
      setReplacingFloorPlanId(null);
    }
  };

  const handleFloorPlanDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer.files?.length) {
      void handleUploadFloorPlans(e.dataTransfer.files);
    }
  };

  const handleAutoExtractCurrentPage = async () => {
    const primaryImageId = page.images.find((s) => s.imageId)?.imageId;
    if (!primaryImageId) {
      onToast('Trang này chưa có ảnh để trích vật liệu', 'info');
      return;
    }
    setIsExtractingPage(true);
    try {
      const swatches = await autoExtractSwatchesForPage(page.id, primaryImageId);
      const key = geminiKey.trim();
      if (!key) {
        onToast(
          `Đã trích ${swatches.length} tông màu offline. Nhập Gemini API Key ở tab Dự án để AI viết tên vật liệu chi tiết.`,
          'info',
        );
        return;
      }
      const notes = await analyzeMaterialsWithGemini(primaryImageId, resolvedCtx.roomName, key);
      updatePage(page.id, { materialNotes: notes });
      onToast('Đã tự động trích bảng màu & mô tả vật liệu bằng AI', 'success');
    } catch (err) {
      onToast((err as Error).message, 'error');
    } finally {
      setIsExtractingPage(false);
    }
  };

  const handleAutoExtractAllPages = async () => {
    const contentPages = project.pages.filter(
      (p) => p.type === 'content' && p.images.some((s) => Boolean(s.imageId)),
    );
    if (contentPages.length === 0) {
      onToast('Chưa có trang nội dung nào có ảnh để trích vật liệu', 'info');
      return;
    }
    const key = geminiKey.trim();
    setIsExtractingAll(true);
    let aiCount = 0;
    let swatchCount = 0;
    try {
      for (let i = 0; i < contentPages.length; i++) {
        const target = contentPages[i];
        const imgId = target.images.find((s) => s.imageId)?.imageId;
        if (!imgId) continue;

        setExtractAllProgress(
          key
            ? `Đang phân tích AI trang ${i + 1}/${contentPages.length}...`
            : `Đang trích bảng màu trang ${i + 1}/${contentPages.length}...`,
        );

        const sw = await autoExtractSwatchesForPage(target.id, imgId);
        if (sw.length > 0) swatchCount += 1;

        if (key) {
          const idxInProject = project.pages.findIndex((p) => p.id === target.id);
          const ctx = resolvePageContext(project.pages, Math.max(0, idxInProject), project.settings);
          const notes = await analyzeMaterialsWithGemini(imgId, ctx.roomName, key);
          updatePage(target.id, { materialNotes: notes });
          aiCount += 1;
        }
      }

      if (key) {
        onToast(`Đã AI trích vật liệu cho ${aiCount}/${contentPages.length} trang`, 'success');
      } else {
        onToast(
          `Đã trích bảng màu offline cho ${swatchCount} trang (chưa có Gemini API Key cho mô tả chữ)`,
          'info',
        );
      }
    } catch (err) {
      onToast(`Dừng giữa chừng: ${(err as Error).message}`, 'error');
    } finally {
      setIsExtractingAll(false);
      setExtractAllProgress('');
    }
  };

  const handleUploadSlotImage = async (file: File) => {
    try {
      const rec = await processAndStoreImage(file, project.id, {
        maxEdge: 2560,
        jpegQuality: 0.92,
      });
      assignImageToSlot(page.id, safeSlotIdx, rec.id);
      onToast(`Đã chèn ảnh vào khung ${safeSlotIdx + 1}`, 'success');
    } catch (err) {
      onToast(`Lỗi chèn ảnh: ${(err as Error).message}`, 'error');
    }
  };

  const handleMiniMapClick = (e: MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, Math.round(((e.clientX - rect.left) / rect.width) * 1000) / 10));
    const y = Math.max(0, Math.min(100, Math.round(((e.clientY - rect.top) / rect.height) * 1000) / 10));
    updateCameraPin(page.id, { x, y, visible: true });
  };

  const layoutOptions =
    page.type === 'cover'
      ? COVER_LAYOUT_OPTIONS
      : page.type === 'divider'
        ? DIVIDER_LAYOUT_OPTIONS
        : CONTENT_LAYOUT_OPTIONS;

  return (
    <aside className="w-[324px] shrink-0 border-l border-zinc-800 bg-zinc-900/75 flex flex-col h-full">
      {/* 3 Tabs Header */}
      <div className="grid grid-cols-3 border-b border-zinc-800 bg-zinc-900 p-1 gap-1 shrink-0">
        {(
          [
            { id: 'global', label: 'Dự án', icon: Settings2 },
            { id: 'layout', label: 'Bố cục', icon: LayoutGrid },
            { id: 'media', label: 'Ảnh & Ghim', icon: ImageIcon },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-medium transition ${
                active
                  ? 'bg-zinc-800 text-amber-300 shadow-sm'
                  : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/40'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      <div className="flex-1 overflow-y-auto p-4 space-y-5 text-xs">
        {/* TAB 1: GLOBAL SETTINGS */}
        {activeTab === 'global' && (
          <>
            <section className="space-y-3">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Thông tin Dự án & Thương hiệu
              </h3>
              <div className="space-y-2.5">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-zinc-400 whitespace-nowrap">Tiêu đề hồ sơ</span>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          const flat = settings.projectName.replace(/\s+/g, ' ').trim();
                          let twoLine = flat;
                          if (flat.toLocaleUpperCase('vi-VN') === 'HỒ SƠ THIẾT KẾ NỘI THẤT') {
                            twoLine = 'HỒ SƠ THIẾT KẾ\nNỘI THẤT';
                          } else {
                            const words = flat.split(' ');
                            if (words.length >= 2) {
                              const mid = Math.ceil(words.length / 2);
                              twoLine = `${words.slice(0, mid).join(' ')}\n${words.slice(mid).join(' ')}`;
                            }
                          }
                          updateSettings({
                            projectName: twoLine,
                            coverTitleFontSize: Math.max(54, settings.coverTitleFontSize ?? 60),
                          });
                        }}
                        className={`px-2 py-0.5 rounded text-[10px] border whitespace-nowrap shrink-0 transition ${
                          settings.projectName.includes('\n')
                            ? 'bg-amber-300/20 border-amber-300/60 text-amber-200'
                            : 'bg-zinc-900 border-zinc-700 text-zinc-400 hover:text-zinc-200'
                        }`}
                        title="Tách thành 2 dòng cân đối"
                      >
                        2 dòng
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const oneLine = settings.projectName.replace(/\s+/g, ' ').trim();
                          updateSettings({
                            projectName: oneLine,
                            coverTitleFontSize: Math.min(44, settings.coverTitleFontSize ?? 60),
                          });
                        }}
                        className={`px-2 py-0.5 rounded text-[10px] border whitespace-nowrap shrink-0 transition ${
                          !settings.projectName.includes('\n')
                            ? 'bg-amber-300/20 border-amber-300/60 text-amber-200'
                            : 'bg-zinc-900 border-zinc-700 text-zinc-400 hover:text-zinc-200'
                        }`}
                        title="Gộp gọn trên 1 dòng"
                      >
                        1 dòng
                      </button>
                    </div>
                  </div>
                  <textarea
                    rows={2}
                    value={settings.projectName}
                    onChange={(e) => updateSettings({ projectName: e.target.value })}
                    placeholder={'HỒ SƠ THIẾT KẾ\nNỘI THẤT'}
                    className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none resize-none leading-snug"
                  />
                  <div className="space-y-1 bg-zinc-950/70 border border-zinc-800 rounded-lg px-2.5 py-1.5">
                    <div className="flex items-center justify-between text-[11px] text-zinc-400">
                      <span>Cỡ chữ tiêu đề</span>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-amber-200">
                          {settings.coverTitleFontSize ?? 60}px
                        </span>
                        {(settings.coverTitleFontSize ?? 60) !== 60 && (
                          <button
                            type="button"
                            onClick={() => updateSettings({ coverTitleFontSize: 60 })}
                            className="text-[10px] text-zinc-400 hover:text-amber-300"
                          >
                            60px
                          </button>
                        )}
                      </div>
                    </div>
                    <input
                      type="range"
                      min={36}
                      max={84}
                      step={2}
                      value={settings.coverTitleFontSize ?? 60}
                      onChange={(e) => updateSettings({ coverTitleFontSize: Number(e.target.value) })}
                      className="w-full accent-amber-300"
                    />
                  </div>
                </div>

                <label className="block space-y-1">
                  <span className="text-zinc-400">Chủ đầu tư</span>
                  <input
                    type="text"
                    value={settings.investorName}
                    onChange={(e) => updateSettings({ investorName: e.target.value })}
                    className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                  />
                </label>

                <div className="grid grid-cols-2 gap-2">
                  <label className="block space-y-1">
                    <span className="text-zinc-400">Địa điểm</span>
                    <input
                      type="text"
                      value={settings.address}
                      onChange={(e) => updateSettings({ address: e.target.value })}
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="text-zinc-400">Hạng mục</span>
                    <input
                      type="text"
                      value={settings.scope}
                      onChange={(e) => updateSettings({ scope: e.target.value })}
                      placeholder="VD: Thiết kế Nội thất"
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                    />
                  </label>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-zinc-400">Ngày tháng</span>
                      {settings.documentDateAuto ? (
                        <span className="text-[10px] text-emerald-400 font-medium">Tự động</span>
                      ) : (
                        <button
                          type="button"
                          onClick={() =>
                            updateSettings({
                              documentDate: formatTodayDate(),
                              documentDateAuto: true,
                            })
                          }
                          className="flex items-center gap-0.5 text-[10px] text-amber-300 hover:underline"
                          title="Đặt lại tự động cập nhật theo ngày hôm nay"
                        >
                          <CalendarCheck className="w-3 h-3" />
                          <span>Hôm nay</span>
                        </button>
                      )}
                    </div>
                    <input
                      type="text"
                      value={settings.documentDate}
                      onChange={(e) =>
                        updateSettings({
                          documentDate: e.target.value,
                          documentDateAuto: false,
                        })
                      }
                      placeholder="15/12/2026"
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                    />
                  </div>
                  <label className="block space-y-1">
                    <span className="text-zinc-400">Mã hồ sơ</span>
                    <input
                      type="text"
                      value={settings.documentCode}
                      onChange={(e) => updateSettings({ documentCode: e.target.value })}
                      placeholder="HS-01"
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                    />
                  </label>
                </div>

                <label className="block space-y-1">
                  <span className="text-zinc-400">Đơn vị thiết kế</span>
                  <input
                    type="text"
                    value={settings.studioName}
                    onChange={(e) => updateSettings({ studioName: e.target.value })}
                    className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                  />
                </label>

                {/* Studio Logo Upload & Size Control */}
                <div className="space-y-2 pt-1">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      {logoUrl ? (
                        <img
                          src={logoUrl}
                          alt="Logo"
                          className="h-10 max-w-[116px] object-contain bg-zinc-800 rounded p-1"
                        />
                      ) : (
                        <span className="text-zinc-500">Chưa có logo ảnh</span>
                      )}
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => logoInputRef.current?.click()}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700"
                      >
                        <Upload className="w-3.5 h-3.5" />
                        <span>Tải Logo</span>
                      </button>
                      {settings.studioLogoId && (
                        <button
                          type="button"
                          onClick={() => updateSettings({ studioLogoId: undefined })}
                          className="p-1.5 rounded-lg bg-zinc-800 hover:bg-red-500/20 text-zinc-400 hover:text-red-400"
                          title="Xóa logo"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                    <input
                      ref={logoInputRef}
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleUploadLogo(f);
                        e.target.value = '';
                      }}
                    />
                  </div>

                  {settings.studioLogoId && (
                    <div className="space-y-2 bg-zinc-950/70 border border-zinc-800 rounded-lg px-2.5 py-2">
                      <div className="space-y-1">
                        <div className="flex items-center justify-between text-[11px] text-zinc-400">
                          <span>Cỡ hiển thị Logo</span>
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-amber-200">
                              {Math.round((settings.logoScale ?? 1) * 100)}%
                            </span>
                            {(settings.logoScale ?? 1) !== 1 && (
                              <button
                                type="button"
                                onClick={() => updateSettings({ logoScale: 1 })}
                                className="text-[10px] text-zinc-400 hover:text-amber-300"
                                title="Đặt lại 100%"
                              >
                                100%
                              </button>
                            )}
                          </div>
                        </div>
                        <input
                          type="range"
                          min={0.5}
                          max={2}
                          step={0.05}
                          value={settings.logoScale ?? 1}
                          onChange={(e) => updateSettings({ logoScale: Number(e.target.value) })}
                          className="w-full accent-amber-300"
                        />
                      </div>

                      <label className="flex items-center justify-between text-[11px] text-zinc-300 cursor-pointer pt-1 border-t border-zinc-800/80">
                        <span>Hiện chữ tên đơn vị cạnh logo</span>
                        <input
                          type="checkbox"
                          checked={settings.showStudioNameWithLogo !== false}
                          onChange={(e) =>
                            updateSettings({ showStudioNameWithLogo: e.target.checked })
                          }
                          className="accent-amber-300 w-3.5 h-3.5"
                        />
                      </label>
                    </div>
                  )}

                  {/* Save Current Brand Settings & Logo as Default for New Projects */}
                  <div className="pt-1 space-y-1.5">
                    <button
                      type="button"
                      disabled={savingDefaults}
                      onClick={async () => {
                        setSavingDefaults(true);
                        try {
                          await saveBrandDefaultsFromSettings(settings);
                          setHasCustomDefaults(true);
                          onToast(
                            'Đã lưu thông tin thương hiệu & logo làm mặc định cho mọi dự án mới',
                            'success',
                          );
                        } catch (err) {
                          onToast(`Không thể lưu mặc định: ${(err as Error).message}`, 'error');
                        } finally {
                          setSavingDefaults(false);
                        }
                      }}
                      className="w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 font-medium transition disabled:opacity-50"
                    >
                      <BookmarkCheck className="w-3.5 h-3.5" />
                      <span>
                        {savingDefaults
                          ? 'Đang lưu mặc định...'
                          : 'Lưu làm mặc định cho dự án mới'}
                      </span>
                    </button>
                    {hasCustomDefaults && (
                      <div className="flex items-center justify-between text-[10px] text-zinc-400 px-0.5">
                        <span className="text-emerald-400">✓ Đã lưu mẫu thương hiệu mặc định</span>
                        <button
                          type="button"
                          onClick={() => {
                            clearBrandDefaults();
                            setHasCustomDefaults(false);
                            onToast('Đã xóa mẫu mặc định tùy chỉnh', 'info');
                          }}
                          className="text-zinc-400 hover:text-red-400 underline"
                        >
                          Đặt lại gốc
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </section>

            {/* Label Language Mode */}
            <section className="space-y-2 pt-3 border-t border-zinc-800">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Chế độ Nhãn hiển thị (Label Mode)
              </h3>
              <div className="grid grid-cols-3 gap-1.5">
                {(
                  [
                    { id: 'vi', label: 'Tiếng Việt' },
                    { id: 'en', label: 'English' },
                    { id: 'bilingual', label: 'Song ngữ' },
                  ] as Array<{ id: LabelLanguageMode; label: string }>
                ).map((mode) => (
                  <button
                    key={mode.id}
                    type="button"
                    onClick={() => updateSettings({ labelLanguage: mode.id })}
                    className={`py-1.5 px-2 rounded-lg border font-medium transition ${
                      settings.labelLanguage === mode.id
                        ? 'bg-amber-300/20 border-amber-300/60 text-amber-200'
                        : 'bg-zinc-950 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                    }`}
                  >
                    {mode.label}
                  </button>
                ))}
              </div>
            </section>

            {/* Theme Presets */}
            <section className="space-y-2 pt-3 border-t border-zinc-800">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Bộ giao diện màu (Theme Preset)
              </h3>
              <div className="space-y-1.5">
                {(Object.keys(THEMES) as ThemeId[]).map((tid) => {
                  const t = THEMES[tid];
                  const active = settings.theme === tid;
                  return (
                    <button
                      key={tid}
                      type="button"
                      onClick={() => updateSettings({ theme: tid })}
                      className={`w-full flex items-center justify-between p-2.5 rounded-xl border text-left transition ${
                        active
                          ? 'bg-zinc-800 border-amber-300/70'
                          : 'bg-zinc-950/70 border-zinc-800 hover:border-zinc-700'
                      }`}
                    >
                      <div>
                        <div className="font-semibold text-zinc-100">{t.name}</div>
                        <div className="text-[10px] text-zinc-400">{t.description}</div>
                      </div>
                      <div className="flex items-center gap-1">
                        {t.swatches.map((hex, i) => (
                          <span
                            key={i}
                            className="w-4 h-4 rounded-full border border-white/20"
                            style={{ backgroundColor: hex }}
                          />
                        ))}
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Font Pairings */}
            <section className="space-y-2 pt-3 border-t border-zinc-800">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Cặp Font tiếng Việt (Offline)
              </h3>
              <div className="space-y-1.5">
                {(Object.keys(FONT_PAIRINGS) as FontPairingId[]).map((fid) => {
                  const fp = FONT_PAIRINGS[fid];
                  const active = settings.fontPairing === fid;
                  return (
                    <button
                      key={fid}
                      type="button"
                      onClick={() => updateSettings({ fontPairing: fid })}
                      className={`w-full p-2 rounded-lg border text-left transition ${
                        active
                          ? 'bg-zinc-800 border-amber-300/70 text-amber-200'
                          : 'bg-zinc-950/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                      }`}
                    >
                      <div className="font-semibold">{fp.name}</div>
                      <div className="text-[10px] text-zinc-400">{fp.description}</div>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Multi-Floor Plans (Images & PDF with Auto-Update) */}
            <section
              className="space-y-2.5 pt-3 border-t border-zinc-800"
              onDragOver={(e) => e.preventDefault()}
              onDrop={handleFloorPlanDrop}
            >
              <div className="flex items-center justify-between">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                  Mặt bằng 2D ({settings.floorPlans.length})
                </h3>
                <button
                  type="button"
                  disabled={isImportingFloorPlan}
                  onClick={() => floorPlanInputRef.current?.click()}
                  className="flex items-center gap-1 px-2 py-1 rounded-md bg-amber-300/15 hover:bg-amber-300/25 text-amber-200 border border-amber-300/40 disabled:opacity-50"
                >
                  {isImportingFloorPlan ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <Plus className="w-3 h-3" />
                  )}
                  <span>Thêm ảnh / PDF</span>
                </button>
                <input
                  ref={floorPlanInputRef}
                  type="file"
                  accept="image/*,.pdf,application/pdf"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files?.length) {
                      void handleUploadFloorPlans(e.target.files);
                    }
                    e.target.value = '';
                  }}
                />
                <input
                  ref={replaceFloorPlanInputRef}
                  type="file"
                  accept="image/*,.pdf,application/pdf"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f && replacingFloorPlanId) {
                      void handleReplaceFloorPlan(replacingFloorPlanId, f);
                    }
                    e.target.value = '';
                  }}
                />
              </div>

              {floorPlanProgress && (
                <div className="text-[11px] text-amber-300 flex items-center gap-1.5 bg-amber-300/10 border border-amber-300/30 rounded-lg px-2.5 py-1.5">
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                  <span className="truncate">{floorPlanProgress}</span>
                </div>
              )}

              <p className="text-[10px] text-zinc-500 leading-relaxed">
                Kéo thả nhiều ảnh hoặc file PDF bản vẽ vào đây để tự tách tầng, cập nhật mặt bằng trùng tên và tự gắn vào phân khu.
              </p>

              <label className="flex items-center justify-between py-1 text-zinc-300 cursor-pointer">
                <span>Hiển thị khung Vị trí mặt bằng</span>
                <input
                  type="checkbox"
                  checked={settings.showFloorPlanBox}
                  onChange={(e) => updateSettings({ showFloorPlanBox: e.target.checked })}
                  className="accent-amber-300 w-4 h-4"
                />
              </label>

              <label className="flex items-center justify-between py-1 text-zinc-300 cursor-pointer">
                <span>Hiển thị số trang (01 / 19)</span>
                <input
                  type="checkbox"
                  checked={settings.showPageNumbers}
                  onChange={(e) => updateSettings({ showPageNumbers: e.target.checked })}
                  className="accent-amber-300 w-4 h-4"
                />
              </label>

              {settings.floorPlans.length > 0 && (
                <div className="space-y-1.5">
                  {settings.floorPlans.map((fp) => (
                    <div
                      key={fp.id}
                      className="flex items-center gap-1.5 bg-zinc-950 border border-zinc-800 rounded-lg px-2 py-1.5"
                    >
                      <MapPin className="w-3.5 h-3.5 text-amber-300 shrink-0" />
                      <input
                        type="text"
                        value={fp.name}
                        onChange={(e) => renameFloorPlan(fp.id, e.target.value)}
                        className="flex-1 bg-transparent text-zinc-100 focus:outline-none min-w-0"
                      />
                      <button
                        type="button"
                        disabled={isImportingFloorPlan}
                        onClick={() => {
                          setReplacingFloorPlanId(fp.id);
                          replaceFloorPlanInputRef.current?.click();
                        }}
                        className="text-zinc-400 hover:text-amber-300 p-1"
                        title="Thay ảnh/PDF mới để tự cập nhật các trang đang dùng mặt bằng này"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => removeFloorPlan(fp.id)}
                        className="text-zinc-500 hover:text-red-400 p-1"
                        title="Xóa mặt bằng này"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* AI Material Extraction & Quick Batch Actions */}
            <section className="space-y-2.5 pt-3 border-t border-zinc-800">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                <span>Auto trích vật liệu (AI & Bảng màu)</span>
              </h3>

              <div className="space-y-1">
                <span className="text-zinc-400">Gemini API Key (lưu cục bộ trên máy)</span>
                <div className="flex items-center gap-1">
                  <input
                    type={showGeminiKey ? 'text' : 'password'}
                    value={geminiKey}
                    onChange={(e) => {
                      setGeminiKey(e.target.value);
                      setStoredGeminiApiKey(e.target.value);
                    }}
                    placeholder="AIzaSy..."
                    className="flex-1 min-w-0 rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowGeminiKey((v) => !v)}
                    className="p-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 border border-zinc-700"
                    title={showGeminiKey ? 'Ẩn API key' : 'Hiện API key'}
                  >
                    {showGeminiKey ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>

              <button
                type="button"
                disabled={isExtractingAll}
                onClick={handleAutoExtractAllPages}
                className="w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 font-medium transition disabled:opacity-50"
              >
                {isExtractingAll ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>{extractAllProgress || 'Đang trích vật liệu...'}</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>Auto trích vật liệu tất cả trang</span>
                  </>
                )}
              </button>

              <button
                type="button"
                onClick={() => {
                  applyFitModeToAllPages('contain');
                  onToast('Đã áp dụng Fit (Nguyên ảnh) cho toàn bộ trang', 'success');
                }}
                className="w-full flex items-center justify-center gap-1.5 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200 transition"
              >
                <Maximize className="w-3.5 h-3.5 text-amber-300" />
                <span>Áp dụng Fit nguyên ảnh cho tất cả trang</span>
              </button>
            </section>
          </>
        )}

        {/* TAB 2: PAGE LAYOUT */}
        {activeTab === 'layout' && (
          <>
            <section className="space-y-2.5">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Mẫu bố cục trang hiện tại
              </h3>
              <div className="grid grid-cols-1 gap-2">
                {layoutOptions.map((opt) => {
                  const active = page.layoutId === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => changePageLayout(page.id, opt.id)}
                      className={`p-2.5 rounded-xl border text-left transition ${
                        active
                          ? 'bg-amber-300/15 border-amber-300/70 text-amber-100'
                          : 'bg-zinc-950/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                      }`}
                    >
                      <div className="font-semibold">{opt.name}</div>
                      <div className="text-[10px] text-zinc-400">{opt.desc}</div>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Padding & Split options for Content pages */}
            {page.type === 'content' && (
              <section className="space-y-3 pt-3 border-t border-zinc-800">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                  Lề khung & Tỷ lệ chia
                </h3>
                <div className="grid grid-cols-2 gap-2">
                  {(
                    [
                      { id: 'bleed', label: 'Tràn viền (0px)' },
                      { id: 'framed', label: 'Khung trắng (32px)' },
                    ] as const
                  ).map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => updatePage(page.id, { paddingMode: p.id })}
                      className={`py-1.5 px-2 rounded-lg border font-medium transition ${
                        page.paddingMode === p.id
                          ? 'bg-amber-300/20 border-amber-300/60 text-amber-200'
                          : 'bg-zinc-950 border-zinc-800 text-zinc-300'
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>

                {page.layoutId === 'content-3' && (
                  <div className="space-y-2 pt-1">
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={() => updatePage(page.id, { splitOrientation: 'horizontal' })}
                        className={`py-1.5 rounded-lg border ${
                          (page.splitOrientation ?? 'horizontal') === 'horizontal'
                            ? 'bg-zinc-800 border-amber-300/60 text-amber-200'
                            : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                        }`}
                      >
                        Chia ngang (Trái / Phải)
                      </button>
                      <button
                        type="button"
                        onClick={() => updatePage(page.id, { splitOrientation: 'vertical' })}
                        className={`py-1.5 rounded-lg border ${
                          page.splitOrientation === 'vertical'
                            ? 'bg-zinc-800 border-amber-300/60 text-amber-200'
                            : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                        }`}
                      >
                        Chia dọc (Trên / Dưới)
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={() => updatePage(page.id, { splitRatio: '50-50' })}
                        className={`py-1.5 rounded-lg border ${
                          (page.splitRatio ?? '50-50') === '50-50'
                            ? 'bg-zinc-800 border-amber-300/60 text-amber-200'
                            : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                        }`}
                      >
                        Tỷ lệ 50 / 50
                      </button>
                      <button
                        type="button"
                        onClick={() => updatePage(page.id, { splitRatio: '65-35' })}
                        className={`py-1.5 rounded-lg border ${
                          page.splitRatio === '65-35'
                            ? 'bg-zinc-800 border-amber-300/60 text-amber-200'
                            : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                        }`}
                      >
                        Tỷ lệ 65 / 35
                      </button>
                    </div>
                  </div>
                )}
              </section>
            )}

            {/* Page-specific texts & inheritance */}
            <section className="space-y-3 pt-3 border-t border-zinc-800">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Nội dung riêng của trang
              </h3>

              {page.type === 'cover' && (
                <label className="block space-y-1">
                  <span className="text-zinc-400">Dòng phụ trang bìa</span>
                  <input
                    type="text"
                    value={page.subTitle || ''}
                    onChange={(e) => updatePage(page.id, { subTitle: e.target.value })}
                    className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                  />
                </label>
              )}

              {page.type === 'divider' && (
                <>
                  <label className="block space-y-1">
                    <span className="text-zinc-400">Tên không gian / Phân khu</span>
                    <input
                      type="text"
                      value={page.roomName}
                      onChange={(e) => updatePage(page.id, { roomName: e.target.value })}
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="text-zinc-400">Mô tả ngắn (tùy chọn)</span>
                    <input
                      type="text"
                      value={page.subTitle || ''}
                      onChange={(e) => updatePage(page.id, { subTitle: e.target.value })}
                      placeholder="VD: TẦNG 1 • KHÔNG GIAN CHUNG"
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                    />
                  </label>
                  {settings.floorPlans.length > 0 && (
                    <label className="block space-y-1">
                      <span className="text-zinc-400">Mặt bằng mặc định của phân khu</span>
                      <select
                        value={page.floorPlanId || ''}
                        onChange={(e) =>
                          updatePage(page.id, { floorPlanId: e.target.value || undefined })
                        }
                        className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                      >
                        <option value="">Mặc định theo dự án ({settings.floorPlans[0]?.name})</option>
                        {settings.floorPlans.map((fp) => (
                          <option key={fp.id} value={fp.id}>
                            {fp.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </>
              )}

              {page.type === 'content' && (
                <>
                  <div className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-zinc-400">Tên không gian</span>
                      {page.roomNameOverridden && (
                        <button
                          type="button"
                          onClick={() =>
                            updatePage(page.id, {
                              roomNameOverridden: false,
                              roomName: resolvedCtx.inheritedRoomName,
                            })
                          }
                          className="text-[10px] text-amber-300 hover:underline"
                        >
                          Theo phân khu
                        </button>
                      )}
                    </div>
                    <input
                      type="text"
                      value={resolvedCtx.roomName}
                      onChange={(e) =>
                        updatePage(page.id, {
                          roomName: e.target.value,
                          roomNameOverridden: true,
                        })
                      }
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                    />
                  </div>

                  {settings.floorPlans.length > 0 && (
                    <div className="space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-zinc-400">Mặt bằng định vị trang này</span>
                        {page.floorPlanOverridden && (
                          <button
                            type="button"
                            onClick={() =>
                              updatePage(page.id, {
                                floorPlanOverridden: false,
                                floorPlanId: undefined,
                              })
                            }
                            className="text-[10px] text-amber-300 hover:underline"
                          >
                            Theo phân khu
                          </button>
                        )}
                      </div>
                      <select
                        value={page.floorPlanOverridden ? page.floorPlanId || '' : '__inherit__'}
                        onChange={(e) => {
                          if (e.target.value === '__inherit__') {
                            updatePage(page.id, {
                              floorPlanOverridden: false,
                              floorPlanId: undefined,
                            });
                          } else {
                            updatePage(page.id, {
                              floorPlanOverridden: true,
                              floorPlanId: e.target.value || undefined,
                            });
                          }
                        }}
                        className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                      >
                        <option value="__inherit__">
                          Kế thừa ({resolvedCtx.inheritedFloorPlan?.name || 'Không'})
                        </option>
                        <option value="">Ẩn mặt bằng riêng trang này</option>
                        {settings.floorPlans.map((fp) => (
                          <option key={fp.id} value={fp.id}>
                            {fp.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  <div className="space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-zinc-400">Ghi chú vật liệu</span>
                      <button
                        type="button"
                        disabled={isExtractingPage}
                        onClick={handleAutoExtractCurrentPage}
                        className="flex items-center gap-1 px-2 py-1 rounded-md bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 text-[11px] font-medium disabled:opacity-50"
                        title="Tự trích bảng màu offline + phân tích tên vật liệu bằng Gemini AI"
                      >
                        {isExtractingPage ? (
                          <Loader2 className="w-3 h-3 animate-spin" />
                        ) : (
                          <Sparkles className="w-3 h-3" />
                        )}
                        <span>{isExtractingPage ? 'Đang trích...' : 'Auto trích'}</span>
                      </button>
                    </div>
                    <textarea
                      rows={3}
                      value={page.materialNotes || ''}
                      onChange={(e) => updatePage(page.id, { materialNotes: e.target.value })}
                      placeholder="VD: Gỗ óc chó tự nhiên, đá Vicostone..."
                      className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none resize-none"
                    />

                    {/* Offline Extracted Material Color Swatches */}
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] text-zinc-400">
                        <span className="flex items-center gap-1">
                          <Palette className="w-3 h-3 text-amber-300" />
                          <span>Bảng màu vật liệu ({page.materialSwatches?.length ?? 0})</span>
                        </span>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={async () => {
                              const sw = await autoExtractSwatchesForPage(page.id);
                              if (sw.length > 0) {
                                onToast(`Đã trích ${sw.length} tông màu từ ảnh`, 'success');
                              } else {
                                onToast('Trang chưa có ảnh để trích màu', 'info');
                              }
                            }}
                            className="text-amber-300 hover:underline"
                          >
                            Trích màu
                          </button>
                          {page.materialSwatches && page.materialSwatches.length > 0 && (
                            <button
                              type="button"
                              onClick={() => updatePage(page.id, { materialSwatches: [] })}
                              className="text-zinc-500 hover:text-red-400"
                            >
                              Ẩn
                            </button>
                          )}
                        </div>
                      </div>
                      {page.materialSwatches && page.materialSwatches.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {page.materialSwatches.map((sw, idx) => (
                            <span
                              key={`${sw.hex}-${idx}`}
                              className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-zinc-950 border border-zinc-800 text-[10px] text-zinc-300"
                              title={sw.hex}
                            >
                              <span
                                className="w-2.5 h-2.5 rounded-full border border-white/25 shrink-0"
                                style={{ backgroundColor: sw.hex }}
                              />
                              <span>{sw.label}</span>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </>
              )}
            </section>
          </>
        )}

        {/* TAB 3: MEDIA & CAMERA PIN */}
        {activeTab === 'media' && (
          <>
            {/* Image Slot Controls */}
            {slotCount === 0 ? (
              <section className="space-y-3">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                  Chỉnh sửa Khung Ảnh
                </h3>
                <div className="p-4 rounded-xl border border-dashed border-zinc-700 bg-zinc-950/60 text-zinc-400 text-center space-y-2.5">
                  <p className="leading-relaxed">
                    Mẫu bố cục hiện tại chỉ hiển thị chữ và không có khung ảnh.
                  </p>
                  <button
                    type="button"
                    onClick={() => setActiveTab('layout')}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 font-medium transition"
                  >
                    <span>Đổi sang bố cục có ảnh →</span>
                  </button>
                </div>
              </section>
            ) : (
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                  Chỉnh sửa Khung Ảnh
                </h3>
                {slotCount > 1 && (
                  <div className="flex items-center gap-1">
                    {Array.from({ length: slotCount }).map((_, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => selectSlot(idx)}
                        className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                          safeSlotIdx === idx
                            ? 'bg-amber-300 text-zinc-950'
                            : 'bg-zinc-800 text-zinc-300 hover:bg-zinc-700'
                        }`}
                      >
                        Khung {idx + 1}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => slotImageInputRef.current?.click()}
                  className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded-lg bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 font-medium transition"
                >
                  <Upload className="w-3.5 h-3.5" />
                  <span>Chọn ảnh từ máy</span>
                </button>
                {currentSlot?.imageId && (
                  <button
                    type="button"
                    onClick={() => assignImageToSlot(page.id, safeSlotIdx, undefined)}
                    className="p-2 rounded-lg bg-zinc-800 hover:bg-red-500/20 text-zinc-400 hover:text-red-400 border border-zinc-700"
                    title={page.type === 'divider' ? 'Đặt lại lấy ảnh tự động' : 'Xóa ảnh khỏi khung'}
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                )}
                <input
                  ref={slotImageInputRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadSlotImage(f);
                    e.target.value = '';
                  }}
                />
              </div>

              {/* Fill vs Fit Toggle */}
              <div className="space-y-1.5">
                <span className="text-zinc-400">Chế độ hiển thị tỷ lệ ảnh</span>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => updateSlot(page.id, safeSlotIdx, { fitMode: 'contain', zoom: 1, offsetX: 0, offsetY: 0 })}
                    className={`py-1.5 rounded-lg border font-medium ${
                      (currentSlot?.fitMode ?? 'contain') === 'contain'
                        ? 'bg-zinc-800 border-amber-300/60 text-amber-200'
                        : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                    }`}
                  >
                    Fit (Nguyên ảnh)
                  </button>
                  <button
                    type="button"
                    onClick={() => updateSlot(page.id, safeSlotIdx, { fitMode: 'cover' })}
                    className={`py-1.5 rounded-lg border font-medium ${
                      (currentSlot?.fitMode ?? 'contain') === 'cover'
                        ? 'bg-zinc-800 border-amber-300/60 text-amber-200'
                        : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                    }`}
                  >
                    Fill (Lấp đầy)
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    applyFitModeToAllPages('contain');
                    onToast('Đã áp dụng Fit (Nguyên ảnh) cho toàn bộ trang', 'success');
                  }}
                  className="w-full text-[11px] text-zinc-400 hover:text-amber-300 text-left py-0.5 transition"
                >
                  ↺ Áp dụng Fit (Nguyên ảnh) cho tất cả trang
                </button>
              </div>

              {/* Zoom Slider */}
              {(currentSlot?.fitMode ?? 'contain') === 'cover' && (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-zinc-400">
                    <span>Phóng to ảnh (Zoom)</span>
                    <span className="font-mono text-zinc-200">
                      {Math.round((currentSlot?.zoom ?? 1) * 100)}%
                    </span>
                  </div>
                  <input
                    type="range"
                    min={1}
                    max={2}
                    step={0.05}
                    value={currentSlot?.zoom ?? 1}
                    onChange={(e) =>
                      updateSlot(page.id, safeSlotIdx, { zoom: Number(e.target.value) })
                    }
                    className="w-full accent-amber-300"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      updateSlot(page.id, safeSlotIdx, { zoom: 1, offsetX: 0, offsetY: 0 })
                    }
                    className="flex items-center gap-1 text-[11px] text-zinc-400 hover:text-amber-200"
                  >
                    <RotateCcw className="w-3 h-3" />
                    <span>Đặt lại tâm ảnh & Zoom</span>
                  </button>
                </div>
              )}

              {/* Slot Caption (Content pages only) */}
              {page.type === 'content' && (
                <label className="block space-y-1">
                  <span className="text-zinc-400">Chú thích góc chụp (tùy chọn)</span>
                  <input
                    type="text"
                    value={currentSlot?.caption || ''}
                    onChange={(e) =>
                      updateSlot(page.id, safeSlotIdx, { caption: e.target.value })
                    }
                    placeholder="VD: Góc nhìn từ sảnh vào phòng khách"
                    className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1.5 text-zinc-100 focus:border-amber-300/70 focus:outline-none"
                  />
                </label>
              )}
            </section>
            )}

            {/* Interactive Mini Floor Plan Camera Pin Editor */}
            {page.type === 'content' && (
              <section className="space-y-3 pt-4 border-t border-zinc-800">
                <div className="flex items-center justify-between">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                    <Compass className="w-3.5 h-3.5 text-amber-300" />
                    <span>Ghim Camera trên Mặt bằng</span>
                  </h3>
                  <label className="flex items-center gap-1.5 text-zinc-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={page.cameraPin?.visible ?? false}
                      onChange={(e) =>
                        updateCameraPin(page.id, { visible: e.target.checked })
                      }
                      className="accent-amber-300"
                    />
                    <span>Hiện</span>
                  </label>
                </div>

                {activeFloorPlanUrl ? (
                  <>
                    <div
                      onClick={handleMiniMapClick}
                      className="relative w-full aspect-[4/3] rounded-xl overflow-hidden border border-zinc-700 bg-white cursor-crosshair select-none"
                      title="Nhấp vào bản vẽ để đặt điểm camera"
                    >
                      <img
                        src={activeFloorPlanUrl}
                        alt="Mini floor plan"
                        draggable={false}
                        className="w-full h-full object-contain"
                      />
                      {page.cameraPin?.visible && (
                        <div
                          style={{
                            position: 'absolute',
                            left: `${page.cameraPin.x}%`,
                            top: `${page.cameraPin.y}%`,
                            width: 0,
                            height: 0,
                            pointerEvents: 'none',
                          }}
                        >
                          <svg
                            width="84"
                            height="84"
                            viewBox="-42 -42 84 84"
                            style={{ position: 'absolute', left: -42, top: -42, overflow: 'visible' }}
                          >
                            <g transform={`rotate(${page.cameraPin.angle})`}>
                              <path
                                d="M 0 0 L -18 -36 A 40 40 0 0 1 18 -36 Z"
                                fill="rgba(239,68,68,0.32)"
                                stroke="rgba(239,68,68,0.8)"
                                strokeWidth="1.5"
                              />
                            </g>
                            <circle cx="0" cy="0" r="6" fill="#FFFFFF" stroke="#EF4444" strokeWidth="2" />
                            <circle cx="0" cy="0" r="3.5" fill="#EF4444" />
                          </svg>
                        </div>
                      )}
                    </div>

                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-zinc-400">
                        <span>Hướng nhìn (View Cone)</span>
                        <span className="font-mono text-zinc-200">
                          {Math.round(page.cameraPin?.angle ?? 0)}°
                        </span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={360}
                        step={5}
                        value={page.cameraPin?.angle ?? 0}
                        onChange={(e) =>
                          updateCameraPin(page.id, {
                            angle: Number(e.target.value),
                            visible: true,
                          })
                        }
                        className="w-full accent-red-500"
                      />
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        const ok = copyPinFromPreviousPage(page.id);
                        onToast(
                          ok
                            ? 'Đã sao chép vị trí ghim từ trang trước'
                            : 'Trang trước chưa có vị trí ghim camera',
                          ok ? 'success' : 'info',
                        );
                      }}
                      className="w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 border border-zinc-700 text-zinc-200 transition"
                    >
                      <Copy className="w-3.5 h-3.5 text-amber-300" />
                      <span>Sao chép vị trí ghim từ trang trước</span>
                    </button>
                  </>
                ) : (
                  <div
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={handleFloorPlanDrop}
                    className="p-3 rounded-xl border border-dashed border-zinc-700 text-zinc-400 text-center space-y-2"
                  >
                    <p>Chưa có ảnh mặt bằng cho trang này.</p>
                    <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-300/15 hover:bg-amber-300/25 border border-amber-300/40 text-amber-200 font-medium cursor-pointer transition">
                      <Upload className="w-3.5 h-3.5" />
                      <span>Thêm ảnh / PDF mặt bằng</span>
                      <input
                        type="file"
                        accept="image/*,.pdf,application/pdf"
                        multiple
                        className="hidden"
                        onChange={(e) => {
                          if (e.target.files?.length) {
                            void handleUploadFloorPlans(e.target.files);
                          }
                          e.target.value = '';
                        }}
                      />
                    </label>
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
