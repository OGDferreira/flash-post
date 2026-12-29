// MV3 service worker — Chrome/Edge/Brave
const TARGET_URL = "https://www.instagram.com/accounts/emailsignup/";

async function wipe_and_redirect(tab_id) {
  await chrome.browsingData.remove(
    { since: 0 },
    {
      cache: true,
      cacheStorage: true,
      cookies: true,
      localStorage: true,
      indexedDB: true,
      serviceWorkers: true,
      fileSystems: true,
      webSQL: true
    }
  );
  await chrome.tabs.update(tab_id, { url: TARGET_URL });
}

chrome.runtime.onMessage.addListener((msg, sender, send_response) => {
  if (msg?.type !== "wipe_and_go" || !sender.tab?.id) return;
  wipe_and_redirect(sender.tab.id)
    .then(() => send_response({ ok: true }))
    .catch((err) => send_response({ ok: false, error: String(err) }));
  return true; // resposta assíncrona
});
