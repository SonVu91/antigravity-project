"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  KeyRound,
  ShieldCheck,
  ArrowRight,
  Sparkles,
  UserPlus,
  Mail,
  CheckCircle2,
} from "lucide-react";
import { AGE_GROUPS } from "@/lib/avatars";
import type { Account, AgeGroup } from "@/lib/types";

interface AccessCodeGateProps {
  onSuccess: (account: Account) => void;
}

type GateMode = "login" | "register";

export function AccessCodeGate({ onSuccess }: AccessCodeGateProps) {
  const [mode, setMode] = useState<GateMode>("login");

  // Login state
  const [code, setCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Registration state
  const [regName, setRegName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regAgeGroup, setRegAgeGroup] = useState<AgeGroup>("6-8");
  const [regNote, setRegNote] = useState("");
  const [honeypot, setHoneypot] = useState("");
  const [regLoading, setRegLoading] = useState(false);
  const [regError, setRegError] = useState<string | null>(null);
  const [regSuccess, setRegSuccess] = useState<string | null>(null);

  // Auto-fill access code when opened from email link (/?code=MINH-4821)
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const codeFromUrl = params.get("code")?.trim().toUpperCase();
    if (codeFromUrl) {
      setCode(codeFromUrl);
      setMode("login");
    }
  }, []);

  async function handleLoginSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!code.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ accessCode: code.trim() }),
      });
      const data = (await res.json()) as { account?: Account; error?: string };
      if (!res.ok || !data.account) {
        setError(data.error || "Mã đăng nhập không hợp lệ.");
        return;
      }
      onSuccess(data.account);
    } catch {
      setError("Lỗi kết nối mạng. Vui lòng thử lại.");
    } finally {
      setLoading(false);
    }
  }

  async function handleRegisterSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!regName.trim() || !regEmail.trim()) return;
    setRegLoading(true);
    setRegError(null);
    setRegSuccess(null);
    try {
      const res = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: regName.trim(),
          email: regEmail.trim(),
          ageGroup: regAgeGroup,
          registerNote: regNote.trim(),
          website: honeypot,
        }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        message?: string;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        setRegError(data.error || "Không thể gửi yêu cầu đăng ký.");
        return;
      }
      setRegSuccess(
        data.message ||
          "Đã gửi yêu cầu đăng ký! Sau khi quản trị viên xác nhận, mã đăng nhập sẽ được gửi tới email của bạn."
      );
      setRegName("");
      setRegNote("");
    } catch {
      setRegError("Lỗi kết nối mạng. Vui lòng thử lại.");
    } finally {
      setRegLoading(false);
    }
  }

  return (
    <div className="relative flex min-h-screen flex-col items-center justify-center bg-gradient-to-br from-amber-50 via-white to-indigo-50 px-4 py-10">
      {/* Top-right Parent Portal link */}
      <div className="absolute right-5 top-5">
        <Link
          href="/admin"
          className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/90 px-4 py-2 text-xs font-semibold text-slate-600 shadow-sm transition hover:bg-slate-50 hover:text-indigo-600"
        >
          <ShieldCheck className="h-4 w-4" />
          Quản trị
        </Link>
      </div>

      <div className="w-full max-w-md rounded-3xl border border-slate-200/80 bg-white/95 p-8 shadow-xl backdrop-blur">
        <div className="flex flex-col items-center text-center">
          <div className="mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-sky-500 text-white shadow-lg">
            <Sparkles className="h-8 w-8" />
          </div>
          <h1
            className="text-2xl font-extrabold tracking-tight text-slate-900"
            style={{ fontFamily: "var(--font-nunito), sans-serif" }}
          >
            Daily AI English Teacher
          </h1>
          <p className="mt-1.5 text-sm text-slate-500">
            {mode === "login"
              ? "Nhập mã đăng nhập để bắt đầu giao tiếp tiếng Anh."
              : "Đăng ký tài khoản mới để nhận mã đăng nhập qua email."}
          </p>
        </div>

        {/* Mode Tabs */}
        <div className="mt-6 grid grid-cols-2 gap-1.5 rounded-2xl bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`flex items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-bold transition ${
              mode === "login"
                ? "bg-white text-indigo-700 shadow-sm"
                : "text-slate-500 hover:text-slate-700"
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            Đã có mã
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setRegError(null);
            }}
            className={`flex items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-bold transition ${
              mode === "register"
                ? "bg-white text-indigo-700 shadow-sm"
                : "text-slate-500 hover:text-slate-700"
            }`}
          >
            <UserPlus className="h-3.5 w-3.5" />
            Đăng ký mới
          </button>
        </div>

        {mode === "login" ? (
          <form onSubmit={handleLoginSubmit} className="mt-6 space-y-4">
            <div>
              <label
                htmlFor="access-code"
                className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-500"
              >
                Mã đăng nhập (Access Code)
              </label>
              <div className="relative">
                <KeyRound className="pointer-events-none absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
                <input
                  id="access-code"
                  type="text"
                  value={code}
                  onChange={(e) => setCode(e.target.value.toUpperCase())}
                  placeholder="VD: MINH-4821"
                  autoComplete="off"
                  className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/70 py-3.5 pl-12 pr-4 text-center text-lg font-bold tracking-widest text-slate-900 uppercase outline-none transition focus:border-indigo-500 focus:bg-white"
                />
              </div>
            </div>

            {error && (
              <div className="rounded-2xl bg-rose-50 px-4 py-3 text-center text-sm font-medium text-rose-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading || !code.trim()}
              className="flex w-full items-center justify-center gap-2 rounded-2xl bg-indigo-600 px-6 py-4 text-base font-bold text-white shadow-md transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {loading ? "Đang kiểm tra..." : "Bắt đầu học tiếng Anh"}
              <ArrowRight className="h-5 w-5" />
            </button>
          </form>
        ) : regSuccess ? (
          <div className="mt-6 space-y-4 text-center">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600">
              <CheckCircle2 className="h-8 w-8" />
            </div>
            <h2 className="text-base font-extrabold text-slate-900">
              Đã gửi yêu cầu đăng ký!
            </h2>
            <p className="text-sm leading-relaxed text-slate-600">
              {regSuccess}
            </p>
            <div className="flex flex-col gap-2 pt-2">
              <button
                type="button"
                onClick={() => {
                  setRegSuccess(null);
                  setMode("login");
                }}
                className="w-full rounded-2xl bg-indigo-600 py-3 text-sm font-bold text-white transition hover:bg-indigo-700"
              >
                Quay lại nhập mã đăng nhập
              </button>
              <button
                type="button"
                onClick={() => setRegSuccess(null)}
                className="w-full rounded-2xl border border-slate-200 bg-white py-2.5 text-xs font-bold text-slate-600 transition hover:bg-slate-50"
              >
                Đăng ký thêm hồ sơ khác (VD: cho bé thứ 2)
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleRegisterSubmit} className="mt-6 space-y-3.5">
            {/* Hidden honeypot field for bots */}
            <div className="hidden" aria-hidden="true">
              <input
                type="text"
                name="website"
                tabIndex={-1}
                autoComplete="off"
                value={honeypot}
                onChange={(e) => setHoneypot(e.target.value)}
              />
            </div>

            <div>
              <label
                htmlFor="reg-name"
                className="mb-1 block text-xs font-bold text-slate-600"
              >
                Tên người học *
              </label>
              <input
                id="reg-name"
                type="text"
                required
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
                placeholder="VD: Bé Minh, Bảo Anh..."
                className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm outline-none transition focus:border-indigo-500 focus:bg-white"
              />
            </div>

            <div>
              <label
                htmlFor="reg-email"
                className="mb-1 block text-xs font-bold text-slate-600"
              >
                Email nhận mã đăng nhập *
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="reg-email"
                  type="email"
                  required
                  value={regEmail}
                  onChange={(e) => setRegEmail(e.target.value)}
                  placeholder="tenban@gmail.com"
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/70 py-2.5 pl-10 pr-3.5 text-sm outline-none transition focus:border-indigo-500 focus:bg-white"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="reg-age"
                className="mb-1 block text-xs font-bold text-slate-600"
              >
                Nhóm độ tuổi *
              </label>
              <select
                id="reg-age"
                value={regAgeGroup}
                onChange={(e) => setRegAgeGroup(e.target.value as AgeGroup)}
                className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm outline-none transition focus:border-indigo-500 focus:bg-white"
              >
                {AGE_GROUPS.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="reg-note"
                className="mb-1 block text-xs font-bold text-slate-600"
              >
                Ghi chú (giúp quản trị viên nhận ra bạn)
              </label>
              <input
                id="reg-note"
                type="text"
                maxLength={200}
                value={regNote}
                onChange={(e) => setRegNote(e.target.value)}
                placeholder="VD: Con chị Hoa, bạn cùng công ty..."
                className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm outline-none transition focus:border-indigo-500 focus:bg-white"
              />
            </div>

            {regError && (
              <div className="rounded-2xl bg-rose-50 px-4 py-3 text-center text-sm font-medium text-rose-700">
                {regError}
              </div>
            )}

            <button
              type="submit"
              disabled={regLoading || !regName.trim() || !regEmail.trim()}
              className="flex w-full items-center justify-center gap-2 rounded-2xl bg-indigo-600 px-6 py-3.5 text-sm font-bold text-white shadow-md transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <UserPlus className="h-4 w-4" />
              {regLoading ? "Đang gửi yêu cầu..." : "Gửi yêu cầu đăng ký"}
            </button>
          </form>
        )}

        <p className="mt-6 text-center text-xs text-slate-400">
          {mode === "login"
            ? "Chưa có mã đăng nhập? Chuyển sang tab Đăng ký mới ở trên."
            : "Mỗi email có thể đăng ký tối đa 5 hồ sơ (phù hợp cho gia đình nhiều bé)."}
        </p>
      </div>
    </div>
  );
}
