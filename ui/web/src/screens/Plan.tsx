import { ArrowRight, CandlestickChart } from "lucide-react";
import type { ReactNode } from "react";
import type { TradeBox } from "../charts/zones";
import { Chip, Empty, Panel, Result, Setting, Skeleton, Switch } from "../design/components";
import { useCommand, useFrames, usePaper, useSetups } from "../lib/api";
import { atDay, atShort, price, r, share } from "../lib/format";
import { useUi } from "../lib/store";
import { TIME_LABELS, TIME_NAMES } from "../lib/times";
import type { CostGroup, Instrument, LastBreak, LongSummary, OpenTrade, Overview, Plan, PlanFit, PlanLevel, PlanTrade, Timeframe } from "../lib/types";
import { agreeText, Channel } from "./Frames";
import { SideWord } from "./Setups";

/** The idea that is shown on the chart. */
export function chosen(plan: Plan | undefined, id: string) {
  return plan?.ideas.find((i) => i.id === id) ?? plan?.ideas[0];
}

/** Finished trades for the chart, of an idea or of an indicator. */
export const pastBoxes = (trades: PlanTrade[], step: number, replay: number | null): TradeBox[] => trades.filter((t) => replay === null || t.to + step <= replay)
  .map((t) => ({ kind: "past", side: t.side, from: t.from, to: t.to, entry: t.entry, stop: t.stop, target: null, half: null, exit: t.exit, r: t.r, label: r(t.r), stopLabel: "" }));

/** What the chart draws for one idea and the owner's own open trades. In replay only finished trades, and only up to that moment. */
export function boxes(idea: PlanFit | undefined, open: OpenTrade[], step: number, replay: number | null, show: { plan: boolean; past: boolean }): TradeBox[] {
  const none = { exit: null, r: null, half: null };
  const past = !idea || !show.past ? [] : pastBoxes(idea.trades, step, replay);
  if (replay !== null || !show.plan) return past;
  const now: TradeBox[] = open.map((t) => ({ ...none, kind: "open", side: t.side, from: t.opened_ts, to: null, entry: Number(t.entry), stop: Number(t.stop), target: t.target === null ? null : Number(t.target), half: t.half === null || t.half_ts ? null : Number(t.half), label: `Paper trade ${t.id}`, stopLabel: "Stop" }));
  if (!idea) return [...past, ...now];
  if (open.some((x) => x.strategy === idea.id)) return [...past, ...now];
  const { running: t } = idea;
  const rule: TradeBox[] = t ? [{ ...none, kind: "open", side: t.side, from: t.from, to: null, entry: t.entry, stop: t.stop, target: null, label: t.side === "long" ? "Rule bought" : "Rule sold", stopLabel: "Stop" }] : [];
  const wait: TradeBox[] = idea.levels.map((l) => ({ ...none, kind: "wait", side: l.side, from: null, to: null, entry: l.price, stop: l.stop, target: l.target, half: l.half, label: word(idea, l), stopLabel: l.target === null ? "First stop" : "Stop" }));
  return [...past, ...rule, ...wait, ...now];
}

const word = (idea: PlanFit, l: PlanLevel) => (idea.signal ? (l.side === "long" ? "Buy now, near" : "Sell now, near") : idea.id === "sweep_reversal" ? (l.side === "long" ? "Buy back above" : "Sell back below") : l.side === "long" ? "Buy above" : "Sell below");

/** Won against lost, in words and as one split bar. */
export function WinLoss({ won, trades }: { won: number | null; trades: number }) {
  if (won === null || !trades) return <p className="small muted">No finished trades.</p>;
  const w = Math.round(won * 100);
  return (
    <div>
      <div className="winloss" aria-hidden="true">{won > 0 && <i style={{ flexGrow: won }} />}{won < 1 && <b style={{ flexGrow: 1 - won }} />}</div>
      <div className="row between small"><span><strong className="num">{w}%</strong> won</span><span className="faint num">{trades.toLocaleString("en-US")} trades</span><span><strong className="num">{100 - w}%</strong> lost</span></div>
    </div>
  );
}

function Level({ idea, l, inst }: { idea: PlanFit; l: PlanLevel; inst: Instrument }) {
  const now = Number(inst.bid ?? 0);
  return (
    <li className="level">
      <div className="row between"><strong><span className={l.side === "long" ? "up" : "down"}>{word(idea, l)}</span> <span className="num">{price(l.price, inst.decimals)}</span></strong>{now > 0 && !idea.signal && <span className="small faint num">{share(Math.abs(l.price - now) / now, 1)} away</span>}</div>
      <div className="small muted">{l.target === null ? "First stop" : "Stop"} <span className="num">{price(l.stop, inst.decimals)}</span>. {l.half !== null ? <>Half is closed at <span className="num">{price(l.half, inst.decimals)}</span>, then the stop moves to the entry and follows price.</> : l.target === null ? "No target: the stop follows price." : <>Target <span className="num">{price(l.target, inst.decimals)}</span>.</>}</div>
    </li>
  );
}

/** The owner's own trade of this idea. While it is open, the idea waits for nothing else on this market. */
function Mine({ t, inst }: { t: OpenTrade; inst: Instrument }) {
  const go = useUi((s) => s.go);
  return <div className="level stack-2"><div className="row between"><strong><SideWord side={t.side} /> on paper at <span className="num">{price(t.entry, inst.decimals)}</span></strong><Result value={t.floating} /></div><p className="small muted">Stop now <span className="num">{price(t.stop, inst.decimals)}</span>. {t.half_ts ? "Half is closed, the rest cannot lose more than its costs." : t.half !== null ? <>Half is closed at <span className="num">{price(t.half, inst.decimals)}</span>.</> : t.target === null ? "It moves when a candle closes." : <>Target <span className="num">{price(t.target, inst.decimals)}</span>.</>}</p><button className="btn sm" style={{ justifySelf: "start" }} onClick={() => go("paper")}>Open paper trading</button></div>;
}

function Waiting({ idea, inst }: { idea: PlanFit; inst: Instrument }) {
  const { send, busy } = useCommand();
  const go = useUi((s) => s.go);
  const timeframe = useUi((s) => s.timeframe);
  const setup = useSetups().data?.setups.find((s) => s.symbol === inst.symbol && s.timeframe === timeframe && s.strategy === idea.id);
  const t = idea.running;
  return (
    <div className="stack">
      {setup && (
        <div className="stack-2">
          <p className={`verdict ${setup.verdict === "ELIGIBLE" ? "ok" : "bad"}`}>{setup.verdict === "ELIGIBLE" ? "ELIGIBLE for paper trading" : "BLOCKED"}</p>
          <p className="small muted">{setup.verdict === "ELIGIBLE" ? "It passed every safety check. That is not a sign that it will win." : setup.primary?.message}</p>
          <div className="row"><button className="btn solid" disabled={busy || setup.taken || setup.verdict !== "ELIGIBLE"} onClick={() => void send("TAKE_SETUP", { setup_id: setup.id }, "Paper trade opened.")}>{setup.taken ? "Paper trade taken" : "Open paper trade"}</button><button className="btn" onClick={() => go("setups")}>See the checks</button></div>
        </div>
      )}
      <p>{idea.text}</p>
      {t && <p className="small muted"><SideWord side={t.side} /> at <span className="num">{price(t.entry, inst.decimals)}</span>, stop now <span className="num">{price(t.stop, inst.decimals)}</span>. Result so far <Result value={t.r} text={r(t.r)} />.</p>}
      {idea.levels.length > 0 && <ul className="stack-2">{idea.levels.map((l) => <Level key={l.side} idea={idea} l={l} inst={inst} />)}</ul>}
    </div>
  );
}

/** How much the scorer liked the newest breakout, why, and what it needs. */
export function ScoreCard({ b }: { b: LastBreak }) {
  return (
    <div className="stack-2">
      <div className="row between wrap"><h3>Newest breakout: <span className={b.side === "long" ? "up" : "down"}>{b.side === "long" ? "up" : "down"}</span></h3><Chip tone={b.liked ? "ok" : ""}>{b.liked ? "Good enough to trade" : "Not good enough"}</Chip></div>
      <div className="score" role="img" aria-label={`Score ${share(b.score)}, it needs ${share(b.needed)}`}><i className={b.liked ? "" : "low"} style={{ width: share(b.score, 1) }} /><u style={{ left: share(b.needed, 1) }} /></div>
      <div className="row between small"><span>Score <strong className="num">{share(b.score)}</strong></span><span className="faint">needs <span className="num">{share(b.needed)}</span></span></div>
      <ul className="small">{b.reasons.map((x) => <li key={x.text} className="row" style={{ gap: 8 }}><span aria-label={x.helps ? "Helps" : "Hurts"} className={`num ${x.helps ? "up" : "down"}`}>{x.helps ? "+" : "\u2212"}</span>{x.text}</li>)}</ul>
      <p className="tiny faint">{atShort(b.ts)}. The score compares it with about 380,000 older breakouts. It is not a promise.</p>
    </div>
  );
}

function Outcome({ title, note, children }: { title: string; note: ReactNode; children: ReactNode }) {
  return <div className="stack-2"><h3>{title}</h3>{children}<p className="tiny faint">{note}</p></div>;
}

export const GROUPS: Record<CostGroup, string> = { gold_broker: "Gold, at a broker's costs", gold_okx: "Gold, at OKX fees", crypto: "Bitcoin and Ether" };
export function worth(x: LongSummary): [word: string, tone: "ok" | "bad" | "lab"] {
  return x.low > 0 ? ["Came out ahead", "ok"] : x.high < 0 ? ["Lost money", "bad"] : ["Not proven", "lab"];
}

function Auto({ idea, o, inst }: { idea: PlanFit; o: Overview; inst: Instrument }) {
  const { send, busy } = useCommand();
  const { all, groups, group } = idea.long_check;
  const change = (changes: object) => void send("UPDATE_SETTINGS", { changes });
  if (inst.simulated) return null;
  if (!idea.auto) return <p className="small muted">{all.low <= 0 ? `This idea ${all.high < 0 ? "lost money" : "was not proven"} over many years, so the app never trades it by itself. It is here to learn from.` : group ? `The app does not trade this idea by itself here: on "${GROUPS[group]}" it averaged ${r(groups[group].mean_r)} per trade.${group === "gold_okx" ? " A gold broker is cheaper. You can choose its costs in Settings." : ""}` : null}</p>;
  if (o.settings.auto_idea !== idea.id) return <div className="stack-2"><p className="small muted">The app trades one idea by itself. Now that is {o.settings.auto_idea === "smart_breakout" ? "Smart breakout" : "Trend follow"}.</p><button className="btn sm" style={{ justifySelf: "start" }} disabled={busy} onClick={() => change({ auto_idea: idea.id })}>Use {idea.name} instead</button></div>;
  return <Setting title="Trade it on paper by itself" control={<Switch on={o.settings.auto_paper} disabled={busy} label="Trade it on paper by itself" onChange={(v) => change({ auto_paper: v })} />}>On every market where it came out ahead, through the same safety checks, and only in the first quarter of a new candle. Never with real money.</Setting>;
}

export function TradePlan({ o, inst, plan, open }: { o: Overview; inst: Instrument; plan: Plan | undefined; open: OpenTrade[] }) {
  const { idea: id, set } = useUi();
  const idea = chosen(plan, id);
  const mine = open.find((t) => t.strategy === idea?.id);
  const s = idea?.fits ? idea.score : null;
  const long = idea?.fits ? idea.long_check : undefined;
  const here = long?.group ? long.groups[long.group] : undefined;
  const chip = long && worth(long.all);
  return (
    <Panel title="Trade plan" help="plan" actions={chip && <Chip tone={chip[1]}>{chip[0]}</Chip>}>
      {!plan || !idea ? <Skeleton height={320} /> : (
        <div className="stack">
          <div className="ideas" role="group" aria-label="Idea">{plan.ideas.map((i) => <button key={i.id} aria-pressed={i.id === idea.id} onClick={() => set({ idea: i.id })}>{i.name}</button>)}</div>
          <p className="small muted">{idea.idea}</p>
          {!idea.fits ? <Empty action={<button className="btn solid" onClick={() => set({ timeframe: idea.timeframes.at(-1) })}><CandlestickChart size={16} />Show {TIME_NAMES[idea.timeframes.at(-1)!]} candles</button>}>This idea trades candles of {idea.timeframes.map((t) => TIME_NAMES[t]).join(", ")}.</Empty> : <>
            {mine ? <Mine t={mine} inst={inst} /> : <Waiting idea={idea} inst={inst} />}
            {idea.last_break && <ScoreCard b={idea.last_break} />}
            {s && <Outcome title="On the candles of this chart" note={<>{idea.since === null ? "The longer candles it needs are not here yet." : <>Since {atDay(idea.since)}, after costs. Average win {r(s.average_win)}, average loss {r(s.average_loss)}, together {r(s.total_r)}.{s.trades < 30 && " Far too few trades to judge it."}</>}</>}><WinLoss won={s.win_rate} trades={s.trades} /></Outcome>}
            {long && here && <Outcome title={`Over many years: ${GROUPS[long.group!]}`} note={<>Average per trade {r(here.mean_r)} after costs, likely between {r(here.low)} and {r(here.high)}. Average win {r(here.average_win)}, average loss {r(here.average_loss)}. Up to {here.losing_run} losses in a row.</>}><WinLoss won={here.win_rate} trades={here.trades} /></Outcome>}
            <Auto idea={idea} o={o} inst={inst} />
          </>}
        </div>
      )}
    </Panel>
  );
}

const WATCHED = ["1h", "2h", "3h", "4h"];
function WatchRow({ inst, mine }: { inst: Instrument; mine: OpenTrade[] }) {
  const { set, go } = useUi();
  const { data } = useFrames(inst.symbol);
  const rows = data?.frames.filter((f) => WATCHED.includes(f.timeframe) && f.ready) ?? [];
  const open = (timeframe: Timeframe) => { set({ symbol: inst.symbol, timeframe, indicatorOn: false }); go("chart"); };
  return (
    <li>
      <div className="row between"><strong>{inst.name}</strong><button className="btn sm" onClick={() => open("4h")}>Show<ArrowRight size={14} /></button></div>
      {data && <p className="small muted">{agreeText(data.agreement)}</p>}
      {mine.map((t) => <p key={t.id} className="small">Your paper trade: <SideWord side={t.side} /> at <span className="num">{price(t.entry, inst.decimals)}</span>, stop now <span className="num">{price(t.stop, inst.decimals)}</span>.</p>)}
      {rows.length === 0 ? <p className="small muted">Waiting for candles.</p> : rows.map((f) => (
        <button key={f.timeframe} className="watch-row" aria-label={`${inst.name}, ${TIME_NAMES[f.timeframe]!}`} onClick={() => open(f.timeframe)}>
          <span className="num small">{TIME_LABELS[f.timeframe]}</span><Channel f={f} decimals={inst.decimals} words />
        </button>))}
    </li>
  );
}

export function TrendWatch({ o }: { o: Overview }) {
  const real = o.instruments.filter((i) => !i.simulated && i.closes.length > 0);
  const open = usePaper("PAPER").data?.open;
  if (!real.length) return null;
  return <Panel title="How close is the next breakout?" help="watch"><ul className="watch">{real.map((i) => <WatchRow key={i.symbol} inst={i} mine={open?.filter((t) => t.symbol === i.symbol) ?? []} />)}</ul></Panel>;
}

const BAR = 96;
/** Average result per trade in each year or candle length. One axis, a zero line, and the number on every bar. */
export function YearBars({ rows, what }: { rows: { name: string; mean: number; trades: number }[]; what: string }) {
  const top = Math.max(0.05, ...rows.map((y) => y.mean));
  const bottom = Math.min(0, ...rows.map((y) => y.mean));
  const span = top - bottom;
  const zero = (top / span) * BAR;
  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label={`Results by ${what}`}><div className="years" role="img" aria-label={`Average result per trade by ${what}: ${rows.map((y) => `${y.name} ${r(y.mean)}`).join(", ")}`}>
      {rows.map(({ name, mean: v, trades }) => {
        const h = (Math.abs(v) / span) * BAR;
        return <div key={name} title={`${name}: ${r(v)} per trade, ${trades.toLocaleString("en-US")} trades`}><div className="plot" style={{ height: BAR + 36 }}><u style={{ top: 18 + zero }} /><i style={{ top: 18 + (v >= 0 ? zero - h : zero), height: Math.max(2, h) }} className={v >= 0 ? "" : "neg"} /><span className="num" style={{ top: v >= 0 ? 18 + zero - h - 17 : 18 + zero + h + 2 }}>{price(v, 2)}</span></div><span className="tiny faint">{name}</span></div>;
      })}
    </div></div>
  );
}
