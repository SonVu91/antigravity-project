"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ShieldCheck,
  Users,
  MessageSquareHeart,
  History,
  Plus,
  Copy,
  Check,
  RefreshCw,
  Trash2,
  ArrowLeft,
  HardDrive,
  Lock,
  LogOut,
  Mail,
  CheckCircle2,
  XCircle,
  Search,
  Send,
  Clock,
  BookOpen,
} from "lucide-react";
import { AdminQuotaPanel } from "@/components/AdminQuotaPanel";
import { AdminVocabPanel } from "@/components/AdminVocabPanel";
import {
  AGE_GROUPS,
  GEMINI_VOICES,
  getAvatarsForAgeGroup,
} from "@/lib/avatars";
import type {
  Account,
  AccountQuotaUsageSnapshot,
  AccountStatus,
  AgeGroup,
  AvatarId,
  GeminiVoiceName,
  SessionRecord,
} from "@/lib/types";

type AdminTab = "accounts" | "hints" | "vocab" | "history";
type StatusFilter = "all" | AccountStatus;

interface EmailResultPayload {
  sent: boolean;
  skipped?: boolean;
  reason?: string;
}

function resolveStatus(acc: Account): AccountStatus {
  if (
    acc.status === "pending" ||
    acc.status === "active" ||
    acc.status === "disabled"
  ) {
    return acc.status;
  }
  return acc.active ? "active" : "disabled";
}

export default function AdminPage() {
  const [authenticated, setAuthenticated] = useState<boolean | null>(null);
  const [storageMode, setStorageMode] = useState<string>("local");
  const [hasGeminiKey, setHasGeminiKey] = useState<boolean>(false);
  const [hasPaidGeminiKey, setHasPaidGeminiKey] = useState<boolean>(false);
  const [hasEmailConfig, setHasEmailConfig] = useState<boolean>(false);
  const [usageByAccount, setUsageByAccount] = useState<
    Record<string, AccountQuotaUsageSnapshot>
  >({});
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);

  const [tab, setTab] = useState<AdminTab>("accounts");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [busyAccountId, setBusyAccountId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    type: "success" | "warning" | "error";
    text: string;
  } | null>(null);

  // Create form state
  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newAgeGroup, setNewAgeGroup] = useState<AgeGroup>("9-12");
  const [newAvatar, setNewAvatar] = useState<AvatarId>("teacher_emma");
  const [newVoice, setNewVoice] = useState<string>("");
  const [newInterests, setNewInterests] = useState("");
  const [creating, setCreating] = useState(false);

  // Today's hints state
  const [hintDrafts, setHintDrafts] = useState<Record<string, string>>({});
  const [savingHintId, setSavingHintId] = useState<string | null>(null);

  // History tab state
  const [selectedHistoryAccountId, setSelectedHistoryAccountId] =
    useState<string>("");
  const [sessions, setSessions] = useState<SessionRecord[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(false);

  const showFeedback = useCallback(
    (type: "success" | "warning" | "error", text: string) => {
      setFeedback({ type, text });
    },
    []
  );

  const loadAccounts = useCallback(async () => {
    const res = await fetch("/api/admin/accounts");
    if (res.ok) {
      const data = (await res.json()) as {
        accounts: Account[];
        usageByAccount?: Record<string, AccountQuotaUsageSnapshot>;
        paidTierAvailable?: boolean;
        storageMode: string;
      };
      setAccounts(data.accounts);
      setUsageByAccount(data.usageByAccount ?? {});
      if (typeof data.paidTierAvailable === "boolean") {
        setHasPaidGeminiKey(data.paidTierAvailable);
      }
      setStorageMode(data.storageMode);
      const drafts: Record<string, string> = {};
      for (const acc of data.accounts) {
        drafts[acc.id] = acc.todayHint || "";
      }
      setHintDrafts(drafts);
      if (data.accounts.length > 0 && !selectedHistoryAccountId) {
        const firstActive =
          data.accounts.find((a) => resolveStatus(a) === "active") ??
          data.accounts[0];
        setSelectedHistoryAccountId(firstActive.id);
      }
    }
  }, [selectedHistoryAccountId]);

  useEffect(() => {
    async function checkAuth() {
      const res = await fetch("/api/admin/login");
      if (res.ok) {
        const data = (await res.json()) as {
          authenticated: boolean;
          storageMode: string;
          hasGeminiKey: boolean;
          hasPaidGeminiKey?: boolean;
          hasEmailConfig?: boolean;
        };
        setAuthenticated(data.authenticated);
        setStorageMode(data.storageMode);
        setHasGeminiKey(data.hasGeminiKey);
        setHasPaidGeminiKey(Boolean(data.hasPaidGeminiKey));
        setHasEmailConfig(Boolean(data.hasEmailConfig));
        if (data.authenticated) {
          await loadAccounts();
        }
      } else {
        setAuthenticated(false);
      }
    }
    void checkAuth();
  }, [loadAccounts]);

  useEffect(() => {
    if (!authenticated || tab !== "history" || !selectedHistoryAccountId) {
      return;
    }
    async function fetchHistory() {
      setLoadingSessions(true);
      try {
        const res = await fetch(
          `/api/sessions?accountId=${encodeURIComponent(selectedHistoryAccountId)}`
        );
        if (res.ok) {
          const data = (await res.json()) as { sessions: SessionRecord[] };
          setSessions(data.sessions || []);
        }
      } finally {
        setLoadingSessions(false);
      }
    }
    void fetchHistory();
  }, [authenticated, tab, selectedHistoryAccountId]);

  const counts = useMemo(() => {
    let pending = 0;
    let active = 0;
    let disabled = 0;
    for (const acc of accounts) {
      const s = resolveStatus(acc);
      if (s === "pending") pending += 1;
      else if (s === "active") active += 1;
      else disabled += 1;
    }
    return { all: accounts.length, pending, active, disabled };
  }, [accounts]);

  const filteredAccounts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return accounts
      .filter((acc) => {
        const st = resolveStatus(acc);
        if (statusFilter !== "all" && st !== statusFilter) return false;
        if (!q) return true;
        return (
          acc.name.toLowerCase().includes(q) ||
          (acc.email?.toLowerCase().includes(q) ?? false) ||
          (acc.accessCode?.toLowerCase().includes(q) ?? false) ||
          (acc.registerNote?.toLowerCase().includes(q) ?? false)
        );
      })
      .sort((a, b) => {
        // Pending always rises to top
        const rank = (s: AccountStatus) =>
          s === "pending" ? 0 : s === "active" ? 1 : 2;
        const diff = rank(resolveStatus(a)) - rank(resolveStatus(b));
        if (diff !== 0) return diff;
        return (b.createdAt || "").localeCompare(a.createdAt || "");
      });
  }, [accounts, statusFilter, searchQuery]);

  async function handleAdminLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError(null);
    const res = await fetch("/api/admin/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    });
    if (!res.ok) {
      const data = (await res.json()) as { error?: string };
      setLoginError(data.error || "Mật khẩu không đúng");
      return;
    }
    setAuthenticated(true);
    setPassword("");
    await loadAccounts();
  }

  async function handleAdminLogout() {
    await fetch("/api/admin/logout", { method: "POST" });
    setAuthenticated(false);
  }

  function handleAgeGroupChange(nextAge: AgeGroup) {
    setNewAgeGroup(nextAge);
    const avatars = getAvatarsForAgeGroup(nextAge);
    setNewAvatar(avatars[0].id);
  }

  async function handleCreateAccount(e: React.FormEvent) {
    e.preventDefault();
    if (!newName.trim()) return;
    setCreating(true);
    try {
      const res = await fetch("/api/admin/accounts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newName.trim(),
          email: newEmail.trim() || undefined,
          ageGroup: newAgeGroup,
          defaultAvatar: newAvatar,
          voiceOverride: (newVoice || null) as GeminiVoiceName | null,
          interests: newInterests
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
        }),
      });
      if (res.ok) {
        const data = (await res.json()) as {
          account: Account;
          emailResult?: EmailResultPayload;
        };
        setNewName("");
        setNewEmail("");
        setNewInterests("");
        setNewVoice("");
        await loadAccounts();
        if (data.emailResult?.sent) {
          showFeedback(
            "success",
            `Đã tạo tài khoản ${data.account.name} (${data.account.accessCode}) và gửi mã qua email.`
          );
        } else if (data.account.email && data.emailResult && !data.emailResult.sent) {
          showFeedback(
            "warning",
            `Đã tạo tài khoản ${data.account.name} (${data.account.accessCode}), nhưng chưa gửi được email (${data.emailResult.reason}).`
          );
        } else {
          showFeedback(
            "success",
            `Đã tạo tài khoản ${data.account.name} với mã ${data.account.accessCode}.`
          );
        }
      }
    } finally {
      setCreating(false);
    }
  }

  async function handleApproveAccount(acc: Account) {
    setBusyAccountId(acc.id);
    try {
      const res = await fetch(`/api/admin/accounts/${acc.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "approve" }),
      });
      const data = (await res.json()) as {
        account?: Account;
        emailResult?: EmailResultPayload;
        error?: string;
      };
      if (!res.ok || !data.account) {
        showFeedback("error", data.error || "Không thể duyệt tài khoản.");
        return;
      }
      await loadAccounts();
      if (data.emailResult?.sent) {
        showFeedback(
          "success",
          `Đã duyệt "${data.account.name}" (Mã: ${data.account.accessCode}) và gửi email tới ${data.account.email}.`
        );
      } else {
        showFeedback(
          "warning",
          `Đã duyệt "${data.account.name}" (Mã: ${data.account.accessCode}), nhưng chưa gửi được email (${data.emailResult?.reason || "chưa cấu hình SMTP"}). Hãy copy mã gửi thủ công.`
        );
      }
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleRejectPending(acc: Account) {
    if (!confirm(`Từ chối và xóa yêu cầu đăng ký của "${acc.name}"?`)) return;
    setBusyAccountId(acc.id);
    try {
      await fetch(`/api/admin/accounts/${acc.id}`, { method: "DELETE" });
      await loadAccounts();
      showFeedback(
        "success",
        `Đã từ chối và xóa yêu cầu đăng ký của "${acc.name}" (không gửi email).`
      );
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleResendEmail(acc: Account) {
    setBusyAccountId(acc.id);
    try {
      const res = await fetch(`/api/admin/accounts/${acc.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "resend_email" }),
      });
      const data = (await res.json()) as {
        emailResult?: EmailResultPayload;
        error?: string;
      };
      if (!res.ok) {
        showFeedback("error", data.error || "Không thể gửi lại email.");
        return;
      }
      if (data.emailResult?.sent) {
        showFeedback(
          "success",
          `Đã gửi lại mã đăng nhập (${acc.accessCode}) tới ${acc.email}.`
        );
      } else {
        showFeedback(
          "warning",
          `Chưa gửi được email: ${data.emailResult?.reason || "Kiểm tra cấu hình Gmail SMTP."}`
        );
      }
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleToggleActive(acc: Account) {
    setBusyAccountId(acc.id);
    try {
      const nextActive = !acc.active;
      await fetch(`/api/admin/accounts/${acc.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active: nextActive }),
      });
      await loadAccounts();
      showFeedback(
        "success",
        nextActive
          ? `Đã mở khóa tài khoản "${acc.name}".`
          : `Đã khóa tài khoản "${acc.name}" (phiên đang dùng sẽ bị chặn ngay).`
      );
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleRotateCode(acc: Account) {
    if (
      !confirm(
        `Đổi mã đăng nhập mới cho "${acc.name}"?\nCác thiết bị đang đăng nhập bằng mã cũ sẽ bị đăng xuất ngay lập tức.${
          acc.email ? `\nMã mới cũng sẽ được tự động gửi tới ${acc.email}.` : ""
        }`
      )
    ) {
      return;
    }
    setBusyAccountId(acc.id);
    try {
      const res = await fetch(`/api/admin/accounts/${acc.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "rotate_code" }),
      });
      const data = (await res.json()) as {
        account?: Account;
        emailResult?: EmailResultPayload;
        error?: string;
      };
      if (!res.ok || !data.account) {
        showFeedback("error", data.error || "Không thể đổi mã.");
        return;
      }
      await loadAccounts();
      if (data.emailResult?.sent) {
        showFeedback(
          "success",
          `Đã đổi mã mới cho "${acc.name}" thành ${data.account.accessCode}, đá phiên cũ và gửi email tới ${acc.email}.`
        );
      } else if (acc.email) {
        showFeedback(
          "warning",
          `Đã đổi mã mới cho "${acc.name}" thành ${data.account.accessCode} và đá phiên cũ, nhưng chưa gửi được email (${data.emailResult?.reason || "chưa cấu hình SMTP"}).`
        );
      } else {
        showFeedback(
          "success",
          `Đã đổi mã mới cho "${acc.name}" thành ${data.account.accessCode} và đá phiên cũ.`
        );
      }
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleDeleteAccount(acc: Account) {
    if (!confirm(`Xóa vĩnh viễn tài khoản "${acc.name}"?`)) return;
    setBusyAccountId(acc.id);
    try {
      await fetch(`/api/admin/accounts/${acc.id}`, { method: "DELETE" });
      await loadAccounts();
      showFeedback("success", `Đã xóa tài khoản "${acc.name}".`);
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleSaveHint(accountId: string) {
    setSavingHintId(accountId);
    try {
      await fetch(`/api/admin/accounts/${accountId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ todayHint: hintDrafts[accountId] ?? "" }),
      });
      await loadAccounts();
    } finally {
      setSavingHintId(null);
    }
  }

  function handleCopyCode(acc: Account) {
    void navigator.clipboard.writeText(acc.accessCode);
    setCopiedId(acc.id);
    setTimeout(() => setCopiedId(null), 1800);
  }

  if (authenticated === null) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
        Đang tải trang Quản trị...
      </div>
    );
  }

  if (!authenticated) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-sm rounded-3xl border border-slate-200 bg-white p-8 shadow-lg">
          <div className="mb-6 flex flex-col items-center text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-600">
              <Lock className="h-6 w-6" />
            </div>
            <h1 className="text-xl font-bold text-slate-900">
              Parent &amp; Admin Portal
            </h1>
            <p className="mt-1 text-xs text-slate-500">
              Duyệt đăng ký, quản lý mã đăng nhập, chủ đề hôm nay và lịch sử học.
            </p>
          </div>

          <form onSubmit={handleAdminLogin} className="space-y-4">
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Mật khẩu quản trị (ADMIN_PASSWORD)"
              className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm outline-none focus:border-indigo-500"
            />
            {loginError && (
              <p className="text-center text-xs font-semibold text-rose-600">
                {loginError}
              </p>
            )}
            <button
              type="submit"
              className="w-full rounded-xl bg-indigo-600 py-3 text-sm font-bold text-white hover:bg-indigo-700"
            >
              Đăng nhập Quản trị
            </button>
          </form>

          <div className="mt-5 text-center">
            <Link
              href="/"
              className="inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-indigo-600"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Quay lại ứng dụng học
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const availableAvatarsForForm = getAvatarsForAgeGroup(newAgeGroup);
  const activeAccountsForTabs = accounts.filter(
    (a) => resolveStatus(a) !== "pending"
  );

  return (
    <div className="min-h-screen bg-slate-50 pb-16">
      {/* Header */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-slate-900">
                Parent &amp; Admin Portal
              </h1>
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span className="inline-flex items-center gap-1">
                  <HardDrive className="h-3.5 w-3.5" />
                  Storage:{" "}
                  <strong className="text-slate-700">
                    {storageMode === "google-drive"
                      ? "Google Drive"
                      : "Local Dev (.local-data)"}
                  </strong>
                </span>
                <span className="hidden sm:inline">·</span>
                <span>
                  Gemini API:{" "}
                  <strong
                    className={
                      hasGeminiKey ? "text-emerald-600" : "text-amber-600"
                    }
                  >
                    {hasGeminiKey ? "Connected" : "Not Set"}
                  </strong>
                </span>
                <span className="hidden sm:inline">·</span>
                <span className="inline-flex items-center gap-1">
                  <Mail className="h-3.5 w-3.5" />
                  Gmail SMTP:{" "}
                  <strong
                    className={
                      hasEmailConfig ? "text-emerald-600" : "text-amber-600"
                    }
                  >
                    {hasEmailConfig ? "Connected" : "Not Set"}
                  </strong>
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <ArrowLeft className="h-4 w-4" /> Learner App
            </Link>
            <button
              onClick={handleAdminLogout}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-rose-50 hover:text-rose-600"
            >
              <LogOut className="h-4 w-4" /> Sign Out
            </button>
          </div>
        </div>

        {/* Tabs */}
        <div className="mx-auto flex max-w-5xl gap-2 overflow-x-auto px-4 sm:px-6">
          {(
            [
              {
                id: "accounts",
                label: "Quản lý tài khoản",
                icon: Users,
                badge: counts.pending > 0 ? counts.pending : null,
              },
              {
                id: "hints",
                label: "Gợi ý hôm nay",
                icon: MessageSquareHeart,
                badge: null,
              },
              {
                id: "vocab",
                label: "Lộ trình từ vựng",
                icon: BookOpen,
                badge: null,
              },
              {
                id: "history",
                label: "Lịch sử học",
                icon: History,
                badge: null,
              },
            ] as const
          ).map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-2 border-b-2 px-4 py-3 text-sm font-semibold transition ${
                  active
                    ? "border-indigo-600 text-indigo-600"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                <Icon className="h-4 w-4" />
                {item.label}
                {item.badge !== null && (
                  <span className="rounded-full bg-amber-500 px-2 py-0.5 text-[11px] font-bold text-white">
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 pt-6 sm:px-6">
        {feedback && (
          <div
            className={`mb-5 flex items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-sm font-medium ${
              feedback.type === "success"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : feedback.type === "warning"
                  ? "border-amber-200 bg-amber-50 text-amber-900"
                  : "border-rose-200 bg-rose-50 text-rose-800"
            }`}
          >
            <span>{feedback.text}</span>
            <button
              type="button"
              onClick={() => setFeedback(null)}
              className="text-xs font-bold opacity-70 hover:opacity-100"
            >
              Đóng
            </button>
          </div>
        )}

        {/* TAB 1: Accounts & Access Codes */}
        {tab === "accounts" && (
          <div className="space-y-6">
            {/* Status Filter Pills + Search */}
            <div className="flex flex-col justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:flex-row sm:items-center">
              <div className="flex flex-wrap gap-2">
                {(
                  [
                    { id: "all", label: "Tất cả", count: counts.all },
                    { id: "pending", label: "Chờ duyệt", count: counts.pending },
                    {
                      id: "active",
                      label: "Đang hoạt động",
                      count: counts.active,
                    },
                    { id: "disabled", label: "Đã khóa", count: counts.disabled },
                  ] as const
                ).map((pill) => {
                  const selected = statusFilter === pill.id;
                  return (
                    <button
                      key={pill.id}
                      type="button"
                      onClick={() => setStatusFilter(pill.id)}
                      className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold transition ${
                        selected
                          ? pill.id === "pending"
                            ? "bg-amber-500 text-white"
                            : "bg-indigo-600 text-white"
                          : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                      }`}
                    >
                      {pill.label}
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[11px] ${
                          selected
                            ? "bg-white/25 text-white"
                            : pill.id === "pending" && pill.count > 0
                              ? "bg-amber-500 text-white"
                              : "bg-white text-slate-700"
                        }`}
                      >
                        {pill.count}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div className="relative w-full sm:w-64">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Tìm tên, email, mã..."
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-xs outline-none focus:border-indigo-500 focus:bg-white"
                />
              </div>
            </div>

            {/* Account List */}
            <div className="space-y-3">
              {filteredAccounts.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
                  Không có tài khoản nào trong mục này.
                </div>
              ) : (
                filteredAccounts.map((acc) => {
                  const status = resolveStatus(acc);
                  const isBusy = busyAccountId === acc.id;

                  if (status === "pending") {
                    return (
                      <div
                        key={acc.id}
                        className="flex flex-col justify-between gap-4 rounded-2xl border-2 border-amber-200 bg-amber-50/40 p-5 shadow-xs sm:flex-row sm:items-center"
                      >
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="inline-flex items-center gap-1 rounded-full bg-amber-500 px-2.5 py-0.5 text-xs font-bold text-white">
                              <Clock className="h-3 w-3" />
                              Chờ duyệt
                            </span>
                            <h3 className="text-base font-bold text-slate-900">
                              {acc.name}
                            </h3>
                            <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                              {acc.ageGroup} tuổi
                            </span>
                          </div>
                          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600">
                            {acc.email && (
                              <span className="inline-flex items-center gap-1 font-medium">
                                <Mail className="h-3.5 w-3.5 text-slate-400" />
                                {acc.email}
                              </span>
                            )}
                            {acc.createdAt && (
                              <span className="text-slate-400">
                                Đăng ký lúc{" "}
                                {new Date(acc.createdAt).toLocaleString("vi-VN")}
                              </span>
                            )}
                          </div>
                          {acc.registerNote && (
                            <p className="mt-1.5 rounded-lg bg-white/80 px-3 py-1.5 text-xs text-slate-700">
                              <strong>Ghi chú:</strong> {acc.registerNote}
                            </p>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleApproveAccount(acc)}
                            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white shadow-xs transition hover:bg-emerald-700 disabled:opacity-50"
                          >
                            <CheckCircle2 className="h-4 w-4" />
                            Duyệt &amp; Gửi mã
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleRejectPending(acc)}
                            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-white px-3.5 py-2 text-xs font-bold text-rose-700 transition hover:bg-rose-50 disabled:opacity-50"
                          >
                            <XCircle className="h-4 w-4" />
                            Từ chối
                          </button>
                        </div>
                      </div>
                    );
                  }

                  return (
                    <div
                      key={acc.id}
                      className={`rounded-2xl border p-5 shadow-xs ${
                        status === "disabled"
                          ? "border-slate-200 bg-slate-50/80 opacity-85"
                          : "border-slate-200 bg-white"
                      }`}
                    >
                      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-base font-bold text-slate-900">
                            {acc.name}
                          </h3>
                          <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                            {acc.ageGroup} tuổi
                          </span>
                          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                            Avatar: {acc.defaultAvatar}
                          </span>
                          {status === "active" ? (
                            <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
                              Đang hoạt động
                            </span>
                          ) : (
                            <span className="rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-semibold text-rose-700">
                              Đã khóa
                            </span>
                          )}
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                          {acc.email && (
                            <span className="inline-flex items-center gap-1">
                              <Mail className="h-3.5 w-3.5 text-slate-400" />
                              {acc.email}
                            </span>
                          )}
                          {acc.registerNote && (
                            <span>Ghi chú: {acc.registerNote}</span>
                          )}
                          {acc.interests.length > 0 && (
                            <span>Sở thích: {acc.interests.join(", ")}</span>
                          )}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <div className="inline-flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3 py-1.5 font-mono text-sm font-bold text-indigo-800">
                          <span>{acc.accessCode}</span>
                          <button
                            type="button"
                            onClick={() => handleCopyCode(acc)}
                            className="text-indigo-600 hover:text-indigo-900"
                            title="Copy mã đăng nhập"
                          >
                            {copiedId === acc.id ? (
                              <Check className="h-4 w-4 text-emerald-600" />
                            ) : (
                              <Copy className="h-4 w-4" />
                            )}
                          </button>
                        </div>

                        {acc.email && status === "active" && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleResendEmail(acc)}
                            className="inline-flex items-center gap-1 rounded-xl border border-indigo-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
                            title="Gửi lại email mã đăng nhập"
                          >
                            <Send className="h-3.5 w-3.5" />
                            Gửi lại mã
                          </button>
                        )}

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleRotateCode(acc)}
                          className="rounded-xl border border-slate-200 p-2 text-slate-500 hover:bg-slate-50 hover:text-slate-800 disabled:opacity-50"
                          title="Đổi mã mới & đăng xuất phiên cũ"
                        >
                          <RefreshCw className="h-4 w-4" />
                        </button>

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleToggleActive(acc)}
                          className={`rounded-xl border px-3 py-1.5 text-xs font-semibold disabled:opacity-50 ${
                            status === "active"
                              ? "border-amber-200 bg-amber-50/60 text-amber-800 hover:bg-amber-100"
                              : "border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                          }`}
                        >
                          {status === "active" ? "Khóa" : "Mở khóa"}
                        </button>

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleDeleteAccount(acc)}
                          className="rounded-xl border border-slate-200 p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                          title="Xóa tài khoản"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                      </div>

                      <AdminQuotaPanel
                        account={acc}
                        usage={usageByAccount[acc.id]}
                        paidTierAvailable={hasPaidGeminiKey}
                        onUpdated={loadAccounts}
                        onFeedback={showFeedback}
                      />
                    </div>
                  );
                })
              )}
            </div>

            {/* Manual Create Account Form */}
            <form
              onSubmit={handleCreateAccount}
              className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
            >
              <h2 className="mb-4 flex items-center gap-2 text-base font-bold text-slate-900">
                <Plus className="h-5 w-5 text-indigo-600" />
                Tạo nhanh tài khoản thủ công (không cần chờ duyệt)
              </h2>

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Tên người học *
                  </label>
                  <input
                    type="text"
                    required
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder="VD: Bé Bi, Minh"
                    className="h-[42px] w-full rounded-xl border border-slate-300 px-3.5 text-sm outline-none focus:border-indigo-500"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Email (tùy chọn)
                  </label>
                  <input
                    type="email"
                    value={newEmail}
                    onChange={(e) => setNewEmail(e.target.value)}
                    placeholder="Gửi mã tự động nếu có"
                    className="h-[42px] w-full rounded-xl border border-slate-300 px-3.5 text-sm outline-none focus:border-indigo-500"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Nhóm độ tuổi
                  </label>
                  <select
                    value={newAgeGroup}
                    onChange={(e) =>
                      handleAgeGroupChange(e.target.value as AgeGroup)
                    }
                    className="h-[42px] w-full truncate rounded-xl border border-slate-300 bg-white px-3 text-sm outline-none focus:border-indigo-500"
                  >
                    {AGE_GROUPS.map((g) => (
                      <option key={g.id} value={g.id}>
                        {g.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Nhân vật AI
                  </label>
                  <select
                    value={newAvatar}
                    onChange={(e) => setNewAvatar(e.target.value as AvatarId)}
                    className="h-[42px] w-full truncate rounded-xl border border-slate-300 bg-white px-3 text-sm outline-none focus:border-indigo-500"
                  >
                    {availableAvatarsForForm.map((av) => (
                      <option key={av.id} value={av.id}>
                        {av.name} ({av.displayRole})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Giọng đọc (tùy chọn)
                  </label>
                  <select
                    value={newVoice}
                    onChange={(e) => setNewVoice(e.target.value)}
                    className="h-[42px] w-full truncate rounded-xl border border-slate-300 bg-white px-3 text-sm outline-none focus:border-indigo-500"
                  >
                    <option value="">Tự động theo nhân vật</option>
                    {GEMINI_VOICES.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
                <div className="flex-1">
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Sở thích (cách nhau bằng dấu phẩy)
                  </label>
                  <input
                    type="text"
                    value={newInterests}
                    onChange={(e) => setNewInterests(e.target.value)}
                    placeholder="VD: khủng long, bóng đá, Minecraft, vẽ tranh"
                    className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm outline-none focus:border-indigo-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={creating || !newName.trim()}
                  className="rounded-xl bg-indigo-600 px-6 py-2.5 text-sm font-bold text-white shadow-xs hover:bg-indigo-700 disabled:opacity-50"
                >
                  {creating ? "Đang tạo..." : "Tạo & Sinh mã"}
                </button>
              </div>
            </form>
          </div>
        )}

        {/* TAB 2: Today's Topic Hints */}
        {tab === "hints" && (
          <div className="space-y-4">
            <p className="text-sm text-slate-600">
              Ghi nhanh 1 chuyện hôm nay của bé (tiếng Việt hoặc tiếng Anh).
              Thầy giáo AI sẽ tự nhiên gợi chuyện đó bằng tiếng Anh!
            </p>
            {activeAccountsForTabs.map((acc) => (
              <div
                key={acc.id}
                className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
              >
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="font-bold text-slate-900">
                    {acc.name}{" "}
                    <span className="text-xs font-normal text-slate-500">
                      ({acc.ageGroup} tuổi)
                    </span>
                  </h3>
                </div>
                <div className="flex flex-col gap-3 sm:flex-row">
                  <input
                    type="text"
                    value={hintDrafts[acc.id] ?? ""}
                    onChange={(e) =>
                      setHintDrafts((prev) => ({
                        ...prev,
                        [acc.id]: e.target.value,
                      }))
                    }
                    placeholder="VD: Hôm nay con vừa đi sở thú xem voi và ăn kem..."
                    className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm outline-none focus:border-indigo-500"
                  />
                  <button
                    onClick={() => handleSaveHint(acc.id)}
                    disabled={savingHintId === acc.id}
                    className="rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {savingHintId === acc.id ? "Đang lưu..." : "Lưu gợi ý"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* TAB 3: Daily History */}
        {tab === "history" && (
          <div className="space-y-5">
            <div className="flex items-center gap-3">
              <label className="text-sm font-semibold text-slate-700">
                Chọn người học:
              </label>
              <select
                value={selectedHistoryAccountId}
                onChange={(e) => setSelectedHistoryAccountId(e.target.value)}
                className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium outline-none focus:border-indigo-500"
              >
                {activeAccountsForTabs.map((acc) => (
                  <option key={acc.id} value={acc.id}>
                    {acc.name} ({acc.ageGroup} tuổi)
                  </option>
                ))}
              </select>
            </div>

            {loadingSessions ? (
              <p className="text-sm text-slate-500">Đang tải lịch sử...</p>
            ) : sessions.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
                Chưa có lịch sử hội thoại nào cho tài khoản này.
              </div>
            ) : (
              <div className="space-y-4">
                {sessions.map((sess) => (
                  <div
                    key={sess.id}
                    className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                      <div className="text-sm font-bold text-slate-900">
                        {new Date(sess.startedAt).toLocaleString("vi-VN")} ·{" "}
                        {Math.max(1, Math.round(sess.durationSec / 60))} phút
                      </div>
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                        Avatar: {sess.avatarId}
                        {sess.topicSelected ? ` · ${sess.topicSelected}` : ""}
                      </span>
                    </div>

                    {sess.summary && (
                      <div className="mt-3 rounded-xl bg-indigo-50/70 p-3.5 text-xs text-indigo-950">
                        <p className="font-bold">Tóm tắt AI:</p>
                        <p className="mt-0.5">{sess.summary.shortMemoryNote}</p>
                        {sess.summary.tipsAndNewWords.length > 0 && (
                          <ul className="mt-2 space-y-1 text-indigo-900">
                            {sess.summary.tipsAndNewWords.map((tip, i) => (
                              <li key={i}>• {tip}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}

                    {sess.transcript.length > 0 && (
                      <details className="mt-3">
                        <summary className="cursor-pointer text-xs font-semibold text-indigo-600">
                          Xem hội thoại ({sess.transcript.length} lượt)
                        </summary>
                        <div className="mt-2 space-y-1.5 rounded-xl bg-slate-50 p-3 text-xs text-slate-700">
                          {sess.transcript.map((t, i) => (
                            <p key={i}>
                              <strong className="uppercase">
                                {t.role === "user" ? "Người học" : "AI"}:
                              </strong>{" "}
                              {t.text}
                            </p>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        {/* TAB 3B: VOCAB ROADMAP */}
        {tab === "vocab" && (
          <AdminVocabPanel accounts={accounts} onFeedback={showFeedback} />
        )}
      </main>
    </div>
  );
}
