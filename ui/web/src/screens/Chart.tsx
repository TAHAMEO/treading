import { AnimatePresence, motion } from "motion/react";
import { History, Layers3, ListTree, SkipBack, SkipForward, StepBack, StepForward, X } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { PriceChart } from "../charts/price";
import type { Fan } from "../charts/zones";
import { Chip, Drawer, Note, Panel, Skeleton, StatusChip, Unavailable } from "../design/components";
import { time } from "../design/motion";
import { useChart, useEvidence, useIndicatorLines, useIndicators, useLive, usePaper, usePlan, useReplay, useToday } from "../lib/api";
import { atShort, price, share } from "../lib/format";
import { type OverlayName, useUi } from "../lib/store";
import { TIME_NAMES } from "../lib/times";
import type { ChartData, Instrument, Overview, StructureEvent } from "../lib/types";
import { FramePicker } from "./Frames";
import { IndicatorCard } from "./Indicators";
import { boxes, chosen, pastBoxes, TradePlan } from "./Plan";
import { SideWord } from "./Setups";
import { EvidenceList, GroupSummary, useInstrument } from "./shared";

const OVERLAYS: [OverlayName, string, boolean][] = [
  ["plan", "Trade zones", false], ["past", "Past trades", false], ["forecast", "Forecast", false], ["bands", "Bollinger bands", false], ["structure", "Breaks and sweeps", false], ["averages", "Average lines", false], ["value", "Value area", false],
  ["zones", "Gaps and order blocks", true], ["keltner", "Keltner channel", true], ["donchian", "Donchian channel", true],
];
const CHART_HEIGHT = 600;
const KIND: Record<string, string> = { BOS: "Break of structure", CHOCH: "Change of character", SWEEP_LOW: "Swept a low", SWEEP_HIGH: "Swept a high", FVG: "Price gap", ORDER_BLOCK: "Order-block candidate", SWING_HIGH: "Swing high", SWING_LOW: "Swing low", EQUAL_HIGHS: "Equal highs", EQUAL_LOWS: "Equal lows" };
const STATE: Record<string, string> = {
  SQUEEZE: "Unusually quiet. A bigger move often follows, in either direction.", WIDE: "Busy: moves are bigger than usual.", NORMAL: "Moves are about their usual size.",
  RELEASE_UP: "Price just left a quiet spell, upwards.", RELEASE_DOWN: "Price just left a quiet spell, downwards.", WALKING_UP: "Price is pressing the upper band.", WALKING_DOWN: "Price is pressing the lower band.",
};

function EventTable({ events, decimals }: { events: StructureEvent[]; decimals: number }) {
  const rows = [...events].sort((a, b) => b.confirm_ts - a.confirm_ts).slice(0, 12);
  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Events"><table>
      <thead><tr><th>What</th><th>Direction</th><th className="right">Price</th><th>Happened</th><th>Known from</th></tr></thead>
      <tbody>{rows.map((e) => <tr key={`${e.kind}${e.event_ts}${e.confirm_ts}${e.direction}`}><td>{KIND[e.kind] ?? e.kind}</td><td className={e.direction}>{e.direction === "up" ? "Up" : e.direction === "down" ? "Down" : "–"}</td><td className="right num">{price(e.price, decimals)}</td><td className="num faint">{atShort(e.event_ts)}</td><td className="num faint">{atShort(e.confirm_ts)}</td></tr>)}</tbody>
    </table></div>
  );
}

function Replay({ data, at, set }: { data: ChartData; at: number; set: (v: number | null) => void }) {
  const closed = data.bars.filter((b) => b[6]).map((b) => b[0] + data.step);
  const i = closed.indexOf(at);
  const go = (n: number) => { const t = closed[Math.max(30, Math.min(closed.length - 1, n))]; if (t) set(t); };
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input,select,textarea")) return;
      if (e.key === "ArrowRight") go(i + 1);
      if (e.key === "ArrowLeft") go(i - 1);
      if (e.key === "Escape") set(null);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  return (
    <div className="row wrap" style={{ padding: "8px 16px", borderBottom: "1px solid var(--line)" }}>
      <button className="icon-btn" aria-label="Back 20 candles" onClick={() => go(i - 20)}><SkipBack size={16} /></button>
      <button className="icon-btn" aria-label="Back one candle" onClick={() => go(i - 1)}><StepBack size={16} /></button>
      <input type="range" aria-label="Replay position" min={30} max={closed.length - 1} value={i} onChange={(e) => go(Number(e.target.value))} style={{ flex: 1, minWidth: 160 }} />
      <button className="icon-btn" aria-label="Forward one candle" onClick={() => go(i + 1)}><StepForward size={16} /></button>
      <button className="icon-btn" aria-label="Forward 20 candles" onClick={() => go(i + 20)}><SkipForward size={16} /></button>
      <span className="num small" style={{ minWidth: 110 }}>{atShort(at)}</span>
      <button className="btn sm" onClick={() => set(null)}><X size={14} />Leave replay</button>
    </div>
  );
}

/** What the ideas said at the replay moment, worked out again by the engine from candles that had closed by then. */
function Then({ inst, at }: { inst: Instrument; at: number }) {
  const { timeframe, idea: id } = useUi();
  const moment = useDeferredValue(at);
  const { data: d } = useReplay(inst.symbol, timeframe, moment);
  const ideas = d?.symbol === inst.symbol && d.timeframe === timeframe ? d.ideas : undefined;
  const idea = ideas?.find((x) => x.id === id) ?? ideas?.[0];
  return (
    <Panel title="What the app said then" help="replay">
      {!ideas ? <Skeleton height={160} /> : !idea ? <p className="small muted">Too few candles before this moment.</p> : <div className="stack-2">
        <div className="row between wrap"><strong>{idea.name}</strong><span className="small faint">{atShort(moment)}</span></div>
        {!idea.fits ? <p className="small">This idea trades candles of {idea.timeframes.map((t) => TIME_NAMES[t]).join(", ")}.</p> : <>
        <p className="small">{idea.text}</p>
        {idea.levels.map((l) => <p key={l.side} className="small"><SideWord side={l.side} /> <span className="num">{price(l.price, inst.decimals)}</span>, stop <span className="num">{price(l.stop, inst.decimals)}</span></p>)}
        {idea.last_break && <p className="small muted">Newest breakout then: score {share(idea.last_break.score)}, it needed {share(idea.last_break.needed)}.</p>}
        </>}
        <p className="tiny faint">Worked out again from candles that had closed by then. Step forward to see what followed.</p>
      </div>}
    </Panel>
  );
}

function ChartBody({ o, inst }: { o: Overview; inst: Instrument }) {
  const { timeframe, set, overlays, toggle, expert, drawer, idea: ideaId, indicator, indicatorOn } = useUi();
  const { data, isError } = useChart(inst.symbol, timeframe);
  const evidence = useEvidence(inst.symbol, timeframe).data;
  const paper = usePaper(inst.simulated ? "PRACTICE" : "PAPER").data;
  const plan = usePlan(inst.symbol, timeframe).data;
  const lab = useIndicators(inst.symbol, timeframe).data;
  const lines = useIndicatorLines(inst.symbol, timeframe, indicatorOn ? indicator : null);
  const { live } = useLive(inst.symbol);
  const [replay, setReplay] = useState<number | null>(null);
  const [showOverlays, setShowOverlays] = useState(false);
  const minute = live?.minute.at(-1);
  const levels = replay !== null ? [] : [
    ...o.alerts.filter((a) => a.symbol === inst.symbol && !a.fired_ts).map((a) => ({ price: Number(a.price), title: "Alert" })),
  ];
  const idea = chosen(plan, ideaId);
  const paperOpen = paper?.open;
  const open = useMemo(() => paperOpen?.filter((t) => t.symbol === inst.symbol) ?? [], [paperOpen, inst.symbol]);
  const step = data?.step ?? 0;
  const row = indicatorOn ? lab?.rows.find((x) => x.id === indicator) : undefined;
  const trades = useMemo(() => {
    const show = { plan: overlays.plan, past: overlays.past };
    return indicatorOn ? [...(row && overlays.past ? pastBoxes(row.trades, step, replay) : []), ...boxes(undefined, open, step, replay, show)] : boxes(idea?.fits ? idea : undefined, open, step, replay, show);
  }, [idea, open, step, replay, overlays.plan, overlays.past, indicatorOn, row]);
  const coming = useToday().data?.forecasts[inst.symbol];
  // Shown only where the next hours have room: on candles of a day one step is already further than the forecast.
  const fan = useMemo((): Fan | null => {
    const rows = [...(coming ?? [])].sort((a, b) => a.hours - b.hours);
    return replay !== null || !overlays.forecast || !rows.length || timeframe === "1d" ? null : { from: rows[0]!.made_ts, price: rows[0]!.price, points: rows.map((x) => ({ ts: x.until_ts, low: x.low, half_low: x.half_low, mid: x.mid, half_high: x.half_high, high: x.high })) };
  }, [coming, overlays.forecast, replay, timeframe]);
  const start = () => { const closed = data?.bars.filter((b) => b[6]) ?? []; const b = closed.at(-Math.min(100, closed.length - 31)); if (b && data) setReplay(b[0] + data.step); };
  const known = data?.events.filter((e) => replay === null || e.confirm_ts <= replay) ?? [];
  return (
    <div className="page">
      <header>
        <div><h1>{inst.name}</h1><p className="small faint">{inst.note}</p></div>
        <div className="row wrap">
          <FramePicker inst={inst} value={timeframe} onChange={(t) => { setReplay(null); set({ timeframe: t }); }} />
          <select className="pick" aria-label="What to show on the chart" value={indicatorOn ? indicator : ""} onChange={(e) => set(e.target.value ? { indicator: e.target.value, indicatorOn: true } : { indicatorOn: false })}>
            <option value="">Trade plan</option>{[...new Set(lab?.about.map((x) => x.kind))].map((k) => <optgroup key={k} label={k}>{lab?.about.filter((x) => x.kind === k).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</optgroup>)}
          </select>
          <button className="btn sm" aria-expanded={showOverlays} onClick={() => setShowOverlays(!showOverlays)}><Layers3 size={14} />Lines and marks</button>
          <button className="btn sm" disabled={!data || data.bars.length < 60 || replay !== null} onClick={start}><History size={14} />Replay</button>
          <button className="btn sm" onClick={() => set({ drawer: true })}><ListTree size={14} />Evidence</button>
        </div>
      </header>
      <AnimatePresence initial={false}>
        {showOverlays && <motion.div key="o" className="row wrap" role="group" aria-label="Lines and marks" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={time.quick}>
          {OVERLAYS.filter(([, , deep]) => expert || !deep).map(([id, name]) => <button key={id} className="btn sm" aria-pressed={overlays[id]} style={overlays[id] ? { background: "var(--raised)", borderColor: "var(--ink-3)" } : { color: "var(--ink-2)" }} onClick={() => toggle(id)}>{name}</button>)}
          {!expert && <span className="tiny faint">More in Expert view, in Settings</span>}
        </motion.div>}
      </AnimatePresence>
      <div className="cols main-side"><div className="stack"><Panel title={replay !== null ? "Replay" : "Live price"} help={replay !== null ? "replay" : "chart"} flush actions={<><span className="tiny faint">{inst.source}</span>{inst.simulated && <Chip tone="lab">Practice data</Chip>}{data && replay === null && <StatusChip status={data.status} text={data.text} />}</>}>
        {replay !== null && data && <><div className="banner" role="status" style={{ position: "static" }}><History size={16} /><strong>REPLAY: historical view.</strong> Nothing after {atShort(replay)} is shown.</div><Replay data={data} at={replay} set={setReplay} /></>}
        {isError ? <Unavailable status="NOT_CONNECTED" text="MarketMind is not answering." /> : !data ? <Skeleton height={CHART_HEIGHT + 36}>Loading candles</Skeleton> : data.bars.length === 0 ? <Unavailable status={data.status} text={data.text} /> : (
          <>{replay === null && data.status !== "VERIFIED" && <div style={{ padding: 12 }}><Note tone="warn">{data.text}</Note></div>}
            <PriceChart data={data} minute={minute} height={CHART_HEIGHT} decimals={inst.decimals} replay={replay} levels={levels} trades={trades} indicator={lines} fan={fan} />
            <div className="legend" style={{ padding: "10px 16px" }}>{overlays.plan && replay === null && !indicatorOn && <><span><i style={{ background: "var(--bad-soft)", outline: "1px solid var(--bad)" }} />At risk, entry to stop</span><span><i style={{ background: "var(--ok-soft)", outline: "1px solid var(--ok)" }} />Entry to target, or to where half is closed</span></>}{overlays.past && <><span><i className="line" style={{ background: "var(--up)" }} />Past trade that won</span><span><i className="line" style={{ background: "var(--down)" }} />Past trade that lost</span></>}{fan && <span><i style={{ background: "var(--lab)", opacity: 0.35 }} />Forecast: 8 of 10 cases, darker 5 of 10</span>}</div></>
        )}
      </Panel>
      <div className="stack">
        <Panel title="What price has done" help="overlays" flush>{known.length ? <EventTable events={known} decimals={inst.decimals} /> : <p className="muted" style={{ padding: 16 }}>Nothing confirmed yet.</p>}</Panel>
        <Panel title="Evidence" help="evidence" actions={<button className="btn sm" onClick={() => set({ drawer: true })}>See all 21</button>}>
          {data?.state && STATE[data.state] && replay === null && <p className="small" style={{ marginBottom: 12 }}>{STATE[data.state]}</p>}
          {evidence ? <GroupSummary groups={evidence.groups} /> : <Skeleton height={90} />}
        </Panel>
      </div></div>{indicatorOn ? <IndicatorCard d={lab} inst={inst} names={lines && Object.keys(lines.lines)} /> : replay !== null ? <Then inst={inst} at={replay} /> : <TradePlan o={o} inst={inst} plan={plan} open={open} />}</div>
      <Drawer open={drawer} onClose={() => set({ drawer: false })} title={`Evidence, ${inst.name}, ${timeframe}`}>
        {evidence ? <div className="stack"><p className="small muted">Live view. Background only: it does not decide whether a trade is allowed.</p><GroupSummary groups={evidence.groups} /><EvidenceList readings={evidence.readings} /></div> : <Skeleton height={200} />}
      </Drawer>
    </div>
  );
}

export function ChartScreen({ o }: { o: Overview }) {
  const inst = useInstrument(o);
  return <ChartBody key={inst.symbol} o={o} inst={inst} />;
}
