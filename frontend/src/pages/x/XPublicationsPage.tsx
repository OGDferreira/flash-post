import { useQuery } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, XCircle } from "lucide-react";

import { EmptyState, ErrorState, LoadingState } from "@/components/PageState";
import { fetchXScheduledPosts, xScheduledQueryKey } from "@/features/x/api";

export function XPublicationsPage() {
  const posts = useQuery({ queryKey: xScheduledQueryKey, queryFn: fetchXScheduledPosts });

  if (posts.isLoading) return <LoadingState fullscreen label="Carregando publicações X" />;
  if (posts.error) return <ErrorState message="Não foi possível carregar as publicações." onRetry={() => void posts.refetch()} />;

  const list = (posts.data?.posts ?? [])
    .filter((p) => p.status === "done" || p.status === "failed")
    .sort((a, b) => new Date(b.scheduled_at).getTime() - new Date(a.scheduled_at).getTime());

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-6">
      <div className="flex items-center gap-3">
        <div className="size-9 rounded-xl bg-zinc-800 flex items-center justify-center">
          <CalendarClock size={18} className="text-white" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">Publicações X</h1>
          <p className="text-xs text-zinc-400">Histórico de tweets publicados</p>
        </div>
      </div>

      {list.length === 0 ? (
        <EmptyState
          icon={<CalendarClock size={32} className="text-zinc-500" />}
          message="Nenhuma publicação ainda Os tweets publicados via loops e agendamentos aparecem aqui."
        />
      ) : (
        <div className="space-y-3">
          {list.map((post) => (
            <div
              key={post.id}
              className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 backdrop-blur-sm flex items-start gap-3"
            >
              <div className="mt-0.5 shrink-0">
                {post.status === "done" ? (
                  <CheckCircle2 size={16} className="text-green-400" />
                ) : (
                  <XCircle size={16} className="text-red-400" />
                )}
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm text-zinc-200 line-clamp-2 leading-relaxed">{post.text}</p>
                <div className="mt-1 flex flex-wrap gap-3 text-xs text-zinc-500">
                  <span>
                    {new Date(post.scheduled_at).toLocaleString("pt-BR", {
                      day: "2-digit",
                      month: "2-digit",
                      year: "2-digit",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                  <span>{post.account_ids.length} conta{post.account_ids.length !== 1 ? "s" : ""}</span>
                  {post.thread_items.length > 0 && (
                    <span>Fio com {post.thread_items.length + 1} tweets</span>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
