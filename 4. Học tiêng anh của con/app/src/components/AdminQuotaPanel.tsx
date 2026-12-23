"use client";

import React, { useState } from "react";
import { Gauge, Save, Sparkles, SlidersHorizontal } from "lucide-react";
import {
  DEFAULT_ACCOUNT_QUOTA,
  formatEstimatedCostVnd,
  normalizeQuotaConfig,
} from "@/lib/quota";
import type {
  Account,
  AccountBillingMode,
  AccountQuotaConfig,
  AccountQuotaUsageSnapshot,
  PaidExhaustedAction,
} from "@/lib/types";

interface AdminQuotaPanelProps {
  account: Account;
  usage?: AccountQuotaUsageSnapshot;
  paidTierAvailable: boolean;
  onUpdated: () => Promise<void>;
  onFeedback: (type: "success" | "warning" | "error", text: string) => void;
}

function fmtMin(seconds: number): string {
  const mins = Math.round((seconds / 60) * 10) / 10;
  return Number.isInteger(mins) ? `${mins}` : mins.toFixed(1);
}

export function AdminQuotaPanel({
  account,
  usage,
  paidTierAvailable,
  onUpdated,
  onFeedback,
}: AdminQuotaPanelProps) {
  const quota = normalizeQuotaConfig(account.quota ?? DEFAULT_ACCOUNT_QUOTA);
  const mode: AccountBillingMode = account.billingMode ?? "free_only";

  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [draftMode, setDraftMode] = useState<AccountBillingMode>(mode);
  const [draftQuota, setDraftQuota] = useState<AccountQuotaConfig>(quota);

  const paidUsedTodayMin = (usage?.paidSecondsToday ?? 0) / 60;
  const paidUsedMonthMin = (usage?.paidSecondsMonth ?? 0) / 60;
  const freeUsedToday = usage?.freeSessionsToday ?? 0;
  const costUsd = usage?.estimatedCostUsdMonth ?? 0;

  const dailyPct =
    quota.paidDailyMinutes > 0
      ? Math.min(100, (paidUsedTodayMin / quota.paidDailyMinutes) * 100)
      : 0;
  const monthPct =
    quota.paidMonthlyMinutes > 0
      ? Math.min(100, (paidUsedMonthMin / quota.paidMonthlyMinutes) * 100)
      : 0;

  async function handleSave() {
    setSaving(true);
    try {
      const res = await fetch(`/api/admin/accounts/${account.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          billingMode: draftMode,
          quota: draftQuota,
        }),
      });
      if (!res.ok) {
        onFeedback("error", "Không thể lưu cài đặt hạn mức.");
        return;
      }
      await onUpdated();
      setOpen(false);
      onFeedback("success", `Đã cập nhật gói & hạn mức cho "${account.name}".`);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mt-3 w-full rounded-xl border border-slate-100 bg-slate-50/70 p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold ${
              mode === "free_only"
                ? "bg-emerald-100 text-emerald-700"
                : mode === "paid_preferred"
                ? "bg-amber-100 text-amber-800"
                : "bg-indigo-100 text-indigo-700"
            }`}
          >
            {mode === "free_only" ? (
              <Gauge className="h-3 w-3" />
            ) : (
              <Sparkles className="h-3 w-3" />
            )}
            {mode === "free_only"
              ? "Chỉ Miễn phí"
              : mode === "paid_preferred"
              ? "Ưu tiên Trả phí"
              : "Tự chọn Free/Paid"}
          </span>

          <span className="text-slate-600">
            Free hôm nay: <strong>{freeUsedToday}/{quota.freeDailySessionsLimit}</strong> buổi
          </span>

          {(mode !== "free_only" || paidUsedMonthMin > 0) && (
            <>
              <span className="text-slate-600">
                Paid hôm nay: <strong>{fmtMin(usage?.paidSecondsToday ?? 0)}/{quota.paidDailyMinutes}</strong> phút
              </span>
              <span className="text-slate-600">
                Tháng này: <strong>{fmtMin(usage?.paidSecondsMonth ?? 0)}/{quota.paidMonthlyMinutes}</strong> phút
              </span>
              <span className="rounded-full bg-white px-2 py-0.5 font-semibold text-slate-700 ring-1 ring-slate-200">
                Ước tính: ${costUsd.toFixed(2)} (~{formatEstimatedCostVnd(costUsd)})
              </span>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => {
            if (!open) {
              setDraftMode(mode);
              setDraftQuota(quota);
            }
            setOpen((v) => !v);
          }}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-100"
        >
          <SlidersHorizontal className="h-3 w-3" />
          {open ? "Đóng" : "Chỉnh hạn mức"}
        </button>
      </div>

      {mode !== "free_only" && (
        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
          <div>
            <div className="mb-0.5 flex justify-between text-[11px] text-slate-500">
              <span>Paid hôm nay</span>
              <span>{Math.round(dailyPct)}%</span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full rounded-full ${dailyPct >= 90 ? "bg-rose-500" : "bg-indigo-500"}`}
                style={{ width: `${dailyPct}%` }}
              />
            </div>
          </div>
          <div>
            <div className="mb-0.5 flex justify-between text-[11px] text-slate-500">
              <span>Paid tháng này</span>
              <span>{Math.round(monthPct)}%</span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full rounded-full ${monthPct >= 90 ? "bg-rose-500" : "bg-emerald-500"}`}
                style={{ width: `${monthPct}%` }}
              />
            </div>
          </div>
        </div>
      )}

      {open && (
        <div className="mt-3 space-y-3 border-t border-slate-200 pt-3">
          {!paidTierAvailable && (
            <p className="rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-800">
              Chưa cấu hình <code>GEMINI_PAID_API_KEY</code> trên server — hệ thống sẽ tự động dùng bản Miễn phí.
            </p>
          )}
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            <label className="block">
              <span className="mb-1 block font-semibold text-slate-700">Chế độ gói</span>
              <select
                value={draftMode}
                onChange={(e) => setDraftMode(e.target.value as AccountBillingMode)}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="free_only">Chỉ Miễn phí (Free)</option>
                <option value="user_choice">Người học tự chọn (Free / Paid)</option>
                <option value="paid_preferred">Ưu tiên Trả phí (Paid)</option>
              </select>
            </label>

            <label className="block">
              <span className="mb-1 block font-semibold text-slate-700">Phút Paid / ngày</span>
              <input
                type="number"
                min={0}
                max={600}
                value={draftQuota.paidDailyMinutes}
                onChange={(e) =>
                  setDraftQuota((q) => ({ ...q, paidDailyMinutes: Number(e.target.value) }))
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              />
            </label>

            <label className="block">
              <span className="mb-1 block font-semibold text-slate-700">Phút Paid / tháng</span>
              <input
                type="number"
                min={0}
                max={10000}
                value={draftQuota.paidMonthlyMinutes}
                onChange={(e) =>
                  setDraftQuota((q) => ({ ...q, paidMonthlyMinutes: Number(e.target.value) }))
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              />
            </label>

            <label className="block">
              <span className="mb-1 block font-semibold text-slate-700">Tối đa mỗi buổi (phút)</span>
              <input
                type="number"
                min={1}
                max={30}
                value={draftQuota.maxSessionMinutes}
                onChange={(e) =>
                  setDraftQuota((q) => ({ ...q, maxSessionMinutes: Number(e.target.value) }))
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              />
            </label>

            <label className="block">
              <span className="mb-1 block font-semibold text-slate-700">Số buổi Free / ngày</span>
              <input
                type="number"
                min={1}
                max={50}
                value={draftQuota.freeDailySessionsLimit}
                onChange={(e) =>
                  setDraftQuota((q) => ({ ...q, freeDailySessionsLimit: Number(e.target.value) }))
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              />
            </label>

            <label className="block">
              <span className="mb-1 block font-semibold text-slate-700">Khi hết phút Paid</span>
              <select
                value={draftQuota.whenPaidExhausted}
                onChange={(e) =>
                  setDraftQuota((q) => ({
                    ...q,
                    whenPaidExhausted: e.target.value as PaidExhaustedAction,
                  }))
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="fallback_free">Tự chuyển sang Miễn phí</option>
                <option value="block">Tạm khóa học tiếp</option>
              </select>
            </label>
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSave()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? "Đang lưu..." : "Lưu hạn mức"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
