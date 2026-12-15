"use client";

import React, { useState } from "react";
import { Sparkles, CheckCircle2, Languages, X, BookOpen } from "lucide-react";
import type { SessionSummary, VocabOutcomeKind } from "@/lib/types";

const OUTCOME_BADGE: Record<
  VocabOutcomeKind,
  { label: string; className: string }
> = {
  used_independently: {
    label: "Tự dùng được",
    className: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
  repeated: {
    label: "Đã nhắc lại",
    className: "bg-sky-100 text-sky-800 border-sky-200",
  },
  needs_pronunciation: {
    label: "Cần luyện phát âm",
    className: "bg-amber-100 text-amber-800 border-amber-300",
  },
  heard: {
    label: "Đã nghe quen",
    className: "bg-slate-100 text-slate-700 border-slate-200",
  },
};

interface SessionSummaryCardProps {
  summary: SessionSummary;
  onClose: () => void;
}

export function SessionSummaryCard({
  summary,
  onClose,
}: SessionSummaryCardProps) {
  const [viText, setViText] = useState<string | null>(null);
  const [translating, setTranslating] = useState(false);

  async function handleTranslate() {
    if (viText) {
      setViText(null);
      return;
    }
    setTranslating(true);
    try {
      const combined = [
        ...summary.greatJob,
        ...summary.tipsAndNewWords,
      ].join("\n• ");
      const res = await fetch("/api/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: combined }),
      });
      if (res.ok) {
        const data = (await res.json()) as { translation?: string };
        setViText(data.translation || "");
      }
    } finally {
      setTranslating(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-[100] flex items-end justify-center bg-slate-900/60 px-0 pt-10 sm:items-center sm:p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[85vh] max-h-[85dvh] w-full max-w-lg flex-col overflow-hidden rounded-t-3xl border border-slate-200 bg-white shadow-2xl sm:rounded-3xl">
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-slate-100 p-5 sm:p-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-600">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-slate-900">
                Session Takeaways
              </h2>
              <p className="text-xs text-slate-500">
                Saved to your daily English log
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-xl p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            aria-label="Close summary"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-5 sm:p-6">
          {summary.greatJob.length > 0 && (
            <div className="rounded-2xl bg-emerald-50/80 p-4">
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-bold text-emerald-800">
                <CheckCircle2 className="h-4 w-4" /> Great Job Today!
              </h3>
              <ul className="space-y-1.5 text-sm text-emerald-950">
                {summary.greatJob.map((item, i) => (
                  <li key={i}>• {item}</li>
                ))}
              </ul>
            </div>
          )}

          {summary.tipsAndNewWords.length > 0 && (
            <div className="rounded-2xl bg-indigo-50/80 p-4">
              <h3 className="mb-2 text-sm font-bold text-indigo-900">
                New Words &amp; Natural Tips
              </h3>
              <ul className="space-y-1.5 text-sm text-indigo-950">
                {summary.tipsAndNewWords.map((item, i) => (
                  <li key={i}>• {item}</li>
                ))}
              </ul>
            </div>
          )}

          {((summary.vocabPracticed && summary.vocabPracticed.length > 0) ||
            summary.unitProgressNote) && (
            <div className="rounded-2xl border border-sky-200/80 bg-sky-50/70 p-4">
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-bold text-sky-900">
                <BookOpen className="h-4 w-4" /> Từ vựng theo lộ trình hôm nay
              </h3>
              {summary.unitProgressNote && (
                <p className="mb-2 text-xs font-medium text-sky-800">
                  {summary.unitProgressNote}
                </p>
              )}
              {summary.vocabPracticed && summary.vocabPracticed.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {summary.vocabPracticed.map((item, i) => {
                    const badge = OUTCOME_BADGE[item.outcome];
                    return (
                      <span
                        key={`${item.wordId}-${i}`}
                        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${badge.className}`}
                      >
                        <span>{item.word}</span>
                        <span className="text-[10px] opacity-80">
                          · {badge.label}
                        </span>
                      </span>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {((summary.pronunciationFeedbackVi &&
            summary.pronunciationFeedbackVi.length > 0) ||
            summary.homePlayTipVi) && (
            <div className="rounded-2xl border border-amber-200/80 bg-amber-50/75 p-4">
              <h3 className="mb-2 text-sm font-bold text-amber-900">
                Phát âm &amp; Gợi ý chơi cùng con ngoài đời
              </h3>
              {summary.pronunciationFeedbackVi &&
                summary.pronunciationFeedbackVi.length > 0 && (
                  <ul className="space-y-1.5 text-sm text-amber-950">
                    {summary.pronunciationFeedbackVi.map((item, i) => (
                      <li key={i}>• {item}</li>
                    ))}
                  </ul>
                )}
              {summary.homePlayTipVi && (
                <p className="mt-2.5 rounded-xl bg-white/80 px-3 py-2 text-xs font-medium leading-relaxed text-amber-950">
                  🎯 <strong>Trò chơi 2 phút sau buổi học:</strong>{" "}
                  {summary.homePlayTipVi}
                </p>
              )}
            </div>
          )}

          {viText && (
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950 whitespace-pre-line">
              <p className="mb-1 text-xs font-bold uppercase tracking-wide text-amber-700">
                Vietnamese Translation
              </p>
              {viText}
            </div>
          )}
        </div>

        <div className="flex shrink-0 items-center justify-between gap-3 border-t border-slate-100 bg-slate-50/70 px-5 py-4 sm:px-6">
          <button
            onClick={handleTranslate}
            disabled={translating}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            <Languages className="h-4 w-4" />
            {translating
              ? "Translating..."
              : viText
              ? "Hide VI"
              : "Translate to VI"}
          </button>

          <button
            onClick={onClose}
            className="rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-indigo-700"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
