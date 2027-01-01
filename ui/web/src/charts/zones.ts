import type { AutoscaleInfo, IPrimitivePaneRenderer, IPrimitivePaneView, ISeriesPrimitive, Logical, SeriesAttachedParameter } from "lightweight-charts";
import type { Side } from "../lib/types";
import type { Palette } from "./canvas";

/** A trade drawn on the chart: still waited for, open now, or finished. */
export interface TradeBox { kind: "wait" | "open" | "past"; side: Side; from: number | null; to: number | null; entry: number; stop: number; target: number | null; half: number | null; exit: number | null; r: number | null; label: string; stopLabel: string }
export interface Shade { from: number; to: number; low: number; high: number; up: boolean }
/** Where price should end, for each time ahead: the 80% and 50% ranges and the middle. Starts at one price and opens like a fan. */
export interface Fan { from: number; price: number; points: { ts: number; low: number; half_low: number; mid: number; half_high: number; high: number }[] }
interface Look { p: Palette; risk: string; gain: string; up: string; down: string; format: (v: number) => string }

const LINE_HEIGHT = 14;
const FAR = 1.2;

/** Index of the candle that holds a moment. Candles are in order. */
export function indexAt(times: number[], ts: number): number {
  let lo = 0;
  let hi = times.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (times[mid]! <= ts) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

/** Moves a label down until it no longer covers one that is already there. */
export function freeSpot(y: number, used: number[]): number {
  let at = y;
  for (const u of [...used].sort((a, b) => a - b)) if (Math.abs(at - u) < LINE_HEIGHT) at = u + LINE_HEIGHT;
  used.push(at);
  return at;
}

/** Prices the scale should include: the zones, unless they are so far away that the candles would be squashed. */
export function worthShowing(prices: number[], low: number, high: number): number[] {
  const room = (high - low) * FAR;
  return prices.filter((v) => v > low - room && v < high + room);
}

/** Shaded entry, stop and target zones, open trades, finished trades, and price zones. */
export class TradeZones implements ISeriesPrimitive {
  private at: SeriesAttachedParameter | null = null;
  private times: number[] = [];
  private ranges: [number, number][] = [];
  private boxes: TradeBox[] = [];
  private shades: Shade[] = [];
  private look: Look | null = null;
  private fan: Fan | null = null;
  attached(p: SeriesAttachedParameter) { this.at = p; }
  detached() { this.at = null; }
  update(bars: { times: number[]; ranges: [number, number][] }, boxes: TradeBox[], shades: Shade[], look: Look, fan: Fan | null = null) {
    this.fan = fan;
    this.times = bars.times;
    this.ranges = bars.ranges;
    this.boxes = boxes;
    this.shades = shades;
    this.look = look;
    this.at?.requestUpdate();
  }

  autoscaleInfo(from: Logical, to: Logical): AutoscaleInfo | null {
    const seen = this.ranges.slice(Math.max(0, Math.floor(from)), Math.max(0, Math.ceil(to)) + 1);
    const near = this.boxes.filter((b) => b.kind !== "past");
    if (!seen.length || !near.length || to < this.times.length - 1) return null;
    const low = Math.min(...seen.map((s) => s[0]));
    const high = Math.max(...seen.map((s) => s[1]));
    const all = worthShowing(near.flatMap((b) => [b.entry, b.stop, ...[b.target, b.half].filter((v) => v !== null)]), low, high);
    return { priceRange: { minValue: Math.min(low, ...all), maxValue: Math.max(high, ...all) } };
  }

  private x(ts: number): number {
    return this.at?.chart.timeScale().logicalToCoordinate(indexAt(this.times, ts) as Logical) ?? -1e4;
  }
  /** The same, but also past the newest candle, where no candle stands yet. */
  private ahead(ts: number): number {
    const last = this.times.length - 1, end = this.times[last] ?? 0;
    const step = last > 0 ? end - this.times[last - 1]! : 1;
    if (ts <= end) return this.x(ts);
    return this.x(end) + ((ts - end) / step) * (this.at?.chart.timeScale().options().barSpacing ?? 8);
  }
  private y(price: number): number | null { return this.at?.series.priceToCoordinate(price) ?? null; }

  private fill(g: CanvasRenderingContext2D, x0: number, x1: number, a: number, b: number, color: string) {
    const y0 = this.y(a);
    const y1 = this.y(b);
    if (y0 === null || y1 === null) return;
    g.fillStyle = color;
    g.fillRect(x0, Math.min(y0, y1), x1 - x0, Math.max(1, Math.abs(y1 - y0)));
  }

  private span(b: TradeBox, width: number): [number, number] {
    const spacing = this.at?.chart.timeScale().options().barSpacing ?? 8;
    const last = this.x(this.times.at(-1) ?? 0);
    return [b.from === null ? last + spacing : this.x(b.from), b.to === null ? width : this.x(b.to)];
  }

  private cone(g: CanvasRenderingContext2D, look: Look) {
    const f = this.fan;
    if (!f?.points.length) return;
    const x0 = this.ahead(f.from), y0 = this.y(f.price);
    if (y0 === null) return;
    const path = (up: "high" | "half_high", down: "low" | "half_low", strength: number) => {
      g.beginPath();
      g.moveTo(x0, y0);
      for (const q of f.points) g.lineTo(this.ahead(q.ts), this.y(q[up]) ?? y0);
      for (const q of [...f.points].reverse()) g.lineTo(this.ahead(q.ts), this.y(q[down]) ?? y0);
      g.closePath();
      g.globalAlpha = strength;
      g.fillStyle = look.p.lab;
      g.fill();
      g.globalAlpha = 1;
    };
    path("high", "low", 0.1);
    path("half_high", "half_low", 0.16);
    g.strokeStyle = look.p.lab;
    g.lineWidth = 1.5;
    g.setLineDash([2, 3]);
    g.beginPath();
    g.moveTo(x0, y0);
    for (const q of f.points) g.lineTo(this.ahead(q.ts), this.y(q.mid) ?? y0);
    g.stroke();
    g.setLineDash([]);
  }

  private below(g: CanvasRenderingContext2D, width: number, look: Look) {
    this.cone(g, look);
    for (const s of this.shades) this.fill(g, this.x(s.from), this.x(s.to), s.low, s.high, s.up ? look.up : look.down);
    for (const b of this.boxes) {
      if (b.kind === "past") continue;
      const [x0, x1] = this.span(b, width);
      this.fill(g, x0, x1, b.entry, b.stop, look.risk);
      const gain = b.target ?? b.half;
      if (gain !== null) this.fill(g, x0, x1, b.entry, gain, look.gain);
    }
  }

  private above(g: CanvasRenderingContext2D, width: number, look: Look) {
    const { p, format } = look;
    const used: number[] = [];
    const rule = (x0: number, x1: number, y: number, color: string, dash: number[]) => {
      g.strokeStyle = color;
      g.lineWidth = 1.5;
      g.setLineDash(dash);
      g.beginPath();
      g.moveTo(x0, Math.round(y) + 0.5);
      g.lineTo(x1, Math.round(y) + 0.5);
      g.stroke();
      g.setLineDash([]);
    };
    const write = (text: string, x: number, y: number, color: string, align: CanvasTextAlign = "left") => {
      g.textAlign = align;
      g.lineWidth = 4;
      g.strokeStyle = p.surface;
      g.strokeText(text, x, y);
      g.fillStyle = color;
      g.fillText(text, x, y);
    };
    let lastLabel = -100;
    for (const b of this.boxes) {
      const [x0, x1] = this.span(b, width);
      const entry = this.y(b.entry);
      if (b.kind === "past") {
        const exit = this.y(b.exit ?? b.entry);
        if (entry === null || exit === null || x1 < 0) continue;
        const color = (b.r ?? 0) > 0 ? p.up : p.down;
        g.strokeStyle = color;
        g.lineWidth = 2;
        g.setLineDash([4, 3]);
        g.beginPath();
        g.moveTo(x0, entry);
        g.lineTo(x1, exit);
        g.stroke();
        g.setLineDash([]);
        const up = b.side === "long" ? 1 : -1;
        g.fillStyle = color;
        g.strokeStyle = p.surface;
        g.beginPath();
        g.moveTo(x0, entry - 5 * up);
        g.lineTo(x0 + 5, entry + 4 * up);
        g.lineTo(x0 - 5, entry + 4 * up);
        g.closePath();
        g.stroke();
        g.fill();
        g.beginPath();
        g.arc(x1, exit, 4, 0, 7);
        g.stroke();
        g.fill();
        if (x1 - lastLabel > 54) {
          write(b.label, x1, exit + (exit < entry ? -13 : 13), p.ink, "center");
          lastLabel = x1;
        }
        continue;
      }
      const stop = this.y(b.stop);
      const target = b.target === null ? null : this.y(b.target);
      const half = b.half === null ? null : this.y(b.half);
      const out = b.side === "long" ? -9 : 9;
      const tx = width - 6;
      if (entry !== null) { rule(x0, x1, entry, p.ink, []); write(`${b.label} ${format(b.entry)}`, tx, freeSpot(entry + out, used), p.ink, "right"); }
      if (stop !== null) { rule(x0, x1, stop, p.bad, [5, 4]); write(`${b.stopLabel} ${format(b.stop)}`, tx, freeSpot(stop - out, used), p.ink, "right"); }
      if (target !== null && b.target !== null) { rule(x0, x1, target, p.ok, [5, 4]); write(`Target ${format(b.target)}`, tx, freeSpot(target + out, used), p.ink, "right"); }
      if (half !== null && b.half !== null) { rule(x0, x1, half, p.ok, [5, 4]); write(`Take half ${format(b.half)}`, tx, freeSpot(half + out, used), p.ink, "right"); }
    }
  }

  paneViews(): IPrimitivePaneView[] {
    const view = (zOrder: "bottom" | "top", paint: (g: CanvasRenderingContext2D, w: number, look: Look) => void): IPrimitivePaneView => {
      const renderer: IPrimitivePaneRenderer = {
        draw: (target) => target.useMediaCoordinateSpace(({ context: g, mediaSize }) => {
          if (!this.at || !this.look || !this.times.length) return;
          g.font = '600 11px "Inter Variable", sans-serif';
          g.textBaseline = "middle";
          g.lineJoin = "round";
          paint(g, mediaSize.width, this.look);
        }),
      };
      return { zOrder: () => zOrder, renderer: () => renderer };
    };
    return [view("bottom", (g, w, l) => this.below(g, w, l)), view("top", (g, w, l) => this.above(g, w, l))];
  }
}

