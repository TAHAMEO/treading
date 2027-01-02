import { Dices, Flag, RotateCcw, Square } from "lucide-react";
import { motion } from "motion/react";
import { type SubmitEvent, useMemo, useState } from "react";
import { LineChart } from "../charts/line";
import { Chip, Empty, Field, Note, Panel, Result, Segmented, Setting, Skeleton, Stat, Switch } from "../design/components";
import { spring } from "../design/motion";
import { useChallenge, useCommand } from "../lib/api";
import { atShort, money, price, r, share } from "../lib/format";
import type { BoldPlan, Challenge } from "../lib/types";
import { IDEA_NAMES } from "./Risk";
import { SideWord } from "./Setups";

const MARKET: Record<string, string> = { gold: "Gold", btc: "Bitcoin", eth: "Ether" };
const ENDING: Record<string, string> = { REACHED: "Goal reached", EMPTY: "Money gone", STOPPED: "You stopped it" };
/** Equal steps are equal percentages: 20 to 40 is as far as 50 to 100. */
const along = (v: number, start: number, goal: number) => Math.max(0, Math.min(1, Math.log(Math.max(v, 0.01) / start) / Math.log(goal / start)));

function Road({ start, goal, now }: { start: number; goal: number; now: number }) {
  const marks = [start, start * (goal / start) ** 0.25, start * (goal / start) ** 0.5, start * (goal / start) ** 0.75, goal];
  const at = along(now, start, goal);
  return (
    <div className="trip" role="img" aria-label={`The account is at ${money(now)} on the way from ${money(start)} to ${money(goal)}`}>
      <div className="way"><motion.i initial={{ width: 0 }} animate={{ width: `${at * 100}%` }} transition={spring.gentle} /></div>
      {marks.map((v, i) => <span key={i} className={`stop ${now >= v - 0.005 ? "done" : ""}`} style={{ left: `${i * 25}%` }}><b />{i === marks.length - 1 && <Flag size={14} />}<em className="num">{v.toFixed(0)}</em></span>)}
      <motion.span className="me" initial={{ left: "0%" }} animate={{ left: `${at * 100}%` }} transition={spring.gentle}><span className="num">{money(now)}</span></motion.span>
    </div>
  );
}

function Start() {
  const { send, busy } = useCommand();
  const [f, setF] = useState({ start: "20", goal: "100" });
  const on = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const go = (e: SubmitEvent) => { e.preventDefault(); void send("BEGIN_CHALLENGE", f, "The challenge has started. Paper money only."); };
  return (
    <form className="row wrap" style={{ alignItems: "end" }} onSubmit={go}>
      <div style={{ width: 130 }}><Field label="Start, USD"><input type="number" required min={5} max={1000} step={1} value={f.start} onChange={on("start")} /></Field></div>
      <div style={{ width: 130 }}><Field label="Goal, USD"><input type="number" required min={6} max={100000} step={1} value={f.goal} onChange={on("goal")} /></Field></div>
      <button className="btn solid" disabled={busy}>Start on paper</button>
    </form>
  );
}

function Running({ d }: { d: Challenge }) {
  const { send, busy } = useCommand();
  const c = d.current!, p = d.paper;
  const curve = useMemo(() => [{ name: "Balance", tone: "main" as const, step: true, points: p.curve.filter(([t]) => t >= c.started_ts).map(([t, v]): [number, number] => [t, Number(v)]) }], [p.curve, c.started_ts]);
  const own = p.closed.filter((t) => t.opened_ts >= c.started_ts);
  return (
    <div className="stack">
      <Road start={Number(c.start)} goal={Number(c.goal)} now={Number(p.account.equity)} />
      <dl className="stats"><Stat label="Worth now, USD"><span className="num">{money(p.account.equity)}</span></Stat><Stat label="Since the start"><Result value={Number(p.account.equity) - Number(c.start)} /></Stat><Stat label="Finished trades"><span className="num">{own.length}</span></Stat><Stat label="Won"><span className="num">{own.length ? share(own.filter((t) => Number(t.net) > 0).length / own.length) : "–"}</span></Stat><Stat label="Running since"><span className="small">{atShort(c.started_ts)}</span></Stat></dl>
      <Setting title="Trade by itself" control={<Switch on={d.on} disabled={busy} label="Trade by itself" onChange={(v) => void send("UPDATE_SETTINGS", { changes: { challenge_on: v } })} />}>Takes the same signals as the paper account, through the same checks.</Setting>
      <Setting title="Risk per trade" control={<Segmented label="Risk per trade" value={String(Number(d.risk_pct))} options={[["0.5", "0.5%"], ["1", "1%"], ["2", "2%"]] as const} onChange={(v) => void send("UPDATE_SETTINGS", { changes: { challenge_risk_pct: v } })} />}>Two percent is the ceiling. The app never raises it after a loss.</Setting>
      {d.left_out && <p className="small muted"><span>Left out at {atShort(d.left_out.ts)}: {d.left_out.what}. <span>{d.left_out.text}</span></span></p>}
      {p.open.length > 0 && <div className="table-wrap"><table className="slim"><thead><tr><th>Open trade</th><th className="right">Entry</th><th className="right">Now</th><th className="right">Stop</th><th className="right">Result, USD</th></tr></thead><tbody>{p.open.map((t) => <tr key={t.id}><td><SideWord side={t.side} /> {t.name}</td><td className="right num">{price(t.entry, t.decimals)}</td><td className="right num">{price(t.price, t.decimals)}</td><td className="right num">{price(t.stop, t.decimals)}</td><td className="right"><Result value={t.floating} places={3} /></td></tr>)}</tbody></table></div>}
      {own.length > 0 ? <div className="table-wrap scroll-tall" tabIndex={0} role="region" aria-label="Finished challenge trades"><table className="slim"><thead><tr><th>Trade</th><th>Closed</th><th className="right">Result, USD</th><th className="right">Result</th></tr></thead><tbody>{own.map((t) => <tr key={t.id}><td><SideWord side={t.side} /> {t.name}<div className="tiny faint">{IDEA_NAMES[t.strategy] ?? t.strategy}, {t.timeframe}</div></td><td className="num faint">{atShort(t.closed_ts)}</td><td className="right"><Result value={t.net} places={3} /></td><td className="right"><Result value={t.r} text={r(t.r)} /></td></tr>)}</tbody></table></div> : <p className="small muted">{p.open.length > 0 ? "No finished trade yet. The open one runs until its stop, or until price turns." : "No finished trade yet. It waits for a signal that passes every check, and that can take days."}</p>}
      {curve[0]!.points.length > 1 && <LineChart series={curve} height={180} format={money} label="Challenge balance over time" />}
      <div><button className="btn sm" disabled={busy || p.open.length > 0} onClick={() => void send("END_CHALLENGE", {}, "The challenge is over.")}><Square size={13} />End the challenge</button></div>
    </div>
  );
}

/** One hundred tries, drawn as dots, for the plan that reached the goal most often. */
function Hundred({ b }: { b: BoldPlan }) {
  const won = Math.round((100 * b.reached) / b.days), lost = Math.round((100 * b.empty) / b.days);
  return (
    <div className="hundred">
      <div className="dots" role="img" aria-label={`Of 100 days, ${won} reached the goal, ${lost} lost everything, ${100 - won - lost} ended in between`}>{Array.from({ length: 100 }, (_, i) => <i key={i} className={i < won ? "won" : i < won + lost ? "lost" : ""} />)}</div>
      <ul className="plain"><li><i className="won" /><strong className="num">{won}</strong> days reached 100 dollars</li><li><i className="lost" /><strong className="num">{lost}</strong> days lost all 20 dollars</li><li><i /><strong className="num">{100 - won - lost}</strong> days ended in between</li></ul>
    </div>
  );
}

/** A dice game with the measured shares, so the owner can feel what the numbers mean. It is not a forecast. */
function Game({ b }: { b: BoldPlan }) {
  const [days, setDays] = useState<number[]>([]);
  const won = days.filter((x) => x === 100).length;
  const draw = (n: number) => setDays((old) => [...old, ...Array.from({ length: n }, () => { const x = Math.random() * b.days; return x < b.reached ? 100 : x < b.reached + b.empty ? 0 : 20; })].slice(-1000));
  const money20 = days.reduce((a, x) => a + x - 20, 0);
  const last = days.at(-1);
  return (
    <div className="stack-2">
      <h3>Try your luck without money</h3>
      <p className="small muted">A dice game with the same shares. Every day costs 20 pretend dollars.</p>
      <div className="row wrap"><button className="btn" onClick={() => draw(1)}><Dices size={15} />Play one day</button><button className="btn" onClick={() => draw(30)}>Play 30 days</button>{days.length > 0 && <button className="icon-btn" aria-label="Start the game again" onClick={() => setDays([])}><RotateCcw size={14} /></button>}</div>
      <div role="status" style={{ minHeight: 62 }}>{last !== undefined && <motion.p key={days.length} initial={{ scale: 0.9, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={spring.snappy} className={`verdict ${last === 100 ? "ok" : last === 0 ? "bad" : ""}`}>{last === 100 ? "20 became 100!" : last === 0 ? "All 20 dollars are gone." : "About 20 dollars are left."}</motion.p>}
        {days.length > 0 && <p className="small">{days.length} days: {won} times 100 dollars. Together <Result value={money20} places={0} /> dollars.</p>}</div>
    </div>
  );
}

function Truth({ d }: { d: Challenge }) {
  const m = d.measured;
  const best = m.bold.reduce((a, b) => (b.reached / b.days > a.reached / a.days ? b : a));
  return (
    <div className="cols two">
      <Panel title="Can 20 dollars become 100 in one day?" help="bold">
        <div className="stack">
          <p>Only by betting everything at once. This is the best of {m.bold.length} such plans: {MARKET[best.market]}, one trade at {best.at} UTC with the trend and a stop {price(best.stop, 2)}% away.</p>
          <Hundred b={best} />
          <p className="small muted">On average the 20 dollars became {price(best.average, 2)}. All plans together: {m.bold_all.tries.toLocaleString("en-US")} tries, {share(m.bold_all.reached / m.bold_all.tries)} reached the goal and {share(m.bold_all.empty / m.bold_all.tries)} lost everything. The app will not trade this way.</p>
          <Game b={best} />
        </div>
      </Panel>
      <div className="stack">
        <Panel title="With the app's own trades, one day" help="oneday" flush>
          <div className="table-wrap"><table className="slim pad"><thead><tr><th>Risk per trade</th><th className="right">Days at 100</th><th className="right">Best day, USD</th><th className="right">Worst day, USD</th><th className="right">Lost half or more</th></tr></thead><tbody>{m.plans.filter((x) => x.risk >= 0.5).map((x) => <tr key={x.risk}><td className="num">{x.risk}%{x.risk > 2 && <span className="tiny faint"> not allowed</span>}</td><td className="right num">{x.reached}</td><td className="right num">{money(x.best)}</td><td className="right num">{money(x.worst)}</td><td className="right num">{x.lost_half}</td></tr>)}</tbody></table></div>
          <p className="small muted board-note">{m.plans[0]!.days.toLocaleString("en-US")} days, January 2022 to December 2026, Smart breakout with costs. Each day starts at 20 dollars.</p>
        </Panel>
        <Panel title="How long it takes at a careful risk" help="slow" flush>
          <div className="table-wrap"><table className="slim pad"><thead><tr><th>Risk per trade</th><th className="right">20 to 100 takes</th><th className="right">Half of the cases</th><th className="right">After one year</th></tr></thead><tbody>{m.slow.map((x) => <tr key={x.risk}><td className="num">{x.risk}%</td><td className="right num">{price(x.middle, 0)} years</td><td className="right num">{price(x.early, 0)} to {price(x.late, 0)}</td><td className="right num">{money(x.year)}</td></tr>)}</tbody></table></div>
          <p className="small muted board-note">If the coming years were like the tested ones. Nobody knows that.</p>
        </Panel>
      </div>
    </div>
  );
}

export function ChallengeScreen() {
  const { data: d } = useChallenge();
  return (
    <div className="page">
      <header><h1>20 to 100 challenge</h1><Chip tone="lab">Paper money only</Chip></header>
      {!d ? <Skeleton height={320} /> : <>
        <Panel title={d.current ? "Your challenge" : "Start a challenge"} help="challenge">
          {d.current ? <Running d={d} /> : <div className="stack"><p>A small paper account with live prices. It follows the same signals and the same safety checks as the main one, so you see what really happens to a small account.</p><Start /></div>}
        </Panel>
        <Truth d={d} />
        <div className="cols two">
          <Panel title="Does a small account work at all?" help="fits">{d.fits.length ? <div className="stack-2"><ul className="stack-2">{d.fits.map((x) => <li key={x.name} className="row between"><span>{x.name}</span><span className="num">{money(x.risk)} USD</span></li>)}</ul><p className="small muted">The smallest possible trade risks this much with a usual stop. With 20 dollars and 1% risk you may risk 0.20, so only markets below that can be traded.</p></div> : <p className="small muted">Needs live prices.</p>}</Panel>
          <Panel title="Earlier challenges">{d.past.length ? <div className="table-wrap"><table className="slim"><thead><tr><th>Started</th><th className="right">Start</th><th className="right">Goal</th><th className="right">End</th><th>How</th></tr></thead><tbody>{d.past.map((c) => <tr key={c.id}><td className="num faint">{atShort(c.started_ts)}</td><td className="right num">{money(c.start)}</td><td className="right num">{money(c.goal)}</td><td className="right num">{money(c.final)}</td><td>{ENDING[c.ending ?? ""] ?? c.ending}</td></tr>)}</tbody></table></div> : <Empty>None yet.</Empty>}</Panel>
        </div>
        <Note tone="warn">Please do not try this with real money. The one-day jump is a bet that usually loses everything, and the app cannot and will not place real orders.</Note>
      </>}
    </div>
  );
}
