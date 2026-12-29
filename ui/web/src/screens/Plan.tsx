import { ArrowRight, CandlestickChart } from "lucide-react";
import type { ReactNode } from "react";
import type { TradeBox } from "../charts/zones";
import { Empty, Panel, Result, Setting, Skeleton, Switch } from "../design/components";
import { useCommand, usePaper, usePlan, useSetups } from "../lib/api";
import { atDay, price, r, share } from "../lib/format";
import { useUi } from "../lib/store";
import type { Instrument, LongCheck, LongResult, OpenTrade, Overview, Plan, PlanFit, PlanLevel } from "../lib/types";
import { ResearchChip, SideWord } from "./Setups";

export const TIME_NAMES: Record<string, string> = { "1m": "1 minute", "5m": "5 minutes", "15m": "15 minutes", "1h": "1 hour", "4h": "4 hours", "1d": "1 day" };

/** The idea that is shown on the chart. */
export function chosen(plan: Plan | undefined, id: string) {
  return plan?.ideas.find((i) => i.id === id) ?? plan?.ideas[0];
}

/** What the chart draws for one idea and the owner's own open trades. In replay only finished trades, and only up to that moment. */
export function boxes(idea: PlanFit | undefined, open: OpenTrade[], step: number, replay: number | null, show: { plan: boolean; past: boolean }): TradeBox[] {
  const none = { exit: null, r: null };
  const past: TradeBox[] = !idea || !show.past ? [] : idea.trades.filter((t) => replay === null || t.to + step <= replay)
    .map((t) => ({ ...none, kind: "past", side: t.side, from: t.from, to: t.to, entry: t.entry, stop: t.stop, target: null, exit: t.exit, r: t.r, label: r(t.r), stopLabel: "" }));
  if (replay !== null || !show.plan) return past;
  const now: TradeBox[] = open.map((t) => ({ ...none, kind: "open", side: t.side, from: t.opened_ts, to: null, entry: Number(t.entry), stop: Number(t.stop), target: t.target === null ? null : Number(t.target), label: `Paper trade ${t.id}`, stopLabel: "Stop" }));
  if (!idea) return [...past, ...now];
  if (open.some((x) => x.strategy === idea.id)) return [...past, ...now];
  const { running: t } = idea;
  const rule: TradeBox[] = t ? [{ ...none, kind: "open", side: t.side, from: t.from, to: null, entry: t.entry, stop: t.stop, target: null, label: t.side === "long" ? "Rule bought" : "Rule sold", stopLabel: "Stop" }] : [];
  const wait: TradeBox[] = idea.levels.map((l) => ({ ...none, kind: "wait", side: l.side, from: null, to: null, entry: l.price, stop: l.stop, target: l.target, label: word(idea, l), stopLabel: idea.id === "trend_follow" ? "First stop" : "Stop" }));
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
      <div className="small muted">{idea.id === "trend_follow" ? "First stop" : "Stop"} <span className="num">{price(l.stop, inst.decimals)}</span>. {l.target === null ? "No target: the stop follows price." : <>Target <span className="num">{price(l.target, inst.decimals)}</span>.</>}</div>
    </li>
  );
}

/** The owner's own trade of this idea. While it is open, the idea waits for nothing else on this market. */
function Mine({ t, inst }: { t: OpenTrade; inst: Instrument }) {
  const go = useUi((s) => s.go);
  return <div className="level stack-2"><div className="row between"><strong><SideWord side={t.side} /> on paper at <span className="num">{price(t.entry, inst.decimals)}</span></strong><Result value={t.floating} /></div><p className="small muted">Stop now <span className="num">{price(t.stop, inst.decimals)}</span>. {t.target === null ? "It moves when a candle closes." : <>Target <span className="num">{price(t.target, inst.decimals)}</span>.</>}</p><button className="btn sm" style={{ justifySelf: "start" }} onClick={() => go("paper")}>Open paper trading</button></div>;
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

function Outcome({ title, note, children }: { title: string; note: ReactNode; children: ReactNode }) {
  return <div className="stack-2"><h3>{title}</h3>{children}<p className="tiny faint">{note}</p></div>;
}

export function TradePlan({ o, inst, plan, open }: { o: Overview; inst: Instrument; plan: Plan | undefined; open: OpenTrade[] }) {
  const { idea: id, set } = useUi();
  const { send, busy } = useCommand();
  const idea = chosen(plan, id);
  const mine = open.find((t) => t.strategy === idea?.id && t.timeframe === plan?.timeframe);
  const s = idea?.fits ? idea.score : null;
  const long = idea?.fits ? idea.long_check?.all : undefined;
  return (
    <Panel title="Trade plan" help="plan" actions={idea && <ResearchChip verdict={idea.research} />}>
      {!plan || !idea ? <Skeleton height={320} /> : (
        <div className="stack">
          <div className="ideas" role="group" aria-label="Idea">{plan.ideas.map((i) => <button key={i.id} aria-pressed={i.id === idea.id} onClick={() => set({ idea: i.id })}>{i.name}</button>)}</div>
          <p className="small muted">{idea.idea}</p>
          {!idea.fits ? <Empty action={<button className="btn solid" onClick={() => set({ timeframe: idea.timeframes.at(-1) })}><CandlestickChart size={16} />Show {TIME_NAMES[idea.timeframes.at(-1)!]} candles</button>}>This idea trades candles of {idea.timeframes.map((t) => TIME_NAMES[t]).join(", ")}.</Empty> : <>
            {mine ? <Mine t={mine} inst={inst} /> : <Waiting idea={idea} inst={inst} />}
            {s && <Outcome title="On the candles of this chart" note={<>Since {atDay(idea.since)}, after costs. Average win {r(s.average_win)}, average loss {r(s.average_loss)}, together {r(s.total_r)}.{s.trades < 30 && " Far too few trades to judge it."}</>}><WinLoss won={s.win_rate} trades={s.trades} /></Outcome>}
            {long && <Outcome title="In the long check, 13 markets" note={<>Average per trade {r(long.mean_r)} after costs, likely between {r(long.low)} and {r(long.high)}. Average win {r(long.average_win)}, average loss {r(long.average_loss)}.</>}><WinLoss won={long.win_rate} trades={long.trades} /></Outcome>}
            {idea.auto && !inst.simulated && <Setting title="Trade it on paper by itself" control={<Switch on={o.settings.auto_paper} disabled={busy} label="Trade it on paper by itself" onChange={(v) => void send("UPDATE_SETTINGS", { changes: { auto_paper: v } })} />}>On every market this idea fits, through the same safety checks. Never with real money.</Setting>}
          </>}
        </div>
      )}
    </Panel>
  );
}

function WatchRow({ inst, mine }: { inst: Instrument; mine: OpenTrade | undefined }) {
  const { set, go } = useUi();
  const { data } = usePlan(inst.symbol, "4h");
  const idea = data?.ideas.find((i) => i.id === "trend_follow");
  const now = Number(inst.bid ?? 0);
  const [high, low] = idea?.fits ? idea.levels : [];
  const open = () => { set({ symbol: inst.symbol, timeframe: "4h", idea: "trend_follow" }); go("chart"); };
  const at = high && low ? Math.max(0, Math.min(1, (now - low.price) / (high.price - low.price))) : null;
  return (
    <li>
      <div className="row between"><strong>{inst.name}</strong><button className="btn sm" onClick={open}>Show<ArrowRight size={14} /></button></div>
      {mine ? <p className="small">Your paper trade: <SideWord side={mine.side} /> at <span className="num">{price(mine.entry, inst.decimals)}</span>, stop now <span className="num">{price(mine.stop, inst.decimals)}</span>.</p>
        : idea?.fits && idea.running ? <p className="small muted">In a trade now: <SideWord side={idea.running.side} /> at <span className="num">{price(idea.running.entry, inst.decimals)}</span>, {r(idea.running.r)} so far.</p>
        : idea?.fits && idea.signal && high ? <p className="small">Signal now: <SideWord side={high.side} /> near <span className="num">{price(high.price, inst.decimals)}</span>, first stop <span className="num">{price(high.stop, inst.decimals)}</span>.</p>
        : high && low && at !== null && now > 0 ? <div>
          <div className="channel" role="img" aria-label={`Price is ${share(at)} of the way from the sell line at ${price(low.price, inst.decimals)} to the buy line at ${price(high.price, inst.decimals)}.`}><i style={{ left: `${at * 100}%` }} /></div>
          <div className="row between small"><span><span className="down">Sell below</span> <span className="num">{price(low.price, inst.decimals)}</span></span><span><span className="up">Buy above</span> <span className="num">{price(high.price, inst.decimals)}</span></span></div>
        </div> : <p className="small muted">{idea?.fits ? idea.text : "Waiting for candles."}</p>}
    </li>
  );
}

export function TrendWatch({ o }: { o: Overview }) {
  const real = o.instruments.filter((i) => !i.simulated && i.closes.length > 0);
  const open = usePaper("PAPER").data?.open;
  if (!real.length) return null;
  return <Panel title="How close is the next trade?" help="watch"><ul className="watch">{real.map((i) => <WatchRow key={i.symbol} inst={i} mine={open?.find((t) => t.symbol === i.symbol && t.strategy === "trend_follow")} />)}</ul></Panel>;
}

const BAR = 96;
/** Average result per trade in each year. One colour, a zero line, and the number on every bar. */
export function YearBars({ years }: { years: LongResult["years"] }) {
  const top = Math.max(0.05, ...years.map((y) => y[1]));
  const bottom = Math.min(0, ...years.map((y) => y[1]));
  const span = top - bottom;
  const zero = (top / span) * BAR;
  return (
    <div className="table-wrap"><div className="years" role="img" aria-label={`Average result per trade by year: ${years.map(([y, v]) => `${y} ${r(v)}`).join(", ")}`}>
      {years.map(([y, v, n]) => {
        const h = (Math.abs(v) / span) * BAR;
        return <div key={y} title={`${y}: ${r(v)} per trade, ${n} trades`}><div className="plot" style={{ height: BAR + 36 }}><u style={{ top: 18 + zero }} /><i style={{ top: 18 + (v >= 0 ? zero - h : zero), height: Math.max(2, h) }} className={v >= 0 ? "" : "neg"} /><span className="num" style={{ top: v >= 0 ? 18 + zero - h - 17 : 18 + zero + h + 2 }}>{price(v, 2)}</span></div><span className="tiny faint">{y}</span></div>;
      })}
    </div></div>
  );
}

const PLACES = ["All together", "Gold", "Bitcoin and Ether", "Ten other coins"];
export function LongCheckPanel({ check, names }: { check: LongCheck; names: { id: string; name: string }[] }) {
  const rows = names.flatMap((n) => Object.entries(check.ideas).filter(([k]) => k.startsWith(`${n.id}|`)).map(([k, v]) => ({ key: k, id: n.id, name: `${n.name}, ${k.split("|")[1]!}`, v })));
  const picked = useUi((s) => s.idea);
  const set = useUi((s) => s.set);
  const line = rows.filter((x) => x.id === picked).at(-1) ?? rows[0];
  if (!line) return null;
  return (
    <Panel title="The long check: 13 markets, up to nine years" help="long" flush>
      <div className="table-wrap"><table className="board">
        <thead><tr><th>Idea</th><th className="right">Trades</th><th className="right">Won</th><th className="right">Lost</th><th className="right">Average win</th><th className="right">Average loss</th><th className="right">Per trade</th><th className="right">Likely range</th><th className="right">Markets up</th></tr></thead>
        <tbody>{rows.map(({ key, id, name, v }) => <tr key={key} aria-selected={key === line.key}><td><button className="link" aria-pressed={key === line.key} onClick={() => set({ idea: id })}>{name}</button></td><td className="right num">{v.all.trades.toLocaleString("en-US")}</td><td className="right num">{share(v.all.win_rate)}</td><td className="right num">{share(1 - v.all.win_rate)}</td><td className="right num">{r(v.all.average_win)}</td><td className="right num">{r(v.all.average_loss)}</td><td className="right num"><span className={v.all.low > 0 ? "pass" : ""}>{r(v.all.mean_r)}</span></td><td className="right num">{r(v.all.low)} to {r(v.all.high)}</td><td className="right num">{v.markets_up} of {v.markets}</td></tr>)}</tbody>
      </table></div>
      <div className="cols two" style={{ padding: 16 }}>
        <div className="stack-2"><h3>{line.name}, average per trade each year, in R</h3><YearBars years={line.v.years} /></div>
        <div className="stack-2"><h3>{line.name}, by market</h3><table><thead><tr><th>Market</th><th className="right">Won</th><th className="right">Per trade</th><th className="right">Likely range</th></tr></thead><tbody>{[["All together", line.v.all] as const, ...Object.entries(line.v.groups)].filter(([k]) => PLACES.includes(k)).map(([k, g]) => <tr key={k}><td>{k}</td><td className="right num">{share(g.win_rate)}</td><td className="right num">{r(g.mean_r)}</td><td className="right num">{r(g.low)} to {r(g.high)}</td></tr>)}</tbody></table></div>
      </div>
      <p className="small muted board-note">Green: ahead even at the low end of its likely range. Prices up to {check.until}, after costs. Half of the trend idea's profit came from its best few trades, it lost up to 16 times in a row, and on gold alone it is not proven.</p>
    </Panel>
  );
}
