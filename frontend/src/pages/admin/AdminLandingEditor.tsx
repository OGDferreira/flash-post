import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Plus, RefreshCw, Save, Trash2, Upload, X } from "lucide-react";
import { apiRequest, getCsrfToken } from "@/services/api";

type Plan = {
  id: string;
  name: string;
  price: number;
  tag: string;
  image: string;
  checkout_url: string;
  featured: boolean;
  benefits: string[];
};

type LPConfig = {
  template: string;
  headline: string;
  headline_highlight: string;
  subheadline: string;
  cta_text: string;
  badge_text: string;
  bg_image: string;
  plans: Plan[];
};

const DEFAULT_CONFIG: LPConfig = {
  template: "default",
  headline: "",
  headline_highlight: "",
  subheadline: "",
  cta_text: "",
  badge_text: "",
  bg_image: "",
  plans: [],
};

async function uploadImage(file: File): Promise<string> {
  let csrf = getCsrfToken();
  if (!csrf) {
    const r = await fetch("/api/auth/csrf", { credentials: "same-origin", headers: { Accept: "application/json" } });
    const body = (await r.json()) as { csrf_token: string };
    csrf = body.csrf_token;
  }
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/admin/landing/upload-image", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": csrf },
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error((err as { detail?: string }).detail ?? "Falha no upload");
  }
  return ((await res.json()) as { url: string }).url;
}

function ImageInput({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const handleFile = async (file: File) => {
    setUploading(true); setErr(null);
    try { onChange(await uploadImage(file)); }
    catch (e) { setErr(e instanceof Error ? e.message : "Erro no upload"); }
    finally { setUploading(false); }
  };

  return (
    <div className="space-y-1.5">
      <label className="block text-xs font-medium text-fg-2">{label}</label>
      <input
        type="url"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="https://..."
        className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:border-accent focus:outline-none"
      />
      <div className="flex gap-2">
        <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp,image/gif,image/avif" className="hidden"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) void handleFile(f); e.target.value = ""; }}
        />
        <button type="button" disabled={uploading} onClick={() => fileRef.current?.click()}
          className="flex items-center gap-1.5 rounded-lg border border-line-soft bg-surface px-3 py-1.5 text-xs text-muted hover:text-fg disabled:opacity-50"
        >
          <Upload size={12} />
          {uploading ? "Enviando…" : "Selecionar arquivo"}
        </button>
      </div>
      {err && <p className="text-xs text-red-400">{err}</p>}
      {value && (
        <img src={value} alt="" className="mt-1 h-20 w-full rounded-lg object-cover border border-line-soft"
          onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = "none"; }}
        />
      )}
    </div>
  );
}

type EditSection = "hero" | "bg" | `plan-${number}`;

export function AdminLandingEditor() {
  const { projectId } = useParams<{ projectId: string }>();
  const qc = useQueryClient();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [draft, setDraft] = useState<LPConfig | null>(null);
  const [activeSection, setActiveSection] = useState<EditSection | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [iframeKey, setIframeKey] = useState(0);

  const config = useQuery({
    queryKey: ["landing", "projects", projectId, "config"],
    queryFn: () => apiRequest<LPConfig>(`/api/admin/landing/projects/${projectId}/config`),
    enabled: !!projectId,
  });

  if (config.data && draft === null) {
    setDraft({ ...DEFAULT_CONFIG, ...config.data });
  }

  const save = useMutation({
    mutationFn: (payload: LPConfig) =>
      apiRequest<LPConfig>(`/api/admin/landing/projects/${projectId}/config`, {
        method: "PUT",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["landing", "projects", projectId, "config"] });
      setIframeKey((k) => k + 1);
    },
  });

  const current = draft ?? DEFAULT_CONFIG;

  // Send live preview to iframe whenever draft changes
  useEffect(() => {
    if (!draft) return;
    const iframe = iframeRef.current;
    if (!iframe?.contentWindow) return;
    iframe.contentWindow.postMessage({ type: "lp:preview", config: draft }, "*");
  }, [draft]);

  // Listen for edit section messages from iframe
  useEffect(() => {
    const handler = (e: MessageEvent) => {
      if (!e.data || e.data.type !== "lp:edit") return;
      setActiveSection(e.data.section as EditSection);
      setPanelOpen(true);
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, []);

  const updateDraft = useCallback(<K extends keyof LPConfig>(key: K, value: LPConfig[K]) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
  }, []);

  const updatePlan = useCallback((idx: number, patch: Partial<Plan>) => {
    setDraft((prev) => {
      if (!prev) return prev;
      const plans = prev.plans.map((p, i) => (i === idx ? { ...p, ...patch } : p));
      return { ...prev, plans };
    });
  }, []);

  const addPlan = () => {
    setDraft((prev) => {
      if (!prev) return prev;
      const newPlan: Plan = { id: Date.now().toString(), name: "Novo Plano", price: 0, tag: "", image: "", checkout_url: "", featured: false, benefits: ["Benefício 1"] };
      return { ...prev, plans: [...prev.plans, newPlan] };
    });
  };

  const removePlan = (idx: number) => {
    setDraft((prev) => {
      if (!prev) return prev;
      return { ...prev, plans: prev.plans.filter((_, i) => i !== idx) };
    });
  };

  const activePlanIdx = activeSection?.startsWith("plan-")
    ? Number(activeSection.replace("plan-", ""))
    : null;

  return (
    <div className="fixed inset-0 flex flex-col bg-bg" style={{ zIndex: 100 }}>
      {/* Toolbar */}
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line-soft bg-surface px-4 py-2">
        <div className="flex items-center gap-3">
          <Link to="/admin/landing" className="flex items-center gap-1 text-sm text-muted hover:text-fg">
            <ArrowLeft size={16} />
            Projetos
          </Link>
          <span className="text-muted">/</span>
          <span className="text-sm font-semibold text-fg truncate max-w-[200px]">
            {config.isLoading ? "…" : "Editor"}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setIframeKey((k) => k + 1)}
            className="flex items-center gap-1 rounded-lg border border-line-soft bg-surface px-3 py-1.5 text-xs text-muted hover:text-fg"
          >
            <RefreshCw size={12} />
            Recarregar
          </button>
          <a
            href={`/lp`}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 rounded-lg border border-line-soft bg-surface px-3 py-1.5 text-xs text-muted hover:text-fg"
          >
            <ExternalLink size={12} />
            Ver live
          </a>
          {save.isError && <span className="text-xs text-red-400">Erro ao salvar</span>}
          {save.isSuccess && <span className="text-xs text-green-400">Salvo!</span>}
          <button
            onClick={() => { if (draft) save.mutate(draft); }}
            disabled={save.isPending || !draft}
            className="flex items-center gap-1.5 rounded-lg bg-accent px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-60"
          >
            <Save size={14} />
            {save.isPending ? "Salvando…" : "Salvar"}
          </button>
        </div>
      </div>

      {/* Main area: iframe + edit panel */}
      <div className="flex flex-1 min-h-0 relative">
        {/* Iframe fills everything */}
        <iframe
          key={iframeKey}
          ref={iframeRef}
          src={`/lp?edit=1`}
          title="Preview landing page"
          className="flex-1 border-0"
          onLoad={() => {
            // Send config on load
            if (draft) {
              iframeRef.current?.contentWindow?.postMessage({ type: "lp:preview", config: draft }, "*");
            }
          }}
        />

        {/* Slide-in edit panel */}
        {panelOpen && (
          <div className="absolute right-0 top-0 h-full w-[360px] bg-surface border-l border-line-soft flex flex-col shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between gap-2 border-b border-line-soft px-4 py-3 shrink-0">
              <span className="text-sm font-semibold text-fg">
                {activeSection === "hero" && "Editar Hero"}
                {activeSection === "bg" && "Imagem de fundo"}
                {activePlanIdx !== null && `Plano ${activePlanIdx + 1}`}
              </span>
              <button onClick={() => setPanelOpen(false)} className="text-muted hover:text-fg">
                <X size={16} />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {/* Hero section */}
              {activeSection === "hero" && (
                <>
                  <Field label="Badge" value={current.badge_text} onChange={(v) => updateDraft("badge_text", v)} />
                  <Field label="Título principal" value={current.headline} onChange={(v) => updateDraft("headline", v)} />
                  <Field label="Título destaque (cor rosa)" value={current.headline_highlight} onChange={(v) => updateDraft("headline_highlight", v)} />
                  <Field label="Subtítulo" value={current.subheadline} onChange={(v) => updateDraft("subheadline", v)} multiline />
                  <Field label="Texto do botão CTA" value={current.cta_text} onChange={(v) => updateDraft("cta_text", v)} />
                </>
              )}

              {/* Background section */}
              {activeSection === "bg" && (
                <ImageInput label="Imagem de fundo do hero" value={current.bg_image} onChange={(v) => updateDraft("bg_image", v)} />
              )}

              {/* Plan section */}
              {activePlanIdx !== null && current.plans[activePlanIdx] && (
                <PlanEditor
                  plan={current.plans[activePlanIdx]}
                  onChange={(patch) => updatePlan(activePlanIdx, patch)}
                  onRemove={() => { removePlan(activePlanIdx); setPanelOpen(false); }}
                />
              )}
            </div>
          </div>
        )}
      </div>

      {/* Quick-access tabs at bottom */}
      <div className="shrink-0 flex gap-1 overflow-x-auto border-t border-line-soft bg-surface px-3 py-2">
        <TabBtn label="Hero" active={activeSection === "hero" && panelOpen} onClick={() => { setActiveSection("hero"); setPanelOpen(true); }} />
        <TabBtn label="Fundo" active={activeSection === "bg" && panelOpen} onClick={() => { setActiveSection("bg"); setPanelOpen(true); }} />
        {current.plans.map((p, i) => (
          <TabBtn key={p.id} label={p.name || `Plano ${i + 1}`} active={activeSection === `plan-${i}` && panelOpen} onClick={() => { setActiveSection(`plan-${i}` as EditSection); setPanelOpen(true); }} />
        ))}
        <button
          onClick={addPlan}
          className="flex items-center gap-1 rounded-lg border border-dashed border-line-soft px-3 py-1 text-xs text-muted hover:text-fg shrink-0"
        >
          <Plus size={11} />
          Plano
        </button>
      </div>
    </div>
  );
}

function Field({ label, value, onChange, multiline }: { label: string; value: string; onChange: (v: string) => void; multiline?: boolean }) {
  const cls = "w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:border-accent focus:outline-none";
  return (
    <div className="space-y-1">
      <label className="block text-xs font-medium text-fg-2">{label}</label>
      {multiline
        ? <textarea value={value} onChange={(e) => onChange(e.target.value)} rows={3} className={cls} />
        : <input type="text" value={value} onChange={(e) => onChange(e.target.value)} className={cls} />
      }
    </div>
  );
}

function TabBtn({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={`shrink-0 rounded-lg px-3 py-1 text-xs font-medium transition-colors ${active ? "bg-accent text-white" : "border border-line-soft bg-surface text-muted hover:text-fg"}`}
    >
      {label}
    </button>
  );
}

function PlanEditor({ plan, onChange, onRemove }: { plan: Plan; onChange: (p: Partial<Plan>) => void; onRemove: () => void }) {
  const [benefit, setBenefit] = useState("");
  return (
    <div className="space-y-4">
      <Field label="Nome do plano" value={plan.name} onChange={(v) => onChange({ name: v })} />
      <div className="space-y-1">
        <label className="block text-xs font-medium text-fg-2">Preço (R$/mês)</label>
        <input
          type="number"
          value={plan.price}
          onChange={(e) => onChange({ price: Number(e.target.value) })}
          className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg focus:border-accent focus:outline-none"
        />
      </div>
      <Field label="Tag (ex: mais vendido)" value={plan.tag} onChange={(v) => onChange({ tag: v })} />
      <div className="flex items-center gap-2">
        <input id="featured" type="checkbox" checked={plan.featured} onChange={(e) => onChange({ featured: e.target.checked })} className="accent-accent" />
        <label htmlFor="featured" className="text-xs text-fg-2">Plano destaque (borda rosa)</label>
      </div>
      <ImageInput label="Imagem do plano" value={plan.image} onChange={(v) => onChange({ image: v })} />
      <Field label="URL de checkout direto" value={plan.checkout_url} onChange={(v) => onChange({ checkout_url: v })} />

      {/* Benefits */}
      <div className="space-y-2">
        <label className="block text-xs font-medium text-fg-2">Benefícios</label>
        {plan.benefits.map((b, i) => (
          <div key={i} className="flex gap-1">
            <input
              type="text"
              value={b}
              onChange={(e) => {
                const bs = [...plan.benefits];
                bs[i] = e.target.value;
                onChange({ benefits: bs });
              }}
              className="flex-1 rounded-lg border border-line-soft bg-surface-inset px-3 py-1.5 text-xs text-fg focus:border-accent focus:outline-none"
            />
            <button onClick={() => onChange({ benefits: plan.benefits.filter((_, j) => j !== i) })}
              className="rounded border border-line-soft bg-surface p-1.5 text-muted hover:text-red-400"
            >
              <Trash2 size={11} />
            </button>
          </div>
        ))}
        <div className="flex gap-1">
          <input
            type="text"
            value={benefit}
            onChange={(e) => setBenefit(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && benefit.trim()) {
                onChange({ benefits: [...plan.benefits, benefit.trim()] });
                setBenefit("");
              }
            }}
            placeholder="Adicionar benefício (Enter)"
            className="flex-1 rounded-lg border border-dashed border-line-soft bg-surface-inset px-3 py-1.5 text-xs text-fg placeholder:text-muted focus:border-accent focus:outline-none"
          />
          <button
            onClick={() => { if (benefit.trim()) { onChange({ benefits: [...plan.benefits, benefit.trim()] }); setBenefit(""); }}}
            className="rounded border border-line-soft bg-surface px-2 py-1.5 text-muted hover:text-fg"
          >
            <Plus size={12} />
          </button>
        </div>
      </div>

      <button
        onClick={onRemove}
        className="flex items-center gap-1.5 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-1.5 text-xs text-red-400 hover:bg-red-500/20"
      >
        <Trash2 size={12} />
        Remover plano
      </button>
    </div>
  );
}
