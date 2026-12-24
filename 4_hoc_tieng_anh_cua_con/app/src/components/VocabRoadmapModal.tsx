"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  X,
  Plus,
  Trash2,
  CheckCircle2,
  Clock,
  Sparkles,
  RotateCcw,
  Lock,
  Unlock,
  MessageSquareHeart,
  Save,
  ChevronDown,
  ChevronRight,
  Wand2,
} from "lucide-react";
import type {
  AgeGroup,
  CurriculumUnit,
  PlacementStatus,
  VocabProgress,
  VocabSummaryStats,
  VocabWordStatus,
} from "@/lib/types";

export interface VocabModalPayload {
  stats: VocabSummaryStats;
  progress: VocabProgress;
  units: CurriculumUnit[];
  todayHint: string;
}

interface VocabRoadmapModalProps {
  accountName: string;
  ageGroup: AgeGroup;
  initialData: VocabModalPayload | null;
  onClose: () => void;
  onDataUpdated: (payload: VocabModalPayload) => void;
}

const STATUS_BADGE: Record<
  VocabWordStatus,
  { label: string; className: string }
> = {
  new: {
    label: "Mới",
    className: "border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100",
  },
  learning: {
    label: "Đang học",
    className: "border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100",
  },
  mastered: {
    label: "Đã thuộc",
    className:
      "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100",
  },
};

function nextWordStatus(current: VocabWordStatus): VocabWordStatus {
  if (current === "new") return "learning";
  if (current === "learning") return "mastered";
  return "new";
}

export function VocabRoadmapModal({
  accountName,
  ageGroup,
  initialData,
  onClose,
  onDataUpdated,
}: VocabRoadmapModalProps) {
  const needsParentGate =
    ageGroup === "2-3" || ageGroup === "4-5" || ageGroup === "6-8";

  const [unlocked, setUnlocked] = useState(!needsParentGate);
  const [gateInput, setGateInput] = useState("");
  const [gateError, setGateError] = useState(false);

  const mathChallenge = useMemo(() => {
    const a = 4 + Math.floor(Math.random() * 6); // 4..9
    const b = 3 + Math.floor(Math.random() * 6); // 3..8
    return { a, b, answer: a + b };
  }, []);

  const [loading, setLoading] = useState(!initialData);
  const [busy, setBusy] = useState(false);
  const [data, setData] = useState<VocabModalPayload | null>(initialData);
  const [hintDraft, setHintDraft] = useState(initialData?.todayHint ?? "");
  const [customWord, setCustomWord] = useState("");
  const [customMeaning, setCustomMeaning] = useState("");
  const [aiTopicInput, setAiTopicInput] = useState("");
  const [generatingUnit, setGeneratingUnit] = useState(false);
  const [syncingHistory, setSyncingHistory] = useState(false);
  const [expandedUnitId, setExpandedUnitId] = useState<string | null>(
    initialData?.progress.currentUnitId ?? null
  );
  const [toast, setToast] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const onDataUpdatedRef = useRef(onDataUpdated);
  onDataUpdatedRef.current = onDataUpdated;

  const showToast = useCallback((type: "success" | "error", text: string) => {
    setToast({ type, text });
    setTimeout(() => {
      setToast((prev) => (prev?.text === text ? null : prev));
    }, 3000);
  }, []);

  // Lock background page scroll while modal is open
  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, []);

  // Fetch once on mount only if not preloaded (no callback in deps -> zero infinite loop)
  useEffect(() => {
    if (initialData) return;
    let active = true;
    setLoading(true);
    fetch("/api/vocab/progress")
      .then((res) => (res.ok ? res.json() : null))
      .then((json: VocabModalPayload | null) => {
        if (!active || !json) return;
        setData(json);
        setHintDraft(json.todayHint || "");
        setExpandedUnitId(json.progress.currentUnitId);
        onDataUpdatedRef.current(json);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [initialData]);

  function handleUnlockSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (Number(gateInput.trim()) === mathChallenge.answer) {
      setUnlocked(true);
      setGateError(false);
    } else {
      setGateError(true);
    }
  }

  async function patchVocab(
    body: Record<string, unknown>,
    successMsg?: string
  ) {
    setBusy(true);
    try {
      const res = await fetch("/api/vocab/progress", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const json = (await res.json()) as VocabModalPayload & { error?: string };
      if (!res.ok) {
        showToast("error", json.error || "Không thể lưu thay đổi.");
        return;
      }
      const nextPayload: VocabModalPayload = {
        stats: json.stats,
        progress: json.progress,
        units: json.units,
        todayHint: json.todayHint,
      };
      setData(nextPayload);
      setHintDraft(json.todayHint || "");
      onDataUpdatedRef.current(nextPayload);
      if (successMsg) showToast("success", successMsg);
    } catch {
      showToast("error", "Lỗi kết nối mạng, vui lòng thử lại.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveHint(e: React.FormEvent) {
    e.preventDefault();
    await patchVocab(
      { action: "set_today_hint", todayHint: hintDraft },
      "Đã lưu gợi ý chủ đề hôm nay cho AI!"
    );
  }

  async function handleAddCustomWord(e: React.FormEvent) {
    e.preventDefault();
    if (!customWord.trim()) return;
    await patchVocab(
      {
        action: "add_custom_word",
        word: customWord.trim(),
        viMeaning: customMeaning.trim() || undefined,
      },
      `Đã thêm "${customWord.trim()}" vào hàng đợi ưu tiên!`
    );
    setCustomWord("");
    setCustomMeaning("");
  }

  async function handleGenerateAiUnit(e: React.FormEvent) {
    e.preventDefault();
    setGeneratingUnit(true);
    setBusy(true);
    try {
      const res = await fetch("/api/vocab/progress", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: "generate_unit",
          topic: aiTopicInput.trim() || undefined,
        }),
      });
      const json = (await res.json()) as VocabModalPayload & { error?: string };
      if (!res.ok) {
        showToast("error", json.error || "Không thể tạo thêm Unit mới lúc này.");
        return;
      }
      const nextPayload: VocabModalPayload = {
        stats: json.stats,
        progress: json.progress,
        units: json.units,
        todayHint: json.todayHint,
      };
      setData(nextPayload);
      setExpandedUnitId(json.progress.currentUnitId);
      setAiTopicInput("");
      onDataUpdatedRef.current(nextPayload);
      showToast(
        "success",
        `Đã tạo xong ${json.stats.currentUnitTitle} (10 từ chuẩn Anh–Mỹ mới)!`
      );
    } catch {
      showToast("error", "Lỗi kết nối mạng, vui lòng thử lại.");
    } finally {
      setGeneratingUnit(false);
      setBusy(false);
    }
  }

  async function handleSyncHistory() {
    setSyncingHistory(true);
    setBusy(true);
    try {
      const res = await fetch("/api/vocab/progress", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "sync_from_history" }),
      });
      const json = (await res.json()) as VocabModalPayload & {
        error?: string;
        syncedSessionsCount?: number;
        wordsUpdatedCount?: number;
      };
      if (!res.ok) {
        showToast("error", json.error || "Không thể quét lịch sử buổi học.");
        return;
      }
      const nextPayload: VocabModalPayload = {
        stats: json.stats,
        progress: json.progress,
        units: json.units,
        todayHint: json.todayHint,
      };
      setData(nextPayload);
      onDataUpdatedRef.current(nextPayload);
      const updated = json.wordsUpdatedCount ?? 0;
      const sessionsCount = json.syncedSessionsCount ?? 0;
      showToast(
        "success",
        updated > 0
          ? `Đã quét ${sessionsCount} buổi học và tick bổ sung ${updated} từ đã nói được!`
          : sessionsCount > 0
            ? `Đã quét ${sessionsCount} buổi học — mọi từ đã được đồng bộ đầy đủ.`
            : "Tất cả buổi học cũ đã được đồng bộ trước đó."
      );
    } catch {
      showToast("error", "Lỗi kết nối mạng, vui lòng thử lại.");
    } finally {
      setSyncingHistory(false);
      setBusy(false);
    }
  }

  const levelGroups = useMemo(() => {
    if (!data) return [];
    const map = new Map<
      number,
      { level: number; levelLabel: string; units: CurriculumUnit[] }
    >();
    for (const unit of data.units) {
      const lvl = unit.level ?? 1;
      const existing = map.get(lvl);
      if (existing) {
        existing.units.push(unit);
      } else {
        map.set(lvl, {
          level: lvl,
          levelLabel: unit.levelLabel || `Level ${lvl}`,
          units: [unit],
        });
      }
    }
    return Array.from(map.values()).sort((a, b) => a.level - b.level);
  }, [data]);

  return (
    <div
      className="fixed inset-0 z-[100] flex items-end justify-center bg-slate-900/60 px-0 pt-10 sm:items-center sm:p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[85vh] max-h-[85dvh] w-full max-w-3xl flex-col overflow-hidden rounded-t-3xl border border-slate-200 bg-slate-50 shadow-2xl sm:rounded-3xl">
        {/* Header (shrink-0 prevents clipping or collapse on any viewport) */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3.5 sm:px-5 sm:py-4">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-600">
              <BookOpen className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h2 className="truncate text-sm font-extrabold text-slate-900 sm:text-base">
                Lộ trình &amp; Từ vựng của {accountName}
              </h2>
              <p className="truncate text-[11px] text-slate-500 sm:text-xs">
                Chuẩn Anh – Mỹ · Nhóm {ageGroup} · AI lồng ghép tự nhiên
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="shrink-0 rounded-xl p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
            aria-label="Đóng"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Scrollable Body (min-h-0 ensures flex child scrolls cleanly inside max-h) */}
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain p-4 sm:p-5">
          {toast && (
            <div
              className={`rounded-2xl border px-4 py-2.5 text-xs font-semibold ${
                toast.type === "success"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-rose-200 bg-rose-50 text-rose-800"
              }`}
            >
              {toast.text}
            </div>
          )}

          {loading || !data ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
              Đang tải lộ trình từ vựng...
            </div>
          ) : (
            <>
              {/* Stats overview (always visible) */}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm">
                  <p className="text-[11px] font-medium text-slate-500">
                    Unit hiện tại
                  </p>
                  <p className="mt-0.5 text-xs font-extrabold text-indigo-700">
                    {data.stats.currentUnitTitle}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {data.stats.currentUnitMastered}/{data.stats.currentUnitTotal} từ đã thuộc
                  </p>
                </div>

                <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-3.5 shadow-sm">
                  <p className="text-[11px] font-medium text-emerald-700">
                    Tổng từ đã thuộc
                  </p>
                  <p className="mt-0.5 text-xl font-extrabold text-emerald-800">
                    {data.stats.totalMastered}
                  </p>
                  <p className="text-[11px] text-emerald-700/80">
                    Đang học: {data.stats.totalLearning} từ
                  </p>
                </div>

                <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-3.5 shadow-sm">
                  <p className="text-[11px] font-medium text-amber-800">
                    Đến hạn ôn (SRS)
                  </p>
                  <p className="mt-0.5 text-xl font-extrabold text-amber-800">
                    {data.stats.dueForReview}
                  </p>
                  <p className="text-[11px] text-amber-700/80">
                    Tự ôn ở buổi tới
                  </p>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm">
                  <p className="text-[11px] font-medium text-slate-500">
                    Đánh giá đầu vào
                  </p>
                  <p className="mt-0.5 text-xs font-bold text-slate-800">
                    {data.progress.placementStatus === "pending"
                      ? "Chờ buổi đầu làm quen"
                      : data.progress.placementStatus === "completed"
                      ? "Đã xếp trình độ"
                      : "Phụ huynh tự chọn"}
                  </p>
                  {unlocked && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        const nextStatus: PlacementStatus =
                          data.progress.placementStatus === "pending"
                            ? "skipped"
                            : "pending";
                        void patchVocab(
                          { action: "set_placement", placementStatus: nextStatus },
                          nextStatus === "pending"
                            ? "Đã bật lại đánh giá đầu vào cho buổi tới."
                            : "Đã bỏ qua đánh giá đầu vào, học thẳng theo Unit."
                        );
                      }}
                      className="mt-1 inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 hover:underline disabled:opacity-50"
                    >
                      <RotateCcw className="h-3 w-3" />
                      {data.progress.placementStatus === "pending"
                        ? "Bỏ qua"
                        : "Đánh giá lại"}
                    </button>
                  )}
                </div>
              </div>

              {data.progress.placementNote && (
                <div className="flex items-start gap-2 rounded-2xl border border-indigo-200 bg-indigo-50/70 px-4 py-3 text-xs text-indigo-950">
                  <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
                  <div>
                    <span className="font-bold">Nhận xét đánh giá đầu vào: </span>
                    {data.progress.placementNote}
                  </div>
                </div>
              )}

              {/* Parent Gate Banner for ages 2-8 */}
              {!unlocked && (
                <form
                  onSubmit={handleUnlockSubmit}
                  className="rounded-2xl border border-indigo-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600">
                        <Lock className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-xs font-bold text-slate-900">
                          Mở khóa chỉnh sửa dành cho phụ huynh
                        </p>
                        <p className="text-[11px] text-slate-500">
                          Trả lời nhanh phép tính để tránh bé bấm nhầm:{" "}
                          <strong className="text-indigo-700">
                            {mathChallenge.a} + {mathChallenge.b} = ?
                          </strong>
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <input
                        type="number"
                        inputMode="numeric"
                        value={gateInput}
                        onChange={(e) => {
                          setGateInput(e.target.value);
                          setGateError(false);
                        }}
                        placeholder="Kết quả"
                        className={`w-24 rounded-xl border px-3 py-1.5 text-center text-sm font-bold outline-none ${
                          gateError
                            ? "border-rose-400 bg-rose-50 text-rose-700"
                            : "border-slate-200 focus:border-indigo-400"
                        }`}
                      />
                      <button
                        type="submit"
                        className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-indigo-700"
                      >
                        <Unlock className="h-3.5 w-3.5" /> Mở khóa
                      </button>
                    </div>
                  </div>
                </form>
              )}

              {/* Parent Editable Controls */}
              {unlocked && (
                <>
                  {/* Today's Hint */}
                  <form
                    onSubmit={handleSaveHint}
                    className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
                  >
                    <div className="flex items-center gap-2">
                      <MessageSquareHeart className="h-4 w-4 text-rose-500" />
                      <h3 className="text-xs font-bold text-slate-900">
                        Gợi ý chủ đề hôm nay cho AI (tiếng Việt hoặc tiếng Anh)
                      </h3>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      VD: &ldquo;Hôm nay con vừa đi sở thú thấy voi và hươu cao cổ&rdquo; — AI sẽ tự lồng vào hội thoại bằng tiếng Anh.
                    </p>
                    <div className="mt-2.5 flex flex-col gap-2 sm:flex-row">
                      <input
                        type="text"
                        value={hintDraft}
                        onChange={(e) => setHintDraft(e.target.value)}
                        placeholder="Nhập gợi ý chủ đề hôm nay (để trống nếu không cần)..."
                        className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-xs outline-none focus:border-indigo-400"
                      />
                      <button
                        type="submit"
                        disabled={busy}
                        className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-bold text-white hover:bg-slate-800 disabled:opacity-50"
                      >
                        <Save className="h-3.5 w-3.5" /> Lưu gợi ý
                      </button>
                    </div>
                  </form>

                  {/* Custom Priority Words */}
                  <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                    <h3 className="text-xs font-bold text-slate-900">
                      Từ vựng riêng phụ huynh thêm (AI ưu tiên dạy trước)
                    </h3>
                    <form
                      onSubmit={handleAddCustomWord}
                      className="mt-2.5 flex flex-col gap-2 sm:flex-row"
                    >
                      <input
                        type="text"
                        value={customWord}
                        onChange={(e) => setCustomWord(e.target.value)}
                        placeholder="Từ tiếng Anh (VD: butterfly, field trip)"
                        className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-xs outline-none focus:border-indigo-400"
                      />
                      <input
                        type="text"
                        value={customMeaning}
                        onChange={(e) => setCustomMeaning(e.target.value)}
                        placeholder="Nghĩa tiếng Việt (tùy chọn)"
                        className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-xs outline-none focus:border-indigo-400"
                      />
                      <button
                        type="submit"
                        disabled={busy || !customWord.trim()}
                        className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50"
                      >
                        <Plus className="h-3.5 w-3.5" /> Thêm từ
                      </button>
                    </form>

                    {data.progress.customWords.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {data.progress.customWords.map((cw) => {
                          const st =
                            data.progress.wordStates[cw.id]?.status ?? "new";
                          const badge = STATUS_BADGE[st];
                          return (
                            <div
                              key={cw.id}
                              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs"
                            >
                              <span className="font-bold text-slate-800">
                                {cw.word}
                              </span>
                              {cw.viMeaning && (
                                <span className="text-[11px] text-slate-500">
                                  ({cw.viMeaning})
                                </span>
                              )}
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  void patchVocab({
                                    action: "set_word_status",
                                    wordId: cw.id,
                                    status: nextWordStatus(st),
                                  })
                                }
                                className={`rounded-lg border px-2 py-0.5 text-[10px] font-semibold ${badge.className}`}
                              >
                                {badge.label}
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  void patchVocab(
                                    {
                                      action: "remove_custom_word",
                                      wordId: cw.id,
                                    },
                                    `Đã xóa từ "${cw.word}".`
                                  )
                                }
                                className="text-slate-400 hover:text-rose-600"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </>
              )}

              {/* Units Roadmap List — Grouped by Level with Accordion */}
              <div className="space-y-4 pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-slate-600">
                    Lộ trình các Unit ({data.units.length} bài ·{" "}
                    {data.units.reduce((sum, u) => sum + u.words.length, 0)} từ chuẩn Anh–Mỹ)
                  </h3>
                  {unlocked && (
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={handleSyncHistory}
                        disabled={busy || syncingHistory}
                        className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-[11px] font-bold text-emerald-700 transition hover:bg-emerald-100 disabled:opacity-50"
                        title="Quét lại toàn bộ transcript các buổi học trước để tick bù các từ bé đã nói được"
                      >
                        <RotateCcw
                          className={`h-3 w-3 ${syncingHistory ? "animate-spin" : ""}`}
                        />
                        {syncingHistory
                          ? "Đang quét lịch sử..."
                          : "Quét lịch sử buổi học cũ"}
                      </button>
                    </div>
                  )}
                </div>

                {/* AI Unlimited Expansion Generator */}
                {unlocked && (
                  <form
                    onSubmit={handleGenerateAiUnit}
                    className="rounded-2xl border border-indigo-200 bg-gradient-to-r from-indigo-50/90 to-sky-50/90 p-4 shadow-sm"
                  >
                    <div className="flex items-center gap-2">
                      <Wand2 className="h-4 w-4 text-indigo-600" />
                      <h4 className="text-xs font-extrabold text-indigo-950">
                        Mở rộng lộ trình vô hạn bằng AI (+10 từ chuẩn Anh–Mỹ không trùng)
                      </h4>
                    </div>
                    <p className="mt-0.5 text-[11px] text-indigo-900/75">
                      Để trống để AI tự chọn chủ đề kế tiếp nâng dần độ khó, hoặc nhập chủ đề bé thích (VD: Khủng long, Vũ trụ, Bóng đá, Du lịch Mỹ...).
                    </p>
                    <div className="mt-2.5 flex flex-col gap-2 sm:flex-row">
                      <input
                        type="text"
                        value={aiTopicInput}
                        onChange={(e) => setAiTopicInput(e.target.value)}
                        placeholder="Chủ đề tùy chọn (hoặc để trống để AI tự chọn)..."
                        className="flex-1 rounded-xl border border-indigo-200 bg-white px-3.5 py-2 text-xs outline-none focus:border-indigo-400"
                      />
                      <button
                        type="submit"
                        disabled={busy || generatingUnit}
                        className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        {generatingUnit ? "AI đang tạo Unit..." : "Tạo thêm Unit mới"}
                      </button>
                    </div>
                  </form>
                )}

                {levelGroups.map((group) => (
                  <div key={group.level} className="space-y-2">
                    <div className="flex items-center justify-between px-1">
                      <span className="text-xs font-extrabold text-indigo-800">
                        {group.levelLabel}
                      </span>
                      <span className="text-[11px] font-medium text-slate-500">
                        {group.units.length} Unit ·{" "}
                        {group.units.reduce((s, u) => s + u.words.length, 0)} từ
                      </span>
                    </div>

                    {group.units.map((unit) => {
                      const isCurrent = unit.id === data.progress.currentUnitId;
                      const isExpanded = expandedUnitId === unit.id;
                      const masteredCount = unit.words.filter(
                        (w) =>
                          data.progress.wordStates[w.id]?.status === "mastered"
                      ).length;
                      const pct = Math.round(
                        (masteredCount / Math.max(1, unit.words.length)) * 100
                      );

                      return (
                        <div
                          key={unit.id}
                          className={`overflow-hidden rounded-2xl border transition ${
                            isCurrent
                              ? "border-indigo-300 bg-white ring-2 ring-indigo-100"
                              : "border-slate-200 bg-white"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 px-3.5 py-3">
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedUnitId(isExpanded ? null : unit.id)
                              }
                              className="flex min-w-0 flex-1 items-center gap-2 text-left"
                            >
                              {isExpanded ? (
                                <ChevronDown className="h-4 w-4 shrink-0 text-indigo-600" />
                              ) : (
                                <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />
                              )}
                              <div className="min-w-0 flex-1">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="text-xs font-extrabold text-slate-900">
                                    {unit.title}
                                  </span>
                                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                                    {unit.themeVi}
                                  </span>
                                  {isCurrent && (
                                    <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-bold text-indigo-700">
                                      <Clock className="h-3 w-3" /> Đang học
                                    </span>
                                  )}
                                  {unit.isAiGenerated && (
                                    <span className="inline-flex items-center gap-0.5 rounded-full bg-sky-100 px-2 py-0.5 text-[10px] font-bold text-sky-700">
                                      <Sparkles className="h-2.5 w-2.5" /> AI
                                    </span>
                                  )}
                                  {pct >= 80 && (
                                    <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-700">
                                      <CheckCircle2 className="h-3 w-3" /> {pct}%
                                    </span>
                                  )}
                                </div>
                                <div className="mt-1 flex items-center gap-2">
                                  <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-100">
                                    <div
                                      className="h-full rounded-full bg-emerald-500 transition-all"
                                      style={{ width: `${pct}%` }}
                                    />
                                  </div>
                                  <span className="text-[11px] text-slate-500">
                                    {masteredCount}/{unit.words.length} từ
                                  </span>
                                </div>
                              </div>
                            </button>

                            {unlocked && !isCurrent && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => {
                                  setExpandedUnitId(unit.id);
                                  void patchVocab(
                                    { action: "set_unit", unitId: unit.id },
                                    `Đã chuyển sang ${unit.title}!`
                                  );
                                }}
                                className="shrink-0 rounded-xl border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-[11px] font-bold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                              >
                                Học bài này
                              </button>
                            )}
                          </div>

                          {isExpanded && (
                            <div className="border-t border-slate-100 bg-slate-50/50 px-3.5 pb-3.5 pt-2.5">
                              <p className="mb-2 text-[11px] text-slate-500">
                                Nguồn: <strong className="text-slate-700">{unit.sourceStandard}</strong>
                              </p>
                              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                                {unit.words.map((w) => {
                                  const st: VocabWordStatus =
                                    data.progress.wordStates[w.id]?.status ??
                                    "new";
                                  const badge = STATUS_BADGE[st];
                                  return (
                                    <div
                                      key={w.id}
                                      className="flex items-center justify-between gap-2 rounded-xl border border-slate-200/70 bg-white px-3 py-1.5"
                                    >
                                      <div className="min-w-0">
                                        <p className="truncate text-xs font-bold text-slate-800">
                                          {w.word}
                                        </p>
                                        <p className="truncate text-[11px] text-slate-500">
                                          {w.viMeaning}
                                        </p>
                                      </div>
                                      {unlocked ? (
                                        <button
                                          type="button"
                                          disabled={busy}
                                          onClick={() =>
                                            void patchVocab({
                                              action: "set_word_status",
                                              wordId: w.id,
                                              status: nextWordStatus(st),
                                            })
                                          }
                                          className={`shrink-0 rounded-lg border px-2 py-0.5 text-[10px] font-semibold ${badge.className}`}
                                        >
                                          {badge.label}
                                        </button>
                                      ) : (
                                        <span
                                          className={`shrink-0 rounded-lg border px-2 py-0.5 text-[10px] font-semibold ${badge.className}`}
                                        >
                                          {badge.label}
                                        </span>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
