"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Phone,
  PhoneOff,
  Mic,
  MicOff,
  Subtitles,
  Languages,
  LogOut,
  ShieldCheck,
  AlertCircle,
  Gauge,
  RotateCcw,
  BookOpen,
  History,
  Sparkles,
} from "lucide-react";
import {
  getAgeGroupProfile,
  getAvatarsForAgeGroup,
  resolveAvatarForAccount,
} from "@/lib/avatars";
import { getQuickTopicsForAgeGroup } from "@/lib/topics";
import {
  GeminiLiveClient,
  type LiveConnectionState,
} from "@/lib/live/gemini-live-client";
import { ZERO_AUDIO_METRICS } from "@/lib/live/audio-player";
import type {
  Account,
  AccountQuotaConfig,
  AccountQuotaUsageSnapshot,
  AvatarId,
  BillingTier,
  QuickTopic,
  SessionSummary,
  SessionVocabEvaluation,
  SessionVocabPlan,
  TranscriptTurn,
  VocabSummaryStats,
} from "@/lib/types";
import { AnimalAvatar3D } from "./avatars/AnimalAvatar3D";
import { TeacherAvatar } from "./avatars/TeacherAvatar";
import { SessionSummaryCard } from "./SessionSummaryCard";
import { SessionHistoryModal } from "./SessionHistoryModal";
import {
  VocabRoadmapModal,
  type VocabModalPayload,
} from "./VocabRoadmapModal";

interface LiveRoomProps {
  account: Account;
  onLogout: () => void;
}

export function LiveRoom({ account, onLogout }: LiveRoomProps) {
  const ageProfile = getAgeGroupProfile(account.ageGroup);
  const allowedAvatars = getAvatarsForAgeGroup(account.ageGroup);
  const topics = getQuickTopicsForAgeGroup(account.ageGroup);
  const isPlayful = ageProfile.uiTheme === "playful";
  const isToddler = account.ageGroup === "2-3";

  const [selectedAvatarId, setSelectedAvatarId] = useState<AvatarId>(
    resolveAvatarForAccount(account.ageGroup, account.defaultAvatar).id
  );
  const currentAvatar = resolveAvatarForAccount(
    account.ageGroup,
    selectedAvatarId
  );

  const [liveState, setLiveState] = useState<LiveConnectionState>("idle");
  const [muted, setMuted] = useState(false);
  const [slowMode, setSlowMode] = useState(false);
  const [showSubtitles, setShowSubtitles] = useState(
    ageProfile.showSubtitlesByDefault
  );
  const [transcript, setTranscript] = useState<TranscriptTurn[]>([]);
  const [liveDraft, setLiveDraft] = useState<{
    role: "user" | "assistant";
    text: string;
  } | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [micLevel, setMicLevel] = useState(0);
  const [activeTopic, setActiveTopic] = useState<string | undefined>(undefined);
  const [summary, setSummary] = useState<SessionSummary | null>(null);
  const [lastCompletedSummary, setLastCompletedSummary] =
    useState<SessionSummary | null>(null);
  const [vocabStats, setVocabStats] = useState<VocabSummaryStats | null>(null);
  const [vocabData, setVocabData] = useState<VocabModalPayload | null>(null);
  const [activeVocabPlan, setActiveVocabPlan] =
    useState<SessionVocabPlan | null>(null);
  const [showParentCoach, setShowParentCoach] = useState(
    account.ageGroup === "2-3" || account.ageGroup === "4-5"
  );
  const [showRoadmapModal, setShowRoadmapModal] = useState(false);
  const [showHistoryModal, setShowHistoryModal] = useState(false);
  const [savingSession, setSavingSession] = useState(false);
  const [sessionSavedToast, setSessionSavedToast] = useState(false);
  const [translatingIdx, setTranslatingIdx] = useState<number | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [paidTierAvailable, setPaidTierAvailable] = useState(false);
  const [selectedTier, setSelectedTier] = useState<BillingTier>(
    account.billingMode === "paid_preferred" ? "paid" : "free"
  );
  const [activeTier, setActiveTier] = useState<BillingTier>("free");
  const [tierNotice, setTierNotice] = useState<string | null>(null);
  const [quotaUsage, setQuotaUsage] = useState<AccountQuotaUsageSnapshot | null>(null);
  const [quotaConfig, setQuotaConfig] = useState<AccountQuotaConfig | null>(null);

  const clientRef = useRef<GeminiLiveClient | null>(null);
  const startingRef = useRef(false);
  const startedAtRef = useRef<string | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const activeTierRef = useRef<BillingTier>("free");
  const sessionSavedRef = useRef(false);
  const vocabPlanRef = useRef<SessionVocabPlan | null>(null);
  const transcriptRef = useRef<TranscriptTurn[]>([]);
  const liveDraftRef = useRef<{ role: "user" | "assistant"; text: string } | null>(null);
  const currentAvatarIdRef = useRef<AvatarId>(currentAvatar.id);
  const activeTopicRef = useRef<string | undefined>(activeTopic);
  const subtitlesListRef = useRef<HTMLDivElement | null>(null);
  const lastMicLevelRef = useRef(0);

  useEffect(() => {
    transcriptRef.current = transcript;
  }, [transcript]);

  useEffect(() => {
    currentAvatarIdRef.current = currentAvatar.id;
  }, [currentAvatar.id]);

  useEffect(() => {
    activeTopicRef.current = activeTopic;
  }, [activeTopic]);

  // Fetch billing availability & current quota usage on mount
  useEffect(() => {
    let mounted = true;
    fetch("/api/auth/me")
      .then((res) => (res.ok ? res.json() : null))
      .then(
        (
          data: {
            paidTierAvailable?: boolean;
            usage?: AccountQuotaUsageSnapshot;
            account?: { billingMode?: Account["billingMode"]; quota?: AccountQuotaConfig };
          } | null
        ) => {
          if (!mounted || !data) return;
          setPaidTierAvailable(Boolean(data.paidTierAvailable));
          if (data.usage) setQuotaUsage(data.usage);
          if (data.account?.quota) setQuotaConfig(data.account.quota);
          if (data.account?.billingMode === "paid_preferred" && data.paidTierAvailable) {
            setSelectedTier("paid");
          }
        }
      )
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, []);

  // Periodic 60s heartbeat for active calls so abrupt tab closes still account for usage
  useEffect(() => {
    const inCall =
      liveState === "listening" ||
      liveState === "thinking" ||
      liveState === "speaking";
    if (!inCall || !sessionIdRef.current || !startedAtRef.current) return;
    const timer = setInterval(() => {
      const id = sessionIdRef.current;
      const startedAt = startedAtRef.current;
      if (!id || !startedAt) return;
      const durationSec = Math.max(
        1,
        Math.round((Date.now() - new Date(startedAt).getTime()) / 1000)
      );
      void fetch("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id,
          avatarId: currentAvatarIdRef.current,
          startedAt,
          endedAt: new Date().toISOString(),
          durationSec,
          billingTier: activeTierRef.current,
          sessionStatus: "active",
          topicSelected: activeTopicRef.current,
          transcript: transcriptRef.current,
        }),
      }).catch(() => {});
    }, 60_000);
    return () => clearInterval(timer);
  }, [liveState]);

  const isInCall =
    liveState === "connecting" ||
    liveState === "listening" ||
    liveState === "thinking" ||
    liveState === "speaking";

  // Stable direct-pull callback for 60fps WebGL & bounce loops (zero LiveRoom React re-renders)
  const getLiveAudioMetrics = useCallback(
    () => clientRef.current?.getSpeakerAudioMetrics() ?? ZERO_AUDIO_METRICS,
    []
  );

  // Preload full vocabulary roadmap once so opening the modal is instant (0ms)
  useEffect(() => {
    let active = true;
    fetch("/api/vocab/progress")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: VocabModalPayload | null) => {
        if (active && data?.stats) {
          setVocabStats(data.stats);
          setVocabData(data);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [account.id]);

  const handleVocabDataUpdated = useCallback((payload: VocabModalPayload) => {
    setVocabData(payload);
    setVocabStats(payload.stats);
  }, []);

  const handleCloseRoadmapModal = useCallback(() => {
    setShowRoadmapModal(false);
  }, []);

  // Auto-save unsaved active conversation on tab close / browser refresh + cleanup on unmount
  useEffect(() => {
    const handlePageHide = () => {
      if (sessionSavedRef.current || !startedAtRef.current) return;
      clientRef.current?.disconnect();
      const endedAt = new Date().toISOString();
      const startedAt = startedAtRef.current;
      const durationSec = Math.max(
        1,
        Math.round(
          (new Date(endedAt).getTime() - new Date(startedAt).getTime()) / 1000
        )
      );
      const turns = [...transcriptRef.current];
      if (liveDraftRef.current?.text.trim()) {
        turns.push({
          role: liveDraftRef.current.role,
          text: liveDraftRef.current.text.trim(),
          timestamp: endedAt,
        });
      }
      if (turns.length === 0 && durationSec < 5) return;
      sessionSavedRef.current = true;
      try {
        void fetch("/api/sessions", {
          method: "POST",
          keepalive: true,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            avatarId: currentAvatarIdRef.current,
            startedAt,
            endedAt,
            durationSec,
            topicSelected: activeTopicRef.current,
            transcript: turns,
          }),
        });
      } catch {
        // Ignore unload network errors
      }
    };

    window.addEventListener("pagehide", handlePageHide);
    return () => {
      window.removeEventListener("pagehide", handlePageHide);
      clientRef.current?.disconnect();
    };
  }, []);

  // Live call duration timer
  useEffect(() => {
    if (!isInCall) {
      setElapsedSec(0);
      return;
    }
    const id = setInterval(() => {
      setElapsedSec((s) => s + 1);
    }, 1000);
    return () => clearInterval(id);
  }, [isInCall]);

  // Auto-scroll ONLY inside the subtitles box (never scrolls the main page away from the avatar)
  useEffect(() => {
    if (showSubtitles && subtitlesListRef.current) {
      subtitlesListRef.current.scrollTop =
        subtitlesListRef.current.scrollHeight;
    }
  }, [transcript, liveDraft, showSubtitles]);

  async function handleStartCall(initialCue?: string) {
    if (startingRef.current || isInCall) return;
    startingRef.current = true;
    setErrorMsg(null);
    setTierNotice(null);
    setSummary(null);
    setSessionSavedToast(false);
    setTranscript([]);
    transcriptRef.current = [];
    liveDraftRef.current = null;
    sessionSavedRef.current = false;
    sessionIdRef.current = null;
    setLiveDraft(null);
    setMuted(false);
    setSlowMode(false);
    setLiveState("connecting");
    startedAtRef.current = new Date().toISOString();

    try {
      const tokenRes = await fetch("/api/live-token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          avatarId: currentAvatar.id,
          requestedTier: selectedTier,
        }),
      });

      const tokenData = (await tokenRes.json()) as {
        token?: string;
        sessionId?: string;
        model?: string;
        billingTier?: BillingTier;
        fallbackUsed?: boolean;
        fallbackReason?: string;
        usage?: AccountQuotaUsageSnapshot;
        quota?: AccountQuotaConfig;
        vocabPlan?: SessionVocabPlan;
        error?: string;
      };

      if (!tokenRes.ok || !tokenData.token || !tokenData.model) {
        setLiveState("error");
        setErrorMsg(
          tokenData.error || "Unable to connect to Gemini Live right now."
        );
        return;
      }

      sessionIdRef.current = tokenData.sessionId ?? null;
      const effectiveTier: BillingTier =
        tokenData.billingTier === "paid" ? "paid" : "free";
      activeTierRef.current = effectiveTier;
      setActiveTier(effectiveTier);
      if (tokenData.usage) setQuotaUsage(tokenData.usage);
      if (tokenData.quota) setQuotaConfig(tokenData.quota);
      if (tokenData.fallbackUsed && tokenData.fallbackReason) {
        setTierNotice(tokenData.fallbackReason);
      }

      vocabPlanRef.current = tokenData.vocabPlan ?? null;
      setActiveVocabPlan(tokenData.vocabPlan ?? null);

      const client = new GeminiLiveClient({
        onStateChange: (next) => setLiveState(next),
        onMicLevel: (lvl) => {
          const rounded = lvl < 0.03 ? 0 : lvl;
          if (
            Math.abs(rounded - lastMicLevelRef.current) >= 0.04 ||
            (rounded === 0 && lastMicLevelRef.current !== 0)
          ) {
            lastMicLevelRef.current = rounded;
            setMicLevel(rounded);
          }
        },
        onError: (msg) => setErrorMsg(msg),
        onUserTranscript: (text, isFinal) => {
          if (isFinal) {
            liveDraftRef.current = null;
            setLiveDraft(null);
            const turn: TranscriptTurn = {
              role: "user",
              text,
              timestamp: new Date().toISOString(),
            };
            transcriptRef.current = [...transcriptRef.current, turn];
            setTranscript(transcriptRef.current);
          } else {
            const draft = { role: "user" as const, text };
            liveDraftRef.current = draft;
            setLiveDraft(draft);
          }
        },
        onAssistantTranscript: (text, isFinal) => {
          if (isFinal) {
            liveDraftRef.current = null;
            setLiveDraft(null);
            const turn: TranscriptTurn = {
              role: "assistant",
              text,
              timestamp: new Date().toISOString(),
            };
            transcriptRef.current = [...transcriptRef.current, turn];
            setTranscript(transcriptRef.current);
          } else {
            const draft = { role: "assistant" as const, text };
            liveDraftRef.current = draft;
            setLiveDraft(draft);
          }
        },
      });

      const activeVoice = account.voiceOverride ?? currentAvatar.defaultVoice;
      const isFemaleVoice =
        activeVoice === "Aoede" ||
        activeVoice === "Zephyr" ||
        activeVoice === "Kore" ||
        activeVoice === "Leda";

      clientRef.current = client;
      await client.connect({
        ephemeralToken: tokenData.token,
        model: tokenData.model,
        initialCue,
        voiceProfile: isFemaleVoice ? "female" : "male",
        ageGroup: account.ageGroup,
      });
    } catch (err) {
      console.error(err);
      setLiveState("error");
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Microphone or connection error. Please allow microphone access."
      );
    } finally {
      startingRef.current = false;
    }
  }

  async function handleEndCall() {
    const client = clientRef.current;
    clientRef.current = null;
    client?.disconnect();
    lastMicLevelRef.current = 0;
    setMicLevel(0);

    const endedAt = new Date().toISOString();
    const startedAt = startedAtRef.current || endedAt;
    const durationSec = Math.max(
      1,
      Math.round(
        (new Date(endedAt).getTime() - new Date(startedAt).getTime()) / 1000
      )
    );
    const finalTranscript = [...transcriptRef.current];
    if (liveDraftRef.current?.text.trim()) {
      finalTranscript.push({
        role: liveDraftRef.current.role,
        text: liveDraftRef.current.text.trim(),
        timestamp: endedAt,
      });
      liveDraftRef.current = null;
      setLiveDraft(null);
      transcriptRef.current = finalTranscript;
      setTranscript(finalTranscript);
    }

    if (sessionSavedRef.current || (finalTranscript.length === 0 && durationSec < 5)) {
      return;
    }
    sessionSavedRef.current = true;

    setSavingSession(true);
    try {
      let generatedSummary: SessionSummary | undefined;
      let vocabEvaluation: SessionVocabEvaluation | null = null;
      const currentVocabPlan = vocabPlanRef.current;
      vocabPlanRef.current = null;
      setActiveVocabPlan(null);

      if (finalTranscript.length > 0) {
        const sumRes = await fetch("/api/summarize", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            transcript: finalTranscript,
            vocabPlan: currentVocabPlan,
          }),
        });
        if (sumRes.ok) {
          const sumData = (await sumRes.json()) as {
            summary?: SessionSummary;
            vocabEvaluation?: SessionVocabEvaluation | null;
          };
          generatedSummary = sumData.summary;
          vocabEvaluation = sumData.vocabEvaluation ?? null;
        }
      }

      const saveRes = await fetch("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: sessionIdRef.current ?? undefined,
          avatarId: currentAvatar.id,
          startedAt,
          endedAt,
          durationSec,
          billingTier: activeTierRef.current,
          sessionStatus: "completed",
          topicSelected: activeTopic,
          transcript: finalTranscript,
          summary: generatedSummary,
          vocabEvaluation,
        }),
      });

      if (saveRes.ok) {
        setSessionSavedToast(true);
        setTimeout(() => setSessionSavedToast(false), 4500);
        const saveData = (await saveRes.json()) as {
          vocabStats?: VocabSummaryStats;
        };
        if (saveData.vocabStats) {
          setVocabStats(saveData.vocabStats);
          // Refresh cached full vocab payload in background so modal reflects new mastery states
          setVocabData(null);
          fetch("/api/vocab/progress")
            .then((res) => (res.ok ? res.json() : null))
            .then((fresh: VocabModalPayload | null) => {
              if (fresh?.stats) {
                setVocabData(fresh);
                setVocabStats(fresh.stats);
              }
            })
            .catch(() => {});
        }
      }

      if (generatedSummary) {
        setLastCompletedSummary(generatedSummary);
        if (ageProfile.showSummaryAtEnd) {
          setSummary(generatedSummary);
        }
      }
    } catch (err) {
      console.error("Failed to save session:", err);
    } finally {
      setSavingSession(false);
    }
  }

  function handleToggleMute() {
    const next = !muted;
    setMuted(next);
    clientRef.current?.setMuted(next);
  }

  function handleToggleSlowMode() {
    const next = !slowMode;
    setSlowMode(next);
    clientRef.current?.sendTextCue(
      next
        ? "Please speak slower and more clearly from now on, and keep this slower pace until I ask for normal speed."
        : "Thanks! You can speak at a natural normal pace again now."
    );
  }

  function handleRepeatLast() {
    clientRef.current?.sendTextCue(
      "Please repeat what you just said a bit more slowly and clearly."
    );
  }

  function handleSelectTopic(topic: QuickTopic) {
    setActiveTopic(topic.title);
    if (isInCall && clientRef.current) {
      clientRef.current.sendTextCue(topic.promptCue);
    } else {
      void handleStartCall(topic.promptCue);
    }
  }

  async function handleTranslateTurn(index: number) {
    const turn = transcript[index];
    if (!turn) return;
    if (turn.viTranslation) {
      setTranscript((prev) =>
        prev.map((item, i) =>
          i === index ? { ...item, viTranslation: undefined } : item
        )
      );
      return;
    }
    setTranslatingIdx(index);
    try {
      const res = await fetch("/api/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: turn.text }),
      });
      if (res.ok) {
        const data = (await res.json()) as { translation?: string };
        setTranscript((prev) =>
          prev.map((item, i) =>
            i === index
              ? { ...item, viTranslation: data.translation || "" }
              : item
          )
        );
      }
    } finally {
      setTranslatingIdx(null);
    }
  }

  async function handleSwitchAvatar(nextId: AvatarId) {
    if (nextId === selectedAvatarId) return;
    if (isInCall) {
      await handleEndCall();
    }
    setSelectedAvatarId(nextId);
  }

  return (
    <div
      className={`min-h-screen bg-gradient-to-br ${currentAvatar.bgGradient} transition-colors duration-500`}
      style={{
        fontFamily: isPlayful
          ? "var(--font-nunito), sans-serif"
          : "var(--font-jakarta), sans-serif",
      }}
    >
      {/* Top Header */}
      <header className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-3 gap-y-2.5 px-4 py-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-2.5 sm:gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-white/90 text-lg font-extrabold text-indigo-600 shadow-sm">
            {account.name.slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0">
            <p className="text-base font-extrabold leading-tight text-slate-900">
              Hi, {account.name}!
            </p>
            <p className="text-xs font-medium text-slate-600">
              {currentAvatar.name} · {ageProfile.shortLabel}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
          {!isInCall && (
            <button
              type="button"
              onClick={() => setShowRoadmapModal(true)}
              className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50/95 px-3.5 py-2 text-xs font-bold text-indigo-700 shadow-sm transition hover:bg-indigo-100"
              title="Quản lý lộ trình từ vựng & gợi ý hôm nay"
            >
              <BookOpen className="h-4 w-4" />
              <span>Lộ trình</span>
            </button>
          )}

          {!isInCall && (
            <button
              type="button"
              onClick={() => setShowHistoryModal(true)}
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/90 px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-sm transition hover:border-indigo-200 hover:bg-white hover:text-indigo-700"
              title="Xem lại lịch sử các buổi hội thoại đã lưu"
            >
              <History className="h-4 w-4 text-indigo-500" />
              <span>Lịch sử</span>
            </button>
          )}

          {!isToddler && (
            <button
              onClick={() => setShowSubtitles((s) => !s)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs font-semibold shadow-sm transition ${
                showSubtitles
                  ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                  : "border-slate-200 bg-white/90 text-slate-600 hover:bg-white"
              }`}
              title="Toggle English Subtitles"
            >
              <Subtitles className="h-4 w-4" />
              <span className="hidden sm:inline">
                {showSubtitles ? "Subtitles On" : "Subtitles Off"}
              </span>
            </button>
          )}

          <Link
            href="/admin"
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/90 px-3.5 py-2 text-xs font-semibold text-slate-600 shadow-sm transition hover:bg-white hover:text-indigo-600"
            title="Parents Portal"
          >
            <ShieldCheck className="h-4 w-4" />
            <span className="hidden sm:inline">Parents</span>
          </Link>

          <button
            onClick={onLogout}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/90 px-3 py-2 text-xs font-semibold text-slate-600 shadow-sm transition hover:bg-rose-50 hover:text-rose-600"
            title="Switch Account"
          >
            <LogOut className="h-4 w-4" />
            <span className="hidden sm:inline">Switch</span>
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto flex max-w-5xl flex-col items-center px-4 pb-12 pt-2 sm:px-6">
        {/* Lightweight pre-call Unit indicator (hidden during active call for 100% voice focus) */}
        {!isInCall && vocabStats && (
          <div className="mb-3 flex flex-wrap items-center justify-center gap-2">
            <button
              type="button"
              onClick={() => setShowRoadmapModal(true)}
              className="inline-flex items-center gap-1.5 rounded-full border border-white/80 bg-white/85 px-3.5 py-1.5 text-xs font-semibold text-slate-700 shadow-sm backdrop-blur transition hover:border-indigo-200 hover:bg-white hover:text-indigo-700"
              title="Bấm để xem & quản lý lộ trình từ vựng"
            >
              {vocabStats.placementStatus === "pending" ? (
                <>
                  <Sparkles className="h-3.5 w-3.5 text-indigo-500" />
                  <span>Buổi đầu làm quen &amp; xếp lộ trình Anh–Mỹ</span>
                </>
              ) : (
                <>
                  <BookOpen className="h-3.5 w-3.5 text-indigo-500" />
                  <span>
                    {vocabStats.currentUnitTitle} ·{" "}
                    {vocabStats.currentUnitMastered}/{vocabStats.currentUnitTotal} từ
                  </span>
                </>
              )}
            </button>

            {!ageProfile.showSummaryAtEnd && lastCompletedSummary && (
              <button
                type="button"
                onClick={() => setSummary(lastCompletedSummary)}
                className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50/90 px-3 py-1.5 text-xs font-bold text-indigo-700 shadow-sm hover:bg-indigo-100"
              >
                <Sparkles className="h-3.5 w-3.5" />
                Xem tổng kết vừa rồi
              </button>
            )}
            {sessionSavedToast && (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50/95 px-3 py-1.5 text-xs font-bold text-emerald-700 shadow-sm">
                ✓ Đã lưu lịch sử buổi học
              </span>
            )}
          </div>
        )}

        {/* On-screen Avatar Switcher (all 6 AI companions unlocked for every age group) */}
        <div className="mb-5 flex max-w-2xl flex-wrap items-center justify-center gap-1.5 rounded-3xl border border-white/80 bg-white/75 p-1.5 shadow-sm backdrop-blur">
          {allowedAvatars.map((av) => {
            const active = av.id === currentAvatar.id;
            return (
              <button
                key={av.id}
                onClick={() => handleSwitchAvatar(av.id)}
                className={`flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-bold transition ${
                  active
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "text-slate-600 hover:bg-white hover:text-slate-900"
                }`}
              >
                {av.imagePath && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={av.imagePath}
                    alt={av.name}
                    className="h-6 w-6 rounded-full object-cover ring-1 ring-white/80"
                  />
                )}
                <span>{av.name}</span>
              </button>
            );
          })}
        </div>

        {/* Avatar Stage */}
        {(() => {
          const latestAssistantText =
            liveDraft?.role === "assistant"
              ? liveDraft.text
              : [...transcript].reverse().find((t) => t.role === "assistant")
                  ?.text ?? null;
          return (
            <div className="flex flex-col items-center">
              {currentAvatar.category === "animal" ? (
                <AnimalAvatar3D
                  avatar={currentAvatar}
                  state={liveState}
                  amplitude={0}
                  audioMetrics={ZERO_AUDIO_METRICS}
                  getAudioMetrics={getLiveAudioMetrics}
                  micLevel={micLevel}
                  latestAssistantText={latestAssistantText}
                  size={isToddler ? 296 : 284}
                />
              ) : (
                <TeacherAvatar
                  avatar={currentAvatar}
                  state={liveState}
                  amplitude={0}
                  audioMetrics={ZERO_AUDIO_METRICS}
                  getAudioMetrics={getLiveAudioMetrics}
                  micLevel={micLevel}
                  latestAssistantText={latestAssistantText}
                  size={292}
                />
              )}

              <p className="mt-1.5 text-sm font-bold text-slate-600">
                {liveState === "connecting"
                  ? `Connecting to ${currentAvatar.name}...`
                  : liveState === "thinking"
                  ? `${currentAvatar.name} is replying...`
                  : liveState === "speaking"
                  ? `${currentAvatar.name} is talking!`
                  : liveState === "listening"
                  ? `${currentAvatar.name} is listening to you!`
                  : `Tap Start Talking to chat with ${currentAvatar.name}!`}
              </p>
            </div>
          );
        })()}

        {/* Error banner with 1-tap retry */}
        {errorMsg && (
          <div className="mt-4 flex max-w-md items-center justify-between gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-medium text-rose-700 shadow-xs">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-5 w-5 shrink-0" />
              <span>{errorMsg}</span>
            </div>
            {!isInCall && (
              <button
                onClick={() => void handleStartCall()}
                className="shrink-0 rounded-full bg-rose-600 px-3 py-1 text-xs font-bold text-white transition hover:bg-rose-700"
              >
                Try Again
              </button>
            )}
          </div>
        )}

        {/* Fallback / tier notice banner */}
        {tierNotice && (
          <div className="mt-3 max-w-md rounded-2xl border border-amber-200 bg-amber-50 px-4 py-2 text-center text-xs font-semibold text-amber-800 shadow-xs">
            {tierNotice}
          </div>
        )}

        {/* Free / Paid mode selector (only visible when Paid key is configured & account allows) */}
        {!isInCall &&
          paidTierAvailable &&
          (account.billingMode === "user_choice" ||
            account.billingMode === "paid_preferred") && (
            <div className="mt-4 flex flex-col items-center gap-1.5">
              <div className="inline-flex items-center rounded-full border border-slate-200 bg-white/90 p-1 shadow-xs backdrop-blur">
                <button
                  type="button"
                  onClick={() => setSelectedTier("free")}
                  className={`rounded-full px-3.5 py-1 text-xs font-bold transition ${
                    selectedTier === "free"
                      ? "bg-emerald-500 text-white shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Miễn phí
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedTier("paid")}
                  className={`inline-flex items-center gap-1 rounded-full px-3.5 py-1 text-xs font-bold transition ${
                    selectedTier === "paid"
                      ? "bg-amber-500 text-white shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  <Sparkles className="h-3 w-3" />
                  Nâng cao (Paid)
                </button>
              </div>
              {quotaUsage && quotaConfig && selectedTier === "paid" && (
                <p className="text-[11px] font-medium text-slate-500">
                  Còn{" "}
                  {Math.max(
                    0,
                    Math.floor(
                      Math.min(
                        quotaConfig.paidDailyMinutes * 60 -
                          quotaUsage.paidSecondsToday,
                        quotaConfig.paidMonthlyMinutes * 60 -
                          quotaUsage.paidSecondsMonth
                      ) / 60
                    )
                  )}{" "}
                  phút Paid (tối đa {quotaConfig.maxSessionMinutes} phút/buổi)
                </p>
              )}
            </div>
          )}

        {/* Live call duration indicator + compact Slower / Repeat controls */}
        {isInCall && (
          <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
            <div className="inline-flex items-center gap-2 rounded-full bg-white/85 px-3.5 py-1.5 text-xs font-bold tabular-nums text-slate-600 shadow-xs backdrop-blur">
              <span
                className={`h-2 w-2 animate-pulse rounded-full ${
                  activeTier === "paid" ? "bg-amber-500" : "bg-emerald-500"
                }`}
              />
              <span>
                {String(Math.floor(elapsedSec / 60)).padStart(2, "0")}:
                {String(elapsedSec % 60).padStart(2, "0")}
              </span>
              {paidTierAvailable && (
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-extrabold ${
                    activeTier === "paid"
                      ? "bg-amber-100 text-amber-800"
                      : "bg-emerald-100 text-emerald-700"
                  }`}
                >
                  {activeTier === "paid" ? "PAID" : "FREE"}
                </span>
              )}
            </div>

            {!isToddler && (
              <>
                <button
                  onClick={handleToggleSlowMode}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold shadow-xs transition ${
                    slowMode
                      ? "border-amber-300 bg-amber-50 text-amber-800"
                      : "border-slate-200/80 bg-white/85 text-slate-600 hover:bg-white hover:text-indigo-600"
                  }`}
                  title="Ask AI to speak slower or return to normal speed"
                >
                  <Gauge className="h-3.5 w-3.5" />
                  <span>{slowMode ? "Slower: On" : "Slower"}</span>
                </button>

                <button
                  onClick={handleRepeatLast}
                  className="inline-flex items-center gap-1.5 rounded-full border border-slate-200/80 bg-white/85 px-3 py-1.5 text-xs font-bold text-slate-600 shadow-xs transition hover:bg-white hover:text-indigo-600"
                  title="Ask AI to repeat clearly"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Repeat</span>
                </button>
              </>
            )}
          </div>
        )}

        {/* Primary Call Controls */}
        <div className="mt-6 flex items-center justify-center gap-4">
          {!isInCall ? (
            <button
              onClick={() => void handleStartCall()}
              disabled={savingSession}
              className={`group relative flex items-center justify-center gap-3 rounded-full bg-emerald-500 font-extrabold text-white shadow-xl transition hover:scale-105 hover:bg-emerald-600 active:scale-95 disabled:opacity-60 ${
                isToddler
                  ? "h-24 px-10 text-2xl"
                  : "h-16 px-9 text-lg"
              }`}
            >
              <Phone className={isToddler ? "h-9 w-9" : "h-6 w-6"} />
              <span>{savingSession ? "Saving..." : "Start Talking"}</span>
            </button>
          ) : (
            <>
              <button
                onClick={handleToggleMute}
                className={`flex items-center justify-center rounded-full border-2 shadow-md transition ${
                  isToddler ? "h-20 w-20" : "h-16 w-16"
                } ${
                  muted
                    ? "border-amber-400 bg-amber-100 text-amber-800"
                    : "border-white bg-white/95 text-slate-700 hover:bg-slate-50"
                }`}
                aria-label={muted ? "Unmute microphone" : "Mute microphone"}
                title={muted ? "Unmute" : "Mute"}
              >
                {muted ? (
                  <MicOff className="h-7 w-7" />
                ) : (
                  <Mic className="h-7 w-7" />
                )}
              </button>

              <button
                onClick={handleEndCall}
                className={`flex items-center justify-center gap-2.5 rounded-full bg-rose-500 font-extrabold text-white shadow-xl transition hover:scale-105 hover:bg-rose-600 active:scale-95 ${
                  isToddler
                    ? "h-20 px-8 text-xl"
                    : "h-16 px-8 text-base"
                }`}
              >
                <PhoneOff className="h-6 w-6" />
                <span>End Call</span>
              </button>
            </>
          )}
        </div>

        {/* In-call Parent Co-Play & Today's Target Words Card */}
        {isInCall &&
          activeVocabPlan &&
          activeVocabPlan.targetWords.length > 0 && (
            <div className="mt-5 w-full max-w-xl rounded-3xl border border-amber-200/80 bg-white/90 px-4 py-3.5 shadow-sm backdrop-blur">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-amber-100 text-xs">
                    👨‍👩‍👧
                  </span>
                  <p className="text-xs font-extrabold text-amber-900">
                    {activeVocabPlan.mode === "placement"
                      ? "Gợi ý Bố/Mẹ — Buổi làm quen đầu tiên"
                      : `Gợi ý Bố/Mẹ hôm nay · ${activeVocabPlan.unitTitle}`}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowParentCoach((prev) => !prev)}
                  className="rounded-full px-2.5 py-0.5 text-[11px] font-bold text-amber-700 hover:bg-amber-50"
                >
                  {showParentCoach ? "Thu gọn" : "Mở xem"}
                </button>
              </div>

              {showParentCoach && (
                <div className="mt-2.5 space-y-2.5">
                  <div className="flex flex-wrap gap-2">
                    {activeVocabPlan.targetWords.map((w) => (
                      <div
                        key={w.id}
                        className="rounded-2xl border border-indigo-100 bg-indigo-50/70 px-3 py-1.5 text-left"
                      >
                        <div className="flex items-baseline gap-1.5">
                          <span className="text-sm font-extrabold text-indigo-900">
                            {w.word}
                          </span>
                          {w.viMeaning && (
                            <span className="text-xs font-medium text-slate-600">
                              ({w.viMeaning})
                            </span>
                          )}
                        </div>
                        {w.example && (
                          <p className="mt-0.5 text-[11px] italic text-indigo-700/90">
                            &ldquo;{w.example}&rdquo;
                          </p>
                        )}
                      </div>
                    ))}
                  </div>

                  {activeVocabPlan.reviewWords.length > 0 && (
                    <p className="text-[11px] text-slate-600">
                      <span className="font-bold text-slate-700">Ôn nhẹ từ cũ:</span>{" "}
                      {activeVocabPlan.reviewWords
                        .map((w) =>
                          w.viMeaning ? `${w.word} (${w.viMeaning})` : w.word
                        )
                        .join(" · ")}
                    </p>
                  )}

                  <p className="rounded-2xl bg-amber-50/80 px-3 py-2 text-[11px] leading-relaxed text-amber-950">
                    {isToddler
                      ? "💡 Mẹo cho Bố/Mẹ: Cầm đồ vật thật hoặc chỉ hình khi AI gọi tên từ. Nếu bé ngại, Bố/Mẹ cứ vui vẻ nói mẫu theo AI trước để bé bắt chước nhé!"
                      : "💡 Mẹo đồng hành: Khuyến khích con nhắc lại chậm, rõ âm cuối khi AI sửa phát âm và đặt từ mới vào cụm câu ngắn."}
                  </p>
                </div>
              )}
            </div>
          )}

        {/* Daily Quick Topics */}
        <section className="mt-8 w-full max-w-3xl">
          <p className="mb-3 text-center text-xs font-bold uppercase tracking-wider text-slate-500">
            {isPlayful ? "Pick a fun topic!" : "Quick Daily Topics"}
          </p>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {topics.map((topic) => (
              <button
                key={topic.id}
                onClick={() => handleSelectTopic(topic)}
                className={`flex flex-col items-center justify-center gap-2 rounded-3xl border-2 px-4 py-4 text-center shadow-sm transition hover:-translate-y-0.5 hover:shadow-md active:scale-95 ${topic.colorClass} ${
                  isToddler ? "min-h-[104px]" : "min-h-[84px]"
                }`}
              >
                <span className={isToddler ? "text-4xl" : "text-2xl"}>
                  {topic.emoji}
                </span>
                <span className="text-sm font-bold leading-tight">
                  {topic.title}
                </span>
              </button>
            ))}
          </div>
        </section>

        {/* Live English Subtitles (with on-demand VI translation) */}
        {showSubtitles && (transcript.length > 0 || liveDraft) && (
          <section className="mt-8 w-full max-w-3xl rounded-3xl border border-white/80 bg-white/85 p-5 shadow-md backdrop-blur">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Live English Subtitles
              </h2>
              <span className="text-xs text-slate-400">
                Tap VI only if you need Vietnamese
              </span>
            </div>

            <div
              ref={subtitlesListRef}
              className="max-h-72 space-y-3 overflow-y-auto pr-1"
            >
              {transcript.map((turn, idx) => (
                <div
                  key={idx}
                  className={`flex flex-col ${
                    turn.role === "user" ? "items-end" : "items-start"
                  }`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm shadow-xs ${
                      turn.role === "user"
                        ? "bg-indigo-600 text-white"
                        : "border border-slate-200 bg-white text-slate-800"
                    }`}
                  >
                    <p className="leading-relaxed">{turn.text}</p>
                    {turn.viTranslation && (
                      <p className="mt-1.5 border-t border-slate-200/60 pt-1.5 text-xs italic opacity-90">
                        VI: {turn.viTranslation}
                      </p>
                    )}
                  </div>
                  {turn.role === "assistant" && (
                    <button
                      onClick={() => handleTranslateTurn(idx)}
                      disabled={translatingIdx === idx}
                      className="mt-1 inline-flex items-center gap-1 px-2 text-[11px] font-semibold text-slate-400 hover:text-indigo-600"
                    >
                      <Languages className="h-3 w-3" />
                      {translatingIdx === idx
                        ? "..."
                        : turn.viTranslation
                        ? "Hide VI"
                        : "VI"}
                    </button>
                  )}
                </div>
              ))}

              {liveDraft && (
                <div
                  className={`flex ${
                    liveDraft.role === "user" ? "justify-end" : "justify-start"
                  }`}
                >
                  <div className="max-w-[85%] rounded-2xl border border-dashed border-slate-300 bg-slate-50 px-4 py-2 text-sm italic text-slate-600">
                    {liveDraft.text}
                  </div>
                </div>
              )}
            </div>
          </section>
        )}
      </main>

      {/* End-of-session summary modal for 9-12 & 13+ */}
      {summary && (
        <SessionSummaryCard
          summary={summary}
          onClose={() => setSummary(null)}
        />
      )}

      {/* In-app Parent Vocabulary Roadmap & Today's Hint Modal */}
      {showRoadmapModal && (
        <VocabRoadmapModal
          accountName={account.name}
          ageGroup={account.ageGroup}
          initialData={vocabData}
          onClose={handleCloseRoadmapModal}
          onDataUpdated={handleVocabDataUpdated}
        />
      )}

      {/* In-app Conversation Session History Modal */}
      <SessionHistoryModal
        open={showHistoryModal}
        onClose={() => setShowHistoryModal(false)}
        accountName={account.name}
      />
    </div>
  );
}
