"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  CheckCircle2,
  XCircle,
  ShieldCheck,
  Mail,
  Copy,
  Check,
  AlertTriangle,
  Loader2,
} from "lucide-react";
import { AGE_GROUPS } from "@/lib/avatars";
import type { AccountStatus, AgeGroup } from "@/lib/types";

interface PendingSummary {
  id: string;
  name: string;
  email: string;
  ageGroup: AgeGroup;
  registerNote?: string;
  status: AccountStatus;
  accessCode: string;
  createdAt?: string;
  approvedAt?: string;
}

function ApproveContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") || "";

  const [loading, setLoading] = useState(true);
  const [account, setAccount] = useState<PendingSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [doneState, setDoneState] = useState<
    null | { type: "approved" | "rejected"; emailSent?: boolean; emailReason?: string; loginUrl?: string }
  >(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!token) {
      setError("Thiếu mã xác nhận trong đường dẫn.");
      setLoading(false);
      return;
    }

    let mounted = true;
    async function load() {
      try {
        const res = await fetch(
          `/api/admin/approve-token?token=${encodeURIComponent(token)}`
        );
        const data = (await res.json()) as {
          account?: PendingSummary;
          error?: string;
        };
        if (!mounted) return;
        if (!res.ok || !data.account) {
          setError(data.error || "Link xác nhận không hợp lệ hoặc đã hết hạn.");
          return;
        }
        setAccount(data.account);
      } catch {
        if (mounted) setError("Lỗi kết nối mạng. Vui lòng thử lại.");
      } finally {
        if (mounted) setLoading(false);
      }
    }
    void load();
    return () => {
      mounted = false;
    };
  }, [token]);

  async function handleAction(action: "approve" | "reject") {
    if (!token) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch("/api/admin/approve-token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, action }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        rejected?: boolean;
        account?: PendingSummary;
        emailResult?: { sent: boolean; reason?: string };
        loginUrl?: string;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        setError(data.error || "Không thể xử lý yêu cầu.");
        return;
      }
      if (data.rejected) {
        setDoneState({ type: "rejected" });
      } else if (data.account) {
        setAccount(data.account);
        setDoneState({
          type: "approved",
          emailSent: data.emailResult?.sent,
          emailReason: data.emailResult?.reason,
          loginUrl: data.loginUrl,
        });
      }
    } catch {
      setError("Lỗi kết nối mạng. Vui lòng thử lại.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCopyCode(code: string) {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  const ageLabel =
    AGE_GROUPS.find((g) => g.id === account?.ageGroup)?.label ??
    account?.ageGroup ??
    "";

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-50 via-white to-indigo-50 px-4 py-10">
      <div className="w-full max-w-md rounded-3xl border border-slate-200 bg-white p-7 shadow-xl">
        <div className="mb-5 flex items-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-600">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-lg font-extrabold text-slate-900">
              Xác nhận đăng ký tài khoản
            </h1>
            <p className="text-xs text-slate-500">
              Daily AI English Teacher • Duyệt nhanh 1 chạm
            </p>
          </div>
        </div>

        {loading && (
          <div className="flex items-center justify-center gap-2 py-10 text-sm font-semibold text-slate-500">
            <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
            Đang kiểm tra yêu cầu...
          </div>
        )}

        {!loading && error && (
          <div className="space-y-4">
            <div className="flex items-start gap-2.5 rounded-2xl bg-rose-50 p-4 text-sm text-rose-700">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
              <span>{error}</span>
            </div>
            <Link
              href="/admin"
              className="block w-full rounded-xl bg-slate-900 py-3 text-center text-sm font-bold text-white transition hover:bg-slate-800"
            >
              Mở trang Quản trị (/admin)
            </Link>
          </div>
        )}

        {!loading && !error && doneState?.type === "rejected" && (
          <div className="space-y-4 text-center">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-slate-100 text-slate-600">
              <XCircle className="h-8 w-8" />
            </div>
            <h2 className="text-base font-bold text-slate-900">
              Đã từ chối & xóa yêu cầu đăng ký
            </h2>
            <p className="text-xs text-slate-500">
              Hệ thống không gửi email phản hồi cho người đăng ký.
            </p>
            <Link
              href="/admin"
              className="block w-full rounded-xl bg-indigo-600 py-3 text-center text-sm font-bold text-white transition hover:bg-indigo-700"
            >
              Vào trang Quản trị (/admin)
            </Link>
          </div>
        )}

        {!loading && !error && account && doneState?.type !== "rejected" && (
          <div className="space-y-5">
            <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-sm">
              <div className="flex justify-between py-1">
                <span className="text-slate-500">Tên người học</span>
                <span className="font-bold text-slate-900">{account.name}</span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-500">Email nhận mã</span>
                <span className="font-semibold text-slate-800">
                  {account.email || "(không có)"}
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-500">Nhóm tuổi</span>
                <span className="font-semibold text-slate-800">{ageLabel}</span>
              </div>
              {account.registerNote && (
                <div className="mt-2 border-t border-slate-200 pt-2">
                  <span className="block text-xs text-slate-500">Ghi chú:</span>
                  <span className="text-slate-800">{account.registerNote}</span>
                </div>
              )}
            </div>

            {account.status === "active" || doneState?.type === "approved" ? (
              <div className="space-y-4">
                <div className="flex items-start gap-2.5 rounded-2xl bg-emerald-50 p-4 text-sm text-emerald-800">
                  <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
                  <div>
                    <p className="font-bold">Tài khoản đã được kích hoạt!</p>
                    {doneState?.emailSent === true && (
                      <p className="mt-1 flex items-center gap-1 text-xs">
                        <Mail className="h-3.5 w-3.5" />
                        Đã gửi mã đăng nhập tới {account.email}.
                      </p>
                    )}
                    {doneState?.emailSent === false && (
                      <p className="mt-1 text-xs text-amber-800">
                        Chưa gửi được email tự động ({doneState.emailReason}). Bạn có thể copy mã bên dưới gửi trực tiếp.
                      </p>
                    )}
                  </div>
                </div>

                {account.accessCode && (
                  <div className="flex items-center justify-between rounded-2xl border-2 border-dashed border-indigo-200 bg-indigo-50/70 px-4 py-3">
                    <div>
                      <div className="text-[11px] font-bold uppercase tracking-wider text-indigo-600">
                        Mã đăng nhập
                      </div>
                      <div className="font-mono text-xl font-extrabold tracking-widest text-indigo-900">
                        {account.accessCode}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleCopyCode(account.accessCode)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3 py-2 text-xs font-bold text-indigo-700 shadow-sm hover:bg-indigo-100"
                    >
                      {copied ? (
                        <>
                          <Check className="h-4 w-4 text-emerald-600" />
                          Đã copy
                        </>
                      ) : (
                        <>
                          <Copy className="h-4 w-4" />
                          Copy mã
                        </>
                      )}
                    </button>
                  </div>
                )}

                <Link
                  href="/admin"
                  className="block w-full rounded-xl bg-indigo-600 py-3 text-center text-sm font-bold text-white transition hover:bg-indigo-700"
                >
                  Quản lý tài khoản tại /admin
                </Link>
              </div>
            ) : (
              <div className="space-y-3">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleAction("approve")}
                  className="flex w-full items-center justify-center gap-2 rounded-2xl bg-emerald-600 py-3.5 text-sm font-bold text-white shadow-md transition hover:bg-emerald-700 disabled:opacity-50"
                >
                  <CheckCircle2 className="h-5 w-5" />
                  {submitting
                    ? "Đang duyệt & gửi email..."
                    : "Xác nhận duyệt & Gửi mã qua Email"}
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleAction("reject")}
                  className="flex w-full items-center justify-center gap-2 rounded-2xl border border-rose-200 bg-rose-50 py-3 text-sm font-bold text-rose-700 transition hover:bg-rose-100 disabled:opacity-50"
                >
                  <XCircle className="h-4 w-4" />
                  Từ chối & xóa yêu cầu
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default function ApprovePage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm font-semibold text-slate-500">
          Đang tải...
        </div>
      }
    >
      <ApproveContent />
    </Suspense>
  );
}
