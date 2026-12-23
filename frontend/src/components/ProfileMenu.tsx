import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Bell, Palette, UserRound, X } from "lucide-react";

import { AppearanceCard } from "@/components/AppearanceCard";
import { AccountSettingsCard } from "@/components/AccountSettingsCard";
import { IphoneWidgetCard } from "@/components/IphoneWidgetCard";
import { ChangePasswordCard } from "@/features/auth/ChangePasswordCard";
import { AffiliateLinkCard } from "@/features/affiliates/AffiliateLinkCard";
import { PushSwitch } from "@/components/PushSwitch";
import { useAuth } from "@/features/auth/AuthProvider";

type Panel = "tema" | "conta" | "notificacao";

const TITLES: Record<Panel, string> = {
  tema: "Tema",
  conta: "Conta",
  notificacao: "Notificações",
};

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return createPortal(
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/55 p-3 sm:p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div
        className="glass-modal modal-enter flex max-h-[90dvh] w-full max-w-lg flex-col overflow-hidden rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-line-soft px-4 py-3">
          <h3 className="text-base font-semibold text-fg">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar"
            className="grid size-8 place-items-center rounded-lg text-muted hover:bg-well hover:text-fg"
          >
            <X size={18} />
          </button>
        </div>
        <div className="overflow-y-auto px-4 py-4">{children}</div>
      </div>
    </div>,
    document.body,
  );
}

/** User menu: a trigger button that opens a dropdown (Tema / Conta / Notificações),
 *  each item opening its own settings modal. */
export function ProfileMenu({
  triggerClassName,
  triggerContent,
  menuPlacement = "top",
}: {
  triggerClassName: string;
  triggerContent: ReactNode;
  menuPlacement?: "top" | "bottom";
}) {
  const { user } = useAuth();
  const isOwner = user?.workspace_role === "OWNER" || user?.role === "SUPER_ADMIN";
  const [open, setOpen] = useState(false);
  const [panel, setPanel] = useState<Panel | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const items: { key: Panel; icon: ReactNode; label: string }[] = [
    { key: "tema", icon: <Palette size={16} />, label: "Tema" },
    { key: "conta", icon: <UserRound size={16} />, label: "Conta" },
    { key: "notificacao", icon: <Bell size={16} />, label: "Notificações" },
  ];

  return (
    <>
      <div ref={ref} className="relative">
        <button type="button" className={triggerClassName} onClick={() => setOpen((v) => !v)} aria-haspopup="menu" aria-expanded={open}>
          {triggerContent}
        </button>
        {open && (
          <div
            role="menu"
            className={`absolute left-0 z-40 w-44 overflow-hidden rounded-xl border border-line shadow-xl ${
              menuPlacement === "top" ? "bottom-full mb-2" : "top-full mt-2"
            }`}
            style={{ background: "var(--glass-fill-solid)" }}
          >
            {items.map((item) => (
              <button
                key={item.key}
                type="button"
                role="menuitem"
                onClick={() => {
                  setPanel(item.key);
                  setOpen(false);
                }}
                className="flex w-full items-center gap-3 px-4 py-3 text-left text-sm text-fg hover:bg-well"
              >
                <span className="shrink-0 text-muted">{item.icon}</span>
                {item.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {panel && (
        <Modal title={TITLES[panel]} onClose={() => setPanel(null)}>
          {panel === "tema" && <AppearanceCard />}
          {panel === "conta" && (
            <div className="space-y-5">
              <AccountSettingsCard />
              <ChangePasswordCard />
              <AffiliateLinkCard />
            </div>
          )}
          {panel === "notificacao" && (
            <div className="space-y-5">
              <PushSwitch />
              {isOwner && <IphoneWidgetCard />}
            </div>
          )}
        </Modal>
      )}
    </>
  );
}
