import { type PointerEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useUi } from "../lib/store";

export interface Palette { up: string; down: string; ink: string; ink2: string; ink3: string; line: string; surface: string; raised: string; lab: string; info: string; heat: string; ok: string; bad: string }

export function readPalette(): Palette {
  const s = getComputedStyle(document.documentElement);
  const v = (n: string) => s.getPropertyValue(n).trim();
  return { up: v("--up"), down: v("--down"), ink: v("--ink"), ink2: v("--ink-2"), ink3: v("--ink-3"), line: v("--line"), surface: v("--surface"), raised: v("--raised"), lab: v("--lab"), info: v("--info"), heat: v("--heat"), ok: v("--ok"), bad: v("--bad") };
}

export type Draw = (g: CanvasRenderingContext2D, w: number, h: number, p: Palette) => void;
export interface Hover { x: number; y: number; w: number; h: number }

/** A crisp canvas that redraws when its data, size or theme changes, with an optional hover read-out. */
export function Canvas({ height, draw, label, tip }: { height: number; draw: Draw; label: string; tip?: (h: Hover) => ReactNode }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const theme = useUi((s) => s.theme);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<Hover | null>(null);
  useEffect(() => {
    const box = ref.current?.parentElement;
    if (!box) return;
    const watch = new ResizeObserver(([e]) => setWidth(Math.floor(e?.contentRect.width ?? 0)));
    watch.observe(box);
    return () => watch.disconnect();
  }, []);
  useEffect(() => {
    const c = ref.current;
    if (!c || width < 10) return;
    const frame = requestAnimationFrame(() => {
      const ratio = window.devicePixelRatio || 1;
      if (c.width !== Math.round(width * ratio) || c.height !== Math.round(height * ratio)) {
        c.width = Math.round(width * ratio);
        c.height = Math.round(height * ratio);
      }
      const g = c.getContext("2d");
      if (!g) return;
      g.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.clearRect(0, 0, width, height);
      g.font = '11px "JetBrains Mono Variable", monospace';
      g.textBaseline = "middle";
      draw(g, width, height, readPalette());
    });
    return () => cancelAnimationFrame(frame);
  }, [draw, width, height, theme]);
  const move = (e: PointerEvent) => {
    const b = e.currentTarget.getBoundingClientRect();
    setHover({ x: e.clientX - b.left, y: e.clientY - b.top, w: b.width, h: b.height });
  };
  const content = hover && tip ? tip(hover) : null;
  return (
    <div className="canvas-box" style={{ height }} onPointerMove={tip ? move : undefined} onPointerLeave={() => setHover(null)}>
      <canvas ref={ref} role="img" aria-label={label} />
      {hover && content && <div className="tip" style={{ left: hover.x > hover.w * 0.6 ? undefined : hover.x + 14, right: hover.x > hover.w * 0.6 ? hover.w - hover.x + 14 : undefined, top: Math.max(4, Math.min(hover.y - 10, hover.h - 70)) }}>{content}</div>}
    </div>
  );
}

export const AXIS = 62;
export const FOOT = 20;

/** Round step for axis labels: 1, 2 or 5 times a power of ten. */
export function niceStep(span: number, count: number): number {
  const raw = span / Math.max(1, count);
  const base = 10 ** Math.floor(Math.log10(raw));
  const f = raw / base;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * base;
}

export function yAxis(g: CanvasRenderingContext2D, w: number, h: number, lo: number, hi: number, p: Palette, text: (v: number) => string) {
  const step = niceStep(hi - lo, h / 48);
  g.textAlign = "right";
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    const y = h - ((v - lo) / (hi - lo)) * h;
    if (y < 8 || y > h - 6) continue;
    g.fillStyle = p.line;
    g.fillRect(0, Math.round(y), w - AXIS, 1);
    g.fillStyle = p.ink3;
    g.fillText(text(v), w - 8, y);
  }
}

export function xAxis(g: CanvasRenderingContext2D, w: number, h: number, t0: number, t1: number, p: Palette, text: (t: number) => string) {
  const n = Math.max(2, Math.floor((w - AXIS) / 130));
  g.fillStyle = p.ink3;
  for (let i = 0; i <= n; i++) {
    g.textAlign = i === 0 ? "left" : i === n ? "right" : "center";
    g.fillText(text(t0 + ((t1 - t0) * i) / n), ((w - AXIS) * i) / n + (i === 0 ? 8 : 0), h - FOOT / 2);
  }
}
