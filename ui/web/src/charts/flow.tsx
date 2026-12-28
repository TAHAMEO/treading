import { useCallback, useMemo } from "react";
import { amount, atClock, atMinute, price as fmtPrice } from "../lib/format";
import type { FootBar, HeatRow, Live, TradeRow, Wall } from "../lib/types";
import { AXIS, Canvas, FOOT, type Hover, type Palette, xAxis, yAxis } from "./canvas";

/** Order book over time. One hue, darker to brighter, with the scale set by the busiest 2% of levels. */
export function Heatmap({ rows, decimals, height, liquidations }: { rows: HeatRow[]; decimals: number; height: number; liquidations: [number, number, number, boolean][] }) {
  const view = useMemo(() => {
    const last = rows.at(-1);
    if (!last || rows.length < 2) return null;
    const mids = rows.map((r) => r[1]);
    const reach = Math.max(...rows.slice(-20).map((r) => Math.max((r[2][0]?.[0] ?? r[1]) - (r[2].at(-1)?.[0] ?? r[1]), 0)), last[1] * 0.0004);
    const lo = Math.min(...mids) - reach * 0.7;
    const hi = Math.max(...mids) + reach * 0.7;
    const sizes = rows.slice(-60).flatMap((r) => [...r[2], ...r[3]].map((l) => l[1])).sort((a, b) => a - b);
    return { lo, hi, top: sizes[Math.floor(sizes.length * 0.98)] ?? 1, t0: rows[0]![0], t1: last[0] };
  }, [rows]);
  const draw = useCallback(
    (g: CanvasRenderingContext2D, w: number, h: number, p: Palette) => {
      if (!view) return;
      const { lo, hi, top, t0, t1 } = view;
      const W = w - AXIS;
      const H = h - FOOT;
      const x = (t: number) => ((t - t0) / Math.max(1, t1 - t0)) * W;
      const y = (v: number) => H - ((v - lo) / (hi - lo)) * H;
      const cells = Math.floor(H / 3);
      const line = new Float32Array(cells);
      const dt = rows.length > 1 ? W / rows.length : W;
      rows.forEach((r, i) => {
        line.fill(0);
        for (const side of [r[2], r[3]]) for (const [pr, size] of side) {
          const c = Math.floor(((pr - lo) / (hi - lo)) * cells);
          if (c >= 0 && c < cells) line[c] = Math.max(line[c]!, size);
        }
        // A price step can be slightly taller than a cell. Close those hairline gaps.
        for (let c = 1; c < cells - 1; c++) if (line[c] === 0 && line[c - 1]! > 0 && line[c + 1]! > 0) line[c] = line[c - 1]!;
        const x0 = Math.floor(x(r[0]));
        const next = rows[i + 1];
        const wide = Math.min(next ? Math.floor(x(next[0])) - x0 : 0, Math.ceil(Math.max(dt * 3, 4)));
        if (wide <= 0) return;
        for (let c = 0; c < cells; c++) {
          const v = line[c]!;
          if (v <= 0) continue;
          g.fillStyle = `rgba(${p.heat},${Math.min(1, v / top) ** 0.8 * 0.85 + 0.03})`;
          g.fillRect(x0, H - (c + 1) * 3, wide, 3);
        }
      });
      yAxis(g, w, H, lo, hi, p, (v) => fmtPrice(v, decimals));
      xAxis(g, w, h, t0, t1, p, atClock);
      g.strokeStyle = p.ink;
      g.lineWidth = 1.5;
      g.beginPath();
      rows.forEach((r, i) => (i ? g.lineTo(x(r[0]), y(r[1])) : g.moveTo(x(r[0]), y(r[1]))));
      g.stroke();
      const biggest = Math.max(...liquidations.map((l) => l[2]), 1e-9);
      for (const [t, pr, q, long] of liquidations) {
        if (t < t0 || t > t1) continue;
        g.beginPath();
        g.arc(x(t), y(pr), 4 + 10 * Math.sqrt(q / biggest), 0, 7);
        g.lineWidth = 2;
        g.strokeStyle = p.surface;
        g.stroke();
        g.fillStyle = long ? p.down : p.up;
        g.globalAlpha = 0.85;
        g.fill();
        g.globalAlpha = 1;
      }
    },
    [rows, view, decimals, liquidations],
  );
  const tip = ({ x, y, w, h }: Hover) => {
    if (!view || x > w - AXIS || y > h - FOOT) return null;
    const t = view.t0 + (x / (w - AXIS)) * (view.t1 - view.t0);
    const pr = view.hi - (y / (h - FOOT)) * (view.hi - view.lo);
    const row = rows.findLast((r) => r[0] <= t);
    if (!row) return null;
    const near = [...row[2], ...row[3]].reduce((a, b) => (Math.abs(b[0] - pr) < Math.abs(a[0] - pr) ? b : a));
    return <><div className="faint">{atClock(row[0])}</div><div>Price <span className="num">{fmtPrice(near[0], decimals)}</span></div><div>Waiting <span className="num">{amount(near[1])}</span></div></>;
  };
  return <Canvas height={height} draw={draw} tip={tip} label="Waiting orders by price over the last minutes, with the price line" />;
}

/** Aggressive buying and selling at each price inside each candle. */
export function Footprint({ bars, bucket, decimals, height }: { bars: FootBar[]; bucket: number; decimals: number; height: number }) {
  const draw = useCallback(
    (g: CanvasRenderingContext2D, w: number, h: number, p: Palette) => {
      const W = w - AXIS;
      const H = h - FOOT - 20;
      const col = Math.max(92, W / Math.max(bars.length, 6));
      const shown = bars.slice(-Math.floor(W / col));
      const prices = shown.flatMap((b) => b.levels.map((l) => l[0]));
      if (!prices.length) return;
      const lo = Math.min(...prices);
      const hi = Math.max(...prices) + bucket;
      // Join neighbouring prices until each row is tall enough to read.
      const join = Math.max(1, Math.ceil((hi - lo) / bucket / (H / 15)));
      const size = bucket * join;
      const base = Math.floor(lo / size) * size;
      const count = Math.max(1, Math.ceil((hi - base) / size));
      const rowH = Math.min(H / count, 22);
      const top = (H - rowH * count) / 2;
      yAxis(g, w, H, base - top / rowH * size, base + (count + top / rowH) * size, p, (v) => fmtPrice(v, decimals));
      shown.forEach((b, i) => {
        const x0 = i * col;
        const cells = new Map<number, [number, number]>();
        for (const [pr, buy, sell] of b.levels) {
          const k = Math.floor((pr - base) / size + 1e-6);
          const c = cells.get(k) ?? [0, 0];
          cells.set(k, [c[0] + buy, c[1] + sell]);
        }
        const most = Math.max(...[...cells.values()].flat(), 1e-9);
        const mid = x0 + col / 2;
        const half = col / 2 - 6;
        for (const [k, [buy, sell]] of cells) {
          const y = H - top - (k + 1) * rowH;
          g.fillStyle = p.down;
          g.globalAlpha = 0.55;
          g.fillRect(mid - 1 - (sell / most) * half, y + 1, (sell / most) * half, rowH - 2);
          g.fillStyle = p.up;
          g.fillRect(mid + 1, y + 1, (buy / most) * half, rowH - 2);
          g.globalAlpha = 1;
          if (rowH >= 13 && col >= 92) {
            g.fillStyle = p.ink;
            g.textAlign = "right";
            g.fillText(sell ? amount(sell) : "", mid - 4, y + rowH / 2);
            g.textAlign = "left";
            g.fillText(buy ? amount(buy) : "", mid + 4, y + rowH / 2);
          }
        }
        g.textAlign = "center";
        g.fillStyle = p.ink3;
        g.fillText(atMinute(b.ts), mid, h - FOOT / 2);
        g.fillStyle = p.ink2;
        const d = b.buy - b.sell;
        g.fillText(`${d > 0 ? "+" : d < 0 ? "\u2212" : ""}${amount(Math.abs(d))}`, mid, h - FOOT - 10);
      });
    },
    [bars, bucket, decimals],
  );
  return <Canvas height={height} draw={draw} label="Buying and selling volume at each price, per candle" />;
}

const LEVELS = 12;
export function Ladder({ book, decimals }: { book: Live["book"]; decimals: number }) {
  const bids = book.bids.slice(0, LEVELS);
  const asks = book.asks.slice(0, LEVELS);
  const most = Math.max(...bids.map((l) => l[1]), ...asks.map((l) => l[1]), 1e-9);
  const row = ([pr, size]: [number, number], side: "bid" | "ask") => (
    <div key={`${side}${pr}`}>
      <i style={{ width: `${(size / most) * 55}%`, background: side === "bid" ? "var(--up-soft)" : "var(--down-soft)" }} />
      <span className={side === "bid" ? "up" : "down"}>{fmtPrice(pr, decimals)}</span><span className="right">{amount(size)}</span>
    </div>
  );
  const gap = bids[0] && asks[0] ? asks[0][0] - bids[0][0] : null;
  return (
    <div className="ladder" role="group" aria-label="Order book">
      <div className="faint"><span>Sellers</span><span className="right">Size</span></div>
      {[...asks].reverse().map((l) => row(l, "ask"))}
      <div className="mid"><span className="muted">Gap</span><span className="right">{fmtPrice(gap, decimals)}</span></div>
      {bids.map((l) => row(l, "bid"))}
      <div className="faint"><span>Buyers</span><span className="right">Size</span></div>
    </div>
  );
}

export function Tape({ trades, decimals, large }: { trades: TradeRow[]; decimals: number; large: number | null }) {
  return (
    <ul className="tape" aria-label="Latest trades">
      <li className="faint"><span>Time</span><span className="right">Price</span><span className="right">Size</span><span className="right">Side</span></li>
      {trades.slice(0, 16).map(([id, ts, pr, q, buy]) => (
        <li key={id} style={large !== null && q >= large ? { background: buy ? "var(--up-soft)" : "var(--down-soft)" } : undefined}>
          <span className="faint">{atClock(ts)}</span><span className="right">{fmtPrice(pr, decimals)}</span><span className="right">{amount(q)}</span><span className={`right ${buy ? "up" : "down"}`}>{buy ? "Buy" : "Sell"}</span>
        </li>
      ))}
    </ul>
  );
}

export function wallText(w: Wall, decimals: number): string {
  return `${w.side === "bid" ? "Buy" : "Sell"} order of ${amount(w.size)} at ${fmtPrice(w.price, decimals)}, shown for ${Math.round(w.age_ms / 1000)}s`;
}

