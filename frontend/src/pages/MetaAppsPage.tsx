import { useCallback, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleHelp, Copy, Link, Pencil, Plus, Save, Trash2, X } from "lucide-react";

import { ErrorState, LoadingState } from "@/components/PageState";
import { CopyField } from "@/components/ui/CopyField";
import { MetaSetupModal } from "@/features/meta/MetaSetupModal";
import { ApiError, apiRequest } from "@/services/api";
import { confirmAction } from "@/lib/confirm";

type InstagramMetaApp = {
  id: string;
  display_name: string;
  meta_app_name: string;
  app_id: string;
  credential_kind: "legacy" | "instagram_business_login" | "instagram_unified_login";
  config_id: string | null;
  category: string | null;
  app_link: string | null;
  is_selected: boolean;
  app_secret_configured: boolean;
  connected_accounts: number;
};

type InstagramMetaAppsResponse = {
  callback_url: string;
  selected_app_id: string | null;
  apps: InstagramMetaApp[];
  platform?: { available: boolean; blocked: boolean; app_id: string | null };
};

type ConnectionLink = {
  id: string;
  token: string;
  url: string;
  label: string | null;
  app_name: string | null;
  use_platform: boolean;
  created_at: string;
  used_count: number;
};

type AppSectionProps = {
  kind: "instagram_business_login" | "instagram_unified_login";
  apps: InstagramMetaApp[];
  callbackUrl: string | undefined;
  onSelect: (id: string) => void;
  onRemove: (id: string) => void;
  onUpdate: (id: string, name: string, secret: string) => void;
  onCreate: (payload: {
    display_name: string;
    app_id: string;
    app_secret: string;
    credential_kind: "instagram_business_login" | "instagram_unified_login";
    config_id?: string;
  }) => void;
  isSelectPending: boolean;
  isRemovePending: boolean;
  isUpdatePending: boolean;
  isCreatePending: boolean;
  mutationMessage: string | null;
};

function AppSection({
  kind,
  apps,
  callbackUrl,
  onSelect,
  onRemove,
  onUpdate,
  onCreate,
  isSelectPending,
  isRemovePending,
  isUpdatePending,
  isCreatePending,
  mutationMessage,
}: AppSectionProps) {
  const isUnified = kind === "instagram_unified_login";

  const [displayName, setDisplayName] = useState("");
  const [appId, setAppId] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [configId, setConfigId] = useState("");
  const [editingAppId, setEditingAppId] = useState<string | null>(null);
  const [editDisplayName, setEditDisplayName] = useState("");
  const [editAppSecret, setEditAppSecret] = useState("");
  const [setupOpen, setSetupOpen] = useState(false);

  const submitCreate = (e: React.FormEvent) => {
    e.preventDefault();
    onCreate({
      display_name: displayName,
      app_id: appId,
      app_secret: appSecret,
      credential_kind: kind,
      ...(isUnified ? { config_id: configId } : {}),
    });
    setDisplayName("");
    setAppId("");
    setAppSecret("");
    setConfigId("");
  };

  return (
    <section className="space-y-4 rounded-xl border border-line bg-surface p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="font-medium text-fg">
            {isUnified ? "Apps Meta Unificados" : "Apps Meta"}
          </h3>
          <p className="mt-2 text-sm leading-6 text-muted">
            {isUnified
              ? "Cadastre apps que usam a API do Instagram com Login Unificado (Facebook Login for Business). O token gerado é do tipo Business Integration System User e não expira. Apps novos criados na Meta usam este tipo por padrão."
              : "Cadastre as credenciais de apps com Instagram Business Login (login via Instagram). O segredo é criptografado no servidor e nunca é exibido novamente."}
          </p>
        </div>
        <button className="btn-secondary shrink-0" onClick={() => setSetupOpen(true)} type="button">
          <CircleHelp size={15} />
          Como configurar
        </button>
      </div>

      {!isUnified && callbackUrl && (
        <CopyField
          hint="Cole exatamente esta URL em Business login settings → OAuth redirect URIs, no painel do seu app na Meta."
          label="URL de callback (OAuth redirect URI)"
          value={callbackUrl}
        />
      )}
      {isUnified && callbackUrl && (
        <CopyField
          hint="Cole esta URL como redirect URI na configuração de Login Unificado do seu app na Meta (API setup with Unified login → configuração → URL de redirecionamento)."
          label="URL de callback (redirect URI)"
          value={callbackUrl}
        />
      )}

      <MetaSetupModal
        callbackUrl={callbackUrl}
        kind={kind}
        onClose={() => setSetupOpen(false)}
        open={setupOpen}
      />

      {mutationMessage && <ErrorState message={mutationMessage} />}

      <div className="space-y-3">
        {apps.map((app) => (
          <article
            className={`space-y-4 rounded-lg border p-4 ${
              app.is_selected
                ? "border-brand bg-brand-soft"
                : "border-line bg-surface-inset"
            }`}
            key={app.id}
          >
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h4 className="font-medium text-fg">{app.display_name}</h4>
                  {app.is_selected && (
                    <span className="rounded-full bg-[#26366f] px-2 py-0.5 text-xs text-accent">
                      Selecionado
                    </span>
                  )}
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs ${
                      app.connected_accounts
                        ? "bg-success/10 text-success"
                        : "bg-warning/10 text-warning"
                    }`}
                  >
                    {app.connected_accounts === 0
                      ? "Sem contas conectadas"
                      : app.connected_accounts === 1
                        ? "1 conta conectada"
                        : `${app.connected_accounts} contas conectadas`}
                  </span>
                </div>
                <p className="mt-1 text-sm text-muted">
                  {isUnified ? "Meta App ID" : "Instagram App ID"}: {app.app_id}
                  {isUnified && app.config_id ? ` · config_id: ${app.config_id}` : ""}
                </p>
                <p className="mt-1 text-xs text-muted">
                  {app.credential_kind === "legacy"
                    ? "App legado: credenciais e contas vinculadas preservadas."
                    : isUnified
                      ? "API do Instagram com Login Unificado (token de sistema)."
                      : "API do Instagram com Login do Instagram."}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <button
                  className="grid size-10 place-items-center rounded-lg border border-line text-fg-2 hover:bg-surface-raised"
                  type="button"
                  aria-label={`Editar ${app.display_name}`}
                  onClick={() => {
                    setEditingAppId(app.id);
                    setEditDisplayName(app.display_name);
                    setEditAppSecret("");
                  }}
                >
                  <Pencil size={15} />
                </button>
                {!app.is_selected && (
                  <button
                    className="min-h-10 rounded-lg border border-line px-3 py-2 text-sm text-accent hover:bg-brand-soft disabled:opacity-60"
                    type="button"
                    disabled={isSelectPending}
                    onClick={() => onSelect(app.id)}
                  >
                    Usar para novas conexões
                  </button>
                )}
                <button
                  className="grid size-10 place-items-center rounded-lg border border-danger/30 text-danger hover:bg-danger-soft disabled:opacity-60"
                  type="button"
                  aria-label={`Remover ${app.display_name}`}
                  disabled={isRemovePending}
                  onClick={async () => {
                    if (
                      await confirmAction(
                        `Remover o aplicativo "${app.display_name}"? Apps com contas Instagram conectadas não podem ser removidos.`,
                      )
                    ) {
                      onRemove(app.id);
                    }
                  }}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
            {editingAppId === app.id && (
              <form
                className="grid gap-3 border-t border-line pt-4 sm:grid-cols-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  onUpdate(app.id, editDisplayName, editAppSecret);
                  setEditingAppId(null);
                  setEditDisplayName("");
                  setEditAppSecret("");
                }}
              >
                <label className="grid gap-2 text-sm text-fg-2">
                  Nome interno
                  <input
                    className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
                    maxLength={120}
                    required
                    value={editDisplayName}
                    onChange={(event) => setEditDisplayName(event.target.value)}
                  />
                </label>
                <label className="grid gap-2 text-sm text-fg-2">
                  {isUnified ? "Novo Meta App Secret (opcional)" : "Novo Instagram App Secret (opcional)"}
                  <input
                    autoComplete="new-password"
                    className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
                    maxLength={512}
                    type="password"
                    value={editAppSecret}
                    onChange={(event) => setEditAppSecret(event.target.value)}
                    placeholder="Deixe vazio para manter o atual"
                  />
                </label>
                <div className="flex items-center gap-2 sm:col-span-2">
                  <button
                    className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-brand px-3 py-2 text-sm text-white disabled:opacity-60"
                    type="submit"
                    disabled={isUpdatePending || !editDisplayName.trim()}
                  >
                    <Save size={15} />
                    {isUpdatePending ? "Salvando..." : "Salvar alterações"}
                  </button>
                  <button
                    className="grid size-10 place-items-center rounded-lg border border-line text-fg-2"
                    type="button"
                    aria-label="Cancelar edição"
                    onClick={() => {
                      setEditingAppId(null);
                      setEditAppSecret("");
                    }}
                  >
                    <X size={15} />
                  </button>
                </div>
              </form>
            )}
          </article>
        ))}
        {apps.length === 0 && (
          <p className="rounded-lg border border-dashed border-line px-4 py-3 text-sm text-muted">
            {isUnified
              ? "Nenhum app unificado cadastrado. Adicione abaixo as credenciais de um app com Login Unificado."
              : "Nenhum aplicativo cadastrado. Adicione as credenciais do Instagram Business Login abaixo."}
          </p>
        )}
      </div>

      <form
        className="grid gap-4 border-t border-line-soft pt-5 sm:grid-cols-2"
        onSubmit={submitCreate}
      >
        <label className="grid gap-2 text-sm text-fg-2 sm:col-span-2">
          Nome para identificar o aplicativo
          <input
            autoComplete="off"
            className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
            maxLength={120}
            required
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            placeholder="Ex.: App principal da marca"
          />
        </label>
        <label className="grid gap-2 text-sm text-fg-2">
          {isUnified ? "Meta App ID" : "Instagram App ID"}
          <span className="text-xs leading-5 text-muted">
            {isUnified
              ? "No painel da Meta, use o App ID em Configurações → Básico."
              : "No painel da Meta, use o Instagram App ID em Instagram → API setup with Instagram login → Business login settings. Não use o App ID de Configurações Básicas."}
          </span>
          <input
            autoComplete="off"
            className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
            inputMode="numeric"
            maxLength={64}
            pattern="[0-9]+"
            required
            value={appId}
            onChange={(event) => setAppId(event.target.value)}
          />
        </label>
        <label className="grid gap-2 text-sm text-fg-2">
          {isUnified ? "Meta App Secret" : "Instagram App Secret"}
          <span className="text-xs leading-5 text-muted">
            {isUnified
              ? "Use a Chave Secreta do app em Configurações → Básico."
              : "Use o Instagram App Secret na mesma tela Business login settings, não o App Secret de Configurações Básicas."}
          </span>
          <input
            autoComplete="new-password"
            className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
            maxLength={512}
            type="password"
            required
            value={appSecret}
            onChange={(event) => setAppSecret(event.target.value)}
            placeholder="Cole o App Secret"
          />
        </label>
        {isUnified && (
          <label className="grid gap-2 text-sm text-fg-2 sm:col-span-2">
            ID da configuração (config_id)
            <span className="text-xs leading-5 text-muted">
              No painel da Meta, em API setup with Unified login, crie a configuração e copie o
              config_id. Registre a URL de callback do Flash como redirect URI nessa configuração.
            </span>
            <input
              autoComplete="off"
              className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
              inputMode="numeric"
              maxLength={64}
              pattern="[0-9]+"
              required
              value={configId}
              onChange={(event) => setConfigId(event.target.value)}
              placeholder="Ex.: 123456789012345"
            />
          </label>
        )}
        <p className="text-xs leading-5 text-muted sm:col-span-2">
          {isUnified
            ? "O app Meta deve usar Facebook Login for Business com um caso de uso do Instagram. O token gerado é de sistema e não expira — ideal para automações de longa duração. O segredo não é retornado nem compartilhado com outros workspaces."
            : "O app Meta deve ser do tipo Business e ter o Instagram Business Login configurado. Cadastre o URI de callback exibido pelo Flash entre os OAuth redirect URIs nessa mesma configuração. O segredo não é retornado nem compartilhado com outros workspaces."}
        </p>
        <div className="flex items-center gap-3 sm:col-span-2">
          <button
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:bg-brand disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={
              isCreatePending ||
              displayName.trim().length === 0 ||
              appId.trim().length === 0 ||
              appSecret.trim().length === 0 ||
              (isUnified && configId.trim().length === 0)
            }
          >
            <Plus size={15} />
            {isCreatePending ? "Validando e salvando..." : "Adicionar aplicativo"}
          </button>
        </div>
      </form>
    </section>
  );
}

export function MetaAppsPage() {
  const queryClient = useQueryClient();

  const [platformPreferred, setPlatformPreferred] = useState(() => {
    try { return localStorage.getItem('flashpost_platform_preferred') === 'true'; } catch { return false; }
  });
  const togglePlatformPreferred = () => {
    const next = !platformPreferred;
    try { if (next) localStorage.setItem('flashpost_platform_preferred', 'true'); else localStorage.removeItem('flashpost_platform_preferred'); } catch {}
    setPlatformPreferred(next);
  };

  const accounts = useQuery({
    queryKey: ["instagram", "accounts"],
    queryFn: () => apiRequest<{ can_manage: boolean }>("/api/instagram/accounts"),
    retry: false,
  });
  const metaApps = useQuery({
    queryKey: ["instagram", "apps"],
    queryFn: () => apiRequest<InstagramMetaAppsResponse>("/api/instagram/apps"),
    enabled: accounts.data?.can_manage === true,
    retry: false,
  });
  const invalidateApps = () => {
    void queryClient.invalidateQueries({ queryKey: ["instagram", "apps"] });
  };

  const createMetaApp = useMutation({
    mutationFn: (payload: {
      display_name: string;
      app_id: string;
      app_secret: string;
      credential_kind: "instagram_business_login" | "instagram_unified_login";
      config_id?: string;
    }) => apiRequest<{ app: InstagramMetaApp }>("/api/instagram/apps", { method: "POST", body: payload }),
    onSuccess: invalidateApps,
  });
  const selectMetaApp = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/instagram/apps/${id}/select`, { method: "PUT" }),
    onSuccess: invalidateApps,
  });
  const updateMetaApp = useMutation({
    mutationFn: ({ id, name, secret }: { id: string; name: string; secret: string }) =>
      apiRequest(`/api/instagram/apps/${id}`, {
        method: "PATCH",
        body: { display_name: name, ...(secret.trim() ? { app_secret: secret } : {}) },
      }),
    onSuccess: invalidateApps,
  });
  const removeMetaApp = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/instagram/apps/${id}`, { method: "DELETE" }),
    onSuccess: invalidateApps,
  });

  const connectionLinks = useQuery({
    queryKey: ["instagram", "connection-links"],
    queryFn: () => apiRequest<ConnectionLink[]>("/api/instagram/connection-links"),
    enabled: accounts.data?.can_manage === true,
    retry: false,
  });
  const invalidateLinks = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["instagram", "connection-links"] });
  }, [queryClient]);
  const [linkApp, setLinkApp] = useState<string>("platform");
  const [linkLabel, setLinkLabel] = useState("");
  const [copiedLinkId, setCopiedLinkId] = useState<string | null>(null);
  const createLink = useMutation({
    mutationFn: () =>
      apiRequest<ConnectionLink>("/api/instagram/connection-links", {
        method: "POST",
        body: {
          use_platform: linkApp === "platform",
          app_id: linkApp !== "platform" ? linkApp : null,
          label: linkLabel.trim() || null,
        },
      }),
    onSuccess: () => {
      setLinkLabel("");
      invalidateLinks();
    },
  });
  const deleteLink = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/instagram/connection-links/${id}`, { method: "DELETE" }),
    onSuccess: invalidateLinks,
  });

  if (accounts.isLoading) return <LoadingState label="Carregando aplicativos Meta" />;
  if (accounts.error || !accounts.data) {
    return <ErrorState message="Não foi possível carregar as configurações do workspace." />;
  }
  if (!accounts.data.can_manage) {
    return (
      <section className="mx-auto max-w-3xl rounded-xl border border-line bg-surface p-4">
        <h2 className="text-2xl font-semibold text-fg">Aplicativos Meta</h2>
        <p className="mt-3 text-sm leading-6 text-muted">
          Somente o OWNER do workspace pode cadastrar e gerenciar aplicativos Meta.
        </p>
      </section>
    );
  }
  if (metaApps.isLoading) {
    return <LoadingState label="Carregando aplicativos Meta" />;
  }
  if (metaApps.error || !metaApps.data) {
    const message =
      metaApps.error instanceof ApiError
        ? metaApps.error.message
        : "Não foi possível carregar os aplicativos Meta.";
    return <ErrorState message={message} />;
  }

  const mutationError = [
    createMetaApp.error,
    selectMetaApp.error,
    updateMetaApp.error,
    removeMetaApp.error,
  ].find(Boolean);
  const mutationMessage =
    mutationError instanceof ApiError
      ? mutationError.message
      : mutationError
        ? "Não foi possível atualizar as configurações."
        : null;

  const regularApps = metaApps.data.apps.filter(
    (a) => a.credential_kind !== "instagram_unified_login",
  );
  const unifiedApps = metaApps.data.apps.filter(
    (a) => a.credential_kind === "instagram_unified_login",
  );

  const sharedSectionProps = {
    callbackUrl: metaApps.data.callback_url,
    onSelect: (id: string) => selectMetaApp.mutate(id),
    onRemove: (id: string) => removeMetaApp.mutate(id),
    onUpdate: (id: string, name: string, secret: string) =>
      updateMetaApp.mutate({ id, name, secret }),
    onCreate: (payload: Parameters<typeof createMetaApp.mutate>[0]) =>
      createMetaApp.mutate(payload),
    isSelectPending: selectMetaApp.isPending,
    isRemovePending: removeMetaApp.isPending,
    isUpdatePending: updateMetaApp.isPending,
    isCreatePending: createMetaApp.isPending,
    mutationMessage,
  };

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <header>
        <h2 className="mt-2 text-2xl font-semibold tracking-[-0.045em] text-fg sm:text-3xl">
          Apps Meta
        </h2>
      </header>

      {metaApps.data?.platform && !metaApps.data.platform.available && (
        <div className="rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning" role="status">
          App da plataforma não configurado: defina IG_APP_ID e IG_APP_SECRET no servidor. Até lá, cada workspace usa o próprio app.
        </div>
      )}
      {metaApps.data?.platform?.available && metaApps.data.platform.app_id && (
        <div className="rounded-xl border border-success/30 bg-success-soft px-4 py-3 text-sm text-success" role="status">
          {`App da plataforma ativo (App ID ${metaApps.data.platform.app_id}): todos conectam por ele ou pelo próprio app, exceto quem você bloquear em Usuários.`}
        </div>
      )}
      {metaApps.data?.platform?.available && !metaApps.data.platform.blocked && (
        <button
          className={`flex w-full items-center gap-3 rounded-xl border p-4 text-left transition ${
            platformPreferred ? "border-brand bg-brand-soft" : "border-line bg-surface-inset hover:bg-surface-raised"
          }`}
          onClick={togglePlatformPreferred}
          type="button"
        >
          <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-brand/40 bg-brand/15 text-sm font-semibold text-accent">FP</span>
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-fg">Usar apenas o app da plataforma</span>
              {platformPreferred && (
                <span className="rounded-full bg-brand/15 px-2 py-0.5 text-[10px] font-medium uppercase tracking-[0.08em] text-accent">Selecionado</span>
              )}
            </span>
            <span className="mt-1 block text-sm text-muted">
              {platformPreferred
                ? "Ativado — ao conectar uma conta você vai direto ao Instagram pelo app do FlashPost, sem picker. Clique para desativar."
                : "Ativar para ir direto ao Instagram ao conectar uma conta, sem escolher o app a cada vez."}
            </span>
          </span>
          <span className={`relative ml-2 h-5 w-9 shrink-0 rounded-full border transition-colors ${
            platformPreferred ? "border-brand bg-brand" : "border-line bg-surface"
          }`}>
            <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-transform ${
              platformPreferred ? "left-4" : "left-0.5"
            }`} />
          </span>
        </button>
      )}

      <AppSection kind="instagram_business_login" apps={regularApps} {...sharedSectionProps} />

      <AppSection kind="instagram_unified_login" apps={unifiedApps} {...sharedSectionProps} />

      <section className="space-y-4 rounded-xl border border-line bg-surface p-4 sm:p-5">
        <div>
          <h3 className="font-medium text-fg">Links de conexão</h3>
          <p className="mt-2 text-sm leading-6 text-muted">
            Gere um link público para conectar uma conta Instagram ao seu workspace sem login no FlashPost.
            Envie o link para alguém — ao abrir, vai direto para a tela de permissão do Instagram.
          </p>
        </div>

        {connectionLinks.isLoading && <LoadingState label="Carregando links" />}
        {!connectionLinks.isLoading && connectionLinks.data && (
          <div className="space-y-2">
            {connectionLinks.data.length === 0 && (
              <p className="rounded-lg border border-dashed border-line px-4 py-3 text-sm text-muted">
                Nenhum link gerado ainda.
              </p>
            )}
            {connectionLinks.data.map((link) => (
              <div key={link.id} className="flex flex-col gap-2 rounded-lg border border-line bg-surface-inset p-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {link.label && <span className="font-medium text-sm text-fg">{link.label}</span>}
                    <span className="rounded-full bg-surface px-2 py-0.5 text-xs text-muted border border-line">
                      {link.app_name ?? "App removido"}
                    </span>
                    {link.used_count > 0 && (
                      <span className="rounded-full bg-success/10 px-2 py-0.5 text-xs text-success">
                        {link.used_count === 1 ? "1 uso" : `${link.used_count} usos`}
                      </span>
                    )}
                  </div>
                  <p className="mt-1 font-mono text-xs text-muted truncate">{link.url}</p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <button
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-line px-3 text-sm text-fg-2 hover:bg-surface-raised transition"
                    type="button"
                    onClick={async () => {
                      await navigator.clipboard.writeText(link.url);
                      setCopiedLinkId(link.id);
                      setTimeout(() => setCopiedLinkId(null), 1500);
                    }}
                  >
                    {copiedLinkId === link.id ? <Check size={13} className="text-success" /> : <Copy size={13} />}
                    {copiedLinkId === link.id ? "Copiado" : "Copiar"}
                  </button>
                  <button
                    className="grid size-9 place-items-center rounded-lg border border-danger/30 text-danger hover:bg-danger-soft disabled:opacity-60"
                    type="button"
                    aria-label="Remover link"
                    disabled={deleteLink.isPending}
                    onClick={async () => {
                      if (await confirmAction("Remover este link de conexão? Quem tiver o link não conseguirá mais usá-lo.")) {
                        deleteLink.mutate(link.id);
                      }
                    }}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        <form
          className="flex flex-col gap-3 border-t border-line-soft pt-4 sm:flex-row sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            createLink.mutate();
          }}
        >
          <label className="grid gap-1.5 text-sm text-fg-2 flex-1">
            App para o link
            <select
              className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
              value={linkApp}
              onChange={(e) => setLinkApp(e.target.value)}
            >
              {metaApps.data?.platform?.available && !metaApps.data.platform.blocked && (
                <option value="platform">App da plataforma (FlashPost)</option>
              )}
              {metaApps.data?.apps.map((app) => (
                <option key={app.id} value={app.id}>{app.display_name}</option>
              ))}
            </select>
          </label>
          <label className="grid gap-1.5 text-sm text-fg-2 flex-1">
            Rótulo (opcional)
            <input
              className="min-h-10 rounded-lg border border-line bg-surface-inset px-3 text-fg outline-none focus:border-brand"
              maxLength={120}
              placeholder="Ex.: Link para clientes"
              value={linkLabel}
              onChange={(e) => setLinkLabel(e.target.value)}
            />
          </label>
          <button
            className="inline-flex min-h-10 shrink-0 items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            type="submit"
            disabled={createLink.isPending}
          >
            <Link size={15} />
            {createLink.isPending ? "Gerando..." : "Gerar link"}
          </button>
        </form>
        {createLink.error && (
          <ErrorState message={createLink.error instanceof ApiError ? createLink.error.message : "Erro ao gerar link."} />
        )}
      </section>
    </div>
  );
}
