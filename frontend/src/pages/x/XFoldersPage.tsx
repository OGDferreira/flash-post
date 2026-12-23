import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Folder, Pencil, Plus, Trash2, Twitter, Users, X } from "lucide-react";

import { EmptyState, ErrorState, LoadingState } from "@/components/PageState";
import { confirmAction } from "@/lib/confirm";
import {
  createXFolder,
  deleteXFolder,
  fetchXFolders,
  updateXFolder,
  xFoldersQueryKey,
  type XFolder,
} from "@/features/x/api";

function FolderCard({
  folder,
  onEdit,
  onDelete,
}: {
  folder: XFolder;
  onEdit: (f: XFolder) => void;
  onDelete: (f: XFolder) => void;
}) {
  return (
    <div className="dashboard-card rounded-xl">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-3">
          <div className="size-9 rounded-lg bg-surface-raised flex items-center justify-center">
            <Folder size={16} className="text-fg-2" />
          </div>
          <div>
            <p className="font-semibold text-sm text-fg">{folder.name}</p>
            <p className="text-xs text-muted mt-0.5 flex items-center gap-1">
              <Users size={10} />
              {folder.accounts.length} conta{folder.accounts.length !== 1 ? "s" : ""}
            </p>
          </div>
        </div>
        <div className="flex gap-1 shrink-0">
          <button
            className="p-1.5 rounded-lg hover:bg-surface-raised transition-colors text-muted hover:text-fg"
            onClick={() => onEdit(folder)}
            type="button"
            title="Renomear pasta"
          >
            <Pencil size={14} />
          </button>
          <button
            className="p-1.5 rounded-lg hover:bg-red-950/50 transition-colors text-muted hover:text-red-400"
            onClick={() => onDelete(folder)}
            type="button"
            title="Excluir pasta"
          >
            <Trash2 size={14} />
          </button>
        </div>
      </div>
      {folder.accounts.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {folder.accounts.slice(0, 6).map((acc) => (
            <div key={acc.id} className="flex items-center gap-1.5 rounded-full bg-surface-raised/80 px-2.5 py-1 text-xs text-fg-2">
              {acc.profile_image_url ? (
                <img src={acc.profile_image_url} alt="" className="size-4 rounded-full object-cover" />
              ) : (
                <div className="size-4 rounded-full bg-zinc-600 flex items-center justify-center">
                  <Twitter size={8} className="text-fg" />
                </div>
              )}
              @{acc.username}
            </div>
          ))}
          {folder.accounts.length > 6 && (
            <span className="rounded-full bg-surface-raised/80 px-2.5 py-1 text-xs text-muted">
              +{folder.accounts.length - 6} mais
            </span>
          )}
        </div>
      )}
    </div>
  );
}

function FolderModal({
  initial,
  onClose,
  onSave,
  saving,
}: {
  initial?: string;
  onClose: () => void;
  onSave: (name: string) => void;
  saving: boolean;
}) {
  const [name, setName] = useState(initial ?? "");
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-sm rounded-2xl border border-line bg-zinc-950 p-6 shadow-2xl">
        <div className="flex items-center justify-between mb-5">
          <h2 className="font-bold text-fg">{initial ? "Renomear pasta" : "Nova pasta"}</h2>
          <button className="text-muted hover:text-fg" onClick={onClose} type="button">
            <X size={18} />
          </button>
        </div>
        <input
          autoFocus
          className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-fg placeholder-zinc-500 focus:outline-none focus:ring-1 focus:ring-zinc-500"
          placeholder="Nome da pasta"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) onSave(name.trim()); }}
        />
        <div className="flex gap-2 mt-4">
          <button
            className="flex-1 rounded-lg border border-line py-2 text-sm text-fg-2 hover:bg-surface-raised transition-colors"
            onClick={onClose}
            type="button"
          >
            Cancelar
          </button>
          <button
            className="flex-1 rounded-lg bg-white py-2 text-sm font-semibold text-black hover:bg-zinc-100 transition-colors disabled:opacity-50"
            disabled={!name.trim() || saving}
            onClick={() => onSave(name.trim())}
            type="button"
          >
            {saving ? "Salvando…" : "Salvar"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function XFoldersPage() {
  const qc = useQueryClient();
  const [editing, setEditing] = useState<XFolder | null>(null);
  const [creating, setCreating] = useState(false);

  const folders = useQuery({ queryKey: xFoldersQueryKey, queryFn: fetchXFolders });

  const create = useMutation({
    mutationFn: (name: string) => createXFolder(name),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: xFoldersQueryKey }); setCreating(false); },
  });

  const rename = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => updateXFolder(id, name),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: xFoldersQueryKey }); setEditing(null); },
  });

  const remove = useMutation({
    mutationFn: (id: string) => deleteXFolder(id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: xFoldersQueryKey }),
  });

  const handleDelete = async (folder: XFolder) => {
    const ok = await confirmAction(`Excluir a pasta "${folder.name}"?`);
    if (ok) remove.mutate(folder.id);
  };

  if (folders.isLoading) return <LoadingState fullscreen label="Carregando pastas X" />;
  if (folders.error) return <ErrorState message="Não foi possível carregar as pastas." onRetry={() => void folders.refetch()} />;

  const list = folders.data?.folders ?? [];

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="size-9 rounded-xl bg-surface-raised flex items-center justify-center">
            <Folder size={18} className="text-fg" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-fg">Pastas X</h1>
            <p className="text-xs text-muted">Organize suas contas X em grupos</p>
          </div>
        </div>
        <button
          className="flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors"
          onClick={() => setCreating(true)}
          type="button"
        >
          <Plus size={14} /> Nova pasta
        </button>
      </div>

      {list.length === 0 ? (
        <EmptyState
          icon={<Folder size={32} className="text-muted" />}
          message="Nenhuma pasta criada Crie pastas para agrupar suas contas X e aplicar loops por grupo."
          action={
            <button
              className="mt-4 flex items-center gap-2 bg-white text-black text-sm font-semibold rounded-lg px-4 py-2 hover:bg-zinc-100 transition-colors"
              onClick={() => setCreating(true)}
              type="button"
            >
              <Plus size={14} /> Criar primeira pasta
            </button>
          }
        />
      ) : (
        <div className="space-y-3">
          {list.map((folder) => (
            <FolderCard
              key={folder.id}
              folder={folder}
              onEdit={setEditing}
              onDelete={handleDelete}
            />
          ))}
        </div>
      )}

      {creating && (
        <FolderModal
          onClose={() => setCreating(false)}
          onSave={(name) => create.mutate(name)}
          saving={create.isPending}
        />
      )}
      {editing && (
        <FolderModal
          initial={editing.name}
          onClose={() => setEditing(null)}
          onSave={(name) => rename.mutate({ id: editing.id, name })}
          saving={rename.isPending}
        />
      )}
    </div>
  );
}
