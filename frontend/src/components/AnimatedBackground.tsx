import { useEffect, useRef } from "react";

type Path = { y: number; amp: number; phase: number; speed: number; freq: number; alpha: number; width: number };
type Particle = { x: number; y: number; speed: number; size: number; phase: number; alpha: number };

const random = (min: number, max: number) => min + Math.random() * (max - min);

/** Reads the panel's brand color (--brand-rgb = "r g b") as a tuple, with a blue fallback. */
function readBrand(): [number, number, number] {
  const raw = getComputedStyle(document.documentElement).getPropertyValue("--brand-rgb").trim();
  const parts = raw.split(/[\s,]+/).map(Number).filter((n) => Number.isFinite(n));
  if (parts.length === 3) return [parts[0], parts[1], parts[2]];
  return [30, 156, 253];
}

/** Flowing "plexus" background: large-arc curved lines + drifting particles + a soft
 *  colour blob, all tinted with the current theme colour. Fixed, behind everything. */
export function AnimatedBackground() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let w = 0;
    let h = 0;
    let dpr = 1;
    let paths: Path[] = [];
    let particles: Particle[] = [];
    let raf = 0;
    let brand = readBrand();
    let frame = 0;

    const motionOff = () =>
      document.documentElement.dataset.motion === "off" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = window.innerWidth;
      h = window.innerHeight;
      canvas!.width = Math.round(w * dpr);
      canvas!.height = Math.round(h * dpr);
      canvas!.style.width = `${w}px`;
      canvas!.style.height = `${h}px`;
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0);
      brand = readBrand();

      paths = Array.from({ length: 9 }, () => ({
        y: random(h * 0.12, h * 0.92),
        amp: random(40, 140),
        phase: random(0, Math.PI * 2),
        speed: random(0.00012, 0.00032),
        freq: random(0.0022, 0.006),
        alpha: random(0.08, 0.24),
        width: random(0.5, 1.15),
      }));

      particles = Array.from({ length: Math.max(24, Math.round(w / 32)) }, () => ({
        x: random(0, w),
        y: random(h * 0.08, h * 0.95),
        speed: random(0.08, 0.45),
        size: random(0.5, 1.5),
        phase: random(0, 7),
        alpha: random(0.18, 0.6),
      }));
    }

    const curve = (path: Path, x: number, time: number) =>
      path.y +
      Math.sin(x * path.freq + path.phase + time * path.speed) * path.amp +
      Math.sin(x * path.freq * 0.43 - path.phase * 0.7 + time * path.speed * 0.62) * path.amp * 0.42;

    function draw(time: number) {
      const [r, g, b] = brand;
      ctx!.clearRect(0, 0, w, h);

      // Soft drifting colour blob.
      const bx = w * (0.5 + 0.18 * Math.sin(time * 0.00008));
      const by = h * (0.5 + 0.16 * Math.cos(time * 0.0001));
      const ambient = ctx!.createRadialGradient(bx, by, 0, bx, by, Math.max(w, h) * 0.6);
      ambient.addColorStop(0, `rgba(${r}, ${g}, ${b}, 0.08)`);
      ambient.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx!.fillStyle = ambient;
      ctx!.fillRect(0, 0, w, h);

      for (const path of paths) {
        ctx!.beginPath();
        for (let x = -10; x <= w + 10; x += 14) {
          const y = curve(path, x, time);
          if (x === -10) ctx!.moveTo(x, y);
          else ctx!.lineTo(x, y);
        }
        ctx!.lineWidth = path.width;
        ctx!.strokeStyle = `rgba(${r}, ${g}, ${b}, ${path.alpha})`;
        ctx!.shadowColor = `rgba(${r}, ${g}, ${b}, 0.6)`;
        ctx!.shadowBlur = 7;
        ctx!.stroke();
        ctx!.shadowBlur = 0;

        const gx = ((time * path.speed * 0.08 + path.phase * 90) % (w + 160)) - 80;
        const gy = curve(path, gx, time);
        const glow = ctx!.createRadialGradient(gx, gy, 0, gx, gy, 12);
        glow.addColorStop(0, "rgba(255, 255, 255, 0.85)");
        glow.addColorStop(0.2, `rgba(${r}, ${g}, ${b}, 0.45)`);
        glow.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);
        ctx!.fillStyle = glow;
        ctx!.beginPath();
        ctx!.arc(gx, gy, 12, 0, Math.PI * 2);
        ctx!.fill();
      }

      for (const particle of particles) {
        particle.x += particle.speed;
        particle.phase += 0.012;
        if (particle.x > w + 3) {
          particle.x = -3;
          particle.y = random(h * 0.08, h * 0.95);
        }
        const alpha = particle.alpha * (0.5 + 0.45 * Math.sin(particle.phase));
        ctx!.fillStyle = `rgba(${r}, ${g}, ${b}, ${alpha * 0.5})`;
        ctx!.beginPath();
        ctx!.arc(particle.x, particle.y, particle.size, 0, Math.PI * 2);
        ctx!.fill();
      }

      frame += 1;
      if (frame % 90 === 0) brand = readBrand(); // pick up theme/accent changes
      if (!motionOff()) raf = requestAnimationFrame(draw);
    }

    function start() {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(draw);
    }

    const onVisibility = () => {
      if (document.hidden) cancelAnimationFrame(raf);
      else if (!motionOff()) start();
    };

    resize();
    window.addEventListener("resize", resize, { passive: true });
    document.addEventListener("visibilitychange", onVisibility);
    if (motionOff()) draw(0);
    else start();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      id="plexus-bg"
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 -z-10 h-full w-full"
    />
  );
}
