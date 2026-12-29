import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "@/services/api";

export type ForwardAffiliate = {
  id: string;
  name: string;
  nickname: string | null;
  percent: number;
};

export type PendingSale = {
  id: string;
  amount: number;
  offer_name: string;
  paid_at: string | null;
  seller_hidden: boolean;
};

export function useForwardAffiliates() {
  return useQuery({
    queryKey: ["forward", "affiliates"],
    queryFn: () => apiRequest<{ affiliates: ForwardAffiliate[] }>("/api/partners/forward/affiliates"),
    staleTime: 60_000,
  });
}

export function useForwardPendingSales() {
  return useQuery({
    queryKey: ["forward", "pending"],
    queryFn: () => apiRequest<{ sales: PendingSale[] }>("/api/partners/forward/pending"),
    staleTime: 15_000,
  });
}

export function useForwardSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: { order_id: string; affiliate_user_id: string }) =>
      apiRequest<{ id: string; amount: number; affiliate_net: number; affiliate_percent: number }>(
        "/api/partners/forward",
        { method: "POST", body: JSON.stringify(data) },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["forward", "pending"] });
    },
  });
}
