import { useState } from "react";
import { FanChart } from "../charts/fan";
import { Chip, Panel, Result, Segmented, Skeleton, Stat } from "../design/components";
import { useExpect } from "../lib/api";
import { percent, price, r, share, signed } from "../lib/format";
import { useUi } from "../lib/store";
import { TIME_NAMES } from "../lib/times";
import type { CostGroup, Dial, LongCheck, Part } from "../lib/types";
import { GROUPS, worth, YearBars } from "./Plan";

function Parts({ title, rows }: { title: string; rows: [string, Part & { low?: number; high?: number }][] }) {
  return (
    <div className="stack-2"><h3>{title}</h3><div className="table-wrap"><table className="slim">
      <thead><tr><th>Where</th><th className="right">Trades</th><th className="right">Won</th><th className="right">Per trade</th></tr></thead>
      <tbody>{rows.map(([name, x]) => <tr key={name}><td>{name}</td><td className="right num">{x.trades.toLocaleString("en-US")}</td><td className="right num">{share(x.win_rate)}</td><td className="right"><Result value={x.mean_r} text={r(x.mean_r)} /></td></tr>)}</tbody>
    </table></div></div>
  );
}

export function LongCheckPanel({ check, names }: { check: LongCheck; names: { id: string; name: string }[] }) {
  const { idea, set } = useUi();
  const rows = names.flatMap((n) => { const v = check.ideas[n.id]; return v ? [{ ...n, v }] : []; });
  const line = rows.find((x) => x.id === idea) ?? rows[0];
  if (!line) return null;
  const { v } = line;
  return (
    <Panel title="The long check: every idea over many years" help="long" flush>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Every idea"><table className="board">
        <thead><tr><th>Idea</th><th className="right">Trades</th><th className="right">Won</th><th className="right">Lost</th><th className="right">Average win</th><th className="right">Average loss</th><th className="right">Per trade</th><th className="right">Likely range</th><th className="right">Losses in a row</th><th>Verdict</th></tr></thead>
        <tbody>{rows.map(({ id, name, v: { all: a } }) => <tr key={id} aria-selected={id === line.id}><td><button className="link" aria-pressed={id === line.id} onClick={() => set({ idea: id })}>{name}</button></td><td className="right num">{a.trades.toLocaleString("en-US")}</td><td className="right num">{share(a.win_rate)}</td><td className="right num">{share(1 - a.win_rate)}</td><td className="right num">{r(a.average_win)}</td><td className="right num">{r(a.average_loss)}</td><td className="right"><Result value={a.mean_r} text={r(a.mean_r)} /></td><td className="right num">{r(a.low)} to {r(a.high)}</td><td className="right num">up to {a.losing_run}</td><td><Chip tone={worth(a)[1]}>{worth(a)[0]}</Chip></td></tr>)}</tbody>
      </table></div>
      <div className="cols two" style={{ padding: 16 }}>
        <div className="stack-2"><h3>{line.name}, average per trade each year, in R</h3><YearBars rows={v.years.map((y) => ({ name: String(y.year), mean: y.mean_r, trades: y.trades }))} what="year" />
          <p className="small muted">With {v.filter}: {share(v.all.win_rate)} won, {r(v.all.mean_r)} per trade. Without it: {share(v.without_filter.win_rate)} won, {r(v.without_filter.mean_r)}.</p></div>
        <Parts title={`${line.name}, by market and costs`} rows={(Object.keys(GROUPS) as CostGroup[]).map((k) => [GROUPS[k], v.groups[k]])} />
        <Parts title={`${line.name}, by candle length`} rows={Object.entries(v.timeframes).map(([k, x]) => [TIME_NAMES[k] ?? k, x])} />
        <Parts title={`${line.name}, buying and selling`} rows={[["Buy", v.sides.long], ["Sell", v.sides.short]]} />
      </div>
      <p className="small muted board-note">Gold from 2019, Bitcoin and Ether from 2022, up to {check.until}, after costs. The first line counts gold at a broker's costs. 1 R is the money at risk in one trade. "Came out ahead" means ahead even at the low end of the likely range.</p>
    </Panel>
  );
}

const RISKS = [["0.25", "0.25%"], ["0.5", "0.5%"], ["1", "1%"], ["2", "2%"]] as const;
const EXPECTED = ["smart_breakout", "high_win_rate", "trend_follow"];
/** What one year could look like, drawn from the idea's own results. */
export function ExpectPanel({ names }: { names: { id: string; name: string }[] }) {
  const { idea, set } = useUi();
  const [risk, setRisk] = useState<(typeof RISKS)[number][0]>("0.5");
  const ideas = names.filter((n) => EXPECTED.includes(n.id));
  const id = ideas.some((n) => n.id === idea) ? idea : "smart_breakout";
  const { data: e } = useExpect(id, risk);
  return (
    <Panel title="What could one year look like?" help="expect">
      <div className="stack">
        <div className="row wrap between"><Segmented label="Idea" value={id} options={ideas.map((n) => [n.id, n.name] as const)} onChange={(x) => set({ idea: x })} /><Segmented label="Risk per trade" value={risk} options={RISKS} onChange={setRisk} /></div>
        {!e ? <Skeleton height={330} /> : <>
          <dl className="stats"><Stat label="The middle year"><Result value={e.typical} text={percent(e.typical, 1)} /></Stat><Stat label="A bad year (1 in 20)"><Result value={e.bad} text={percent(e.bad, 1)} /></Stat><Stat label="A good year (1 in 20)"><Result value={e.good} text={percent(e.good, 1)} /></Stat><Stat label="Chance of a losing year"><span className="num">{share(e.losing_year)}</span></Stat><Stat label="Deepest fall, usual"><span className="num">{share(e.fall, 1)}</span></Stat><Stat label="Deepest fall, bad year"><span className="num">{share(e.bad_fall, 1)}</span></Stat><Stat label="Losses in a row, usual"><span className="num">{e.losing_run}</span></Stat></dl>
          <div style={{ margin: "0 -16px" }}><FanChart e={e} height={260} /></div>
          <p className="small muted">{e.years.toLocaleString("en-US")} made-up years of {e.trades} trades each, drawn at random from the idea's {e.drawn_from.toLocaleString("en-US")} real past results, with {risk}% of the account at risk per trade. It assumes the future is like the past, and every trade is taken. Real years can be worse than any line here.</p>
        </>}
      </div>
    </Panel>
  );
}

/** The same trades with nearer and farther targets: more wins, less money. */
export function DialPanel({ dial }: { dial: Dial }) {
  const best = Math.max(...dial.rows.map((x) => x.mean_r));
  const { fresh: f } = dial;
  return (
    <Panel title="Why not 90% wins? The same trades with other targets" help="dial" flush>
      <div className="table-wrap"><table>
        <thead><tr><th>Target</th><th style={{ minWidth: 140 }}>Won</th><th className="right">Won</th><th style={{ minWidth: 140 }}>Left after costs</th><th className="right">Per trade</th><th className="right">100 trades at 1% risk</th></tr></thead>
        <tbody>{dial.rows.map((x) => <tr key={x.target} aria-selected={x.target === dial.chosen}><td className="num">{price(x.target, 2)} R{x.target === dial.chosen && <div className="tiny faint">High win rate uses this</div>}</td><td><div className="score" aria-hidden="true"><i className="low" style={{ width: share(x.won, 1) }} /></div></td><td className="right num">{share(x.won)}</td><td><div className="score" aria-hidden="true"><i style={{ width: share(Math.max(0, x.mean_r) / best, 1) }} /></div></td><td className="right"><Result value={x.mean_r} places={3} text={`${signed(x.mean_r, 3)} R`} /></td><td className="right"><Result value={x.mean_r} text={`${signed(x.mean_r * 100, 1)}%`} /></td></tr>)}</tbody>
      </table></div>
      <p className="small muted board-note">A target of 0.50 R pays half of what a loss costs. Measured once on gold from 2019, Bitcoin and Ether from 2022, which the scorer never saw. Two rules were fixed before the test, 0.33 R and 0.50 R. Only 0.50 R passed, and on gold alone it is not proven. On {f.markets} other markets it won {share(f.won)} of {f.trades.toLocaleString("en-US")} trades but made only {signed(f.mean_r, 3)} R per trade, which may be luck. So the app offers it for its own three markets only.</p>
    </Panel>
  );
}
