// MV3 service worker — Chrome/Edge/Brave
const TARGET_URL = "https://www.instagram.com/accounts/emailsignup/";

async function close_other_tabs(keep_tab) {
  const tabs = await chrome.tabs.query({ windowId: keep_tab.windowId });
  const ids = tabs.map((t) => t.id).filter((id) => id !== keep_tab.id);
  if (ids.length) await chrome.tabs.remove(ids);
}

async function wipe_browsing_data() {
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
}

// ordem importa: fecha as abas primeiro pra nenhuma recriar cookie/storage depois do wipe
async function reset_and_go(tab) {
  await close_other_tabs(tab);
  await wipe_browsing_data();
  await chrome.tabs.update(tab.id, { url: TARGET_URL, active: true, pinned: false });
}

chrome.runtime.onMessage.addListener((msg, sender, send_response) => {
  if (msg?.type !== "wipe_and_go" || !sender.tab?.id) return;
  reset_and_go(sender.tab)
    .then(() => send_response({ ok: true }))
    .catch((err) => send_response({ ok: false, error: String(err) }));
  return true; // resposta assíncrona
});

// atalho de teclado: funciona também em páginas onde o content script não roda (chrome://, nova aba)
chrome.commands.onCommand.addListener(async (cmd) => {
  if (cmd !== "wipe_and_go") return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.id) reset_and_go(tab).catch(console.error);
});
