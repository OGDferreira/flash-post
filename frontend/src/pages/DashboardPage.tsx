import { EngagementCards } from "@/components/EngagementCards";
import { ComparisonBadge, ConnectedAccountsCard, PerformanceChart, usePerformance } from "@/features/dashboard/FlashPanelParts";
import { ViewsRankingCard } from "@/features/rankings/RankingLists";
import { isPeriodReady, periodParams, type MetricsPeriod } from "@/features/analytics/period";
import { usePartnerMe } from "@/features/partners/api";
import { useRef, useState, type ReactNode } from "react";
import { Modal } from "@/components/ui/Modal";
import { ConnectInstagramButton } from "@/components/ConnectAccountModal";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
} from "recharts";
import {
  ChartNoAxesCombined,
  CircleCheck,
  CircleDollarSign,
  Clock,
  Link2,
  Pencil,
  Plus,
  Receipt,
  Target,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

import type { InstagramAnalyticsSummary } from "@/features/analytics/types";
import { apiRequest } from "@/services/api";
import { GreetingClock } from "@/components/GreetingClock";
import { useAuth } from "@/features/auth/AuthProvider";
import { AlertsBanner } from "@/components/AlertsBanner";
import { useInstagramCallbackToast } from "@/hooks/useInstagramCallbackToast";

type AnalyticsPeriod = InstagramAnalyticsSummary["period"];

const periodOptions: { value: AnalyticsPeriod; label: string }[] = [
  { value: "today", label: "Hoje" },
  { value: "yesterday", label: "Ontem" },
  { value: "7d", label: "7d" },
  { value: "30d", label: "30d" },
  { value: "all", label: "Total" },
  { value: "custom", label: "+" },
];

function formatCount(value: number | null | undefined): string {
  return new Intl.NumberFormat("pt-BR").format(value ?? 0);
}

type HourlyRow = { hour: number; sales: number; revenue: number };

function useHourlySales(period: AnalyticsPeriod, startDate?: string, endDate?: string) {
  const params: Record<string, string> = period === "custom" && startDate && endDate
    ? { period, start_date: startDate, end_date: endDate }
    : { period };
  return useQuery({
    queryKey: ["analytics", "hourly", period, startDate, endDate],
    queryFn: () => apiRequest<{ rows: HourlyRow[] }>(`/api/bots/stats/hourly?${new URLSearchParams(params)}`),
    staleTime: 60_000,
    retry: false,
  });
}

function HourlySalesCard({ period, startDate, endDate }: { period: AnalyticsPeriod; startDate?: string; endDate?: string }) {
  const { data, isLoading } = useHourlySales(period, startDate, endDate);
  const rows: HourlyRow[] = data?.rows ?? [];
  const filled: HourlyRow[] = Array.from({ length: 24 }, (_, h) => rows.find((r) => r.hour === h) ?? { hour: h, sales: 0, revenue: 0 });
  const peak = Math.max(1, ...filled.map((r) => r.sales));

  return (
    <article className="dashboard-card dashboard-metric-card col-span-2 md:col-span-2 lg:col-span-2 !aspect-auto p-4 flex flex-col gap-2 min-h-[160px]">
      <div className="dashboard-metric-heading">
        <span className="dashboard-metric-icon" style={{ color: "var(--accent)" }}>
          <Clock size={16} strokeWidth={1.8} />
        </span>
        <h2 className="dashboard-metric-title">Vendas por horário</h2>
      </div>
      {isLoading ? (
        <p className="text-xs text-muted">Carregando…</p>
      ) : rows.length === 0 ? (
        <p className="text-xs text-muted mt-auto">Nenhuma venda no período.</p>
      ) : (
        <div className="mt-auto flex-1 pt-1" style={{ minHeight: 90 }}>
          <ResponsiveContainer height={90} width="100%">
            <BarChart data={filled} margin={{ left: 0, right: 0, top: 2, bottom: 0 }}>
              <XAxis
                axisLine={false}
                dataKey="hour"
                fontSize={8}
                stroke="var(--muted)"
                tickLine={false}
                tickFormatter={(h: number) => h % 6 === 0 ? `${h}h` : ""}
              />
              <Tooltip
                contentStyle={{ background: "var(--nm-bg)", border: "1px solid color-mix(in srgb, var(--fg) 12%, transparent)", borderRadius: 10, fontSize: 11 }}
                formatter={(v, name) => name === "sales" ? [`${v} venda${Number(v) !== 1 ? "s" : ""}`, "Vendas"] : [new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(Number(v)), "Faturamento"]}
                labelFormatter={(h) => `${h}:00–${h}:59`}
              />
              <Bar dataKey="sales" maxBarSize={14} radius={[3, 3, 0, 0]}>
                {filled.map((entry, i) => (
                  <Cell
                    key={i}
                    fill={entry.sales === peak ? "rgb(var(--brand-rgb))" : "rgb(var(--brand-rgb) / 0.45)"}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <p className="mt-0.5 text-right text-[10px] text-muted">
            Pico: {filled.reduce((best, r) => r.sales > best.sales ? r : best, filled[0])?.hour ?? 0}h
          </p>
        </div>
      )}
    </article>
  );
}

function localDateInputValue() {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Sao_Paulo",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function formatMoney(value: number): string {
  return new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(value);
}

function AnimatedMetricValue({
  target,
  loading,
  formatValue,
}: {
  target: number | null;
  loading: boolean;
  formatValue: (value: number) => string;
}) {
  if (target !== null) return <span className="tabular-nums">{formatValue(target)}</span>;
  if (!loading) return <>—</>;

  return (
    <span
      aria-label="Carregando métrica"
      className="inline-flex items-center gap-1.5 align-middle"
      role="status"
    >
      {[0, 1, 2].map((dot) => (
        <span
          aria-hidden="true"
          className="size-2 rounded-full bg-current motion-safe:animate-pulse motion-reduce:animate-none"
          key={dot}
          style={{ animationDelay: `${dot * 180}ms` }}
        />
      ))}
    </span>
  );
}

function MetricCard({
  title,
  target,
  loading,
  formatValue = formatCount,
  detail,
  icon: Icon,
  color,
  trend,
  gradient,
}: {
  title: string;
  target: number | null;
  loading: boolean;
  formatValue?: (value: number) => string;
  detail?: string;
  icon: LucideIcon;
  color: string;
  trend?: ReactNode;
  gradient?: string;
}) {
  return (
    <article className="dashboard-card dashboard-metric-card relative overflow-hidden" style={gradient ? { background: gradient } : undefined}>
      <div className="dashboard-metric-heading">
        <span className={`dashboard-metric-icon ${color}`}>
          <Icon aria-hidden="true" size={18} strokeWidth={1.8} />
        </span>
        <h2 className="dashboard-metric-title">{title}</h2>
      </div>
      <p className="dashboard-metric-value">
        <AnimatedMetricValue
          formatValue={formatValue}
          loading={loading}
          target={target}
        />
      </p>
      {trend}
      {detail && <p className="dashboard-metric-detail">{detail}</p>}
    </article>
  );
}

type ConnectionsModalProps = {
  open: boolean;
  onClose: () => void;
  period: string;
  startDate?: string;
  endDate?: string;
};

function fmt(at: string | null) {
  if (!at) return null;
  return new Date(at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function fmtDuration(connectedAt: string | null, disconnectedAt: string | null): string | null {
  if (!connectedAt || !disconnectedAt) return null;
  const ms = new Date(disconnectedAt).getTime() - new Date(connectedAt).getTime();
  if (ms <= 0) return null;
  const totalMinutes = Math.floor(ms / 60_000);
  if (totalMinutes < 60) return `< 1 h conectada`;
  const hours = Math.floor(totalMinutes / 60);
  if (hours < 24) return `${hours} h conectada`;
  const days = Math.floor(hours / 24);
  const remH = hours % 24;
  return remH > 0 ? `${days}d ${remH}h conectada` : `${days}d conectada`;
}

const KIND_LABEL: Record<string, string> = {
  expired: "expirada",
  restricted: "restrita",
  suspended: "suspensa",
  manual: "manual",
};

function ConnectionsModal({ open, onClose, period, startDate, endDate }: ConnectionsModalProps) {
  const query = useQuery({
    queryKey: ["analytics", "period-connections", period, startDate, endDate],
    queryFn: () => {
      const params = new URLSearchParams({ period });
      if (period === "custom" && startDate && endDate) {
        params.set("start_date", startDate);
        params.set("end_date", endDate);
      }
      return apiRequest<{
        connected: { username: string; at: string | null }[];
        disconnected: { username: string; kind: string; reason: string | null; at: string | null; connected_at: string | null }[];
      }>(`/api/analytics/period-connections?${params}`);
    },
    enabled: open,
    staleTime: 2 * 60_000,
  });

  const connected = query.data?.connected ?? [];
  const disconnected = query.data?.disconnected ?? [];

  return (
    <Modal open={open} onClose={onClose} title="Contas do período" wide>
      {query.isLoading ? (
        <p className="text-sm text-muted">Carregando…</p>
      ) : query.isError ? (
        <p className="text-sm text-danger">Erro ao carregar. Tente novamente.</p>
      ) : (
        <div className="grid grid-cols-2 gap-4 min-h-0">
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-success">
              Conectadas ({connected.length})
            </p>
            {connected.length === 0 ? (
              <p className="text-sm text-muted">Nenhuma conta conectada.</p>
            ) : (
              <ul className="space-y-1.5">
                {connected.map((acc) => (
                  <li key={acc.username} className="rounded-lg bg-surface-raised px-3 py-2">
                    <p className="text-sm font-medium text-fg">@{acc.username}</p>
                    {acc.at && <p className="text-[11px] text-muted">{fmt(acc.at)}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-danger">
              Desconectadas ({disconnected.length})
            </p>
            {disconnected.length === 0 ? (
              <p className="text-sm text-muted">Nenhuma queda no período.</p>
            ) : (
              <ul className="space-y-1.5">
                {disconnected.map((acc) => (
                  <li key={acc.username} className="rounded-lg bg-surface-raised px-3 py-2">
                    <p className="text-sm font-medium text-fg">@{acc.username}</p>
                    <p className="text-[11px] text-muted">
                      {KIND_LABEL[acc.kind] ?? acc.kind}
                      {acc.at ? ` · ${fmt(acc.at)}` : ""}
                      {fmtDuration(acc.connected_at, acc.at) ? ` · ${fmtDuration(acc.connected_at, acc.at)}` : ""}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}

const GOAL_STORAGE_KEY = "flashpost.daily_revenue_goal";

function DailyGoalCard({ currentRevenue, loading }: { currentRevenue: number | null; loading: boolean }) {
  const [goal, setGoal] = useState<number>(() => {
    const saved = localStorage.getItem(GOAL_STORAGE_KEY);
    return saved ? Number(saved) : 500;
  });
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  function startEdit() {
    setDraft(String(goal));
    setEditing(true);
    setTimeout(() => inputRef.current?.select(), 0);
  }

  function commitEdit() {
    const v = parseFloat(draft.replace(",", "."));
    if (!isNaN(v) && v > 0) {
      setGoal(v);
      localStorage.setItem(GOAL_STORAGE_KEY, String(v));
    }
    setEditing(false);
  }

  const rawProgress = currentRevenue !== null && goal > 0 ? currentRevenue / goal : 0;
  const pct = Math.round(rawProgress * 100);
  const reached = pct >= 100;

  return (
    <article className="dashboard-card dashboard-metric-card">
      <div className="dashboard-metric-heading">
        <span className="dashboard-metric-icon text-warning">
          <Target size={18} strokeWidth={1.8} />
        </span>
        <h2 className="dashboard-metric-title">Meta do dia</h2>
        <button
          aria-label="Editar meta"
          className="btn-ghost ml-auto -mr-1 size-7 !px-0 shrink-0"
          onClick={startEdit}
          type="button"
        >
          <Pencil size={13} />
        </button>
      </div>

      {editing ? (
        <div className="flex items-center gap-2 mt-1">
          <span className="text-sm text-muted shrink-0">R$</span>
          <input
            ref={inputRef}
            aria-label="Valor da meta"
            className="field w-full text-sm"
            inputMode="decimal"
            onBlur={commitEdit}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") commitEdit(); if (e.key === "Escape") setEditing(false); }}
            type="text"
            value={draft}
          />
        </div>
      ) : (
        <>
          <p className="dashboard-metric-value">
            {loading ? (
              <span className="inline-flex items-center gap-1.5">
                {[0, 1, 2].map((d) => (
                  <span key={d} className="size-2 rounded-full bg-current motion-safe:animate-pulse" style={{ animationDelay: `${d * 180}ms` }} />
                ))}
              </span>
            ) : (
              <span className={`tabular-nums ${reached ? "text-success" : ""}`}>{pct}%</span>
            )}
          </p>
          <div className="mt-2 h-1.5 w-full rounded-full bg-surface-raised overflow-hidden">
            <div
              className={`h-full rounded-full goal-progress-bar transition-all duration-700 ${reached ? "bg-success" : "bg-brand"}`}
              style={{ width: `${Math.min(pct, 100)}%` }}
            />
          </div>
          <p className="dashboard-metric-detail">
            {currentRevenue !== null ? `${formatMoney(currentRevenue)} de ${formatMoney(goal)}` : `Meta: ${formatMoney(goal)}`}
          </p>
        </>
      )}
    </article>
  );
}

function RevenuePerAccountCard({ revenue, accounts, loading }: { revenue: number | null; accounts: number | null; loading: boolean }) {
  const value = revenue !== null && accounts !== null && accounts > 0 ? revenue / accounts : null;
  return (
    <MetricCard
      title="Receita / conta ativa"
      target={value}
      loading={loading}
      formatValue={formatMoney}
      detail={accounts ? `Baseado em ${accounts} conta(s) ativa(s)` : "Sem contas ativas"}
      icon={CircleDollarSign}
      color="text-success"
    />
  );
}

type DashboardPageProps = {
  /** Sócio: revenue and sales come from the partnership (sales through shared funnels too). */
  partner?: boolean;
  /** Shown right below the top row (the loops shared with a sócio). */
  belowTop?: ReactNode;
  showAccounts?: boolean;
  showRanking?: boolean;
};

/** The Flash panel, the same layout for everyone: accounts on the side, eight cards, then
 *  the views ranking next to the views/revenue chart. Notices live only in their tab. */
export function DashboardPage({ partner = false, belowTop, showAccounts = true, showRanking = true }: DashboardPageProps = {}) {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === "SUPER_ADMIN";
  useInstagramCallbackToast();
  const [period, setPeriod] = useState<AnalyticsPeriod>("today");
  const [startDate, setStartDate] = useState(localDateInputValue);
  const [endDate, setEndDate] = useState(localDateInputValue);
  const [showConnectionsModal, setShowConnectionsModal] = useState(false);
  const summary = useQuery({
    queryKey: [
      "analytics",
      "summary",
      "fast",
      period,
      period === "custom" ? startDate : null,
      period === "custom" ? endDate : null,
    ],
    queryFn: () => {
      const query = new URLSearchParams({ period });
      if (period === "custom") {
        query.set("start_date", startDate);
        query.set("end_date", endDate);
      }
      return apiRequest<InstagramAnalyticsSummary>(`/api/analytics/summary?${query}`);
    },
    retry: false,
    staleTime: 60_000,
    placeholderData: (previousData) => previousData,
  });
  const metaSummary = useQuery({
    queryKey: [
      "analytics",
      "summary",
      "meta",
      period,
      period === "custom" ? startDate : null,
      period === "custom" ? endDate : null,
    ],
    queryFn: () => {
      const query = new URLSearchParams({
        period,
        include_meta_insights: "true",
      });
      if (period === "custom") {
        query.set("start_date", startDate);
        query.set("end_date", endDate);
      }
      return apiRequest<InstagramAnalyticsSummary>(`/api/analytics/summary?${query}`);
    },
    enabled: Boolean(summary.data && summary.data.active_accounts > 0),
    retry: false,
    staleTime: 5 * 60_000,
  });
  const metrics = metaSummary.data ?? summary.data;
  const fastLoading = summary.isFetching && !summary.data;
  const viewsUnavailable =
    !metrics ||
    !metrics.insights_checked ||
    metrics.active_accounts === 0 ||
    metrics.insights_unavailable ||
    metrics.missing_permissions.length > 0;
  const droppedKinds = (metrics?.disconnected_period_accounts ?? []).reduce<Record<string, number>>(
    (acc, item) => ({ ...acc, [item.kind]: (acc[item.kind] ?? 0) + 1 }),
    {},
  );
  const droppedDetail = [
    droppedKinds.suspended ? `${droppedKinds.suspended} suspensa(s)` : null,
    droppedKinds.restricted ? `${droppedKinds.restricted} restrita(s)` : null,
    droppedKinds.expired ? `${droppedKinds.expired} com autorização expirada` : null,
    droppedKinds.manual ? `${droppedKinds.manual} desconectada(s) manualmente` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const rankingPeriod: MetricsPeriod = { period, start: startDate, end: endDate };
  const partnerMe = usePartnerMe(periodParams(rankingPeriod), partner && isPeriodReady(rankingPeriod));
  const totals = partner ? partnerMe.data?.totals : undefined;
  const revenue = totals ? { amount: totals.gross, sales: totals.sales } : null;
  const comparison = usePerformance(rankingPeriod).data?.comparison;
  // The sócio's revenue comes from the partnership, so the workspace trend would not match it.
  const trend = (field: "views" | "sales" | "revenue") =>
    comparison && !partner ? <ComparisonBadge current={comparison.current[field]} previous={comparison.previous[field]} /> : undefined;
  // A lean panel: revenue, views, accounts and posts of the period. The money free to
  // withdraw lives only in the wallet.
  const metricsCards: Parameters<typeof MetricCard>[0][] = [
    {
      title: isSuperAdmin ? "Faturado no período" : "Faturamento",
      target: revenue ? revenue.amount : metrics ? Number(metrics.period_revenue ?? 0) : null,
      loading: fastLoading,
      formatValue: formatMoney,
      trend: trend("revenue"),
      icon: CircleDollarSign,
      color: "text-success",
    },
    {
      title: "Vendas",
      target: revenue ? revenue.sales : metrics?.period_sales ?? null,
      loading: fastLoading,
      trend: trend("sales"),
      icon: Receipt,
      color: "text-accent",
    },
    {
      title: "Visualizações no período",
      target: viewsUnavailable ? null : metrics?.period_views_count ?? null,
      loading:
        !viewsUnavailable
          ? false
          : Boolean(
              metrics?.active_accounts &&
                metaSummary.isFetching &&
                !metaSummary.error &&
                !metrics.insights_checked,
            ),
      detail:
        viewsUnavailable
          ? metaSummary.isFetching
            ? "Consultando a Meta"
            : metaSummary.error
              ? "A Meta não retornou os Insights; consulte as notificações"
              : "Consulte as notificações para verificar os Insights da Meta"
          : metrics?.period_views_count === null || metrics?.period_views_count === undefined
            ? "A Meta não retornou o total do período"
            : "Ocorridas no período (Insights da Meta)",
      trend: trend("views"),
      icon: ChartNoAxesCombined,
      color: "text-accent",
    },
    {
      title: "Contas ativas",
      target: metrics?.active_accounts ?? null,
      loading: fastLoading,
      detail: "Com autorização válida",
      icon: UsersRound,
      color: "text-accent",
    },
    {
      title: "Posts no período",
      target: metrics?.published_posts ?? null,
      loading: fastLoading,
      detail: "Publicados pelo Flash",
      icon: CircleCheck,
      color: "text-success",
    },
  ];

  return (
    <div className="dashboard-ambient min-h-[calc(100vh-144px)] w-full space-y-4">
      <div className="flex items-center justify-between gap-3">
        <GreetingClock nickname={user?.nickname} />
        <ConnectInstagramButton returnTo="/dashboard" className="btn-primary btn-sm shrink-0" />
      </div>
      <AlertsBanner />
      <header className="space-y-4">
        <div aria-label="Filtrar por período" className="dashboard-periods" role="group">
          {periodOptions.map(({ value, label }) => (
            <button
              aria-pressed={period === value}
              className={period === value ? "is-selected" : ""}
              key={value}
              onClick={() => setPeriod(value)}
              type="button"
            >
              {label}
            </button>
          ))}
        </div>
        {period === "custom" && (
          <div className="dashboard-date-range">
            <label>
              De
              <input
                aria-label="Data inicial"
                max={endDate}
                onChange={(event) => setStartDate(event.target.value)}
                type="date"
                value={startDate}
              />
            </label>
            <label>
              Até
              <input
                aria-label="Data final"
                min={startDate}
                onChange={(event) => setEndDate(event.target.value)}
                type="date"
                value={endDate}
              />
            </label>
          </div>
        )}
      </header>

      {(summary.isFetching || metaSummary.isFetching) && (
        <p className="text-xs text-muted" role="status">
          {summary.isFetching
            ? "Atualizando indicadores do painel…"
            : "Atualizando métricas da Meta em segundo plano…"}
        </p>
      )}

      <div className={`grid gap-4 ${showAccounts ? "xl:grid-cols-[minmax(0,1fr)_320px]" : ""}`}>
        <section
          aria-label="Indicadores numéricos do workspace"
          className="grid auto-rows-fr grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-5"
        >
          <article className="dashboard-card dashboard-metric-card">
            <div className="dashboard-metric-heading">
              <span className="dashboard-metric-icon text-accent">
                <Link2 size={16} />
              </span>
              <h2 className="dashboard-metric-title">Conexões do período</h2>
              {metrics && (metrics.connected_period > 0 || metrics.disconnected_period > 0) && (
                <button
                  aria-label="Ver contas do período"
                  className="btn-ghost ml-auto -mr-1 size-7 !px-0 shrink-0"
                  onClick={() => setShowConnectionsModal(true)}
                  type="button"
                >
                  <Plus size={14} />
                </button>
              )}
            </div>
            <div className="flex items-end gap-3 sm:gap-4">
              <div>
                <p className="dashboard-metric-value text-success">{formatCount(metrics?.connected_period)}</p>
                <p className="text-[10px] text-muted sm:text-[11px]">conectadas</p>
              </div>
              <div>
                <p className="dashboard-metric-value text-danger">{formatCount(metrics?.disconnected_period)}</p>
                <p className="text-[10px] text-muted sm:text-[11px]">desconectadas</p>
              </div>
            </div>
            <p className="dashboard-metric-detail">
              {droppedDetail || "Nenhuma queda de conta no período"}
            </p>
          </article>
          <ConnectionsModal
            open={showConnectionsModal}
            onClose={() => setShowConnectionsModal(false)}
            period={period}
            startDate={startDate}
            endDate={endDate}
          />
          {metricsCards.map((metric) => (
            <MetricCard key={metric.title} {...metric} />
          ))}
          <RevenuePerAccountCard
            revenue={revenue ? revenue.amount : metrics ? Number(metrics.period_revenue ?? 0) : null}
            accounts={metrics?.active_accounts ?? null}
            loading={fastLoading}
          />
          <DailyGoalCard
            currentRevenue={revenue ? revenue.amount : metrics ? Number(metrics.period_revenue ?? 0) : null}
            loading={fastLoading}
          />
          <EngagementCards />
          <HourlySalesCard period={period} startDate={startDate} endDate={endDate} />
        </section>
        {showAccounts && <ConnectedAccountsCard summary={summary.data} />}
      </div>
      {belowTop}
      <div className={`grid gap-4 ${showRanking ? "lg:grid-cols-2" : ""}`}>
        {showRanking && <ViewsRankingCard period={rankingPeriod} />}
        <PerformanceChart period={rankingPeriod} />
      </div>
    </div>
  );
}
