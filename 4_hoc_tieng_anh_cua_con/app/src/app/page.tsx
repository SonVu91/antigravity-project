"use client";

import React, { useEffect, useState } from "react";
import type { Account } from "@/lib/types";
import { AccessCodeGate } from "@/components/AccessCodeGate";
import { LiveRoom } from "@/components/LiveRoom";

export default function HomePage() {
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    async function loadSession() {
      try {
        const res = await fetch("/api/auth/me");
        if (res.ok) {
          const data = (await res.json()) as { account?: Account | null };
          if (active) setAccount(data.account ?? null);
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadSession();
    return () => {
      active = false;
    };
  }, []);

  async function handleLogout() {
    await fetch("/api/auth/logout", { method: "POST" });
    setAccount(null);
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm font-semibold text-slate-500">
        Loading your English teacher...
      </div>
    );
  }

  if (!account) {
    return <AccessCodeGate onSuccess={(acc) => setAccount(acc)} />;
  }

  return <LiveRoom account={account} onLogout={handleLogout} />;
}
