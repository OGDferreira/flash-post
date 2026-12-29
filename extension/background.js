// language: js, file: background.js, runtime: chrome extension MV3 service worker, target: SMS Bower session (open sets, split view, refresh-all)
importScripts("parser.js");
const SB = self.SBParser;
const SESSION_KEY = "sb_session";

// ---- serialized storage access (service worker can be woken by several messages at once) ----
let queue = Promise.resolve();
function locked(fn) {
  const run = queue.then(fn, fn);
  queue = run.catch(() => {});
  return run;
}
const readSession = async () => (await chrome.storage.local.get(SESSION_KEY))[SESSION_KEY] || null;
const writeSession = (s) => chrome.storage.local.set({ [SESSION_KEY]: s });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function senderOk(sender) {
  try {
    const u = new URL(sender.url || (sender.tab && sender.tab.url) || "");
    return u.protocol === "https:" && SB.isAllowedHost(u.hostname) && !!sender.tab;
  } catch (e) { return false; }
}

chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.id || !tab.url) return;
  try {
    const u = new URL(tab.url);
    if (u.protocol !== "https:" || !SB.isAllowedHost(u.hostname)) return; // only smsbower
    await chrome.tabs.sendMessage(tab.id, { type: "sb-toggle-panel" });
  } catch (e) {}
});

// ---- layout helpers ----
async function workArea(win) {
  try {
    const ds = await chrome.system.display.getInfo();
    const cx = (win.left || 0) + (win.width || 0) / 2, cy = (win.top || 0) + (win.height || 0) / 2;
    const d = ds.find((x) => cx >= x.bounds.left && cx < x.bounds.left + x.bounds.width && cy >= x.bounds.top && cy < x.bounds.top + x.bounds.height)
      || ds.find((x) => x.isPrimary) || ds[0];
    return d.workArea;
  } catch (e) {
    return { left: 0, top: 0, width: win.width || 1280, height: win.height || 800 };
  }
}
async function place(windowId, r) {
  await chrome.windows.update(windowId, { state: "normal" }).catch(() => {});
  await chrome.windows.update(windowId, { left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height), focused: true });
}
function grid(area, n) {
  const cols = n <= 2 ? n : 2, rows = Math.ceil(n / cols), w = area.width / cols, h = area.height / rows;
  return Array.from({ length: n }, (_, i) => ({ left: area.left + (i % cols) * w, top: area.top + Math.floor(i / cols) * h, width: w, height: h }));
}

async function isSplit(aId, bId) {
  try {
    const [a, b] = await Promise.all([chrome.tabs.get(aId), chrome.tabs.get(bId)]);
    return a.splitViewId != null && a.splitViewId !== -1 && a.splitViewId === b.splitViewId;
  } catch (e) { return false; }
}
async function verifySplit(aId, bId) {
  for (let i = 0; i < 6; i++) { if (await isSplit(aId, bId)) return true; await sleep(150); }
  return false;
}

// creates `url` in the anchor's window, active, native split with the anchor
async function splitBeside(anchorId, url) {
  const anchor = await chrome.tabs.get(anchorId);
  let tab;
  try {
    tab = await chrome.tabs.create({ windowId: anchor.windowId, url, active: true, splitWithTabId: anchorId });
  } catch (e) {
    tab = await chrome.tabs.create({ windowId: anchor.windowId, url, active: true, index: anchor.index + 1 });
    try { await chrome.tabs.createSplit([anchorId, tab.id]); } catch (e2) {}
  }
  return { tab, split: await verifySplit(anchorId, tab.id) };
}

const rec = (set, tab) => ({ id: crypto.randomUUID(), gmail: set.gmail, url: set.url, tabId: tab.id, windowId: tab.windowId });

async function openSets(senderTab, sets, running, seconds) {
  const native = typeof chrome.tabs.createSplit === "function";
  const out = { ok: true, layout: "single", warnings: [] };
  const records = [], pairs = [];
  const win = await chrome.windows.get(senderTab.windowId);

  await chrome.tabs.update(senderTab.id, { url: sets[0].url, active: true });
  records.push(rec(sets[0], senderTab));

  if (sets.length >= 2 && native) {
    const a = await splitBeside(senderTab.id, sets[1].url);
    records.push(rec(sets[1], a.tab));
    pairs.push([senderTab.id, a.tab.id]);
    let allSplit = a.split;
    out.layout = "native-split-2";
    if (sets.length >= 3) {
      const w = await chrome.windows.create({ url: sets[2].url, focused: true, state: "normal" });
      const t2 = w.tabs[0];
      records.push(rec(sets[2], t2));
      out.layout = "native-split-2+window";
      if (sets.length === 4) {
        const b = await splitBeside(t2.id, sets[3].url);
        records.push(rec(sets[3], b.tab));
        pairs.push([t2.id, b.tab.id]);
        allSplit = allSplit && b.split;
        out.layout = "native-split-2+native-split-2";
      }
      const area = await workArea(win);
      const [left, right] = grid(area, 2);
      await place(senderTab.windowId, left);
      await place(w.id, right);
      out.warnings.push("Chrome só tem divisão nativa de 2 páginas: 3-4 conjuntos = janelas lado a lado, cada uma com divisão nativa.");
    }
    if (!allSplit) { out.ok = false; out.warnings.push("não consegui confirmar a divisão nativa (splitViewId) — veja chrome://flags / versão do Chrome."); }
    await chrome.tabs.update(senderTab.id, { active: true }).catch(() => {});
  } else if (sets.length >= 2) {
    // Chrome < 155: no split API at all. Say so and tile real windows instead.
    out.layout = "windows-fallback";
    out.warnings.push("Este Chrome não tem a API de divisão de abas (precisa Chrome 155+). Abri janelas lado a lado — NÃO é a divisão nativa.");
    const created = [];
    for (let i = 1; i < sets.length; i++) {
      const w = await chrome.windows.create({ url: sets[i].url, focused: true, state: "normal" });
      records.push(rec(sets[i], w.tabs[0]));
      created.push(w.id);
    }
    const area = await workArea(win);
    const rects = grid(area, sets.length);
    await place(senderTab.windowId, rects[0]);
    for (let i = 0; i < created.length; i++) await place(created[i], rects[i + 1]);
  }

  await writeSession({ sets: records, pairs, running: !!running, seconds, layout: out.layout, ts: Date.now() });
  out.count = records.length;
  return out;
}

// re-pairs a split that Chrome/user broke, so the arrangement survives monitoring
async function ensureSplits(s) {
  if (typeof chrome.tabs.createSplit !== "function") return;
  for (const [a, b] of s.pairs || []) {
    if (await isSplit(a, b)) continue;
    try { await chrome.tabs.createSplit([a, b]); } catch (e) {}
  }
}

let lastRefresh = 0;
async function refreshAll(senderTab) {
  const now = Date.now();
  if (now - lastRefresh < 700) return { ok: true, skipped: true }; // rapid double-click / overlap guard
  lastRefresh = now;
  const s = await readSession();
  let ids = (s && s.sets || []).map((x) => x.tabId);
  if (!ids.includes(senderTab.id) && !(s && s.sets && s.sets.length)) ids = [senderTab.id];
  const res = await Promise.allSettled(ids.map((id) => chrome.tabs.reload(id)));
  return { ok: true, count: res.filter((r) => r.status === "fulfilled").length };
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || typeof msg.type !== "string" || !msg.type.startsWith("sb-")) return;
  if (!senderOk(sender)) { sendResponse({ ok: false, errors: ["domínio não permitido"] }); return; }
  const tab = sender.tab;

  if (msg.type === "sb-get-tab-id") { sendResponse({ tabId: tab.id }); return; }

  if (msg.type === "sb-open") {
    locked(async () => {
      const { sets, errors } = SB.parseSets(msg.text);
      if (errors.length || !sets.length) return { ok: false, errors: errors.length ? errors : ["nenhum conjunto válido"] };
      const seconds = SB.clampSeconds(msg.seconds, 30);
      const r = await openSets(tab, sets, msg.running, seconds);
      return { ...r, errors: [] };
    }).then(sendResponse, (e) => sendResponse({ ok: false, errors: ["falha ao abrir: " + (e && e.message)] }));
    return true;
  }

  if (msg.type === "sb-session") { // start | stop | seconds — single writer, every tab reacts via storage.onChanged
    locked(async () => {
      const s = await readSession();
      if (!s) return { ok: false };
      if (msg.action === "start") { s.running = true; await ensureSplits(s); }
      else if (msg.action === "stop") s.running = false;
      else if (msg.action === "seconds") s.seconds = SB.clampSeconds(msg.seconds, s.seconds);
      s.ts = Date.now();
      await writeSession(s);
      return { ok: true };
    }).then(sendResponse, () => sendResponse({ ok: false }));
    return true;
  }

  if (msg.type === "sb-refresh-now") {
    refreshAll(tab).then(sendResponse, () => sendResponse({ ok: false }));
    return true;
  }
});

chrome.tabs.onRemoved.addListener((tabId) => locked(async () => {
  const s = await readSession();
  if (!s || !s.sets.some((x) => x.tabId === tabId)) return;
  s.sets = s.sets.filter((x) => x.tabId !== tabId);
  s.pairs = (s.pairs || []).filter((p) => !p.includes(tabId));
  await writeSession(s);
}));
