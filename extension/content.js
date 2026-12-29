// language: js, file: content.js, runtime: chrome extension content script (MV3), target: smsbower.app / smsbower.page only
// Floating panel: Código (1 clique copia) -> Gmail (1 clique copia) -> Url/combos (2 cliques cola+abre) -> Atualizar (timer >=1s + ATUALIZAR AGORA)
(() => {
  const SB = window.SBParser;
  if (!SB || location.protocol !== "https:" || !SB.isAllowedHost(location.hostname)) return; // domain gate
  if (window.__sbPanelInjected) return;
  window.__sbPanelInjected = true;

  const STORE_KEY_BASE = "sb_state_v1";
  const SESSION_KEY = "sb_session";
  let STORE_KEY = STORE_KEY_BASE; // per-tab key once the tab id is known
  const CODE_RE = /\{"status":\s*\d+,\s*"code":\s*"(\d{3,10})",\s*"all_codes":\s*\[([^\]]*)\]\}/;

  const defaults = {
    seconds: 30,
    running: false,
    target: 0,          // epoch ms when this tab's next reload fires
    gmail: "",
    urlValue: "",
    visible: true,
    pos: { top: 20, right: 20 },
  };

  let state = { ...defaults };
  let myTabId = null;
  let session = null;   // shared {sets, running, seconds} when this tab belongs to a multi-set session
  let mySet = null;     // this tab's entry in session.sets
  let tickHandle = null;
  let reloading = false;

  const send = (msg) => new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage(msg, (res) => resolve(chrome.runtime.lastError ? null : res));
    } catch (e) { resolve(null); }
  });

  // ---------- storage ----------
  function load() {
    return new Promise((resolve) => {
      chrome.storage.local.get([STORE_KEY, SESSION_KEY], (res) => {
        state = { ...defaults, ...(res[STORE_KEY] || {}) };
        session = res[SESSION_KEY] || null;
        resolve();
      });
    });
  }
  function save() {
    chrome.storage.local.set({ [STORE_KEY]: state });
  }

  // effective timer config: session-wide when this tab is in a session, otherwise per-tab
  const cfg = () => (mySet && session ? { running: !!session.running, seconds: SB.clampSeconds(session.seconds, 30) }
    : { running: !!state.running, seconds: SB.clampSeconds(state.seconds, 30) });

  // ---------- build DOM ----------
  const panel = document.createElement("div");
  panel.id = "sb-panel";
  panel.innerHTML = `
    <div id="sb-header">
      <span class="sb-title">⚡ SMS Bower <span id="sb-badge"></span></span>
      <span class="sb-actions">
        <button id="sb-min" title="Minimizar">—</button>
      </span>
    </div>
    <div id="sb-body">
      <div class="sb-section">
        <div id="sb-code-row">
          <div id="sb-code" class="sb-empty">----</div>
          <div id="sb-code-pos" class="sb-hidden-pos"></div>
        </div>
        <div id="sb-gmail" class="sb-empty">sem gmail</div>
      </div>
      <div class="sb-section">
        <input id="sb-url-input" type="text" placeholder="2x clique: cola GMAIL----LINK (até 4) e vai" />
        <div id="sb-msg" class="sb-hidden-msg"></div>
      </div>
      <div class="sb-section sb-config-row">
        <input id="sb-seconds" type="number" min="1" step="1" />
        <button id="sb-toggle-btn">Iniciar</button>
        <button id="sb-refresh-btn" title="Atualiza todas as páginas agora, sem mexer no timer">ATUALIZAR AGORA</button>
      </div>
      <div id="sb-countdown">parado</div>
    </div>
    <div id="sb-toast"></div>
  `;

  const minHandle = document.createElement("div");
  minHandle.id = "sb-handle-min";
  minHandle.className = "sb-hidden";
  minHandle.textContent = "⚡";
  minHandle.title = "Mostrar painel SMS Bower";

  document.documentElement.appendChild(panel);
  document.documentElement.appendChild(minHandle);

  const els = {
    header: panel.querySelector("#sb-header"),
    badge: panel.querySelector("#sb-badge"),
    min: panel.querySelector("#sb-min"),
    code: panel.querySelector("#sb-code"),
    codePos: panel.querySelector("#sb-code-pos"),
    gmail: panel.querySelector("#sb-gmail"),
    urlInput: panel.querySelector("#sb-url-input"),
    msg: panel.querySelector("#sb-msg"),
    seconds: panel.querySelector("#sb-seconds"),
    toggleBtn: panel.querySelector("#sb-toggle-btn"),
    refreshBtn: panel.querySelector("#sb-refresh-btn"),
    countdown: panel.querySelector("#sb-countdown"),
    toast: panel.querySelector("#sb-toast"),
  };

  function toast(msg) {
    els.toast.textContent = msg;
    els.toast.classList.add("sb-show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => els.toast.classList.remove("sb-show"), 1100);
  }

  function showMsgs(lines, kind) {
    if (!lines || !lines.length) {
      els.msg.classList.add("sb-hidden-msg");
      els.msg.textContent = "";
      return;
    }
    els.msg.textContent = lines.join("\n");
    els.msg.classList.toggle("sb-warn", kind === "warn");
    els.msg.classList.remove("sb-hidden-msg");
  }

  async function copyText(text, label) {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      toast(`${label} copiado!`);
    } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        toast(`${label} copiado!`);
      } catch (e2) {
        toast("falhou ao copiar");
      }
      ta.remove();
    }
  }

  // ---------- render ----------
  function applyPos() {
    panel.style.top = state.pos.top + "px";
    panel.style.right = state.pos.right + "px";
    minHandle.style.top = state.pos.top + "px";
    minHandle.style.right = state.pos.right + "px";
  }

  function renderVisibility() {
    panel.classList.toggle("sb-hidden", !state.visible);
    minHandle.classList.toggle("sb-hidden", state.visible);
  }

  function renderGmail() {
    if (state.gmail) {
      els.gmail.textContent = state.gmail;
      els.gmail.classList.remove("sb-empty");
    } else {
      els.gmail.textContent = "sem gmail";
      els.gmail.classList.add("sb-empty");
    }
  }

  function renderUrlInput() {
    if (document.activeElement !== els.urlInput) els.urlInput.value = state.urlValue || "";
  }

  function renderTimerUI() {
    const c = cfg();
    if (document.activeElement !== els.seconds) els.seconds.value = c.seconds;
    els.toggleBtn.textContent = c.running ? "Parar" : "Iniciar";
    els.toggleBtn.classList.toggle("sb-running", c.running);
    if (mySet && session) {
      const idx = session.sets.findIndex((s) => s.tabId === myTabId);
      els.badge.textContent = session.sets.length > 1 ? `${idx + 1}/${session.sets.length}` : "";
    } else els.badge.textContent = "";
  }

  // session -> this tab's set (gmail + link) and timer
  function applySession() {
    mySet = session && session.sets ? session.sets.find((s) => s.tabId === myTabId) || null : null;
    if (mySet) {
      state.gmail = mySet.gmail;
      state.urlValue = mySet.url;
      save();
    }
    renderGmail();
    renderUrlInput();
    renderTimerUI();
    const c = cfg();
    if (c.running) {
      state.target = Date.now() + c.seconds * 1000;
      startTick();
    } else {
      clearTick();
      els.countdown.innerHTML = "parado";
    }
  }

  // ---------- code scanning ----------
  let lastCode = null;
  function scanCode() {
    let text;
    try {
      text = document.documentElement.innerText || "";
    } catch (e) {
      text = "";
    }
    let match = CODE_RE.exec(text);
    if (!match) {
      try {
        match = CODE_RE.exec(document.documentElement.innerHTML || "");
      } catch (e) {}
    }
    const code = match ? match[1] : null; // "code" é sempre o mais recente
    const allCodesRaw = match ? match[2] : "";
    const list = [...allCodesRaw.matchAll(/"(\d+)"/g)].map((m) => m[1]);
    const idx = code ? list.indexOf(code) : -1;
    const position = idx !== -1 ? idx + 1 : list.length;
    if (code !== lastCode) {
      lastCode = code;
      if (code) {
        els.code.textContent = code;
        els.code.classList.remove("sb-empty");
        els.codePos.textContent = `${position}º`;
        els.codePos.classList.remove("sb-hidden-pos");
      } else {
        els.code.textContent = "----";
        els.code.classList.add("sb-empty");
        els.codePos.textContent = "";
        els.codePos.classList.add("sb-hidden-pos");
      }
    }
  }

  // ---------- timer / auto reload (each tab reloads itself: independent per Gmail+link) ----------
  function clearTick() {
    if (tickHandle) {
      clearInterval(tickHandle);
      tickHandle = null;
    }
  }

  function startTick() {
    clearTick();
    tickHandle = setInterval(tick, 200);
    tick();
  }

  function tick() {
    const c = cfg();
    if (!c.running) {
      els.countdown.innerHTML = "parado";
      return;
    }
    const remainingMs = state.target - Date.now();
    if (remainingMs <= 0) {
      if (reloading) return; // a reload is already in flight
      reloading = true;
      state.target = Date.now() + c.seconds * 1000;
      save();
      location.reload();
      return;
    }
    const remaining = Math.ceil(remainingMs / 1000);
    els.countdown.innerHTML = `atualiza em <b>${remaining}s</b>`;
  }

  function startTimer() {
    if (mySet) { send({ type: "sb-session", action: "start" }); return; } // storage.onChanged starts every tab
    state.running = true;
    state.target = Date.now() + cfg().seconds * 1000;
    save();
    renderTimerUI();
    startTick();
  }

  function stopTimer() {
    if (mySet) { send({ type: "sb-session", action: "stop" }); return; }
    state.running = false;
    save();
    renderTimerUI();
    clearTick();
    els.countdown.innerHTML = "parado";
  }

  // ---------- open sets (paste) ----------
  async function openFrom(text) {
    showMsgs([]);
    const parsed = SB.parseSets(text); // fast local validation, background re-validates
    if (parsed.errors.length || !parsed.sets.length) {
      showMsgs(parsed.errors.length ? parsed.errors : ["nenhum conjunto válido"]);
      toast("dados inválidos");
      return;
    }
    const c = cfg();
    toast(parsed.sets.length > 1 ? `abrindo ${parsed.sets.length} páginas...` : "colado! abrindo...");
    const res = await send({ type: "sb-open", text, running: c.running, seconds: c.seconds });
    if (!res) { showMsgs(["sem resposta da extensão (recarregue a página)"]); return; }
    if (res.errors && res.errors.length) { showMsgs(res.errors); return; }
    if (res.warnings && res.warnings.length) showMsgs(res.warnings, "warn");
  }

  // ---------- events ----------
  els.code.addEventListener("click", () => copyText(els.code.textContent, "Código"));
  els.gmail.addEventListener("click", () => {
    if (state.gmail) copyText(state.gmail, "Gmail");
  });

  els.urlInput.addEventListener("dblclick", async () => {
    try {
      const clip = (await navigator.clipboard.readText()).trim();
      if (!clip) {
        toast("área de transferência vazia");
        return;
      }
      els.urlInput.value = clip;
      openFrom(clip);
    } catch (e) {
      toast("sem permissão de clipboard");
    }
  });
  els.urlInput.addEventListener("input", () => {
    state.urlValue = els.urlInput.value;
    save();
  });
  els.urlInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const v = els.urlInput.value.trim();
      if (v) openFrom(v);
    }
  });

  els.seconds.addEventListener("change", () => {
    const v = SB.clampSeconds(els.seconds.value, defaults.seconds); // never below 1s
    els.seconds.value = v;
    if (mySet) { send({ type: "sb-session", action: "seconds", seconds: v }); return; }
    state.seconds = v;
    if (state.running) state.target = Date.now() + v * 1000;
    save();
  });

  els.toggleBtn.addEventListener("click", () => {
    if (cfg().running) stopTimer();
    else startTimer();
  });

  // manual refresh of every monitored page; timer/interval untouched; spam-safe
  let refreshLock = false;
  els.refreshBtn.addEventListener("click", async () => {
    if (refreshLock) return;
    refreshLock = true;
    els.refreshBtn.classList.add("sb-busy");
    reloading = true; // keeps this tab's own timer from double-reloading while background reloads it
    const res = await send({ type: "sb-refresh-now" });
    if (!res || !res.ok) { reloading = false; toast("falhou ao atualizar"); }
    else if (res.skipped) { reloading = false; toast("já atualizando..."); }
    else toast(`atualizando ${res.count}...`);
    setTimeout(() => {
      refreshLock = false;
      reloading = false;
      els.refreshBtn.classList.remove("sb-busy");
    }, 800);
  });

  els.min.addEventListener("click", () => {
    state.visible = false;
    save();
    renderVisibility();
  });
  minHandle.addEventListener("click", () => {
    state.visible = true;
    save();
    renderVisibility();
  });

  // dragging
  (function enableDrag() {
    let dragging = false;
    let startX = 0, startY = 0, startTop = 0, startRight = 0;
    els.header.addEventListener("mousedown", (e) => {
      dragging = true;
      startX = e.clientX;
      startY = e.clientY;
      startTop = state.pos.top;
      startRight = state.pos.right;
      e.preventDefault();
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      state.pos.top = Math.max(0, startTop + dy);
      state.pos.right = Math.max(0, startRight - dx);
      applyPos();
    });
    window.addEventListener("mouseup", () => {
      if (dragging) {
        dragging = false;
        save();
      }
    });
  })();

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.type === "sb-toggle-panel") {
      state.visible = !state.visible;
      save();
      renderVisibility();
    }
  });

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local") return;
    if (changes[SESSION_KEY]) {
      session = changes[SESSION_KEY].newValue || null;
      applySession();
    }
    if (changes[STORE_KEY] && changes[STORE_KEY].newValue) {
      const nv = changes[STORE_KEY].newValue;
      const keepTarget = state.target;
      state = { ...defaults, ...nv, target: Math.max(keepTarget, nv.target || 0) };
      renderGmail();
      applyPos();
      renderVisibility();
      renderTimerUI();
    }
  });

  // ---------- init ----------
  async function init() {
    const res = await send({ type: "sb-get-tab-id" });
    myTabId = res && res.tabId != null ? res.tabId : null;
    STORE_KEY = myTabId != null ? `${STORE_KEY_BASE}_tab_${myTabId}` : STORE_KEY_BASE;
    await load();
    mySet = session && session.sets ? session.sets.find((s) => s.tabId === myTabId) || null : null;
    if (mySet) { state.gmail = mySet.gmail; state.urlValue = mySet.url; }
    applyPos();
    renderVisibility();
    renderGmail();
    renderUrlInput();
    renderTimerUI();
    scanCode();

    if (cfg().running) {
      // count from page load so a 1s interval never reloads before the page is even up
      state.target = Date.now() + cfg().seconds * 1000;
      save();
      startTick();
    } else {
      els.countdown.innerHTML = "parado";
    }

    setInterval(scanCode, 1000);
    const mo = new MutationObserver(() => scanCode());
    mo.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  }

  init();
})();
