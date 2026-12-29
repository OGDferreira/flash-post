import { useState, useCallback, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Image, RefreshCw, Save, Upload } from "lucide-react";
import { apiRequest, getCsrfToken } from "@/services/api";

type LandingConfig = {
  bg_image: string;
  plan_mensal_image: string;
  plan_premium_image: string;
  plan_vip_image: string;
  plan_mensal_checkout: string;
  plan_premium_checkout: string;
  plan_vip_checkout: string;
};

const DEFAULT_CONFIG: LandingConfig = {
  bg_image: "",
  plan_mensal_image: "",
  plan_premium_image: "",
  plan_vip_image: "",
  plan_mensal_checkout: "",
  plan_premium_checkout: "",
  plan_vip_checkout: "",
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
  const data = (await res.json()) as { url: string };
  return data.url;
}

function ImageField({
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
  const [uploadError, setUploadError] = useState<string | null>(null);

  const handleFile = async (file: File) => {
    setUploading(true);
    setUploadError(null);
    try {
      const url = await uploadImage(file);
      onChange(url);
    } catch (e) {
      setUploadError(e instanceof Error ? e.message : "Erro no upload");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-1.5">
      <label className="block text-xs font-medium text-fg-2">{label}</label>
      <div className="flex gap-2">
        <input
          type="url"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="https://... ou selecione arquivo abaixo"
          className="min-w-0 flex-1 rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:border-accent focus:outline-none"
        />
        {value && (
          <a
            href={value}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 rounded-lg border border-line-soft bg-surface px-2.5 py-2 text-xs text-muted hover:text-fg"
          >
            <ExternalLink size={13} />
          </a>
        )}
      </div>
      <div>
        <input
          ref={fileRef}
          type="file"
          accept="image/jpeg,image/png,image/webp,image/gif,image/avif"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void handleFile(f);
            e.target.value = "";
          }}
        />
        <button
          type="button"
          disabled={uploading}
          onClick={() => fileRef.current?.click()}
          className="flex items-center gap-1.5 rounded-lg border border-line-soft bg-surface px-3 py-1.5 text-xs text-muted hover:text-fg disabled:opacity-50"
        >
          <Upload size={12} />
          {uploading ? "Enviando…" : "Selecionar do dispositivo"}
        </button>
        {uploadError && <p className="mt-1 text-xs text-red-400">{uploadError}</p>}
      </div>
      {value && (
        <img
          src={value}
          alt=""
          className="mt-1 h-20 w-full rounded-lg object-cover border border-line-soft"
          onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = "none"; }}
        />
      )}
    </div>
  );
}

function UrlField({
  label,
  hint,
  value,
  onChange,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div className="space-y-1.5">
      <label className="block text-xs font-medium text-fg-2">
        {label}
        {hint && <span className="ml-1 text-muted">({hint})</span>}
      </label>
      <input
        type="url"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="https://..."
        className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:border-accent focus:outline-none"
      />
    </div>
  );
}

export function AdminLandingPage() {
  const qc = useQueryClient();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [form, setForm] = useState<LandingConfig | null>(null);
  const [previewKey, setPreviewKey] = useState(0);

  const config = useQuery({
    queryKey: ["landing", "config"],
    queryFn: () => apiRequest<LandingConfig>("/api/landing/config"),
    select: (data) => ({ ...DEFAULT_CONFIG, ...data }),
  });

  // Initialise form from server once
  if (config.data && form === null) {
    setForm(config.data);
  }

  const save = useMutation({
    mutationFn: (payload: LandingConfig) =>
      apiRequest<LandingConfig>("/api/admin/landing/config", {
        method: "PUT",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["landing", "config"] });
      setPreviewKey((k) => k + 1);
    },
  });

  const update = useCallback(
    <K extends keyof LandingConfig>(key: K) =>
      (value: LandingConfig[K]) =>
        setForm((prev) => (prev ? { ...prev, [key]: value } : prev)),
    [],
  );

  const handleSave = () => {
    if (form) save.mutate(form);
  };

  const refreshPreview = () => setPreviewKey((k) => k + 1);

  const current = form ?? DEFAULT_CONFIG;

  return (
    <div className="flex h-[calc(100vh-5rem)] flex-col gap-4 overflow-hidden">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div>
          <h2 className="mt-2 text-2xl font-semibold tracking-[-0.045em] text-fg sm:text-3xl">
            Landing pages
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Rascunho interno · visível apenas para super admins
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={refreshPreview}
            className="flex items-center gap-1.5 rounded-lg border border-line-soft bg-surface px-3 py-2 text-sm text-muted hover:text-fg"
          >
            <RefreshCw size={14} />
            Atualizar preview
          </button>
          <a
            href="/lp"
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1.5 rounded-lg border border-line-soft bg-surface px-3 py-2 text-sm text-muted hover:text-fg"
          >
            <ExternalLink size={14} />
            Abrir página
          </a>
          <button
            onClick={handleSave}
            disabled={save.isPending}
            className="flex items-center gap-1.5 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
          >
            <Save size={14} />
            {save.isPending ? "Salvando…" : "Salvar"}
          </button>
        </div>
      </div>

      {save.isError && (
        <p className="text-sm text-red-400">Erro ao salvar. Tente novamente.</p>
      )}
      {save.isSuccess && (
        <p className="text-sm text-green-400">Salvo! Preview atualizado.</p>
      )}

      {/* Two-column layout */}
      <div className="flex min-h-0 flex-1 gap-4">
        {/* Left: editor panel */}
        <div className="w-[340px] shrink-0 overflow-y-auto space-y-6 pr-1">
          {/* Background */}
          <section className="rounded-xl border border-line-soft bg-surface p-4 space-y-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-fg">
              <Image size={15} />
              Background do hero
            </div>
            <ImageField
              label="URL da imagem de fundo"
              value={current.bg_image}
              onChange={update("bg_image")}
            />
          </section>

          {/* Plans */}
          <section className="rounded-xl border border-line-soft bg-surface p-4 space-y-5">
            <div className="text-sm font-semibold text-fg">Planos</div>

            <div className="space-y-3">
              <p className="text-xs font-semibold text-muted uppercase tracking-wider">Mensal — R$49</p>
              <ImageField
                label="Foto do plano"
                value={current.plan_mensal_image}
                onChange={update("plan_mensal_image")}
              />
              <UrlField
                label="URL do checkout"
                hint="direto; vazio usa /api/create-checkout-session"
                value={current.plan_mensal_checkout}
                onChange={update("plan_mensal_checkout")}
              />
            </div>

            <div className="border-t border-line-soft pt-4 space-y-3">
              <p className="text-xs font-semibold text-muted uppercase tracking-wider">Pack Premium — R$249</p>
              <ImageField
                label="Foto do plano"
                value={current.plan_premium_image}
                onChange={update("plan_premium_image")}
              />
              <UrlField
                label="URL do checkout"
                hint="direto; vazio usa /api/create-checkout-session"
                value={current.plan_premium_checkout}
                onChange={update("plan_premium_checkout")}
              />
            </div>

            <div className="border-t border-line-soft pt-4 space-y-3">
              <p className="text-xs font-semibold text-muted uppercase tracking-wider">VIP Personalizado — R$299</p>
              <ImageField
                label="Foto do plano"
                value={current.plan_vip_image}
                onChange={update("plan_vip_image")}
              />
              <UrlField
                label="URL do checkout"
                hint="direto; vazio usa /api/create-checkout-session"
                value={current.plan_vip_checkout}
                onChange={update("plan_vip_checkout")}
              />
            </div>
          </section>

          <p className="text-xs text-muted pb-4">
            Cole a URL de qualquer imagem hospedada (R2, CDN, Imgur, etc.). Clique em Salvar e o preview ao lado atualiza.
          </p>
        </div>

        {/* Right: iframe preview */}
        <div className="flex-1 min-w-0 overflow-hidden rounded-xl border border-line-soft bg-surface-inset">
          <iframe
            key={previewKey}
            ref={iframeRef}
            src="/lp"
            title="Preview landing page"
            className="h-full w-full border-0"
          />
        </div>
      </div>
    </div>
  );
}
