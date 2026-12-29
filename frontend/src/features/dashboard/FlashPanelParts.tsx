import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, UserRoundCheck } from "lucide-react";
import { useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis } from "recharts";
import { Link } from "react-router-dom";

import { isPeriodReady, periodParams, type MetricsPeriod } from "@/features/analytics/period";
import type { InstagramAnalyticsSummary } from "@/features/analytics/types";
import { apiRequest } from "@/services/api";
import { ProfileLink } from "@/components/ProfileLink";

const count = (value: number) => new Intl.NumberFormat("pt-BR").format(value);
const brl = (value: number) => new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(value);

type VerifyResult = { checked: number; still_active: number; deactivated: number; deactivated_usernames: string[] };

/** "Contas Conectadas": current connected/disconnected accounts, one list at a time. */
export function ConnectedAccountsCard({ summary }: { summary: InstagramAnalyticsSummary | undefined }) {
  const [view, setView] = useState<"connected" | "disconnected">("connected");
  const [verifyResult, setVerifyResult] = useState<VerifyResult | null>(null);
  const queryClient = useQueryClient();
  const verify = useMutation({
    mutationFn: () => apiRequest<VerifyResult>("/api/instagram/accounts/verify", { method: "POST" }),
    onSuccess: (data) => {
      setVerifyResult(data);
      void queryClient.invalidateQueries({ queryKey: ["analytics"] });
      void queryClient.invalidateQueries({ queryKey: ["instagram", "accounts"] });
    },
  });
  const accounts = summary?.accounts ?? [];
  const connected = accounts.filter(({ status }) => status === "connected");
  const disconnected = accounts.filter(({ status }) => status !== "connected");
  const shown = view === "connected" ? connected : disconnected;
  return (
    <article className="dashboard-card flex h-full min-h-[280px] flex-col gap-3 rounded-xl p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-fg">
          <UserRoundCheck aria-hidden="true" className="text-accent" size={18} /> Contas Conectadas
        </h2>
        <button
          className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-muted hover:bg-surface-raised hover:text-fg disabled:opacity-50"
          disabled={verify.isPending}
          onClick={() => verify.mutate()}
          title="Verificar quais contas ainda estão ativas"
          type="button"
        >
          <RefreshCw className={verify.isPending ? "animate-spin" : ""} size={13} />
          {verify.isPending ? "Verificando…" : "Verificar"}
        </button>
      </div>
      {verifyResult && (
        <p className={`rounded-lg px-3 py-2 text-xs ${verifyResult.deactivated > 0 ? "bg-warning-soft text-warning" : "bg-success-soft text-success"}`}>
          {verifyResult.deactivated === 0
            ? `Todas as ${verifyResult.still_active} contas estão ativas.`
            : `${verifyResult.deactivated} conta(s) suspensa(s)/bloqueada(s) desconectada(s): ${verifyResult.deactivated_usernames.map((u) => `@${u}`).join(", ")}`}
        </p>
      )}
      <div aria-label="Exibir contas" className="grid grid-cols-2 gap-1 rounded-full bg-well p-1" role="tablist">
        {([
          ["connected", "Conectadas", connected.length],
          ["disconnected", "Desconectadas", disconnected.length],
        ] as const).map(([value, label, total]) => (
          <button
            aria-selected={view === value}
            className={`min-h-8 rounded-full px-3 text-xs font-medium ${view === value ? "bg-brand text-white" : "text-muted"}`}
            key={value}
            onClick={() => setView(value)}
            role="tab"
            type="button"
          >
            {label} ({total})
          </button>
        ))}
      </div>
      {/* The list scrolls inside the card, so the card follows the height of the cards beside it. */}
      <div className="relative min-h-[160px] flex-1">
        <ul className="absolute inset-0 space-y-1.5 overflow-y-auto pr-1">
          {shown.map((account) => (
            <li className="flex items-center gap-2 rounded-lg bg-surface-inset px-3 py-2 text-xs" key={account.account_id}>
              <span className={`size-2 shrink-0 rounded-full ${view === "connected" ? "bg-success" : "bg-danger"}`} />
              <span className="truncate text-fg flex-1">@{account.username}</span>
              <ProfileLink username={account.username} />
            </li>
          ))}
          {shown.length === 0 && (
            <li className="px-1 text-xs text-muted">
              {view === "connected" ? "Nenhuma conta conectada." : "Nenhuma conta desconectada."}
            </li>
          )}
        </ul>
      </div>
      <Link className="text-xs font-medium text-accent hover:underline" to="/feature/accounts">
        Ver e gerenciar contas →
      </Link>
    </article>
  );
}

type Totals = { views: number; sales: number; revenue: number };
type Performance = {
  comparison: { current: Totals; previous: Totals } | null;
  days: { day: string; views: number; revenue: number }[];
};

export function usePerformance(period: MetricsPeriod) {
  const params = new URLSearchParams(periodParams(period));
  return useQuery({
    queryKey: ["analytics", "performance", params.toString()],
    queryFn: () => apiRequest<Performance>(`/api/analytics/performance?${params}`),
    enabled: isPeriodReady(period),
    retry: false,
    staleTime: 60_000,
    placeholderData: (previous) => previous,
  });
}

/** "+12% vs. período anterior" (same length, just before). */
export function ComparisonBadge({ current, previous }: { current: number; previous: number }) {
  if (previous <= 0 && current <= 0) return null;
  const change = previous > 0 ? Math.round(((current - previous) / previous) * 100) : null;
  const up = change === null || change >= 0;
  return (
    <p className={`text-[11px] font-medium ${change === 0 ? "text-muted" : up ? "text-success" : "text-danger"}`}>
      {change === null ? "novo" : `${change > 0 ? "+" : ""}${change}%`}
      <span className="font-normal text-muted"> vs. período anterior</span>
    </p>
  );
}

const shortDay = (day: string) =>
  new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "short", timeZone: "UTC" }).format(new Date(`${day}T00:00:00Z`));

const VIEWS_COLOR = "#8295ff";
const REVENUE_COLOR = "#34d399";

/** Two area series over the same days: views and revenue. */
export function PerformanceChart({ period }: { period: MetricsPeriod }) {
  const query = usePerformance(period);
  const days = query.data?.days ?? [];
  const totalViews = days.reduce((sum, { views }) => sum + views, 0);
  const totalRevenue = days.reduce((sum, { revenue }) => sum + revenue, 0);
  const chartData = days.map((d) => ({ day: shortDay(d.day), views: d.views, revenue: d.revenue }));
  const series = [
    { key: "views" as const, label: "Visualizações", total: count(totalViews), color: VIEWS_COLOR },
    { key: "revenue" as const, label: "Faturamento", total: brl(totalRevenue), color: REVENUE_COLOR },
  ];

  return (
    <article className="dashboard-card flex h-full flex-col rounded-xl p-4">
      <p className="text-xs font-medium uppercase tracking-[0.12em] text-accent">Rendimento</p>
      <h2 className="mt-1 text-base font-semibold text-fg">Visualizações e faturamento por dia</h2>
      <ul className="mt-3 flex flex-wrap gap-4">
        {series.map(({ key, label, total, color }) => (
          <li className="flex items-center gap-2 text-xs text-muted" key={key}>
            <span className="h-0.5 w-4 rounded-full" style={{ background: color }} />
            {label} <strong className="text-fg tabular-nums">{total}</strong>
          </li>
        ))}
      </ul>
      {days.length ? (
        <div className="mt-4 min-h-40 flex-1">
          <ResponsiveContainer height="100%" width="100%">
            <AreaChart data={chartData} margin={{ bottom: 0, left: 0, right: 0, top: 4 }}>
              <defs>
                <linearGradient id="perfViews" x1="0" x2="0" y1="0" y2="1">
                  <stop offset="5%" stopColor={VIEWS_COLOR} stopOpacity={0.28} />
                  <stop offset="95%" stopColor={VIEWS_COLOR} stopOpacity={0} />
                </linearGradient>
                <linearGradient id="perfRevenue" x1="0" x2="0" y1="0" y2="1">
                  <stop offset="5%" stopColor={REVENUE_COLOR} stopOpacity={0.28} />
                  <stop offset="95%" stopColor={REVENUE_COLOR} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="currentColor" strokeDasharray="3 3" strokeOpacity={0.07} vertical={false} />
              <XAxis
                axisLine={false}
                dataKey="day"
                tick={{ fill: "var(--muted)", fontSize: 10 }}
                tickLine={false}
              />
              <Tooltip
                contentStyle={{
                  background: "var(--nm-bg)",
                  border: "1px solid rgb(255 255 255 / 0.08)",
                  borderRadius: 8,
                  fontSize: 12,
                }}
                formatter={(value, name) =>
                  name === "views" ? [count(Number(value)), "Visualizações"] : [brl(Number(value)), "Faturamento"]
                }
                labelStyle={{ color: "var(--fg)", fontWeight: 600 }}
              />
              <Area dataKey="views" dot={false} fill="url(#perfViews)" stroke={VIEWS_COLOR} strokeWidth={2} type="monotone" />
              <Area dataKey="revenue" dot={false} fill="url(#perfRevenue)" stroke={REVENUE_COLOR} strokeWidth={2} type="monotone" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="mt-4 flex-1 text-sm text-muted">{query.isLoading ? "Carregando…" : "Sem dados no período."}</p>
      )}
    </article>
  );
}
