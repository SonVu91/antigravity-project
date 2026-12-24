"use client";

import React, { useEffect, useState } from "react";
import {
  Clock,
  History,
  MessageSquare,
  Sparkles,
  X,
  RefreshCw,
} from "lucide-react";
import { AVATARS } from "@/lib/avatars";
import type { SessionRecord } from "@/lib/types";

interface SessionHistoryModalProps {
  open: boolean;
  onClose: () => void;
  accountName: string;
}

function formatDuration(sec: number): string {
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  if (mins <= 0) return `${rem} giây`;
  return `${mins} phút ${rem} giây`;
}

function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

export function SessionHistoryModal({
  open,
  onClose,
  accountName,
}: SessionHistoryModalProps) {
  const [sessions, setSessions] = useState<SessionRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSessions = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/sessions", { cache: "no-store" });
      if (!res.ok) {
        throw new Error("Không thể tải lịch sử buổi học.");
      }
      const data = (await res.json()) as { sessions?: SessionRecord[] };
      setSessions(Array.isArray(data.sessions) ? data.sessions : []);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể tải lịch sử buổi học."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) {
      void loadSessions();
    }
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Lịch sử hội thoại"
    >
      <div className="flex max-h-[86vh] w-full max-w-2xl flex-col overflow-hidden rounded-3xl border border-white/70 bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-100 bg-gradient-to-r from-indigo-50 via-white to-sky-50 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-2xl bg-indigo-600 text-white shadow-sm">
              <History className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Lịch sử hội thoại · {accountName}
              </h2>
              <p className="text-xs text-slate-500">
                {sessions.length > 0
                  ? `${sessions.length} buổi học gần nhất đã được lưu an toàn`
                  : "Xem lại toàn bộ hội thoại & nhận xét sau mỗi buổi học"}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void loadSessions()}
              disabled={loading}
              className="rounded-full p-2 text-slate-500 transition hover:bg-slate-100 hover:text-indigo-600 disabled:opacity-50"
              title="Tải lại lịch sử"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-full p-2 text-slate-500 transition hover:bg-slate-100 hover:text-slate-900"
              aria-label="Đóng"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {loading && sessions.length === 0 && (
            <div className="py-12 text-center text-sm text-slate-500">
              Đang tải lịch sử hội thoại…
            </div>
          )}

          {error && (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              {error}
            </div>
          )}

          {!loading && !error && sessions.length === 0 && (
            <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50/70 px-6 py-12 text-center">
              <MessageSquare className="mx-auto mb-2.5 h-8 w-8 text-slate-300" />
              <p className="text-sm font-semibold text-slate-700">
                Chưa có buổi hội thoại nào được lưu
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Sau khi nói chuyện và kết thúc cuộc gọi, lịch sử &amp; tóm tắt sẽ tự động hiển thị tại đây.
              </p>
            </div>
          )}

          {sessions.map((sess) => {
            const av = AVATARS[sess.avatarId];
            return (
              <div
                key={sess.id}
                className="rounded-2xl border border-slate-200/80 bg-slate-50/60 p-4 transition hover:border-indigo-200 hover:bg-white"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    {av?.imagePath && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={av.imagePath}
                        alt={av.name}
                        className="h-9 w-9 rounded-full object-cover ring-2 ring-white shadow-xs"
                      />
                    )}
                    <div>
                      <p className="text-sm font-bold text-slate-900">
                        {av?.name ?? sess.avatarId}
                        {sess.topicSelected ? ` · ${sess.topicSelected}` : ""}
                      </p>
                      <p className="flex items-center gap-2 text-xs text-slate-500">
                        <span>{formatDateTime(sess.startedAt)}</span>
                        <span>•</span>
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {formatDuration(sess.durationSec)}
                        </span>
                        <span>•</span>
                        <span>{sess.transcript.length} lượt nói</span>
                      </p>
                    </div>
                  </div>
                </div>

                {sess.summary && (
                  <div className="mt-3 space-y-1 rounded-xl bg-indigo-50/70 px-3.5 py-2.5 text-xs text-slate-700">
                    {sess.summary.greatJob?.length > 0 && (
                      <p className="font-semibold text-indigo-800">
                        <Sparkles className="mr-1 inline h-3.5 w-3.5" />
                        {sess.summary.greatJob.join(" · ")}
                      </p>
                    )}
                    {sess.summary.tipsAndNewWords?.length > 0 && (
                      <p className="text-slate-600">
                        <span className="font-semibold">Từ mới &amp; gợi ý:</span>{" "}
                        {sess.summary.tipsAndNewWords.join(" · ")}
                      </p>
                    )}
                    {sess.summary.shortMemoryNote && (
                      <p className="text-slate-500 italic">
                        Ghi chú: {sess.summary.shortMemoryNote}
                      </p>
                    )}
                  </div>
                )}

                {sess.transcript.length > 0 && (
                  <details className="mt-3">
                    <summary className="cursor-pointer text-xs font-semibold text-indigo-600 hover:text-indigo-700">
                      Xem chi tiết hội thoại ({sess.transcript.length} câu)
                    </summary>
                    <div className="mt-2 max-h-56 space-y-1.5 overflow-y-auto rounded-xl border border-slate-200/70 bg-white p-3 text-xs">
                      {sess.transcript.map((turn, idx) => (
                        <div
                          key={`${sess.id}-${idx}`}
                          className={`flex flex-col ${
                            turn.role === "user" ? "items-end" : "items-start"
                          }`}
                        >
                          <div
                            className={`max-w-[85%] rounded-2xl px-3 py-1.5 ${
                              turn.role === "user"
                                ? "bg-indigo-600 text-white"
                                : "bg-slate-100 text-slate-800"
                            }`}
                          >
                            <span className="font-bold">
                              {turn.role === "user" ? "Bé" : av?.name ?? "AI"}:{" "}
                            </span>
                            {turn.text}
                          </div>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
