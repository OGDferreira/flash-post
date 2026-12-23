import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Infinity as InfinityIcon, Loader2, Pause, Play, Plus, Trash2, X } from "lucide-react";

import { EmptyState, ErrorState, LoadingState } from "@/components/PageState";
import { confirmAction } from "@/lib/confirm";
import {
  createXLoop,
  deleteXLoop,
  fetchXLoops,
  updateXLoop,
  xLoopsQueryKey,
  type XLoop,
} from "@/features/x/api";

function LoopStatusBadge({ status }: { status: XLoop["status"] }) {
  if (status === "active")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-green-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-green-400">
        Ativo
      </span>
    );
  if (status === "paused")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-yellow-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-yellow-400">
        Pausado
      </span>
    );
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-zinc-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-zinc-400">
      Arquivado
    </span>
  );
}

function LoopCard({ loop }: { loop: XLoop }) {
  const qc = useQueryClient();

  const toggle = useMutation({
    mutationFn: () =>
      updateXLoop(loop.id, {
        status: loop.status === "active" ? "paused" : "active",
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: xLoopsQueryKey }),
  });

  const remove = useMutation({
    mutationFn: () => deleteXLoop(loop.id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: xLoopsQueryKey }),
  });

  const handleDelete = async () => {
    const ok = await confirmAction(`Excluir o loop "${loop.name}"?`);
    if (ok) remove.mutate();
  };

  const intervalLabel = (() => {
    const mins = loop.interval_minutes;
    if (mins < 60) return `${mins}min`;
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m ? `${h}h ${m}min` : `${h}h`;
  })();

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 backdrop-blur-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-semibold text-sm text-white truncate">{loop.name}</span>
            <LoopStatusBadge status={loop.status} />
          </div>
          <div className="mt-1 flex flex-wrap gap-3 text-xs text-zinc-400">
            <span>Intervalo: {intervalLabel}</span>
            <span>Limite diário: {loop.daily_limit}/conta</span>
            <span>{loop.account_ids.length} conta{loop.account_ids.length !== 1 ? "s" : ""}</span>
            <span>{loop.content_items.length} tweet{loop.content_items.length !== 1 ? "s" : ""} no playlist</span>
          </div>
          {loop.next_run_at && loop.status === "active" && (
            <p className="text-xs text-zinc-500 mt-1">
              Próxima publicação:{" "}
              {new Date(loop.next_run_at).toLocaleString("pt-BR", {
                day: "2-digit",
                month: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
              })}
            </p>
          )}
        </div>
        <div className="flex gap-1 shrink-0">
          <button
            className="p-1.5 rounded-lg hover:bg-zinc-800 transition-colors text-zinc-400 hover:text-white"
            disabled={toggle.isPending}
            onClick={() => toggle.mutate()}
            type="button"
            title={loop.status === "active" ? "Pausar loop" : "Ativar loop"}
          >
            {toggle.isPending ? (
              <Loader2 size={14} className="animate-spin" />
            ) : loop.status === "active" ? (
              <Pause size={14} />
            ) : (
              <Play size={14} />
            )}
          </button>
          <button
            className="p-1.5 rounded-lg hover:bg-red-950/50 transition-colors text-zinc-400 hover:text-red-400"
            disabled={remove.isPending}
            onClick={handleDelete}
            type="button"
            title="Excluir loop"
          >
            {remove.isPending ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
          </button>
        </div>
      </div>
    </div>
  );
}

function CreateLoopModal({
  onClose,
  onSave,
  saving,
}: {
  onClose: () => void;
  onSave: (data: { name: string; interval_minutes: number; daily_limit: number }) => void;
  saving: boolean;
}) {
  const [name, setName] = useState("");
  const [interval, setInterval] = useState(60);
  const [daily, setDaily] = useState(5);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-sm rounded-2xl border border-zinc-800 bg-zinc-950 p-6 shadow-2xl">
        <div className="flex items-center justify-between mb-5">
          <h2 className="font-bold text-white">Novo loop X</h2>
          <button className="text-zinc-400 hover:text-white" onClick={onClose} type="button">
            <X size={18} />
          </button>
        </div>
        <div className="space-y-4">
          <div>
            <label className="block text-xs text-zinc-400 mb-1">Nome do loop</label>
            <input
              autoFocus
              className="w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white placeholder-zinc-500 focus:outline-none focus:ring-1 focus:ring-zinc-500"
              placeholder="ex: Conteúdo motivacional"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div>
            <label className="block text-xs text-zinc-400 mb-1">Intervalo entre publicações (minutos)</label>
            <input
              type="number"
              min={15}
              max={10080}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white focus:outline-none focus:ring-1 focus:ring-zinc-500"
              value={interval}
              onChange={(e) => setInterval(Number(e.target.value))}
            />
            <p className="text-xs text-zinc-500 mt-1">Mínimo 15 min; plano free: 17 tweets/conta/dia</p>
          </div>
          <div>
            <label className="block text-xs text-zinc-400 mb-1">Limite diário por conta</label>
            <input
              type="number"
              min={1}
              max={17}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white focus:outline-none focus:ring-1 focus:ring-zinc-500"
              value={daily}
              onChange={(e) => setDaily(Number(e.target.value))}
            />
            <p className="text-xs text-zinc-500 mt-1">Máximo 17 no plano free do X</p>
          </div>
        </div>
        <div className="flex gap-2 mt-5">
          <button
            className="flex-1 rounded-lg border border-zinc-700 py-2 text-sm text-zinc-300 hover:bg-zinc-800 transition-colors"
            onClick={onClose}
            type="button"
          >
            Cancelar
          </button>
          <button
            className="flex-1 rounded-lg bg-white py-2 text-sm font-semibold text-black hover:bg-zinc-100 transition-colors disabled:opacity-50"
            disabled={!name.trim() || saving}
            onClick={() =>
              onSave({ name: name.trim(), interval_minutes: interval, daily_limit: daily })
            }
            type="button"
          >
            {saving ? "Criando…" : "Criar loop"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function XLoopsPage() {
  const qc = useQueryClient();
  const [creating, setCreating] = useState(false);

  const loops = useQuery({ queryKey: xLoopsQueryKey, queryFn: fetchXLoops });

  const create = useMutation({
    mutationFn: createXLoop,
    onSuccess: () => { void qc.invalidateQueries({ queryKey: xLoopsQueryKey }); setCreating(false); },
  });

  if (loops.isLoading) return <LoadingState fullscreen label="Carregando loops X" />;
  if (loops.error) return <ErrorState message="Não foi possível carregar os loops." onRetry={() => void loops.refetch()} />;

  const list = loops.data?.loops ?? [];

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="size-9 rounded-xl bg-zinc-800 flex items-center justify-center">
            <InfinityIcon size={18} className="text-white" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">Loops X</h1>
            <p className="text-xs text-zinc-400">Publicação recorrente automática nas suas contas</p>
          </div>
        </div>
        <button
          className="flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors"
          onClick={() => setCreating(true)}
          type="button"
        >
          <Plus size={14} /> Novo loop
        </button>
      </div>

      {list.length === 0 ? (
        <EmptyState
          icon={<InfinityIcon size={32} className="text-zinc-500" />}
          message="Nenhum loop criado Loops publicam tweets automaticamente em intervalo programado em múltiplas contas."
          action={
            <button
              className="mt-4 flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors"
              onClick={() => setCreating(true)}
              type="button"
            >
              <Plus size={14} /> Criar primeiro loop
            </button>
          }
        />
      ) : (
        <div className="space-y-3">
          {list.map((loop) => (
            <LoopCard key={loop.id} loop={loop} />
          ))}
        </div>
      )}

      {creating && (
        <CreateLoopModal
          onClose={() => setCreating(false)}
          onSave={(data) => create.mutate(data)}
          saving={create.isPending}
        />
      )}
    </div>
  );
}
