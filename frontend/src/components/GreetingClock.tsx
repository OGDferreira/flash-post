const TZ = "America/Sao_Paulo";

function dateLabel() {
  const now = new Date();
  const weekday = now.toLocaleDateString("pt-BR", { weekday: "long", timeZone: TZ }).toUpperCase().replace(".", "");
  const day = now.toLocaleDateString("pt-BR", { day: "numeric", timeZone: TZ });
  const month = now.toLocaleDateString("pt-BR", { month: "long", timeZone: TZ }).toUpperCase();
  return `${weekday}, ${day} DE ${month}`;
}

/** "Boa tarde, Fulano" + date. Matches FlashBot greeting style with FlashPost accent color. */
export function GreetingClock({ nickname }: { nickname: string | undefined }) {
  const h = new Date().getHours();
  const greeting = h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite";
  return (
    <div className="min-w-0">
      <h2 className="truncate text-xl font-bold tracking-tight text-fg sm:text-2xl">
        {greeting},{" "}
        <span className="text-accent">{nickname ?? "bem-vindo"}</span>.
      </h2>
      <p className="mt-0.5 text-[10px] font-semibold uppercase tracking-widest text-muted">{dateLabel()}</p>
    </div>
  );
}
