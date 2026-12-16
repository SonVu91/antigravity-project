// 100% READ-ONLY observer for Zalo Web (https://chat.zalo.me).
// Strict Whitelist (default: "3s, 3s decor") + Accurate Sender & Active-Conversation Detection + 1-click History Backfill.
// NEVER clicks, types, or sends messages on Zalo.
(() => {
  const DEFAULT_CLOUD_URL = "https://lan-cloud-orchestrator.vercel.app/api/zalo/ingest";
  const DEFAULT_WHITELIST = "3s, 3s decor";
  const BOSS_SELF_LABEL = "Anh Sơn (Bạn)";
  const seenKeys = new Set();
  let config = { enabled: false, token: "", cloudUrl: DEFAULT_CLOUD_URL, whitelist: ["3s", "3s decor"] };

  function foldVi(str) {
    return (str || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "d")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
  }

  function parseWhitelist(raw) {
    const items = (raw || DEFAULT_WHITELIST)
      .split(",")
      .map((s) => foldVi(s))
      .filter(Boolean);
    return items.length > 0 ? items : ["3s", "3s decor"];
  }

  function matchesWhitelist(chatTitle) {
    const folded = foldVi(chatTitle);
    if (!folded) return false;
    return config.whitelist.some((pat) => folded.includes(pat));
  }

  function loadConfig() {
    chrome.storage.local.get(["enabled", "token", "cloudUrl", "whitelist"], (res) => {
      config.enabled = Boolean(res.enabled);
      config.token = (res.token || "").trim();
      config.cloudUrl = (res.cloudUrl || DEFAULT_CLOUD_URL).trim();
      config.whitelist = parseWhitelist(res.whitelist);
    });
  }

  chrome.storage.onChanged.addListener(() => loadConfig());
  loadConfig();

  function isOutgoingElement(el) {
    if (!el) return false;
    const container = el.closest(".chat-item, .message-item, .chat-message, .card") || el;
    const cls = `${container.className || ""} ${el.className || ""}`;
    return /\b(me|is-me|chat-item--me|card--me|msg-me|self)\b/i.test(cls);
  }

  function detectReplyToMe(el) {
    const container = el.closest(".chat-item, .message-item, .chat-message") || el;
    const quoteEl = container.querySelector(".quote-banner, .quote-text, .quote-name, [data-id*='Quote']");
    if (!quoteEl) return false;
    const qText = foldVi(quoteEl.textContent || "");
    return qText.startsWith("ban") || qText.includes("ban:") || qText.includes("son");
  }

  function extractSenderFromContainer(container) {
    if (!container) return "";
    const senderEl = container.querySelector(
      ".message-sender-name, .sender-name, [data-id='txt_SenderName'], .user-name, .chat-item__sender",
    );
    return (senderEl?.textContent || "").replace(/\s+/g, " ").trim();
  }

  function splitPreviewSender(preview) {
    const clean = (preview || "").replace(/\s+/g, " ").trim();
    const match = clean.match(/^([^:]{2,40}):\s+(.+)$/);
    if (!match) return { senderName: "", content: clean, isFromMe: false };
    const rawSender = match[1].trim();
    const body = match[2].trim();
    if (foldVi(rawSender) === "ban" || foldVi(rawSender) === "you") {
      return { senderName: BOSS_SELF_LABEL, content: body, isFromMe: true };
    }
    return { senderName: rawSender, content: body, isFromMe: false };
  }

  async function pushToLanCloud(chatTitle, senderName, content, meta = {}) {
    if (!config.enabled || !config.token || !chatTitle || !content) return;
    if (!matchesWhitelist(chatTitle)) return;

    const cleanContent = content.replace(/\s+/g, " ").trim();
    if (cleanContent.length < 2) return;

    const isFromMe = Boolean(meta.isFromMe);
    const replyToMe = Boolean(meta.replyToMe);
    const resolvedSender = isFromMe ? BOSS_SELF_LABEL : (senderName || "").trim();

    const key = `${foldVi(chatTitle)}|${foldVi(resolvedSender)}|${foldVi(cleanContent)}`;
    if (seenKeys.has(key)) return;
    seenKeys.add(key);
    if (seenKeys.size > 600) {
      const first = seenKeys.values().next().value;
      if (first) seenKeys.delete(first);
    }

    try {
      const res = await fetch(config.cloudUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${config.token}`,
        },
        body: JSON.stringify({
          source: "chrome_ext",
          chatTitle: chatTitle.slice(0, 180),
          senderName: resolvedSender.slice(0, 100),
          content: cleanContent.slice(0, 2500),
          isFromMe,
          replyToMe,
          timestampMs: Date.now(),
        }),
      });
      if (res.ok) {
        chrome.storage.local.set({
          lastSyncAt: new Date().toLocaleTimeString("vi-VN"),
          lastChatTitle: chatTitle.slice(0, 40),
        });
      }
    } catch {
      // Silent retry on next cycle
    }
  }

  function getActiveChatTitle() {
    return (
      document
        .querySelector(".header-title, [data-id='lbl_ChatTitle'], #header .truncate, header .truncate")
        ?.textContent?.trim() || ""
    );
  }

  function scanVisibleConversations() {
    if (!config.enabled || !config.token) return;

    // 1. Scan conversation list previews (only whitelisted groups), parsing "Sender: Message"
    const convItems = document.querySelectorAll('[id^="conv-item"], .msg-item, .conv-item');
    convItems.forEach((item) => {
      const titleEl = item.querySelector(".conv-item-title__name, .truncate, [data-id='txt_Main_ChatName']");
      const msgEl = item.querySelector(".conv-message, .truncate-2, [data-id='txt_Main_LastMsg']");
      const chatTitle = titleEl?.textContent?.trim() || "";
      const preview = msgEl?.textContent?.trim() || "";
      if (chatTitle && preview && matchesWhitelist(chatTitle)) {
        const parsed = splitPreviewSender(preview);
        void pushToLanCloud(chatTitle, parsed.senderName, parsed.content, { isFromMe: parsed.isFromMe });
      }
    });

    // 2. Scan active open chat's latest message items with real sender & isFromMe detection
    const headerTitle = getActiveChatTitle();
    if (headerTitle && matchesWhitelist(headerTitle)) {
      const containers = Array.from(
        document.querySelectorAll(".chat-item, .chat-message, .message-item"),
      ).slice(-12);
      let lastSender = "";
      containers.forEach((el) => {
        const textEl = el.querySelector(".text, [data-id='txt_MsgText'], .card--text");
        if (!textEl) return;
        const text = (textEl.textContent || "").replace(/\s+/g, " ").trim();
        if (!text) return;

        const fromMe = isOutgoingElement(el);
        const replyToMe = detectReplyToMe(el);
        let sender = "";
        if (fromMe) {
          sender = BOSS_SELF_LABEL;
          lastSender = "";
        } else {
          sender = extractSenderFromContainer(el) || lastSender;
          if (sender) lastSender = sender;
        }
        void pushToLanCloud(headerTitle, sender, text, { isFromMe: fromMe, replyToMe });
      });
    }
  }

  // 1-Click History Backfill for currently open whitelisted group
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg?.type !== "SCAN_HISTORY") return;
    if (!config.token) {
      sendResponse({ ok: false, error: "Chưa nhập ZALO_INGEST_TOKEN." });
      return true;
    }

    const chatTitle = getActiveChatTitle();
    if (!chatTitle) {
      sendResponse({ ok: false, error: "Không tìm thấy tên nhóm đang mở trên Zalo Web." });
      return true;
    }
    if (!matchesWhitelist(chatTitle)) {
      sendResponse({
        ok: false,
        error: `Nhóm "${chatTitle}" không thuộc Whitelist (${config.whitelist.join(", ")}) nên bị chặn để bảo mật.`,
      });
      return true;
    }

    const collected = [];
    const localSet = new Set();
    let currentDateLabel = "";
    let lastSender = "";

    const streamNodes = document.querySelectorAll(
      ".chat-date, .date-divider, [data-id='div_Date'], .chat-item, .chat-message, .message-item",
    );

    streamNodes.forEach((el) => {
      if (
        el.classList.contains("chat-date") ||
        el.classList.contains("date-divider") ||
        el.getAttribute("data-id") === "div_Date"
      ) {
        const dTxt = (el.textContent || "").replace(/\s+/g, " ").trim();
        if (dTxt && dTxt.length <= 40) currentDateLabel = dTxt;
        return;
      }

      const textEl = el.querySelector(".text, [data-id='txt_MsgText'], .card--text");
      if (!textEl) return;
      const content = (textEl.textContent || "").replace(/\s+/g, " ").trim();
      if (content.length < 3) return;

      const fromMe = isOutgoingElement(el);
      const replyToMe = detectReplyToMe(el);
      let sender = "";
      if (fromMe) {
        sender = BOSS_SELF_LABEL;
        lastSender = "";
      } else {
        sender = extractSenderFromContainer(el);
        if (sender) lastSender = sender;
        else sender = lastSender;
      }

      const timeEl = el.querySelector(".card-send-time, .message-action-time, .send-time, time");
      const timeRaw = (timeEl?.textContent || "").replace(/\s+/g, " ").trim();
      const timeLabel = [currentDateLabel, timeRaw].filter(Boolean).join(" ").trim();

      const dedupKey = `${timeLabel}|${sender}|${content}`;
      if (localSet.has(dedupKey)) return;
      localSet.add(dedupKey);

      collected.push({
        senderName: sender || "",
        timeLabel: timeLabel.slice(0, 50),
        content: content.slice(0, 2500),
        isFromMe: fromMe,
        replyToMe,
      });
    });

    if (collected.length === 0) {
      const nodes = document.querySelectorAll(".chat-message .text, [data-id='txt_MsgText'], .card--text");
      nodes.forEach((node) => {
        const content = (node.textContent || "").replace(/\s+/g, " ").trim();
        if (content.length >= 3 && !localSet.has(content)) {
          localSet.add(content);
          collected.push({
            senderName: isOutgoingElement(node) ? BOSS_SELF_LABEL : "",
            timeLabel: "",
            content: content.slice(0, 2500),
            isFromMe: isOutgoingElement(node),
            replyToMe: detectReplyToMe(node),
          });
        }
      });
    }

    if (collected.length === 0) {
      sendResponse({ ok: false, error: "Chưa thấy tin nhắn chữ nào trong khung chat đang mở." });
      return true;
    }

    fetch(config.cloudUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${config.token}`,
      },
      body: JSON.stringify({
        mode: "history_backfill",
        source: "chrome_ext",
        chatTitle,
        forceResummarize: true,
        messages: collected.slice(-100),
      }),
    })
      .then((r) => r.json())
      .then((data) => {
        sendResponse({
          ok: Boolean(data.ok),
          chatTitle,
          storedCount: data.storedCount ?? 0,
          actionItemsCount: data.actionItemsCount ?? 0,
          designNotesCount: data.designNotesCount ?? 0,
          droppedCount: data.droppedCount ?? 0,
          error: data.error,
        });
      })
      .catch((err) => {
        sendResponse({ ok: false, error: String(err) });
      });

    return true;
  });

  let scanTimer = null;
  function scheduleFastScan() {
    if (!config.enabled || !config.token) return;
    if (scanTimer) clearTimeout(scanTimer);
    scanTimer = setTimeout(() => {
      scanTimer = null;
      scanVisibleConversations();
    }, 600);
  }

  const observer = new MutationObserver(() => scheduleFastScan());
  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
  }
  window.addEventListener("scroll", scheduleFastScan, true);
  setInterval(scanVisibleConversations, 5000);
})();
