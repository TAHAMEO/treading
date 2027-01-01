import { DownloadCloud, FlaskConical, ListChecks } from "lucide-react";
import { type SubmitEvent, useMemo, useState } from "react";
import { LineChart, type LineSeries } from "../charts/line";
import { CheckRow, Empty, Field, Note, Panel, Skeleton } from "../design/components";
import { useCommand, useResearch, useStudy } from "../lib/api";
import { atDay, atShort, price, r, share } from "../lib/format";
import { TIME_NAMES } from "../lib/times";
import type { Research, RunName, Study, StudyLine, Timeframe } from "../lib/types";
import { DialPanel, ExpectPanel, LongCheckPanel } from "./LongCheck";
import { ForwardPanels } from "./Models";
import { ResearchChip } from "./Setups";

const ROWS: [RunName, LineSeries["tone"]][] = [["idea", "main"], ["without_filter", "quiet"], ["simple_breakout", "quiet2"], ["coin_flip", "quiet3"]];
const NAMES: Record<RunName, string> = { idea: "This idea", without_filter: "Without its filter", simple_breakout: "Simple breakout", coin_flip: "Coin flip" };
const VERDICT: Record<string, [string, string]> = {
  PASSED: ["Passed", "It held up on data it had not seen, after costs. The future can still differ."],
  NOT_PROVEN: ["Not proven", "After costs, the result could easily be luck."],
  TOO_FEW_TRADES: ["Too few trades to know", "There were fewer than 100 test trades, so no honest answer is possible yet."],
};
const fmtR = (v: number) => `${price(v, 0)} R`;

function StudyView({ s, name }: { s: Study; name: string }) {
  const series = useMemo(() => ROWS.map(([k, tone]) => ({ name: NAMES[k], tone, points: s.curves[k], step: true })).filter((x) => x.points.length > 1), [s]);
  const lows = ROWS.map(([k]) => s.table[k]);
  const lo = Math.min(0, ...lows.map((x) => x.low ?? 0));
  const hi = Math.max(0, ...lows.map((x) => x.high ?? 0));
  const at = (v: number) => `${((v - lo) / (hi - lo || 1)) * 96 + 2}%`;
  const [word, text] = VERDICT[s.verdict] ?? [s.verdict, ""];
  return (
    <div className="stack">
      <Panel title={`${name}, ${s.timeframe}`} actions={<ResearchChip verdict={s.verdict} />}>
        <div className="stack">
          <div><p className={`verdict ${s.verdict === "PASSED" ? "ok" : "warn"}`}>{word}</p><p className="muted">{text}</p></div>
          <div>{s.tests.map((t) => <CheckRow key={t.id} ok={t.passed}>{t.text}</CheckRow>)}</div>
        </div>
      </Panel>
      <Panel title="Average result per trade" help="compare" flush>
        <div className="table-wrap"><table>
          <thead><tr><th>Rule</th><th className="right">Trades</th><th className="right">Average</th><th>Likely range, with zero marked</th><th className="right">Winners</th><th className="right">Total</th><th className="right">Worst drop</th></tr></thead>
          <tbody>{ROWS.map(([k]) => { const x = s.table[k]; return <tr key={k}><td>{NAMES[k]}</td><td className="right num">{x.trades}</td><td className="right num">{r(x.mean_r)}</td><td>{x.low !== null && x.high !== null && x.mean_r !== null ? <div className="ci" title={`${r(x.low)} to ${r(x.high)}`}><u style={{ left: at(0) }} /><i style={{ left: at(x.low), right: `calc(100% - ${at(x.high)})` }} /><b className={k === "idea" ? "" : "quiet"} style={{ left: at(x.mean_r) }} /></div> : "–"}</td><td className="right num">{share(x.win_rate)}</td><td className="right num">{r(x.total_r)}</td><td className="right num">{price(x.worst_drop_r, 1)} R</td></tr>; })}</tbody>
        </table></div>
      </Panel>
      <Panel title="Total result over the unseen period" flush>{series.length ? <div style={{ paddingBottom: 12 }}><LineChart series={series} height={260} format={fmtR} label="Total result of each rule over time, in R" zero /></div> : <Empty>No trades to draw.</Empty>}</Panel>
      <Panel title="How this was tested"><div className="small muted stack-2">
        <p>Tested on unseen data from {atDay(s.unseen_from)} to {atDay(s.unseen_to)}, with {s.costs}. Before costs the average was {r(s.before_costs.mean_r)}.</p>
        <p>{s.trials} versions have been tried so far on this data. The more that are tried, the better the best one looks by luck, so the bar rises. Score against luck, after allowing for that: {share(s.chance_real)}. It needs 95%.</p>
        <p>Data: {s.data.summary} Fingerprint <span className="num">{s.data.fingerprint}</span>.</p></div></Panel>
    </div>
  );
}

const SHORT: Record<string, string> = { "XAU-PERP": "Gold", "BTC-PERP": "Bitcoin", "ETH-PERP": "Ether" };
const column = (x: { symbol: string; cost_symbol: string }) => `${SHORT[x.symbol] ?? x.symbol}${x.cost_symbol === "XAUUSD" ? ", broker costs" : ""}`;

/** The newest result of every test side by side. An idea that works in only one box is probably luck. */
function Scoreboard({ d, open, onPick }: { d: Research; open: number | undefined; onPick: (id: number) => void }) {
  const newest = new Map<string, StudyLine>();
  for (const x of d.results) { const k = `${x.strategy}|${x.timeframe}|${column(x)}`; if (!newest.has(k)) newest.set(k, x); }
  const columns = [...new Set(d.data.flatMap((m) => (m.symbol === "XAU-PERP" ? [{ symbol: m.symbol, cost_symbol: "XAUUSD" }, { symbol: m.symbol, cost_symbol: m.symbol }] : [{ symbol: m.symbol, cost_symbol: m.symbol }])).map(column))].filter((c) => [...newest.keys()].some((k) => k.endsWith(`|${c}`)));
  const cells = [...newest.values()];
  const passed = cells.filter((x) => x.verdict === "PASSED").length;
  return (
    <Panel title="All tests side by side" help="scoreboard" flush>
      <div className="table-wrap"><table className="board">
        <thead><tr><th>Idea</th>{columns.map((c) => <th key={c} className="right">{c}</th>)}</tr></thead>
        <tbody>{d.strategies.flatMap((s) => s.timeframes.filter((t) => cells.some((x) => x.strategy === s.id && x.timeframe === t)).map((t) => <tr key={s.id + t}><td>{s.name}, {t}</td>{columns.map((c) => {
          const x = newest.get(`${s.id}|${t}|${c}`);
          return <td key={c} className="right">{x ? <button className="board-cell" aria-pressed={x.id === open} aria-label={`${s.name}, ${t}, ${c}: ${r(x.mean_r)}, ${x.trades} trades. ${VERDICT[x.verdict]?.[0] ?? ""}`} onClick={() => onPick(x.id)}><span className={`num ${x.verdict === "PASSED" ? "pass" : ""}`}>{r(x.mean_r)}</span><span className="tiny faint">{x.trades} trades</span></button> : <span className="faint">–</span>}</td>;
        })}</tr>))}</tbody>
      </table></div>
      <p className="small muted board-note">{passed ? `${passed} of ${cells.length} passed.` : `None of these ${cells.length} passed.`} The number is the average result per trade after costs, on data the idea had not seen.</p>
    </Panel>
  );
}

function Controls({ d }: { d: Research }) {
  const { send, busy } = useCommand();
  const [f, setF] = useState({ symbol: "XAU-PERP", strategy: d.strategies[0]?.id ?? "", timeframe: "1h", costs: "broker" });
  const times = d.strategies.find((s) => s.id === f.strategy)?.timeframes ?? [];
  const timeframe = times.includes(f.timeframe as Timeframe) ? f.timeframe : (times[0] ?? "4h");
  const gold = f.symbol === "XAU-PERP";
  const cost_symbol = gold && f.costs === "broker" ? "XAUUSD" : f.symbol;
  const any = d.data.some((x) => x.bars > 0);
  const ready = d.data.find((x) => x.symbol === f.symbol && x.bars > 0);
  const run = (e: SubmitEvent) => { e.preventDefault(); void send("RUN_STUDY", { symbol: f.symbol, strategy: f.strategy, timeframe, cost_symbol }); };
  const pick = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <Panel title="Test an idea" help="research">
      <form className="stack-2" onSubmit={run}>
        <Field label="Idea"><select value={f.strategy} onChange={pick("strategy")}>{d.strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Market"><select value={f.symbol} onChange={pick("symbol")}>{d.data.map((x) => <option key={x.symbol} value={x.symbol}>{x.name}</option>)}</select></Field><Field label="Candles"><select value={timeframe} onChange={pick("timeframe")}>{times.map((t) => <option key={t} value={t}>{TIME_NAMES[t]}</option>)}</select></Field>
        {gold && <Field label="Whose costs?"><select value={f.costs} onChange={pick("costs")}><option value="broker">A gold broker (estimate)</option><option value="exchange">The futures exchange</option></select></Field>}
        <button className="btn solid" disabled={busy || d.job.running || !ready}><FlaskConical size={16} />{d.job.running ? "Working" : "Run the test"}</button>
        {any && <button type="button" className="btn" disabled={busy || d.job.running} onClick={() => void send("RUN_ALL_STUDIES")}><ListChecks size={16} />Run every test</button>}
        {!ready && <p className="small muted">Download this market's history first.</p>}
      </form>
    </Panel>
  );
}

export function ResearchScreen() {
  const { data: d } = useResearch();
  const { send, busy } = useCommand();
  const [picked, pick] = useState<number | null>(null);
  const line = d?.results.find((x) => x.id === picked) ?? d?.results[0];
  const { data: s } = useStudy(line?.id);
  if (!d) return <div className="page"><header><h1>Research</h1></header><Skeleton height={400} /></div>;
  const name = (id: string) => d.strategies.find((x) => x.id === id)?.name ?? id;
  return (
    <div className="page">
      <header><h1>Research</h1></header>
      {(d.job.running || d.job.error) && <div role="status"><Note tone={d.job.error ? "bad" : ""}>{d.job.error || d.job.text}</Note></div>}
      <LongCheckPanel check={d.long_check} names={d.strategies} />
      <DialPanel dial={d.dial} />
      <ForwardPanels />
      <ExpectPanel names={d.strategies} />
      <div className="cols main-side">
        <div className="stack">{d.results.length > 1 && <Scoreboard d={d} open={line?.id} onPick={pick} />}{line ? (s ? <StudyView s={s} name={`${name(s.strategy)}, ${column(s)}`} /> : <Skeleton height={400} />) : <Panel title="No tests yet"><Empty>Does an idea still work once costs are paid? Download the history, then run a test. It takes a few seconds.</Empty></Panel>}</div>
        <div className="stack">
          <Controls d={d} />
          <Panel title="Price history" help="data" flush><ul className="list">{d.data.map((x) => <li key={x.symbol} className="row"><div className="grow"><div>{x.name}</div><div className="tiny faint">{x.bars ? `${x.bars.toLocaleString("en-US")} candles, ${atDay(x.first_ts)} to ${atDay(x.last_ts)}` : "Not downloaded"}</div></div><button className="btn sm" disabled={busy || d.job.running} onClick={() => void send("DOWNLOAD_HISTORY", { symbol: x.symbol })}><DownloadCloud size={14} />{x.bars ? "Update" : "Download"}</button></li>)}</ul></Panel>
          {d.results.length > 1 && <Panel title="Latest tests" flush>{d.results.slice(0, 8).map((x) => <button key={x.id} className="setup-row" aria-pressed={x.id === line?.id} onClick={() => pick(x.id)}><span>{name(x.strategy)}, {x.timeframe}</span><ResearchChip verdict={x.verdict} /><span className="tiny faint">{column(x)}, {atShort(x.ts)}</span></button>)}</Panel>}
        </div>
      </div>
    </div>
  );
}
