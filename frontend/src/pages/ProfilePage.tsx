import { AppearanceCard } from "@/components/AppearanceCard";
import { AccountSettingsCard } from "@/components/AccountSettingsCard";
import { ChangePasswordCard } from "@/features/auth/ChangePasswordCard";
import { AffiliateLinkCard } from "@/features/affiliates/AffiliateLinkCard";
import { DailyViewsGoalCard } from "@/components/DailyViewsGoalCard";

export function ProfilePage() {
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h2 className="mt-2 text-2xl font-semibold tracking-[-0.045em] text-fg sm:text-3xl">Perfil</h2>
      </div>

      <AppearanceCard />
      <ChangePasswordCard />
      <AccountSettingsCard />
      <AffiliateLinkCard />
      <DailyViewsGoalCard />
    </div>
  );
}
