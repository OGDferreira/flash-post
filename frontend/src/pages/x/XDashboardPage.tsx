import { useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ChartNoAxesCombined,
  CircleCheck,
  CircleDollarSign,

  Link2,
  Pencil,
  Plus,
  Receipt,
  Target,
  Twitter,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

import { GreetingClock } from "@/components/GreetingClock";
import { useAuth } from "@/features/auth/AuthProvider";
import { apiRequest } from "@/services/api";
import { Modal } from "@/components/ui/Modal";

// ---- Types ----

type Period = "today" | "yesterday" | "7d" | "30d" | "all" | "custom";

interface XSummary {
  active_accounts: number;
  total_accounts: number;
  active_loops: number;
  connected_period: number;
  disconnected_period: number;
  published_period: number;
  top_accounts: {
    username: string;
    display_name: string | null;
    profile_image_url: string | null;
    publication_count: number;
    status: string;
  }[];
  daily_chart: { date: string; value: number }[];
}

// ---- Helpers ----

const periodOptions: { value: Period; label: string }[] = [
  { value: "today", label: "Hoje" },
  { value: "yesterday", label: "Ontem" },
  { value: "7d", label: "7d" },
  { value: "30d", label: "30d" },
  { value: "all", label: "Total" },
  { value: "custom", label: "+" },
];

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

function formatCount(value: number | null | undefined): string {
  return new Intl.NumberFormat("pt-BR").format(value ?? 0);
}

// ---- AnimatedMetricValue ----

function AnimatedMetricValue({
  target,
  loading,
  formatValue = formatCount,
}: {
  target: number | null;
  loading: boolean;
  formatValue?: (v: number) => string;
}) {
  if (target !== null) return <span className="tabular-nums">{formatValue(target)}</span>;
  if (!loading) return <>—</>;
  return (
    <span className="inline-flex items-center gap-1.5 align-middle" role="status">
      {[0, 1, 2].map((dot) => (
        <span
          aria-hidden="true"
          className="size-2 rounded-full bg-current motion-safe:animate-pulse"
          key={dot}
          style={{ animationDelay: `${dot * 180}ms` }}
        />
      ))}
    </span>
  );
}

// ---- MetricCard ----

function MetricCard({
  title,
  target,
  loading,
  formatValue = formatCount,
  detail,
  icon: Icon,
  color,
  cta,
}: {
  title: string;
  target: number | null;
  loading: boolean;
  formatValue?: (v: number) => string;
  detail?: string;
  icon: LucideIcon;
  color: string;
  cta?: ReactNode;
}) {
  return (
    <article className="dashboard-card dashboard-metric-card relative overflow-hidden">
      <div className="dashboard-metric-heading">
        <span className={`dashboard-metric-icon ${color}`}>
          <Icon aria-hidden="true" size={18} strokeWidth={1.8} />
        </span>
        <h2 className="dashboard-metric-title">{title}</h2>
      </div>
      <p className="dashboard-metric-value">
        <AnimatedMetricValue formatValue={formatValue} loading={loading} target={target} />
      </p>
      {detail && <p className="dashboard-metric-detail">{detail}</p>}
      {cta}
    </article>
  );
}

// ---- DailyGoalCard ----

const X_GOAL_KEY = "flashpost.x_daily_tweets_goal";

function DailyGoalCard({ current, loading }: { current: number | null; loading: boolean }) {
  const [goal, setGoal] = useState<number>(() => {
    const saved = localStorage.getItem(X_GOAL_KEY);
    return saved ? Number(saved) : 50;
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
    const v = parseInt(draft, 10);
    if (!isNaN(v) && v > 0) {
      setGoal(v);
      localStorage.setItem(X_GOAL_KEY, String(v));
    }
    setEditing(false);
  }

  const pct = current !== null && goal > 0 ? Math.round((current / goal) * 100) : 0;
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
          <input
            ref={inputRef}
            aria-label="Tweets meta"
            className="field w-full text-sm"
            inputMode="numeric"
            onBlur={commitEdit}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") commitEdit();
              if (e.key === "Escape") setEditing(false);
            }}
            type="text"
            value={draft}
          />
          <span className="text-xs text-muted shrink-0">tweets</span>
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
            {current !== null ? `${formatCount(current)} de ${formatCount(goal)} tweets` : `Meta: ${formatCount(goal)} tweets`}
          </p>
        </>
      )}
    </article>
  );
}

// ---- ConnectionsModal ----

function ConnectionsModal({
  open,
  onClose,
  period,
  startDate,
  endDate,
}: {
  open: boolean;
  onClose: () => void;
  period: string;
  startDate?: string;
  endDate?: string;
}) {
  const query = useQuery({
    queryKey: ["x-summary-connections", period, startDate, endDate],
    queryFn: () => {
      const p = new URLSearchParams({ period });
      if (period === "custom" && startDate && endDate) {
        p.set("start_date", startDate);
        p.set("end_date", endDate);
      }
      return apiRequest<XSummary>(`/api/x/summary?${p}`);
    },
    enabled: open,
    staleTime: 2 * 60_000,
  });

  const data = query.data;

  return (
    <Modal open={open} onClose={onClose} title="Contas X do período" wide>
      {query.isLoading ? (
        <p className="text-sm text-muted">Carregando…</p>
      ) : query.isError ? (
        <p className="text-sm text-danger">Erro ao carregar.</p>
      ) : (
        <div className="grid grid-cols-2 gap-4">
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-success">
              Conectadas ({data?.connected_period ?? 0})
            </p>
            <p className="text-sm text-muted">Contas novas no período.</p>
          </div>
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-danger">
              Desconectadas ({data?.disconnected_period ?? 0})
            </p>
            <p className="text-sm text-muted">Contas que perderam acesso.</p>
          </div>
        </div>
      )}
    </Modal>
  );
}

// ---- ConnectedAccountsCard ----

function XConnectedAccountsCard({ data }: { data: XSummary | undefined }) {
  const accounts = data?.top_accounts ?? [];
  return (
    <aside className="dashboard-card flex flex-col gap-3 p-4">
      <div className="flex items-center justify-between">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Contas conectadas</p>
        <span className="text-xs text-muted">{data?.active_accounts ?? "—"} ativas</span>
      </div>
      {accounts.length === 0 ? (
        <p className="text-sm text-muted text-center py-4">Nenhuma conta X conectada.</p>
      ) : (
        <ul className="space-y-2 overflow-y-auto max-h-72">
          {accounts.map((acc) => (
            <li key={acc.username} className="flex items-center gap-2">
              {acc.profile_image_url ? (
                <img
                  src={acc.profile_image_url}
                  alt={acc.username}
                  className="size-7 rounded-full shrink-0 object-cover"
                />
              ) : (
                <div className="size-7 rounded-full bg-surface-raised shrink-0 flex items-center justify-center">
                  <Twitter size={12} className="text-muted" />
                </div>
              )}
              <div className="flex-1 min-w-0">
                <p className="text-xs font-medium text-fg truncate">@{acc.username}</p>
                <p className="text-[10px] text-muted">{formatCount(acc.publication_count)} tweets</p>
              </div>
              <div className={`size-1.5 rounded-full shrink-0 ${acc.status === "connected" ? "bg-green-400" : "bg-red-400"}`} />
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}

// ---- PublicationChart ----

function XPublicationChart({ data }: { data: XSummary | undefined }) {
  const chart = data?.daily_chart ?? [];
  const max = Math.max(...chart.map((d) => d.value), 1);

  return (
    <div className="dashboard-card p-4">
      <div className="flex items-center gap-2 mb-4">
        <ChartNoAxesCombined size={16} className="text-brand" />
        <p className="text-sm font-semibold text-fg">Rendimento — tweets publicados (30d)</p>
      </div>
      {chart.length === 0 ? (
        <p className="text-sm text-muted text-center py-8">Sem publicações registradas.</p>
      ) : (
        <div className="flex items-end gap-0.5 h-24">
          {chart.map((d) => (
            <div
              key={d.date}
              className="flex-1 bg-brand/60 hover:bg-brand rounded-sm transition-colors"
              style={{ height: `${Math.round((d.value / max) * 100)}%`, minHeight: "2px" }}
              title={`${d.date}: ${d.value} tweets`}
            />
          ))}
        </div>
      )}
    </div>
  );
}

// ---- RankingCard ----

function XRankingCard({ data }: { data: XSummary | undefined }) {
  const accounts = [...(data?.top_accounts ?? [])].sort((a, b) => b.publication_count - a.publication_count);
  return (
    <div className="dashboard-card p-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted mb-3">Ranking de publicações</p>
      {accounts.length === 0 ? (
        <p className="text-sm text-muted">Sem dados.</p>
      ) : (
        <ol className="space-y-2">
          {accounts.slice(0, 5).map((acc, i) => (
            <li key={acc.username} className="flex items-center gap-2">
              <span className="text-xs text-muted tabular-nums w-4 shrink-0">{i + 1}</span>
              {acc.profile_image_url ? (
                <img src={acc.profile_image_url} alt={acc.username} className="size-6 rounded-full shrink-0 object-cover" />
              ) : (
                <div className="size-6 rounded-full bg-surface-raised shrink-0 flex items-center justify-center">
                  <Twitter size={10} className="text-muted" />
                </div>
              )}
              <p className="text-xs text-fg truncate flex-1">@{acc.username}</p>
              <p className="text-xs tabular-nums text-muted shrink-0">{formatCount(acc.publication_count)}</p>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

// ---- Main page ----

export function XDashboardPage() {
  const { user } = useAuth();
  const [period, setPeriod] = useState<Period>("today");
  const [startDate, setStartDate] = useState(localDateInputValue);
  const [endDate, setEndDate] = useState(localDateInputValue);
  const [showConnectionsModal, setShowConnectionsModal] = useState(false);

  const summary = useQuery({
    queryKey: ["x-summary", period, period === "custom" ? startDate : null, period === "custom" ? endDate : null],
    queryFn: () => {
      const p = new URLSearchParams({ period });
      if (period === "custom") {
        p.set("start_date", startDate);
        p.set("end_date", endDate);
      }
      return apiRequest<XSummary>(`/api/x/summary?${p}`);
    },
    staleTime: 60_000,
    placeholderData: (prev) => prev,
  });

  const data = summary.data;
  const loading = summary.isFetching && !data;

  return (
    <div className="dashboard-ambient min-h-[calc(100vh-144px)] w-full space-y-4">
      {/* Header: greeting + period filter */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <GreetingClock nickname={user?.nickname} />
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
      </div>

      {period === "custom" && (
        <div className="dashboard-date-range">
          <label>
            De
            <input
              aria-label="Data inicial"
              max={endDate}
              onChange={(e) => setStartDate(e.target.value)}
              type="date"
              value={startDate}
            />
          </label>
          <label>
            Até
            <input
              aria-label="Data final"
              min={startDate}
              onChange={(e) => setEndDate(e.target.value)}
              type="date"
              value={endDate}
            />
          </label>
        </div>
      )}

      {summary.isFetching && (
        <p className="text-xs text-muted" role="status">
          Atualizando indicadores do painel…
        </p>
      )}

      {/* Cards + accounts sidebar */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        <section
          aria-label="Indicadores do workspace X"
          className="grid auto-rows-fr grid-cols-2 gap-3 xl:grid-cols-4"
        >
          {/* Conexões do período */}
          <article className="dashboard-card dashboard-metric-card">
            <div className="dashboard-metric-heading">
              <span className="dashboard-metric-icon text-accent">
                <Link2 size={16} />
              </span>
              <h2 className="dashboard-metric-title">Conexões do período</h2>
              {data && (data.connected_period > 0 || data.disconnected_period > 0) && (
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
                <p className="dashboard-metric-value text-success">{formatCount(data?.connected_period)}</p>
                <p className="text-[10px] text-muted sm:text-[11px]">conectadas</p>
              </div>
              <div>
                <p className="dashboard-metric-value text-danger">{formatCount(data?.disconnected_period)}</p>
                <p className="text-[10px] text-muted sm:text-[11px]">desconectadas</p>
              </div>
            </div>
            <p className="dashboard-metric-detail">Variação de contas X no período</p>
          </article>

          <ConnectionsModal
            open={showConnectionsModal}
            onClose={() => setShowConnectionsModal(false)}
            period={period}
            startDate={startDate}
            endDate={endDate}
          />

          <MetricCard
            title="Faturado no período"
            target={0}
            loading={loading}
            formatValue={() => "R$ 0,00"}
            icon={CircleDollarSign}
            color="text-success"
            detail="Integração de pagamentos em breve"
          />

          <MetricCard
            title="Vendas"
            target={0}
            loading={loading}
            icon={Receipt}
            color="text-accent"
            detail="Integração de pagamentos em breve"
          />

          <MetricCard
            title="Visualizações"
            target={null}
            loading={false}
            icon={ChartNoAxesCombined}
            color="text-accent"
            detail="Disponível com X API Premium"
          />

          <MetricCard
            title="Contas ativas"
            target={data?.active_accounts ?? null}
            loading={loading}
            icon={UsersRound}
            color="text-accent"
            detail="Com autorização válida"
          />

          <MetricCard
            title="Tweets publicados"
            target={data?.published_period ?? null}
            loading={loading}
            icon={CircleCheck}
            color="text-success"
            detail="Publicados pelo Flash X"
          />

          <MetricCard
            title="Receita / conta"
            target={0}
            loading={loading}
            formatValue={() => "R$ 0,00"}
            icon={Twitter}
            color="text-brand"
            detail={data?.active_accounts ? `${data.active_accounts} conta(s) ativa(s)` : "Sem contas ativas"}
          />

          <DailyGoalCard current={data?.published_period ?? null} loading={loading} />
        </section>

        <XConnectedAccountsCard data={data} />
      </div>

      {/* Chart + rankings */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <XPublicationChart data={data} />
        <XRankingCard data={data} />
      </div>
    </div>
  );
}
