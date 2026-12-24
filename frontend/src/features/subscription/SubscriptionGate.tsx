import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, LoaderCircle } from "lucide-react";
import QRCode from "qrcode";

import { Modal } from "@/components/ui/Modal";
import { useAuth } from "@/features/auth/AuthProvider";
import { ApiError, apiRequest } from "@/services/api";

type Plan = { id: string; code: string; name: string; price: string; period_days: number };
type Coupon = { percent: string; expires_at: string | null };
type Access = {
  required: boolean;
  active: boolean;
  status: string;
  until: string | null;
  in_trial: boolean;
  plans: Plan[];
  coupon: Coupon | null;
};
type Charge = {
  id: string; status: string; amount: string; pix_copy_paste: string | null; due_at: string | null;
  discount_percent?: string | null;
};

const brl = (value: string | number) => Number(value).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

/** Paywall for operation owners whose trial/paid window has ended. Blocking: the
 *  app isn't usable until a liberation code is redeemed or the Super Admin authorizes.
 *  Collaborators, partners without their own operation, and the Super Admin are
 *  never gated (the API reports required=false for them). */
export function SubscriptionGate() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const [charge, setCharge] = useState<Charge | null>(null);
  const [code, setCode] = useState("");
  const [copied, setCopied] = useState(false);
  const qrCanvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (charge?.pix_copy_paste && qrCanvasRef.current) {
      QRCode.toCanvas(qrCanvasRef.current, charge.pix_copy_paste, { width: 200, margin: 1, color: { dark: "#000000", light: "#ffffff" } }).catch(() => {});
    }
  }, [charge?.pix_copy_paste]);
  // Let the CPF completion gate go first; only paywall once the profile is complete.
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
    },
  });

  // Poll the charge while it's pending; when it clears, drop the paywall.
  const pending = charge && charge.status === "pending";
  const poll = useQuery({
    queryKey: ["subscription", "charge", charge?.id],
    queryFn: () => apiRequest<Charge>(`/api/subscription/charge/${charge!.id}`),
    enabled: Boolean(pending),
    refetchInterval: 4000,
  });
  useEffect(() => {
    if (poll.data?.status === "paid") {
      setCharge(null);
      cache.invalidateQueries({ queryKey: ["subscription", "me"] });
      cache.invalidateQueries({ queryKey: ["auth", "me"] });
    }
  }, [poll.data?.status, cache]);

  if (!enabled || !access.data || !access.data.required || access.data.active) return null;

  const redeemError = redeem.error instanceof ApiError ? redeem.error.message : null;

  return (
    <Modal
      open
      title="Acesso pendente"
      description="Sua conta está aguardando autorização. Assim que o administrador liberar o acesso, você poderá usar a plataforma normalmente."
      onClose={() => {}}
      wide
    >
      <div className="space-y-4">
        <div className="flex flex-col items-center gap-3 rounded-lg border border-line bg-surface-inset px-4 py-6 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full bg-brand/10">
            <LoaderCircle size={22} className="animate-spin text-brand" />
          </div>
          <div>
            <p className="text-sm font-semibold text-fg">Aguardando autorização</p>
            <p className="mt-1 text-xs text-muted">
              O administrador da plataforma precisa liberar o seu acesso.<br />
              Você será notificado assim que estiver disponível.
            </p>
          </div>
        </div>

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
              className="h-10 rounded-lg bg-brand px-4 text-sm font-semibold text-white disabled:opacity-60"
            >
              {redeem.isPending ? "..." : "Aplicar"}
            </button>
          </div>
          {redeemError && <p className="mt-1.5 text-xs text-danger" role="alert">{redeemError}</p>}
          {redeem.isSuccess && <p className="mt-1.5 text-xs text-success">Código aplicado! Aguarde...</p>}
        </div>
      </div>
    </Modal>
  );
}
