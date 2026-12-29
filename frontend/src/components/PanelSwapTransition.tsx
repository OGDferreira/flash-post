import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * Efeito ao trocar FlashPost <-> FlashBot: um painel neutro (vidro escuro, sem cor forte)
 * cobre a tela e desliza da direita para a esquerda, revelando o novo painel como se
 * estivesse por baixo. Suave, no PC e no celular.
 */
export function PanelSwapTransition({ app }: { app: string }) {
  const prev = useRef(app);
  const [anim, setAnim] = useState(0);
  const [visible, setVisible] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (prev.current === app) return;
    prev.current = app;
    const motionOff =
      document.documentElement.dataset.motion === "off" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (motionOff) return;
    setAnim((n) => n + 1);
    setVisible(true);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setVisible(false), 620);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [app]);

  if (!visible) return null;

  return createPortal(
    <div className="panel-swap pointer-events-none fixed inset-0 z-[90]" aria-hidden key={anim}>
      <div className="panel-swap-sheet">
        <svg className="panel-swap-wave" viewBox="0 0 90 1440" preserveAspectRatio="none">
          <path d="M0,0 L0,1440 L46,1440 C72,1320 20,1200 52,1080 C82,960 28,840 54,720 C80,600 24,480 50,360 C74,240 20,120 46,0 Z" />
        </svg>
      </div>
    </div>,
    document.body,
  );
}
