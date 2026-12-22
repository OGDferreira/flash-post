import { usePartnerMe } from "@/features/partners/api";
import { DashboardPage } from "@/pages/DashboardPage";

/** Flash panel of a sócio: the same panel as everyone. The loops shared with them live on the
 *  Loops page, not on the dashboard. */
export function PartnerDashboardPage() {
  const partner = usePartnerMe({ period: "today" });
  const permissions = partner.data?.permissions;
  const canViewAccounts = !permissions || permissions.full_panel || permissions.post.accounts;
  const canViewRanking = !permissions || permissions.full_panel || permissions.post.ranking;

  return <DashboardPage partner showAccounts={canViewAccounts} showRanking={canViewRanking} />;
}
