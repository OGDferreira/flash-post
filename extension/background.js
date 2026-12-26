// language: js, file: background.js, runtime: chrome extension MV3 service worker, target: toggle floating panel + hand out per-tab id
chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.id) return;
  try {
    await chrome.tabs.sendMessage(tab.id, { type: "fp-toggle-panel" });
  } catch (e) {
    // content script not injected yet (e.g. chrome:// page) — nothing we can do
  }
});

// each tab keeps its own panel state (storage key keyed by tab id), so starting
// the timer in one tab never reloads another tab.
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === "fp-get-tab-id") {
    sendResponse({ tabId: sender.tab ? sender.tab.id : null });
    return true;
  }
});
