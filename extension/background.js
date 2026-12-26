// language: js, file: background.js, runtime: chrome extension MV3 service worker, target: toggle floating panel
chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.id) return;
  try {
    await chrome.tabs.sendMessage(tab.id, { type: "fp-toggle-panel" });
  } catch (e) {
    // content script not injected yet (e.g. chrome:// page) — nothing we can do
  }
});
