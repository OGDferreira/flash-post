import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LoaderCircle } from "lucide-react";

import { Modal } from "@/components/ui/Modal";
import { useAuth } from "@/features/auth/AuthProvider";
import { ApiError, apiRequest } from "@/services/api";

type Access = {
  required: boolean;
  active: boolean;
  status: string;
  until: string | null;
  in_trial: boolean;
  plans: unknown[];
  coupon: unknown | null;
};

/** Non-blocking notice shown to operation owners whose access hasn't been authorized yet.
 *  The user can dismiss it and use the platform normally. It reappears each session until
 *  the Super Admin authorizes via the admin panel (which extends the access window). */
export function SubscriptionGate() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const [dismissed, setDismissed] = useState(false);
  const [code, setCode] = useState("");

  const enabled = Boolean(user && !user.impersonator_name && user.profile_complete !== false);

  const access = useQuery({
    queryKey: ["subscription", "me"],
    queryFn: () => apiRequest<Access>("/api/subscription/me"),
    enabled,
    staleTime: 30_000,
  });

  const redeem = useMutation({
    mutationFn: () => apiRequest<Access>("/api/subscription/redeem", { method: "POST", body: { code: code.trim() } }),
    onSuccess: (data) => {
      cache.setQueryData(["subscription", "me"], data);
      cache.invalidateQueries({ queryKey: ["auth", "me"] });
      setDismissed(true);
    },
  });

  if (dismissed || !enabled || !access.data || !access.data.required || access.data.active) return null;

  const redeemError = redeem.error instanceof ApiError ? redeem.error.message : null;

  return (
    <Modal
      open
      title="Acesso pendente de autorização"
      description="O administrador da plataforma precisa liberar o seu acesso uma única vez. Você já pode usar a plataforma enquanto aguarda."
      onClose={() => setDismissed(true)}
    >
      <div className="space-y-4">
        <div className="flex items-start gap-3 rounded-lg border border-line bg-surface-inset px-4 py-3">
          <LoaderCircle size={18} className="mt-0.5 shrink-0 animate-spin text-brand" />
          <div>
            <p className="text-sm font-semibold text-fg">Aguardando liberação</p>
            <p className="mt-0.5 text-xs text-muted">
              Assim que o administrador liberar, esta mensagem não aparecerá mais.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setDismissed(true)}
          className="w-full h-10 rounded-lg bg-brand px-4 text-sm font-semibold text-white hover:bg-brand/90"
        >
          Entendido, usar a plataforma
        </button>

        <div className="border-t border-line-soft pt-3">
          <label htmlFor="liberation-code" className="mb-1.5 block text-xs font-medium text-muted">
            Recebeu um código de liberação?
          </label>
          <div className="flex gap-2">
            <input
              id="liberation-code"
              value={code}
              onChange={(event) => setCode(event.target.value.toUpperCase())}
              placeholder="CÓDIGO"
              maxLength={32}
              className="h-10 flex-1 rounded-lg border border-line bg-surface-inset px-3 text-sm uppercase tracking-widest text-fg outline-none focus:border-brand"
            />
            <button
              type="button"
              disabled={!code.trim() || redeem.isPending}
              onClick={() => redeem.mutate()}
              className="h-10 rounded-lg bg-surface border border-line px-4 text-sm font-semibold text-fg hover:border-brand disabled:opacity-60"
            >
              {redeem.isPending ? "..." : "Aplicar"}
            </button>
          </div>
          {redeemError && <p className="mt-1.5 text-xs text-danger" role="alert">{redeemError}</p>}
        </div>
      </div>
    </Modal>
  );
}
