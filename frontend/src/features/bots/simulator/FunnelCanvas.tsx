/**
 * FunnelCanvas — visual mind-map / flow diagram of the funnel stages.
 * Shows each stage as a card connected by arrows. Clicking navigates to that
 * section in the editor. "+" buttons add upsell / downsell / orderbump steps.
 */
import { Plus, X, ArrowDown, ArrowRight } from "lucide-react";
import type { FlowDefinition } from "../types";

type Section = {
  id: string;
  label: string;
  emoji: string;
  badge?: string | number;
  color: string; // tailwind bg class
  onClick?: () => void;
  onAdd?: () => void;
  addLabel?: string;
};

function CanvasCard({ section, onClick, onAdd, addLabel }: { section: Section; onClick?: () => void; onAdd?: () => void; addLabel?: string }) {
  return (
    <div className="flex flex-col items-center gap-1">
      <button
        className={`group relative min-w-[120px] max-w-[160px] rounded-2xl border border-white/10 ${section.color} p-3 text-center transition-all hover:scale-105 hover:shadow-lg active:scale-100`}
        onClick={onClick}
        type="button"
      >
        <span className="block text-2xl">{section.emoji}</span>
        <span className="mt-1 block text-[12px] font-semibold text-white leading-tight">{section.label}</span>
        {section.badge !== undefined && (
          <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-white/20 px-1 text-[10px] font-bold text-white">
            {section.badge}
          </span>
        )}
      </button>
      {onAdd && (
        <button
          className="inline-flex items-center gap-1 rounded-xl border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] text-white/60 transition-colors hover:bg-white/10 hover:text-white"
          onClick={onAdd}
          type="button"
        >
          <Plus size={11} /> {addLabel ?? "Adicionar"}
        </button>
      )}
    </div>
  );
}

function Arrow({ horizontal = false }: { horizontal?: boolean }) {
  if (horizontal) {
    return (
      <div className="flex items-center px-1 text-white/30">
        <ArrowRight size={18} />
      </div>
    );
  }
  return (
    <div className="flex justify-center py-0.5 text-white/30">
      <ArrowDown size={18} />
    </div>
  );
}

function BranchRow({ children }: { children: React.ReactNode }) {
  return <div className="flex items-start gap-3">{children}</div>;
}

export function FunnelCanvas({
  flow,
  onNavigate,
  onAddUpsell,
  onAddDownsell,
  onAddBump,
  onClose,
}: {
  flow: FlowDefinition;
  onNavigate: (sectionId: string) => void;
  onAddUpsell: () => void;
  onAddDownsell: () => void;
  onAddBump: () => void;
  onClose: () => void;
}) {
  const hasIntl = flow.international?.enabled;
  const hasBump = Boolean(flow.order_bump) || flow.plans.some((p) => p.bump_mode !== "default" && p.bump_mode !== "off" && p.order_bump);
  const upsellCount = flow.upsells.length;
  const downsellCount = (flow.downsells?.length ?? 0) + (flow.downsells_no_pix?.length ?? 0);

  return (
    <div className="fixed inset-0 z-[95] flex flex-col overflow-hidden bg-[#0d1117]">
      {/* Header */}
      <header className="flex items-center gap-3 border-b border-white/10 bg-[#161b22] px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-white">Canvas do funil</p>
          <p className="text-[11px] text-white/50">Mapa visual das etapas · clique em um bloco para editar</p>
        </div>
        <button
          aria-label="Fechar canvas"
          className="grid size-9 place-items-center rounded-full text-white/60 hover:bg-white/10 hover:text-white"
          onClick={onClose}
          type="button"
        >
          <X size={18} />
        </button>
      </header>

      {/* Canvas area */}
      <div className="flex-1 overflow-auto overscroll-contain p-6">
        <div className="mx-auto flex max-w-3xl flex-col items-center gap-0">

          {/* Row 1: Bots + Internacional */}
          <BranchRow>
            <CanvasCard
              section={{ id: "bots", label: "Bots", emoji: "🤖", color: "bg-[#1f2d3d]" }}
              onClick={() => onNavigate("bots")}
            />
            {hasIntl && (
              <>
                <Arrow horizontal />
                <CanvasCard
                  section={{ id: "international", label: "Vendas Internacionais", emoji: "🌍", color: "bg-[#1a2a1a]" }}
                  onClick={() => onNavigate("international")}
                />
              </>
            )}
          </BranchRow>

          <Arrow />

          {/* Row 2: Boas-vindas */}
          <CanvasCard
            section={{ id: "welcome", label: "Boas-vindas", emoji: "👋", color: "bg-[#1e1b4b]" }}
            onClick={() => onNavigate("welcome")}
          />

          <Arrow />

          {/* Row 3: Oferta */}
          <CanvasCard
            section={{ id: "plans", label: "Oferta & Planos", emoji: "🏷️", badge: flow.plans.length, color: "bg-[#1a2744]" }}
            onClick={() => onNavigate("plans")}
          />

          <Arrow />

          {/* Row 4: Order Bump (optional) */}
          {hasBump ? (
            <>
              <CanvasCard
                section={{ id: "bump", label: "Order Bump", emoji: "🛒", color: "bg-[#2a1f1a]" }}
                onClick={() => onNavigate("bump")}
              />
              <Arrow />
            </>
          ) : (
            <div className="flex justify-center py-1">
              <button
                className="inline-flex items-center gap-1 rounded-xl border border-dashed border-white/15 bg-transparent px-3 py-1.5 text-[11px] text-white/40 transition-colors hover:border-white/30 hover:text-white/60"
                onClick={onAddBump}
                type="button"
              >
                <Plus size={11} /> Adicionar Order Bump
              </button>
            </div>
          )}

          {/* Row 5: Pagamento */}
          <CanvasCard
            section={{ id: "payment", label: "Pagamento / Pix", emoji: "💳", color: "bg-[#1a2a1a]" }}
            onClick={() => onNavigate("payment")}
          />

          <Arrow />

          {/* Row 6: Paid → Upsells + Downsells (branches) */}
          <div className="flex items-start gap-6">
            {/* Left branch: Upsells */}
            <div className="flex flex-col items-center gap-1">
              <p className="text-[10px] uppercase tracking-wider text-white/40">Pagou</p>
              <CanvasCard
                section={{
                  id: "upsell",
                  label: "Upsells",
                  emoji: "📈",
                  badge: upsellCount || undefined,
                  color: "bg-[#1a2a1a]",
                }}
                onClick={() => onNavigate("upsell")}
                onAdd={onAddUpsell}
                addLabel="Novo upsell"
              />
            </div>

            {/* Separator */}
            <div className="mt-6 flex h-16 items-center">
              <div className="h-px w-6 bg-white/20" />
            </div>

            {/* Right branch: Downsells */}
            <div className="flex flex-col items-center gap-1">
              <p className="text-[10px] uppercase tracking-wider text-white/40">Não pagou</p>
              <CanvasCard
                section={{
                  id: "downsell",
                  label: "Downsells",
                  emoji: "📉",
                  badge: downsellCount || undefined,
                  color: "bg-[#2a1a1a]",
                }}
                onClick={() => onNavigate("downsell")}
                onAdd={onAddDownsell}
                addLabel="Novo downsell"
              />
            </div>
          </div>

          {/* Extra sections */}
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            {[
              { id: "previews", label: "Prévias", emoji: "👁️", enabled: flow.previews?.enabled },
              { id: "group_preview", label: "Prévia de grupo", emoji: "👥", enabled: flow.group_preview?.enabled },
              { id: "mimo", label: "Mimo", emoji: "🎁", enabled: flow.mimo?.enabled },
              { id: "smart_replies", label: "Respostas no DM", emoji: "💬", enabled: Boolean(flow.smart_replies?.enabled) },
              { id: "follow_up", label: "Retomada", emoji: "🔁", enabled: Boolean(flow.follow_up?.enabled) },
              { id: "settings", label: "Gate +18", emoji: "🔞", enabled: flow.age_gate?.enabled },
            ].map(({ id, label, emoji, enabled }) => (
              <button
                className={`rounded-2xl border px-3 py-2 text-center transition-all hover:scale-105 ${enabled ? "border-white/20 bg-[#1f2937] text-white" : "border-white/8 bg-transparent text-white/30 hover:border-white/15 hover:text-white/50"}`}
                key={id}
                onClick={() => onNavigate(id)}
                type="button"
              >
                <span className="block text-lg">{emoji}</span>
                <span className="mt-0.5 block text-[11px] font-medium leading-tight">{label}</span>
              </button>
            ))}
          </div>
        </div>
      </div>

      <footer className="border-t border-white/10 bg-[#161b22] px-4 py-2.5">
        <p className="text-center text-[10px] text-white/40">
          Clique em qualquer bloco para ir à seção de edição · os blocos escurecidos estão desativados
        </p>
      </footer>
    </div>
  );
}
