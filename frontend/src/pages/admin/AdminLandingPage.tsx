import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Globe, Pencil, Plus, Trash2 } from "lucide-react";
import { apiRequest } from "@/services/api";

type LPProject = {
  id: string;
  name: string;
  slug: string;
  created_at: string;
};

export function AdminLandingPage() {
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [createErr, setCreateErr] = useState<string | null>(null);

  const projects = useQuery({
    queryKey: ["landing", "projects"],
    queryFn: () => apiRequest<LPProject[]>("/api/admin/landing/projects"),
  });

  const createProject = useMutation({
    mutationFn: (p: { name: string; slug: string }) =>
      apiRequest<LPProject>("/api/admin/landing/projects", {
        method: "POST",
        body: JSON.stringify(p),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["landing", "projects"] });
      setShowCreate(false);
      setName("");
      setSlug("");
      setCreateErr(null);
    },
    onError: (e: Error) => setCreateErr(e.message),
  });

  const deleteProject = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/admin/landing/projects/${id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["landing", "projects"] }),
  });

  const handleCreate = () => {
    if (!name.trim() || !slug.trim()) {
      setCreateErr("Nome e slug são obrigatórios.");
      return;
    }
    createProject.mutate({ name: name.trim(), slug: slug.trim() });
  };

  const autoSlug = (n: string) =>
    n.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

  return (
    <div className="mx-auto max-w-3xl space-y-6 py-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-[-0.045em] text-fg sm:text-3xl">
            Landing pages
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Rascunho interno · visível apenas para super admins
          </p>
        </div>
        <button
          onClick={() => setShowCreate(true)}
          className="flex shrink-0 items-center gap-1.5 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white"
        >
          <Plus size={14} />
          Novo projeto
        </button>
      </div>

      {/* Create form */}
      {showCreate && (
        <div className="rounded-xl border border-line-soft bg-surface p-5 space-y-4">
          <p className="text-sm font-semibold text-fg">Novo projeto de landing page</p>
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-fg-2 mb-1">Nome do projeto</label>
              <input
                type="text"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (!slug || slug === autoSlug(name)) setSlug(autoSlug(e.target.value));
                }}
                placeholder="Ex: Campanha Janeiro 2025"
                className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:border-accent focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-fg-2 mb-1">
                Slug (URL: /lp/<span className="text-accent">{slug || "..."}</span>)
              </label>
              <input
                type="text"
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="ex: janeiro-2025"
                className="w-full rounded-lg border border-line-soft bg-surface-inset px-3 py-2 text-sm text-fg placeholder:text-muted focus:border-accent focus:outline-none"
              />
            </div>
          </div>
          {createErr && <p className="text-xs text-red-400">{createErr}</p>}
          <div className="flex gap-2">
            <button
              onClick={handleCreate}
              disabled={createProject.isPending}
              className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
            >
              {createProject.isPending ? "Criando…" : "Criar projeto"}
            </button>
            <button
              onClick={() => { setShowCreate(false); setCreateErr(null); }}
              className="rounded-lg border border-line-soft bg-surface px-4 py-2 text-sm text-muted hover:text-fg"
            >
              Cancelar
            </button>
          </div>
        </div>
      )}

      {/* Projects list */}
      {projects.isLoading && (
        <p className="text-sm text-muted">Carregando projetos…</p>
      )}
      {projects.data?.length === 0 && !showCreate && (
        <div className="rounded-xl border border-dashed border-line-soft p-10 text-center">
          <Globe size={32} className="mx-auto mb-3 text-muted" />
          <p className="text-sm font-medium text-fg">Nenhum projeto criado</p>
          <p className="mt-1 text-xs text-muted">
            Crie um projeto para começar a construir sua landing page.
          </p>
        </div>
      )}
      {(projects.data ?? []).map((p) => (
        <div
          key={p.id}
          className="flex items-center justify-between gap-4 rounded-xl border border-line-soft bg-surface px-5 py-4"
        >
          <div className="min-w-0">
            <p className="truncate font-semibold text-fg">{p.name}</p>
            <p className="text-xs text-muted">/lp/{p.slug}</p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <a
              href={`/lp/${p.slug}`}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1 rounded-lg border border-line-soft bg-surface px-3 py-1.5 text-xs text-muted hover:text-fg"
            >
              <ExternalLink size={12} />
              Ver
            </a>
            <Link
              to={`/admin/landing/${p.id}`}
              className="flex items-center gap-1 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white"
            >
              <Pencil size={12} />
              Editar
            </Link>
            <button
              onClick={() => {
                if (confirm(`Excluir projeto "${p.name}"?`)) {
                  deleteProject.mutate(p.id);
                }
              }}
              className="flex items-center rounded-lg border border-line-soft bg-surface p-1.5 text-muted hover:text-red-400"
            >
              <Trash2 size={14} />
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
