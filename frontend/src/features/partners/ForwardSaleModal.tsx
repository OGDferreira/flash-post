import { useState } from "react";
import { ArrowRight, ChevronDown, Loader2, SendHorizonal } from "lucide-react";
import { Modal } from "@/components/ui/Modal";
import { brl } from "./api";
import {
  useForwardAffiliates,
  useForwardPendingSales,
  useForwardSale,
  type PendingSale,
  type ForwardAffiliate,
} from "./forwardApi";
import { LoadingState, ErrorState, EmptyState } from "@/components/PageState";

function formatDate(iso: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" });
}

type Step = "pick-sale" | "pick-affiliate";

export function ForwardSaleModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [step, setStep] = useState<Step>("pick-sale");
  const [selectedSale, setSelectedSale] = useState<PendingSale | null>(null);
  const [selectedAffiliate, setSelectedAffiliate] = useState<ForwardAffiliate | null>(null);
  const [done, setDone] = useState<{ affiliateName: string; amount: number; affiliateNet: number } | null>(null);

  const sales = useForwardPendingSales();
  const affiliates = useForwardAffiliates();
  const forward = useForwardSale();

  function reset() {
    setStep("pick-sale");
    setSelectedSale(null);
    setSelectedAffiliate(null);
    setDone(null);
  }

  function handleClose() {
    reset();
    onClose();
  }

  async function handleForward() {
    if (!selectedSale || !selectedAffiliate) return;
    const result = await forward.mutateAsync({
      order_id: selectedSale.id,
      affiliate_user_id: selectedAffiliate.id,
    });
    setDone({
      affiliateName: selectedAffiliate.name,
      amount: result.amount,
      affiliateNet: result.affiliate_net,
    });
  }

  if (done) {
    return (
      <Modal open={open} title="Venda encaminhada" onClose={handleClose}
        footer={
          <button onClick={handleClose} className="w-full rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-white">
            Fechar
          </button>
        }
      >
        <div className="space-y-3 py-2 text-center">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-success/15 text-success">
            <SendHorizonal size={28} />
          </div>
          <p className="text-base font-semibold text-fg">
            Venda de {brl(done.amount)} encaminhada para {done.affiliateName}!
          </p>
          <p className="text-sm text-muted">
            {done.affiliateName} recebeu a notificação e verá{" "}
            <span className="font-medium text-fg">{brl(done.affiliateNet)}</span> na carteira.
          </p>
        </div>
      </Modal>
    );
  }

  return (
    <Modal
      open={open}
      title={step === "pick-sale" ? "Escolher venda" : "Escolher sócio"}
      description={
        step === "pick-sale"
          ? "Selecione uma venda da sua operação para encaminhar a um sócio."
          : selectedSale
          ? `Venda de ${brl(selectedSale.amount)} — ${selectedSale.offer_name}`
          : undefined
      }
      onClose={handleClose}
      busy={forward.isPending}
      footer={
        step === "pick-affiliate" && selectedSale && selectedAffiliate ? (
          <button
            onClick={() => void handleForward()}
            disabled={forward.isPending}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-60"
          >
            {forward.isPending ? <Loader2 size={16} className="animate-spin" /> : <SendHorizonal size={16} />}
            Encaminhar para {selectedAffiliate.name}
          </button>
        ) : step === "pick-affiliate" && selectedSale ? (
          <p className="text-center text-xs text-muted">Selecione um sócio acima para confirmar.</p>
        ) : null
      }
    >
      {step === "pick-sale" && (
        <div className="space-y-2">
          {sales.isLoading && <LoadingState label="Carregando vendas" />}
          {sales.error && <ErrorState message="Não foi possível carregar as vendas." onRetry={() => void sales.refetch()} />}
          {sales.data?.sales.length === 0 && (
            <EmptyState message="Não há vendas disponíveis para encaminhar." />
          )}
          {sales.data?.sales.map((sale) => (
            <button
              key={sale.id}
              onClick={() => { setSelectedSale(sale); setStep("pick-affiliate"); }}
              className="flex w-full items-center justify-between rounded-xl border border-line-soft bg-surface px-4 py-3 text-left transition-colors hover:bg-surface-hover"
            >
              <div>
                <p className="text-sm font-medium text-fg">{sale.offer_name}</p>
                <p className="mt-0.5 text-xs text-muted">{formatDate(sale.paid_at)}</p>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-success">{brl(sale.amount)}</span>
                <ChevronDown size={14} className="rotate-[-90deg] text-muted" />
              </div>
            </button>
          ))}
        </div>
      )}

      {step === "pick-affiliate" && (
        <div className="space-y-3">
          <button
            onClick={() => { setSelectedAffiliate(null); setStep("pick-sale"); }}
            className="flex items-center gap-1 text-xs text-muted hover:text-fg"
          >
            <ChevronDown size={12} className="rotate-90" />
            Voltar
          </button>

          {affiliates.isLoading && <LoadingState label="Carregando sócios" />}
          {affiliates.error && <ErrorState message="Não foi possível carregar os sócios." onRetry={() => void affiliates.refetch()} />}
          {affiliates.data?.affiliates.length === 0 && (
            <EmptyState message="Você não possui sócios ativos." />
          )}

          {affiliates.data?.affiliates.map((affiliate) => {
            const affiliateNet = selectedSale
              ? (selectedSale.amount * affiliate.percent) / 100
              : 0;
            const isSelected = selectedAffiliate?.id === affiliate.id;
            return (
              <button
                key={affiliate.id}
                onClick={() => setSelectedAffiliate(isSelected ? null : affiliate)}
                className={`flex w-full items-center justify-between rounded-xl border px-4 py-3 text-left transition-all ${
                  isSelected
                    ? "border-accent bg-accent/10"
                    : "border-line-soft bg-surface hover:bg-surface-hover"
                }`}
              >
                <div>
                  <p className="text-sm font-medium text-fg">{affiliate.name}</p>
                  <p className="mt-0.5 text-xs text-muted">{affiliate.percent}% de comissão</p>
                </div>
                <div className="text-right">
                  <p className="text-xs text-muted">Sócio recebe</p>
                  <p className="text-sm font-semibold text-success">{brl(affiliateNet)}</p>
                </div>
              </button>
            );
          })}

          {selectedSale && selectedAffiliate && (
            <div className="mt-2 rounded-xl border border-line-soft bg-surface-inset px-4 py-3">
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted">Faturamento registrado</span>
                <span className="font-semibold text-fg">{brl(selectedSale.amount)}</span>
              </div>
              <div className="mt-1 flex items-center justify-between text-sm">
                <span className="text-muted">Valor creditado ao sócio</span>
                <span className="font-semibold text-success">
                  {brl((selectedSale.amount * selectedAffiliate.percent) / 100)}
                </span>
              </div>
              <div className="mt-1 flex items-center justify-between text-sm">
                <span className="text-muted">Sua comissão</span>
                <span className="font-semibold text-fg">
                  {brl(selectedSale.amount - (selectedSale.amount * selectedAffiliate.percent) / 100)}
                </span>
              </div>
            </div>
          )}

          {forward.error && (
            <p className="rounded-lg bg-error/10 px-3 py-2 text-xs text-error">
              {(forward.error as { detail?: string }).detail ?? "Erro ao encaminhar venda."}
            </p>
          )}
        </div>
      )}
    </Modal>
  );
}
