// language: js, file: parser.js, runtime: MV3 service worker (importScripts) + content script + node tests, target: SMS Bower combos
// Single source of truth: domain allow-list, GMAIL----LINK parsing (newline-separated or concatenated), min timer.
(function (root) {
  const ALLOWED_HOSTS = ["smsbower.app", "smsbower.page"]; // smsbower.page = host of the getCodeBySignature links
  const LINK_PATH = "/api/mail/getCodeBySignature";
  const MAX_SETS = 4;
  const MIN_SECONDS = 1;
  const SEP = "----";
  const GMAIL_RE = /^[a-z0-9][a-z0-9.]{4,28}[a-z0-9]@gmail\.com$/i; // gmail local part: 6-30 chars

  // exact host or a real subdomain (dot boundary) — blocks smsbower.app.evil.com / evilsmsbower.app
  function isAllowedHost(hostname) {
    const h = String(hostname || "").toLowerCase().replace(/\.$/, "");
    return ALLOWED_HOSTS.some((d) => h === d || h.endsWith("." + d));
  }

  function clampSeconds(v, fallback) {
    const n = parseInt(v, 10);
    if (!Number.isFinite(n)) return Math.max(MIN_SECONDS, fallback || 30);
    return Math.max(MIN_SECONDS, n);
  }

  // returns {url} or {error}
  function normalizeLink(raw) {
    let s = String(raw || "").trim();
    if (!s) return { error: "link vazio" };
    if (/^http:\/\//i.test(s)) s = "https://" + s.slice(7);
    else if (!/^https:\/\//i.test(s)) {
      if (/^[a-z][a-z0-9+.-]*:/i.test(s) && !/^[^/]*:\d+(\/|$)/.test(s)) return { error: "esquema não permitido" };
      s = "https://" + s;
    }
    let u;
    try { u = new URL(s); } catch (e) { return { error: "link inválido" }; }
    if (u.username || u.password) return { error: "link com credenciais não é permitido" };
    if (!isAllowedHost(u.hostname)) return { error: `domínio não permitido (${u.hostname})` };
    if (u.pathname !== LINK_PATH) return { error: `caminho inesperado (esperado ${LINK_PATH})` };
    if (!u.searchParams.get("s")) return { error: "link sem token (?s=)" };
    return { url: u.href };
  }

  function mode(arr) {
    const c = new Map();
    arr.forEach((x) => c.set(x, (c.get(x) || 0) + 1));
    let best = null, n = 0;
    c.forEach((v, k) => { if (v > n) { best = k; n = v; } });
    return best;
  }

  // splits "…?s=TOKENlocalpart@gmail.com" into link + gmail using the token length seen in the paste
  function splitLinkAndEmail(seg, tokenLen) {
    const q = seg.search(/\?s=/i);
    if (q === -1) return { error: "link sem '?s=' antes do próximo Gmail" };
    const head = seg.slice(0, q + 3);
    const rest = seg.slice(q + 3);
    if (!/@gmail\.com$/i.test(rest)) return { error: "conjunto incompleto: falta o Gmail seguinte" };
    const cuts = [];
    for (let k = 1; k < rest.length; k++) if (GMAIL_RE.test(rest.slice(k))) cuts.push(k);
    if (!cuts.length) return { error: "não achei um Gmail válido colado ao fim do link" };
    if (tokenLen && cuts.includes(tokenLen)) return { link: head + rest.slice(0, tokenLen), email: rest.slice(tokenLen) };
    return { error: "dados concatenados ambíguos (tokens de tamanhos diferentes): separe cada conjunto em uma linha" };
  }

  // returns {sets:[{gmail,url}], errors:[string]}
  function parseSets(text) {
    const errors = [];
    const chunks = String(text || "").split(/\s+/).filter(Boolean);
    if (!chunks.length) return { sets: [], errors: ["nada para ler: cole GMAIL----LINK"] };

    // lone link without gmail (legacy behaviour)
    if (chunks.length === 1 && !chunks[0].includes(SEP)) {
      const n = normalizeLink(chunks[0]);
      return n.url ? { sets: [{ gmail: "", url: n.url }], errors: [] } : { sets: [], errors: [`conjunto sem '----': ${n.error}`] };
    }

    // token length = length of the token that ends each chunk (last segment is always a bare link)
    const lens = [];
    chunks.forEach((c) => {
      const segs = c.split(SEP);
      const last = segs[segs.length - 1];
      const m = /\?s=([^\s]+)$/i.exec(last);
      if (segs.length > 1 && m) lens.push(m[1].length);
    });
    const tokenLen = mode(lens);

    const pairs = [];
    chunks.forEach((chunk, ci) => {
      const tag = `trecho ${ci + 1}`;
      const segs = chunk.split(SEP);
      if (segs.length < 2) { errors.push(`${tag}: incompleto, sem '----' (${chunk.slice(0, 40)})`); return; }
      let email = segs[0];
      for (let i = 1; i < segs.length; i++) {
        let link, nextEmail = null;
        if (i < segs.length - 1) {
          const r = splitLinkAndEmail(segs[i], tokenLen);
          if (r.error) { errors.push(`${tag}: ${r.error}`); return; }
          link = r.link; nextEmail = r.email;
        } else link = segs[i];
        pairs.push({ email, link, tag });
        email = nextEmail;
      }
    });

    const sets = [];
    const seen = new Set();
    pairs.forEach((p, i) => {
      const label = `conjunto ${i + 1}`;
      if (!GMAIL_RE.test(p.email)) { errors.push(`${label}: Gmail inválido (${p.email.slice(0, 40)})`); return; }
      const n = normalizeLink(p.link);
      if (!n.url) { errors.push(`${label} (${p.email}): ${n.error}`); return; }
      const key = p.email.toLowerCase() + "|" + n.url;
      if (seen.has(key)) return; // exact duplicate
      seen.add(key);
      sets.push({ gmail: p.email, url: n.url });
    });
    if (sets.length > MAX_SETS) errors.push(`máximo de ${MAX_SETS} conjuntos (encontrei ${sets.length})`);
    return { sets: sets.slice(0, MAX_SETS), errors };
  }

  const api = { ALLOWED_HOSTS, LINK_PATH, MAX_SETS, MIN_SECONDS, isAllowedHost, clampSeconds, normalizeLink, parseSets };
  root.SBParser = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof self !== "undefined" ? self : globalThis);
