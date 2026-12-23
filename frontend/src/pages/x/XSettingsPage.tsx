import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  CreditCard,
  ExternalLink,
  Loader2,
  ShieldCheck,
  SlidersHorizontal,
  XCircle,
} from "lucide-react";

import { ErrorState, LoadingState } from "@/components/PageState";
import { apiRequest } from "@/services/api";
import { fetchXApiUsage, xApiUsageQueryKey } from "@/features/x/api";

function LinkCard({
  icon,
  title,
  description,
  href,
  linkLabel,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  href: string;
  linkLabel: string;
}) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 backdrop-blur-sm">
      <div className="flex items-start gap-3">
        <div className="mt-0.5 size-8 rounded-lg bg-zinc-800 flex items-center justify-center shrink-0">
          {icon}
        </div>
        <div className="flex-1 min-w-0">
          <p className="font-semibold text-sm text-white">{title}</p>
          <p className="text-xs text-zinc-400 mt-0.5">{description}</p>
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-xs text-zinc-200 underline underline-offset-2 hover:text-white mt-2 transition-colors"
          >
            {linkLabel} <ExternalLink size={10} />
          </a>
        </div>
      </div>
    </div>
  );
}

function Step({
  number,
  title,
  children,
}: {
  number: number;
  title: string;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(number === 1);
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 overflow-hidden backdrop-blur-sm">
      <button
        className="w-full flex items-center gap-3 px-4 py-3.5 text-left hover:bg-zinc-800/40 transition-colors"
        onClick={() => setOpen((v) => !v)}
        type="button"
      >
        <span className="size-6 rounded-full bg-zinc-700 flex items-center justify-center text-xs font-bold text-white shrink-0">
          {number}
        </span>
        <span className="font-semibold text-sm text-white flex-1">{title}</span>
        {open ? <ChevronDown size={14} className="text-zinc-400" /> : <ChevronRight size={14} className="text-zinc-400" />}
      </button>
      {open && (
        <div className="px-4 pb-4 pt-0 text-sm text-zinc-300 space-y-2 leading-relaxed border-t border-zinc-800/50">
          {children}
        </div>
      )}
    </div>
  );
}

function ConfigStatusSection() {
  const status = useQuery({ queryKey: xApiUsageQueryKey, queryFn: fetchXApiUsage });
  const test = useMutation({
    mutationFn: () => apiRequest<{ ok: boolean; message: string }>("/api/x/admin/test-connection", { method: "POST" }),
  });

  if (status.isLoading) return <LoadingState label="Verificando configuração" />;
  if (status.error) return <ErrorState message="Não foi possível verificar a configuração." onRetry={() => void status.refetch()} />;

  const enabled = status.data?.publishing_enabled ?? false;

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 backdrop-blur-sm space-y-4">
      <div className="flex items-center gap-3">
        <div className={`size-2.5 rounded-full ${enabled ? "bg-green-400" : "bg-red-400"}`} />
        <span className="text-sm font-semibold text-white">
          {enabled ? "X configurado e ativo" : "X não configurado"}
        </span>
      </div>
      {!enabled && (
        <p className="text-xs text-zinc-400">
          As variáveis <code className="bg-zinc-800 px-1 rounded text-zinc-200">X_CLIENT_ID</code>,{" "}
          <code className="bg-zinc-800 px-1 rounded text-zinc-200">X_CLIENT_SECRET</code> e{" "}
          <code className="bg-zinc-800 px-1 rounded text-zinc-200">X_PUBLISHING_ENABLED=true</code>{" "}
          precisam estar no <code className="bg-zinc-800 px-1 rounded text-zinc-200">flashpost.env</code> da VPS.
        </p>
      )}
      <button
        className="flex items-center gap-2 text-xs rounded-lg border border-zinc-700 px-3 py-2 text-zinc-200 hover:bg-zinc-800 transition-colors disabled:opacity-50"
        disabled={test.isPending}
        onClick={() => test.mutate()}
        type="button"
      >
        {test.isPending ? <Loader2 size={12} className="animate-spin" /> : <ShieldCheck size={12} />}
        Testar conexão com a API X
      </button>
      {test.isSuccess && (
        <div className={`flex items-center gap-2 text-xs ${test.data.ok ? "text-green-400" : "text-red-400"}`}>
          {test.data.ok ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
          {test.data.message}
        </div>
      )}
    </div>
  );
}

export function XSettingsPage() {
  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-8">
      <div className="flex items-center gap-3">
        <div className="size-9 rounded-xl bg-zinc-800 flex items-center justify-center">
          <SlidersHorizontal size={18} className="text-white" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">Configurações do X</h1>
          <p className="text-xs text-zinc-400">Central de configuração do Developer App</p>
        </div>
      </div>

      {/* Config status */}
      <section>
        <h2 className="text-xs uppercase tracking-wide text-zinc-500 font-semibold mb-3">Status</h2>
        <ConfigStatusSection />
      </section>

      {/* Official links — from spec */}
      <section id="dev-guide">
        <h2 className="text-xs uppercase tracking-wide text-zinc-500 font-semibold mb-3">Links oficiais que você precisará</h2>
        <div className="space-y-3">
          <LinkCard
            icon={<Code2 size={14} className="text-zinc-300" />}
            title="X Developer Console"
            description="Criar seu aplicativo e obter credenciais."
            href="https://developer.x.com/en/portal/dashboard"
            linkLabel="Abrir console"
          />
          <LinkCard
            icon={<ShieldCheck size={14} className="text-zinc-300" />}
            title="OAuth 2.0"
            description="Configurar autorização das contas."
            href="https://developer.x.com/en/docs/authentication/oauth-2-0/authorization-code"
            linkLabel="Documentação de OAuth 2.0 e PKCE"
          />
          <LinkCard
            icon={<CreditCard size={14} className="text-zinc-300" />}
            title="Preços da API"
            description="Consultar custos por endpoint."
            href="https://developer.x.com/en/products/twitter-api"
            linkLabel="Tabela oficial de preços"
          />
          <LinkCard
            icon={<BookOpen size={14} className="text-zinc-300" />}
            title="Developer Portal"
            description="Configuração de projetos e aplicativos."
            href="https://developer.x.com/en/portal/projects-and-apps"
            linkLabel="Documentação oficial"
          />
        </div>
      </section>

      {/* Step-by-step guide */}
      <section>
        <h2 className="text-xs uppercase tracking-wide text-zinc-500 font-semibold mb-3">Guia passo a passo</h2>
        <div className="space-y-2">
          <Step number={1} title="Crie um Developer Account no X">
            <p className="mt-2">
              Acesse{" "}
              <a href="https://developer.x.com" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 text-zinc-200 hover:text-white">
                developer.x.com
              </a>{" "}
              e faça login com sua conta X. Clique em <strong>"Apply for access"</strong> e siga os passos para criar uma conta de desenvolvedor.
            </p>
          </Step>
          <Step number={2} title="Crie um Project e um App">
            <p className="mt-2">
              No{" "}
              <a href="https://developer.x.com/en/portal/dashboard" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 text-zinc-200 hover:text-white">
                Developer Portal
              </a>
              , crie um novo <strong>Project</strong> e dentro dele um <strong>App</strong>. Escolha o nome "FlashPost" ou similar.
            </p>
          </Step>
          <Step number={3} title="Configure OAuth 2.0 com PKCE">
            <div className="mt-2 space-y-2">
              <p>Nas configurações do App, em <strong>"User authentication settings"</strong>:</p>
              <ul className="list-disc pl-5 space-y-1 text-zinc-300">
                <li>OAuth 2.0: <strong>ON</strong></li>
                <li>Type of App: <strong>Web App, Automated App or Bot</strong></li>
                <li>Callback URI / Redirect URL: <code className="bg-zinc-800 px-1.5 py-0.5 rounded text-green-300">https://flashpost.tech/api/x/callback</code></li>
                <li>Website URL: <code className="bg-zinc-800 px-1.5 py-0.5 rounded text-zinc-200">https://flashpost.tech</code></li>
              </ul>
              <p>Escopos necessários: <code className="bg-zinc-800 px-1.5 py-0.5 rounded text-zinc-200">tweet.read tweet.write users.read offline.access</code></p>
            </div>
          </Step>
          <Step number={4} title="Obtenha Client ID e Client Secret">
            <div className="mt-2 space-y-2">
              <p>Após salvar, o X vai exibir o <strong>Client ID</strong> e o <strong>Client Secret</strong> (OAuth 2.0).</p>
              <p className="text-yellow-400">⚠️ Salve o Client Secret agora — ele não será exibido novamente.</p>
            </div>
          </Step>
          <Step number={5} title="Configure as variáveis de ambiente na VPS">
            <div className="mt-2 space-y-2">
              <p>Adicione ao arquivo <code className="bg-zinc-800 px-1.5 py-0.5 rounded text-zinc-200">flashpost.env</code> na VPS:</p>
              <pre className="rounded-lg bg-black/60 border border-zinc-700 p-3 text-xs text-green-300 overflow-x-auto leading-relaxed">
{`X_CLIENT_ID=seu_client_id_aqui
X_CLIENT_SECRET=seu_client_secret_aqui
X_CALLBACK_URL=https://flashpost.tech/api/x/callback
X_PUBLISHING_ENABLED=true`}
              </pre>
              <p>Reinicie o container para aplicar as variáveis.</p>
            </div>
          </Step>
          <Step number={6} title="Conecte sua primeira conta X">
            <p className="mt-2">
              Vá para{" "}
              <a href="/x/contas" className="underline underline-offset-2 text-zinc-200 hover:text-white">
                Contas X
              </a>{" "}
              e clique em <strong>"Conectar conta"</strong>. O FlashPost vai redirecionar para a tela de autorização do X.
            </p>
          </Step>
        </div>
      </section>

      {/* Limits note */}
      <section>
        <div className="rounded-xl border border-yellow-900/40 bg-yellow-950/20 p-4">
          <p className="text-xs font-semibold text-yellow-300 mb-1">Limites do plano Free do X</p>
          <ul className="text-xs text-zinc-400 space-y-1 list-disc pl-4">
            <li>17 tweets por usuário por 24 horas (escrita)</li>
            <li>Sem acesso a Analytics via API (apenas Twitter.com)</li>
            <li>Rate limits: 300 write requests / 15 min por app</li>
            <li>Media: imagens até 5MB, vídeos até 512MB</li>
          </ul>
        </div>
      </section>
    </div>
  );
}
