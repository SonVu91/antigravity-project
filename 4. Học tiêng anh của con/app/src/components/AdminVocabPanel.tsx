"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Plus,
  Trash2,
  CheckCircle2,
  Clock,
  Sparkles,
  RotateCcw,
  RefreshCw,
} from "lucide-react";
import type {
  Account,
  CurriculumUnit,
  PlacementStatus,
  VocabProgress,
  VocabSummaryStats,
  VocabWordStatus,
} from "@/lib/types";

interface AdminVocabPanelProps {
  accounts: Account[];
  onFeedback: (type: "success" | "warning" | "error", text: string) => void;
}

interface VocabApiPayload {
  progress: VocabProgress;
  units: CurriculumUnit[];
  stats: VocabSummaryStats;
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

export function AdminVocabPanel({
  accounts,
  onFeedback,
}: AdminVocabPanelProps) {
  const [selectedAccountId, setSelectedAccountId] = useState<string>(
    accounts[0]?.id ?? ""
  );
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [data, setData] = useState<VocabApiPayload | null>(null);
  const [customWord, setCustomWord] = useState("");
  const [customMeaning, setCustomMeaning] = useState("");

  useEffect(() => {
    if (!selectedAccountId && accounts.length > 0) {
      setSelectedAccountId(accounts[0].id);
    }
  }, [accounts, selectedAccountId]);

  const loadVocab = useCallback(async (accountId: string) => {
    if (!accountId) return;
    setLoading(true);
    try {
      const res = await fetch(`/api/admin/vocab/${accountId}`);
      if (res.ok) {
        const json = (await res.json()) as VocabApiPayload;
        setData(json);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedAccountId) {
      void loadVocab(selectedAccountId);
    }
  }, [selectedAccountId, loadVocab]);

  async function patchVocab(
    body: Record<string, unknown>,
    successMsg?: string
  ) {
    if (!selectedAccountId) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/admin/vocab/${selectedAccountId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const json = (await res.json()) as VocabApiPayload & { error?: string };
      if (!res.ok) {
        onFeedback("error", json.error || "Không thể cập nhật lộ trình từ vựng.");
        return;
      }
      setData({
        progress: json.progress,
        units: json.units,
        stats: json.stats,
      });
      if (successMsg) onFeedback("success", successMsg);
    } finally {
      setBusy(false);
    }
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
      `Đã thêm từ "${customWord.trim()}" vào hàng đợi ưu tiên.`
    );
    setCustomWord("");
    setCustomMeaning("");
  }

  if (accounts.length === 0) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Chưa có tài khoản học viên nào. Hãy tạo tài khoản ở tab Quản lý tài khoản trước.
      </div>
    );
  }

  const selectedAccount = accounts.find((a) => a.id === selectedAccountId);

  return (
    <div className="space-y-6">
      {/* Header selector */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600">
            <BookOpen className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Lộ trình từ vựng chuẩn Anh – Mỹ
            </h2>
            <p className="text-xs text-slate-500">
              AI tự lồng ghép 3–5 từ mới + 1–2 từ ôn cũ vào hội thoại và chấm tiến độ tự động.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <select
            value={selectedAccountId}
            onChange={(e) => setSelectedAccountId(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-semibold text-slate-800 outline-none focus:border-indigo-400"
          >
            {accounts.map((acc) => (
              <option key={acc.id} value={acc.id}>
                {acc.name} ({acc.ageGroup})
              </option>
            ))}
          </select>
          <button
            onClick={() => void loadVocab(selectedAccountId)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Tải lại
          </button>
        </div>
      </div>

      {loading && !data ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
          Đang tải lộ trình từ vựng...
        </div>
      ) : data ? (
        <>
          {/* Summary Stats Cards */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <p className="text-xs font-medium text-slate-500">Unit hiện tại</p>
              <p className="mt-1 text-sm font-bold text-indigo-700">
                {data.stats.currentUnitTitle}
              </p>
              <p className="mt-0.5 text-xs text-slate-500">
                {data.stats.currentUnitMastered}/{data.stats.currentUnitTotal} từ đã thuộc
              </p>
            </div>
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-4 shadow-sm">
              <p className="text-xs font-medium text-emerald-700">Tổng từ đã thuộc</p>
              <p className="mt-1 text-2xl font-extrabold text-emerald-800">
                {data.stats.totalMastered}
              </p>
              <p className="mt-0.5 text-xs text-emerald-700/80">
                Đang học: {data.stats.totalLearning} từ
              </p>
            </div>
            <div className="rounded-2xl border border-amber-200 bg-amber-50/60 p-4 shadow-sm">
              <p className="text-xs font-medium text-amber-800">Đến hạn ôn lặp (SRS)</p>
              <p className="mt-1 text-2xl font-extrabold text-amber-800">
                {data.stats.dueForReview}
              </p>
              <p className="mt-0.5 text-xs text-amber-700/80">
                Sẽ tự động ôn ở buổi tới
              </p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <p className="text-xs font-medium text-slate-500">Đánh giá đầu vào</p>
              <p className="mt-1 text-sm font-bold text-slate-800">
                {data.progress.placementStatus === "pending"
                  ? "Chờ buổi đầu làm quen"
                  : data.progress.placementStatus === "completed"
                  ? "Đã xếp trình độ"
                  : "Phụ huynh tự chọn Unit"}
              </p>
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
                      ? "Đã bật lại chế độ trò chuyện đánh giá đầu vào cho buổi tới."
                      : "Đã bỏ qua buổi đánh giá đầu vào, học thẳng theo Unit hiện tại."
                  );
                }}
                className="mt-1.5 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:underline disabled:opacity-50"
              >
                <RotateCcw className="h-3 w-3" />
                {data.progress.placementStatus === "pending"
                  ? "Bỏ qua, học thẳng Unit"
                  : "Đánh giá lại đầu vào"}
              </button>
            </div>
          </div>

          {data.progress.placementNote && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-indigo-200 bg-indigo-50/70 px-4 py-3 text-xs text-indigo-950">
              <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
              <div>
                <span className="font-bold">Nhận xét đánh giá đầu vào của AI: </span>
                {data.progress.placementNote}
              </div>
            </div>
          )}

          {/* Parent Custom Priority Words */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-bold text-slate-900">
              Từ vựng riêng phụ huynh thêm (ưu tiên dạy trước)
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Nhập từ vựng bài học trên lớp của {selectedAccount?.name || "bé"} — AI sẽ ưu tiên lồng ghép các từ này trước trong các buổi nói chuyện tiếp theo.
            </p>

            <form
              onSubmit={handleAddCustomWord}
              className="mt-3 flex flex-col gap-2 sm:flex-row"
            >
              <input
                type="text"
                value={customWord}
                onChange={(e) => setCustomWord(e.target.value)}
                placeholder="Từ / cụm từ tiếng Anh (VD: butterfly, field trip)"
                className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-sm outline-none focus:border-indigo-400"
              />
              <input
                type="text"
                value={customMeaning}
                onChange={(e) => setCustomMeaning(e.target.value)}
                placeholder="Nghĩa tiếng Việt (tùy chọn)"
                className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2 text-sm outline-none focus:border-indigo-400"
              />
              <button
                type="submit"
                disabled={busy || !customWord.trim()}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-bold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
              >
                <Plus className="h-4 w-4" /> Thêm từ
              </button>
            </form>

            {data.progress.customWords.length > 0 && (
              <div className="mt-4 flex flex-wrap gap-2">
                {data.progress.customWords.map((cw) => {
                  const st = data.progress.wordStates[cw.id]?.status ?? "new";
                  const badge = STATUS_BADGE[st];
                  return (
                    <div
                      key={cw.id}
                      className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50/80 px-3 py-1.5 text-xs"
                    >
                      <span className="font-bold text-slate-800">{cw.word}</span>
                      {cw.viMeaning && (
                        <span className="text-slate-500">({cw.viMeaning})</span>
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
                        className={`rounded-lg border px-2 py-0.5 text-[11px] font-semibold transition ${badge.className}`}
                        title="Bấm để đổi trạng thái (Mới → Đang học → Đã thuộc)"
                      >
                        {badge.label}
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void patchVocab(
                            { action: "remove_custom_word", wordId: cw.id },
                            `Đã xóa từ "${cw.word}".`
                          )
                        }
                        className="text-slate-400 hover:text-rose-600"
                        title="Xóa từ này"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Units Roadmap */}
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900">
                Danh sách Unit theo nhóm tuổi ({selectedAccount?.ageGroup})
              </h3>
              <span className="text-xs text-slate-500">
                Bấm vào nhãn từng từ để đổi trạng thái: Mới → Đang học → Đã thuộc
              </span>
            </div>

            {data.units.map((unit) => {
              const isCurrent = unit.id === data.progress.currentUnitId;
              const masteredCount = unit.words.filter(
                (w) => data.progress.wordStates[w.id]?.status === "mastered"
              ).length;
              const pct = Math.round(
                (masteredCount / Math.max(1, unit.words.length)) * 100
              );

              return (
                <div
                  key={unit.id}
                  className={`rounded-2xl border p-5 shadow-sm transition ${
                    isCurrent
                      ? "border-indigo-300 bg-white ring-2 ring-indigo-100"
                      : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h4 className="text-sm font-bold text-slate-900">
                          {unit.title}
                        </h4>
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
                          {unit.themeVi}
                        </span>
                        {isCurrent && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
                            <Clock className="h-3 w-3" /> Đang học
                          </span>
                        )}
                        {pct >= 80 && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-bold text-emerald-700">
                            <CheckCircle2 className="h-3 w-3" /> Hoàn thành ({pct}%)
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        Nguồn chuẩn: <strong className="text-slate-700">{unit.sourceStandard}</strong> · {masteredCount}/{unit.words.length} từ đã thuộc
                      </p>
                    </div>

                    {!isCurrent && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void patchVocab(
                            { action: "set_unit", unitId: unit.id },
                            `Đã chuyển lộ trình sang ${unit.title}.`
                          )
                        }
                        className="rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                      >
                        Chuyển sang Unit này
                      </button>
                    )}
                  </div>

                  <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {unit.words.map((w) => {
                      const wp = data.progress.wordStates[w.id];
                      const st: VocabWordStatus = wp?.status ?? "new";
                      const badge = STATUS_BADGE[st];
                      return (
                        <div
                          key={w.id}
                          className="flex items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50/70 px-3 py-2"
                        >
                          <div className="min-w-0">
                            <p className="truncate text-xs font-bold text-slate-800">
                              {w.word}
                            </p>
                            <p className="truncate text-[11px] text-slate-500">
                              {w.viMeaning}
                            </p>
                          </div>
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
                            className={`shrink-0 rounded-lg border px-2 py-1 text-[11px] font-semibold transition ${badge.className}`}
                            title="Bấm để đổi trạng thái từ"
                          >
                            {badge.label}
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      ) : null}
    </div>
  );
}
