import {
  type CandlestickData, CandlestickSeries, createChart, createSeriesMarkers, CrosshairMode, HistogramSeries, type IChartApi,
  type ISeriesApi, type ISeriesMarkersPluginApi, type LineData, LineSeries, LineStyle, type SeriesMarker, TickMarkType, type Time, type UTCTimestamp, type WhitespaceData,
} from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import { atMinute, atShort, atUtcDay, DASH, price as fmtPrice, amount } from "../lib/format";
import { type OverlayName, useUi } from "../lib/store";
import type { BarRow, ChartData, IndicatorLines, StructureEvent } from "../lib/types";
import { readPalette } from "./canvas";
import { type Fan, type TradeBox, TradeZones } from "./zones";

const sec = (ms: number) => Math.floor(ms / 1000) as UTCTimestamp;

const LINES: [OverlayName, string, "ink3" | "ink2" | "info" | "lab", LineStyle][] = [
  ["bands", "upper", "ink2", LineStyle.Solid], ["bands", "middle", "ink3", LineStyle.Dotted], ["bands", "lower", "ink2", LineStyle.Solid],
  ["averages", "ema_fast", "info", LineStyle.Solid], ["averages", "ema_slow", "lab", LineStyle.Solid],
  ["keltner", "keltner_upper", "info", LineStyle.Dashed], ["keltner", "keltner_lower", "info", LineStyle.Dashed],
  ["donchian", "donchian_upper", "ink3", LineStyle.Dashed], ["donchian", "donchian_lower", "ink3", LineStyle.Dashed],
];
const MARKS: Record<string, string> = { BOS: "Break", CHOCH: "Change", SWEEP_LOW: "Sweep", SWEEP_HIGH: "Sweep" };

/** Only what was already confirmed at the chosen moment, so replay can never show the future. */
export function knownAt(events: StructureEvent[], ts: number): StructureEvent[] {
  return events.filter((e) => e.confirm_ts <= ts).map((e) => (e.ended_ts !== null && e.ended_ts > ts ? { ...e, ended_ts: null } : e));
}

/** Axis labels in the owner's own time zone. Daily candles are UTC days and keep that date. */
export function tick(ts: number, type: TickMarkType, daily: boolean): string {
  if (daily) return atUtcDay(ts).replace(/ \d{4}$/, "");
  const minute = atMinute(ts);
  if (type === TickMarkType.Time || type === TickMarkType.TimeWithSeconds) return minute;
  return minute === "00:00" ? atShort(ts).replace(/,.*/, "") : atShort(ts).replace(",", "");
}

const TEXT_GAP = 9;
/** Words only where they fit. Every mark also appears in the table below the chart. */
const roomy = (all: StructureEvent[], i: number, step: number) => (all[i + 1]?.confirm_ts ?? Infinity) - all[i]!.confirm_ts > TEXT_GAP * step;

interface Props { data: ChartData; minute?: BarRow; height: number; decimals: number; replay: number | null; levels: { price: number; title: string }[]; trades: TradeBox[]; indicator?: IndicatorLines; fan?: Fan | null }
const FUTURE = 22;
const SHOWN = 130;
const STRIP = 130;
export const INDICATOR_TONES = ["info", "lab", "ink2"] as const;

export function PriceChart({ data, height, decimals, replay, levels, trades, minute, indicator, fan }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<{ api: IChartApi; candles: ISeriesApi<"Candlestick">; lines: ISeriesApi<"Line">[]; volume: ISeriesApi<"Histogram">; marks: ISeriesMarkersPluginApi<Time>; zones: TradeZones } | null>(null);
  const daily = data.timeframe === "1d";
  const theme = useUi((s) => s.theme);
  const overlays = useUi((s) => s.overlays);
  const [hover, setHover] = useState<number | null>(null);

  // The forming candle follows live prices. Only the engine can close a candle.
  const bars = useMemo(() => {
    const rows = replay === null ? data.bars : data.bars.filter((b) => b[0] + data.step <= replay);
    const last = rows.at(-1);
    if (replay !== null || !minute || !last || last[6] || minute[0] < last[0] || minute[0] >= last[0] + data.step) return rows;
    const live: BarRow = [last[0], last[1], Math.max(last[2], minute[2]), Math.min(last[3], minute[3]), minute[4], last[5], false];
    return [...rows.slice(0, -1), live];
  }, [data, replay, minute]);
  const lastTs = bars.at(-1)?.[0] ?? 0;

  useEffect(() => {
    if (!box.current) return;
    const stamp = daily ? atUtcDay : atShort;
    const api = createChart(box.current, {
      autoSize: true,
      crosshair: { mode: CrosshairMode.Normal },
      timeScale: { timeVisible: true, tickMarkFormatter: (t: Time, type: TickMarkType) => tick(Number(t) * 1000, type, daily), rightOffset: FUTURE, barSpacing: 8 },
      localization: { timeFormatter: (t: Time) => stamp(Number(t) * 1000) },
      layout: { fontFamily: '"JetBrains Mono Variable", monospace', fontSize: 11, attributionLogo: true },
    });
    const candles = api.addSeries(CandlestickSeries, { priceFormat: { type: "price", precision: decimals, minMove: 10 ** -decimals } });
    const lines = LINES.map(([, , , style]) => api.addSeries(LineSeries, { lineWidth: 1, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }));
    const volume = api.addSeries(HistogramSeries, { priceScaleId: "volume", priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "volume" } });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.86, bottom: 0 } });
    const zones = new TradeZones();
    candles.attachPrimitive(zones);
    chart.current = { api, candles, lines, volume, marks: createSeriesMarkers(candles, []), zones };
    api.subscribeCrosshairMove((m) => setHover(m.time ? Number(m.time) * 1000 : null));
    return () => {
      chart.current = null;
      api.remove();
    };
  }, [decimals, daily]);

  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const p = readPalette();
    c.api.applyOptions({
      layout: { background: { color: "transparent" }, textColor: p.ink3 },
      grid: { vertLines: { color: "transparent" }, horzLines: { color: p.line } },
      rightPriceScale: { borderColor: p.line }, timeScale: { borderColor: p.line },
      crosshair: { vertLine: { color: p.ink3, labelBackgroundColor: p.raised }, horzLine: { color: p.ink3, labelBackgroundColor: p.raised } },
    });
    c.candles.applyOptions({ upColor: p.up, downColor: p.down, wickUpColor: p.up, wickDownColor: p.down, borderVisible: true, borderUpColor: p.up, borderDownColor: p.down });
    LINES.forEach(([, , tone], i) => c.lines[i]?.applyOptions({ color: p[tone] }));
  }, [theme, decimals, daily]);

  const candleData = useMemo(() => {
    const p = readPalette();
    return bars.map(([ts, open, high, low, close, , closed]): CandlestickData => ({ time: sec(ts), open, high, low, close, ...(closed ? {} : { color: "transparent", borderColor: p.ink3, wickColor: p.ink3 }) }));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the theme changes what readPalette returns
  }, [bars, theme]);
  useEffect(() => {
    chart.current?.candles.setData(candleData);
    const s = getComputedStyle(document.documentElement);
    const [up, down] = [s.getPropertyValue("--up-soft"), s.getPropertyValue("--down-soft")];
    chart.current?.volume.setData(bars.map(([ts, open, , , close, qty]) => ({ time: sec(ts), value: qty, color: close >= open ? up : down })));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- candleData already changes with bars and theme
  }, [candleData, decimals, daily]);

  const first = useRef("");
  useEffect(() => {
    // Zoom is set once per market and timeframe, then left to the owner.
    const key = `${data.symbol}${data.timeframe}${decimals}`;
    if (first.current === key || !bars.length) return;
    first.current = key;
    chart.current?.api.timeScale().setVisibleLogicalRange({ from: Math.max(0, bars.length - SHOWN), to: bars.length + FUTURE });
  }, [data.symbol, data.timeframe, decimals, bars.length]);

  const lineTs = data.line_ts;
  useEffect(() => {
    LINES.forEach(([group, name], i) => {
      const values = data.lines[name];
      const rows: (LineData | WhitespaceData)[] = [];
      if (overlays[group] && values && lineTs) {
        lineTs.forEach((t, k) => {
          const v = values[k];
          if (t <= lastTs) rows.push(v === null || v === undefined ? { time: sec(t) } : { time: sec(t), value: v });
        });
      }
      chart.current?.lines[i]?.setData(rows);
    });
  }, [data.lines, lineTs, overlays, lastTs, decimals, daily]);

  // One indicator: over the candles when it is a price, in its own strip below when it is not.
  const shape = indicator && JSON.stringify([indicator.id, indicator.levels, Object.keys(indicator.lines)]);
  const own = useRef<ISeriesApi<"Line">[]>([]);
  useEffect(() => {
    const c = chart.current;
    if (!c || !shape) return;
    const p = readPalette();
    const [id, marks, names] = JSON.parse(shape) as [string, number[] | null, string[]];
    const dots = id === "parabolic";
    const made = names.map((title, i) => c.api.addSeries(LineSeries, {
      color: p[INDICATOR_TONES[i] ?? "ink3"], lineWidth: 2, priceLineVisible: false, lastValueVisible: marks !== null, crosshairMarkerVisible: false, title: "",
      ...(dots ? { lineVisible: false, pointMarkersVisible: true, pointMarkersRadius: 2 } : {}), ...(title === "ADX" ? { lineWidth: 1 } : {}),
      ...(marks ? { priceFormat: { type: "price", precision: 1, minMove: 0.1 } } : {}),
    }, marks ? 1 : 0));
    marks?.forEach((v) => made[0]?.createPriceLine({ price: v, color: p.ink3, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false, title: "" }));
    if (marks) c.api.panes()[1]?.setHeight(STRIP);
    own.current = made;
    return () => { own.current = []; if (chart.current === c) made.forEach((s) => c.api.removeSeries(s)); };
  }, [shape, theme, decimals, daily]);
  useEffect(() => {
    if (!indicator) return;
    Object.values(indicator.lines).forEach((values, i) => {
      const rows: (LineData | WhitespaceData)[] = [];
      indicator.ts.forEach((t, k) => { const v = values[k]; if (t <= lastTs) rows.push(v === null || v === undefined ? { time: sec(t) } : { time: sec(t), value: v }); });
      own.current[i]?.setData(rows);
    });
  }, [indicator, shape, lastTs, theme, decimals, daily]);

  const now = replay ?? Number.MAX_SAFE_INTEGER;
  const events = useMemo(() => knownAt(data.events, now), [data.events, now]);
  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const p = readPalette();
    const marks: SeriesMarker<Time>[] = overlays.structure
      ? events.filter((e) => MARKS[e.kind]).map((e, i, all) => ({
          // Placed on the candle that confirmed it, not on the turn itself.
          time: sec(e.confirm_ts - data.step), position: e.direction === "up" ? "belowBar" : "aboveBar", shape: e.direction === "up" ? "arrowUp" : "arrowDown", color: p.lab, text: roomy(all, i, data.step) ? MARKS[e.kind]! : "", size: 0.8,
        }))
      : [];
    c.marks.setMarkers(marks);
    const zones = overlays.zones
      ? events.filter((e) => (e.kind === "FVG" || e.kind === "ORDER_BLOCK") && e.ended_ts === null && e.low !== null && e.high !== null).slice(-12)
          .map((e) => ({ from: e.event_ts, to: lastTs, low: e.low!, high: e.high!, up: e.direction === "up" }))
      : [];
    const s = getComputedStyle(document.documentElement);
    const css = (n: string) => s.getPropertyValue(n);
    c.zones.update({ times: bars.map((b) => b[0]), ranges: bars.map((b) => [b[3], b[2]]) }, trades, zones, { p, risk: css("--bad-soft"), gain: css("--ok-soft"), up: css("--up-soft"), down: css("--down-soft"), format: (v) => fmtPrice(v, decimals) }, fan ?? null);
  }, [events, overlays, theme, lastTs, data.step, decimals, daily, bars, trades, fan]);

  const levelKey = JSON.stringify([levels, overlays.value && replay === null ? [data.vwap, data.profile?.poc, data.profile?.value_low, data.profile?.value_high] : []]);
  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const p = readPalette();
    const [own, value] = JSON.parse(levelKey) as [{ price: number; title: string }[], (number | null | undefined)[]];
    const names = ["Average price today", "Most traded", "Value low", "Value high"];
    const all = [...own.map((l) => ({ ...l, color: p.ink })), ...value.flatMap((v, i) => (v ? [{ price: v, title: names[i]!, color: p.info }] : []))];
    const made = all.map((l) => c.candles.createPriceLine({ price: l.price, title: l.title, color: l.color, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true }));
    return () => { if (chart.current === c) made.forEach((m) => c.candles.removePriceLine(m)); };
  }, [levelKey, theme, decimals, daily]);

  const row = (hover !== null ? bars.find((b) => b[0] === hover) : undefined) ?? bars.at(-1);
  const show = (v: number | undefined) => (v === undefined ? DASH : fmtPrice(v, decimals));
  return (
    <div>
      <div className="row wrap small num" style={{ padding: "8px 16px", minHeight: 36, gap: 14 }} aria-live="off">
        <span className="faint">{(daily ? atUtcDay : atShort)(row?.[0])}</span>
        <span><span className="faint">Open</span> {show(row?.[1])}</span><span><span className="faint">High</span> {show(row?.[2])}</span>
        <span><span className="faint">Low</span> {show(row?.[3])}</span><span><span className="faint">Close</span> {show(row?.[4])}</span>
        <span><span className="faint">Volume</span> {amount(row?.[5])}</span>
        {row && !row[6] && <span className="faint">still forming</span>}
      </div>
      <div ref={box} style={{ height }} role="group" aria-label={`Candle chart, last close ${show(bars.at(-1)?.[4])}`} data-testid="price-chart" />
    </div>
  );
}
