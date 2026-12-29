import { useCallback } from "react";
import { price, share } from "../lib/format";
import type { Expect } from "../lib/types";
import { AXIS, Canvas, FOOT, type Hover, type Palette, yAxis } from "./canvas";

const LEFT = 8;
const pct = (v: number) => `${price(v * 100, 0)}%`;

/** Thousands of drawn years as one fan: the middle line, half of all years, and nine in ten years. */
export function FanChart({ e, height }: { e: Expect; height: number }) {
  const { fan, points, trades } = e;
  const all = fan.flat();
  const pad = (Math.max(...all) - Math.min(...all) || 0.01) * 0.08;
  const lo = Math.min(...all) - pad;
  const hi = Math.max(...all) + pad;
  const draw = useCallback(
    (g: CanvasRenderingContext2D, w: number, h: number, p: Palette) => {
      const H = h - FOOT;
      const x = (n: number) => LEFT + (n / trades) * (w - AXIS - LEFT);
      const y = (v: number) => H - ((v - lo) / (hi - lo)) * H;
      yAxis(g, w, H, lo, hi, p, pct);
      const band = (a: number[], b: number[], alpha: number) => {
        g.globalAlpha = alpha;
        g.fillStyle = p.up;
        g.beginPath();
        points.forEach((n, i) => g.lineTo(x(n), y(a[i]!)));
        [...points].reverse().forEach((n, i) => g.lineTo(x(n), y(b[points.length - 1 - i]!)));
        g.fill();
        g.globalAlpha = 1;
      };
      band(fan[0]!, fan[4]!, 0.16);
      band(fan[1]!, fan[3]!, 0.24);
      g.fillStyle = p.ink3;
      g.fillRect(LEFT, Math.round(y(0)), w - AXIS - LEFT, 1);
      g.strokeStyle = p.up;
      g.lineWidth = 2;
      g.lineJoin = "round";
      g.beginPath();
      points.forEach((n, i) => g.lineTo(x(n), y(fan[2]![i]!)));
      g.stroke();
      g.fillStyle = p.ink3;
      [0, 0.5, 1].forEach((f) => {
        g.textAlign = f === 0 ? "left" : f === 1 ? "right" : "center";
        g.fillText(f === 0 ? "Start" : `${Math.round(trades * f)} trades`, x(trades * f), h - FOOT / 2);
      });
    },
    [fan, points, trades, lo, hi],
  );
  const tip = ({ x, w }: Hover) => {
    const n = Math.max(0, Math.min(1, (x - LEFT) / (w - AXIS - LEFT))) * trades;
    const i = points.reduce((best, q, k) => (Math.abs(q - n) < Math.abs(points[best]! - n) ? k : best), 0);
    const row = (name: string, k: number) => <div>{name} <span className="num">{pct(fan[k]![i]!)}</span></div>;
    return <><div className="faint">After {points[i]} trades</div>{row("Good year", 4)}{row("Middle", 2)}{row("Bad year", 0)}</>;
  };
  return (
    <>
      <Canvas height={height} draw={draw} tip={tip} label={`Account change over ${trades} trades. In the middle ${pct(e.typical)}, in a bad year ${pct(e.bad)}, in a good year ${pct(e.good)}. A year ends lower than it began in ${share(e.losing_year)} of cases.`} />
      <div className="legend" style={{ padding: "8px 16px 0" }}><span><i className="line" style={{ background: "var(--up)" }} />The middle year</span><span><i style={{ background: "var(--up)", opacity: 0.45 }} />Half of all years</span><span><i style={{ background: "var(--up)", opacity: 0.2 }} />Nine in ten years</span></div>
    </>
  );
}
