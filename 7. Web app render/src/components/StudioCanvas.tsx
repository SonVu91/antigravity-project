"use client";

import React, { useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import {
  ArrowUpRight,
  Brush,
  Eraser,
  Hand,
  Lightbulb,
  Maximize2,
  RotateCcw,
  Trash2,
  Upload,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type { CanvasAnnotation, LightPin, ToolMode } from "@/lib/types";

export type CanvasDrawTool = "brush" | "eraser" | "arrow" | "light_pin" | "pan";

interface BrushStroke {
  isEraser: boolean;
  size: number; // normalized fraction of max(width, height)
  points: Array<{ x: number; y: number }>;
}

export interface StudioCanvasHandle {
  exportLayers: () => Promise<{
    annotatedImageBase64?: string;
    maskImageBase64?: string;
    hasMask: boolean;
  }>;
  clearOverlays: () => void;
  undo: () => void;
}

interface StudioCanvasProps {
  sourceImageDataUrl: string | null;
  activeToolMode: ToolMode;
  annotations: CanvasAnnotation[];
  onChangeAnnotations: (next: CanvasAnnotation[]) => void;
  lightPins: LightPin[];
  onChangeLightPins: (next: LightPin[]) => void;
  onHasBrushMaskChange: (hasMask: boolean) => void;
  onUploadSourceFile: (file: File) => void;
}

const LIGHT_KIND_META: Record<
  LightPin["kind"],
  { label: string; color: string; short: string }
> = {
  warm_led: { label: "LED Ấm 3000K", color: "#F59E0B", short: "LED 3K" },
  neutral_light: { label: "Đèn Trung Tính 4000K", color: "#E2E8F0", short: "4000K" },
  window_sun: { label: "Nắng Cửa Sổ", color: "#38BDF8", short: "SUN" },
};

export const StudioCanvas = React.forwardRef<StudioCanvasHandle, StudioCanvasProps>(
  function StudioCanvas(
    {
      sourceImageDataUrl,
      activeToolMode,
      annotations,
      onChangeAnnotations,
      lightPins,
      onChangeLightPins,
      onHasBrushMaskChange,
      onUploadSourceFile,
    },
    ref
  ) {
    const containerRef = useRef<HTMLDivElement>(null);
    const canvasRef = useRef<HTMLCanvasElement>(null);
    const fileInputRef = useRef<HTMLInputElement>(null);

    const [imgElement, setImgElement] = useState<HTMLImageElement | null>(null);
    const [drawTool, setDrawTool] = useState<CanvasDrawTool>("brush");
    const [brushSizePx, setBrushSizePx] = useState(28);
    const [lightKind, setLightKind] = useState<LightPin["kind"]>("warm_led");

    const [strokes, setStrokes] = useState<BrushStroke[]>([]);
    const [activeStroke, setActiveStroke] = useState<BrushStroke | null>(null);
    const [draftArrow, setDraftArrow] = useState<{
      fromX: number;
      fromY: number;
      toX: number;
      toY: number;
    } | null>(null);
    const [pendingArrow, setPendingArrow] = useState<{
      fromX: number;
      fromY: number;
      toX: number;
      toY: number;
    } | null>(null);
    const [pendingNote, setPendingNote] = useState("");

    // Zoom & Pan state
    const [zoom, setZoom] = useState(1);
    const [pan, setPan] = useState({ x: 0, y: 0 });
    const [spacePressed, setSpacePressed] = useState(false);
    const panDragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(
      null
    );

    // Auto-select appropriate canvas sub-tool when sidebar tool changes
    useEffect(() => {
      if (activeToolMode === "relighting") {
        setDrawTool("light_pin");
      } else if (activeToolMode === "inpaint_annotate" || activeToolMode === "material_swap") {
        setDrawTool("brush");
      }
    }, [activeToolMode]);

    // Load source image into HTMLImageElement
    useEffect(() => {
      if (!sourceImageDataUrl) {
        setImgElement(null);
        return;
      }
      const img = new Image();
      img.onload = () => {
        setImgElement(img);
        setZoom(1);
        setPan({ x: 0, y: 0 });
      };
      img.src = sourceImageDataUrl;
    }, [sourceImageDataUrl]);

    useEffect(() => {
      const hasMask = strokes.some((s) => !s.isEraser);
      onHasBrushMaskChange(hasMask);
    }, [strokes, onHasBrushMaskChange]);

    // Keyboard shortcuts: Space for pan, Ctrl+Z for undo
    useEffect(() => {
      const onKeyDown = (e: KeyboardEvent) => {
        if (
          e.target instanceof HTMLInputElement ||
          e.target instanceof HTMLTextAreaElement
        ) {
          return;
        }
        if (e.code === "Space") {
          setSpacePressed(true);
        }
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
          e.preventDefault();
          setStrokes((prev) => prev.slice(0, -1));
        }
      };
      const onKeyUp = (e: KeyboardEvent) => {
        if (e.code === "Space") setSpacePressed(false);
      };
      window.addEventListener("keydown", onKeyDown);
      window.addEventListener("keyup", onKeyUp);
      return () => {
        window.removeEventListener("keydown", onKeyDown);
        window.removeEventListener("keyup", onKeyUp);
      };
    }, []);

    // Render helper onto any 2D canvas context
    const renderComposite = useCallback(
      (
        ctx: CanvasRenderingContext2D,
        width: number,
        height: number,
        includeBaseImage: boolean,
        maskOnly: boolean
      ) => {
        ctx.clearRect(0, 0, width, height);

        if (maskOnly) {
          ctx.fillStyle = "#000000";
          ctx.fillRect(0, 0, width, height);
        } else if (includeBaseImage && imgElement) {
          ctx.drawImage(imgElement, 0, 0, width, height);
        }

        // Draw brush strokes on an offscreen layer so Eraser doesn't erase the base photo
        const allStrokes = activeStroke ? [...strokes, activeStroke] : strokes;
        if (allStrokes.length > 0) {
          const maskLayer = document.createElement("canvas");
          maskLayer.width = width;
          maskLayer.height = height;
          const mctx = maskLayer.getContext("2d");
          if (mctx) {
            const maxDim = Math.max(width, height);
            for (const stroke of allStrokes) {
              if (stroke.points.length === 0) continue;
              mctx.save();
              mctx.lineCap = "round";
              mctx.lineJoin = "round";
              mctx.lineWidth = Math.max(4, stroke.size * maxDim);
              if (stroke.isEraser) {
                mctx.globalCompositeOperation = "destination-out";
                mctx.strokeStyle = "rgba(0,0,0,1)";
              } else {
                mctx.globalCompositeOperation = "source-over";
                mctx.strokeStyle = maskOnly ? "#FFFFFF" : "rgba(197, 160, 89, 0.55)";
              }
              mctx.beginPath();
              stroke.points.forEach((pt, idx) => {
                const x = pt.x * width;
                const y = pt.y * height;
                if (idx === 0) mctx.moveTo(x, y);
                else mctx.lineTo(x, y);
              });
              if (stroke.points.length === 1) {
                const pt = stroke.points[0];
                mctx.lineTo(pt.x * width + 0.1, pt.y * height + 0.1);
              }
              mctx.stroke();
              mctx.restore();
            }
            ctx.drawImage(maskLayer, 0, 0);
          }
        }

        if (maskOnly) return;

        // Draw arrows & notes
        const drawArrow = (
          fromX: number,
          fromY: number,
          toX: number,
          toY: number,
          label?: string,
          index?: number
        ) => {
          const x1 = fromX * width;
          const y1 = fromY * height;
          const x2 = toX * width;
          const y2 = toY * height;
          const angle = Math.atan2(y2 - y1, x2 - x1);
          const headLen = Math.max(14, width * 0.018);

          ctx.save();
          ctx.strokeStyle = "#EF4444";
          ctx.fillStyle = "#EF4444";
          ctx.lineWidth = Math.max(3, width * 0.0035);
          ctx.beginPath();
          ctx.moveTo(x1, y1);
          ctx.lineTo(x2, y2);
          ctx.stroke();

          ctx.beginPath();
          ctx.moveTo(x2, y2);
          ctx.lineTo(
            x2 - headLen * Math.cos(angle - Math.PI / 6),
            y2 - headLen * Math.sin(angle - Math.PI / 6)
          );
          ctx.lineTo(
            x2 - headLen * Math.cos(angle + Math.PI / 6),
            y2 - headLen * Math.sin(angle + Math.PI / 6)
          );
          ctx.closePath();
          ctx.fill();

          if (label) {
            const fontSize = Math.max(13, Math.round(width * 0.016));
            ctx.font = `600 ${fontSize}px system-ui, sans-serif`;
            const text = index !== undefined ? `${index + 1}. ${label}` : label;
            const tw = ctx.measureText(text).width;
            const padX = 8;
            const boxH = fontSize + 10;
            const bx = Math.min(Math.max(8, x1 - tw / 2), width - tw - padX * 2 - 8);
            const by = Math.max(8, y1 - boxH - 6);
            ctx.fillStyle = "rgba(14, 16, 19, 0.88)";
            ctx.fillRect(bx, by, tw + padX * 2, boxH);
            ctx.strokeStyle = "#EF4444";
            ctx.lineWidth = 1.5;
            ctx.strokeRect(bx, by, tw + padX * 2, boxH);
            ctx.fillStyle = "#FEF2F2";
            ctx.fillText(text, bx + padX, by + fontSize + 2);
          }
          ctx.restore();
        };

        annotations.forEach((ann, idx) =>
          drawArrow(ann.fromX, ann.fromY, ann.toX, ann.toY, ann.note, idx)
        );
        if (draftArrow) {
          drawArrow(draftArrow.fromX, draftArrow.fromY, draftArrow.toX, draftArrow.toY);
        }

        // Draw Light Pins
        lightPins.forEach((pin, idx) => {
          const x = pin.x * width;
          const y = pin.y * height;
          const meta = LIGHT_KIND_META[pin.kind];
          const radius = Math.max(13, width * 0.016);

          ctx.save();
          // Outer soft glow
          const grad = ctx.createRadialGradient(x, y, radius * 0.3, x, y, radius * 2.4);
          grad.addColorStop(0, `${meta.color}AA`);
          grad.addColorStop(1, `${meta.color}00`);
          ctx.fillStyle = grad;
          ctx.beginPath();
          ctx.arc(x, y, radius * 2.4, 0, Math.PI * 2);
          ctx.fill();

          // Core circle
          ctx.fillStyle = "#0E1013";
          ctx.strokeStyle = meta.color;
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.arc(x, y, radius, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();

          ctx.fillStyle = meta.color;
          ctx.font = `700 ${Math.round(radius * 0.95)}px system-ui, sans-serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(`${idx + 1}`, x, y + 1);
          ctx.restore();
        });
      },
      [imgElement, strokes, activeStroke, annotations, draftArrow, lightPins]
    );

    // Redraw visible canvas whenever state changes
    useEffect(() => {
      const canvas = canvasRef.current;
      if (!canvas || !imgElement) return;
      canvas.width = imgElement.naturalWidth;
      canvas.height = imgElement.naturalHeight;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      renderComposite(ctx, canvas.width, canvas.height, true, false);
    }, [imgElement, renderComposite]);

    useImperativeHandle(
      ref,
      () => ({
        exportLayers: async () => {
          if (!imgElement) return { hasMask: false };
          const w = imgElement.naturalWidth;
          const h = imgElement.naturalHeight;
          const hasMask = strokes.some((s) => !s.isEraser);
          const hasOverlays = hasMask || annotations.length > 0 || lightPins.length > 0;

          let annotatedImageBase64: string | undefined;
          let maskImageBase64: string | undefined;

          if (hasOverlays) {
            const annCanvas = document.createElement("canvas");
            annCanvas.width = w;
            annCanvas.height = h;
            const actx = annCanvas.getContext("2d");
            if (actx) {
              renderComposite(actx, w, h, true, false);
              annotatedImageBase64 = annCanvas.toDataURL("image/png");
            }
          }

          if (hasMask) {
            const maskCanvas = document.createElement("canvas");
            maskCanvas.width = w;
            maskCanvas.height = h;
            const mctx = maskCanvas.getContext("2d");
            if (mctx) {
              renderComposite(mctx, w, h, false, true);
              maskImageBase64 = maskCanvas.toDataURL("image/png");
            }
          }

          return { annotatedImageBase64, maskImageBase64, hasMask };
        },
        clearOverlays: () => {
          setStrokes([]);
          onChangeAnnotations([]);
          onChangeLightPins([]);
        },
        undo: () => {
          setStrokes((prev) => prev.slice(0, -1));
        },
      }),
      [imgElement, strokes, annotations, lightPins, renderComposite, onChangeAnnotations, onChangeLightPins]
    );

    const getNormalizedPoint = (e: React.PointerEvent<HTMLCanvasElement>) => {
      const canvas = canvasRef.current;
      if (!canvas) return null;
      const rect = canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return null;
      return {
        x: Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)),
        y: Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height)),
      };
    };

    const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
      if (!imgElement) return;
      if (drawTool === "pan" || spacePressed || e.button === 1) {
        panDragRef.current = {
          startX: e.clientX,
          startY: e.clientY,
          origX: pan.x,
          origY: pan.y,
        };
        e.currentTarget.setPointerCapture(e.pointerId);
        return;
      }

      const pt = getNormalizedPoint(e);
      if (!pt) return;

      if (drawTool === "brush" || drawTool === "eraser") {
        const rect = e.currentTarget.getBoundingClientRect();
        const normalizedSize = brushSizePx / Math.max(rect.width, rect.height, 1);
        setActiveStroke({
          isEraser: drawTool === "eraser",
          size: normalizedSize,
          points: [pt],
        });
        e.currentTarget.setPointerCapture(e.pointerId);
      } else if (drawTool === "arrow") {
        setDraftArrow({ fromX: pt.x, fromY: pt.y, toX: pt.x, toY: pt.y });
        e.currentTarget.setPointerCapture(e.pointerId);
      } else if (drawTool === "light_pin") {
        const newPin: LightPin = {
          id: `pin_${Date.now()}`,
          x: pt.x,
          y: pt.y,
          kind: lightKind,
        };
        onChangeLightPins([...lightPins, newPin]);
      }
    };

    const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
      if (panDragRef.current) {
        const dx = e.clientX - panDragRef.current.startX;
        const dy = e.clientY - panDragRef.current.startY;
        setPan({ x: panDragRef.current.origX + dx, y: panDragRef.current.origY + dy });
        return;
      }

      const pt = getNormalizedPoint(e);
      if (!pt) return;

      if (activeStroke) {
        setActiveStroke((prev) =>
          prev ? { ...prev, points: [...prev.points, pt] } : null
        );
      } else if (draftArrow) {
        setDraftArrow((prev) => (prev ? { ...prev, toX: pt.x, toY: pt.y } : null));
      }
    };

    const handlePointerUp = () => {
      if (panDragRef.current) {
        panDragRef.current = null;
        return;
      }
      if (activeStroke) {
        setStrokes((prev) => [...prev, activeStroke]);
        setActiveStroke(null);
      } else if (draftArrow) {
        const dist = Math.hypot(
          draftArrow.toX - draftArrow.fromX,
          draftArrow.toY - draftArrow.fromY
        );
        if (dist > 0.015) {
          setPendingArrow(draftArrow);
          setPendingNote("");
        }
        setDraftArrow(null);
      }
    };

    const handleWheel = (e: React.WheelEvent<HTMLDivElement>) => {
      if (!imgElement) return;
      e.preventDefault();
      const delta = e.deltaY < 0 ? 0.15 : -0.15;
      setZoom((prev) => Math.min(4, Math.max(0.5, Number((prev + delta).toFixed(2)))));
    };

    const handleSavePendingArrow = (e: React.FormEvent) => {
      e.preventDefault();
      if (!pendingArrow) return;
      onChangeAnnotations([
        ...annotations,
        {
          id: `ann_${Date.now()}`,
          ...pendingArrow,
          note: pendingNote.trim() || "Sửa chi tiết tại vị trí này",
        },
      ]);
      setPendingArrow(null);
      setPendingNote("");
    };

    const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
      e.preventDefault();
      const file = e.dataTransfer.files?.[0];
      if (file && file.type.startsWith("image/")) {
        onUploadSourceFile(file);
      }
    };

    if (!sourceImageDataUrl) {
      return (
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={handleDrop}
          className="flex flex-1 flex-col items-center justify-center rounded-xl border-2 border-dashed border-[#2A313E] bg-[#12161C]/70 p-8 text-center transition hover:border-[#C5A059]/60"
        >
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#C5A059]/15 text-[#C5A059]">
            <Upload className="h-7 w-7" />
          </div>
          <h3 className="text-base font-semibold text-[#F2EBE1]">
            Tải ảnh, Kéo thả hoặc bấm Ctrl+V dán trực tiếp
          </h3>
          <p className="mt-1.5 max-w-md text-xs text-[#9AA3B2]">
            Hỗ trợ ảnh chụp Viewport 3ds Max, ảnh Corona 9 render nháp ít pass, ảnh phòng trống,
            phác thảo tay hoặc mặt bằng AutoCAD 2D.
          </p>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="mt-5 rounded-lg bg-[#C5A059] px-5 py-2.5 text-xs font-semibold text-[#0E1013] hover:bg-[#D6B46E]"
          >
            Chọn ảnh từ máy tính
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onUploadSourceFile(file);
              e.target.value = "";
            }}
          />
        </div>
      );
    }

    return (
      <div className="flex flex-1 flex-col overflow-hidden rounded-xl border border-[#262D38] bg-[#0B0D10]">
        {/* Canvas Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#262D38] bg-[#151920] px-3 py-2">
          <div className="flex flex-wrap items-center gap-1">
            {(
              [
                { id: "brush", label: "Brush Mask", icon: Brush },
                { id: "eraser", label: "Tẩy", icon: Eraser },
                { id: "arrow", label: "Mũi tên + Ghi chú", icon: ArrowUpRight },
                { id: "light_pin", label: "Đặt Đèn", icon: Lightbulb },
                { id: "pan", label: "Kéo (Pan)", icon: Hand },
              ] as const
            ).map((item) => {
              const Icon = item.icon;
              const active = drawTool === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setDrawTool(item.id)}
                  className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[11px] font-medium transition ${
                    active
                      ? "bg-[#C5A059] text-[#0E1013]"
                      : "bg-[#1C222B] text-[#9AA3B2] hover:text-[#F2EBE1]"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">{item.label}</span>
                </button>
              );
            })}

            {(drawTool === "brush" || drawTool === "eraser") && (
              <div className="ml-2 flex items-center gap-1.5 text-[11px] text-[#9AA3B2]">
                <span>Cỡ cọ</span>
                <input
                  type="range"
                  min={8}
                  max={90}
                  value={brushSizePx}
                  onChange={(e) => setBrushSizePx(Number(e.target.value))}
                  className="w-20 accent-[#C5A059]"
                />
              </div>
            )}

            {drawTool === "light_pin" && (
              <div className="ml-2 flex items-center gap-1">
                {(Object.keys(LIGHT_KIND_META) as Array<LightPin["kind"]>).map((k) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => setLightKind(k)}
                    className={`rounded px-2 py-1 text-[10px] font-medium border ${
                      lightKind === k
                        ? "border-[#C5A059] bg-[#C5A059]/20 text-[#F2EBE1]"
                        : "border-[#262D38] bg-[#1C222B] text-[#9AA3B2]"
                    }`}
                  >
                    {LIGHT_KIND_META[k].short}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.25).toFixed(2))))}
              title="Thu nhỏ"
              className="rounded bg-[#1C222B] p-1.5 text-[#9AA3B2] hover:text-[#F2EBE1]"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <span className="min-w-[42px] text-center text-[11px] text-[#F2EBE1]">
              {Math.round(zoom * 100)}%
            </span>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(4, Number((z + 0.25).toFixed(2))))}
              title="Phóng to"
              className="rounded bg-[#1C222B] p-1.5 text-[#9AA3B2] hover:text-[#F2EBE1]"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
              }}
              title="Vừa khung (Reset Zoom/Pan)"
              className="rounded bg-[#1C222B] p-1.5 text-[#9AA3B2] hover:text-[#F2EBE1]"
            >
              <Maximize2 className="h-3.5 w-3.5" />
            </button>
            <div className="mx-1 h-4 w-px bg-[#262D38]" />
            <button
              type="button"
              onClick={() => setStrokes((prev) => prev.slice(0, -1))}
              title="Hoàn tác nét vẽ (Ctrl+Z)"
              className="rounded bg-[#1C222B] p-1.5 text-[#9AA3B2] hover:text-[#F2EBE1]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => {
                setStrokes([]);
                onChangeAnnotations([]);
                onChangeLightPins([]);
              }}
              title="Xóa toàn bộ đánh dấu"
              className="rounded bg-[#1C222B] p-1.5 text-red-400 hover:bg-red-500/15"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              title="Đổi ảnh gốc khác"
              className="ml-1 rounded border border-[#262D38] bg-[#1C222B] px-2 py-1 text-[11px] text-[#F2EBE1] hover:border-[#C5A059]"
            >
              Đổi ảnh
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) onUploadSourceFile(file);
                e.target.value = "";
              }}
            />
          </div>
        </div>

        {/* Interactive Stage */}
        <div
          ref={containerRef}
          onWheel={handleWheel}
          onDragOver={(e) => e.preventDefault()}
          onDrop={handleDrop}
          className="relative flex flex-1 items-center justify-center overflow-hidden select-none"
        >
          <div
            style={{
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
              transformOrigin: "center center",
            }}
            className="transition-transform duration-75"
          >
            <canvas
              ref={canvasRef}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              className={`max-h-[62vh] max-w-full rounded shadow-2xl ${
                drawTool === "pan" || spacePressed
                  ? "cursor-grab active:cursor-grabbing"
                  : "cursor-crosshair"
              }`}
            />
          </div>

          {/* Pending Arrow Note Popover */}
          {pendingArrow && (
            <form
              onSubmit={handleSavePendingArrow}
              className="absolute bottom-4 left-1/2 z-20 flex w-[90%] max-w-md -translate-x-1/2 items-center gap-2 rounded-lg border border-[#C5A059] bg-[#151920]/95 p-2.5 shadow-2xl"
            >
              <input
                type="text"
                autoFocus
                value={pendingNote}
                onChange={(e) => setPendingNote(e.target.value)}
                placeholder="Nhập ghi chú mũi tên (vd: đổi mặt đá Calacatta Gold, bo cong cạnh tủ)..."
                className="flex-1 rounded bg-[#0E1013] px-2.5 py-1.5 text-xs text-[#F2EBE1] outline-none"
              />
              <button
                type="submit"
                className="rounded bg-[#C5A059] px-3 py-1.5 text-xs font-semibold text-[#0E1013]"
              >
                Gắn
              </button>
              <button
                type="button"
                onClick={() => setPendingArrow(null)}
                className="rounded border border-[#262D38] px-2 py-1.5 text-xs text-[#9AA3B2]"
              >
                Hủy
              </button>
            </form>
          )}
        </div>

        {/* Active Annotations & Light Pins chips bar */}
        {(annotations.length > 0 || lightPins.length > 0) && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-[#262D38] bg-[#151920] px-3 py-1.5 text-[11px]">
            {annotations.map((ann, idx) => (
              <span
                key={ann.id}
                className="inline-flex items-center gap-1 rounded-full border border-red-500/40 bg-red-500/10 px-2 py-0.5 text-red-200"
              >
                <span>
                  #{idx + 1} {ann.note}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onChangeAnnotations(annotations.filter((item) => item.id !== ann.id))
                  }
                  className="ml-0.5 text-red-300 hover:text-white"
                >
                  ×
                </button>
              </span>
            ))}
            {lightPins.map((pin, idx) => (
              <span
                key={pin.id}
                className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-amber-200"
              >
                <span>
                  Đèn #{idx + 1}: {LIGHT_KIND_META[pin.kind].short}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onChangeLightPins(lightPins.filter((item) => item.id !== pin.id))
                  }
                  className="ml-0.5 text-amber-300 hover:text-white"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}
      </div>
    );
  }
);
