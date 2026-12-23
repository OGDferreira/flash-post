import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2, Link2Off, Loader2, Plus, RefreshCw, Twitter } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "@/components/PageState";
import { confirmAction } from "@/lib/confirm";
import {
  connectXAccount,
  disconnectXAccount,
  fetchXAccounts,
  reconnectXAccount,
  xAccountsQueryKey,
  type XAccount,
} from "@/features/x/api";

function XAvatar({ src, username, size = 36 }: { src: string | null; username: string; size?: number }) {
  const initials = username.slice(0, 2).toUpperCase();
  if (!src)
    return (
      <div
        className="shrink-0 rounded-full bg-[#1d9bf0] flex items-center justify-center text-white font-bold text-xs"
        style={{ width: size, height: size }}
      >
        {initials}
      </div>
    );
  return (
    <img
      src={src}
      alt={`@${username}`}
      className="shrink-0 rounded-full object-cover"
      style={{ width: size, height: size }}
    />
  );
}

function StatusBadge({ status }: { status: XAccount["status"] }) {
  if (status === "connected")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-green-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-green-400">
        Conectada
      </span>
    );
  if (status === "error")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-red-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-red-400">
        Erro
      </span>
    );
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-zinc-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-zinc-400">
      Desconectada
    </span>
  );
}

function AccountCard({ account }: { account: XAccount }) {
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const returnTo = params.get("return_to") ?? "/x/contas";

  const disconnect = useMutation({
    mutationFn: () => disconnectXAccount(account.id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: xAccountsQueryKey }),
  });

  const reconnect = useMutation({
    mutationFn: () => reconnectXAccount(account.id, returnTo),
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
  });

  const handleDisconnect = async () => {
    const ok = await confirmAction(`Desconectar @${account.username}?`);
    if (ok) disconnect.mutate();
  };

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 flex items-start gap-3 backdrop-blur-sm">
      <XAvatar src={account.profile_image_url} username={account.username} size={44} />
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-semibold text-sm text-white truncate">
            {account.display_name ?? `@${account.username}`}
          </span>
          <StatusBadge status={account.status} />
        </div>
        <p className="text-xs text-zinc-400 mt-0.5">@{account.username}</p>
        <p className="text-xs text-zinc-500 mt-1">
          {account.publication_count} publicações • conectada em{" "}
          {new Date(account.connected_at).toLocaleDateString("pt-BR")}
        </p>
      </div>
      <div className="flex gap-2 shrink-0">
        {account.status !== "connected" && (
          <button
            className="btn-sm flex items-center gap-1.5 text-xs border border-zinc-700 rounded-lg px-3 py-1.5 hover:bg-zinc-800 transition-colors text-zinc-200"
            disabled={reconnect.isPending || reconnect.isSuccess}
            onClick={() => reconnect.mutate()}
            type="button"
          >
            {reconnect.isPending || reconnect.isSuccess ? (
              <Loader2 size={12} className="animate-spin" />
            ) : (
              <RefreshCw size={12} />
            )}
            Reconectar
          </button>
        )}
        <button
          className="flex items-center gap-1.5 text-xs border border-red-900/50 rounded-lg px-3 py-1.5 hover:bg-red-950/40 transition-colors text-red-400"
          disabled={disconnect.isPending}
          onClick={handleDisconnect}
          type="button"
        >
          {disconnect.isPending ? <Loader2 size={12} className="animate-spin" /> : <Link2Off size={12} />}
          Desconectar
        </button>
      </div>
    </div>
  );
}

export function XAccountsPage() {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();

  const accounts = useQuery({
    queryKey: xAccountsQueryKey,
    queryFn: fetchXAccounts,
  });

  const connect = useMutation({
    mutationFn: () => connectXAccount("/x/contas?connected=1"),
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
  });

  // Show banner when redirected back from OAuth
  const justConnected = params.get("connected") === "1";
  if (justConnected) {
    const next = new URLSearchParams(params);
    next.delete("connected");
    setParams(next, { replace: true });
    void qc.invalidateQueries({ queryKey: xAccountsQueryKey });
  }

  if (accounts.isLoading) return <LoadingState fullscreen label="Carregando contas X" />;
  if (accounts.error) return <ErrorState message="Não foi possível carregar as contas X." onRetry={() => void accounts.refetch()} />;

  const list = accounts.data?.accounts ?? [];

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="size-9 rounded-xl bg-zinc-800 flex items-center justify-center">
            <Twitter size={18} className="text-white" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">Contas X</h1>
            <p className="text-xs text-zinc-400">{list.length} conta{list.length !== 1 ? "s" : ""} conectada{list.length !== 1 ? "s" : ""}</p>
          </div>
        </div>
        <button
          className="flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors"
          disabled={connect.isPending || connect.isSuccess}
          onClick={() => connect.mutate()}
          type="button"
        >
          {connect.isPending || connect.isSuccess ? (
            <Loader2 size={14} className="animate-spin" />
          ) : (
            <Plus size={14} />
          )}
          {connect.isPending || connect.isSuccess ? "Abrindo X…" : "Conectar conta"}
        </button>
      </div>

      {list.length === 0 ? (
        <EmptyState
          icon={<Link2 size={32} className="text-zinc-500" />}
          message="Nenhuma conta X conectada Conecte uma conta X para começar a agendar e automatizar publicações."
          action={
            <button
              className="flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors mt-4"
              disabled={connect.isPending || connect.isSuccess}
              onClick={() => connect.mutate()}
              type="button"
            >
              {connect.isPending || connect.isSuccess ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <Plus size={14} />
              )}
              Conectar primeira conta
            </button>
          }
        />
      ) : (
        <div className="space-y-3">
          {list.map((account) => (
            <AccountCard key={account.id} account={account} />
          ))}
        </div>
      )}

      {connect.isError && (
        <p className="text-sm text-red-400 text-center">
          Não foi possível iniciar a conexão. Verifique se o X Developer App está configurado em Configurações.
        </p>
      )}
    </div>
  );
}
