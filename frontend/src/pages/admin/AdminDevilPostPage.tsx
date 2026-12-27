import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle, Link2, Plug, XCircle } from "lucide-react";

import { ErrorState, LoadingState } from "@/components/PageState";
import { apiRequest } from "@/services/api";

type DevilPostConfig = {
  enabled: boolean;
  api_url: string | null;
  api_key_configured: boolean;
  webhook_secret_configured: boolean;
};

type TestResult = {
  ok: boolean;
  detail: string;
};

export function AdminDevilPostPage() {
  const qc = useQueryClient();
  const config = useQuery({
    queryKey: ["admin", "devilpost"],
    queryFn: () => apiRequest<DevilPostConfig>("/api/admin/devilpost"),
  });

  const [form, setForm] = useState({
    enabled: false,
    api_url: "",
    api_key: "",
    webhook_secret: "",
  });
  const [initialized, setInitialized] = useState(false);

  if (config.data && !initialized) {
    setInitialized(true);
    setForm((f) => ({
      ...f,
      enabled: config.data.enabled,
      api_url: config.data.api_url ?? "",
    }));
  }

  const save = useMutation({
    mutationFn: () =>
      apiRequest<DevilPostConfig>("/api/admin/devilpost", {
        method: "PUT",
        json: {
          enabled: form.enabled,
          api_url: form.api_url || null,
          api_key: form.api_key || null,
          webhook_secret: form.webhook_secret || null,
        },
      }),
    onSuccess: (data) => {
      qc.setQueryData(["admin", "devilpost"], data);
      setForm((f) => ({ ...f, api_key: "", webhook_secret: "" }));
    },
  });

  const test = useMutation({
    mutationFn: () =>
      apiRequest<TestResult>("/api/admin/devilpost/test", { method: "POST" }),
  });

  if (config.isLoading) return <LoadingState label="Carregando configuração" />;
  if (config.error) return <ErrorState message="Não foi possível carregar a configuração." />;

  const data = config.data!;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="mt-2 text-2xl font-semibold tracking-[-0.045em] text-fg sm:text-3xl">
          App Meta DevilPost
        </h2>
        <p className="mt-1 text-sm text-muted">
          Integração com o backend Meta da DevilPost. Usuários não veem esta integração.
        </p>
      </div>

      {/* Status badge */}
      <div className="flex items-center gap-2 rounded-xl border border-line-soft bg-surface p-4">
        {data.enabled ? (
          <CheckCircle size={18} className="text-green-500 shrink-0" />
        ) : (
          <XCircle size={18} className="text-muted shrink-0" />
        )}
        <div>
          <p className="text-sm font-medium text-fg">
            {data.enabled ? "Integração ativa" : "Integração inativa"}
          </p>
          <p className="text-xs text-muted">
            API URL: {data.api_url ?? "não configurada"} ·{" "}
            API Key: {data.api_key_configured ? "configurada" : "ausente"} ·{" "}
            Webhook Secret: {data.webhook_secret_configured ? "configurado" : "ausente"}
          </p>
        </div>
      </div>

      {/* Form */}
      <section className="space-y-4 rounded-xl border border-line-soft bg-surface p-5">
        <h3 className="text-base font-semibold text-fg">Configuração</h3>

        <label className="flex items-center gap-3 cursor-pointer">
          <input
            type="checkbox"
            checked={form.enabled}
            onChange={(e) => setForm((f) => ({ ...f, enabled: e.target.checked }))}
            className="h-4 w-4 rounded border-line-soft accent-brand"
          />
          <span className="text-sm text-fg">Ativar integração DevilPost</span>
        </label>

        <div className="space-y-1">
          <label className="block text-xs font-medium text-muted uppercase tracking-wide">
            API URL
          </label>
          <input
            type="url"
            value={form.api_url}
            onChange={(e) => setForm((f) => ({ ...f, api_url: e.target.value }))}
            placeholder="https://devilpost.com.br"
            className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand"
          />
        </div>

        <div className="space-y-1">
          <label className="block text-xs font-medium text-muted uppercase tracking-wide">
            API Key {data.api_key_configured && <span className="text-green-500 normal-case">(já configurada)</span>}
          </label>
          <input
            type="password"
            value={form.api_key}
            onChange={(e) => setForm((f) => ({ ...f, api_key: e.target.value }))}
            placeholder={data.api_key_configured ? "Deixe em branco para manter a atual" : "Cole a API Key da DevilPost"}
            className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand"
          />
        </div>

        <div className="space-y-1">
          <label className="block text-xs font-medium text-muted uppercase tracking-wide">
            Webhook Secret {data.webhook_secret_configured && <span className="text-green-500 normal-case">(já configurado)</span>}
          </label>
          <input
            type="password"
            value={form.webhook_secret}
            onChange={(e) => setForm((f) => ({ ...f, webhook_secret: e.target.value }))}
            placeholder={data.webhook_secret_configured ? "Deixe em branco para manter o atual" : "Cole o Webhook Secret da DevilPost"}
            className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand"
          />
        </div>

        <div className="flex flex-wrap gap-3 pt-2">
          <button
            onClick={() => save.mutate()}
            disabled={save.isPending}
            className="flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white hover:bg-brand/90 disabled:opacity-50"
          >
            <Plug size={15} />
            {save.isPending ? "Salvando…" : "Salvar configuração"}
          </button>

          <button
            onClick={() => test.mutate()}
            disabled={test.isPending || !data.api_url || !data.api_key_configured}
            className="flex items-center gap-2 rounded-lg border border-line-soft bg-surface px-4 py-2 text-sm font-medium text-fg hover:bg-surface-inset disabled:opacity-50"
          >
            <Link2 size={15} />
            {test.isPending ? "Testando…" : "Testar conexão"}
          </button>
        </div>

        {save.isSuccess && (
          <p className="text-sm text-green-600">Configuração salva.</p>
        )}
        {save.isError && (
          <p className="text-sm text-red-500">Erro ao salvar. Tente novamente.</p>
        )}
        {test.data && (
          <p className={`flex items-center gap-1.5 text-sm ${test.data.ok ? "text-green-600" : "text-red-500"}`}>
            {test.data.ok ? <CheckCircle size={14} /> : <XCircle size={14} />}
            {test.data.detail}
          </p>
        )}
      </section>

      {/* Instructions */}
      <section className="space-y-2 rounded-xl border border-line-soft bg-surface-inset p-5">
        <h3 className="text-sm font-semibold text-fg">Como configurar</h3>
        <ol className="list-decimal list-inside space-y-1.5 text-sm text-muted">
          <li>Peça ao time da DevilPost a <strong className="text-fg">API Key</strong> e o <strong className="text-fg">Webhook Secret</strong>.</li>
          <li>Preencha os campos acima e salve.</li>
          <li>Clique em "Testar conexão" para confirmar que a integração está funcionando.</li>
          <li>Ative a integração marcando o checkbox e salvando novamente.</li>
        </ol>
        <p className="mt-3 text-xs text-muted">
          Quando ativa, o botão "Conectar conta" usará o app Meta da DevilPost. Os usuários não verão nenhuma diferença.
        </p>
      </section>
    </div>
  );
}
