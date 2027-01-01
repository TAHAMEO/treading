import { ShieldCheck } from "lucide-react";
import { Chip, Empty, Panel, Result, Segmented, Skeleton, Stat } from "../design/components";
import { useRisk } from "../lib/api";
import { money, price, r, share } from "../lib/format";
import { useUi } from "../lib/store";
import type { Overview, Risk } from "../lib/types";
import { Calculator } from "./Home";
import { useInstrument } from "./shared";
import { SideWord } from "./Setups";
import { WhatIfPanel } from "./WhatIf";

export const IDEA_NAMES: Record<string, string> = { smart_breakout: "Smart breakout", high_win_rate: "High win rate", trend_follow: "Trend follow", squeeze_breakout: "Squeeze breakout", sweep_reversal: "Sweep and return", own: "Your own", own_idea: "Your own" };

function Limits({ d }: { d: Risk }) {
  const go = useUi((s) => s.go);
  const full = d.limits.filter((x) => Number(x.share ?? 1) >= 1);
  return (
    <Panel title="How much of your limits is used" help="risklimits" actions={<><Chip tone={full.length ? "bad" : "ok"}>{full.length ? "New trades stopped" : "All inside"}</Chip><button className="btn sm" onClick={() => go("settings")}>Change</button></>}>
      {d.equity <= 0 ? <Empty action={<button className="btn solid" onClick={() => go("paper")}>Add starting money</button>}>This account is empty, so there is nothing to lose yet.</Empty> : (
        <ul className="limits">{d.limits.map((x) => {
          const used = Math.min(1, Number(x.share ?? 1));
          return <li key={x.name}><div className="row between"><strong>{x.name}</strong><span className="small"><span className="num">{money(x.used)}</span> <span className="faint">of {money(x.limit)} USD</span></span></div>
            <div className="meter" role="meter" aria-label={x.name} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(used * 100)}><i className={used >= 1 ? "full" : used >= 0.7 ? "near" : ""} style={{ width: share(used, 1) }} /></div><p className="tiny faint">{x.what}</p></li>;
        })}</ul>)}
    </Panel>
  );
}

function AtStake({ d }: { d: Risk }) {
  return (
    <Panel title="What is at stake now" help="badday">
      <div className="stack">
        <dl className="stats"><Stat label="If every stop is hit, USD"><span className="num">{money(-d.stake || 0)}</span></Stat><Stat label="Of the account"><span className="num">{share(d.stake_share, 2)}</span></Stat><Stat label="Size of all trades, USD"><span className="num">{money(d.worth)}</span></Stat><Stat label="Times the account"><span className="num">{d.leverage === null ? "–" : `${price(d.leverage, 2)}x`}</span></Stat><Stat label="A bad day (1 in 20), USD"><span className="num">{d.bad_day === null ? (d.positions.length ? "–" : "0.00") : money(-d.bad_day || 0)}</span></Stat></dl>
        {d.positions.length === 0 ? <p className="small muted">No open trades, so nothing is at risk.</p> : <div className="table-wrap"><table className="slim"><thead><tr><th>Open trade</th><th className="right">Size, USD</th><th className="right">At the stop</th><th className="right">Of the account</th></tr></thead><tbody>{d.positions.map((p, i) => <tr key={i}><td><SideWord side={p.side} /> {p.name}</td><td className="right num">{money(p.worth)}</td><td className="right num">{money(-p.at_stop || 0)}</td><td className="right num">{share(p.share, 2)}</td></tr>)}</tbody></table></div>}
      </div>
    </Panel>
  );
}

function Jumps({ d }: { d: Risk }) {
  return (
    <Panel title="If price jumps over your stops" help="gaps">
      {d.positions.length === 0 ? <p className="small muted">With open trades, this shows what a sudden jump of 1% to 10% would cost. Stops cannot help then, so keep the size small before weekends and big news.</p> : <div className="table-wrap"><table className="slim"><thead><tr><th>Jump against all trades</th><th className="right">Loss, USD</th><th className="right">Of the account</th></tr></thead><tbody>{d.gaps.map((g) => <tr key={g.move_pct}><td className="num">{g.move_pct}%</td><td className="right num">{money(-g.loss)}</td><td className="right num">{share(g.share, 1)}</td></tr>)}</tbody></table></div>}
    </Panel>
  );
}

const linkWord = (x: number) => (Math.abs(x) >= 0.7 ? "Almost one trade" : Math.abs(x) >= 0.4 ? "Linked" : "Mostly separate");
function Links({ d }: { d: Risk }) {
  return (
    <Panel title="Which markets move together" help="links">
      {d.links.length === 0 ? <p className="small muted">Needs about 100 hours of candles from two markets.</p> : <ul className="limits">{d.links.map((x) => <li key={x.a + x.b}><div className="row between"><span>{d.names[x.a]} and {d.names[x.b]}</span><strong className="num">{price(x.link, 2)}</strong></div><div className="meter" aria-hidden="true"><i className="plain" style={{ width: share(Math.abs(x.link ?? 0), 1) }} /></div><p className="tiny faint">{x.link === null ? "Unknown" : linkWord(x.link)}</p></li>)}</ul>}
    </Panel>
  );
}

function Needs({ d }: { d: Risk }) {
  const rows = Object.entries(d.ideas).sort((a, b) => b[1].mean_r - a[1].mean_r);
  return (
    <Panel title="Win rate is not enough: what each idea needs" help="needs" flush>
      <div className="table-wrap"><table>
        <thead><tr><th>Idea</th><th style={{ minWidth: 170 }}>Won, and what it needs</th><th className="right">Won</th><th className="right">Needs</th><th className="right">Per trade</th><th className="right">5 losses in a row</th><th className="right">7 in a row</th></tr></thead>
        <tbody>{rows.map(([id, n]) => <tr key={id}><td>{IDEA_NAMES[id] ?? id}</td><td><div className="score" aria-hidden="true"><i className={n.win_rate > n.needed ? "" : "low"} style={{ width: share(n.win_rate, 1) }} /><u style={{ left: share(n.needed, 1) }} /></div></td><td className="right num">{share(n.win_rate)}</td><td className="right num">{share(n.needed)}</td><td className="right"><Result value={n.mean_r} text={r(n.mean_r)} /></td>{[5, 7].map((k) => <td key={k} className="right num">{share(n.runs.find((x) => x.length === k)?.chance)}</td>)}</tr>)}</tbody>
      </table></div>
      <p className="small muted board-note">From the long check, after costs. The last columns: the chance of such a losing run at least once in 100 trades. A run like that is normal and is no reason to double the size. At {d.risk_per_trade_pct}% risk per trade, 7 losses in a row cost about {price(Number(d.risk_per_trade_pct) * 7, 1)}% of the account.</p>
    </Panel>
  );
}

export function RiskScreen({ o }: { o: Overview }) {
  const { account, set } = useUi();
  const inst = useInstrument(o);
  const { data } = useRisk(account);
  const d = data?.ledger === account ? data : undefined;
  return (
    <div className="page">
      <header><h1>Risk</h1><Segmented label="Account" value={account} options={[["PAPER", "Live prices"], ["PRACTICE", "Practice prices"]] as const} onChange={(a) => set({ account: a })} /></header>
      {!d ? <Skeleton height={320} /> : <>
        <div className="cols two"><Limits d={d} /><AtStake d={d} /></div>
        <div className="cols three"><Calculator inst={inst} equity={String(d.equity)} /><Jumps d={d} /><Links d={d} /></div>
        <div className="cols two"><WhatIfPanel key={inst.symbol} inst={inst} /><Panel title="Four habits that keep accounts alive"><ul className="habits">{[["Risk little per trade", "At 0.5%, ten losses in a row cost 5%. At 5%, they cost 40%."], ["Set the stop first", "Then work out the size from it, never the other way round."], ["Stop for the day", "After the daily limit the app refuses new trades. Trying to win it all back at once is how a small loss grows."], ["Smaller near news", "The spread grows many times over, and stops are filled worse than planned."]].map(([t, x]) => <li key={t}><ShieldCheck size={16} aria-hidden="true" /><div><strong>{t}</strong><p className="small muted">{x}</p></div></li>)}</ul></Panel></div>
        <Needs d={d} />
      </>}
    </div>
  );
}
