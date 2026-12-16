const DEFAULT_URL = "https://lan-cloud-orchestrator.vercel.app/api/zalo/ingest";

chrome.storage.local.get(["enabled", "token", "cloudUrl", "lastSyncAt", "lastChatTitle"], (res) => {
  document.getElementById("token").value = res.token || "";
  document.getElementById("cloudUrl").value = res.cloudUrl || DEFAULT_URL;
  document.getElementById("enabled").checked = Boolean(res.enabled);
  if (res.lastSyncAt) {
    document.getElementById("status").textContent = `Đồng bộ gần nhất: ${res.lastSyncAt} (${res.lastChatTitle || ""})`;
  }
});

document.getElementById("saveBtn").addEventListener("click", () => {
  const token = document.getElementById("token").value.trim();
  const cloudUrl = document.getElementById("cloudUrl").value.trim() || DEFAULT_URL;
  const enabled = document.getElementById("enabled").checked;
  chrome.storage.local.set({ token, cloudUrl, enabled }, () => {
    document.getElementById("status").textContent = enabled
      ? "✅ Đã lưu & BẬT đồng bộ Read-Only (hãy mở tab chat.zalo.me)."
      : "⏸️ Đã lưu (đang tạm tắt).";
  });
});
