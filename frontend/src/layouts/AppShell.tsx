import { useEffect, useRef, useState, useCallback } from "react";
import { AnimatedBackground } from "@/components/AnimatedBackground";
import { PanelSwapTransition } from "@/components/PanelSwapTransition";
import { ProfileMenu } from "@/components/ProfileMenu";
import { useNotices, usePartnerMe } from "@/features/partners/api";
import { playCashSound, unlockCashSound } from "@/lib/cashSound";
import { RevenueBadge } from "@/features/wallet/RevenueBadge";
import { PushPrompt } from "@/components/PushPrompt";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowLeftRight,
  Bell,
  ChevronDown,
  Palette,
  Plus,
  LogOut,
  Share,
  UserRound,
  Wrench,
  X,
} from "lucide-react";
import { buildNavigation, partnerCanOpen, type NavGroup } from "./navigation";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { BrandLogo } from "@/components/BrandLogo";
import { APPS, appForPath, lastPath, otherApp, rememberPath, type AppId } from "@/lib/brand";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import type { ShellContext } from "./shellContext";
import { forgetCache } from "@/lib/queryCache";
import { useWarmup } from "@/lib/warmup";
import { reapplyAccentForPanel } from "@/lib/appearance";
import { useAuth } from "@/features/auth/AuthProvider";
import { setCsrfToken, apiRequest, reportClientError } from "@/services/api";
import type { InstagramAnalyticsSummary } from "@/features/analytics/types";

type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
};

const INSTALL_PROMPT_DISMISSED_UNTIL_KEY = "flashpost-install-prompt-dismissed-until";
const INSTALL_PROMPT_SNOOZE_MS = 30 * 24 * 60 * 60 * 1000;

function isInstallPromptSnoozed() {
  try {
    return (
      Number(window.localStorage.getItem(INSTALL_PROMPT_DISMISSED_UNTIL_KEY)) >
      Date.now()
    );
  } catch (error) {
    console.warn("Flash could not read the install-prompt preference.", error);
    return false;
  }
}

function snoozeInstallPrompt() {
  try {
    window.localStorage.setItem(
      INSTALL_PROMPT_DISMISSED_UNTIL_KEY,
      String(Date.now() + INSTALL_PROMPT_SNOOZE_MS),
    );
  } catch (error) {
    console.warn("Flash could not save the install-prompt preference.", error);
  }
}

/** Flash Adm: the platform admin area, same Flash mark. */
function AdminEmblem({ className = "" }: { className?: string }) {
  return <img alt="Flash Adm" className={`${className} object-contain`} draggable={false} src="/brand/flash-emblem.svg" />;
}


export function AppShell() {
  const { user } = useAuth();
  const location = useLocation();
  const isAdminRoute = location.pathname.startsWith("/admin");
  const isSuperAdmin = user?.role === "SUPER_ADMIN";
  const workspaceRole =
    isSuperAdmin ? user.workspace_role : user?.role;
  const hasWorkspaceOwnerAccess = workspaceRole === "OWNER";
  // Flash and Flash share this shell (one session): the path decides the tool,
  // its menu, its palette and its logo. Collaborators only use Flash.
  const app = isAdminRoute || !hasWorkspaceOwnerAccess ? "post" : appForPath(location.pathname);
  const other = otherApp(app);
  // Tool switch inside the menu: the other tool, or both tools from the admin panel.
  // Super admins also see Flash X as a switch target.
  const switchApps: AppId[] = !hasWorkspaceOwnerAccess
    ? isAdminRoute ? ["post"] : []
    : isAdminRoute
      ? isSuperAdmin ? ["post", "bot", "x"] : ["post", "bot"]
      : isSuperAdmin && app !== "x"
        ? [other, "x"]
        : app === "x"
          ? ["post", "bot"]
          : [other];
  // Pre-loads the heavy screens in the background right after login (instant tabs).
  // X app has no warmup targets yet, so skip it.
  useWarmup(Boolean(user) && hasWorkspaceOwnerAccess && !isAdminRoute && app !== "x", app === "x" ? "post" : app);
  const partnerMe = usePartnerMe({ period: "today" }, hasWorkspaceOwnerAccess && !isAdminRoute);
  const isPartner = partnerMe.data?.role === "partner";
  useEffect(() => {
    document.documentElement.dataset.app = app;
    if (isAdminRoute) document.documentElement.dataset.adm = "";
    else delete document.documentElement.dataset.adm;
    reapplyAccentForPanel();
    rememberPath(app, location.pathname + location.search);
  }, [app, isAdminRoute, location.pathname, location.search]);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [switchingTo, setSwitchingTo] = useState<AppId | null>(null);
  useEffect(() => { setSwitchingTo(null); }, [location.pathname]);
  const [toast, setToast] = useState<string | null>(null);
  const [installGuideOpen, setInstallGuideOpen] = useState(false);
  const [isStandalone, setIsStandalone] = useState(false);
  const [isMobileDevice, setIsMobileDevice] = useState(false);
  const [isIosDevice, setIsIosDevice] = useState(false);
  const [installPrompt, setInstallPrompt] =
    useState<BeforeInstallPromptEvent | null>(null);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  // A restricted sócio who lands on a tab the admin turned off goes back to their panel.
  const partnerPermissions = partnerMe.data?.permissions;
  useEffect(() => {
    if (isAdminRoute || !isPartner || !partnerPermissions) return;
    if (!partnerCanOpen(partnerPermissions, location.pathname)) navigate("/dashboard", { replace: true });
  }, [isAdminRoute, isPartner, partnerPermissions, location.pathname, navigate]);
  const analyticsNotifications = useQuery({
    queryKey: ["analytics", "summary", "fast", "7d", null, null],
    queryFn: () =>
      apiRequest<InstagramAnalyticsSummary>(
        "/api/analytics/summary?period=7d",
      ),
    enabled: hasWorkspaceOwnerAccess,
    retry: false,
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
  const droppedKindTitle: Record<string, string> = {
    suspended: "Conta suspensa pelo Instagram",
    restricted: "Conta com restrição",
    expired: "Conta desconectada",
    manual: "Conta desconectada manualmente",
  };
  const notices = useNotices(Boolean(user) && !isAdminRoute);
  // Cash sound when a new sale/commission notice arrives while the panel is open.
  const lastNotice = useRef<string | null | undefined>(undefined);
  useEffect(() => unlockCashSound(), []);
  useEffect(() => {
    const items = notices.data?.items;
    if (!items) return;
    const newest = items[0]?.id ?? null;
    const seen = lastNotice.current;
    lastNotice.current = newest;
    if (seen === undefined || newest === seen) return; // first load or nothing new
    const fresh = items.slice(0, Math.max(0, items.findIndex((item) => item.id === seen)) || items.length);
    if (fresh.some((item) => !item.read && (item.kind === "sale" || item.kind === "commission"))) {
      playCashSound();
      refreshMoney();
    }
  }, [notices.data]);
  // Revenue and balances refresh the moment a sale arrives: on the push itself (the service
  // worker tells this window) and whenever the app comes back to the foreground.
  const refreshMoney = () => {
    for (const key of [["wallet"], ["finance"], ["analytics"], ["partners", "me"], ["bots"]]) {
      void queryClient.invalidateQueries({ queryKey: key });
    }
  };
  useEffect(() => {
    if (!user) return;
    const onPush = (event: MessageEvent) => {
      if (event.data?.type !== "flashpost-push") return;
      void notices.refetch();
      refreshMoney();
    };
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      void notices.refetch();
      void queryClient.invalidateQueries({ queryKey: ["wallet"] });
    };
    navigator.serviceWorker?.addEventListener("message", onPush);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      navigator.serviceWorker?.removeEventListener("message", onPush);
      document.removeEventListener("visibilitychange", onVisible);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);
  const notificationItems = [
    ...(notices.data?.items ?? []).slice(0, 30).map((item) => ({
      title: item.title,
      message: item.body,
      at: item.created_at,
      url: item.url,
      kind: item.kind,
      order_id: item.order_id,
      is_cycle_sale: item.is_cycle_sale,
    })),
    ...(analyticsNotifications.data?.disconnected_today_accounts ?? []).slice(0, 10).map((item) => ({
      at: item.at,
      title: droppedKindTitle[item.kind] ?? "Conta desconectada",
      message:
        item.kind === "manual"
          ? `@${item.username} foi desconectada hoje.`
          : `@${item.username} caiu hoje. Reconecte a conta para voltar a publicar.`,
    })),
    ...(analyticsNotifications.error
      ? [
          {
            title: "Analytics indisponível",
            message: "Não foi possível atualizar as métricas. Tente novamente mais tarde.",
          },
        ]
      : []),
    ...(analyticsNotifications.data?.missing_permissions.map((permission) => ({
      title: "Permissão Meta não autorizada para esta conta",
      message: `O token da conta não confirmou a permissão ${permission}. Reconecte a conta Instagram para atualizar as permissões concedidas.`,
    })) ?? []),
    ...(analyticsNotifications.data?.profile_metrics_unavailable
      ? [
          {
            title: "Dados do perfil Instagram indisponíveis",
            message:
              "A Meta não atualizou seguidores e mídias de uma ou mais contas. Os últimos valores salvos serão mantidos.",
          },
        ]
      : []),
    ...(analyticsNotifications.data?.insights_unavailable &&
    !analyticsNotifications.data.missing_permissions.length
      ? [
          {
            title: "Insights da Meta indisponíveis",
            message:
              "A Meta não retornou as visualizações. O erro não identifica uma permissão específica.",
          },
        ]
      : []),
  ];
  const logout = useMutation({
    mutationFn: () => apiRequest("/api/auth/logout", { method: "POST" }),
    onSettled: () => {
      setCsrfToken(undefined);
      // Keep the auth query itself (its observer stays attached) and empty it; drop every other
      // cached query. Clearing everything left the screen holding the old user.
      void queryClient.cancelQueries();
      queryClient.setQueryData(["auth", "me"], null);
      forgetCache(queryClient); // also erases what was saved on this device
      setMobileOpen(false);
      navigate("/login", { replace: true });
    },
  });
  const navigation = buildNavigation({
    isAdminRoute,
    isSuperAdmin,
    workspaceRole,
    pathname: location.pathname,
    isPartner,
    partnerPermissions: partnerMe.data?.permissions,
    platformAppBlocked: user?.platform_app_blocked,
  });
  // Unread notices shown on the Notificações nav item.
  const unreadNotices = useNotices(!isAdminRoute).data?.unread ?? 0;
  // The phone bar holds a few shortcuts; everything else lives in "Mais", grouped.
  const sidebarDirect = navigation.groups.length === 0 ? navigation.direct : [];
  // Desktop rail: every admin link lives inside ONE "Admin" category (a wrench icon that
  // opens the hover flyout), instead of a long stack of individual admin icons.
  const adminRailItems = isAdminRoute ? navigation.direct : navigation.admin;
  const railGroups: NavGroup[] = adminRailItems.length > 0
    ? [...navigation.groups, { id: "__admin", title: "Admin", icon: Wrench, items: adminRailItems }]
    : navigation.groups;
  // Only the group that owns the current route is highlighted on the rail (longest match wins,
  // so one area stands out — not several).
  let activeRailGroupId: string | undefined;
  {
    let best = -1;
    for (const g of railGroups) {
      for (const it of g.items) {
        if ((location.pathname === it.to || location.pathname.startsWith(`${it.to}/`)) && it.to.length > best) {
          best = it.to.length;
          activeRailGroupId = g.id;
        }
      }
    }
  }
  // In the admin area the rail leads with a "back to panel" shortcut; otherwise the normal direct links.
  const railDirect = isAdminRoute
    ? [{ label: "Voltar ao painel", to: "/dashboard", icon: ArrowLeft }]
    : sidebarDirect;
  const mobileLinks = navigation.direct.slice(0, isAdminRoute ? 4 : 6);
  const mobileOverflow = navigation.direct.slice(mobileLinks.length);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const activeGroupId = navigation.groups.find((group) =>
    group.items.some(({ to }) => location.pathname === to || location.pathname.startsWith(`${to}/`)),
  )?.id;
  useEffect(() => {
    if (activeGroupId) setOpenGroups((current) => (current[activeGroupId] ? current : { ...current, [activeGroupId]: true }));
  }, [activeGroupId]);
  useEffect(() => setMobileOpen(false), [location.pathname]);
  const toggleGroup = (id: string) => setOpenGroups((current) => ({ ...current, [id]: !current[id] }));
  const [hoveredGroupId, setHoveredGroupId] = useState<string | null>(null);
  const panelTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const openPanel = (id: string) => { clearTimeout(panelTimer.current); setHoveredGroupId(id); };
  // Generous close delay so there's time to travel from the icon to the flyout and click it.
  const scheduleClose = () => { panelTimer.current = setTimeout(() => setHoveredGroupId(null), 450); };
  const keepPanel = () => clearTimeout(panelTimer.current);

  useEffect(() => {
    const showToast = (event: Event) => {
      const message = (event as CustomEvent<string>).detail;
      if (!message) return;
      setToast(message);
      window.setTimeout(() => setToast(null), 4500);
    };
    window.addEventListener("flashpost-toast", showToast);
    return () => window.removeEventListener("flashpost-toast", showToast);
  }, []);
  useEffect(() => {
    const originalConsoleError = console.error.bind(console);
    const formatError = (value: unknown) => {
      if (value instanceof Error) {
        return { message: `${value.name}: ${value.message}`, stack: value.stack };
      }
      if (typeof value === "string") return { message: value };
      try {
        return { message: JSON.stringify(value) ?? String(value) };
      } catch {
        return { message: String(value) };
      }
    };
    const onWindowError = (event: ErrorEvent) => {
      const details = formatError(event.error ?? event.message);
      void reportClientError("browser", details.message, details.stack);
    };
    const onUnhandledRejection = (event: PromiseRejectionEvent) => {
      const details = formatError(event.reason);
      void reportClientError(
        "browser",
        `Unhandled promise rejection: ${details.message}`,
        details.stack,
      );
    };
    console.error = (...args) => {
      originalConsoleError(...args);
      const details = args.map(formatError);
      const message = details.map(({ message }) => message).join(" ");
      const stack = details
        .map(({ stack }) => stack)
        .filter((value): value is string => Boolean(value))
        .join("\n");
      void reportClientError("browser", `console.error: ${message}`, stack);
    };
    window.addEventListener("error", onWindowError);
    window.addEventListener("unhandledrejection", onUnhandledRejection);
    return () => {
      console.error = originalConsoleError;
      window.removeEventListener("error", onWindowError);
      window.removeEventListener("unhandledrejection", onUnhandledRejection);
    };
  }, []);
  useEffect(() => {
    const navigatorWithStandalone = navigator as Navigator & { standalone?: boolean };
    const installed =
      window.matchMedia("(display-mode: standalone)").matches ||
      navigatorWithStandalone.standalone === true;
    const isIos =
      /iPhone|iPad|iPod/i.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    const isMobile =
      isIos || /Android/i.test(navigator.userAgent);

    setIsStandalone(installed);
    setIsMobileDevice(isMobile);
    setIsIosDevice(isIos);
    if (!isMobile || installed || isInstallPromptSnoozed()) return;

    const timer = window.setTimeout(() => setInstallGuideOpen(true), 2500);
    const onBeforeInstallPrompt = (event: Event) => {
      event.preventDefault();
      setInstallPrompt(event as BeforeInstallPromptEvent);
    };
    const onAppInstalled = () => {
      setIsStandalone(true);
      setInstallPrompt(null);
      setInstallGuideOpen(false);
      snoozeInstallPrompt();
    };
    window.addEventListener("beforeinstallprompt", onBeforeInstallPrompt);
    window.addEventListener("appinstalled", onAppInstalled);

    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("beforeinstallprompt", onBeforeInstallPrompt);
      window.removeEventListener("appinstalled", onAppInstalled);
    };
  }, []);

  const dismissInstallGuide = () => {
    setInstallGuideOpen(false);
    snoozeInstallPrompt();
  };

  const installApp = async () => {
    if (!installPrompt) {
      dismissInstallGuide();
      return;
    }
    await installPrompt.prompt();
    const choice = await installPrompt.userChoice;
    setInstallPrompt(null);
    if (choice.outcome === "accepted") {
      setIsStandalone(true);
      setInstallGuideOpen(false);
      snoozeInstallPrompt();
      return;
    }
    dismissInstallGuide();
  };

  const [profileOpen, setProfileOpen] = useState(false);
  const profileRef = useRef<HTMLDivElement>(null);
  const closeProfile = useCallback(() => setProfileOpen(false), []);
  useEffect(() => {
    if (!profileOpen) return;
    const handler = (e: MouseEvent) => {
      if (profileRef.current && !profileRef.current.contains(e.target as Node)) setProfileOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [profileOpen]);

  const sidebar = (
    <div className="relative z-[1] flex h-full flex-col lg:h-auto">
      {/* Mobile header — logo + close (desktop logo is a separate floating element) */}
      <div className="flex h-[60px] items-center justify-between border-b border-line-soft px-4 lg:hidden">
        <Link
          className="flex items-center gap-3"
          to={hasWorkspaceOwnerAccess ? APPS[app].home : isSuperAdmin ? "/admin" : "/dashboard"}
          onClick={() => setMobileOpen(false)}
        >
          {isAdminRoute ? <AdminEmblem className="size-8 shrink-0" /> : <BrandLogo app={app} className="size-8 shrink-0" />}
          <span className={`font-display text-base font-semibold ${isAdminRoute ? "falcon-adm-text" : "text-fg"}`}>
            {isAdminRoute ? "Flash Adm" : APPS[app].name}
          </span>
        </Link>
        <button className="grid size-9 place-items-center rounded-lg text-muted hover:bg-well" onClick={() => setMobileOpen(false)} aria-label="Fechar menu">
          <X size={18} />
        </button>
      </div>


      {/* Nav — desktop: category accordion, mobile: flat list */}
      <nav className="app-sidebar-nav flex-1 overflow-y-auto px-2 py-2 lg:flex-none">
        {/* Direct links (back-to-panel in admin / flat) */}
        {[railDirect, navigation.flat].filter((links) => links.length > 0).map((links, index) => (
          <div className={index ? "mt-2 border-t border-line-soft pt-2" : ""} key={index}>
            {links.map(({ label, to, icon: Icon }) => (
              <NavLink
                end={to === "/admin" || to === "/dashboard" || to === "/bot"}
                key={to}
                to={to}
                title={label}
                className={({ isActive }) =>
                  `relative flex min-h-10 items-center gap-3 rounded-xl px-3 text-sm transition-[color,box-shadow] ${
                    isActive ? "nm-active font-medium" : "nm-hover text-muted"
                  }`
                }
              >
                <Icon className="shrink-0" size={17} strokeWidth={1.8} />
                <span className="max-w-[170px] flex-1 overflow-hidden whitespace-nowrap lg:max-w-0 lg:opacity-0 lg:transition-[max-width,opacity] lg:duration-300 lg:group-data-[open=true]:max-w-[170px] lg:group-data-[open=true]:opacity-100">
                  {label}
                </span>
              </NavLink>
            ))}
          </div>
        ))}

        {/* Category groups (includes the Admin category on the desktop rail) */}
        {railGroups.map((group, groupIndex) => {
          const GroupIcon = group.icon;
          const isGroupActive = group.id === activeRailGroupId;
          const isHovered = hoveredGroupId === group.id;
          return (
            <section key={group.id} className={groupIndex || railDirect.length > 0 || navigation.flat.length > 0 ? "mt-1" : ""}>
              {/* Desktop: icon-only button — only the selected area stands out; hover opens the flyout */}
              <NavLink
                to={group.items[0]?.to ?? "/dashboard"}
                title={group.title}
                onMouseEnter={() => openPanel(group.id)}
                className={
                  `hidden lg:flex w-full items-center justify-center rounded-xl px-3 py-2.5 transition-colors duration-150 ${
                    isGroupActive
                      ? "text-accent bg-brand/15 ring-1 ring-inset ring-accent/40"
                      : isHovered
                        ? "text-fg bg-well/40"
                        : "text-fg/45 hover:text-fg hover:bg-well/40"
                  }`
                }
              >
                <GroupIcon className="shrink-0" size={18} strokeWidth={1.8} />
              </NavLink>

              {/* Mobile: show all items directly */}
              <div className="lg:hidden space-y-0.5">
                <p className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{group.title}</p>
                {group.items.map(({ label, to, icon: Icon }) => (
                  <NavLink
                    end={to === "/dashboard" || to === "/bot"}
                    key={to}
                    to={to}
                    title={label}
                    className={({ isActive }) =>
                      `relative flex min-h-10 items-center gap-3 rounded-xl px-3 text-sm transition-[color,box-shadow] ${
                        isActive ? "nm-active font-medium" : "nm-hover text-muted"
                      }`
                    }
                  >
                    <Icon className="shrink-0" size={17} strokeWidth={1.8} />
                    <span>{label}</span>
                    {(to === "/avisos" || to === "/feature/notifications") && unreadNotices > 0 && (
                      <span aria-label={`${unreadNotices} notificações não lidas`} className="grid min-w-5 shrink-0 place-items-center rounded-full bg-brand px-1.5 text-[10px] font-semibold text-white">
                        {unreadNotices > 99 ? "99+" : unreadNotices}
                      </span>
                    )}
                  </NavLink>
                ))}
              </div>
            </section>
          );
        })}

      </nav>

      {/* Bottom: app switch + user — hidden on desktop (sidebar shows icons only) */}
      <div className="border-t border-line-soft p-2 lg:hidden">
        {/* Mobile: app-switcher row in sidebar drawer */}
        {switchApps.length > 0 && (
          <div className="mb-2 space-y-1 border-b border-line-soft pb-2 lg:hidden">
            {switchApps.map((target) => (
              <Link
                aria-label={`Ir para o ${APPS[target].name}`}
                className="app-switch-row flex min-h-11 items-center gap-3 rounded-xl px-3 text-sm font-medium text-fg-2"
                data-target={target}
                key={target}
                onClick={() => setMobileOpen(false)}
                title={`Ir para o ${APPS[target].name} (mesma sessão)`}
                to={lastPath(target)}
              >
                <BrandLogo app={target} className="size-8 shrink-0" round />
                <span className="flex-1">{APPS[target].name}</span>
                <ArrowLeftRight className="shrink-0 text-muted" size={14} />
              </Link>
            ))}
          </div>
        )}
        <div ref={profileRef} className="relative">
          <button
            type="button"
            onClick={() => setProfileOpen((v) => !v)}
            className="flex w-full items-center justify-center gap-3 rounded-lg px-2 py-2.5 hover:bg-well"
          >
            {!isSuperAdmin && user?.avatar_url ? (
              <img src={user.avatar_url} alt="" className="size-9 rounded-full border border-line object-cover" />
            ) : (
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-brand-soft text-sm font-semibold text-accent">
                {(user?.full_name || user?.nickname || "F").slice(0, 1).toUpperCase()}
              </span>
            )}
            <span className="min-w-0 flex-1 overflow-hidden whitespace-nowrap opacity-100 lg:hidden">
              <span className="block truncate text-sm font-medium text-fg">{user?.full_name}</span>
            </span>
            <ChevronDown size={15} className={`hidden shrink-0 text-muted lg:block transition-transform ${profileOpen ? "rotate-180" : ""}`} />
          </button>
          {profileOpen && (
            <div className="absolute bottom-full left-0 right-0 mb-1 overflow-hidden rounded-xl border border-line shadow-xl" style={{ background: "var(--glass-fill-solid)" }}>
              <Link
                to="/profile"
                onClick={() => { closeProfile(); setMobileOpen(false); }}
                className="flex items-center gap-3 px-4 py-3 text-sm text-fg hover:bg-well"
              >
                <UserRound size={15} className="shrink-0 text-muted" />
                Configuração
              </Link>
              <Link
                to="/profile#aparencia"
                onClick={() => { closeProfile(); setMobileOpen(false); }}
                className="flex items-center gap-3 px-4 py-3 text-sm text-fg hover:bg-well"
              >
                <Palette size={15} className="shrink-0 text-muted" />
                Tema
              </Link>
              <Link
                to="/avisos"
                onClick={() => { closeProfile(); setMobileOpen(false); }}
                className="flex items-center gap-3 px-4 py-3 text-sm text-fg hover:bg-well"
              >
                <Bell size={15} className="shrink-0 text-muted" />
                Notificações
              </Link>
            </div>
          )}
        </div>
        <button
          onClick={() => { logout.mutate(); }}
          disabled={logout.isPending}
          className="mt-1 flex min-h-10 w-full items-center justify-center gap-3 rounded-lg px-2 text-sm text-muted hover:bg-danger-soft hover:text-danger disabled:opacity-50 lg:hidden"
        >
          <LogOut className="shrink-0" size={16} />
          <span>Sair</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-transparent text-fg">
      {/* Animated plexus background: flowing curved lines + particles, themed */}
      <AnimatedBackground />
      {/* Wave sweep when switching FlashPost <-> FlashBot */}
      <PanelSwapTransition app={app} />
      <aside
        className="sidebar-glow glass-bar fixed left-3 top-1/2 z-30 hidden w-[68px] max-h-[calc(100dvh-24px)] -translate-y-1/2 overflow-y-auto rounded-2xl lg:block"
        onMouseEnter={keepPanel}
        onMouseLeave={scheduleClose}
        onMouseMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          e.currentTarget.style.setProperty("--gx", `${e.clientX - r.left}px`);
          e.currentTarget.style.setProperty("--gy", `${e.clientY - r.top}px`);
        }}
      >
        {sidebar}
      </aside>
      {hoveredGroupId && railGroups.find(g => g.id === hoveredGroupId) && (
        <div
          className="sidebar-panel-enter glass-bar fixed left-[84px] top-1/2 z-[29] hidden max-h-[calc(100dvh-24px)] w-[210px] -translate-y-1/2 overflow-y-auto rounded-2xl p-2 lg:block"
          onMouseEnter={keepPanel}
          onMouseLeave={scheduleClose}
        >
          {(() => {
            const group = railGroups.find(g => g.id === hoveredGroupId)!;
            return (
              <>
                <p className="px-3 pb-1.5 pt-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{group.title}</p>
                {group.items.map(({ label, to, icon: Icon }) => (
                  <NavLink
                    end={to === "/dashboard" || to === "/bot"}
                    key={to}
                    to={to}
                    className={({ isActive }) =>
                      `flex min-h-9 items-center gap-2.5 rounded-xl px-3 text-sm transition-colors ${
                        isActive ? "nm-active font-medium" : "nm-hover text-muted"
                      }`
                    }
                    onClick={() => setHoveredGroupId(null)}
                  >
                    <Icon size={15} strokeWidth={1.8} className="shrink-0" />
                    <span>{label}</span>
                  </NavLink>
                ))}
              </>
            );
          })()}
        </div>
      )}
      <div className="lg:pl-[84px]">
        <header className="app-shell-header sticky top-0 z-20 flex items-center px-4 sm:px-6">
          {/* Left: logo + name on mobile (desktop uses sidebar) */}
          <div className="flex shrink-0 items-center">
            {hasWorkspaceOwnerAccess && !isAdminRoute ? (
              <Link
                aria-label="Ir ao painel"
                className="flex items-center gap-2"
                to={APPS[app].home}
              >
                <BrandLogo app={app} className="size-7 shrink-0" />
                <span className="font-display text-sm font-semibold text-fg">
                  Flash <span className="text-muted">|</span>{" "}
                  <span className={app === "bot" ? "text-[hsl(275,100%,65%)]" : "text-accent"}>
                    {app === "bot" ? "Bot" : "Post"}
                  </span>
                </span>
              </Link>
            ) : (
              <Link aria-label={isAdminRoute ? "Flash Adm" : APPS[app].name} className="flex items-center gap-2" to={isAdminRoute ? "/admin" : APPS[app].home}>
                {isAdminRoute ? <AdminEmblem className="size-8 shrink-0" /> : <BrandLogo app={app} className="size-8 shrink-0" />}
                <span className={`font-display text-base font-semibold ${isAdminRoute ? "falcon-adm-text" : "text-fg"}`}>{isAdminRoute ? "Flash Adm" : APPS[app].name}</span>
              </Link>
            )}
          </div>

          {/* Right: faturamento total pill only */}
          <div className="ml-auto flex shrink-0 items-center gap-2">
            <RevenueBadge enabled={hasWorkspaceOwnerAccess && !isAdminRoute} />
          </div>
        </header>
        <main className="app-shell-content min-h-[calc(100dvh-72px)] w-full px-4 py-4 sm:px-6 sm:py-6">
          <PushPrompt />
          <div className="page-enter" key={location.pathname}>
            <ErrorBoundary resetKey={location.pathname}>
              <Outlet context={{ notificationItems } satisfies ShellContext} />
            </ErrorBoundary>
          </div>
        </main>
      </div>
      {/* Person icon FAB bottom-left — opens the user menu (tema/conta/notificações). Mobile and desktop. */}
      <div className="fixed bottom-[calc(env(safe-area-inset-bottom)+92px)] left-4 z-40 lg:bottom-5 lg:left-[88px] [body[data-flow-editor]_&]:hidden [body[data-bottom-tabs]_&]:hidden [body[data-chat-open]_&]:hidden">
        <ProfileMenu
          menuPlacement="top"
          triggerClassName="glass-bar grid size-12 place-items-center rounded-full text-accent shadow-lg transition-transform hover:-translate-y-0.5 active:scale-95"
          triggerContent={<UserRound size={19} />}
        />
      </div>
      {hasWorkspaceOwnerAccess && !isAdminRoute && (() => {
        // bot always rightmost; flex-row-reverse makes first DOM item appear on the right.
        const fabTargets = switchApps
          .filter((a) => a !== app)
          .sort((a, b) => (a === "bot" ? -1 : b === "bot" ? 1 : 0));
        if (fabTargets.length === 0) return null;
        return (
          <div className="fixed bottom-6 right-4 z-30 flex flex-row-reverse items-center gap-2 max-lg:bottom-[calc(env(safe-area-inset-bottom)+92px)] [body[data-flow-editor]_&]:hidden [body[data-chat-open]_&]:hidden">
            {fabTargets.map((target) => (
              <Link
                key={target}
                aria-label={`Ir para o ${APPS[target].name}`}
                aria-busy={switchingTo === target}
                className={`shrink-0 rounded-full shadow-lg transition-transform touch-manipulation ${switchingTo === target ? "pointer-events-none scale-90 opacity-60" : "active:scale-95"}`}
                onClick={() => setSwitchingTo(target)}
                title={`Ir para o ${APPS[target].name}`}
                to={lastPath(target)}
              >
                <BrandLogo app={target} className={`size-12 ${switchingTo === target ? "animate-pulse" : ""}`} round />
              </Link>
            ))}
          </div>
        );
      })()}
      <nav
        aria-label="Navegação principal"
        className="app-mobile-nav glass-bar fixed z-30 flex gap-0.5 lg:hidden"
      >
        {mobileLinks.map(({ label, short, to, icon: Icon }) => (
          <NavLink
            end={to === "/dashboard" || to === "/admin" || to === "/bot"}
            key={to}
            to={to}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              `group/nav flex min-h-[52px] min-w-0 flex-auto flex-col items-center justify-center gap-1 rounded-[20px] px-0 text-[9px] tracking-[-0.02em] min-[360px]:px-1 min-[360px]:tracking-[-0.01em] min-[360px]:text-[10px] font-medium transition-colors ${
                isActive
                  ? "nm-active"
                  : "text-muted active:text-fg-2"
              }`
            }
          >
            {({ isActive }) => (
              <>
                <span
                  className={`grid h-7 w-10 place-items-center rounded-full transition-[max-width,opacity] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
                    isActive ? "text-accent" : ""
                  }`}
                >
                  <Icon size={18} strokeWidth={isActive ? 2.2 : 1.8} />
                </span>
                <span className="max-w-full truncate whitespace-nowrap">{short ?? label}</span>
              </>
            )}
          </NavLink>
        ))}
        <button
          aria-expanded={mobileOpen}
          aria-haspopup="dialog"
          aria-label="Todas as funções"
          className="group/nav flex min-h-[52px] min-w-0 flex-auto flex-col items-center justify-center gap-1 rounded-[20px] px-0 text-[9px] font-medium text-muted active:text-fg-2 min-[360px]:px-1 min-[360px]:text-[10px]"
          onClick={() => setMobileOpen(true)}
          type="button"
        >
          <span className="grid h-7 w-10 place-items-center rounded-full bg-brand text-white">
            <Plus size={18} strokeWidth={2.2} />
          </span>
          <span>Mais</span>
        </button>
      </nav>
      {mobileOpen && (
        <div className="fixed inset-0 z-[60] lg:hidden">
          <button aria-label="Fechar" className="glass-overlay absolute inset-0" onClick={() => setMobileOpen(false)} type="button" />
          <section
            aria-label="Todas as funções"
            aria-modal="true"
            className="glass-modal modal-enter absolute inset-x-0 bottom-0 max-h-[82dvh] overflow-y-auto !rounded-b-none px-4 pb-[calc(env(safe-area-inset-bottom)+16px)] pt-3"
            role="dialog"
          >
            <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-line" />
            {switchApps.length > 0 && (
              <div className={`mb-3 grid gap-2 ${switchApps.length > 1 ? "grid-cols-2" : "grid-cols-1"}`}>
                {switchApps.map((target) => (
                  <Link
                    className="app-switch-row flex min-h-14 items-center gap-3 rounded-xl px-3 text-sm font-medium text-fg"
                    data-target={target}
                    key={target}
                    onClick={() => setMobileOpen(false)}
                    to={lastPath(target)}
                  >
                    <BrandLogo app={target} className="size-9 shrink-0" round />
                    <span className="flex-1 truncate">{APPS[target].name}</span>
                    {switchApps.length === 1 && <ArrowLeftRight className="shrink-0 text-muted" size={14} />}
                  </Link>
                ))}
              </div>
            )}
            {(
              [
                [isAdminRoute ? "Administração" : "Funções", [...mobileOverflow, ...navigation.flat]],
              ] as const
            )
              .filter(([, items]) => items.length > 0)
              .map(([title, items], index) => (
                <div className={index ? "mt-3 border-t border-line-soft pt-3" : ""} key={title}>
                  <p className="mb-1 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{title}</p>
                  <div className="grid grid-cols-2 gap-1">
                    {items.map(({ label, to, icon: Icon }) => (
                      <NavLink
                        className={({ isActive }) =>
                          `flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm ${isActive ? "nm-active font-medium" : "text-fg-2"}`
                        }
                        key={to}
                        to={to}
                      >
                        <Icon className="shrink-0 text-accent" size={16} />
                        <span className="truncate">{label}</span>
                      </NavLink>
                    ))}
                  </div>
                </div>
              ))}
            <div className="mt-1 space-y-1">
              {navigation.groups.map((group) => {
                const open = Boolean(openGroups[group.id]);
                const GroupIcon = group.icon;
                return (
                  <div key={group.id}>
                    <button
                      aria-expanded={open}
                      className="flex min-h-12 w-full items-center gap-3 rounded-xl px-3 text-sm font-medium text-fg"
                      onClick={() => toggleGroup(group.id)}
                      type="button"
                    >
                      <GroupIcon className="text-accent" size={18} />
                      <span className="flex-1 text-left">{group.title}</span>
                      <ChevronDown className={`text-muted transition-transform ${open ? "rotate-180" : ""}`} size={16} />
                    </button>
                    {open && (
                      <div className="mb-1 ml-5 space-y-0.5 border-l border-line-soft pl-3">
                        {group.items.map(({ label, to, icon: Icon }) => (
                          <NavLink
                            className={({ isActive }) =>
                              `flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm ${isActive ? "nm-active font-medium" : "text-muted"}`
                            }
                            key={to}
                            to={to}
                          >
                            <Icon size={16} />
                            {label}
                          </NavLink>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
            {navigation.admin.length > 0 && (
              <div className="mt-3 border-t border-line-soft pt-3">
                <p className="mb-1 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">Administração (Super Admin)</p>
                <div className="grid grid-cols-2 gap-1">
                  {navigation.admin.map(({ label, to, icon: Icon }) => (
                    <NavLink
                      className={({ isActive }) =>
                        `flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm ${isActive ? "nm-active font-medium" : "text-fg-2"}`
                      }
                      key={to}
                      to={to}
                    >
                      <Icon className="shrink-0 text-accent" size={16} />
                      <span className="truncate">{label}</span>
                    </NavLink>
                  ))}
                </div>
              </div>
            )}
            <div className="mt-3 flex gap-2 border-t border-line-soft pt-3">
              <Link className="btn-secondary flex-1" to="/profile">Perfil</Link>
              <button className="btn-secondary flex-1" disabled={logout.isPending} onClick={() => logout.mutate()} type="button">
                Sair
              </button>
            </div>
          </section>
        </div>
      )}
      {installGuideOpen && isMobileDevice && !isStandalone && (
        <div
          className="glass-overlay fixed inset-0 z-[80] grid items-end p-3 sm:items-center sm:justify-items-center"
          onClick={dismissInstallGuide}
        >
          <section
            aria-labelledby="install-guide-title"
            aria-modal="true"
            className="glass-modal modal-enter w-full max-w-md p-4 sm:p-5"
            onClick={(event) => event.stopPropagation()}
            role="dialog"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-xs font-medium uppercase tracking-[0.14em] text-accent">
                  App Flash
                </p>
                <h2 id="install-guide-title" className="mt-2 text-lg font-semibold text-fg">
                  Adicione à tela de início
                </h2>
              </div>
              <button
                aria-label="Fechar instruções"
                className="grid size-9 shrink-0 place-items-center rounded-lg text-muted hover:bg-well"
                onClick={dismissInstallGuide}
                type="button"
              >
                <X size={17} />
              </button>
            </div>
            {isIosDevice ? (
              <ol className="mt-4 space-y-3 text-sm leading-6 text-fg-2">
                <li className="flex gap-3">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-soft text-xs text-accent">1</span>
                  No Safari, toque em <Share className="mt-1 inline shrink-0 text-accent" size={15} />{" "}
                  Compartilhar.
                </li>
                <li className="flex gap-3">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-soft text-xs text-accent">2</span>
                  Escolha “Adicionar à Tela de Início” e confirme em “Adicionar”.
                </li>
              </ol>
            ) : (
              <p className="mt-4 text-sm leading-6 text-fg-2">
                {installPrompt
                  ? "Adicione o Flash à tela inicial para abrir em modo de aplicativo."
                  : "Abra o menu do navegador e escolha “Instalar app” ou “Adicionar à tela inicial”."}
              </p>
            )}
            <p className="mt-4 rounded-lg border border-line bg-surface p-3 text-xs leading-5 text-muted">
              {isIosDevice
                ? "Depois de adicionar, abra o ícone Flash pela tela de início. O app abrirá sem a barra de endereço."
                : "A instalação mantém sua sessão e abre o Flash numa janela própria."}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                className="min-h-10 rounded-lg px-3 text-sm text-muted hover:bg-well"
                onClick={dismissInstallGuide}
                type="button"
              >
                Agora não
              </button>
              {!isIosDevice && installPrompt && (
                <button
                  className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-brand px-4 text-sm font-semibold text-white hover:bg-brand-strong"
                  onClick={() => void installApp()}
                  type="button"
                >
                  Instalar
                </button>
              )}
              {!isIosDevice && !installPrompt && (
                <button
                  className="min-h-10 rounded-lg bg-brand px-4 text-sm font-semibold text-white hover:bg-brand-strong"
                  onClick={dismissInstallGuide}
                  type="button"
                >
                  Entendi
                </button>
              )}
            </div>
          </section>
        </div>
      )}
      {toast && (
        <div
          className="glass-modal modal-enter fixed left-4 right-4 top-[calc(5rem+env(safe-area-inset-top))] z-[95] mx-auto max-w-sm !rounded-2xl !border-success/30 px-4 py-3 text-sm text-success sm:left-auto sm:right-5"
          role="status"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
