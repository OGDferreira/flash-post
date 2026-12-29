// JavaScript, Chrome MV3 service worker
// recebe eventos das abas, grava em chrome.storage.local em fila (sem corrida entre abas), controla o badge REC.
let queue = Promise.resolve();

function append(items) {
  queue = queue
    .then(async () => {
      const { events = [] } = await chrome.storage.local.get('events');
      events.push(...items);
      await chrome.storage.local.set({ events });
    })
    .catch((e) => console.error('[ig-tracker] storage', e));
}

function setBadge(on) {
  chrome.action.setBadgeText({ text: on ? 'REC' : '' });
  chrome.action.setBadgeBackgroundColor({ color: '#d62828' });
}

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg && msg.type === 'events' && Array.isArray(msg.events)) {
    const tab = sender.tab ? sender.tab.id : 0;
    append(msg.events.map((e) => ({ ...e, tab })));
  }
});

chrome.storage.onChanged.addListener((ch, area) => {
  if (area !== 'local' || !ch.recording) return;
  const on = !!ch.recording.newValue;
  setBadge(on);
  append([{ type: 'marker', state: on ? 'start' : 'stop', t: Date.now(), tab: 0 }]);
});

const syncBadge = () => chrome.storage.local.get('recording').then((r) => setBadge(!!r.recording));
chrome.runtime.onStartup.addListener(syncBadge);
chrome.runtime.onInstalled.addListener(syncBadge);
