"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Brain,
  CheckCircle2,
  Clock,
  Cpu,
  Lock,
  LogOut,
  MessageSquare,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldBan,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";

interface WorkerItem {
  id: string;
  displayName: string;
  status: string;
  isOnline: boolean;
  lastSeenAt: string;
  activeJobId: string | null;
  capabilities: Record<string, unknown>;
}

interface JobItem {
  id: string;
  targetWorker: string | null;
  jobType: string;
  title: string;
  riskLevel: string;
  status: string;
  attempts: number;
  maxAttempts: number;
  errorText: string | null;
  createdAt: string;
}

interface TaskItem {
  id: number;
  title: string;
  projectTag: string;
  remindAt: string | null;
  status: string;
}

interface RuleItem {
  id: number;
  category: string;
  content: string;
  active: boolean;
}

interface ProviderConfigItem {
  id: string;
  tier: number;
  label: string;
  model: string;
}

interface ProviderHealthItem {
  providerId: string;
  cooldownUntil: string | null;
  lastErrorCode: string | null;
  successCount: number;
  errorCount: number;
}

interface ZaloMessageItem {
  id: number;
  source: string;
  chatTitle: string;
  senderName: string;
  category: string;
  summary: string;
  createdAt: string;
}

interface ZaloBlacklistItem {
  id: number;
  pattern: string;
  reason: string;
}

interface OverviewData {
  workers: WorkerItem[];
  jobs: JobItem[];
  tasks: TaskItem[];
  rules: RuleItem[];
  providerHealth: ProviderHealthItem[];
  configuredProviders: ProviderConfigItem[];
  zaloMessages?: ZaloMessageItem[];
  zaloBlacklist?: ZaloBlacklistItem[];
  serverTime: string;
}

function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(d);
}

const JOB_BADGE: Record<string, string> = {
  WAITING_APPROVAL: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  QUEUED: "bg-sky-500/20 text-sky-300 border-sky-500/40",
  RUNNING: "bg-indigo-500/20 text-indigo-300 border-indigo-500/40",
  DONE: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  FAILED: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  CANCELED: "bg-slate-600/30 text-slate-400 border-slate-600/50",
};

export default function DashboardClient() {
  const [authState, setAuthState] = useState<"loading" | "unconfigured" | "locked" | "authed">("loading");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState("");
  const [data, setData] = useState<OverviewData | null>(null);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);

  // Quick-add form states
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [newTaskTag, setNewTaskTag] = useState("interior");
  const [newTaskTime, setNewTaskTime] = useState("");
  const [newRuleContent, setNewRuleContent] = useState("");
  const [newRuleCat, setNewRuleCat] = useState("interior");
  const [newBlacklistPattern, setNewBlacklistPattern] = useState("");

  const fetchOverview = useCallback(async () => {
    setBusy(true);
    setLoadError("");
    try {
      const res = await fetch("/api/dashboard/overview", { cache: "no-store" });
      if (res.status === 401) {
        setAuthState("locked");
        return;
      }
      const json = (await res.json()) as OverviewData & { ok?: boolean; error?: string };
      if (!res.ok || !json.ok) {
        setLoadError(json.error || "Không tải được dữ liệu hệ thống.");
        return;
      }
      setData(json);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Lỗi kết nối máy chủ.");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const res = await fetch("/api/dashboard/auth", { cache: "no-store" });
        const json = (await res.json()) as { configured?: boolean; authenticated?: boolean };
        if (!json.configured) {
          setAuthState("unconfigured");
        } else if (json.authenticated) {
          setAuthState("authed");
          await fetchOverview();
        } else {
          setAuthState("locked");
        }
      } catch {
        setAuthState("locked");
      }
    })();
  }, [fetchOverview]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setAuthError("");
    const res = await fetch("/api/dashboard/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    });
    const json = (await res.json()) as { ok?: boolean; error?: string };
    if (!res.ok || !json.ok) {
      setAuthError(json.error || "Đăng nhập thất bại.");
      return;
    }
    setPassword("");
    setAuthState("authed");
    await fetchOverview();
  }

  async function handleLogout() {
    await fetch("/api/dashboard/auth", { method: "DELETE" });
    setAuthState("locked");
    setData(null);
  }

  async function runAction(payload: Record<string, unknown>) {
    setBusy(true);
    try {
      await fetch("/api/dashboard/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      await fetchOverview();
    } finally {
      setBusy(false);
    }
  }

  if (authState === "loading") {
    return (
      <div className="flex min-h-screen items-center justify-center text-slate-400">
        <RefreshCw className="mr-2 h-5 w-5 animate-spin" /> Đang kết nối LAN Cloud 24/24...
      </div>
    );
  }

  if (authState === "unconfigured") {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6">
        <div className="rounded-2xl border border-amber-500/30 bg-slate-900/90 p-6 shadow-xl">
          <h1 className="text-xl font-bold text-amber-300">Chưa cấu hình mật khẩu Dashboard</h1>
          <p className="mt-2 text-sm text-slate-300">
            Hãy thiết lập biến môi trường <code className="rounded bg-slate-800 px-1.5 py-0.5 text-sky-300">DASHBOARD_PASSWORD</code>{" "}
            và <code className="rounded bg-slate-800 px-1.5 py-0.5 text-sky-300">DATABASE_URL</code> trên Vercel Project Settings rồi redeploy.
          </p>
        </div>
      </main>
    );
  }

  if (authState === "locked") {
    return (
      <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center px-6">
        <form
          onSubmit={handleLogin}
          className="rounded-2xl border border-slate-800 bg-slate-900/90 p-6 shadow-2xl"
        >
          <div className="mb-4 flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky-500/20 text-sky-400">
              <Lock className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-white">LAN Cloud 24/24</h1>
              <p className="text-xs text-slate-400">Trợ lý Tổng quản Antigravity</p>
            </div>
          </div>

          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Nhập mật khẩu quản trị..."
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white outline-none focus:border-sky-500"
            autoFocus
          />
          {authError && <p className="mt-2 text-xs text-rose-400">{authError}</p>}

          <button
            type="submit"
            className="mt-4 w-full rounded-xl bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-sky-400"
          >
            Mở Bảng Điều Khiển
          </button>
        </form>
      </main>
    );
  }

  const healthByProvider = new Map((data?.providerHealth ?? []).map((h) => [h.providerId, h]));

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      {/* Header */}
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400 shadow-[0_0_8px_#34d399]" />
            <h1 className="text-xl font-bold text-white">LAN Cloud 24/24 — Bảng Điều Khiển Tổng Quản</h1>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Cập nhật lúc {fmtTime(data?.serverTime)} • Vercel Fluid Compute + Neon Postgres
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => void fetchOverview()}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} /> Làm mới
          </button>
          <button
            onClick={() => void handleLogout()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-950 px-3 py-2 text-xs font-medium text-slate-400 hover:text-white"
          >
            <LogOut className="h-3.5 w-3.5" /> Đăng xuất
          </button>
        </div>
      </header>

      {loadError && (
        <div className="mb-4 rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {loadError}
        </div>
      )}

      {/* Row 1: PC Workers */}
      <section className="mb-6">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
          <Cpu className="h-4 w-4 text-sky-400" /> Máy tính thực thi (PC Workers — MỘC &amp; MAI)
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {(data?.workers ?? []).length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-4 text-sm text-slate-400">
              Chưa có máy PC nào kết nối. Chạy <code className="text-sky-300">start_worker.bat</code> trên PC Công ty hoặc PC Ở nhà để báo danh.
            </div>
          ) : (
            data!.workers.map((w) => {
              const caps = w.capabilities || {};
              return (
                <div
                  key={w.id}
                  className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 shadow-sm"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">{w.displayName}</span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                        w.isOnline
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "bg-slate-700/60 text-slate-400"
                      }`}
                    >
                      {w.isOnline ? "🟢 Online" : "🔴 Offline"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-400">
                    ID: {w.id} • Lần cuối: {fmtTime(w.lastSeenAt)}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-1.5 text-[11px]">
                    {typeof caps.gpu === "string" && (
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                        GPU: {caps.gpu}
                      </span>
                    )}
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                      CAD: {caps.autocad_online ? "🟢" : "⚪"}
                    </span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                      SKP: {caps.sketchup_online ? "🟢" : "⚪"}
                    </span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                      MAX: {caps.max_online ? "🟢" : "⚪"}
                    </span>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </section>

      {/* Row 2: Job Queue & Tasks */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Job Queue */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
            <ShieldCheck className="h-4 w-4 text-amber-400" /> Hàng đợi Lệnh PC ({data?.jobs.length ?? 0})
          </h2>
          <div className="space-y-2.5">
            {(data?.jobs ?? []).length === 0 ? (
              <p className="text-sm text-slate-500">Chưa có lệnh nào đẩy xuống PC.</p>
            ) : (
              data!.jobs.slice(0, 12).map((j) => (
                <div
                  key={j.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-sm"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-medium text-slate-100">{j.title}</p>
                      <p className="mt-0.5 text-xs text-slate-400">
                        <code>{j.id}</code> • {j.targetWorker || "Bất kỳ PC nào"} • {fmtTime(j.createdAt)}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded-md border px-2 py-0.5 text-[11px] font-medium ${
                        JOB_BADGE[j.status] ?? "bg-slate-800 text-slate-300"
                      }`}
                    >
                      {j.status}
                    </span>
                  </div>
                  {j.errorText && <p className="mt-1.5 text-xs text-rose-400">{j.errorText}</p>}
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    {j.status === "WAITING_APPROVAL" && (
                      <button
                        onClick={() => void runAction({ action: "approve_job", jobId: j.id })}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/30"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Duyệt
                      </button>
                    )}
                    {(j.status === "WAITING_APPROVAL" || j.status === "QUEUED") && (
                      <button
                        onClick={() => void runAction({ action: "cancel_job", jobId: j.id })}
                        className="inline-flex items-center gap-1 rounded-lg bg-rose-500/15 px-2.5 py-1 text-xs font-medium text-rose-300 hover:bg-rose-500/25"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Hủy
                      </button>
                    )}
                    {j.status === "FAILED" && (
                      <button
                        onClick={() => void runAction({ action: "retry_job", jobId: j.id })}
                        className="inline-flex items-center gap-1 rounded-lg bg-sky-500/20 px-2.5 py-1 text-xs font-medium text-sky-300 hover:bg-sky-500/30"
                      >
                        <RotateCcw className="h-3.5 w-3.5" /> Chạy lại
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Tasks & Reminders */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
            <Clock className="h-4 w-4 text-emerald-400" /> Nhắc việc &amp; Công việc
          </h2>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!newTaskTitle.trim()) return;
              void runAction({
                action: "create_task",
                title: newTaskTitle.trim(),
                projectTag: newTaskTag,
                remindAtIso: newTaskTime ? new Date(newTaskTime).toISOString() : null,
              });
              setNewTaskTitle("");
              setNewTaskTime("");
            }}
            className="mb-4 flex flex-col gap-2 rounded-xl border border-slate-800 bg-slate-950/60 p-3"
          >
            <input
              value={newTaskTitle}
              onChange={(e) => setNewTaskTitle(e.target.value)}
              placeholder="Thêm nhắc việc mới..."
              className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-white outline-none focus:border-sky-500"
            />
            <div className="flex flex-wrap gap-2">
              <select
                value={newTaskTag}
                onChange={(e) => setNewTaskTag(e.target.value)}
                className="rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
              >
                <option value="interior">Nội thất</option>
                <option value="personal">Cá nhân</option>
                <option value="trade_coin">Trade Coin</option>
                <option value="english">Học Tiếng Anh</option>
                <option value="general">Chung</option>
              </select>
              <input
                type="datetime-local"
                value={newTaskTime}
                onChange={(e) => setNewTaskTime(e.target.value)}
                className="flex-1 rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
              >
                <Plus className="h-3.5 w-3.5" /> Lưu
              </button>
            </div>
          </form>

          <div className="space-y-2">
            {(data?.tasks ?? []).filter((t) => t.status === "open").length === 0 ? (
              <p className="text-sm text-slate-500">Không có nhắc việc nào đang mở.</p>
            ) : (
              data!.tasks
                .filter((t) => t.status === "open")
                .map((t) => (
                  <div
                    key={t.id}
                    className="flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2.5 text-sm"
                  >
                    <div>
                      <p className="text-slate-100">
                        <span className="mr-1.5 text-xs text-sky-400">#{t.id}</span>
                        {t.title}
                      </p>
                      <p className="text-xs text-slate-400">
                        [{t.projectTag}] • ⏰ {fmtTime(t.remindAt)}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => void runAction({ action: "complete_task", taskId: t.id })}
                        title="Hoàn thành"
                        className="rounded-lg bg-emerald-500/15 p-1.5 text-emerald-300 hover:bg-emerald-500/30"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                      </button>
                      <button
                        onClick={() => void runAction({ action: "dismiss_task", taskId: t.id })}
                        title="Bỏ qua (không quan trọng)"
                        className="rounded-lg bg-slate-700/40 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-700"
                      >
                        Bỏ qua
                      </button>
                      <button
                        onClick={() => void runAction({ action: "delete_task", taskId: t.id })}
                        title="Xóa"
                        className="rounded-lg bg-rose-500/10 p-1.5 text-rose-400 hover:bg-rose-500/25"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ))
            )}
          </div>
        </section>
      </div>

      {/* Row 3: Memory Rules & 5-Tier LLM Health */}
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {/* Memory Rules */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
            <Brain className="h-4 w-4 text-purple-400" /> Trí nhớ &amp; Quy tắc của LAN ({data?.rules.length ?? 0})
          </h2>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!newRuleContent.trim()) return;
              void runAction({
                action: "add_rule",
                content: newRuleContent.trim(),
                category: newRuleCat,
              });
              setNewRuleContent("");
            }}
            className="mb-4 flex gap-2"
          >
            <input
              value={newRuleContent}
              onChange={(e) => setNewRuleContent(e.target.value)}
              placeholder="Thêm quy tắc cho LAN ghi nhớ vĩnh viễn..."
              className="flex-1 rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-white outline-none focus:border-purple-500"
            />
            <select
              value={newRuleCat}
              onChange={(e) => setNewRuleCat(e.target.value)}
              className="rounded-lg border border-slate-800 bg-slate-950 px-2 text-xs text-slate-300"
            >
              <option value="interior">Nội thất</option>
              <option value="personal">Cá nhân</option>
              <option value="general">Chung</option>
            </select>
            <button
              type="submit"
              className="rounded-lg bg-purple-500 px-3 py-2 text-xs font-semibold text-white hover:bg-purple-400"
            >
              Lưu
            </button>
          </form>

          <div className="space-y-2">
            {(data?.rules ?? []).map((r) => (
              <div
                key={r.id}
                className={`flex items-start justify-between gap-2 rounded-xl border px-3 py-2 text-sm ${
                  r.active
                    ? "border-slate-800 bg-slate-950/60 text-slate-200"
                    : "border-slate-900 bg-slate-950/30 text-slate-500 line-through"
                }`}
              >
                <div>
                  <span className="mr-1.5 text-xs text-purple-400">[{r.category}]</span>
                  {r.content}
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    onClick={() =>
                      void runAction({ action: "toggle_rule", ruleId: r.id, active: !r.active })
                    }
                    className="rounded bg-slate-800 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-700"
                  >
                    {r.active ? "Tắt" : "Bật"}
                  </button>
                  <button
                    onClick={() => void runAction({ action: "delete_rule", ruleId: r.id })}
                    className="rounded bg-rose-500/10 p-1 text-rose-400 hover:bg-rose-500/25"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* 5-Tier LLM Provider Health */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
            <Activity className="h-4 w-4 text-sky-400" /> Sức khỏe Pool AI 5 Tầng (Chống 429)
          </h2>
          <div className="space-y-2">
            {(data?.configuredProviders ?? []).length === 0 ? (
              <p className="text-sm text-amber-300">
                Chưa phát hiện API key LLM nào. Hãy điền GEMINI_API_KEYS / GROQ_API_KEY trên Vercel.
              </p>
            ) : (
              data!.configuredProviders.map((p) => {
                const h = healthByProvider.get(p.id);
                const cooling = h?.cooldownUntil && new Date(h.cooldownUntil).getTime() > Date.now();
                return (
                  <div
                    key={p.id}
                    className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-semibold text-white">Tầng {p.tier} • {p.label}</span>
                      <p className="text-slate-400">{p.model}</p>
                    </div>
                    <div className="text-right">
                      <span
                        className={`rounded-full px-2 py-0.5 font-medium ${
                          cooling
                            ? "bg-amber-500/20 text-amber-300"
                            : "bg-emerald-500/20 text-emerald-300"
                        }`}
                      >
                        {cooling ? `Cooldown (${h?.lastErrorCode ?? "429"})` : "Sẵn sàng"}
                      </span>
                      {h && (
                        <p className="mt-1 text-[11px] text-slate-500">
                          OK: {h.successCount} • Lỗi: {h.errorCount}
                        </p>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </section>
      </div>
      {/* Row 4: Zalo Work Feed & Privacy Blacklist */}
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
            <MessageSquare className="h-4 w-4 text-sky-400" /> Tin Zalo Công Việc Đã Lọc ({data?.zaloMessages?.length ?? 0})
          </h2>
          <div className="space-y-2">
            {(data?.zaloMessages ?? []).length === 0 ? (
              <p className="text-sm text-slate-500">
                Chưa có tin Zalo nào. Cài Chrome Extension hoặc MacroDroid Android để đẩy tin tự động vào LAN Cloud.
              </p>
            ) : (
              data!.zaloMessages!.slice(0, 10).map((m) => (
                <div
                  key={m.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-sky-300">[{m.category}]</span>
                    <span className="text-[11px] text-slate-500">
                      {m.source} • {fmtTime(m.createdAt)}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-200">{m.summary}</p>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-400">
            <ShieldBan className="h-4 w-4 text-rose-400" /> Danh sách Loại trừ Zalo (Blacklist)
          </h2>
          <p className="mb-3 text-xs text-slate-400">
            OTP, biến động số dư ngân hàng và quảng cáo đã được tự động chặn. Thêm tên nhóm/người riêng tư vào đây để LAN bỏ qua 100%.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!newBlacklistPattern.trim()) return;
              void runAction({ action: "add_zalo_blacklist", pattern: newBlacklistPattern.trim() });
              setNewBlacklistPattern("");
            }}
            className="mb-3 flex gap-2"
          >
            <input
              value={newBlacklistPattern}
              onChange={(e) => setNewBlacklistPattern(e.target.value)}
              placeholder="Tên nhóm / người riêng tư cần chặn..."
              className="flex-1 rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-white outline-none focus:border-rose-500"
            />
            <button
              type="submit"
              className="rounded-lg bg-rose-500/20 px-3 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-500/30"
            >
              Chặn
            </button>
          </form>
          <div className="flex flex-wrap gap-2">
            {(data?.zaloBlacklist ?? []).length === 0 ? (
              <p className="text-xs text-slate-500">Chưa có mục Blacklist thủ công nào.</p>
            ) : (
              data!.zaloBlacklist!.map((b) => (
                <span
                  key={b.id}
                  className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/30 bg-rose-950/40 px-3 py-1 text-xs text-rose-200"
                >
                  {b.pattern}
                  <button
                    onClick={() => void runAction({ action: "remove_zalo_blacklist", id: b.id })}
                    className="text-rose-400 hover:text-white"
                    title="Gỡ chặn"
                  >
                    ×
                  </button>
                </span>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
