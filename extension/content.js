// language: js, file: content.js, runtime: chrome extension content script (MV3), target: any page
// Floating panel: Código (1 clique copia) -> Gmail (1 clique copia) -> Url (2 cliques cola+navega) -> Configuração do atualizar (timer com auto-reload)
(() => {
  if (window.__fpPanelInjected) return;
  window.__fpPanelInjected = true;

  const STORE_KEY_BASE = "fp_state_v1";
  let STORE_KEY = STORE_KEY_BASE; // overwritten with a per-tab key once the tab id is known
  const CODE_RE = /\{"status":\s*\d+,\s*"code":\s*"(\d{3,10})",\s*"all_codes":\s*\[([^\]]*)\]\}/;

  const defaults = {
    seconds: 30,
    running: false,
    target: 0,          // epoch ms when next reload fires
    gmail: "",
    urlValue: "",
    visible: true,
    pos: { top: 20, right: 20 },
  };

  let state = { ...defaults };
  let tickHandle = null;
  let scanHandle = null;

  // ---------- per-tab identity ----------
  function getTabId() {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage({ type: "fp-get-tab-id" }, (res) => {
          if (chrome.runtime.lastError || !res || res.tabId == null) {
            resolve(null);
            return;
          }
          resolve(res.tabId);
        });
      } catch (e) {
        resolve(null);
      }
    });
  }

  // ---------- storage ----------
  function load() {
    return new Promise((resolve) => {
      chrome.storage.local.get([STORE_KEY], (res) => {
        state = { ...defaults, ...(res[STORE_KEY] || {}) };
        resolve();
      });
    });
  }
  function save() {
    chrome.storage.local.set({ [STORE_KEY]: state });
  }

  // ---------- build DOM ----------
  const panel = document.createElement("div");
  panel.id = "fp-panel";
  panel.innerHTML = `
    <div id="fp-header">
      <span class="fp-title">⚡ Flash Post</span>
      <span class="fp-actions">
        <button id="fp-min" title="Minimizar">—</button>
      </span>
    </div>
    <div id="fp-body">
      <div class="fp-section">
        <div id="fp-code-row">
          <div id="fp-code" class="fp-empty">----</div>
          <div id="fp-code-pos" class="fp-hidden-pos"></div>
        </div>
        <div id="fp-gmail" class="fp-empty">sem gmail</div>
      </div>
      <div class="fp-section">
        <input id="fp-url-input" type="text" placeholder="2x clique: cola e vai" />
      </div>
      <div class="fp-section fp-config-row">
        <input id="fp-seconds" type="number" min="3" step="1" />
        <button id="fp-toggle-btn">Iniciar</button>
      </div>
      <div id="fp-countdown">parado</div>
    </div>
    <div id="fp-toast"></div>
  `;

  const minHandle = document.createElement("div");
  minHandle.id = "fp-handle-min";
  minHandle.className = "fp-hidden";
  minHandle.textContent = "⚡";
  minHandle.title = "Mostrar painel Flash Post";

  document.documentElement.appendChild(panel);
  document.documentElement.appendChild(minHandle);

  const els = {
    header: panel.querySelector("#fp-header"),
    min: panel.querySelector("#fp-min"),
    code: panel.querySelector("#fp-code"),
    codePos: panel.querySelector("#fp-code-pos"),
    gmail: panel.querySelector("#fp-gmail"),
    urlInput: panel.querySelector("#fp-url-input"),
    seconds: panel.querySelector("#fp-seconds"),
    toggleBtn: panel.querySelector("#fp-toggle-btn"),
    countdown: panel.querySelector("#fp-countdown"),
    toast: panel.querySelector("#fp-toast"),
  };

  function toast(msg) {
    els.toast.textContent = msg;
    els.toast.classList.add("fp-show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => els.toast.classList.remove("fp-show"), 1100);
  }

  async function copyText(text, label) {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      toast(`${label} copiado!`);
    } catch (e) {
      // fallback via hidden textarea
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
    panel.classList.toggle("fp-hidden", !state.visible);
    minHandle.classList.toggle("fp-hidden", state.visible);
  }

  function renderGmail() {
    if (state.gmail) {
      els.gmail.textContent = state.gmail;
      els.gmail.classList.remove("fp-empty");
    } else {
      els.gmail.textContent = "sem gmail";
      els.gmail.classList.add("fp-empty");
    }
  }

  function renderUrlInput() {
    els.urlInput.value = state.urlValue || "";
  }

  function renderTimerUI() {
    els.seconds.value = state.seconds;
    els.toggleBtn.textContent = state.running ? "Parar" : "Iniciar";
    els.toggleBtn.classList.toggle("fp-running", state.running);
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
      // JSON may live outside visible text (e.g. inside a <pre>, script tag or data attr)
      try {
        match = CODE_RE.exec(document.documentElement.innerHTML || "");
      } catch (e) {}
    }
    const code = match ? match[1] : null; // "code" é sempre o mais recente, independente da ordem de all_codes
    const allCodesRaw = match ? match[2] : "";
    const list = [...allCodesRaw.matchAll(/"(\d+)"/g)].map((m) => m[1]);
    const idx = code ? list.indexOf(code) : -1;
    const position = idx !== -1 ? idx + 1 : list.length; // posição do código atual dentro de all_codes
    if (code !== lastCode) {
      lastCode = code;
      if (code) {
        els.code.textContent = code;
        els.code.classList.remove("fp-empty");
        els.codePos.textContent = `${position}º`;
        els.codePos.classList.remove("fp-hidden-pos");
      } else {
        els.code.textContent = "----";
        els.code.classList.add("fp-empty");
        els.codePos.textContent = "";
        els.codePos.classList.add("fp-hidden-pos");
      }
    }
  }

  // ---------- timer / auto reload ----------
  function clearTick() {
    if (tickHandle) {
      clearInterval(tickHandle);
      tickHandle = null;
    }
  }

  function startTick() {
    clearTick();
    tickHandle = setInterval(tick, 250);
    tick();
  }

  function tick() {
    if (!state.running) {
      els.countdown.innerHTML = "parado";
      return;
    }
    const remainingMs = state.target - Date.now();
    if (remainingMs <= 0) {
      // schedule next cycle before reload so it survives the reload
      state.target = Date.now() + Math.max(3, state.seconds) * 1000;
      save();
      location.reload();
      return;
    }
    const remaining = Math.ceil(remainingMs / 1000);
    els.countdown.innerHTML = `atualiza em <b>${remaining}s</b>`;
  }

  function startTimer() {
    state.running = true;
    state.target = Date.now() + Math.max(3, state.seconds) * 1000;
    save();
    renderTimerUI();
    startTick();
  }

  function stopTimer() {
    state.running = false;
    save();
    renderTimerUI();
    clearTick();
    els.countdown.innerHTML = "parado";
  }

  // ---------- events ----------
  els.code.addEventListener("click", () => copyText(els.code.textContent, "Código"));
  els.gmail.addEventListener("click", () => {
    if (state.gmail) copyText(state.gmail, "Gmail");
  });

  let urlClickCount = 0;
  let urlClickTimer = null;
  els.urlInput.addEventListener("dblclick", async () => {
    try {
      const clip = (await navigator.clipboard.readText()).trim();
      if (!clip) {
        toast("área de transferência vazia");
        return;
      }
      const sep = "----";
      let gmail = "";
      let urlPart = clip;
      const idx = clip.indexOf(sep);
      if (idx !== -1) {
        gmail = clip.slice(0, idx).trim();
        urlPart = clip.slice(idx + sep.length).trim();
      }
      if (!/^https?:\/\//i.test(urlPart)) {
        urlPart = "https://" + urlPart;
      }
      state.gmail = gmail;
      state.urlValue = urlPart;
      save();
      renderGmail();
      renderUrlInput();
      toast("colado! abrindo...");
      setTimeout(() => {
        location.href = urlPart;
      }, 150);
    } catch (e) {
      toast("sem permissão de clipboard");
    }
  });
  // manual edits persist too
  els.urlInput.addEventListener("input", () => {
    state.urlValue = els.urlInput.value;
    save();
  });
  els.urlInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      let v = els.urlInput.value.trim();
      if (!v) return;
      if (!/^https?:\/\//i.test(v)) v = "https://" + v;
      location.href = v;
    }
  });

  els.seconds.addEventListener("change", () => {
    const v = Math.max(3, parseInt(els.seconds.value, 10) || defaults.seconds);
    state.seconds = v;
    els.seconds.value = v;
    save();
  });

  els.toggleBtn.addEventListener("click", () => {
    if (state.running) stopTimer();
    else startTimer();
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
    if (msg && msg.type === "fp-toggle-panel") {
      state.visible = !state.visible;
      save();
      renderVisibility();
    }
  });

  // react to changes made from another tab/instance
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local" || !changes[STORE_KEY]) return;
    const nv = changes[STORE_KEY].newValue;
    if (!nv) return;
    state = { ...defaults, ...nv };
    renderGmail();
    applyPos();
    renderVisibility();
    renderTimerUI();
  });

  // ---------- init ----------
  async function init() {
    const tabId = await getTabId();
    STORE_KEY = tabId != null ? `${STORE_KEY_BASE}_tab_${tabId}` : STORE_KEY_BASE;
    await load();
    applyPos();
    renderVisibility();
    renderGmail();
    renderUrlInput();
    renderTimerUI();
    scanCode();

    if (state.running) {
      // resume countdown across the reload that just happened
      startTick();
    } else {
      els.countdown.innerHTML = "parado";
    }

    scanHandle = setInterval(scanCode, 1000);
    const mo = new MutationObserver(() => scanCode());
    mo.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  }

  init();
})();
