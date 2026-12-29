// JavaScript, Chrome MV3 content script, instagram.com
// grava cliques (nome do botão), scroll, navegação e aba visível/oculta. nada sai do navegador.
(() => {
  if (window.__igTrackerLoaded) return;
  window.__igTrackerLoaded = true;

  let recording = false;
  let buffer = [];
  let lastPath = location.pathname;

  const clean = (s, n = 80) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);

  function push(ev) {
    if (!recording) return;
    ev.t = Date.now();
    ev.path = location.pathname;
    buffer.push(ev);
  }

  function flush() {
    if (!buffer.length) return;
    const events = buffer;
    buffer = [];
    try {
      const p = chrome.runtime.sendMessage({ type: 'events', events });
      if (p && p.catch) p.catch(() => {});
    } catch (_) { /* extension context invalidated (extensão recarregada) */ }
  }

  chrome.storage.local.get('recording', (r) => { recording = !!r.recording; });
  chrome.storage.onChanged.addListener((ch, area) => {
    if (area !== 'local' || !ch.recording) return;
    recording = !!ch.recording.newValue;
    if (recording) {
      lastPath = location.pathname;
      push({ type: 'nav', from: null, to: location.pathname, title: clean(document.title, 60) });
    } else {
      flush();
    }
  });

  setInterval(flush, 1000);
  addEventListener('pagehide', flush);

  // ---------- cliques ----------
  const INTERACTIVE =
    'button,a,[role="button"],[role="link"],[role="tab"],[role="menuitem"],[role="switch"],' +
    '[role="checkbox"],[role="option"],input,textarea,select,summary,label,[contenteditable="true"]';

  function describe(target) {
    const hit = target.closest ? target.closest(INTERACTIVE) : null;
    const el = hit || target;
    const tag = el.tagName ? el.tagName.toLowerCase() : 'node';
    const role = el.getAttribute && el.getAttribute('role');
    const isField = tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;

    let name = el.getAttribute('aria-label') || el.getAttribute('title') || '';
    if (!name && isField) {
      // nunca lê o valor digitado, só o rótulo do campo
      name = el.getAttribute('placeholder') || el.getAttribute('name') || 'campo de texto';
    }
    if (!name && !isField) {
      const inner = el.querySelector && el.querySelector('[aria-label], svg title, img[alt]');
      if (inner) name = inner.getAttribute('aria-label') || inner.getAttribute('alt') || inner.textContent;
    }
    if (!name && hit && !isField) name = hit.innerText || hit.textContent;
    if (!name && el.getAttribute && el.getAttribute('alt')) name = el.getAttribute('alt');
    if (!name && el.href) {
      try { name = new URL(el.href, location.href).pathname; } catch (_) {}
    }
    if (!name && !hit) name = '(área sem botão)';

    let href = '';
    if (el.href) {
      try { href = new URL(el.href, location.href).pathname; } catch (_) {}
    }
    return { name: clean(name) || '(sem nome)', kind: role || tag, href };
  }

  document.addEventListener('click', (e) => {
    if (!e.isTrusted || !recording || !(e.target instanceof Element)) return;
    const d = describe(e.target);
    push({ type: 'click', name: d.name, kind: d.kind, href: d.href, x: Math.round(e.clientX), y: Math.round(e.clientY) });
  }, true);

  // ---------- scroll (agrupa em rajadas, loga quando para 300ms) ----------
  const states = new WeakMap();
  const isDoc = (t) => t === document || t === document.documentElement || t === document.body;
  const posOf = (t) => (isDoc(t) ? { x: scrollX, y: scrollY } : { x: t.scrollLeft, y: t.scrollTop });
  const nameOf = (t) => {
    if (isDoc(t)) return 'página';
    const r = t.getAttribute && t.getAttribute('role');
    return clean((t.getAttribute && t.getAttribute('aria-label')) || t.tagName.toLowerCase() + (r ? `[${r}]` : ''), 40);
  };

  document.addEventListener('scroll', (e) => {
    if (!recording) return;
    const t = e.target;
    const key = isDoc(t) ? document : t;
    const p = posOf(t);
    let s = states.get(key);
    if (!s) { s = { end: isDoc(t) ? { x: 0, y: 0 } : p, from: null, t0: 0, timer: 0 }; states.set(key, s); }
    if (!s.from) { s.from = s.end; s.t0 = Date.now(); }
    clearTimeout(s.timer);
    s.timer = setTimeout(() => {
      const to = posOf(t);
      const dx = to.x - s.from.x, dy = to.y - s.from.y;
      const dur = Date.now() - s.t0 - 300;
      const vertical = Math.abs(dy) >= Math.abs(dx);
      const dist = vertical ? dy : dx;
      if (Math.abs(dist) >= 8) {
        push({
          type: 'scroll', where: nameOf(t), axis: vertical ? 'v' : 'h',
          dist: Math.round(dist), from: Math.round(vertical ? s.from.y : s.from.x),
          to: Math.round(vertical ? to.y : to.x), dur: Math.max(dur, 0),
        });
      }
      s.end = to;
      s.from = null;
    }, 300);
  }, { capture: true, passive: true });

  // ---------- navegação SPA ----------
  setInterval(() => {
    if (location.pathname === lastPath) return;
    const from = lastPath;
    lastPath = location.pathname;
    push({ type: 'nav', from, to: lastPath, title: clean(document.title, 60) });
  }, 400);

  // ---------- aba visível / oculta ----------
  document.addEventListener('visibilitychange', () => {
    push({ type: 'visibility', state: document.visibilityState });
    if (document.visibilityState === 'hidden') flush();
  });
})();
