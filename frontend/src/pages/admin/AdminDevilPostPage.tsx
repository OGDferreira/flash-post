import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle, Copy, Eye, EyeOff, Link2, Plug, RefreshCw, XCircle } from "lucide-react";

import { ErrorState, LoadingState } from "@/components/PageState";
import { apiRequest } from "@/services/api";

type DevilPostConfig = {
  enabled: boolean;
  api_url: string | null;
  api_key_configured: boolean;
  webhook_secret_configured: boolean;
  flashpost_api_key: string | null;
  flashpost_meta_app_id: string;
  flashpost_allowed_origins: string;
};

type TestResult = {
  ok: boolean;
  detail: string;
};

function PasswordField({
  label,
  value,
  onChange,
  placeholder,
  badge,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  badge?: React.ReactNode;
}) {
  const [show, setShow] = useState(false);
  return (
    <div className="space-y-1">
      <label className="block text-xs font-medium text-muted uppercase tracking-wide">
        {label} {badge}
      </label>
      <div className="flex items-center gap-2">
        <input
          type={show ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="flex-1 rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-brand"
        />
        <button
          type="button"
          onClick={() => setShow((s) => !s)}
          className="flex items-center rounded-lg border border-line-soft px-2.5 py-2 text-muted hover:text-fg hover:bg-surface-inset"
        >
          {show ? <EyeOff size={15} /> : <Eye size={15} />}
        </button>
      </div>
    </div>
  );
}

function CopyField({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <div className="space-y-1">
      <label className="block text-xs font-medium text-muted uppercase tracking-wide">
        {label}
      </label>
      <div className="flex items-center gap-2">
        <input
          readOnly
          value={value}
          className="flex-1 rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg font-mono focus:outline-none"
        />
        <button
          onClick={copy}
          className="flex items-center gap-1.5 rounded-lg border border-line-soft px-3 py-2 text-xs text-muted hover:text-fg hover:bg-surface-inset"
        >
          <Copy size={13} />
          {copied ? "Copiado!" : "Copiar"}
        </button>
      </div>
    </div>
  );
}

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
        body: {
          enabled: form.enabled,
          api_url: form.api_url || null,
          api_key: form.api_key || null,
          webhook_secret: form.webhook_secret || null,
        },
      }),
    onSuccess: (data) => {
      qc.setQueryData(["admin", "devilpost"], data);
    },
  });

  const test = useMutation({
    mutationFn: () =>
      apiRequest<TestResult>("/api/admin/devilpost/test", { method: "POST" }),
  });

  const generateKey = useMutation({
    mutationFn: () =>
      apiRequest<DevilPostConfig>("/api/admin/devilpost/generate-key", { method: "POST" }),
    onSuccess: (data) => {
      qc.setQueryData(["admin", "devilpost"], data);
    },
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

        <PasswordField
          label="API Key"
          value={form.api_key}
          onChange={(v) => setForm((f) => ({ ...f, api_key: v }))}
          placeholder={data.api_key_configured ? "Deixe em branco para manter a atual" : "Cole a API Key da DevilPost"}
          badge={data.api_key_configured && <span className="text-green-500 normal-case">(já configurada)</span>}
        />

        <PasswordField
          label="Webhook Secret"
          value={form.webhook_secret}
          onChange={(v) => setForm((f) => ({ ...f, webhook_secret: v }))}
          placeholder={data.webhook_secret_configured ? "Deixe em branco para manter o atual" : "Cole o Webhook Secret da DevilPost"}
          badge={data.webhook_secret_configured && <span className="text-green-500 normal-case">(já configurado)</span>}
        />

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
          <div className={`rounded-lg border p-3 text-sm ${test.data.ok ? "border-green-500/30 bg-green-500/5 text-green-600" : "border-red-500/30 bg-red-500/5 text-red-500"}`}>
            <div className="flex items-center gap-1.5 font-medium">
              {test.data.ok ? <CheckCircle size={14} /> : <XCircle size={14} />}
              {test.data.ok ? "Conexão OK" : "Falha na conexão"}
            </div>
            {test.data.detail && (
              <pre className="mt-2 whitespace-pre-wrap break-all font-mono text-xs opacity-80">{test.data.detail}</pre>
            )}
          </div>
        )}
      </section>

      {/* Partner credentials */}
      <section className="space-y-4 rounded-xl border border-line-soft bg-surface p-5">
        <div>
          <h3 className="text-base font-semibold text-fg">Credenciais para o Parceiro</h3>
          <p className="text-xs text-muted mt-0.5">
            Passe esses valores para o time da DevilPost configurar no lado deles.
          </p>
        </div>

        <div className="space-y-1">
          <label className="block text-xs font-medium text-muted uppercase tracking-wide">
            FLASHPOST_API_KEY
          </label>
          {data.flashpost_api_key ? (
            <div className="flex items-center gap-2">
              <input
                readOnly
                value={data.flashpost_api_key}
                className="flex-1 rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg font-mono focus:outline-none"
              />
              <button
                onClick={() => {
                  navigator.clipboard.writeText(data.flashpost_api_key!);
                }}
                className="flex items-center gap-1.5 rounded-lg border border-line-soft px-3 py-2 text-xs text-muted hover:text-fg hover:bg-surface-inset"
              >
                <Copy size={13} />
                Copiar
              </button>
            </div>
          ) : (
            <p className="text-sm text-muted italic">Nenhuma chave gerada ainda.</p>
          )}
          <div className="pt-1">
            <button
              onClick={() => generateKey.mutate()}
              disabled={generateKey.isPending}
              className="flex items-center gap-2 rounded-lg border border-line-soft bg-surface px-3 py-1.5 text-xs font-medium text-fg hover:bg-surface-inset disabled:opacity-50"
            >
              <RefreshCw size={13} className={generateKey.isPending ? "animate-spin" : ""} />
              {generateKey.isPending ? "Gerando…" : "Gerar nova chave"}
            </button>
          </div>
          {generateKey.isSuccess && (
            <p className="text-xs text-green-600">Nova chave gerada. Envie ao parceiro.</p>
          )}
        </div>

        <div className="space-y-1">
          <label className="block text-xs font-medium text-muted uppercase tracking-wide">
            FLASHPOST_WEBHOOK_SECRET
          </label>
          <p className="text-sm text-muted">
            Use o mesmo valor do campo <strong className="text-fg">Webhook Secret</strong> acima.
          </p>
        </div>

        <CopyField label="FLASHPOST_META_APP_ID" value={data.flashpost_meta_app_id} />
        <CopyField label="FLASHPOST_ALLOWED_ORIGINS" value={data.flashpost_allowed_origins} />
      </section>

      {/* Instructions */}
      <section className="space-y-2 rounded-xl border border-line-soft bg-surface-inset p-5">
        <h3 className="text-sm font-semibold text-fg">Como configurar</h3>
        <ol className="list-decimal list-inside space-y-1.5 text-sm text-muted">
          <li>Peça ao time da DevilPost a <strong className="text-fg">API Key</strong> e o <strong className="text-fg">Webhook Secret</strong>.</li>
          <li>Preencha os campos acima e salve.</li>
          <li>Clique em "Testar conexão" para confirmar que a integração está funcionando.</li>
          <li>Ative a integração marcando o checkbox e salvando novamente.</li>
          <li>Em "Credenciais para o Parceiro", gere a <strong className="text-fg">FLASHPOST_API_KEY</strong> e passe ao time da DevilPost junto com os outros valores.</li>
        </ol>
        <p className="mt-3 text-xs text-muted">
          Quando ativa, o botão "Conectar conta" usará o app Meta da DevilPost. Os usuários não verão nenhuma diferença.
        </p>
      </section>
    </div>
  );
}
