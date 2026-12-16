const DEFAULT_URL = "https://lan-cloud-orchestrator.vercel.app/api/zalo/ingest";
const DEFAULT_WHITELIST = "3s, 3s decor";

const statusEl = document.getElementById("status");

chrome.storage.local.get(["enabled", "token", "cloudUrl", "whitelist", "lastSyncAt", "lastChatTitle"], (res) => {
  document.getElementById("token").value = res.token || "";
  document.getElementById("whitelist").value = res.whitelist || DEFAULT_WHITELIST;
  document.getElementById("cloudUrl").value = res.cloudUrl || DEFAULT_URL;
  document.getElementById("enabled").checked = Boolean(res.enabled);
  if (res.lastSyncAt) {
    statusEl.textContent = `Đồng bộ gần nhất: ${res.lastSyncAt} (${res.lastChatTitle || ""})`;
  }
});

document.getElementById("saveBtn").addEventListener("click", () => {
  const token = document.getElementById("token").value.trim();
  const whitelist = document.getElementById("whitelist").value.trim() || DEFAULT_WHITELIST;
  const cloudUrl = document.getElementById("cloudUrl").value.trim() || DEFAULT_URL;
  const enabled = document.getElementById("enabled").checked;
  chrome.storage.local.set({ token, whitelist, cloudUrl, enabled }, () => {
    statusEl.style.color = "#34d399";
    statusEl.textContent = enabled
      ? `✅ Đã lưu & BẬT đồng bộ (Whitelist: ${whitelist}).`
      : "⏸️ Đã lưu (đang tạm tắt).";
  });
});

document.getElementById("scanHistoryBtn").addEventListener("click", () => {
  statusEl.style.color = "#38bdf8";
  statusEl.textContent = "⏳ Đang quét lịch sử khung chat đang mở...";
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    if (!tab?.id || !(tab.url || "").startsWith("https://chat.zalo.me")) {
      statusEl.style.color = "#fb7185";
      statusEl.textContent = "❌ Hãy mở tab https://chat.zalo.me và chọn nhóm 3s / 3s decor trước.";
      return;
    }
    chrome.tabs.sendMessage(tab.id, { type: "SCAN_HISTORY" }, (res) => {
      if (chrome.runtime.lastError || !res) {
        statusEl.style.color = "#fb7185";
        statusEl.textContent = "❌ Hãy tải lại (F5) tab Zalo Web sau khi cập nhật Extension rồi thử lại.";
        return;
      }
      if (!res.ok) {
        statusEl.style.color = "#fb7185";
        statusEl.textContent = `⚠️ ${res.error || "Quét lịch sử thất bại."}`;
        return;
      }
      statusEl.style.color = "#34d399";
      statusEl.textContent = `✅ Đã quét "${res.chatTitle}": lưu ${res.storedCount} tin, rút ra ${res.actionItemsCount} đầu mục việc (đã gửi 1 bản tóm tắt lên Telegram)!`;
    });
  });
});
