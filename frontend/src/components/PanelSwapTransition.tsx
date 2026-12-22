import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * Efeito ao trocar FlashPost <-> FlashBot: uma onda da cor do tema sobe por baixo
 * cobrindo a tela e sai por cima, revelando o novo painel. Funciona no PC e no celular.
 * A rota (e o --brand-rgb) já mudaram quando a onda aparece, então ela usa a cor nova.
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
    timer.current = setTimeout(() => setVisible(false), 760);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [app]);

  if (!visible) return null;

  return createPortal(
    <div className="panel-swap pointer-events-none fixed inset-0 z-[90]" aria-hidden key={anim}>
      <div className="panel-swap-sheet">
        <svg className="panel-swap-wave" viewBox="0 0 1440 120" preserveAspectRatio="none">
          <path d="M0,120 L0,60 C240,0 480,120 720,70 C960,20 1200,100 1440,55 L1440,120 Z" />
        </svg>
      </div>
    </div>,
    document.body,
  );
}
