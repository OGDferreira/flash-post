import { useQuery } from "@tanstack/react-query";
import { BarChart2, TrendingUp } from "lucide-react";

import { EmptyState, ErrorState, LoadingState } from "@/components/PageState";
import { fetchXApiUsage, fetchXAccounts, xAccountsQueryKey, xApiUsageQueryKey } from "@/features/x/api";

function StatCard({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="dashboard-card rounded-xl">
      <p className="text-[10px] uppercase tracking-wide text-muted font-semibold">{label}</p>
      <p className="text-2xl font-bold text-fg mt-1">{value}</p>
      {sub && <p className="text-xs text-muted mt-0.5">{sub}</p>}
    </div>
  );
}

export function XMetricsPage() {
  const accounts = useQuery({ queryKey: xAccountsQueryKey, queryFn: fetchXAccounts });
  const usage = useQuery({ queryKey: xApiUsageQueryKey, queryFn: fetchXApiUsage });

  if (accounts.isLoading || usage.isLoading) return <LoadingState fullscreen label="Carregando métricas X" />;
  if (accounts.error || usage.error) return <ErrorState message="Não foi possível carregar as métricas." onRetry={() => { void accounts.refetch(); void usage.refetch(); }} />;

  const list = accounts.data?.accounts ?? [];
  const connected = list.filter((a) => a.status === "connected").length;
  const totalPubs = list.reduce((sum, a) => sum + a.publication_count, 0);
  const usageData = usage.data?.usage ?? [];

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-6">
      <div className="flex items-center gap-3">
        <div className="size-9 rounded-xl bg-surface-raised flex items-center justify-center">
          <BarChart2 size={18} className="text-fg" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-fg">Métricas X</h1>
          <p className="text-xs text-muted">Uso da API e performance das contas</p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <StatCard label="Contas conectadas" value={connected} sub={`de ${list.length} total`} />
        <StatCard label="Total publicado" value={totalPubs.toLocaleString("pt-BR")} sub="todos os tempos" />
        <StatCard label="Status da API" value={usage.data?.publishing_enabled ? "Ativa" : "Inativa"} sub="X publishing" />
      </div>

      {list.length > 0 && (
        <div>
          <h2 className="text-xs uppercase tracking-wide text-muted font-semibold mb-3">Por conta</h2>
          <div className="space-y-2">
            {list
              .sort((a, b) => b.publication_count - a.publication_count)
              .map((acc) => (
                <div key={acc.id} className="dashboard-card rounded-xl">
                  {acc.profile_image_url ? (
                    <img src={acc.profile_image_url} alt="" className="size-8 rounded-full object-cover shrink-0" />
                  ) : (
                    <div className="size-8 rounded-full bg-zinc-700 shrink-0 flex items-center justify-center">
                      <TrendingUp size={12} className="text-fg-2" />
                    </div>
                  )}
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-fg truncate">@{acc.username}</p>
                    <p className="text-xs text-muted">{acc.publication_count} publicações</p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="text-xs text-muted capitalize">{acc.status}</p>
                  </div>
                </div>
              ))}
          </div>
        </div>
      )}

      {usageData.length > 0 && (
        <div>
          <h2 className="text-xs uppercase tracking-wide text-muted font-semibold mb-3">Uso da API X</h2>
          <div className="rounded-xl border border-line bg-surface/60 overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-line">
                  <th className="px-4 py-2.5 text-left font-semibold text-muted">Endpoint</th>
                  <th className="px-4 py-2.5 text-right font-semibold text-muted">Hoje</th>
                  <th className="px-4 py-2.5 text-right font-semibold text-muted">Mês</th>
                </tr>
              </thead>
              <tbody>
                {usageData.map((u, i) => (
                  <tr key={i} className="border-b border-line/50 last:border-0">
                    <td className="px-4 py-2.5 text-fg-2 font-mono">{u.endpoint}</td>
                    <td className="px-4 py-2.5 text-right text-fg">{u.calls_today}</td>
                    <td className="px-4 py-2.5 text-right text-fg">{u.calls_month}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {list.length === 0 && usageData.length === 0 && (
        <EmptyState
          icon={<BarChart2 size={32} className="text-muted" />}
          message="Sem dados ainda Conecte contas X e publique para ver as métricas aqui."
        />
      )}
    </div>
  );
}
