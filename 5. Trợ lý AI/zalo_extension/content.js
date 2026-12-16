// 100% READ-ONLY observer for Zalo Web (https://chat.zalo.me).
// Strict Whitelist (default: "3s, 3s decor") + 1-click History Backfill.
// NEVER clicks, types, or sends messages on Zalo.
(() => {
  const DEFAULT_CLOUD_URL = "https://lan-cloud-orchestrator.vercel.app/api/zalo/ingest";
  const DEFAULT_WHITELIST = "3s, 3s decor";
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

  async function pushToLanCloud(chatTitle, senderName, content) {
    if (!config.enabled || !config.token || !chatTitle || !content) return;
    if (!matchesWhitelist(chatTitle)) return;

    const cleanContent = content.replace(/\s+/g, " ").trim();
    if (cleanContent.length < 3) return;

    const key = `${foldVi(chatTitle)}|${foldVi(cleanContent)}`;
    if (seenKeys.has(key)) return;
    seenKeys.add(key);
    if (seenKeys.size > 500) {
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
          senderName: (senderName || chatTitle).slice(0, 100),
          content: cleanContent.slice(0, 2500),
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

    // 1. Scan conversation list previews (only whitelisted groups)
    const convItems = document.querySelectorAll('[id^="conv-item"], .msg-item, .conv-item');
    convItems.forEach((item) => {
      const titleEl = item.querySelector(".conv-item-title__name, .truncate, [data-id='txt_Main_ChatName']");
      const msgEl = item.querySelector(".conv-message, .truncate-2, [data-id='txt_Main_LastMsg']");
      const chatTitle = titleEl?.textContent?.trim() || "";
      const preview = msgEl?.textContent?.trim() || "";
      if (chatTitle && preview && !preview.startsWith("Bạn:") && matchesWhitelist(chatTitle)) {
        void pushToLanCloud(chatTitle, "", preview);
      }
    });

    // 2. Scan active open chat's latest bubbles (only if group matches whitelist)
    const headerTitle = getActiveChatTitle();
    if (headerTitle && matchesWhitelist(headerTitle)) {
      const bubbles = document.querySelectorAll(".chat-message .text, [data-id='txt_MsgText'], .card--text");
      Array.from(bubbles)
        .slice(-5)
        .forEach((b) => {
          const text = b.textContent?.trim() || "";
          if (text) {
            void pushToLanCloud(headerTitle, "", text);
          }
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

    // Walk message items in chronological order, tracking date divider, sender name & send time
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
      if (content.length < 4) return;

      const senderEl = el.querySelector(".message-sender-name, .sender-name, [data-id='txt_SenderName']");
      const sender = (senderEl?.textContent || "").replace(/\s+/g, " ").trim();
      if (sender) lastSender = sender;

      const timeEl = el.querySelector(".card-send-time, .message-action-time, .send-time, time");
      const timeRaw = (timeEl?.textContent || "").replace(/\s+/g, " ").trim();
      const timeLabel = [currentDateLabel, timeRaw].filter(Boolean).join(" ").trim();

      const dedupKey = `${timeLabel}|${content}`;
      if (localSet.has(dedupKey)) return;
      localSet.add(dedupKey);

      collected.push({
        senderName: sender || lastSender || chatTitle,
        timeLabel: timeLabel.slice(0, 50),
        content: content.slice(0, 2500),
      });
    });

    // Fallback if Zalo DOM wrapper class changed
    if (collected.length === 0) {
      const nodes = document.querySelectorAll(".chat-message .text, [data-id='txt_MsgText'], .card--text");
      nodes.forEach((node) => {
        const content = (node.textContent || "").replace(/\s+/g, " ").trim();
        if (content.length >= 4 && !localSet.has(content)) {
          localSet.add(content);
          collected.push({ senderName: chatTitle, timeLabel: "", content: content.slice(0, 2500) });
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

    return true; // keep async message channel open
  });

  // Real-time capture on DOM changes and fast scrolling (600ms debounce) so quick glances are never missed!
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
