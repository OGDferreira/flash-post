import { useEffect, useState, type ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  Bell,
  Blocks,
  ChevronRight,
  CircleDollarSign,
  KeyRound,
  Moon,
  Palette,
  PlugZap,
  Puzzle,
  Settings,
  Settings2,
  Sun,
  UserRound,
} from "lucide-react";

import { HomePanelPreference } from "@/components/HomePanelPreference";
import { AppearanceCard } from "@/components/AppearanceCard";
import { IphoneWidgetCard } from "@/components/IphoneWidgetCard";
import { PushSwitch } from "@/components/PushSwitch";
import { useAuth } from "@/features/auth/AuthProvider";
import { copyText } from "@/lib/clipboard";
import { applyTheme, getTheme, type Theme } from "@/lib/theme";
import { ApiError, apiRequest } from "@/services/api";
import { PeriodFilter, isPeriodReady, periodParams, todayInput, type MetricsPeriod } from "@/features/analytics/period";

type Item = { to: string; title: string; text: string; icon: ReactNode; owner?: boolean; superAdmin?: boolean };

const sections: { id: string; title: string; icon: ReactNode; items: Item[] }[] = [
  {
    id: "integracoes",
    title: "Integrações",
    icon: <PlugZap size={18} />,
    items: [
      {
        to: "/feature/integrations",
        title: "Webhooks e API",
        text: "Endpoints da SmokePay e da SharkBot: URL, segredo e parte da venda que conta como faturamento.",
        icon: <KeyRound size={18} />,
        owner: true,
      },
      {
        to: "/bot/gateways",
        title: "Gateways de pagamento",
        text: "SmokePay ou SnakePay para gerar os Pix dos bots, por fluxo ou para todos.",
        icon: <CircleDollarSign size={18} />,
        owner: true,
      },
      {
        to: "/feature/meta-apps",
        title: "Apps Meta (Instagram)",
        text: "Aplicativos da Meta usados para conectar as contas do Instagram.",
        icon: <Settings2 size={18} />,
        owner: true,
        superAdmin: true,
      },
      {
        to: "/feature/extensions",
        title: "Extensões",
        text: "Extensão do navegador e ferramentas que conversam com o Flash.",
        icon: <Puzzle size={18} />,
      },
    ],
  },
  {
    id: "conta",
    title: "Conta e avisos",
    icon: <UserRound size={18} />,
    items: [
      { to: "/profile", title: "Perfil", text: "Nome, apelido, foto e senha.", icon: <UserRound size={18} /> },
      {
        to: "/feature/notifications",
        title: "Notificações",
        text: "Avisos no celular de vendas, comissões, metas e contas desconectadas.",
        icon: <Bell size={18} />,
        owner: true,
      },
    ],
  },
];

/** "Receber notificações de vendas passadas": the sales of a chosen period arrive again as
 *  notifications on the devices with notifications on (oldest first, at most 100). */
function PastSalesCard() {
  const [period, setPeriod] = useState<MetricsPeriod>({ period: "today", start: todayInput(), end: todayInput() });
  const replay = useMutation({
    mutationFn: () =>
      apiRequest<{ count: number; limit: number; period_label: string }>("/api/notifications/past-sales", {
        method: "POST",
        body: periodParams(period),
      }),
  });
  return (
    <section className="rounded-xl border border-line-soft bg-surface p-4 sm:p-5">
      <h3 className="text-base font-semibold text-fg">Receber notificações de vendas passadas</h3>
      <p className="mt-1 text-sm text-muted">
        Escolha o período: as vendas (Flash, Shark e comissões) chegam de novo como notificações, com o horário de cada uma.
      </p>
      <div className="mt-3">
        <PeriodFilter onChange={setPeriod} value={period} />
      </div>
      <button
        className="btn-primary mt-3"
        disabled={replay.isPending || !isPeriodReady(period)}
        onClick={() => replay.mutate()}
        type="button"
      >
        {replay.isPending ? "Preparando…" : "Receber notificações"}
      </button>
      <p className="mt-2 text-xs" role="status">
        {replay.isError ? (
          <span className="text-danger">{replay.error instanceof ApiError ? replay.error.message : "Não foi possível enviar agora."}</span>
        ) : replay.data ? (
          <span className={replay.data.count ? "text-success" : "text-muted"}>
            {replay.data.count
              ? `${replay.data.count} ${replay.data.count === 1 ? "notificação a caminho" : "notificações a caminho"} (${replay.data.period_label}).${replay.data.count >= replay.data.limit ? ` Só as ${replay.data.limit} mais recentes.` : ""}`
              : `Nenhuma venda em ${replay.data.period_label}.`}
          </span>
        ) : (
          <span className="text-muted">Precisa das notificações ativadas neste aparelho.</span>
        )}
      </p>
    </section>
  );
}

type AppIcon = "dark" | "blue" | "purple" | "azul" | "roxo" | "rosa" | "vermelho" | "laranja" | "verde" | "ciano" | "galaxy";
const APP_ICONS: { id: AppIcon; label: string; src: string }[] = [
  { id: "dark",     label: "Escuro",   src: "/brand/flash-icon-dark-180.png" },
  { id: "blue",     label: "Azul",     src: "/brand/apple-touch-icon.png" },
  { id: "azul",     label: "Azul tema",src: "/brand/flash-icon-azul-180.png" },
  { id: "roxo",     label: "Roxo",     src: "/brand/flash-icon-roxo-180.png" },
  { id: "rosa",     label: "Rosa",     src: "/brand/flash-icon-rosa-180.png" },
  { id: "vermelho", label: "Vermelho", src: "/brand/flash-icon-vermelho-180.png" },
  { id: "laranja",  label: "Laranja",  src: "/brand/flash-icon-laranja-180.png" },
  { id: "verde",    label: "Verde",    src: "/brand/flash-icon-verde-180.png" },
  { id: "ciano",    label: "Ciano",    src: "/brand/flash-icon-ciano-180.png" },
  { id: "galaxy",   label: "Galaxy",   src: "/brand/flash-icon-galaxy-180.png" },
];

const VALID_ICONS = new Set<string>(APP_ICONS.map((i) => i.id));

function readAppIcon(): AppIcon | null {
  try {
    const value = localStorage.getItem("flash-app-icon");
    return value && VALID_ICONS.has(value) ? (value as AppIcon) : null;
  } catch {
    return null;
  }
}

/** Saves the choice: this device's install icon (iPhone: also the notifications' icon, taken
 *  when the app is added to the home screen) and the notifications' icon on Android/computers
 *  (read by the service worker from its prefs cache). */
async function applyAppIcon(icon: AppIcon) {
  try {
    localStorage.setItem("flash-app-icon", icon);
  } catch {
    /* private mode: only this visit */
  }
  const src = APP_ICONS.find((i) => i.id === icon)?.src ?? "/brand/apple-touch-icon.png";
  const apple = document.querySelector<HTMLLinkElement>('link[rel="apple-touch-icon"]');
  if (apple) apple.href = src;
  const manifest = document.querySelector<HTMLLinkElement>('link[rel="manifest"]');
  if (manifest) manifest.href = icon === "blue" ? "/manifest.webmanifest" : `/manifest-${icon}.webmanifest`;
  try {
    const cache = await caches.open("flash-prefs");
    await cache.put("/__prefs/app-icon", new Response(icon, { headers: { "Content-Type": "text/plain" } }));
  } catch {
    /* no Cache API here: the service worker keeps its default */
  }
}

/** "Ícone do app e das notificações": dark, blue or purple. */
function AppIconPicker() {
  const [icon, setIcon] = useState<AppIcon | null>(readAppIcon);
  const [saved, setSaved] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const isIphone = /iPhone|iPad|iPod/.test(navigator.userAgent);
  return (
    <section className="rounded-xl border border-line-soft bg-surface p-4 sm:p-5">
      <h3 className="text-base font-semibold text-fg">Ícone do app e das notificações</h3>
      <p className="mt-1 text-sm text-muted">Escolha o ícone que aparece na tela de início e nas notificações.</p>
      <div aria-label="Ícone do app" className="mt-3 flex flex-wrap gap-3" role="radiogroup">
        {APP_ICONS.map((item) => (
          <button
            aria-checked={icon === item.id}
            className={`flex w-24 flex-col items-center gap-1.5 rounded-xl border-2 p-2 text-xs font-semibold transition ${
              icon === item.id ? "border-accent bg-brand-soft text-fg" : "border-line-soft text-muted hover:text-fg"
            }`}
            key={item.id}
            onClick={() => {
              setIcon(item.id);
              setSaved(true);
              void applyAppIcon(item.id);
            }}
            role="radio"
            type="button"
          >
            <img alt="" className="size-14 rounded-[22%]" src={item.src} />
            {item.label}
          </button>
        ))}
      </div>
      {saved && (
        <p className="mt-2 text-xs text-success" role="status">
          Ícone salvo. {isIphone ? "Siga os passos abaixo para ele aparecer no iPhone." : "As próximas notificações já saem com ele."}
        </p>
      )}
      <div className="mt-3 rounded-xl border border-line-soft bg-surface-inset p-3 text-xs leading-5 text-fg-2">
        <p className="font-semibold text-fg">No iPhone</p>
        <p className="mt-1 text-muted">
          O iPhone usa nas notificações o ícone que o app tinha quando foi adicionado à tela de início. Para trocar:
        </p>
        <ol className="mt-1 list-decimal space-y-0.5 pl-5">
          <li>Escolha o ícone acima e toque em <b>Copiar link de instalação</b>.</li>
          <li>Segure o ícone do Flash na tela de início → <b>Remover app</b>.</li>
          <li>Cole o link no <b>Safari</b> → <b>Compartilhar</b> → <b>Adicionar à Tela de Início</b>.</li>
          <li>Abra o Flash pela tela de início, entre na conta e ative as notificações de novo aqui em Configurações.</li>
        </ol>
        <button
          className="btn-secondary mt-2 !min-h-9 text-xs"
          disabled={!icon}
          onClick={() => {
            const link = `${window.location.origin}/?icon=${icon ?? "dark"}`;
            void copyText(link).then(
              () => setCopiedLink(true),
              () => window.prompt("Copie o link:", link),
            );
          }}
          type="button"
        >
          {copiedLink ? "Link copiado ✓" : "Copiar link de instalação"}
        </button>
      </div>
    </section>
  );
}

function ThemeSwitch() {
  const [theme, setTheme] = useState<Theme>(getTheme);
  useEffect(() => {
    const follow = () => setTheme(getTheme());
    window.addEventListener("flashpost:theme", follow);
    return () => window.removeEventListener("flashpost:theme", follow);
  }, []);
  return (
    <section className="rounded-xl border border-line-soft bg-surface p-4 sm:p-5">
      <div className="flex items-center gap-2">
        <Palette className="text-accent" size={18} />
        <h2 className="text-base font-semibold text-fg">Modo da tela</h2>
      </div>
      <div className="mt-3 inline-flex rounded-full border border-line-soft p-1" role="radiogroup">
        {([["dark", "Escuro", Moon], ["light", "Claro", Sun]] as const).map(([value, label, Icon]) => (
          <button
            aria-checked={theme === value}
            className={`flex min-h-10 items-center gap-2 rounded-full px-5 text-sm font-medium transition ${theme === value ? "bg-brand text-white" : "text-muted hover:text-fg"}`}
            key={value}
            onClick={() => applyTheme(value, true)}
            role="radio"
            type="button"
          >
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>
    </section>
  );
}

/** One place for everything about how the site works for you: look, account, integrations. */
export function SettingsPage() {
  const { user } = useAuth();
  const owner = user?.workspace_role === "OWNER" || user?.role === "SUPER_ADMIN";
  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <header>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-fg sm:text-3xl">
          <Settings className="text-accent" size={26} /> Configurações
        </h1>
      </header>

      <HomePanelPreference />

      <div className="space-y-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-[0.12em] text-muted">
          <Palette size={16} /> Aparência
        </h2>
        <ThemeSwitch />
        <AppearanceCard />
        <AppIconPicker />
        <PushSwitch />
        {owner && <PastSalesCard />}
      </div>

      {owner && <IphoneWidgetCard />}

      {sections.map((section) => {
        const items = section.items.filter((item) => (owner || !item.owner) && (!item.superAdmin || user?.role === "SUPER_ADMIN"));
        if (items.length === 0) return null;
        return (
          <div className="space-y-3" id={section.id} key={section.id}>
            <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-[0.12em] text-muted">
              {section.icon} {section.title}
            </h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {items.map((item) => (
                <Link
                  className="group flex items-center gap-3 rounded-xl border border-line-soft bg-surface p-4 transition hover:border-accent/60"
                  key={item.to}
                  to={item.to}
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-brand-soft text-accent">{item.icon}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold text-fg">{item.title}</span>
                    <span className="block text-xs leading-5 text-muted">{item.text}</span>
                  </span>
                  <ChevronRight className="shrink-0 text-muted transition group-hover:translate-x-0.5 group-hover:text-accent" size={18} />
                </Link>
              ))}
            </div>
          </div>
        );
      })}
      {!owner && (
        <p className="flex items-center gap-2 text-xs text-muted">
          <Blocks size={14} /> Integrações e gateways ficam com o dono da operação.
        </p>
      )}
    </div>
  );
}
