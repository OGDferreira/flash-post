import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Loader2, Plus, Trash2, Twitter, X } from "lucide-react";

import { EmptyState, ErrorState, LoadingState } from "@/components/PageState";
import { confirmAction } from "@/lib/confirm";
import {
  cancelXScheduledPost,
  createXScheduledPost,
  fetchXAccounts,
  fetchXScheduledPosts,
  xAccountsQueryKey,
  xScheduledQueryKey,
  type XScheduledPost,
} from "@/features/x/api";

const X_MAX_CHARS = 280;

function StatusBadge({ status }: { status: XScheduledPost["status"] }) {
  const configs: Record<XScheduledPost["status"], { label: string; color: string }> = {
    pending: { label: "Agendado", color: "text-blue-400 bg-blue-500/15" },
    publishing: { label: "Publicando", color: "text-yellow-400 bg-yellow-500/15" },
    done: { label: "Publicado", color: "text-green-400 bg-green-500/15" },
    failed: { label: "Falhou", color: "text-red-400 bg-red-500/15" },
    cancelled: { label: "Cancelado", color: "text-zinc-400 bg-zinc-500/15" },
  };
  const { label, color } = configs[status];
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${color}`}>
      {label}
    </span>
  );
}

function ScheduledPostCard({ post }: { post: XScheduledPost }) {
  const qc = useQueryClient();

  const cancel = useMutation({
    mutationFn: () => cancelXScheduledPost(post.id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: xScheduledQueryKey }),
  });

  const handleCancel = async () => {
    const ok = await confirmAction("Cancelar esta publicação agendada?");
    if (ok) cancel.mutate();
  };

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 backdrop-blur-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap mb-1">
            <StatusBadge status={post.status} />
            <span className="text-xs text-zinc-400">
              {new Date(post.scheduled_at).toLocaleString("pt-BR", {
                day: "2-digit",
                month: "2-digit",
                year: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
              })}
            </span>
            <span className="text-xs text-zinc-500">
              {post.account_ids.length} conta{post.account_ids.length !== 1 ? "s" : ""}
            </span>
          </div>
          <p className="text-sm text-zinc-200 line-clamp-2 leading-relaxed">{post.text}</p>
          {post.thread_items.length > 0 && (
            <p className="text-xs text-zinc-500 mt-1">+{post.thread_items.length} tweet{post.thread_items.length !== 1 ? "s" : ""} no fio</p>
          )}
        </div>
        {post.status === "pending" && (
          <button
            className="shrink-0 p-1.5 rounded-lg hover:bg-red-950/50 transition-colors text-zinc-400 hover:text-red-400"
            disabled={cancel.isPending}
            onClick={handleCancel}
            type="button"
            title="Cancelar publicação"
          >
            {cancel.isPending ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
          </button>
        )}
      </div>
    </div>
  );
}

function ComposeModal({
  onClose,
  onSave,
  saving,
  accounts,
}: {
  onClose: () => void;
  onSave: (data: { text: string; scheduled_at: string; account_ids: string[]; thread_items: { text: string }[] }) => void;
  saving: boolean;
  accounts: { id: string; username: string }[];
}) {
  const [text, setText] = useState("");
  const [threadItems, setThreadItems] = useState<string[]>([]);
  const [selectedAccounts, setSelectedAccounts] = useState<string[]>([]);
  const [scheduledAt, setScheduledAt] = useState(() => {
    const d = new Date(Date.now() + 60 * 60 * 1000);
    return d.toISOString().slice(0, 16);
  });

  const toggleAccount = (id: string) => {
    setSelectedAccounts((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const addThreadItem = () => setThreadItems((prev) => [...prev, ""]);
  const updateThreadItem = (i: number, val: string) =>
    setThreadItems((prev) => prev.map((v, idx) => (idx === i ? val : v)));
  const removeThreadItem = (i: number) =>
    setThreadItems((prev) => prev.filter((_, idx) => idx !== i));

  const canSave = text.trim().length > 0 && selectedAccounts.length > 0 && scheduledAt;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 backdrop-blur-sm overflow-y-auto py-8 px-4">
      <div className="w-full max-w-lg rounded-2xl border border-zinc-800 bg-zinc-950 p-6 shadow-2xl">
        <div className="flex items-center justify-between mb-5">
          <h2 className="font-bold text-white">Agendar publicação</h2>
          <button className="text-zinc-400 hover:text-white" onClick={onClose} type="button">
            <X size={18} />
          </button>
        </div>

        <div className="space-y-4">
          {/* Tweet text */}
          <div>
            <label className="block text-xs text-zinc-400 mb-1">Tweet</label>
            <textarea
              autoFocus
              className="w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white placeholder-zinc-500 focus:outline-none focus:ring-1 focus:ring-zinc-500 resize-none"
              placeholder="O que está acontecendo?"
              rows={4}
              maxLength={X_MAX_CHARS}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <p className={`text-xs mt-1 text-right ${text.length > X_MAX_CHARS * 0.9 ? "text-red-400" : "text-zinc-500"}`}>
              {text.length}/{X_MAX_CHARS}
            </p>
          </div>

          {/* Thread items */}
          {threadItems.map((item, i) => (
            <div key={i} className="relative">
              <div className="absolute left-3 -top-2 w-px h-3 bg-zinc-700" />
              <div className="flex gap-2">
                <textarea
                  className="flex-1 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white placeholder-zinc-500 focus:outline-none focus:ring-1 focus:ring-zinc-500 resize-none"
                  placeholder={`Tweet ${i + 2} do fio`}
                  rows={3}
                  maxLength={X_MAX_CHARS}
                  value={item}
                  onChange={(e) => updateThreadItem(i, e.target.value)}
                />
                <button
                  className="self-start p-1.5 text-zinc-400 hover:text-red-400"
                  onClick={() => removeThreadItem(i)}
                  type="button"
                >
                  <X size={14} />
                </button>
              </div>
            </div>
          ))}
          <button
            className="text-xs text-zinc-400 hover:text-white flex items-center gap-1 transition-colors"
            onClick={addThreadItem}
            type="button"
          >
            <Plus size={12} /> Adicionar tweet ao fio
          </button>

          {/* Date/time */}
          <div>
            <label className="block text-xs text-zinc-400 mb-1">Data e hora da publicação</label>
            <input
              type="datetime-local"
              className="w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white focus:outline-none focus:ring-1 focus:ring-zinc-500"
              value={scheduledAt}
              onChange={(e) => setScheduledAt(e.target.value)}
            />
          </div>

          {/* Account selector */}
          <div>
            <label className="block text-xs text-zinc-400 mb-2">Contas</label>
            {accounts.length === 0 ? (
              <p className="text-xs text-zinc-500">Nenhuma conta X conectada.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {accounts.map((acc) => (
                  <button
                    key={acc.id}
                    type="button"
                    onClick={() => toggleAccount(acc.id)}
                    className={`flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium transition-colors border ${
                      selectedAccounts.includes(acc.id)
                        ? "border-white bg-white text-black"
                        : "border-zinc-700 bg-zinc-900 text-zinc-300 hover:border-zinc-500"
                    }`}
                  >
                    <Twitter size={10} />@{acc.username}
                  </button>
                ))}
              </div>
            )}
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
            disabled={!canSave || saving}
            onClick={() =>
              onSave({
                text: text.trim(),
                scheduled_at: new Date(scheduledAt).toISOString(),
                account_ids: selectedAccounts,
                thread_items: threadItems.filter((t) => t.trim()).map((t) => ({ text: t.trim() })),
              })
            }
            type="button"
          >
            {saving ? "Agendando…" : "Agendar"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function XScheduledPage() {
  const qc = useQueryClient();
  const [composing, setComposing] = useState(false);

  const posts = useQuery({ queryKey: xScheduledQueryKey, queryFn: fetchXScheduledPosts });
  const accounts = useQuery({ queryKey: xAccountsQueryKey, queryFn: fetchXAccounts });

  const schedule = useMutation({
    mutationFn: createXScheduledPost,
    onSuccess: () => { void qc.invalidateQueries({ queryKey: xScheduledQueryKey }); setComposing(false); },
  });

  if (posts.isLoading) return <LoadingState fullscreen label="Carregando agendamentos X" />;
  if (posts.error) return <ErrorState message="Não foi possível carregar os agendamentos." onRetry={() => void posts.refetch()} />;

  const list = (posts.data?.posts ?? []).sort(
    (a, b) => new Date(b.scheduled_at).getTime() - new Date(a.scheduled_at).getTime(),
  );
  const pending = list.filter((p) => p.status === "pending");
  const done = list.filter((p) => p.status !== "pending");

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="size-9 rounded-xl bg-zinc-800 flex items-center justify-center">
            <CalendarDays size={18} className="text-white" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">Agendamentos X</h1>
            <p className="text-xs text-zinc-400">{pending.length} publicaç{pending.length !== 1 ? "ões" : "ão"} pendente{pending.length !== 1 ? "s" : ""}</p>
          </div>
        </div>
        <button
          className="flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors"
          onClick={() => setComposing(true)}
          type="button"
        >
          <Plus size={14} /> Agendar tweet
        </button>
      </div>

      {list.length === 0 ? (
        <EmptyState
          icon={<CalendarDays size={32} className="text-zinc-500" />}
          message="Nenhum tweet agendado Agende tweets individuais ou em fio para múltiplas contas X."
          action={
            <button
              className="mt-4 flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors"
              onClick={() => setComposing(true)}
              type="button"
            >
              <Plus size={14} /> Agendar primeiro tweet
            </button>
          }
        />
      ) : (
        <div className="space-y-6">
          {pending.length > 0 && (
            <div>
              <h2 className="text-xs uppercase tracking-wide text-zinc-500 font-semibold mb-3">Pendentes</h2>
              <div className="space-y-3">
                {pending.map((p) => <ScheduledPostCard key={p.id} post={p} />)}
              </div>
            </div>
          )}
          {done.length > 0 && (
            <div>
              <h2 className="text-xs uppercase tracking-wide text-zinc-500 font-semibold mb-3">Histórico</h2>
              <div className="space-y-3">
                {done.slice(0, 20).map((p) => <ScheduledPostCard key={p.id} post={p} />)}
              </div>
            </div>
          )}
        </div>
      )}

      {composing && (
        <ComposeModal
          onClose={() => setComposing(false)}
          onSave={(data) => schedule.mutate(data)}
          saving={schedule.isPending}
          accounts={(accounts.data?.accounts ?? []).filter((a) => a.status === "connected")}
        />
      )}
    </div>
  );
}
