import {
  BarChart3,
  Blocks,
  Bot,
  CalendarClock,
  ChartNoAxesCombined,
  CircleDollarSign,
  CreditCard,
  Folder,
  GitBranch,
  Handshake,
  Home,
  Infinity as InfinityIcon,
  Inbox,
  LayoutDashboard,
  Megaphone,
  MessageCircle,
  Receipt,
  Settings2,
  Trophy,
  Users,
  UsersRound,
  Wallet,
  BellRing,
  Plug,
  Globe,
  type LucideIcon,
  Share2,
  Twitter,
  CalendarDays,
  BarChart2,
  SlidersHorizontal,

} from "lucide-react";

import { appForPath, type AppId } from "@/lib/brand";
import type { PartnerPermissions } from "@/features/partners/api";

export type NavItem = { label: string; to: string; icon: LucideIcon; short?: string };
export type NavGroup = { id: string; title: string; icon: LucideIcon; items: NavItem[] };

/** The sócio-restrictable routes, each mapped to the permission that unlocks it.
 *  Routes not listed here are "full panel only": a restricted partner cannot open them. */
export const PARTNER_FEATURE_BY_ROUTE: Record<string, ["post" | "bot", string]> = {
  "/dashboard": ["post", "dashboard"],
  "/feature/ranking": ["post", "ranking"],
  "/feature/accounts": ["post", "accounts"],
  "/feature/meta-apps": ["post", "meta_apps"],
  "/configuracoes": ["post", "settings"],
  "/feature/contacts": ["post", "contacts"],
  "/bot": ["bot", "dashboard"],
  "/bot/vendas": ["bot", "leads"],
  "/carteira": ["bot", "wallet"],
  // Released by the Super Admin: the sócio's own loops (with folders), funnels and bots.
  "/feature/loops": ["post", "loops"],
  "/feature/profile-folders": ["post", "loops"],
  "/bot/funis": ["bot", "flows"],
  "/bot/pastas": ["bot", "flows"],
  "/bot/compartilhados-comigo": ["bot", "flows"],
  "/bot/robos": ["bot", "bots"],
  "/bot/conversas": ["bot", "bots"],
  "/bot/remarketing": ["bot", "bots"],
  "/bot/gateways": ["bot", "bots"],
  "/bot/parceiros": ["bot", "bots"],
  "/bot/bots-compartilhados": ["bot", "bots"],
};
// Essential account pages a sócio can always reach.
const PARTNER_ALWAYS_ALLOWED = new Set(["/profile", "/avisos", "/novidades", "/feature/contacts"]);

function matchBase(path: string): string | null {
  const keys = [...Object.keys(PARTNER_FEATURE_BY_ROUTE), ...PARTNER_ALWAYS_ALLOWED];
  // longest match first so "/bot/vendas" wins over "/bot"
  const found = keys
    .filter((key) => path === key || path.startsWith(`${key}/`))
    .sort((a, b) => b.length - a.length)[0];
  return found ?? null;
}

/** Whether a sócio with these permissions may open a path (null permissions = unrestricted). */
export function partnerCanOpen(permissions: PartnerPermissions | null | undefined, path: string): boolean {
  if (!permissions || permissions.full_panel) return true;
  const base = matchBase(path);
  if (base === null) return false;
  if (PARTNER_ALWAYS_ALLOWED.has(base)) return true;
  const [tool, feature] = PARTNER_FEATURE_BY_ROUTE[base];
  return Boolean(permissions[tool]?.[feature]);
}

export const adminLinks: NavItem[] = [
  { label: "Visão geral", short: "Início", to: "/admin", icon: Home },
  { label: "Usuários", to: "/admin/users", icon: Users },
  { label: "Gerenciamento de Taxas", short: "Taxas", to: "/admin/fees", icon: Receipt },
  { label: "Assinaturas", to: "/admin/subscriptions", icon: CreditCard },
  { label: "Saques dos sócios", short: "Saques", to: "/admin/partner-wallets", icon: Wallet },
  { label: "Gateways de pagamento", short: "Gateways", to: "/bot/gateways", icon: CircleDollarSign },
  { label: "Operações", to: "/admin/operations", icon: BarChart3 },
  { label: "Workspaces", to: "/admin/workspaces", icon: Blocks },
  { label: "Funis", to: "/admin/flows", icon: GitBranch },
  { label: "Premiações", to: "/admin/awards", icon: Trophy },
  { label: "Notificações", to: "/admin/notifications", icon: BellRing },
  { label: "App Meta DevilPost", short: "DevilPost", to: "/admin/devilpost", icon: Plug },
  { label: "Sistema", to: "/admin/system", icon: Settings2 },
  { label: "Landing pages", to: "/admin/landing", icon: Globe },
];

// ------------------------------------------------------------------ Flash
// Operational order: accounts, folders, loops and metrics first; team and settings after.

/** Phone bottom bar of Flash. */
const postDirect: NavItem[] = [
  { label: "Painel", to: "/dashboard", icon: Home },
  { label: "Contas", to: "/feature/accounts", icon: Users },
  { label: "Pastas", to: "/feature/profile-folders", icon: Folder },
  { label: "Loops", to: "/feature/loops", icon: InfinityIcon },
];

const postGroups: NavGroup[] = [
  {
    id: "visao-geral",
    title: "Visão geral",
    icon: Home,
    items: [
      { label: "Painel", to: "/dashboard", icon: Home },
      { label: "Ranking", to: "/feature/ranking", icon: Trophy },
    ],
  },
  {
    id: "contas",
    title: "Contas",
    icon: Users,
    items: [
      { label: "Contas conectadas", short: "Contas", to: "/feature/accounts", icon: Users },
      { label: "Pastas de perfis", short: "Pastas", to: "/feature/profile-folders", icon: Folder },
      { label: "Loops", to: "/feature/loops", icon: InfinityIcon },
      { label: "Publicações", to: "/feature/publications", icon: CalendarClock },
      { label: "Métricas", to: "/feature/analytics", icon: ChartNoAxesCombined },
      { label: "Colaboradores", to: "/feature/collaborators", icon: UsersRound },
    ],
  },
  {
    id: "integracoes",
    title: "Integrações",
    icon: Blocks,
    items: [
      { label: "Apps Meta", to: "/feature/meta-apps", icon: Settings2 },
      { label: "Sharkbot", to: "/feature/integrations", icon: Blocks },
    ],
  },
];

// Only hides what a collaborator cannot open; route guards and the API still
// enforce permissions.
const collaboratorRoutes = new Set([
  "/dashboard",
  "/feature/accounts",
  "/feature/profile-folders",
  "/feature/loops",
  "/feature/meta-apps",
  "/feature/contacts",
  "/configuracoes",
  "/avisos",
  "/novidades",
]);

// ------------------------------------------------------------------ Flash
// Funnels, leads, sales, gateways and money. Gateway setup lives apart from daily results.

const botDirect: NavItem[] = [
  { label: "Painel", to: "/bot", icon: LayoutDashboard },
  { label: "Funis", to: "/bot/funis", icon: GitBranch },
  { label: "Bots", to: "/bot/robos", icon: Bot },
  { label: "Vendas", to: "/bot/vendas", icon: Receipt },
];

const botGroups: NavGroup[] = [
  {
    id: "bot-visao",
    title: "Visão geral",
    icon: LayoutDashboard,
    items: [
      { label: "Painel", to: "/bot", icon: LayoutDashboard },
      { label: "Análises", to: "/bot/analises", icon: BarChart3 },
      { label: "Geral", to: "/carteira", icon: Wallet },
    ],
  },
  {
    id: "bot-funis",
    title: "Funis",
    icon: GitBranch,
    items: [
      { label: "Meus funis", to: "/bot/funis", icon: GitBranch },
      { label: "Compartilhados comigo", to: "/bot/compartilhados-comigo", icon: Inbox },
      { label: "Que compartilhei", to: "/bot/compartilhei", icon: Share2 },
    ],
  },
  {
    id: "bot-operacao",
    title: "Bots e leads",
    icon: Bot,
    items: [
      { label: "Meus bots", to: "/bot/robos", icon: Bot },
      { label: "Conversas", to: "/bot/conversas", icon: MessageCircle },
      { label: "Remarketing", to: "/bot/remarketing", icon: Megaphone },
    ],
  },
  {
    id: "bot-vendas",
    title: "Vendas e financeiro",
    icon: Receipt,
    items: [
      { label: "Leads, starts e vendas", short: "Vendas", to: "/bot/vendas", icon: Receipt },
    ],
  },
  {
    id: "bot-pagamentos",
    title: "Gateways de pagamento",
    icon: CreditCard,
    items: [{ label: "Gateways", to: "/bot/gateways", icon: CreditCard }],
  },
  {
    id: "bot-socios-parceiros",
    title: "Sócios e parceiros",
    icon: Handshake,
    items: [
      { label: "Sócios, convites e comissões", short: "Sócios", to: "/feature/affiliates", icon: Handshake },
      { label: "Parceiros do bot", short: "Parceiros", to: "/bot/parceiros", icon: Handshake },
      { label: "Bots de parceiros", short: "De parceiros", to: "/bot/bots-compartilhados", icon: Share2 },
    ],
  },
];

// ------------------------------------------------------------------ Flash X
// X (Twitter) accounts, loops, scheduling and metrics.

const xDirect: NavItem[] = [
  { label: "Painel", to: "/x", icon: Home },
  { label: "Contas", to: "/x/contas", icon: Twitter },
  { label: "Loops", to: "/x/loops", icon: InfinityIcon },
  { label: "Agendamentos", to: "/x/agendamentos", icon: CalendarDays },
];

const xGroups: NavGroup[] = [
  {
    id: "x-painel",
    title: "Visão geral",
    icon: Home,
    items: [
      { label: "Painel", to: "/x", icon: Home },
    ],
  },
  {
    id: "x-contas",
    title: "Contas X",
    icon: Twitter,
    items: [
      { label: "Contas conectadas", short: "Contas", to: "/x/contas", icon: Twitter },
      { label: "Pastas de perfis", short: "Pastas", to: "/x/pastas", icon: Folder },
      { label: "Loops", to: "/x/loops", icon: InfinityIcon },
      { label: "Agendamentos", to: "/x/agendamentos", icon: CalendarDays },
      { label: "Publicações", to: "/x/publicacoes", icon: CalendarClock },
      { label: "Métricas", to: "/x/metricas", icon: BarChart2 },
    ],
  },
  {
    id: "x-config",
    title: "Configurações",
    icon: SlidersHorizontal,
    items: [
      { label: "Configurações do X", short: "Configurações", to: "/x/configuracoes", icon: SlidersHorizontal },
    ],
  },
];

// A partner does not invite partners of their own.
const partnerBotHidden = new Set(["/feature/affiliates", "/bot/compartilhei"]);

/** direct = phone shortcuts; groups = titled sidebar and mobile sections. */
export type NavModel = { app: AppId; direct: NavItem[]; flat: NavItem[]; groups: NavGroup[]; admin: NavItem[] };

function only(groups: NavGroup[], keep: (to: string) => boolean): NavGroup[] {
  return groups
    .map((group) => ({ ...group, items: group.items.filter(({ to }) => keep(to)) }))
    .filter(({ items }) => items.length > 0);
}

function buildNavigationFor(opts: {
  isAdminRoute: boolean;
  isSuperAdmin: boolean;
  workspaceRole: string | null | undefined;
  pathname?: string;
  isPartner?: boolean;
  partnerPermissions?: PartnerPermissions | null;
}): NavModel {
  const app = appForPath(opts.pathname ?? "/dashboard");
  if (opts.isAdminRoute) return { app: "post", direct: adminLinks, flat: [], groups: [], admin: [] };
  // Super Admin pages are a plain, always-open section (no collapsible group).
  const admin = opts.isSuperAdmin ? adminLinks : [];
  // A restricted sócio (no full panel) only sees the tabs the admin left on.
  const restricted = Boolean(opts.isPartner) && !opts.partnerPermissions?.full_panel;
  if (opts.workspaceRole === "OWNER") {
    if (restricted) {
      const keep = (to: string) => partnerCanOpen(opts.partnerPermissions, to);
      const groups = app === "bot" ? botGroups : app === "x" ? xGroups : postGroups;
      const direct = app === "bot" ? botDirect : app === "x" ? xDirect : postDirect;
      return { app, direct: direct.filter(({ to }) => keep(to)), flat: [], groups: only(groups, keep), admin };
    }
    // Full-panel sócio: same panel as an independent owner. The only thing they still can't do
    // as a partner is recruit sub-partners, so the bot app keeps the affiliates item hidden.
    if (app === "bot") {
      if (opts.isPartner) {
        return { app, direct: botDirect, flat: [], groups: only(botGroups, (to) => !partnerBotHidden.has(to)), admin };
      }
      return { app, direct: botDirect, flat: [], groups: botGroups, admin };
    }
    if (app === "x") {
      return { app, direct: xDirect, flat: [], groups: xGroups, admin };
    }
    return { app, direct: postDirect, flat: [], groups: postGroups, admin };
  }
  if (opts.workspaceRole === "COLLABORATOR") {
    const keep = (to: string) => collaboratorRoutes.has(to);
    return { app: "post", direct: postDirect.filter(({ to }) => keep(to)), flat: [], groups: only(postGroups, keep), admin };
  }
  return { app, direct: [], flat: [], groups: [], admin };
}

// Routes restricted to Super Admin in the main navigation.
export const SUPER_ADMIN_ONLY_ROUTES = new Set(["/feature/error-logs", "/feature/health", "/feature/automations", "/feature/finance", "/feature/feed", "/feature/extensions", "/feature/links", "/feature/chat", "/feature/support"]);

export function buildNavigation(
  opts: Parameters<typeof buildNavigationFor>[0] & { platformAppBlocked?: boolean },
): NavModel {
  const model = buildNavigationFor(opts);
  if (opts.isSuperAdmin) return model;
  const keep = (to: string) => !SUPER_ADMIN_ONLY_ROUTES.has(to);
  return { ...model, direct: model.direct.filter(({ to }) => keep(to)), groups: only(model.groups, keep) };
}
