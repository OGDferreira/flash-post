import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CreditCard, ExternalLink, Hourglass, Play, QrCode, RotateCcw, UserX, X } from "lucide-react";

import { apiRequest } from "@/services/api";
import { useBotApi } from "../editor/apiBase";
import { useBotMedia } from "../editor/MediaGrid";
import type { ButtonStyle, FlowDefinition } from "../types";
import { simulate, CURRENCY_META, type SimButton, type SimCurrency, type SimMessage } from "./simulate";

const ALLOWED = new Set(["B", "STRONG", "I", "EM", "U", "INS", "S", "STRIKE", "DEL", "CODE", "PRE", "A", "BLOCKQUOTE", "TG-SPOILER", "SPAN", "BR"]);

/** The owner's Telegram HTML, reduced to the tags Telegram shows (anything else becomes text). */
function safeHtml(html: string): string {
  if (typeof DOMParser === "undefined") return html.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c] ?? c);
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html");
  const clean = (node: Node, out: Node) => {
    node.childNodes.forEach((child) => {
      if (child.nodeType === Node.TEXT_NODE) {
        out.appendChild(document.createTextNode(child.textContent ?? ""));
        return;
      }
      if (child.nodeType !== Node.ELEMENT_NODE) return;
      const el = child as Element;
      if (!ALLOWED.has(el.tagName)) {
        clean(el, out);
        return;
      }
      const copy = document.createElement(el.tagName === "TG-SPOILER" ? "span" : el.tagName.toLowerCase());
      if (el.tagName === "A") {
        const href = el.getAttribute("href") ?? "";
        if (/^https?:\/\//i.test(href)) copy.setAttribute("href", href);
        copy.setAttribute("target", "_blank");
        copy.setAttribute("rel", "noreferrer");
      }
      if (el.tagName === "TG-SPOILER" || (el.tagName === "SPAN" && el.classList.contains("tg-spoiler"))) {
        copy.setAttribute("class", "sim-spoiler");
      }
      clean(el, copy);
      out.appendChild(copy);
    });
  };
  const wrapper = document.createElement("div");
  clean(doc.body.firstChild as Node, wrapper);
  return wrapper.innerHTML;
}

function Media({ id, spoiler }: { id: string; spoiler?: boolean }) {
  const api = useBotApi();
  const library = useBotMedia();
  const item = library.data?.media.find((media) => media.id === id);
  const preview = useQuery({
    queryKey: [...api.mediaKey, "preview", id],
    queryFn: () => apiRequest<{ url: string }>(api.mediaPreviewUrl(id)),
    enabled: Boolean(item),
    retry: false,
    staleTime: 50 * 60_000,
  });
  const url = preview.data?.url;
  const blur = spoiler ? "blur-xl" : "";
  if (item?.kind === "audio") {
    // Voice note bubble: a real player so the funnel test is audible.
    return (
      <div className="flex items-center gap-2 rounded-lg bg-black/30 px-2 py-1.5">
        <span className="text-[13px]">🎤</span>
        {url ? (
          <audio className="h-8 w-44 max-w-full" controls preload="none" src={url} />
        ) : (
          <span className="text-[11px] text-white/60">carregando…</span>
        )}
      </div>
    );
  }
  return (
    <div className="relative aspect-square overflow-hidden rounded-lg bg-black/30">
      {url && item?.kind === "video" ? (
        // Autoplay muted + loop = a GIF-like animated preview; the frame itself is the thumbnail.
        <video autoPlay className={`size-full object-cover ${blur}`} loop muted playsInline preload="metadata" src={`${url}#t=0.1`} />
      ) : url ? (
        <img alt="" className={`size-full object-cover ${blur}`} loading="lazy" src={url} />
      ) : (
        <div className="grid size-full place-items-center text-[10px] text-white/60">{item ? "carregando…" : "mídia removida"}</div>
      )}
      {spoiler && <span className="absolute inset-0 grid place-items-center text-[10px] font-semibold text-white">spoiler</span>}
    </div>
  );
}

const STYLE: Record<ButtonStyle, string> = {
  default: "bg-[#2b5278] text-white",
  primary: "bg-[#3390ec] text-white",
  success: "bg-[#31b545] text-white",
  danger: "bg-[#e53935] text-white",
};

function Bubble({ message, onTap, onCopy }: { message: SimMessage; onTap: (action: string) => void; onCopy: () => void }) {
  if (message.from === "note") {
    return (
      <p className="mx-auto max-w-[90%] rounded-full bg-black/35 px-3 py-1 text-center text-[11px] text-white/85">{message.text}</p>
    );
  }
  if (message.from === "user") {
    return (
      <div className="ml-auto max-w-[80%] rounded-2xl rounded-br-md bg-[#2b5278] px-3 py-2 text-sm text-white">{message.text}</div>
    );
  }
  const media = message.media ?? [];
  return (
    <div className="max-w-[88%] space-y-1">
      <div className="overflow-hidden rounded-2xl rounded-bl-md bg-[#182533] text-sm text-white">
        {message.qr && (
          <div className="mx-auto mt-2 grid aspect-square w-40 place-items-center rounded-lg bg-white text-black">
            <div className="text-center">
              <QrCode className="mx-auto" size={64} />
              <p className="mt-1 text-[10px] font-semibold">QR Code do Pix (simulado)</p>
            </div>
          </div>
        )}
        {media.length > 0 && (
          <div className={`grid gap-1 p-1 ${media.length > 1 ? "grid-cols-2" : ""}`}>
            {media.slice(0, 4).map((id) => <Media id={id} key={id} spoiler={message.spoiler} />)}
          </div>
        )}
        {(message.text || message.code) && (
          <div className="space-y-2 whitespace-pre-wrap break-words px-3 py-2 [&_a]:text-[#6ab2f2] [&_a]:underline [&_blockquote]:border-l-2 [&_blockquote]:border-[#6ab2f2] [&_blockquote]:pl-2 [&_code]:rounded [&_code]:bg-black/30 [&_code]:px-1 [&_.sim-spoiler]:rounded [&_.sim-spoiler]:bg-white/40 [&_.sim-spoiler]:text-transparent">
            {message.text && <div dangerouslySetInnerHTML={{ __html: safeHtml(message.text) }} />}
            {message.code && (
              <button
                className="block w-full break-all rounded-lg bg-black/35 p-2 text-left font-mono text-[11px] text-[#9fd3ff]"
                onClick={onCopy}
                title="Toque para copiar (simulado)"
                type="button"
              >
                {message.code}
              </button>
            )}
          </div>
        )}
      </div>
      {message.buttons?.map((row, index) => (
        <div className="flex gap-1" key={index}>
          {row.map((button: SimButton, j) => (
            <button
              className={`flex min-h-9 flex-1 items-center justify-center gap-1 rounded-lg px-2 text-xs font-medium ${STYLE[button.style ?? "default"]} ${button.action || button.copy ? "active:opacity-80" : "opacity-90"}`}
              key={j}
              onClick={() => {
                if (button.action) onTap(button.action);
                else if (button.copy) onCopy();
                else if (button.url) window.open(button.url, "_blank", "noopener");
              }}
              type="button"
            >
              {button.label}
              {button.url && <ExternalLink size={11} />}
            </button>
          ))}
        </div>
      ))}
    </div>
  );
}

/** Test the funnel: a Telegram-like chat that runs the funnel being edited, with simulated
 *  payment. Nothing real happens: no Pix, no charge, no message on Telegram. */
export function FlowSimulator({ flow, onClose }: { flow: FlowDefinition; onClose?: () => void }) {
  const [started, setStarted] = useState(false);
  const [actions, setActions] = useState<string[]>([]);
  const [toast, setToast] = useState<string | null>(null);
  const [currency, setCurrency] = useState<SimCurrency | null>(null);
  const result = useMemo(() => simulate(flow, started ? ["start", ...actions] : [], currency), [flow, actions, started, currency]);
  const end = useRef<HTMLDivElement>(null);
  const tap = (action: string) => setActions((current) => [...current, action]);

  const intl = flow.international;
  const availableCurrencies: SimCurrency[] = (intl?.enabled ? intl.currencies : []) as SimCurrency[];

  // Reset currency if it's no longer available
  useEffect(() => {
    if (currency && !availableCurrencies.includes(currency)) setCurrency(null);
  }, [currency, availableCurrencies]); // eslint-disable-line react-hooks/exhaustive-deps

  // Translated message texts when translate=ON and foreign currency selected
  const shouldTranslate = Boolean(intl?.translate && currency);
  const [translatedTexts, setTranslatedTexts] = useState<string[]>([]);
  const translationKey = useRef<string>("");

  useEffect(() => {
    if (!shouldTranslate || !currency) { setTranslatedTexts([]); return; }
    const botTexts = result.messages
      .filter((m) => m.from === "bot" && m.text)
      .map((m) => m.text as string);
    const key = JSON.stringify({ currency, texts: botTexts });
    if (translationKey.current === key) return;
    translationKey.current = key;
    if (botTexts.length === 0) { setTranslatedTexts([]); return; }
    const targetLang = currency === "GBP" || currency === "USD" ? "en" : "de";
    apiRequest<{ texts: string[] }>("/api/bots/translate-preview", {
      method: "POST",
      body: JSON.stringify({ texts: botTexts, target: targetLang }),
    }).then((res) => {
      if (translationKey.current === key) setTranslatedTexts(res.texts);
    }).catch(() => { /* silent — show original on failure */ });
  }, [shouldTranslate, currency, result.messages]); // eslint-disable-line react-hooks/exhaustive-deps

  // Build messages with translations applied
  const displayMessages = useMemo((): SimMessage[] => {
    if (!shouldTranslate || translatedTexts.length === 0) return result.messages;
    let botIdx = 0;
    return result.messages.map((m) => {
      if (m.from === "bot" && m.text) {
        const translated = translatedTexts[botIdx++];
        return translated ? { ...m, text: translated } : m;
      }
      return m;
    });
  }, [result.messages, translatedTexts, shouldTranslate]);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [displayMessages.length]);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 1800);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const restart = () => { setActions([]); setStarted(false); };

  const { controls } = result;
  const handle = (flow.bot_handle ?? "").replace(/^@/, "");
  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-[28px] border border-line bg-[#0e1621] shadow-2xl">
      <header className="flex items-center gap-2 border-b border-white/10 bg-[#17212b] px-3 py-2.5 text-white">
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#3390ec] text-sm font-bold">B</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">Teste do funil</p>
          {handle ? (
            <a
              className="inline-flex items-center gap-1 text-[11px] text-[#6ab2f2] hover:underline"
              href={`https://t.me/${handle}`}
              rel="noreferrer"
              target="_blank"
            >
              @{handle} <ExternalLink size={10} />
            </a>
          ) : (
            <p className="text-[11px] text-white/60">simulação · nada é cobrado nem enviado</p>
          )}
        </div>
        {/* Currency flag selector — only shown when international is enabled */}
        {availableCurrencies.length > 0 && (
          <div className="flex items-center gap-0.5">
            <button
              className={`min-h-7 rounded-lg px-1.5 text-sm transition-colors ${currency === null ? "bg-white/20 font-semibold" : "text-white/50 hover:bg-white/10"}`}
              onClick={() => setCurrency(null)}
              title="Visualizar como lead BRL (padrão)"
              type="button"
            >
              🇧🇷
            </button>
            {availableCurrencies.map((code) => (
              <button
                className={`min-h-7 rounded-lg px-1.5 text-sm transition-colors ${currency === code ? "bg-white/20 font-semibold" : "text-white/50 hover:bg-white/10"}`}
                key={code}
                onClick={() => { setCurrency(code); if (!started) { setStarted(true); } }}
                title={`Visualizar como lead ${CURRENCY_META[code].flag} ${code}`}
                type="button"
              >
                {CURRENCY_META[code].flag}
              </button>
            ))}
          </div>
        )}
        <button
          aria-label="Reiniciar o teste"
          className="grid size-9 shrink-0 place-items-center rounded-full hover:bg-white/10"
          onClick={restart}
          title="Reiniciar"
          type="button"
        >
          <RotateCcw size={17} />
        </button>
        {onClose && (
          <button aria-label="Fechar o teste" className="grid size-9 shrink-0 place-items-center rounded-full hover:bg-white/10" onClick={onClose} type="button">
            <X size={18} />
          </button>
        )}
      </header>

      {/* Currency tabs — shown when international is enabled */}
      {availableCurrencies.length > 0 && (
        <div className="flex items-center gap-1 border-b border-white/10 bg-[#17212b] px-2 py-1.5">
          <button
            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${currency === null ? "bg-white/20 text-white" : "text-white/50 hover:bg-white/10"}`}
            onClick={() => setCurrency(null)}
            type="button"
          >
            🇧🇷 BRL
          </button>
          {availableCurrencies.map((code) => (
            <button
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${currency === code ? "bg-white/20 text-white" : "text-white/50 hover:bg-white/10"}`}
              key={code}
              onClick={() => { setCurrency(code); if (!started) setStarted(true); }}
              type="button"
            >
              {CURRENCY_META[code].flag} {code}
            </button>
          ))}
        </div>
      )}

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain bg-[#0e1621] bg-[radial-gradient(circle_at_20%_10%,rgba(51,144,236,.08),transparent_40%)] p-3">
        {!started ? (
          /* Pre-start landing: shows the bot handle and a big START button */
          <div className="flex h-full flex-col items-center justify-center gap-5 py-6">
            <span className="grid size-16 place-items-center rounded-full bg-[#3390ec] text-2xl font-bold text-white">B</span>
            <div className="text-center">
              <p className="font-semibold text-white">{flow.bot_handle ? `@${handle}` : "Seu bot"}</p>
              <p className="mt-0.5 text-[12px] text-white/60">Clique em iniciar para ver como o lead recebe o funil</p>
            </div>
            <button
              className="inline-flex min-h-11 items-center gap-2 rounded-2xl bg-[#3390ec] px-6 text-sm font-semibold text-white active:opacity-80"
              onClick={() => setStarted(true)}
              type="button"
            >
              <Play size={16} /> Iniciar fluxo
            </button>
          </div>
        ) : (
          <>
            {displayMessages.map((message, index) => (
              <Bubble key={index} message={message} onCopy={() => setToast("Código Pix copiado (simulado)")} onTap={tap} />
            ))}
            {!flow.plans.length && <p className="text-center text-[11px] text-white/60">Cadastre um plano para testar a compra.</p>}
          </>
        )}
        <div ref={end} />
      </div>

      {toast && <p className="mx-3 mb-2 rounded-lg bg-black/70 px-3 py-1.5 text-center text-xs text-white">{toast}</p>}

      <footer className="space-y-2 border-t border-white/10 bg-[#17212b] p-2.5">
        <div className="flex flex-wrap gap-1.5">
          {!started && (
            <button className="inline-flex min-h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-[#3390ec] px-3 text-xs font-semibold text-white" onClick={() => setStarted(true)} type="button">
              <Play size={14} /> Iniciar fluxo
            </button>
          )}
          {started && controls.canPay && (
            <button className="inline-flex min-h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-[#31b545] px-3 text-xs font-semibold text-white" onClick={() => tap("pay")} type="button">
              <CreditCard size={14} /> Simular pagamento
            </button>
          )}
          {started && controls.canExpire && (
            <button className="inline-flex min-h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-white/10 px-3 text-xs font-medium text-white" onClick={() => tap("expire")} type="button">
              <Hourglass size={14} /> Pix não pago (downsell)
            </button>
          )}
          {started && controls.canSkipNoPix && (
            <button className="inline-flex min-h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-white/10 px-3 text-xs font-medium text-white" onClick={() => tap("nopix")} type="button">
              <UserX size={14} /> Lead não gerou Pix
            </button>
          )}
          {started && !controls.canPay && !controls.canSkipNoPix && (
            <button className="inline-flex min-h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-white/10 px-3 text-xs font-medium text-white" onClick={restart} type="button">
              <RotateCcw size={14} /> Testar de novo
            </button>
          )}
        </div>
        <p className="text-center text-[10px] text-white/50">Toque nos botões das mensagens como o lead faria. As mudanças no editor aparecem aqui na hora.</p>
      </footer>
    </div>
  );
}
