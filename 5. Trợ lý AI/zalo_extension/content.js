// 100% READ-ONLY observer for Zalo Web (https://chat.zalo.me).
// NEVER clicks, types, or sends messages on Zalo.
(() => {
  const DEFAULT_CLOUD_URL = "https://lan-cloud-orchestrator.vercel.app/api/zalo/ingest";
  const seenKeys = new Set();
  let config = { enabled: false, token: "", cloudUrl: DEFAULT_CLOUD_URL };

  function loadConfig() {
    chrome.storage.local.get(["enabled", "token", "cloudUrl"], (res) => {
      config.enabled = Boolean(res.enabled);
      config.token = (res.token || "").trim();
      config.cloudUrl = (res.cloudUrl || DEFAULT_CLOUD_URL).trim();
    });
  }

  chrome.storage.onChanged.addListener(() => loadConfig());
  loadConfig();

  async function pushToLanCloud(chatTitle, senderName, content) {
    if (!config.enabled || !config.token || !chatTitle || !content) return;
    const cleanContent = content.replace(/\s+/g, " ").trim();
    if (cleanContent.length < 3) return;

    const key = `${chatTitle}|${cleanContent}`.toLowerCase();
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

  function scanVisibleConversations() {
    if (!config.enabled || !config.token) return;

    // 1. Scan conversation list items (left sidebar previews)
    const convItems = document.querySelectorAll('[id^="conv-item"], .msg-item, .conv-item');
    convItems.forEach((item) => {
      const titleEl = item.querySelector(".conv-item-title__name, .truncate, [data-id='txt_Main_ChatName']");
      const msgEl = item.querySelector(".conv-message, .truncate-2, [data-id='txt_Main_LastMsg']");
      const chatTitle = titleEl?.textContent?.trim() || "";
      const preview = msgEl?.textContent?.trim() || "";
      if (chatTitle && preview && !preview.startsWith("Bạn:")) {
        void pushToLanCloud(chatTitle, "", preview);
      }
    });

    // 2. Scan active open chat's latest incoming message bubbles
    const headerTitle =
      document.querySelector(".header-title, [data-id='lbl_ChatTitle'], header .truncate")?.textContent?.trim() || "";
    if (headerTitle) {
      const bubbles = document.querySelectorAll(".chat-message .text, [data-id='txt_MsgText']");
      const lastFew = Array.from(bubbles).slice(-5);
      lastFew.forEach((b) => {
        const text = b.textContent?.trim() || "";
        if (text) {
          void pushToLanCloud(headerTitle, "", text);
        }
      });
    }
  }

  // Passive scan every 15 seconds (gentle on DOM, zero interference)
  setInterval(scanVisibleConversations, 15000);
})();
