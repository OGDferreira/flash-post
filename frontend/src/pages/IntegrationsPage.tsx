import { PlugZap } from "lucide-react";

import { SharkIntegrationPanel } from "@/features/sharkbot/SharkIntegrationPanel";

export function IntegrationsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <header>
        <h1 className="flex items-center gap-2 text-2xl font-semibold text-fg sm:text-3xl">
          <PlugZap className="text-accent" size={25} />
          Integrações
        </h1>
      </header>
      <SharkIntegrationPanel />
    </div>
  );
}
