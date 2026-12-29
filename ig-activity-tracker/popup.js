// JavaScript, Chrome MV3 popup: controles + geração do .txt
const $ = (id) => document.getElementById(id);
let state = { recording: false, startedAt: null, events: [] };

const pad = (n, l = 2) => String(n).padStart(l, '0');
const hms = (ms, withMs = false) => {
  ms = Math.max(0, ms);
  const s = Math.floor(ms / 1000);
  const base = `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
  return withMs ? `${base}.${pad(ms % 1000, 3)}` : base;
};
const clock = (t) => { const d = new Date(t); return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };
const stamp = (t) => { const d = new Date(t); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${clock(t)}`; };
const fileStamp = (t) => stamp(t).replace(/[-:]/g, '').replace(' ', '-');

async function load() {
  const r = await chrome.storage.local.get(['recording', 'startedAt', 'events']);
  state = { recording: !!r.recording, startedAt: r.startedAt || null, events: r.events || [] };
  render();
}

function render() {
  const ev = state.events;
  $('dot').classList.toggle('on', state.recording);
  $('status').textContent = state.recording ? 'Gravando' : 'Parado';
  $('toggle').textContent = state.recording ? 'Parar gravação' : 'Iniciar gravação';
  $('toggle').classList.toggle('on', state.recording);
  $('nClicks').textContent = ev.filter((e) => e.type === 'click').length;
  $('nScrolls').textContent = ev.filter((e) => e.type === 'scroll').length;
  $('nEvents').textContent = ev.length;
  $('download').disabled = !ev.length;
  tick();
}

function tick() {
  if (!state.startedAt) { $('timer').textContent = '00:00:00'; return; }
  const last = state.events.length ? state.events[state.events.length - 1].t : state.startedAt;
  $('timer').textContent = hms((state.recording ? Date.now() : last) - state.startedAt);
}
setInterval(tick, 500);

$('toggle').onclick = async () => {
  if (state.recording) {
    await chrome.storage.local.set({ recording: false });
  } else {
    const startedAt = state.events.length && state.startedAt ? state.startedAt : Date.now();
    await chrome.storage.local.set({ recording: true, startedAt });
  }
};

$('clear').onclick = async () => {
  if (!confirm('Apagar todos os dados gravados?')) return;
  await chrome.storage.local.set({ recording: false, events: [], startedAt: null });
};

$('download').onclick = () => {
  const events = [...state.events].sort((a, b) => a.t - b.t);
  const text = buildReport(events, state.startedAt || (events[0] && events[0].t) || Date.now());
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = `instagram-atividade-${fileStamp(Date.now())}.txt`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
};

chrome.storage.onChanged.addListener((_c, area) => { if (area === 'local') load(); });

// ---------- relatório ----------
function pageName(p) {
  if (!p || p === '/') return 'Feed (/)';
  if (p.startsWith('/explore')) return `Explorar (${p})`;
  if (p.startsWith('/reels') || p.startsWith('/reel/')) return `Reels (${p})`;
  if (p.startsWith('/direct')) return `Direct (${p})`;
  if (p.startsWith('/stories')) return `Stories (${p})`;
  if (p.startsWith('/p/')) return `Post (${p})`;
  return p;
}

function buildReport(events, startedAt) {
  const clicks = events.filter((e) => e.type === 'click');
  const scrolls = events.filter((e) => e.type === 'scroll');
  const navs = events.filter((e) => e.type === 'nav');
  const tabs = new Set(events.map((e) => e.tab).filter(Boolean));
  const multiTab = tabs.size > 1;
  const end = events.length ? events[events.length - 1].t : startedAt;

  // top botões
  const byBtn = new Map();
  for (const c of clicks) byBtn.set(c.name, (byBtn.get(c.name) || 0) + 1);
  const top = [...byBtn.entries()].sort((a, b) => b[1] - a[1]).slice(0, 15);

  // tempo por página (por aba, descontando aba oculta e pausas)
  const perPath = {};
  const cur = {};
  const add = (p, ms) => { if (p && ms > 0) perPath[p] = (perPath[p] || 0) + ms; };
  const close = (tab, t) => { const c = cur[tab]; if (c && c.since != null) { add(c.path, t - c.since); c.since = null; } };
  for (const e of events) {
    if (e.type === 'marker' && e.state === 'stop') { for (const tab of Object.keys(cur)) close(tab, e.t); continue; }
    if (e.type === 'marker') continue;
    const tab = e.tab || 0;
    if (e.type === 'nav') { close(tab, e.t); cur[tab] = { path: e.to, since: e.t }; }
    else if (e.type === 'visibility') {
      if (e.state === 'hidden') close(tab, e.t);
      else if (cur[tab]) cur[tab].since = e.t;
    }
  }
  for (const tab of Object.keys(cur)) close(tab, end);
  const pages = Object.entries(perPath).sort((a, b) => b[1] - a[1]);

  const L = [];
  L.push('RELATÓRIO DE ATIVIDADE — INSTAGRAM');
  L.push('='.repeat(60));
  L.push(`Gerado em .......: ${stamp(Date.now())}`);
  L.push(`Início ..........: ${stamp(startedAt)}`);
  L.push(`Último evento ...: ${stamp(end)}`);
  L.push(`Duração .........: ${hms(end - startedAt)}`);
  L.push(`Cliques .........: ${clicks.length}`);
  L.push(`Scrolls .........: ${scrolls.length}`);
  L.push(`Navegações ......: ${navs.length}`);
  L.push('');
  L.push('BOTÕES MAIS CLICADOS');
  L.push('-'.repeat(60));
  if (!top.length) L.push('(nenhum clique)');
  for (const [n, c] of top) L.push(`${String(c).padStart(4)}x  ${n}`);
  L.push('');
  L.push('TEMPO POR PÁGINA');
  L.push('-'.repeat(60));
  if (!pages.length) L.push('(sem dados)');
  for (const [p, ms] of pages) L.push(`${hms(ms)}  ${pageName(p)}`);
  L.push('');
  L.push('LINHA DO TEMPO   [tempo desde o início] hora  EVENTO  detalhes');
  L.push('-'.repeat(60));

  for (const e of events) {
    const head = `[${hms(e.t - startedAt, true)}] ${clock(e.t)}  `;
    const tab = multiTab && e.tab ? `  (aba ${e.tab})` : '';
    let line;
    switch (e.type) {
      case 'click':
        line = `CLIQUE      "${e.name}"  <${e.kind}>${e.href ? '  → ' + e.href : ''}  pos(${e.x},${e.y})  em ${e.path}`;
        break;
      case 'scroll': {
        const dir = e.axis === 'v' ? (e.dist > 0 ? '↓ descendo' : '↑ subindo') : (e.dist > 0 ? '→ direita' : '← esquerda');
        line = `SCROLL      ${dir} ${Math.abs(e.dist)}px  (${e.from} → ${e.to})  ${(e.dur / 1000).toFixed(1)}s  [${e.where}]  em ${e.path}`;
        break;
      }
      case 'nav':
        line = `NAVEGAÇÃO   ${e.from == null ? '(início)' : e.from} → ${e.to}${e.title ? '  "' + e.title + '"' : ''}`;
        break;
      case 'visibility':
        line = `ABA         ${e.state === 'hidden' ? 'oculta (saiu da aba)' : 'visível (voltou)'}`;
        break;
      case 'marker':
        line = `GRAVAÇÃO    ${e.state === 'start' ? 'INICIADA' : 'PARADA'}`;
        break;
      default:
        line = JSON.stringify(e);
    }
    L.push(head + line + tab);
  }
  L.push('');
  L.push('--- fim ---');
  return L.join('\n');
}

load();
