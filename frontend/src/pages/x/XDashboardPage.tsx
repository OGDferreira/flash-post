import { useQuery } from "@tanstack/react-query";
import { CalendarDays, Infinity as InfinityIcon, Twitter, ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";

import { LoadingState } from "@/components/PageState";
import { fetchXAccounts, fetchXLoops, xAccountsQueryKey, xLoopsQueryKey } from "@/features/x/api";

function QuickCard({
  icon,
  title,
  value,
  sub,
  to,
}: {
  icon: React.ReactNode;
  title: string;
  value: string | number;
  sub: string;
  to: string;
}) {
  return (
    <Link to={to} className="dashboard-card rounded-xl p-4 hover:opacity-90 transition-opacity group block">
      <div className="flex items-start justify-between">
        <div className="size-8 rounded-lg bg-surface-raised flex items-center justify-center">
          {icon}
        </div>
        <ArrowRight size={14} className="text-muted group-hover:text-fg-2 transition-colors" />
      </div>
      <p className="mt-3 text-2xl font-bold text-fg">{value}</p>
      <p className="text-sm font-medium text-fg-2 mt-0.5">{title}</p>
      <p className="text-xs text-muted mt-0.5">{sub}</p>
    </Link>
  );
}

export function XDashboardPage() {
  const accounts = useQuery({ queryKey: xAccountsQueryKey, queryFn: fetchXAccounts });
  const loops = useQuery({ queryKey: xLoopsQueryKey, queryFn: fetchXLoops });

  if (accounts.isLoading || loops.isLoading)
    return <LoadingState fullscreen label="Carregando painel X" />;

  const accs = accounts.data?.accounts ?? [];
  const connected = accs.filter((a) => a.status === "connected").length;
  const activeLoops = (loops.data?.loops ?? []).filter((l) => l.status === "active").length;
  const totalPubs = accs.reduce((s, a) => s + a.publication_count, 0);

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-8">
      {/* Header */}
      <div className="flex items-center gap-4">
        <div className="size-12 rounded-2xl bg-surface-raised flex items-center justify-center">
          <Twitter size={22} className="text-brand" />
        </div>
        <div>
          <h1 className="text-xl font-bold text-fg">Flash X</h1>
          <p className="text-sm text-muted">Automação e publicação no X (Twitter)</p>
        </div>
      </div>

      {/* Quick stats */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <QuickCard
          icon={<Twitter size={14} className="text-brand" />}
          title="Contas X"
          value={connected}
          sub={`de ${accs.length} conectada${connected !== 1 ? "s" : ""}`}
          to="/x/contas"
        />
        <QuickCard
          icon={<InfinityIcon size={14} className="text-brand" />}
          title="Loops ativos"
          value={activeLoops}
          sub="publicação recorrente"
          to="/x/loops"
        />
        <QuickCard
          icon={<CalendarDays size={14} className="text-brand" />}
          title="Total publicado"
          value={totalPubs.toLocaleString("pt-BR")}
          sub="tweets publicados"
          to="/x/publicacoes"
        />
      </div>

      {/* Quick actions */}
      <div>
        <h2 className="text-xs uppercase tracking-wide text-muted font-semibold mb-3">Ações rápidas</h2>
        <div className="space-y-2">
          {[
            { label: "Conectar uma conta X", to: "/x/contas", desc: "Autorizar conta via OAuth 2.0 PKCE" },
            { label: "Criar loop de publicação", to: "/x/loops", desc: "Tweets automáticos em intervalo programado" },
            { label: "Agendar tweet", to: "/x/agendamentos", desc: "Tweet único ou fio agendado para uma data" },
            { label: "Configurar Developer App", to: "/x/configuracoes", desc: "Client ID, Client Secret e guia passo a passo" },
          ].map(({ label, to, desc }) => (
            <Link
              key={to}
              to={to}
              className="dashboard-card flex items-center gap-3 rounded-xl p-3.5 hover:opacity-90 transition-opacity group"
            >
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-fg">{label}</p>
                <p className="text-xs text-muted mt-0.5">{desc}</p>
              </div>
              <ArrowRight size={14} className="text-muted group-hover:text-fg-2 transition-colors shrink-0" />
            </Link>
          ))}
        </div>
      </div>

      {connected === 0 && (
        <div className="dashboard-card rounded-xl p-4 text-center">
          <p className="text-sm text-fg font-medium mb-1">Nenhuma conta X conectada</p>
          <p className="text-xs text-muted">
            Configure o Developer App em{" "}
            <Link to="/x/configuracoes" className="underline underline-offset-2 hover:text-fg-2">
              Configurações
            </Link>{" "}
            para começar.
          </p>
        </div>
      )}
    </div>
  );
}
