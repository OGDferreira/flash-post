import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, CircleAlert, Link2, LoaderCircle, Smartphone, X } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { apiRequest } from "@/services/api";

export type InstagramMetaApp = {
  id: string;
  display_name: string;
  app_id: string;
  is_selected: boolean;
  connected_accounts: number;
  credential_kind?: string;
};

export type InstagramMetaAppsResponse = {
  selected_app_id: string | null;
  can_manage: boolean;
  apps: InstagramMetaApp[];
  /** The platform Instagram app: when available everyone just taps "Conectar". */
  platform?: { available: boolean; blocked: boolean; app_id: string | null };
  devil_available?: boolean;
};

/** Whether this user can start a connection right now (platform app or a workspace app). */
export function canConnect(data: InstagramMetaAppsResponse | undefined): boolean {
  if (!data) return false;
  const platformReady = Boolean(data.platform?.available && !data.platform.blocked);
  return platformReady || data.apps.length > 0;
}

export const metaAppsQueryKey = ["instagram", "apps"] as const;

type ConnectAppsPanelProps = {
  onClose: () => void;
  /** Where the OAuth callback should send the user back to. */
  returnTo: "/dashboard" | "/feature/accounts";
  /** When set, only apps of this kind are shown (platform app is hidden). */
  kind?: "instagram_unified_login";
};

function connectedLabel(count: number) {
  if (count === 0) return "Sem contas conectadas";
  return count === 1 ? "1 conta conectada" : `${count} contas conectadas`;
}

/**
 * Meta app picker shared by the owner and collaborator flows. The backend
 * re-checks membership, role and workspace for both the start and the OAuth
 * callback, so the modal only chooses which app the new account will use.
 */
export function ConnectAppsPanel({ onClose, returnTo, kind }: ConnectAppsPanelProps) {
  const [pendingAppId, setPendingAppId] = useState<string | null>(null);
  const apps = useQuery({
    queryKey: metaAppsQueryKey,
    queryFn: () => apiRequest<InstagramMetaAppsResponse>("/api/instagram/apps"),
    staleTime: 30_000,
    retry: false,
  });
  const connect = useMutation({
    // appId "" = platform (FlashPost) app; "__devil__" = DevilPost; otherwise workspace's own app
    mutationFn: (appId: string) => {
      let params: Record<string, string>;
      if (appId === "__devil__") params = { use_devil: "true", return_to: returnTo };
      else if (!appId) params = { use_platform: "true", return_to: returnTo };
      else params = { app_id: appId, return_to: returnTo };
      return apiRequest<{ authorization_url: string }>(
        `/api/instagram/connect?${new URLSearchParams(params)}`,
        { method: "POST" },
      );
    },
    onMutate: (appId) => setPendingAppId(appId),
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
    onError: () => setPendingAppId(null),
  });
  const rawAppList = apps.data?.apps ?? [];
  const appList = kind ? rawAppList.filter((a) => a.credential_kind === kind) : rawAppList;
  const platform = apps.data?.platform;
  // Platform app is hidden when filtering by kind (unified flow uses own app only).
  const platformReady = Boolean(!kind && platform?.available && !platform.blocked);
  // With platform preferred OR no own apps, go straight to Instagram (one tap).
  const platformPreferred = (() => { try { return localStorage.getItem('flashpost_platform_preferred') === 'true'; } catch { return false; } })();
  const direct = platformReady && (platformPreferred || appList.length === 0);
  const started = useRef(false);
  useEffect(() => {
    if (!direct || started.current) return;
    started.current = true;
    connect.mutate("");
  }, [direct, connect]);

  return (
    <section aria-label="Conectar conta do Instagram" className="glass-panel p-4 sm:p-5">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-fg">
            {kind === "instagram_unified_login"
              ? "Conectar via Login Unificado"
              : direct
                ? "Conectar conta do Instagram"
                : "Escolha o aplicativo"}
          </h3>
          <p className="mt-1 text-xs leading-5 text-muted">
            {kind === "instagram_unified_login"
              ? "Escolha o app Meta com Login Unificado. O token nunca expira e cobre múltiplas contas."
              : direct
                ? "Você será levado ao Instagram para autorizar a conta profissional. Depois volta para cá."
                : "Use o app do FlashPost ou o seu próprio app Meta. A nova conta fica vinculada ao app escolhido; as já conectadas não mudam."}
          </p>
        </div>
        <button
          aria-label="Fechar"
          className="btn-ghost !min-h-9 !px-2.5"
          disabled={connect.isPending}
          onClick={onClose}
          type="button"
        >
          <X size={16} />
        </button>
      </div>
      {apps.isLoading && (
        <div className="space-y-2.5" aria-busy="true" aria-label="Carregando aplicativos">
          {[0, 1].map((item) => (
            <div className="skeleton h-[72px]" key={item} />
          ))}
        </div>
      )}

      {apps.error && (
        <div className="flex items-start gap-3 rounded-xl border border-danger/30 bg-danger-soft/80 p-4 text-sm text-danger">
          <CircleAlert className="mt-0.5 shrink-0" size={16} />
          <div>
            <p>Não foi possível carregar os aplicativos Meta.</p>
            <button className="mt-2 text-xs font-medium underline" onClick={() => void apps.refetch()} type="button">
              Tentar novamente
            </button>
          </div>
        </div>
      )}

      {platform?.blocked && (
        <p className="rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning" role="status">
          O app do FlashPost não está liberado para a sua conta. Conecte com o seu próprio app Meta ou fale com o suporte.
        </p>
      )}

      {direct && (
        <button
          className="btn-primary w-full justify-center"
          disabled={connect.isPending || (pendingAppId === "" && !connect.error)}
          onClick={() => connect.mutate("")}
          type="button"
        >
          {connect.isPending || (pendingAppId === "" && !connect.error) ? <LoaderCircle className="animate-spin" size={16} /> : <ArrowUpRight size={16} />}
          {connect.error ? "Tentar novamente" : "Abrindo o Instagram…"}
        </button>
      )}

      {platformReady && !direct && (
        <button
          className="group mb-3 flex w-full items-center gap-3 rounded-2xl border border-brand/40 bg-brand-soft/50 p-4 text-left transition-shadow hover:text-accent active:shadow-none disabled:cursor-wait disabled:opacity-60"
          disabled={connect.isPending}
          onClick={() => connect.mutate("")}
          type="button"
        >
          <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-brand/40 bg-brand/15 text-sm font-semibold text-accent">FP</span>
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-2">
              <span className="truncate font-medium text-fg">App do FlashPost</span>
              <span className="rounded-full bg-brand/15 px-2 py-0.5 text-[10px] font-medium uppercase tracking-[0.08em] text-accent">Recomendado</span>
            </span>
            <span className="mt-1 block text-xs text-muted">Conecte em um toque, sem criar um app Meta.</span>
          </span>
          {pendingAppId === "" && connect.isPending ? (
            <LoaderCircle className="shrink-0 animate-spin text-accent" size={18} />
          ) : (
            <ArrowUpRight className="shrink-0 text-muted transition group-hover:text-accent" size={18} />
          )}
        </button>
      )}

      {apps.data && !platformReady && appList.length === 0 && (
        <div className="rounded-xl border border-dashed border-line px-4 py-5 text-center">
          <Smartphone className="mx-auto text-accent" size={22} />
          <p className="mt-3 text-sm text-fg-2">
            {kind === "instagram_unified_login"
              ? "Nenhum app com Login Unificado configurado."
              : "Nenhum aplicativo Meta configurado."}
          </p>
          {apps.data.can_manage ? (
            <Link className="btn-secondary mt-4" onClick={onClose} to="/feature/meta-apps">
              {kind === "instagram_unified_login" ? "Configurar App Meta Unificado" : "Configurar aplicativo Meta"}
            </Link>
          ) : (
            <p className="mt-1 text-xs text-muted">Peça ao responsável do workspace para configurar.</p>
          )}
        </div>
      )}

      {appList.length > 0 && platformReady && !direct && (
        <p className="mb-2 text-xs font-medium uppercase tracking-[0.08em] text-muted">Ou use o seu próprio app</p>
      )}

      {appList.length > 0 && (
        <ul className="grid gap-3 md:grid-cols-2">
          {appList.map((app) => {
            const isPending = pendingAppId === app.id && connect.isPending;
            const empty = app.connected_accounts === 0;
            return (
              <li key={app.id}>
                <button
                  className="group flex w-full items-center gap-3 rounded-2xl border border-line bg-surface p-4 text-left transition-shadow hover:text-accent active:shadow-none disabled:cursor-wait disabled:opacity-60"
                  disabled={connect.isPending}
                  onClick={() => connect.mutate(app.id)}
                  type="button"
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-line bg-brand-soft text-sm font-semibold text-accent">
                    {app.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="truncate font-medium text-fg">{app.display_name}</span>
                      {app.is_selected && (
                        <span className="rounded-full bg-brand/15 px-2 py-0.5 text-[10px] font-medium uppercase tracking-[0.08em] text-accent">
                          Padrão
                        </span>
                      )}
                    </span>
                    <span className="mt-1 block truncate text-xs text-muted">App ID {app.app_id}</span>
                    <span
                      className={`mt-2 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        empty
                          ? "bg-warning/10 text-warning"
                          : "bg-success/10 text-success"
                      }`}
                    >
                      <span className={`size-1.5 rounded-full ${empty ? "bg-warning" : "bg-success"}`} />
                      {connectedLabel(app.connected_accounts)}
                    </span>
                  </span>
                  {isPending ? (
                    <LoaderCircle className="shrink-0 animate-spin text-accent" size={18} />
                  ) : (
                    <ArrowUpRight
                      className="shrink-0 text-muted transition group-hover:text-accent"
                      size={18}
                    />
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {apps.data?.devil_available && !kind && (
        <>
          {(platformReady || appList.length > 0) && (
            <p className="mb-2 mt-3 text-xs font-medium uppercase tracking-[0.08em] text-muted">Ou conecte via parceiro</p>
          )}
          <button
            className="group flex w-full items-center gap-3 rounded-2xl border border-line bg-surface p-4 text-left transition-shadow hover:text-accent active:shadow-none disabled:cursor-wait disabled:opacity-60"
            disabled={connect.isPending}
            onClick={() => connect.mutate("__devil__")}
            type="button"
          >
            <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-line bg-surface text-sm font-semibold text-muted">DP</span>
            <span className="min-w-0 flex-1">
              <span className="truncate font-medium text-fg">DevilPost</span>
              <span className="mt-1 block text-xs text-muted">Conecte via o app Meta da DevilPost.</span>
            </span>
            {pendingAppId === "__devil__" && connect.isPending ? (
              <LoaderCircle className="shrink-0 animate-spin text-accent" size={18} />
            ) : (
              <ArrowUpRight className="shrink-0 text-muted transition group-hover:text-accent" size={18} />
            )}
          </button>
        </>
      )}

      {connect.error && (
        <p className="mt-3 rounded-xl border border-danger/30 bg-danger-soft/80 px-4 py-3 text-sm text-danger" role="alert">
          Não foi possível iniciar a conexão. Tente novamente.
        </p>
      )}
    </section>
  );
}

/**
 * One tap to the Instagram: with the platform app the "Conectar conta" button itself starts
 * the authorization (no picker, no second button). Without it, the app picker opens.
 */
export function useConnectInstagram(returnTo: ConnectAppsPanelProps["returnTo"], openPicker: () => void) {
  const apps = useQuery({
    queryKey: metaAppsQueryKey,
    queryFn: () => apiRequest<InstagramMetaAppsResponse>("/api/instagram/apps"),
    staleTime: 30_000,
    retry: false,
  });
  const connect = useMutation({
    mutationFn: () =>
      apiRequest<{ authorization_url: string }>(`/api/instagram/connect?${new URLSearchParams({ use_platform: "true", return_to: returnTo })}`, {
        method: "POST",
      }),
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
    onError: openPicker, // the picker shows the error and the other ways to connect
  });
  const platform = apps.data?.platform;
  // Direct when platform preferred (localStorage) or no own apps registered.
  const platformPreferred = (() => { try { return localStorage.getItem('flashpost_platform_preferred') === 'true'; } catch { return false; } })();
  const direct = Boolean(platform?.available && !platform.blocked) && (platformPreferred || (apps.data?.apps.length ?? 0) === 0);
  return {
    start: () => (direct ? connect.mutate() : openPicker()),
    // Stays busy while the browser leaves for the Instagram.
    pending: connect.isPending || connect.isSuccess,
  };
}

export function ConnectInstagramButton({
  returnTo,
  className = "btn-primary",
  label = "Conectar conta",
}: {
  returnTo: ConnectAppsPanelProps["returnTo"];
  className?: string;
  label?: string;
}) {
  const navigate = useNavigate();
  const { start, pending } = useConnectInstagram(returnTo, () => navigate("/feature/accounts?connect=1"));
  return (
    <button className={className} disabled={pending} onClick={start} type="button">
      {pending ? <LoaderCircle className="animate-spin" size={16} /> : <Link2 size={16} />}
      {pending ? "Abrindo o Instagram…" : label}
    </button>
  );
}
