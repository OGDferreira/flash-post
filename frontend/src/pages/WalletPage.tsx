import { useRef, useState, type FormEvent } from "react";
import { ArrowDownToLine, ArrowUpToLine, CheckCircle2, Clock, Copy, Plus, QrCode, Send, Star, Trophy, Wallet as WalletIcon, X, XCircle } from "lucide-react";

import { EmptyState, ErrorState, LoadingState } from "@/components/PageState";
import { Modal } from "@/components/ui/Modal";
import { PeriodFilter, isPeriodReady, periodParams, todayInput, type MetricsPeriod } from "@/features/analytics/period";
import { AwardsCarousel } from "@/features/wallet/AwardsCarousel";
import { brl, compact, useWallet, useWalletMutations, type GatewayBalance, type Wallet, type Withdrawal } from "@/features/wallet/api";
import { ApiError, apiRequest } from "@/services/api";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

type PeriodNumbers = {
  period_label: string;
  flash_sales: number;
  commissions: number;
  flash_revenue: number;
  shark_revenue: number;
  fees?: number;
  fees_count?: number;
};

type PeriodSaleItem = { id: string; amount: number; kind: string; paid_at: string | null; lead: string; bot: string };

function useWalletPeriodSales(period: MetricsPeriod, enabled: boolean) {
  return useQuery({
    queryKey: ["wallet", "period-sales", periodParams(period)],
    queryFn: () => apiRequest<{ items: PeriodSaleItem[]; total: number; count: number }>(`/api/wallet/period-sales?${new URLSearchParams(periodParams(period))}`),
    enabled: enabled && isPeriodReady(period),
    placeholderData: (previous) => previous,
  });
}

function PeriodSalesModal({ period, onClose }: { period: MetricsPeriod; onClose: () => void }) {
  const sales = useWalletPeriodSales(period, true);
  const items = sales.data?.items ?? [];
  const fmt = (iso: string | null) =>
    iso ? new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
  return (
    <Modal onClose={onClose} open title="Vendas do período">
      {sales.isLoading ? (
        <p className="py-4 text-center text-sm text-muted">Carregando…</p>
      ) : items.length === 0 ? (
        <p className="py-4 text-center text-sm text-muted">Nenhuma venda no período.</p>
      ) : (
        <div className="space-y-1">
          <p className="text-xs text-muted">{sales.data?.count ?? 0} venda(s) · {brl(sales.data?.total ?? 0)}</p>
          <ul className="divide-y divide-line-soft">
            {items.map((item) => (
              <li className="flex items-center justify-between gap-3 py-2.5" key={item.id}>
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-fg">{item.lead}</p>
                  <p className="text-[11px] text-muted">{item.bot} · {item.kind} · {fmt(item.paid_at)}</p>
                </div>
                <span className="shrink-0 text-sm font-semibold text-success">{brl(item.amount)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Modal>
  );
}

/** The cards that follow the wallet's period filter (revenue, commissions, Flash fees). */
function useWalletPeriod(period: MetricsPeriod) {
  return useQuery({
    queryKey: ["wallet", "period", periodParams(period)],
    queryFn: () => apiRequest<PeriodNumbers>(`/api/wallet/period?${new URLSearchParams(periodParams(period))}`),
    enabled: isPeriodReady(period),
    placeholderData: (previous) => previous,
  });
}

const keyTypes = [
  { value: "cpf", label: "CPF", placeholder: "000.000.000-00" },
  { value: "cnpj", label: "CNPJ", placeholder: "00.000.000/0000-00" },
  { value: "email", label: "E-mail", placeholder: "voce@email.com" },
  { value: "phone", label: "Telefone", placeholder: "+55 11 90000-0000" },
  { value: "random", label: "Chave aleatória", placeholder: "xxxxxxxx-xxxx-…" },
];
const errorText = (error: unknown) => (error instanceof ApiError ? error.message : "Não foi possível concluir.");
const when = (value: string | null) =>
  value ? new Date(value).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "";
const statusInfo = {
  PAID: { label: "Pago", tone: "text-success", Icon: CheckCircle2 },
  REQUESTED: { label: "Em análise", tone: "text-warning", Icon: Clock },
  REJECTED: { label: "Recusado", tone: "text-danger", Icon: XCircle },
  PROCESSING: { label: "Processando", tone: "text-warning", Icon: Clock },
  FAILED: { label: "Falhou", tone: "text-danger", Icon: XCircle },
} as const;

type PixFavorite = { id: string; label: string | null; pix_key_type: string; pix_key: string };

/** Pix key type + key, with the favorite keys one tap away and a star to save the typed one. */
function PixKeyField({
  keyType,
  pixKey,
  onType,
  onKey,
}: {
  keyType: string;
  pixKey: string;
  onType: (value: string) => void;
  onKey: (value: string) => void;
}) {
  const cache = useQueryClient();
  const favorites = useQuery({
    queryKey: ["wallet", "pix-keys"],
    queryFn: () => apiRequest<{ items: PixFavorite[] }>("/api/wallet/pix-keys"),
    staleTime: 60_000,
  });
  const [label, setLabel] = useState("");
  const [naming, setNaming] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      apiRequest<{ items: PixFavorite[] }>("/api/wallet/pix-keys", {
        method: "POST",
        body: { pix_key_type: keyType, pix_key: pixKey.trim(), label: label.trim() || null },
      }),
    onSuccess: (data) => {
      cache.setQueryData(["wallet", "pix-keys"], data);
      setNaming(false);
      setLabel("");
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiRequest<{ items: PixFavorite[] }>(`/api/wallet/pix-keys/${id}`, { method: "DELETE" }),
    onSuccess: (data) => cache.setQueryData(["wallet", "pix-keys"], data),
  });
  const items = favorites.data?.items ?? [];
  const typeLabel = (value: string) => keyTypes.find((item) => item.value === value)?.label ?? value;
  const digits = (value: string) => value.replace(/\D/g, "");
  const same = (item: PixFavorite) =>
    item.pix_key_type === keyType &&
    (item.pix_key === pixKey.trim() ||
      (["cpf", "cnpj"].includes(keyType) && digits(item.pix_key) === digits(pixKey)) ||
      (keyType === "email" && item.pix_key === pixKey.trim().toLowerCase()));
  const saved = items.some(same);
  return (
    <div className="space-y-2">
      {items.length > 0 && (
        <div className="space-y-1.5">
          <span className="text-[11px] text-muted">Favoritas · toque para usar</span>
          <div className="flex flex-wrap gap-1.5">
            {items.map((item) => (
              <span
                className={`inline-flex max-w-full items-center rounded-full border text-xs ${same(item) ? "border-accent bg-brand-soft text-fg" : "border-line-soft text-fg-2"}`}
                key={item.id}
              >
                <button
                  className="flex min-h-8 min-w-0 items-center gap-1.5 py-1 pl-3 pr-1 text-left"
                  onClick={() => {
                    onType(item.pix_key_type);
                    onKey(item.pix_key);
                  }}
                  type="button"
                >
                  <Star className="shrink-0 text-warning" fill="currentColor" size={12} />
                  <span className="truncate">
                    {item.label ? `${item.label} · ` : ""}
                    {typeLabel(item.pix_key_type)} {item.pix_key}
                  </span>
                </button>
                <button
                  aria-label={`Remover ${item.label ?? item.pix_key} dos favoritos`}
                  className="grid size-7 shrink-0 place-items-center rounded-full text-muted hover:text-danger"
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(item.id)}
                  type="button"
                >
                  <X size={13} />
                </button>
              </span>
            ))}
          </div>
        </div>
      )}
      <select className="field" onChange={(event) => onType(event.target.value)} value={keyType}>
        {keyTypes.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
      </select>
      <input
        className="field"
        onChange={(event) => onKey(event.target.value)}
        placeholder={keyTypes.find((item) => item.value === keyType)?.placeholder}
        value={pixKey}
      />
      {pixKey.trim().length > 3 && !saved && (
        naming ? (
          <div className="flex flex-wrap items-center gap-2">
            <input
              className="field !h-9 min-w-0 flex-1 text-xs"
              maxLength={40}
              onChange={(event) => setLabel(event.target.value)}
              placeholder="Apelido (opcional), ex.: Minha conta Nubank"
              value={label}
            />
            <button className="btn-secondary !min-h-9 text-xs" disabled={save.isPending} onClick={() => save.mutate()} type="button">
              {save.isPending ? "Salvando…" : "Salvar"}
            </button>
          </div>
        ) : (
          <button
            className="inline-flex items-center gap-1.5 text-xs font-medium text-accent"
            onClick={() => setNaming(true)}
            type="button"
          >
            <Star size={13} /> Salvar esta chave nos favoritos
          </button>
        )
      )}
      {saved && pixKey.trim() && (
        <p className="flex items-center gap-1.5 text-[11px] text-muted">
          <Star className="text-warning" fill="currentColor" size={12} /> Chave favorita
        </p>
      )}
      {Boolean(save.error) && <p className="text-xs text-danger">{errorText(save.error)}</p>}
    </div>
  );
}

type WithdrawBody = { amount?: string; gateway?: string; withdraw_all?: boolean; pix_key_type: string; pix_key: string };
const GATEWAY_NAMES = { smokepay: "SmokePay", snakepay: "SnakePay", atenaspay: "Athenas Pay", nexuspag: "NexusPag" } as const;
export type WithdrawSender = {
  mutate: (body: WithdrawBody, options: { onSuccess: () => void }) => void;
  error: unknown;
  isPending: boolean;
};

function OwnWithdrawModal(props: { wallet: Wallet; open: boolean; onClose: () => void }) {
  const { request } = useWalletMutations();
  const [picked, setPicked] = useState<GatewayBalance | null>(null);
  const close = () => {
    setPicked(null);
    props.onClose();
  };
  if (picked) return <WithdrawModal {...props} gateway={picked} onClose={close} request={request} />;
  return <GatewayChooser gateways={props.wallet.gateways ?? []} onClose={close} onPick={setPicked} open={props.open} />;
}

/** "Sacar": one card per gateway where the money sits; the user picks one, then the Pix form. */
export function GatewayChooser({ gateways, open, onClose, onPick, title = "De onde você quer sacar?" }: {
  gateways: GatewayBalance[];
  open: boolean;
  onClose: () => void;
  onPick: (gateway: GatewayBalance) => void;
  title?: string;
}) {
  return (
    <Modal description="Escolha o gateway com saldo. O Pix sai da conta dele." onClose={onClose} open={open} title={title}>
      <div className="grid gap-2 sm:grid-cols-2">
        {gateways.map((item) => {
          const usable = item.ready && item.withdrawable >= item.min;
          return (
            <button
              className="flex flex-col gap-2 rounded-2xl border border-line bg-surface-inset p-4 text-left transition hover:border-brand disabled:cursor-not-allowed disabled:opacity-60"
              disabled={!usable}
              key={item.gateway}
              onClick={() => onPick(item)}
              type="button"
            >
              <span className="flex items-center gap-2">
                <img alt="" className="size-8 rounded-lg object-contain" draggable={false} src={`/gateways/${item.gateway}.png`} />
                <span className="font-semibold text-fg">{GATEWAY_NAMES[item.gateway]}</span>
              </span>
              <span className="text-xl font-semibold text-success">{brl(item.available)}</span>
              <span className="text-[11px] leading-4 text-muted">
                {!item.ready
                  ? item.gateway === "snakepay"
                    ? "Para sacar por aqui, cadastre a chave API e o segredo de saque (Cash Out) da sua SnakePay em Gateways."
                    : "Saque indisponível: a configuração do gateway não está pronta."
                  : item.withdrawable < item.min
                    ? `Saque mínimo ${brl(item.min)}.`
                    : item.estimated
                      ? `Saldo estimado: a ${GATEWAY_NAMES[item.gateway]} confere o valor real no saque.`
                      : item.fee === null
                        ? `Taxa conforme a tabela da ${GATEWAY_NAMES[item.gateway]} · dá para sacar até ${brl(item.withdrawable)}.`
                        : `Taxa de saque ${brl(item.fee)} · dá para sacar até ${brl(item.withdrawable)}.`}
              </span>
            </button>
          );
        })}
        {gateways.length === 0 && <p className="text-sm text-muted">Nenhum gateway com saldo ainda.</p>}
      </div>
    </Modal>
  );
}

/** Pix withdrawal form; the Super Admin reuses it to pay out a partner's subaccount. */
export function WithdrawModal({ wallet, open, onClose, request, title, gateway }: {
  wallet: Pick<Wallet, "available" | "withdrawable" | "withdraw_fee" | "min_withdrawal" | "is_main_account">;
  open: boolean;
  onClose: () => void;
  request: WithdrawSender;
  title?: string;
  gateway?: GatewayBalance;
}) {
  if (gateway?.gateway === "snakepay") {
    return <SnakeWithdrawModal gateway={gateway} onClose={onClose} open={open} request={request} title={title} />;
  }
  if (gateway?.gateway === "atenaspay") {
    return <AthenasWithdrawModal gateway={gateway} onClose={onClose} open={open} request={request} title={title} />;
  }
  if (gateway?.gateway === "nexuspag") {
    return <NexuspagWithdrawModal gateway={gateway} onClose={onClose} open={open} request={request} title={title} />;
  }
  return <SmokeWithdrawModal onClose={onClose} open={open} request={request} title={title ?? "Solicitar saque — SmokePay"} wallet={wallet} />;
}

function SmokeWithdrawModal({ wallet, open, onClose, request, title }: {
  wallet: Pick<Wallet, "available" | "withdrawable" | "withdraw_fee" | "min_withdrawal" | "is_main_account">;
  open: boolean;
  onClose: () => void;
  request: WithdrawSender;
  title: string;
}) {
  const [amount, setAmount] = useState("");
  const [keyType, setKeyType] = useState("cpf");
  const [pixKey, setPixKey] = useState("");
  // Two steps: fill in, then review the destination and confirm (a Pix cannot be undone).
  const [reviewing, setReviewing] = useState(false);
  const [checked, setChecked] = useState(false);
  const value = Number(amount.replace(/\./g, "").replace(",", "."));
  const main = wallet.is_main_account;
  const valid =
    Number.isFinite(value) && value > 0 && value <= (wallet.withdrawable ?? wallet.available) && pixKey.trim().length > 3 && (main || value >= wallet.min_withdrawal);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!reviewing) {
      setReviewing(true);
      setChecked(false);
      return;
    }
    if (!checked) return;
    request.mutate(
      { gateway: "smokepay", amount: value.toFixed(2), pix_key_type: keyType, pix_key: pixKey.trim() },
      { onSuccess: () => { setAmount(""); setPixKey(""); setReviewing(false); onClose(); } },
    );
  }
  const close = () => {
    setReviewing(false);
    onClose();
  };
  const keyLabel = keyTypes.find((item) => item.value === keyType)?.label ?? keyType;
  const fee = wallet.withdraw_fee ?? 0;
  return (
    <Modal
      description={`Saldo disponível: ${brl(wallet.available)}`}
      onClose={close}
      open={open}
      title={reviewing ? "Confira antes de enviar" : title}
    >
      {reviewing ? (
        <form className="space-y-4" onSubmit={submit}>
          <div className="rounded-2xl border border-warning/40 bg-warning/10 p-4">
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-warning">O Pix vai para esta chave</p>
            <p className="mt-2 text-xs text-muted">Tipo: <b className="text-fg">{keyLabel}</b></p>
            <p className="mt-1 break-all font-mono text-lg font-semibold text-fg">{pixKey.trim()}</p>
            <p className="mt-2 text-[11px] text-muted">
              Confira número por número. Um Pix enviado não pode ser cancelado; se a chave estiver errada, o dinheiro vai para quem for dono dela.
            </p>
          </div>
          <dl className="space-y-1 rounded-xl border border-line-soft bg-surface-inset p-3 text-sm">
            <div className="flex justify-between"><dt className="text-muted">Valor que cai no Pix</dt><dd className="font-semibold text-success">{brl(value)}</dd></div>
            <div className="flex justify-between"><dt className="text-muted">Taxa de saque (SmokePay)</dt><dd className="font-semibold text-warning">+ {brl(fee)}</dd></div>
            <div className="flex justify-between border-t border-line-soft pt-1"><dt className="text-muted">Sai do saldo</dt><dd className="font-semibold text-fg">{brl(value + fee)}</dd></div>
          </dl>
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line-soft p-3 text-sm text-fg-2">
            <input checked={checked} className="mt-0.5 size-5 shrink-0 accent-[var(--brand-c)]" onChange={(event) => setChecked(event.target.checked)} type="checkbox" />
            Conferi: a chave Pix e o valor estão corretos e a conta é de quem vai receber.
          </label>
          {Boolean(request.error) && <p className="text-xs text-danger" role="alert">{errorText(request.error)}</p>}
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-secondary" disabled={request.isPending} onClick={() => setReviewing(false)} type="button">
              Voltar e corrigir
            </button>
            <button className="btn-primary" disabled={!checked || request.isPending} type="submit">
              {request.isPending ? "Enviando…" : "Confirmar e enviar"}
            </button>
          </div>
        </form>
      ) : (
      <form className="space-y-4" onSubmit={submit}>
        {main && (
          <p className="rounded-xl border border-line-soft bg-surface-inset p-3 text-xs text-muted">
            Saque da carteira principal da SmokePay (a conta dona da chave de API).
          </p>
        )}
        <label className="block">
          <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Valor do saque</span>
          <span className="mt-1 flex items-center gap-2 rounded-xl border border-line bg-surface-inset px-3">
            <span className="text-sm text-muted">R$</span>
            <input
              autoFocus
              className="min-h-12 w-full min-w-0 flex-1 bg-transparent text-2xl font-semibold text-fg outline-none"
              inputMode="decimal"
              onChange={(event) => setAmount(event.target.value)}
              placeholder="0,00"
              value={amount}
            />
            <button className="shrink-0 rounded-lg bg-brand-soft px-3 py-2 text-xs font-semibold text-accent" onClick={() => setAmount((wallet.withdrawable ?? wallet.available).toFixed(2).replace(".", ","))} type="button">
              MAX
            </button>
          </span>
          {!main && (
            <span className={`mt-1 block text-[11px] ${(wallet.withdrawable ?? wallet.available) < wallet.min_withdrawal ? "text-warning" : "text-muted"}`}>
              Mínimo {brl(wallet.min_withdrawal)} · taxa de saque da SmokePay {brl(wallet.withdraw_fee ?? 0)} (sai do saldo) · dá para sacar até {brl(wallet.withdrawable ?? wallet.available)}
              {(wallet.withdrawable ?? wallet.available) < wallet.min_withdrawal &&
                ` · faltam ${brl(wallet.min_withdrawal - (wallet.withdrawable ?? wallet.available))} para liberar o saque`}
            </span>
          )}
        </label>
        {(
          <div className="space-y-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Chave Pix de destino</span>
            <PixKeyField keyType={keyType} onKey={setPixKey} onType={setKeyType} pixKey={pixKey} />
          </div>
        )}
        <dl className="space-y-1 rounded-xl border border-line-soft bg-surface-inset p-3 text-xs">
          <div className="flex justify-between"><dt className="text-muted">Você recebe no Pix</dt><dd className="font-semibold text-fg">{brl(value > 0 ? value : 0)}</dd></div>
          <div className="flex justify-between"><dt className="text-muted">Taxa de saque (SmokePay)</dt><dd className="font-semibold text-warning">+ {brl(wallet.withdraw_fee ?? 0)}</dd></div>
          <div className="flex justify-between border-t border-line-soft pt-1"><dt className="text-muted">Sai do seu saldo</dt><dd className="font-semibold text-fg">{brl((value > 0 ? value : 0) + (wallet.withdraw_fee ?? 0))}</dd></div>
        </dl>
        {Boolean(request.error) && <p className="text-xs text-danger" role="alert">{errorText(request.error)}</p>}
        <button className="btn-primary w-full" disabled={!valid || request.isPending} type="submit">
          Revisar saque
        </button>
        <p className="text-center text-[11px] text-muted">Na próxima tela você confere a chave Pix antes de enviar. Um saque a cada 5 minutos.</p>
      </form>
      )}
    </Modal>
  );
}

/** SnakePay Cash Out from the account's own key: R$ 10 to R$ 100.000, or everything ("Sacar tudo").
 *  The balance is an estimate; SnakePay checks the real one and charges its own fee. */
function SnakeWithdrawModal({ gateway, open, onClose, request, title }: {
  gateway: GatewayBalance;
  open: boolean;
  onClose: () => void;
  request: WithdrawSender;
  title?: string;
}) {
  const [amount, setAmount] = useState("");
  const [all, setAll] = useState(false);
  const [keyType, setKeyType] = useState("cpf");
  const [pixKey, setPixKey] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [checked, setChecked] = useState(false);
  const value = Number(amount.replace(/\./g, "").replace(",", "."));
  const valid = (all || (Number.isFinite(value) && value >= gateway.min && value <= 100000)) && pixKey.trim().length > 3;
  const keyLabel = keyTypes.find((item) => item.value === keyType)?.label ?? keyType;
  const shown = all ? `${brl(gateway.available)} (todo o saldo disponível)` : brl(value > 0 ? value : 0);
  const maxText = gateway.available.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!reviewing) {
      setReviewing(true);
      setChecked(false);
      return;
    }
    if (!checked) return;
    request.mutate(
      { gateway: "snakepay", withdraw_all: all, ...(all ? {} : { amount: value.toFixed(2) }), pix_key_type: keyType, pix_key: pixKey.trim() },
      { onSuccess: () => { setAmount(""); setAll(false); setPixKey(""); setReviewing(false); onClose(); } },
    );
  }
  return (
    <Modal
      description={
        gateway.estimated
          ? `Saldo estimado: ${brl(gateway.available)} (cadastre a chave em Gateways para ver o real)`
          : `Saldo disponível na SnakePay: ${brl(gateway.available)}`
      }
      onClose={() => { setReviewing(false); onClose(); }}
      open={open}
      title={reviewing ? "Confira antes de enviar" : title ?? "Saque — SnakePay"}
    >
      <form className="space-y-4" onSubmit={submit}>
        {reviewing ? (
          <>
            <div className="rounded-2xl border border-warning/40 bg-warning/10 p-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-warning">O Pix vai para esta chave</p>
              <p className="mt-2 text-xs text-muted">Tipo: <b className="text-fg">{keyLabel}</b></p>
              <p className="mt-1 break-all font-mono text-lg font-semibold text-fg">{pixKey.trim()}</p>
              <p className="mt-2 text-[11px] text-muted">Um Pix enviado não pode ser cancelado. Valor: <b className="text-fg">{shown}</b>. A taxa de saque é a da SnakePay.</p>
            </div>
            <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line-soft p-3 text-sm text-fg-2">
              <input checked={checked} className="mt-0.5 size-5 shrink-0 accent-[var(--brand-c)]" onChange={(event) => setChecked(event.target.checked)} type="checkbox" />
              Conferi: a chave Pix e o valor estão corretos e a conta é de quem vai receber.
            </label>
          </>
        ) : (
          <>
            <label className="block">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Valor do saque</span>
              <span className="mt-1 flex items-center gap-2 rounded-xl border border-line bg-surface-inset px-3">
                <span className="text-sm text-muted">R$</span>
                <input
                  autoFocus
                  className="min-h-12 w-full min-w-0 flex-1 bg-transparent text-2xl font-semibold text-fg outline-none"
                  disabled={all}
                  inputMode="decimal"
                  onChange={(event) => setAmount(event.target.value)}
                  placeholder="0,00"
                  value={all ? maxText : amount}
                />
                <button
                  aria-pressed={all}
                  className={`shrink-0 rounded-lg px-3 py-2 text-xs font-semibold ${all ? "bg-brand text-white" : "bg-brand-soft text-accent"}`}
                  onClick={() => setAll((current) => !current)}
                  type="button"
                >
                  MAX
                </button>
              </span>
              <span className="mt-1 block text-[11px] text-muted">De {brl(gateway.min)} a R$ 100.000,00, ou MAX para sacar tudo o que a SnakePay tiver disponível.</span>
            </label>
            <div className="space-y-2">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Chave Pix de destino</span>
              <PixKeyField keyType={keyType} onKey={setPixKey} onType={setKeyType} pixKey={pixKey} />
            </div>
          </>
        )}
        {Boolean(request.error) && <p className="text-xs text-danger" role="alert">{errorText(request.error)}</p>}
        {reviewing ? (
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-secondary" disabled={request.isPending} onClick={() => setReviewing(false)} type="button">Voltar e corrigir</button>
            <button className="btn-primary" disabled={!checked || request.isPending} type="submit">{request.isPending ? "Enviando…" : "Confirmar e enviar"}</button>
          </div>
        ) : (
          <button className="btn-primary w-full" disabled={!valid} type="submit">Revisar saque</button>
        )}
      </form>
    </Modal>
  );
}

function AthenasWithdrawModal({ gateway, open, onClose, request, title }: {
  gateway: GatewayBalance;
  open: boolean;
  onClose: () => void;
  request: WithdrawSender;
  title?: string;
}) {
  const [amount, setAmount] = useState("");
  const [keyType, setKeyType] = useState("cpf");
  const [pixKey, setPixKey] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [checked, setChecked] = useState(false);
  const value = Number(amount.replace(/\./g, "").replace(",", "."));
  const valid =
    Number.isFinite(value) &&
    value >= gateway.min &&
    value <= gateway.withdrawable &&
    pixKey.trim().length > 3;
  const keyLabel = keyTypes.find((item) => item.value === keyType)?.label ?? keyType;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!reviewing) {
      setReviewing(true);
      setChecked(false);
      return;
    }
    if (!checked) return;
    request.mutate(
      { gateway: "atenaspay", amount: value.toFixed(2), pix_key_type: keyType, pix_key: pixKey.trim() },
      { onSuccess: () => { setAmount(""); setPixKey(""); setReviewing(false); onClose(); } },
    );
  }

  return (
    <Modal
      description={`Saldo disponível na subconta Atenas Pay: ${brl(gateway.available)}`}
      onClose={() => { setReviewing(false); onClose(); }}
      open={open}
      title={reviewing ? "Confira antes de enviar" : title ?? "Saque — Athenas Pay"}
    >
      <form className="space-y-4" onSubmit={submit}>
        {reviewing ? (
          <>
            <div className="rounded-2xl border border-warning/40 bg-warning/10 p-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-warning">O Pix vai para esta chave</p>
              <p className="mt-2 text-xs text-muted">Tipo: <b className="text-fg">{keyLabel}</b></p>
              <p className="mt-1 break-all font-mono text-lg font-semibold text-fg">{pixKey.trim()}</p>
              <p className="mt-2 text-[11px] text-muted">
                Valor: <b className="text-fg">{brl(value)}</b>. A Atenas Pay pode aplicar a tarifa de saque configurada na plataforma.
              </p>
            </div>
            <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line-soft p-3 text-sm text-fg-2">
              <input checked={checked} className="mt-0.5 size-5 shrink-0 accent-[var(--brand-c)]" onChange={(event) => setChecked(event.target.checked)} type="checkbox" />
              Conferi: a chave Pix e o valor estão corretos e a conta é de quem vai receber.
            </label>
          </>
        ) : (
          <>
            <label className="block">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Valor do saque</span>
              <span className="mt-1 flex items-center gap-2 rounded-xl border border-line bg-surface-inset px-3">
                <span className="text-sm text-muted">R$</span>
                <input
                  autoFocus
                  className="min-h-12 w-full min-w-0 flex-1 bg-transparent text-2xl font-semibold text-fg outline-none"
                  inputMode="decimal"
                  onChange={(event) => setAmount(event.target.value)}
                  placeholder="0,00"
                  value={amount}
                />
                <button
                  className="shrink-0 rounded-lg bg-brand-soft px-3 py-2 text-xs font-semibold text-accent"
                  onClick={() => setAmount(gateway.withdrawable.toFixed(2).replace(".", ","))}
                  type="button"
                >
                  MAX
                </button>
              </span>
              <span className="mt-1 block text-[11px] text-muted">
                Mínimo {brl(gateway.min)} · máximo atual {brl(gateway.withdrawable)} (saldo da subconta).
              </span>
            </label>
            <div className="space-y-2">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Chave Pix de destino</span>
              <PixKeyField keyType={keyType} onKey={setPixKey} onType={setKeyType} pixKey={pixKey} />
            </div>
          </>
        )}
        {Boolean(request.error) && <p className="text-xs text-danger" role="alert">{errorText(request.error)}</p>}
        {reviewing ? (
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-secondary" disabled={request.isPending} onClick={() => setReviewing(false)} type="button">Voltar e corrigir</button>
            <button className="btn-primary" disabled={!checked || request.isPending} type="submit">{request.isPending ? "Enviando…" : "Confirmar e enviar"}</button>
          </div>
        ) : (
          <button className="btn-primary w-full" disabled={!valid || request.isPending} type="submit">Revisar saque</button>
        )}
      </form>
    </Modal>
  );
}

function NexuspagWithdrawModal({ gateway, open, onClose, request, title }: {
  gateway: GatewayBalance;
  open: boolean;
  onClose: () => void;
  request: WithdrawSender;
  title?: string;
}) {
  const [amount, setAmount] = useState("");
  const [keyType, setKeyType] = useState("cpf");
  const [pixKey, setPixKey] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [checked, setChecked] = useState(false);
  const value = Number(amount.replace(/\./g, "").replace(",", "."));
  const valid =
    Number.isFinite(value) &&
    value >= gateway.min &&
    value <= gateway.withdrawable &&
    pixKey.trim().length > 3;
  const keyLabel = keyTypes.find((item) => item.value === keyType)?.label ?? keyType;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!reviewing) { setReviewing(true); setChecked(false); return; }
    if (!checked) return;
    request.mutate(
      { gateway: "nexuspag", amount: value.toFixed(2), pix_key_type: keyType, pix_key: pixKey.trim() },
      { onSuccess: () => { setAmount(""); setPixKey(""); setReviewing(false); onClose(); } },
    );
  }

  return (
    <Modal
      description={`Saldo disponível na NexusPag: ${brl(gateway.available)}`}
      onClose={() => { setReviewing(false); onClose(); }}
      open={open}
      title={reviewing ? "Confira antes de enviar" : title ?? "Saque — NexusPag"}
    >
      <form className="space-y-4" onSubmit={submit}>
        {reviewing ? (
          <>
            <div className="rounded-2xl border border-warning/40 bg-warning/10 p-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-warning">O Pix vai para esta chave</p>
              <p className="mt-2 text-xs text-muted">Tipo: <b className="text-fg">{keyLabel}</b></p>
              <p className="mt-1 break-all font-mono text-lg font-semibold text-fg">{pixKey.trim()}</p>
              <p className="mt-2 text-[11px] text-muted">
                Valor: <b className="text-fg">{brl(value)}</b>. A NexusPag pode aplicar tarifas de saque configuradas na plataforma.
              </p>
            </div>
            <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line-soft p-3 text-sm text-fg-2">
              <input checked={checked} className="mt-0.5 size-5 shrink-0 accent-[var(--brand-c)]" onChange={(event) => setChecked(event.target.checked)} type="checkbox" />
              Conferi: a chave Pix e o valor estão corretos e a conta é de quem vai receber.
            </label>
          </>
        ) : (
          <>
            <label className="block">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Valor do saque</span>
              <span className="mt-1 flex items-center gap-2 rounded-xl border border-line bg-surface-inset px-3">
                <span className="text-sm text-muted">R$</span>
                <input
                  autoFocus
                  className="min-h-12 w-full min-w-0 flex-1 bg-transparent text-2xl font-semibold text-fg outline-none"
                  inputMode="decimal"
                  onChange={(event) => setAmount(event.target.value)}
                  placeholder="0,00"
                  value={amount}
                />
                <button
                  className="shrink-0 rounded-lg bg-brand-soft px-3 py-2 text-xs font-semibold text-accent"
                  onClick={() => setAmount(gateway.withdrawable.toFixed(2).replace(".", ","))}
                  type="button"
                >
                  MAX
                </button>
              </span>
              <span className="mt-1 block text-[11px] text-muted">
                Mínimo {brl(gateway.min)} · máximo atual {brl(gateway.withdrawable)} (saldo da subconta).
              </span>
            </label>
            <div className="space-y-2">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Chave Pix de destino</span>
              <PixKeyField keyType={keyType} onKey={setPixKey} onType={setKeyType} pixKey={pixKey} />
            </div>
          </>
        )}
        {Boolean(request.error) && <p className="text-xs text-danger" role="alert">{errorText(request.error)}</p>}
        {reviewing ? (
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-secondary" disabled={request.isPending} onClick={() => setReviewing(false)} type="button">Voltar e corrigir</button>
            <button className="btn-primary" disabled={!checked || request.isPending} type="submit">{request.isPending ? "Enviando…" : "Confirmar e enviar"}</button>
          </div>
        ) : (
          <button className="btn-primary w-full" disabled={!valid || request.isPending} type="submit">Revisar saque</button>
        )}
      </form>
    </Modal>
  );
}

export function WithdrawalHistory({ items }: { items: Withdrawal[] }) {
  if (items.length === 0) return <p className="text-xs text-muted">Nenhum saque ainda.</p>;
  return (
    <ul className="divide-y divide-[color:var(--color-line-soft)]">
      {items.map((item) => {
        const info = statusInfo[item.status];
        const isPayment = item.kind === "payment";
        return (
          <li className="flex items-center justify-between gap-3 py-2.5 text-sm" key={item.id}>
            <span className="min-w-0">
              <span className="flex items-center gap-1.5">
                {isPayment ? <Send className="shrink-0 text-accent" size={12} /> : <ArrowDownToLine className="shrink-0 text-muted" size={12} />}
                <span className="font-semibold text-fg">{brl(item.amount)}</span>
                {isPayment && <span className="rounded-full bg-brand-soft px-1.5 py-0.5 text-[10px] font-medium text-accent">Pagamento</span>}
              </span>
              <span className="block truncate text-[11px] text-muted">
                {when(item.created_at)}
                {item.gateway && ` · ${GATEWAY_NAMES[item.gateway]}`}
                {item.fee != null && ` · taxa ${brl(item.fee)}`}
                {item.pix_key && ` · Pix ${item.pix_key}`}
                {item.e2e_id && ` · Comprovante (E2E) ${item.e2e_id}`}
                {item.note && ` · ${item.note}`}
              </span>
            </span>
            <span className="flex shrink-0 items-center gap-2">
              <span className={`flex items-center gap-1 text-xs font-medium ${info.tone}`}>
                <info.Icon size={14} /> {info.label}
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

type PixReceiveResult = {
  gateway: string;
  transaction_id: string;
  amount: number;
  copy_paste: string | null;
  qr_code_base64: string | null;
  expires_at: string | null;
};

function ReceivePixModal({ gateways, open, onClose }: { gateways: GatewayBalance[]; open: boolean; onClose: () => void }) {
  const [gateway, setGateway] = useState<"smokepay" | "snakepay" | "atenaspay">("smokepay");
  const [amount, setAmount] = useState("");
  const [result, setResult] = useState<PixReceiveResult | null>(null);
  const [copied, setCopied] = useState(false);

  const generate = useMutation({
    mutationFn: (body: { amount: string; gateway: string }) =>
      apiRequest<PixReceiveResult>("/api/wallet/pix-receive", { method: "POST", body }),
    onSuccess: (data) => setResult(data),
  });

  const value = Number(amount.replace(/\./g, "").replace(",", "."));
  const valid = Number.isFinite(value) && value >= 1;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    generate.mutate({ amount: value.toFixed(2), gateway });
  };

  const handleCopy = () => {
    if (!result?.copy_paste) return;
    void navigator.clipboard?.writeText(result.copy_paste).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  const handleClose = () => {
    setResult(null);
    setAmount("");
    generate.reset();
    onClose();
  };

  const availableGateways = gateways.filter((g) => g.gateway !== "snakepay" || g.ready);
  const gatewayName = GATEWAY_NAMES[gateway];

  return (
    <Modal onClose={handleClose} open={open} title={result ? "QR Code PIX gerado" : "Receber via PIX"}>
      {result ? (
        <div className="space-y-4">
          <p className="text-sm text-fg-2">
            QR Code de <strong className="text-fg">{brl(result.amount)}</strong> gerado na{" "}
            <strong className="text-fg">{GATEWAY_NAMES[result.gateway as keyof typeof GATEWAY_NAMES] ?? result.gateway}</strong>.
            Válido por 30 minutos.
          </p>
          {result.qr_code_base64 && (
            <div className="flex justify-center rounded-2xl border border-line bg-white p-4">
              <img
                alt="QR Code PIX"
                className="size-48"
                src={`data:image/png;base64,${result.qr_code_base64}`}
              />
            </div>
          )}
          {result.copy_paste && (
            <div className="space-y-2">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">PIX Copia e Cola</p>
              <div className="rounded-xl border border-line bg-surface-inset p-3">
                <p className="break-all font-mono text-xs text-fg-2">{result.copy_paste}</p>
              </div>
              <button
                className="flex h-10 w-full items-center justify-center gap-2 rounded-lg border border-line bg-surface px-4 text-sm font-medium text-fg-2 hover:text-fg"
                onClick={handleCopy}
                type="button"
              >
                <Copy size={15} /> {copied ? "Copiado!" : "Copiar código PIX"}
              </button>
            </div>
          )}
          <button className="btn-secondary w-full" onClick={() => { setResult(null); setAmount(""); generate.reset(); }} type="button">
            Gerar outro QR Code
          </button>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={handleSubmit}>
          {availableGateways.length > 1 && (
            <div className="space-y-2">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Gateway</p>
              <div className="grid gap-2 sm:grid-cols-3">
                {availableGateways.map((item) => (
                  <button
                    className={`flex items-center gap-2 rounded-xl border p-3 text-sm font-medium transition ${gateway === item.gateway ? "border-brand bg-brand-soft text-fg" : "border-line text-fg-2 hover:border-brand"}`}
                    key={item.gateway}
                    onClick={() => setGateway(item.gateway)}
                    type="button"
                  >
                    <img alt="" className="size-6 rounded-md" src={`/gateways/${item.gateway}.png`} />
                    {GATEWAY_NAMES[item.gateway]}
                  </button>
                ))}
              </div>
            </div>
          )}
          <label className="block">
            <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Valor a receber</span>
            <span className="mt-1 flex items-center gap-2 rounded-xl border border-line bg-surface-inset px-3">
              <span className="text-sm text-muted">R$</span>
              <input
                autoFocus
                className="min-h-12 w-full min-w-0 flex-1 bg-transparent text-2xl font-semibold text-fg outline-none"
                inputMode="decimal"
                onChange={(event) => setAmount(event.target.value)}
                placeholder="0,00"
                value={amount}
              />
            </span>
            <span className="mt-1 block text-[11px] text-muted">O Pix entra na sua subconta {gatewayName}.</span>
          </label>
          {Boolean(generate.error) && (
            <p className="text-xs text-danger" role="alert">
              {generate.error instanceof ApiError ? generate.error.message : "Não foi possível gerar o QR Code."}
            </p>
          )}
          <button className="btn-primary w-full" disabled={!valid || generate.isPending} type="submit">
            <QrCode size={16} /> {generate.isPending ? "Gerando…" : "Gerar QR Code PIX"}
          </button>
        </form>
      )}
    </Modal>
  );
}

/** Pay any PIX key from the wallet balance — like a bank transfer. */
function PayPixModal({ wallet, open, onClose }: { wallet: Wallet; open: boolean; onClose: () => void }) {
  const { pay } = useWalletMutations();
  const [picked, setPicked] = useState<GatewayBalance | null>(null);
  const close = () => { setPicked(null); onClose(); };
  if (picked) return <PayPixFormModal gateway={picked} onClose={close} open={open} request={pay} />;
  return (
    <GatewayChooser
      gateways={wallet.gateways ?? []}
      onClose={close}
      onPick={setPicked}
      open={open}
      title="De qual carteira você quer pagar?"
    />
  );
}

// --- PIX QR helpers ---

function emvField(payload: string, id: string): string | null {
  let pos = 0;
  while (pos + 4 <= payload.length) {
    const fid = payload.slice(pos, pos + 2);
    const len = parseInt(payload.slice(pos + 2, pos + 4), 10);
    if (isNaN(len)) break;
    const val = payload.slice(pos + 4, pos + 4 + len);
    if (fid === id) return val;
    pos += 4 + len;
  }
  return null;
}

function detectPixKeyType(key: string): string {
  if (/^\+55\d{10,11}$/.test(key)) return "phone";
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(key)) return "email";
  const digits = key.replace(/\D/g, "");
  if (digits.length === 14) return "cnpj";
  if (digits.length === 11) return "cpf";
  return "random";
}

function parsePixQr(raw: string): { keyType: string; pixKey: string } | null {
  const mai = emvField(raw, "26");
  if (!mai) return null;
  const key = emvField(mai, "01");
  if (!key || key.length < 3) return null;
  return { keyType: detectPixKeyType(key), pixKey: key };
}

async function readQrFromFile(file: File): Promise<string | null> {
  if (!("BarcodeDetector" in window)) return null;
  try {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const bd = new (window as any).BarcodeDetector({ formats: ["qr_code"] });
    const bmp = await createImageBitmap(file);
    const results: { rawValue: string }[] = await bd.detect(bmp);
    return results[0]?.rawValue ?? null;
  } catch {
    return null;
  }
}

// --- end PIX QR helpers ---

function PayPixFormModal({ gateway, open, onClose, request }: {
  gateway: GatewayBalance;
  open: boolean;
  onClose: () => void;
  request: { mutate: (body: { amount: string; gateway: string; pix_key_type: string; pix_key: string; note?: string }, options: { onSuccess: () => void }) => void; error: unknown; isPending: boolean };
}) {
  const [amount, setAmount] = useState("");
  const [keyType, setKeyType] = useState("cpf");
  const [pixKey, setPixKey] = useState("");
  const [note, setNote] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [checked, setChecked] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const qrInputRef = useRef<HTMLInputElement>(null);
  const value = Number(amount.replace(/\./g, "").replace(",", "."));
  const valid = Number.isFinite(value) && value > 0 && value <= gateway.withdrawable && pixKey.trim().length > 3;
  const keyLabel = keyTypes.find((item) => item.value === keyType)?.label ?? keyType;
  const canScan = "BarcodeDetector" in window;

  async function handleQrFile(file: File | null | undefined) {
    if (!file) return;
    setScanError(null);
    setScanning(true);
    try {
      const raw = await readQrFromFile(file);
      if (!raw) { setScanError("Não foi possível ler o QR Code. Tente uma foto mais nítida."); return; }
      const parsed = parsePixQr(raw);
      if (!parsed) { setScanError("QR Code lido, mas não é um Pix estático válido."); return; }
      setKeyType(parsed.keyType);
      setPixKey(parsed.pixKey);
    } finally {
      setScanning(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!reviewing) { setReviewing(true); setChecked(false); return; }
    if (!checked) return;
    request.mutate(
      { gateway: gateway.gateway, amount: value.toFixed(2), pix_key_type: keyType, pix_key: pixKey.trim(), note: note.trim() || undefined },
      { onSuccess: () => { setAmount(""); setPixKey(""); setNote(""); setReviewing(false); onClose(); } },
    );
  }

  const close = () => { setReviewing(false); onClose(); };
  const feeText = gateway.fee !== null ? ` · taxa ${brl(gateway.fee)}` : "";

  return (
    <Modal
      description={`Saldo disponível: ${brl(gateway.available)}${gateway.estimated ? " (estimado)" : ""}`}
      onClose={close}
      open={open}
      title={reviewing ? "Confira antes de enviar" : `Pagar via PIX — ${GATEWAY_NAMES[gateway.gateway]}`}
    >
      <form className="space-y-4" onSubmit={submit}>
        {reviewing ? (
          <>
            <div className="rounded-2xl border border-warning/40 bg-warning/10 p-4">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-warning">O Pix vai para esta chave</p>
              <p className="mt-2 text-xs text-muted">Tipo: <b className="text-fg">{keyLabel}</b></p>
              <p className="mt-1 break-all font-mono text-lg font-semibold text-fg">{pixKey.trim()}</p>
              <p className="mt-2 text-[11px] text-muted">
                Confira número por número. Um Pix enviado não pode ser cancelado; se a chave estiver errada, o dinheiro vai para quem for dono dela.
              </p>
            </div>
            <dl className="space-y-1 rounded-xl border border-line-soft bg-surface-inset p-3 text-sm">
              <div className="flex justify-between"><dt className="text-muted">Valor do pagamento</dt><dd className="font-semibold text-success">{brl(value)}</dd></div>
              {gateway.fee !== null && gateway.fee > 0 && (
                <div className="flex justify-between"><dt className="text-muted">Taxa</dt><dd className="font-semibold text-warning">+ {brl(gateway.fee)}</dd></div>
              )}
              {note.trim() && <div className="flex justify-between gap-4"><dt className="shrink-0 text-muted">Descrição</dt><dd className="text-right font-medium text-fg">{note.trim()}</dd></div>}
            </dl>
            <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line-soft p-3 text-sm text-fg-2">
              <input checked={checked} className="mt-0.5 size-5 shrink-0 accent-[var(--brand-c)]" onChange={(event) => setChecked(event.target.checked)} type="checkbox" />
              Conferi: a chave Pix e o valor estão corretos e a conta é de quem vai receber.
            </label>
            {Boolean(request.error) && <p className="text-xs text-danger" role="alert">{errorText(request.error)}</p>}
            <div className="grid grid-cols-2 gap-2">
              <button className="btn-secondary" disabled={request.isPending} onClick={() => setReviewing(false)} type="button">Voltar e corrigir</button>
              <button className="btn-primary" disabled={!checked || request.isPending} type="submit">{request.isPending ? "Enviando…" : "Confirmar e pagar"}</button>
            </div>
          </>
        ) : (
          <>
            <label className="block">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Valor do pagamento</span>
              <span className="mt-1 flex items-center gap-2 rounded-xl border border-line bg-surface-inset px-3">
                <span className="text-sm text-muted">R$</span>
                <input
                  autoFocus
                  className="min-h-12 w-full min-w-0 flex-1 bg-transparent text-2xl font-semibold text-fg outline-none"
                  inputMode="decimal"
                  onChange={(event) => setAmount(event.target.value)}
                  placeholder="0,00"
                  value={amount}
                />
              </span>
              <span className="mt-1 block text-[11px] text-muted">
                Saldo disponível {brl(gateway.withdrawable)}{feeText}
              </span>
            </label>
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Chave Pix de destino</span>
                {canScan && (
                  <button
                    aria-label="Ler QR Code"
                    className="flex items-center gap-1.5 rounded-lg px-2 py-1 text-[11px] font-medium text-brand hover:bg-brand/10 disabled:opacity-50"
                    disabled={scanning}
                    onClick={() => { setScanError(null); qrInputRef.current?.click(); }}
                    type="button"
                  >
                    <QrCode size={13} />
                    {scanning ? "Lendo…" : "Ler QR Code"}
                  </button>
                )}
              </div>
              <input
                accept="image/*"
                capture="environment"
                className="hidden"
                onChange={(e) => void handleQrFile(e.target.files?.[0])}
                ref={qrInputRef}
                type="file"
              />
              {scanError && <p className="text-xs text-danger">{scanError}</p>}
              <PixKeyField keyType={keyType} onKey={setPixKey} onType={setKeyType} pixKey={pixKey} />
            </div>
            <label className="block">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Descrição (opcional)</span>
              <input
                className="field mt-1"
                maxLength={240}
                onChange={(event) => setNote(event.target.value)}
                placeholder="Ex.: pagamento fornecedor, comissão…"
                value={note}
              />
            </label>
            {Boolean(request.error) && <p className="text-xs text-danger" role="alert">{errorText(request.error)}</p>}
            <button className="btn-primary w-full" disabled={!valid || request.isPending} type="submit">
              <Send size={15} /> Revisar pagamento
            </button>
            <p className="text-center text-[11px] text-muted">Na próxima tela você confere a chave Pix antes de enviar.</p>
          </>
        )}
      </form>
    </Modal>
  );
}

export function WalletPage() {
  const wallet = useWallet();
  const [open, setOpen] = useState(false);
  const [receiveOpen, setReceiveOpen] = useState(false);
  const [payOpen, setPayOpen] = useState(false);
  const [salesOpen, setSalesOpen] = useState(false);
  const [period, setPeriod] = useState<MetricsPeriod>({ period: "today", start: todayInput(), end: todayInput() });
  const numbers = useWalletPeriod(period);
  if (wallet.isLoading) return <LoadingState label="Carregando carteira" />;
  if (wallet.error) return <ErrorState message={errorText(wallet.error)} onRetry={() => void wallet.refetch()} />;
  const data = wallet.data!;
  const fee = data.withdraw_fee ?? 0;
  const partner = Boolean(data.is_partner);
  // Just these: each bot's revenue, what can be withdrawn, what already was, commissions
  // and (Super Admin) what the per-sale Flash fee brought in.
  // Every gateway's balance together; the "Sacar" pop-up splits it again, one card per gateway.
  const gateways = data.gateways ?? [];
  // What is in the wallet now: every gateway's balance together (SmokePay and Athenas are
  // read from the gateway; SnakePay has no balance API, so its part is what it received
  // minus what was withdrawn). The "Sacar" pop-up splits it again, one card per gateway.
  const available = gateways.length ? gateways.reduce((sum, item) => sum + item.available, 0) : data.available;
  // The "Sacar" pop-up handles each gateway on its own, so allow it whenever any has a balance.
  const canWithdraw = gateways.length ? gateways.some((item) => item.available > 0) : data.available > 0;
  const perGateway = gateways
    .map((item) => `${GATEWAY_NAMES[item.gateway]} ${brl(item.available)}${item.estimated ? (item.gateway === "snakepay" ? " (calculado)" : " (estimado)") : ""}`)
    .join(" · ");
  const n = numbers.data;
  const money = (value: number | undefined) => (value === undefined ? "…" : brl(value));
  const label = n?.period_label ?? "";
  // Now: the balance and what was already withdrawn. Below, the period filter's cards.
  const balanceCards: [string, string, string?, string?][] = [
    [partner ? "Disponível para saque" : "Disponível para sacar", brl(available), "text-success", perGateway || `Taxa por saque ${brl(fee)}`],
    ["Já sacado", brl(data.withdrawn)],
  ];
  const faturamentoTitle = partner ? "Faturamento" : "Faturamento Flash";
  const faturamentoHint = n && n.commissions > 0 ? `Vendas ${brl(n.flash_sales)} + comissões ${brl(n.commissions)}` : `Vendas no Flash · ${label}`;
  const otherPeriodCards: [string, string, string?, string?][] = [
    ...(!partner || (n?.shark_revenue ?? 0) > 0
      ? [["Faturamento Shark", money(n?.shark_revenue), "text-fg", `Vendas na SharkBot · ${label}`] as [string, string, string, string]]
      : []),
    ...(!partner ? [["Comissões recebidas", money(n?.commissions), "text-success", `Dos sócios (todas as gateways) · ${label}`] as [string, string, string, string]] : []),
    ...(n?.fees !== undefined
      ? [["Arrecadado com o Flash", money(n.fees), "text-success", `Taxa por venda · ${n.fees_count ?? 0} venda(s) · ${label}`] as [string, string, string, string]]
      : []),
  ];
  const renderCards = (items: [string, string, string?, string?][]) => (
    <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
      {items.map(([title, value, tone, hint]) => (
        <div className="glass-panel min-w-0 px-4 py-3" key={title}>
          <dt className="truncate text-[11px] text-muted">{title}</dt>
          <dd className={`mt-1 truncate text-xl font-semibold ${tone ?? "text-fg"}`}>{value}</dd>
          {hint && <dd className="mt-0.5 text-[10px] leading-tight text-muted">{hint}</dd>}
        </div>
      ))}
    </dl>
  );
  return (
    <div className="mx-auto max-w-[1100px] space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-fg sm:text-3xl">
            <WalletIcon className="text-accent" size={26} /> Carteira
          </h1>
        </div>
        <div className="flex gap-2">
          <button className="btn-secondary" disabled={gateways.length === 0} onClick={() => setReceiveOpen(true)} type="button">
            <ArrowUpToLine size={16} /> Receber via PIX
          </button>
          <button className="btn-secondary" disabled={Boolean(data.withdrawals_blocked) || !canWithdraw} onClick={() => setPayOpen(true)} type="button">
            <Send size={16} /> Pagar via PIX
          </button>
          <button className="btn-primary" disabled={Boolean(data.withdrawals_blocked) || !canWithdraw} onClick={() => setOpen(true)} type="button">
            <ArrowDownToLine size={16} /> Sacar
          </button>
        </div>
      </header>
      {data.withdrawals_blocked && (
        <p className="rounded-xl border border-warning/40 bg-warning-soft px-3 py-2 text-sm text-warning">
          Os saques da sua conta estão bloqueados pelo administrador. Fale com ele para liberar.
        </p>
      )}

      {renderCards(balanceCards)}
      <section className="space-y-2">
        <PeriodFilter onChange={setPeriod} value={period} />
        {numbers.error ? (
          <p className="text-sm text-danger">Não foi possível carregar os números do período.</p>
        ) : (
          <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <div className="glass-panel min-w-0 px-4 py-3">
              <dt className="flex items-center justify-between text-[11px] text-muted">
                <span className="truncate">{faturamentoTitle}</span>
                <button className="ml-1 grid size-7 shrink-0 place-items-center rounded-md hover:bg-well touch-manipulation" onClick={() => setSalesOpen(true)} title="Ver vendas do período" type="button">
                  <Plus size={12} />
                </button>
              </dt>
              <dd className="mt-1 truncate text-xl font-semibold text-fg">{money(n?.flash_revenue)}</dd>
              {faturamentoHint && <dd className="mt-0.5 text-[10px] leading-tight text-muted">{faturamentoHint}</dd>}
            </div>
            {otherPeriodCards.map(([title, value, tone, hint]) => (
              <div className="glass-panel min-w-0 px-4 py-3" key={title}>
                <dt className="truncate text-[11px] text-muted">{title}</dt>
                <dd className={`mt-1 truncate text-xl font-semibold ${tone ?? "text-fg"}`}>{value}</dd>
                {hint && <dd className="mt-0.5 text-[10px] leading-tight text-muted">{hint}</dd>}
              </div>
            ))}
          </dl>
        )}
        {salesOpen && <PeriodSalesModal onClose={() => setSalesOpen(false)} period={period} />}
      </section>
      {!partner && <p className="text-[11px] text-muted">
        {data.balance_source === "smokepay" ? "Saldo lido agora da SmokePay" : "Saldo estimado (SmokePay indisponível)"}
        {data.shop_ref ? ` · subconta ${data.shop_ref}` : " · carteira principal"}. Ganho total no Flash (já sem taxas e comissões): {brl(data.earned)}
        {data.commissions_received > 0 && ` · inclui ${brl(data.commissions_received)} de comissões dos sócios`}.
      </p>}

      <section className="glass-panel space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-base font-semibold text-fg"><Trophy className="text-warning" size={17} /> Metas de faturamento</h3>
          <span className="text-xs text-muted">
            Próxima: {compact(data.goal.target)} · {data.goal.percent.toLocaleString("pt-BR")}%
          </span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-well">
          <div className="h-full rounded-full bg-success" style={{ width: `${Math.min(100, data.goal.percent)}%` }} />
        </div>
        <AwardsCarousel goals={data.goal.goals} revenue={data.total_flash_revenue ?? data.month_flash_revenue ?? 0} />
      </section>

      <section className="glass-panel space-y-2 p-4">
        <h3 className="text-base font-semibold text-fg">Histórico de saques e pagamentos</h3>
        {data.withdrawals.length === 0 ? <EmptyState message="Nenhum saque ou pagamento ainda." /> : <WithdrawalHistory items={data.withdrawals} />}
      </section>

      <OwnWithdrawModal onClose={() => setOpen(false)} open={open} wallet={data} />
      <ReceivePixModal gateways={gateways} onClose={() => setReceiveOpen(false)} open={receiveOpen} />
      <PayPixModal onClose={() => setPayOpen(false)} open={payOpen} wallet={data} />
    </div>
  );
}
