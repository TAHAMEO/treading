import { useCallback } from "react";
import { atDay, atMinute, atShort } from "../lib/format";
import { AXIS, Canvas, FOOT, type Hover, type Palette, xAxis, yAxis } from "./canvas";

export interface LineSeries { name: string; points: [number, number][]; tone: "main" | "quiet" | "quiet2" | "quiet3"; step?: boolean }

const color = (p: Palette, t: LineSeries["tone"]) => (t === "main" ? p.up : t === "quiet" ? p.ink2 : p.ink3);
const DAY = 86_400_000;
const LONG = 60 * DAY;
const DASHES: Record<LineSeries["tone"], number[]> = { main: [], quiet: [], quiet2: [5, 4], quiet3: [1, 3] };

function nearest(points: [number, number][], t: number): [number, number] | undefined {
  let best: [number, number] | undefined;
  for (const q of points) if (q[0] <= t || !best) best = q;
  return best;
}

/** One axis, thin lines. The line that matters is coloured; the ones it is compared with stay grey. */
export function LineChart({ series, height, format, label, zero }: { series: LineSeries[]; height: number; format: (v: number) => string; label: string; zero?: boolean }) {
  const all = series.flatMap((s) => s.points);
  const ys = all.map((q) => q[1]);
  if (zero) ys.push(0);
  let lo = Math.min(...ys);
  let hi = Math.max(...ys);
  const pad = (hi - lo || Math.abs(hi) * 0.01 || 1) * 0.08;
  lo -= pad;
  hi += pad;
  const t0 = Math.min(...all.map((q) => q[0]));
  const t1 = Math.max(...all.map((q) => q[0]), t0 + 1);
  const draw = useCallback(
    (g: CanvasRenderingContext2D, w: number, h: number, p: Palette) => {
      const H = h - FOOT;
      const x = (t: number) => ((t - t0) / (t1 - t0)) * (w - AXIS);
      const y = (v: number) => H - ((v - lo) / (hi - lo)) * H;
      yAxis(g, w, H, lo, hi, p, format);
      xAxis(g, w, h, t0, t1, p, t1 - t0 > LONG ? atDay : t1 - t0 > DAY ? atShort : atMinute);
      if (zero) {
        g.fillStyle = p.ink3;
        g.fillRect(0, Math.round(y(0)), w - AXIS, 1);
      }
      for (const s of [...series].reverse()) {
        g.strokeStyle = color(p, s.tone);
        g.lineWidth = s.tone === "main" ? 2 : 1.5;
        g.lineJoin = "round";
        g.setLineDash(DASHES[s.tone]);
        g.beginPath();
        let before = 0;
        s.points.forEach(([t, v], i) => {
          if (i === 0) g.moveTo(x(t), y(v));
          else {
            if (s.step) g.lineTo(x(t), y(before));
            g.lineTo(x(t), y(v));
          }
          before = v;
        });
        g.stroke();
      }
      g.setLineDash([]);
    },
    [series, lo, hi, t0, t1, zero, format],
  );
  const tip = ({ x, w }: Hover) => {
    const t = t0 + (Math.min(x, w - AXIS) / (w - AXIS)) * (t1 - t0);
    return (
      <>
        <div className="faint">{atShort(t)}</div>
        {series.map((s) => {
          const q = nearest(s.points, t);
          return <div key={s.name}>{s.name} <span className="num">{q && q[0] <= t ? format(q[1]) : "–"}</span></div>;
        })}
      </>
    );
  };
  return (
    <>
      <Canvas height={height} draw={draw} label={label} tip={tip} />
      {series.length > 1 && (
        <div className="legend" style={{ padding: "8px 16px 0" }}>
          {series.map((s) => <span key={s.name}><i className="line" style={{ background: s.tone === "main" ? "var(--up)" : "none", borderTop: s.tone === "main" ? 0 : `2px ${s.tone === "quiet" ? "solid" : s.tone === "quiet2" ? "dashed" : "dotted"} var(--ink-2)` }} />{s.name}</span>)}
        </div>
      )}
    </>
  );
}

/** The last day as one shape. The number beside it carries the exact change. */
export function AreaSpark({ values, up }: { values: number[]; up: boolean }) {
  const lo = Math.min(...values);
  const span = Math.max(...values) - lo || 1;
  const d = values.map((v, i) => `${i ? "L" : "M"}${((i / (values.length - 1)) * 200).toFixed(1)} ${(48 - ((v - lo) / span) * 42).toFixed(1)}`).join("");
  const color = up ? "up" : "down";
  return <svg className="area" viewBox="0 0 200 54" preserveAspectRatio="none" aria-hidden="true"><path d={`${d}L200 54L0 54Z`} fill={`var(--${color}-soft)`} /><path d={d} fill="none" stroke={`var(--${color})`} strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" /></svg>;
}
