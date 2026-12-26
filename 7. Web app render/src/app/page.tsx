"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ClipboardPaste, Eye, GitBranch, Grid2X2, PenTool, Upload } from "lucide-react";
import { ApiKeyModal } from "@/components/ApiKeyModal";
import { BeforeAfterSlider } from "@/components/BeforeAfterSlider";
import { HistoryDrawer } from "@/components/HistoryDrawer";
import { InspectorPanel } from "@/components/InspectorPanel";
import { MaterialVaultModal } from "@/components/MaterialVaultModal";
import { QuickGuideModal } from "@/components/QuickGuideModal";
import { ResultGrid } from "@/components/ResultGrid";
import { StudioCanvas, type StudioCanvasHandle } from "@/components/StudioCanvas";
import { ToolSidebar } from "@/components/ToolSidebar";
import { TopBar } from "@/components/TopBar";
import { WorkflowGuideBar } from "@/components/WorkflowGuideBar";
import { triggerDataUrlDownload } from "@/lib/imageExport";
import { fileToDataUrl, optimizeImageDataUrl } from "@/lib/imageOptimizer";
import {
  DEFAULT_IMAGE_MODEL,
  INPUT_SOURCE_OPTIONS,
  ROOM_TYPES,
  STYLE_PRESETS,
} from "@/lib/presets";
import { buildInteriorPrompt } from "@/lib/promptBuilder";
import { requestImageAnalysis, requestInteriorRender } from "@/lib/renderService";
import {
  addHistoryItem,
  DEFAULT_USER_SETTINGS,
  deleteHistoryItem,
  deleteMaterialSwatch,
  deleteProjectAndHistory,
  exportMaterialsBackup,
  exportProjectBackup,
  importBackupPayload,
  listHistoryByProject,
  listMaterialSwatches,
  listProjects,
  loadUserSettings,
  saveUserSettings,
  upsertMaterialSwatch,
  upsertProject,
} from "@/lib/storage";
import type {
  AspectRatioOption,
  CanvasAnnotation,
  ExecutionMode,
  GeometryLock,
  InputSourceType,
  LensOption,
  LightPin,
  MaterialSwatch,
  ProjectBackupPayload,
  ProjectRecord,
  ReferenceImageItem,
  RenderHistoryItem,
  Resolution,
  ThinkingLevel,
  ToolMode,
  UserSettings,
} from "@/lib/types";

type StageViewMode = "canvas" | "compare" | "grid";

export default function HomePage() {
  const canvasRef = useRef<StudioCanvasHandle>(null);
  const sourceFileInputRef = useRef<HTMLInputElement>(null);
  const proResultInputRef = useRef<HTMLInputElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  // User settings & modals
  const [settings, setSettings] = useState<UserSettings>(DEFAULT_USER_SETTINGS);
  const [apiKeyModalOpen, setApiKeyModalOpen] = useState(false);
  const [materialVaultOpen, setMaterialVaultOpen] = useState(false);
  const [historyDrawerOpen, setHistoryDrawerOpen] = useState(false);
  const [quickGuideOpen, setQuickGuideOpen] = useState(false);

  // Projects, History & Materials (IndexedDB)
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string>("");
  const [history, setHistory] = useState<RenderHistoryItem[]>([]);
  const [materials, setMaterials] = useState<MaterialSwatch[]>([]);

  // Active workspace & Version Chain state
  const [activeTool, setActiveTool] = useState<ToolMode>("render_ai");
  const [stageView, setStageView] = useState<StageViewMode>("canvas");
  const [sourceImageDataUrl, setSourceImageDataUrl] = useState<string | null>(null);
  const [rootImageDataUrl, setRootImageDataUrl] = useState<string | null>(null);
  const [activeParentId, setActiveParentId] = useState<string | undefined>(undefined);
  const [currentVersionNumber, setCurrentVersionNumber] = useState<number>(1);
  const [activeHistoryId, setActiveHistoryId] = useState<string | null>(null);
  const [resultImages, setResultImages] = useState<string[]>([]);
  const [selectedResultIdx, setSelectedResultIdx] = useState<number>(0);

  // Canvas overlays
  const [annotations, setAnnotations] = useState<CanvasAnnotation[]>([]);
  const [lightPins, setLightPins] = useState<LightPin[]>([]);
  const [hasBrushMask, setHasBrushMask] = useState(false);

  // Inspector controls
  const [inputSourceType, setInputSourceType] = useState<InputSourceType>("3dsmax_clay");
  const [stylePresetId, setStylePresetId] = useState<string>(STYLE_PRESETS[0].id);
  const [roomTypeId, setRoomTypeId] = useState<string>(ROOM_TYPES[0].id);
  const [geometryLock, setGeometryLock] = useState<GeometryLock>("strict");
  const [aspectRatio, setAspectRatio] = useState<AspectRatioOption>("original");
  const [lens, setLens] = useState<LensOption>("24mm");
  const [useArchitecturalNegativePrompt, setUseArchitecturalNegativePrompt] = useState(true);
  const [customNegativePrompt, setCustomNegativePrompt] = useState("");
  const [selectedMaterialChipIds, setSelectedMaterialChipIds] = useState<string[]>([
    "plywood_wpb",
    "pvd_champagne",
    "cove_led",
  ]);
  const [selectedLightingChipIds, setSelectedLightingChipIds] = useState<string[]>([
    "architectural_led",
  ]);
  const [customUserPrompt, setCustomUserPrompt] = useState("");
  const [sunHour, setSunHour] = useState(16);
  const [weatherTone, setWeatherTone] = useState<
    "clear_sunny" | "soft_overcast" | "golden_sunset" | "warm_night"
  >("golden_sunset");
  const [floorplanOutputMode, setFloorplanOutputMode] = useState<"colored_2d" | "cutaway_3d">(
    "colored_2d"
  );
  const [referenceImages, setReferenceImages] = useState<ReferenceImageItem[]>([]);
  const [promptOverride, setPromptOverride] = useState<string | null>(null);

  // Auto API controls
  const [resolution, setResolution] = useState<Resolution>("1K");
  const [thinkingLevel, setThinkingLevel] = useState<ThinkingLevel>("medium");
  const [count, setCount] = useState<number>(1);
  const [isRendering, setIsRendering] = useState(false);
  const [analyzingRefId, setAnalyzingRefId] = useState<string | null>(null);
  const [suggestingPrompt, setSuggestingPrompt] = useState(false);
  const [fallbackBannerError, setFallbackBannerError] = useState<string | null>(null);

  // Toast notification
  const [toast, setToast] = useState<string | null>(null);
  const notify = useCallback((msg: string) => {
    setToast(msg);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(timer);
  }, [toast]);

  // Initial load from localStorage + IndexedDB
  useEffect(() => {
    setSettings(loadUserSettings());

    (async () => {
      try {
        let loadedProjects = await listProjects();
        if (loadedProjects.length === 0) {
          const defaultProject: ProjectRecord = {
            id: `proj_${Date.now()}`,
            name: "Công trình Mẫu — Luxury Hiện đại",
            createdAt: Date.now(),
            updatedAt: Date.now(),
          };
          await upsertProject(defaultProject);
          loadedProjects = [defaultProject];
        }
        setProjects(loadedProjects);
        setActiveProjectId(loadedProjects[0].id);

        const [projHistory, loadedMaterials] = await Promise.all([
          listHistoryByProject(loadedProjects[0].id),
          listMaterialSwatches(),
        ]);
        setHistory(projHistory);
        setMaterials(loadedMaterials);
      } catch {
        // Fallback when IndexedDB is unavailable
      }
    })();
  }, []);

  // Reload history when switching project
  const handleSelectProject = async (id: string) => {
    setActiveProjectId(id);
    const items = await listHistoryByProject(id);
    setHistory(items);
  };

  const activeProject = useMemo(
    () => projects.find((p) => p.id === activeProjectId),
    [projects, activeProjectId]
  );

  const activeRoomLabel = useMemo(
    () => ROOM_TYPES.find((r) => r.id === roomTypeId)?.label || "Nội thất",
    [roomTypeId]
  );

  const activeModelId = useMemo(() => {
    if (settings.modelId === "custom" && settings.customModelId.trim()) {
      return settings.customModelId.trim();
    }
    return settings.modelId || DEFAULT_IMAGE_MODEL;
  }, [settings]);

  // Auto-build architectural prompt whenever inputs change
  const builtPrompt = useMemo(
    () =>
      buildInteriorPrompt({
        toolMode: activeTool,
        inputSourceType,
        stylePresetId,
        roomTypeId,
        geometryLock,
        aspectRatio,
        lens,
        useArchitecturalNegativePrompt,
        customNegativePrompt,
        selectedMaterialChipIds,
        selectedLightingChipIds,
        customUserPrompt,
        sunHour,
        weatherTone,
        floorplanOutputMode,
        annotations,
        lightPins,
        hasBrushMask,
        referenceImages,
      }),
    [
      activeTool,
      inputSourceType,
      stylePresetId,
      roomTypeId,
      geometryLock,
      aspectRatio,
      lens,
      useArchitecturalNegativePrompt,
      customNegativePrompt,
      selectedMaterialChipIds,
      selectedLightingChipIds,
      customUserPrompt,
      sunHour,
      weatherTone,
      floorplanOutputMode,
      annotations,
      lightPins,
      hasBrushMask,
      referenceImages,
    ]
  );

  // Reset manual override whenever auto-built prompt changes
  useEffect(() => {
    setPromptOverride(null);
  }, [builtPrompt.englishPrompt]);

  const effectivePromptText = promptOverride ?? builtPrompt.englishPrompt;

  // Source image upload helper (optimizes for storage/API while keeping sharp preview)
  const loadNewSourceImage = useCallback(
    async (fileOrBlob: File | Blob) => {
      const raw = await fileToDataUrl(fileOrBlob);
      const optimized = await optimizeImageDataUrl(raw, {
        maxDimension: 1600,
        quality: 0.88,
      });
      setSourceImageDataUrl(optimized);
      setRootImageDataUrl(optimized);
      setActiveParentId(undefined);
      setCurrentVersionNumber(1);
      setResultImages([]);
      setAnnotations([]);
      setLightPins([]);
      setStageView("canvas");
      notify("Đã nạp ảnh đầu vào lên Canvas (v0).");
    },
    [notify]
  );

  // Receive result image pasted from Gemini Pro / Google Flow (0đ Pro Bridge)
  const receiveProBridgeResult = useCallback(
    async (fileOrBlob: File | Blob) => {
      const resultUrl = await fileToDataUrl(fileOrBlob);
      const nextResults = [...resultImages, resultUrl];
      setResultImages(nextResults);
      setSelectedResultIdx(nextResults.length - 1);
      setStageView("compare");

      if (activeProjectId && sourceImageDataUrl) {
        const nextVersion = activeParentId ? currentVersionNumber : history.length + 1;
        const item: RenderHistoryItem = {
          id: `hist_${Date.now()}`,
          projectId: activeProjectId,
          parentId: activeParentId,
          versionNumber: nextVersion,
          createdAt: Date.now(),
          toolMode: activeTool,
          inputSourceType,
          executionMode: "pro_bridge",
          prompt: effectivePromptText,
          sourceImageDataUrl,
          rootImageDataUrl: rootImageDataUrl || sourceImageDataUrl,
          resultImages: nextResults,
        };
        await addHistoryItem(item);
        setActiveHistoryId(item.id);
        setHistory(await listHistoryByProject(activeProjectId));
      }
      notify("Đã nhận ảnh kết quả từ Gemini Pro / Flow — anh có thể kéo Before/After ngay!");
    },
    [
      resultImages,
      activeProjectId,
      sourceImageDataUrl,
      activeParentId,
      currentVersionNumber,
      history.length,
      activeTool,
      inputSourceType,
      effectivePromptText,
      rootImageDataUrl,
      notify,
    ]
  );

  // Global Ctrl+V clipboard paste handler
  useEffect(() => {
    const handlePaste = async (e: ClipboardEvent) => {
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement
      ) {
        return;
      }
      const items = e.clipboardData?.items;
      if (!items) return;
      for (const item of Array.from(items)) {
        if (item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (!blob) continue;
          e.preventDefault();
          if (!sourceImageDataUrl) {
            await loadNewSourceImage(blob);
          } else if (settings.executionMode === "pro_bridge") {
            await receiveProBridgeResult(blob);
          } else {
            await loadNewSourceImage(blob);
          }
          return;
        }
      }
    };
    window.addEventListener("paste", handlePaste);
    return () => window.removeEventListener("paste", handlePaste);
  }, [
    sourceImageDataUrl,
    settings.executionMode,
    loadNewSourceImage,
    receiveProBridgeResult,
  ]);

  const handleSaveSettings = (next: UserSettings) => {
    setSettings(next);
    saveUserSettings(next);
    notify("Đã lưu cài đặt API Key & Model.");
  };

  const handleChangeExecutionMode = (mode: ExecutionMode) => {
    const next = { ...settings, executionMode: mode };
    setSettings(next);
    saveUserSettings(next);
    setFallbackBannerError(null);
  };

  const handleChangeInputSourceType = (nextType: InputSourceType) => {
    setInputSourceType(nextType);
    const meta = INPUT_SOURCE_OPTIONS.find((o) => o.id === nextType);
    if (meta) setGeometryLock(meta.recommendedLock);
  };

  const handleCreateProject = async (name: string) => {
    const proj: ProjectRecord = {
      id: `proj_${Date.now()}`,
      name,
      createdAt: Date.now(),
      updatedAt: Date.now(),
    };
    await upsertProject(proj);
    const updated = await listProjects();
    setProjects(updated);
    setActiveProjectId(proj.id);
    setHistory([]);
    notify(`Đã tạo công trình mới: ${name}`);
  };

  const handleUploadReferenceFile = async (file: File) => {
    if (referenceImages.length >= 3) {
      notify("Tối đa 3 ảnh tham chiếu cùng lúc.");
      return;
    }
    const raw = await fileToDataUrl(file);
    const optimized = await optimizeImageDataUrl(raw, { maxDimension: 1200, quality: 0.84 });
    setReferenceImages((prev) => [
      ...prev,
      {
        id: `ref_${Date.now()}`,
        dataUrl: optimized,
        label: file.name.replace(/\.[^.]+$/, ""),
        isMasterAngle: activeTool === "multi_angle" && prev.length === 0,
      },
    ]);
  };

  const handleAnalyzeReference = async (refId: string) => {
    const target = referenceImages.find((r) => r.id === refId);
    if (!target) return;
    setAnalyzingRefId(refId);
    try {
      const data = await requestImageAnalysis({
        apiKey: settings.apiKey,
        imageBase64: target.dataUrl,
        mode: "extract_5_parts",
        roomType: activeRoomLabel,
      });
      if (data.error || !data.parts) {
        notify(data.error || "Không phân tích được ảnh tham chiếu.");
        return;
      }
      setReferenceImages((prev) =>
        prev.map((item) => (item.id === refId ? { ...item, analysis: data.parts } : item))
      );
      notify("Đã tách 5 thành phần kiến trúc từ ảnh tham chiếu!");
    } catch {
      notify("Lỗi kết nối khi phân tích ảnh bằng Gemini Flash.");
    } finally {
      setAnalyzingRefId(null);
    }
  };

  const handleSuggestPromptFromSource = async () => {
    if (!sourceImageDataUrl) return;
    setSuggestingPrompt(true);
    try {
      const data = await requestImageAnalysis({
        apiKey: settings.apiKey,
        imageBase64: sourceImageDataUrl,
        mode: "suggest_prompt",
        roomType: activeRoomLabel,
      });
      if (data.error || !data.prompt) {
        notify(data.error || "Không gợi ý được prompt.");
        return;
      }
      setCustomUserPrompt(data.prompt);
      notify("Gemini Flash đã gợi ý mô tả diễn họa từ ảnh của anh!");
    } catch {
      notify("Lỗi kết nối khi gọi Gemini Flash.");
    } finally {
      setSuggestingPrompt(false);
    }
  };

  // Trigger Auto API Render (parallel count=1..4 with AbortController & Auto-Fallback)
  const handleTriggerRender = async () => {
    if (!sourceImageDataUrl) return;
    setIsRendering(true);
    setFallbackBannerError(null);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const exported = (await canvasRef.current?.exportLayers()) ?? { hasMask: false };
      const optSource = await optimizeImageDataUrl(sourceImageDataUrl, {
        maxDimension: 1600,
        quality: 0.85,
      });
      const optAnnotated = exported.annotatedImageBase64
        ? await optimizeImageDataUrl(exported.annotatedImageBase64, {
            maxDimension: 1600,
            quality: 0.85,
          })
        : undefined;

      const data = await requestInteriorRender({
        apiKey: settings.apiKey,
        signal: controller.signal,
        payload: {
          toolMode: activeTool,
          inputSourceType,
          modelId: activeModelId,
          prompt: effectivePromptText,
          sourceImageBase64: optSource,
          annotatedImageBase64: optAnnotated,
          maskImageBase64: exported.maskImageBase64,
          referenceImages: referenceImages.slice(0, 3).map((r) => ({
            dataUrl: r.dataUrl,
            label: r.label,
            isMasterAngle: r.isMasterAngle,
          })),
          resolution,
          aspectRatio,
          thinkingLevel,
          count,
          geometryLock,
        },
      });

      if (!data.ok) {
        if (data.fallbackToProBridge) {
          setFallbackBannerError(
            data.error || "API chưa bật Paid Tier hoặc hết quota — chuyển 0đ Pro Bridge."
          );
        } else {
          notify(data.error || "Render AI gặp lỗi.");
        }
        return;
      }

      setResultImages(data.images);
      setSelectedResultIdx(0);
      setStageView(data.images.length > 1 ? "grid" : "compare");

      if (activeProjectId) {
        const nextVersion = activeParentId ? currentVersionNumber : history.length + 1;
        const histItem: RenderHistoryItem = {
          id: `hist_${Date.now()}`,
          projectId: activeProjectId,
          parentId: activeParentId,
          versionNumber: nextVersion,
          createdAt: Date.now(),
          toolMode: activeTool,
          inputSourceType,
          executionMode: "auto_api",
          modelId: data.model,
          prompt: effectivePromptText,
          sourceImageDataUrl,
          rootImageDataUrl: rootImageDataUrl || sourceImageDataUrl,
          resultImages: data.images,
          resolution,
          estimatedCostUsd: data.estimatedCostUsd,
        };
        await addHistoryItem(histItem);
        setActiveHistoryId(histItem.id);
        setHistory(await listHistoryByProject(activeProjectId));
      }

      if (data.warnings && data.warnings.length > 0) {
        notify(`Render xong ${data.images.length}/${count} ảnh (${data.warnings[0]})`);
      } else {
        notify(`Render hoàn tất ${data.images.length} phương án!`);
      }
    } catch (err: unknown) {
      if ((err as { name?: string })?.name === "AbortError") {
        notify("Đã hủy yêu cầu Render.");
      } else {
        notify("Lỗi mạng khi gọi /api/render.");
      }
    } finally {
      setIsRendering(false);
      abortControllerRef.current = null;
    }
  };

  // Version Chain: push a rendered result back onto Canvas as the next step
  const handleContinueEditing = (imageUrl: string, targetTool?: ToolMode) => {
    setSourceImageDataUrl(imageUrl);
    if (!rootImageDataUrl && sourceImageDataUrl) {
      setRootImageDataUrl(sourceImageDataUrl);
    }
    setActiveParentId(activeHistoryId || undefined);
    setCurrentVersionNumber((v) => v + 1);
    setAnnotations([]);
    setLightPins([]);
    setResultImages([]);
    if (targetTool) setActiveTool(targetTool);
    setStageView("canvas");
    notify(`Đã chuyển ảnh sang bước v${currentVersionNumber + 1} để tiếp tục chỉnh sửa.`);
  };

  const handleSetMasterReference = (imageUrl: string) => {
    setReferenceImages((prev) => [
      {
        id: `master_${Date.now()}`,
        dataUrl: imageUrl,
        label: "Master Reference (Đồng bộ góc)",
        isMasterAngle: true,
      },
      ...prev.filter((r) => !r.isMasterAngle).slice(0, 2),
    ]);
    setActiveTool("multi_angle");
    notify("Đã ghim làm Master Reference cho chế độ Đồng Bộ Nhiều Góc!");
  };

  const handleExportJson = (payload: ProjectBackupPayload, filename: string) => {
    const jsonStr = JSON.stringify(payload, null, 2);
    const blob = new Blob([jsonStr], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    triggerDataUrlDownload(url, filename);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handleImportJsonFile = async (file: File) => {
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as ProjectBackupPayload;
      const result = await importBackupPayload(parsed);
      if (result.importedKind === "project" && result.project) {
        setProjects(await listProjects());
        setActiveProjectId(result.project.id);
        setHistory(await listHistoryByProject(result.project.id));
        notify(`Đã nhập Công trình "${result.project.name}" (${result.count} phiên bản).`);
      } else {
        setMaterials(await listMaterialSwatches());
        notify(`Đã nhập ${result.count} mẫu vào Kho Vật Liệu Cá Nhân.`);
      }
    } catch (err: unknown) {
      notify((err as Error)?.message || "Tệp JSON sao lưu không hợp lệ.");
    }
  };

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[#0E1013] text-[#F2EBE1]">
      <TopBar
        projects={projects}
        activeProjectId={activeProjectId}
        onSelectProject={handleSelectProject}
        onCreateProject={handleCreateProject}
        executionMode={settings.executionMode}
        onChangeExecutionMode={handleChangeExecutionMode}
        hasApiKey={Boolean(settings.apiKey)}
        onOpenApiKeyModal={() => setApiKeyModalOpen(true)}
        onOpenMaterialVault={() => setMaterialVaultOpen(true)}
        onToggleHistoryDrawer={() => setHistoryDrawerOpen((v) => !v)}
        onOpenQuickGuide={() => setQuickGuideOpen(true)}
        historyCount={history.length}
        materialCount={materials.length}
      />

      {/* Hidden source image picker triggered by 1-click footer helpers */}
      <input
        ref={sourceFileInputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={async (e) => {
          const file = e.target.files?.[0];
          if (file) await loadNewSourceImage(file);
          e.target.value = "";
        }}
      />

      {/* Main 3-column Studio Workspace */}
      <div className="flex flex-1 flex-col lg:flex-row overflow-hidden">
        <ToolSidebar activeTool={activeTool} onSelectTool={setActiveTool} />

        {/* Center Stage */}
        <main className="flex flex-1 flex-col gap-2.5 overflow-hidden p-3">
          {/* Stage Top Switcher & Version Chain Breadcrumb */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1 rounded-lg border border-[#262D38] bg-[#151920] p-0.5">
              <button
                type="button"
                onClick={() => setStageView("canvas")}
                className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${
                  stageView === "canvas"
                    ? "bg-[#C5A059] text-[#0E1013]"
                    : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                }`}
              >
                <PenTool className="h-3.5 w-3.5" />
                <span>Canvas Đánh dấu</span>
              </button>
              <button
                type="button"
                disabled={resultImages.length === 0}
                onClick={() => setStageView("compare")}
                className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium disabled:opacity-40 ${
                  stageView === "compare"
                    ? "bg-[#C5A059] text-[#0E1013]"
                    : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                }`}
              >
                <Eye className="h-3.5 w-3.5" />
                <span>Before / After</span>
              </button>
              <button
                type="button"
                disabled={resultImages.length === 0}
                onClick={() => setStageView("grid")}
                className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium disabled:opacity-40 ${
                  stageView === "grid"
                    ? "bg-[#C5A059] text-[#0E1013]"
                    : "text-[#9AA3B2] hover:text-[#F2EBE1]"
                }`}
              >
                <Grid2X2 className="h-3.5 w-3.5" />
                <span>Phương án ({resultImages.length})</span>
              </button>
            </div>

            <div className="flex items-center gap-2">
              {sourceImageDataUrl && (
                <span className="inline-flex items-center gap-1 rounded-md border border-[#262D38] bg-[#151920] px-2 py-1 text-[11px] text-[#9AA3B2]">
                  <GitBranch className="h-3 w-3 text-[#C5A059]" />
                  <span>
                    Chuỗi: v0 → <strong className="text-[#F2EBE1]">v{currentVersionNumber}</strong>
                  </span>
                </span>
              )}

              {settings.executionMode === "pro_bridge" && sourceImageDataUrl && (
                <>
                  <button
                    type="button"
                    onClick={() => proResultInputRef.current?.click()}
                    className="flex items-center gap-1.5 rounded-md border border-[#C5A059]/50 bg-[#C5A059]/12 px-2.5 py-1 text-[11px] font-medium text-[#F2EBE1] hover:bg-[#C5A059]/25"
                  >
                    <Upload className="h-3.5 w-3.5 text-[#C5A059]" />
                    <span>Nhận ảnh từ Gemini Pro (hoặc Ctrl+V)</span>
                  </button>
                  <input
                    ref={proResultInputRef}
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      if (file) await receiveProBridgeResult(file);
                      e.target.value = "";
                    }}
                  />
                </>
              )}
            </div>
          </div>

          {/* Dynamic 1-line Workflow Guide Bar */}
          <WorkflowGuideBar
            toolMode={activeTool}
            executionMode={settings.executionMode}
            hasSourceImage={Boolean(sourceImageDataUrl)}
            hasCanvasMarking={hasBrushMask || annotations.length > 0 || lightPins.length > 0}
            hasLightPins={lightPins.length > 0}
            hasReferences={referenceImages.length > 0}
            hasMasterReference={referenceImages.some((r) => r.isMasterAngle)}
            hasResults={resultImages.length > 0}
            onOpenQuickGuide={() => setQuickGuideOpen(true)}
          />

          {/* Stage Active Panel */}
          {stageView === "canvas" && (
            <StudioCanvas
              ref={canvasRef}
              sourceImageDataUrl={sourceImageDataUrl}
              activeToolMode={activeTool}
              annotations={annotations}
              onChangeAnnotations={setAnnotations}
              lightPins={lightPins}
              onChangeLightPins={setLightPins}
              onHasBrushMaskChange={setHasBrushMask}
              onUploadSourceFile={loadNewSourceImage}
            />
          )}

          {stageView === "compare" && sourceImageDataUrl && resultImages[selectedResultIdx] && (
            <BeforeAfterSlider
              rootBeforeUrl={rootImageDataUrl || sourceImageDataUrl}
              previousBeforeUrl={sourceImageDataUrl}
              afterUrl={resultImages[selectedResultIdx]}
              projectName={activeProject?.name || "Cong_Trinh"}
              roomLabel={activeRoomLabel}
              versionNumber={currentVersionNumber}
            />
          )}

          {stageView === "grid" && resultImages.length > 0 && (
            <ResultGrid
              images={resultImages}
              selectedIndex={selectedResultIdx}
              projectName={activeProject?.name || "Cong_Trinh"}
              roomLabel={activeRoomLabel}
              versionNumber={currentVersionNumber}
              onSelectForCompare={(idx) => {
                setSelectedResultIdx(idx);
                setStageView("compare");
              }}
              onContinueEditing={(url) => handleContinueEditing(url)}
              onSetMasterReference={handleSetMasterReference}
              onSendToTool={(url, tool) => handleContinueEditing(url, tool)}
            />
          )}

          {/* Subtle Pro Bridge paste hint bar when image is loaded */}
          {settings.executionMode === "pro_bridge" &&
            sourceImageDataUrl &&
            resultImages.length === 0 && (
              <div className="flex items-center justify-between rounded-lg border border-[#262D38] bg-[#151920] px-3 py-1.5 text-[11px] text-[#9AA3B2]">
                <span className="flex items-center gap-1.5">
                  <ClipboardPaste className="h-3.5 w-3.5 text-[#C5A059]" />
                  <span>
                    Sau khi tạo ảnh bên Gemini Pro / Flow, bấm{" "}
                    <strong className="text-[#F2EBE1]">Ctrl+V</strong> ngay tại đây để kéo
                    Before/After & xuất ảnh Zalo!
                  </span>
                </span>
                <span className="hidden md:inline text-[10px] text-[#C5A059]">
                  {builtPrompt.vietnameseSummary}
                </span>
              </div>
            )}
        </main>

        {/* Right Column: Inspector & Sticky Footer */}
        <InspectorPanel
          executionMode={settings.executionMode}
          onChangeExecutionMode={handleChangeExecutionMode}
          onSwitchToProBridge={() => handleChangeExecutionMode("pro_bridge")}
          hasApiKey={Boolean(settings.apiKey)}
          onOpenApiKeyModal={() => setApiKeyModalOpen(true)}
          onPickSourceImage={() => sourceFileInputRef.current?.click()}
          onPickProResultImage={() => proResultInputRef.current?.click()}
          toolMode={activeTool}
          inputSourceType={inputSourceType}
          onChangeInputSourceType={handleChangeInputSourceType}
          stylePresetId={stylePresetId}
          onChangeStylePresetId={setStylePresetId}
          roomTypeId={roomTypeId}
          onChangeRoomTypeId={setRoomTypeId}
          geometryLock={geometryLock}
          onChangeGeometryLock={setGeometryLock}
          aspectRatio={aspectRatio}
          onChangeAspectRatio={setAspectRatio}
          lens={lens}
          onChangeLens={setLens}
          useArchitecturalNegativePrompt={useArchitecturalNegativePrompt}
          onToggleArchitecturalNegativePrompt={setUseArchitecturalNegativePrompt}
          customNegativePrompt={customNegativePrompt}
          onChangeCustomNegativePrompt={setCustomNegativePrompt}
          selectedMaterialChipIds={selectedMaterialChipIds}
          onToggleMaterialChip={(id) =>
            setSelectedMaterialChipIds((prev) =>
              prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
            )
          }
          selectedLightingChipIds={selectedLightingChipIds}
          onToggleLightingChip={(id) =>
            setSelectedLightingChipIds((prev) =>
              prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
            )
          }
          customUserPrompt={customUserPrompt}
          onChangeCustomUserPrompt={setCustomUserPrompt}
          sunHour={sunHour}
          onChangeSunHour={setSunHour}
          weatherTone={weatherTone}
          onChangeWeatherTone={setWeatherTone}
          floorplanOutputMode={floorplanOutputMode}
          onChangeFloorplanOutputMode={setFloorplanOutputMode}
          referenceImages={referenceImages}
          onUploadReferenceFile={handleUploadReferenceFile}
          onRemoveReference={(id) =>
            setReferenceImages((prev) => prev.filter((r) => r.id !== id))
          }
          onAnalyzeReference={handleAnalyzeReference}
          analyzingRefId={analyzingRefId}
          onUpdateReferencePart={(refId, partKey, patch) =>
            setReferenceImages((prev) =>
              prev.map((item) => {
                if (item.id !== refId || !item.analysis) return item;
                return {
                  ...item,
                  analysis: {
                    ...item.analysis,
                    [partKey]: { ...item.analysis[partKey], ...patch },
                  },
                };
              })
            )
          }
          onOpenMaterialVault={() => setMaterialVaultOpen(true)}
          onSuggestPromptFromSource={handleSuggestPromptFromSource}
          suggestingPrompt={suggestingPrompt}
          builtPromptText={effectivePromptText}
          onOverridePromptText={setPromptOverride}
          imageOrderGuide={builtPrompt.imageOrderGuide}
          hasSourceImage={Boolean(sourceImageDataUrl)}
          projectName={activeProject?.name || "Cong_Trinh"}
          roomLabel={activeRoomLabel}
          versionNumber={currentVersionNumber}
          onGetAnnotatedSource={async () => {
            if (!sourceImageDataUrl) return null;
            const layers = await canvasRef.current?.exportLayers();
            return layers?.annotatedImageBase64 || sourceImageDataUrl;
          }}
          onNotify={notify}
          activeModelId={activeModelId}
          onChangeModelId={(id) => {
            const next = { ...settings, modelId: id };
            setSettings(next);
            saveUserSettings(next);
          }}
          resolution={resolution}
          onChangeResolution={setResolution}
          thinkingLevel={thinkingLevel}
          onChangeThinkingLevel={setThinkingLevel}
          count={count}
          onChangeCount={setCount}
          exchangeRate={settings.exchangeRate}
          isRendering={isRendering}
          onTriggerRender={handleTriggerRender}
          onCancelRender={() => abortControllerRef.current?.abort()}
          fallbackBannerError={fallbackBannerError}
        />
      </div>

      {/* Modals & Drawers */}
      <QuickGuideModal
        open={quickGuideOpen}
        onClose={() => setQuickGuideOpen(false)}
      />

      <ApiKeyModal
        open={apiKeyModalOpen}
        settings={settings}
        onClose={() => setApiKeyModalOpen(false)}
        onSave={handleSaveSettings}
      />

      <MaterialVaultModal
        open={materialVaultOpen}
        swatches={materials}
        onClose={() => setMaterialVaultOpen(false)}
        onAddSwatch={async (swatch) => {
          await upsertMaterialSwatch(swatch);
          setMaterials(await listMaterialSwatches());
          notify(`Đã lưu mẫu vật liệu "${swatch.name}" vào Kho.`);
        }}
        onDeleteSwatch={async (id) => {
          await deleteMaterialSwatch(id);
          setMaterials(await listMaterialSwatches());
          notify("Đã xóa mẫu vật liệu.");
        }}
        onAttachToReferences={(swatch) => {
          if (referenceImages.length >= 3) {
            notify("Đã đủ tối đa 3 ảnh tham chiếu — hãy xóa bớt 1 ảnh trước.");
            return;
          }
          setReferenceImages((prev) => [
            ...prev,
            {
              id: `ref_mat_${Date.now()}`,
              dataUrl: swatch.dataUrl,
              label: swatch.code ? `${swatch.name} (${swatch.code})` : swatch.name,
            },
          ]);
          notify(`Đã gắn vật liệu "${swatch.name}" vào dự án!`);
        }}
        onExportMaterials={async () => {
          const payload = await exportMaterialsBackup();
          handleExportJson(payload, `AI_Interior_Material_Vault_${Date.now()}.json`);
          notify("Đã xuất Kho Vật Liệu (.json).");
        }}
        onImportMaterials={handleImportJsonFile}
      />

      <HistoryDrawer
        open={historyDrawerOpen}
        project={activeProject}
        history={history}
        activeHistoryId={activeHistoryId}
        onClose={() => setHistoryDrawerOpen(false)}
        onSelectHistoryItem={(item) => {
          setSourceImageDataUrl(item.sourceImageDataUrl);
          setRootImageDataUrl(item.rootImageDataUrl || item.sourceImageDataUrl);
          setActiveParentId(item.parentId);
          setCurrentVersionNumber(item.versionNumber);
          setActiveHistoryId(item.id);
          setResultImages(item.resultImages);
          setSelectedResultIdx(0);
          setStageView(item.resultImages.length > 0 ? "compare" : "canvas");
          notify(`Đã nạp phiên bản v${item.versionNumber}.`);
        }}
        onDeleteHistoryItem={async (id) => {
          await deleteHistoryItem(id);
          if (activeProjectId) {
            setHistory(await listHistoryByProject(activeProjectId));
          }
          notify("Đã xóa phiên bản lịch sử.");
        }}
        onRenameProject={async (newName) => {
          if (!activeProject) return;
          await upsertProject({ ...activeProject, name: newName, updatedAt: Date.now() });
          setProjects(await listProjects());
          notify(`Đã đổi tên công trình thành "${newName}".`);
        }}
        onDeleteProject={async () => {
          if (!activeProject || projects.length <= 1) {
            notify("Cần giữ lại ít nhất 1 công trình.");
            return;
          }
          await deleteProjectAndHistory(activeProject.id);
          const remaining = await listProjects();
          setProjects(remaining);
          setActiveProjectId(remaining[0].id);
          setHistory(await listHistoryByProject(remaining[0].id));
          notify("Đã xóa công trình.");
        }}
        onExportProject={async () => {
          if (!activeProject) return;
          const payload = await exportProjectBackup(activeProject);
          handleExportJson(payload, `${activeProject.name.replace(/\s+/g, "_")}.json`);
          notify("Đã xuất tệp sao lưu Công trình (.json).");
        }}
        onImportProject={handleImportJsonFile}
      />

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-lg border border-[#C5A059]/60 bg-[#151920]/95 px-4 py-2 text-xs font-medium text-[#F2EBE1] shadow-2xl">
          {toast}
        </div>
      )}
    </div>
  );
}
