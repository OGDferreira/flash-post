import { useState, useSyncExternalStore } from "react";
import { Check, Palette, RotateCcw } from "lucide-react";

import {
  DEFAULT_ACCENT,
  accentPresets,
  defaultAccentFor,
  getAccent,
  getFlashBotLogo,
  getGalaxy,
  getMono,
  getMotionOff,
  setAccent,
  setFlashBotLogo,
  setGalaxy,
  setMono,
  setMotionOff,
  subscribeAppearance,
} from "@/lib/appearance";
import { applyTheme, getTheme } from "@/lib/theme";

/** Big selectable tile with a preview on top and a label below. */
function Choice({ active, onClick, preview, title, hint }: { active: boolean; onClick: () => void; preview: React.ReactNode; title: string; hint: string }) {
  return (
    <button
      aria-pressed={active}
      className={`relative flex flex-col overflow-hidden rounded-xl border text-left transition ${active ? "border-accent ring-2 ring-accent/40" : "border-line-soft hover:border-accent/60"}`}
      onClick={onClick}
      type="button"
    >
      <span className="grid h-24 place-items-center">{preview}</span>
      <span className="border-t border-line-soft px-3 py-2">
        <span className="block text-sm font-semibold text-fg">{title}</span>
        <span className="block text-[11px] text-muted">{hint}</span>
      </span>
      {active && <span className="absolute right-2 top-2 grid size-5 place-items-center rounded-full bg-brand text-white"><Check size={12} /></span>}
    </button>
  );
}

const galaxyPreview = (
  <span
    className="block h-full w-full"
    style={{
      background:
        "radial-gradient(60% 70% at 10% 50%, rgb(217 70 239 / .55), transparent 70%), radial-gradient(60% 70% at 95% 60%, rgb(14 165 233 / .5), transparent 70%), radial-gradient(1px 1px at 30% 30%, #fff, transparent), radial-gradient(1px 1px at 70% 20%, #fff, transparent), radial-gradient(1px 1px at 55% 75%, #fff, transparent), #05030d",
    }}
  />
);
const standardPreview = (
  <span
    className="block h-full w-full"
    style={{ background: "radial-gradient(70% 80% at 10% 0%, rgb(83 109 254 / .55), transparent 70%), radial-gradient(60% 70% at 90% 90%, rgb(150 70 255 / .3), transparent 70%), #05070f" }}
  />
);
const monoPreview = (
  <span
    className="block h-full w-full"
    style={{ background: "linear-gradient(135deg, #1a1a1a 0%, #2e2e2e 50%, #111 100%)" }}
  >
    <span className="flex h-full items-center justify-center gap-1.5">
      <span className="block size-4 rounded-full bg-white/80" />
      <span className="block size-4 rounded-full bg-white/40" />
      <span className="block size-4 rounded-full bg-white/15" />
    </span>
  </span>
);

type ThemeMode = "standard" | "galaxy" | "mono";

/** Profile > Aparência: main color and "remover animações". Saved in this browser. */
export function AppearanceCard() {
  const galaxy = useSyncExternalStore(subscribeAppearance, getGalaxy);
  const mono = useSyncExternalStore(subscribeAppearance, getMono);
  const logo = useSyncExternalStore(subscribeAppearance, getFlashBotLogo);
  const activeTheme: ThemeMode = galaxy ? "galaxy" : mono ? "mono" : "standard";

  // Per-panel accent: track both so the pickers update when you switch panel
  const [panel, setPanel] = useState<"post" | "bot">("post");
  const [accentPost, setAccentPost] = useState(() => getAccent("post"));
  const [accentBot, setAccentBot] = useState(() => getAccent("bot"));
  const accent = panel === "bot" ? accentBot : accentPost;

  const [motionOff, setMotionState] = useState(getMotionOff);

  const chooseTheme = (mode: ThemeMode) => {
    if (mode === "galaxy") {
      if (getTheme() === "light") applyTheme("dark", true);
      setGalaxy(true, getTheme());
      setMono(false, getTheme());
    } else if (mode === "mono") {
      setMono(true, getTheme());
    } else {
      setGalaxy(false, getTheme());
      setMono(false, getTheme());
    }
  };

  const choose = (hex: string) => {
    setAccent(hex, getTheme(), panel);
    if (panel === "bot") setAccentBot(hex);
    else setAccentPost(hex);
  };

  const colorPickerDisabled = activeTheme !== "standard";

  return (
    <section aria-label="Aparência" className="rounded-xl border border-line-soft bg-surface p-4 sm:p-5">
      <div className="flex items-center gap-2">
        <Palette className="text-accent" size={18} />
        <h2 className="text-base font-semibold text-fg">Aparência</h2>
      </div>
      <p className="mt-1 text-xs text-muted">Vale só para este navegador ou aparelho.</p>

      <div className="mt-4">
        <p className="text-sm font-medium text-fg-2">Tema</p>
        <div className="mt-2 grid grid-cols-3 gap-3 sm:max-w-xl">
          <Choice active={activeTheme === "standard"} hint="Com a cor que você escolher" onClick={() => chooseTheme("standard")} preview={standardPreview} title="Padrão" />
          <Choice active={activeTheme === "galaxy"} hint="Nebulosa com neon azul, violeta e rosa" onClick={() => chooseTheme("galaxy")} preview={galaxyPreview} title="Galáxia" />
          <Choice active={activeTheme === "mono"} hint="Preto e branco, sem cor de destaque" onClick={() => chooseTheme("mono")} preview={monoPreview} title="P&B" />
        </div>
      </div>

      <div className="mt-5 border-t border-line-soft pt-4">
        <div className="mb-3 flex items-center justify-between">
          <p className="text-sm font-medium text-fg-2">
            Cor do site
            {colorPickerDisabled && <span className="ml-1 text-xs font-normal text-muted">(o tema escolhido usa cores próprias)</span>}
          </p>
          {!colorPickerDisabled && (
            <div className="flex rounded-lg border border-line-soft text-xs overflow-hidden">
              <button
                className={`px-3 py-1 transition ${panel === "post" ? "bg-brand/20 text-fg font-medium" : "text-muted hover:text-fg"}`}
                onClick={() => setPanel("post")}
                type="button"
              >
                FlashPost
              </button>
              <button
                className={`px-3 py-1 transition ${panel === "bot" ? "bg-brand/20 text-fg font-medium" : "text-muted hover:text-fg"}`}
                onClick={() => setPanel("bot")}
                type="button"
              >
                FlashBot
              </button>
            </div>
          )}
        </div>
        <div className={`flex-wrap items-center gap-2.5 ${colorPickerDisabled ? "hidden" : "flex"}`}>
          {accentPresets.map((preset) => {
            const active = accent.toLowerCase() === preset.hex;
            return (
              <button
                aria-label={preset.name}
                aria-pressed={active}
                className="grid size-9 place-items-center rounded-full border border-line transition-transform hover:scale-110"
                key={preset.hex}
                onClick={() => choose(preset.hex)}
                style={{ background: preset.hex }}
                title={preset.name}
                type="button"
              >
                {active && <Check className="text-white" size={16} />}
              </button>
            );
          })}
          <label className="flex min-h-9 cursor-pointer items-center gap-2 rounded-full border border-line px-3 text-xs text-fg-2 hover:border-accent">
            Personalizada
            <input
              aria-label="Escolher outra cor"
              className="size-6 cursor-pointer rounded border-0 bg-transparent p-0"
              onChange={(event) => choose(event.target.value)}
              type="color"
              value={/^#[0-9a-f]{6}$/i.test(accent) ? accent : DEFAULT_ACCENT}
            />
          </label>
          <button className="btn-ghost btn-sm" onClick={() => choose(defaultAccentFor(panel))} type="button">
            <RotateCcw size={14} />
            Padrão
          </button>
        </div>
      </div>

      <div className="mt-5 border-t border-line-soft pt-4">
        <p className="text-sm font-medium text-fg-2">Logo</p>
        <p className="mt-0.5 text-[11px] text-muted">Segue a cor escolhida no tema deste painel ({panel === "bot" ? "Flash Bot" : "Flash Post"}).</p>
        <div className="mt-2 grid grid-cols-2 gap-2">
          {([
            { key: "clean", label: "Clássica", hint: "Marca na cor do tema" },
            { key: "galaxy", label: "Galáxia", hint: "Com brilho estelar" },
          ] as const).map((opt) => {
            const active = logo === opt.key;
            return (
              <button
                key={opt.key}
                type="button"
                aria-pressed={active}
                onClick={() => setFlashBotLogo(opt.key)}
                className={`relative flex flex-col overflow-hidden rounded-xl border text-left transition ${active ? "border-accent ring-2 ring-accent/40" : "border-line-soft hover:border-accent/60"}`}
              >
                <span
                  className="grid h-24 place-items-center"
                  style={opt.key === "galaxy"
                    ? { background: `radial-gradient(70% 80% at 50% 45%, ${accent}2e, transparent 70%), #05030d` }
                    : { background: `radial-gradient(70% 80% at 50% 40%, ${accent}1f, transparent 70%)` }}
                >
                  <span
                    className="logo-mark size-14"
                    style={{
                      background: opt.key === "galaxy"
                        ? `linear-gradient(140deg, ${accent}, #d946ef 55%, #22d3ee)`
                        : accent,
                      filter: opt.key === "galaxy" ? `drop-shadow(0 0 10px ${accent})` : undefined,
                    }}
                  />
                </span>
                <span className="border-t border-line-soft px-3 py-2">
                  <span className="block text-sm font-semibold text-fg">{opt.label}</span>
                  <span className="block text-[11px] text-muted">{opt.hint}</span>
                </span>
                {active && <span className="absolute right-2 top-2 grid size-5 place-items-center rounded-full bg-brand text-white"><Check size={12} /></span>}
              </button>
            );
          })}
        </div>
        <p className="mt-2 text-xs text-muted">
          Para atualizar o ícone do app já instalado na tela inicial, reinstale o app (remova e instale de novo).
        </p>
      </div>

      <label className="mt-5 flex cursor-pointer items-center justify-between gap-4 border-t border-line-soft pt-4">
        <span>
          <span className="block text-sm font-medium text-fg-2">Remover animações</span>
          <span className="block text-xs text-muted">Desliga movimentos e transições do site.</span>
        </span>
        <input
          checked={motionOff}
          className="size-5 accent-[var(--brand-c)]"
          onChange={(event) => {
            setMotionOff(event.target.checked);
            setMotionState(event.target.checked);
          }}
          type="checkbox"
        />
      </label>
    </section>
  );
}
