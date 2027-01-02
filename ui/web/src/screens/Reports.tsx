import { Download } from "lucide-react";
import { useMemo, useState } from "react";
import { LineChart } from "../charts/line";
import { Empty, Field, Panel, Result, Segmented, Skeleton, Stat } from "../design/components";
import { useReport } from "../lib/api";
import { atShort, DASH, money, price, r } from "../lib/format";
import type { Report } from "../lib/types";
import { WinLoss } from "./Plan";

const LEDGERS = [["PAPER", "Paper"], ["CHALLENGE", "Challenge"], ["PRACTICE", "Practice"], ["OWN", "My own trades"]] as const;
const KINDS = [["day", "Today"], ["week", "Week"], ["month", "Month"], ["quarter", "Quarter"], ["all", "All"], ["custom", "Pick days"]] as const;
const DAY = 86_400_000, PKT = 5 * 3_600_000;
/** A day picked in the calendar starts at midnight in Pakistan. */
const midnight = (day: string) => Date.parse(`${day}T00:00:00Z`) - PKT;
const pct = (x: number | null | undefined, places = 1) => (x === null || x === undefined ? DASH : `${price(x, places)}%`);

const PARTS: [keyof Pick<Report, "ideas" | "markets" | "sessions" | "reasons">, string][] = [["ideas", "By idea"], ["markets", "By market"], ["sessions", "By trading hours"], ["reasons", "How trades ended"]];
const ENDED: Record<string, string> = { STOP: "Stop", TARGET: "Target", TIME: "Time ran out", MANUAL: "You closed it", TRAIL: "Moving stop" };

function Parts({ d, k }: { d: Report; k: (typeof PARTS)[number][0] }) {
  return <div className="table-wrap"><table className="slim pad"><thead><tr><th /><th className="right">Trades</th><th className="right">Won</th><th className="right">Average</th><th className="right">Result, USD</th></tr></thead><tbody>{d[k].map((x) => <tr key={x.name}><td>{ENDED[x.name] ?? x.name}{x.few && <span className="tiny faint"> few</span>}</td><td className="right num">{x.trades}</td><td className="right num">{pct(x.win_rate, 0)}</td><td className="right">{x.expectancy === null ? DASH : <Result value={x.expectancy} text={r(x.expectancy)} />}</td><td className="right"><Result value={x.net} /></td></tr>)}</tbody></table></div>;
}

function Body({ d }: { d: Report }) {
  const w = d.whole, a = d.account;
  const curve = useMemo(() => [{ name: "Account without deposits", tone: "main" as const, step: true, points: a.curve }], [a.curve]);
  const whole = Math.max(0, ...a.curve.map((x) => x[1])) >= 1000;
  return (
    <>
      <div className="cols main-side">
        <Panel title="In numbers" help="report">
          <div className="stack">
            <p className="small muted">{d.source}. {d.from ? `${atShort(d.from)} to ${atShort(d.to)}` : `Until ${atShort(d.to)}`}.</p>
            {w.trades === 0 ? <Empty>No trade was closed in this time, so there is no win rate.</Empty> : <>
              <dl className="stats"><Stat label="Result after costs, USD"><Result value={w.net} /></Stat><Stat label="Growth without deposits">{a.growth === null ? DASH : <Result value={a.growth} text={`${a.growth > 0 ? "+" : ""}${pct(a.growth, 2)}`} />}</Stat><Stat label="Costs paid"><span className="num">{money(w.costs)}</span></Stat><Stat label="Average result">{w.expectancy === null ? DASH : <Result value={w.expectancy} text={r(w.expectancy)} />}</Stat><Stat label="Profit factor"><span className="num">{w.lost ? price(w.profit_factor, 2) : "No loss"}</span></Stat><Stat label="Largest fall"><span className="num">{pct(a.fall)}</span></Stat><Stat label="Longest losing run"><span className="num">{w.losing_run}</span></Stat></dl>
              <div style={{ maxWidth: 460 }}><WinLoss won={w.won / w.trades} trades={w.trades} /></div>
              {w.low !== null && <p className="small muted">The true average probably lies between {r(w.low)} and {r(w.high)}. If that range touches zero, the result can be luck.</p>}</>}
            {curve[0]!.points.length > 1 && <LineChart series={curve} height={200} format={whole ? (v) => price(v, 0) : money} label="Account without deposits" />}
          </div>
        </Panel>
        <div className="stack">
          <Panel title="Khulasa"><ul className="plain">{d.urdu.map((x) => <li key={x} lang="ur-Latn" translate="no">{x}</li>)}</ul></Panel>
          {d.to_do.length > 0 && <Panel title="What to look at"><ul className="plain">{d.to_do.map((x) => <li key={x}>{x}</li>)}</ul></Panel>}
          {d.missing.length > 0 && <Panel title="What is missing"><ul className="plain small">{d.missing.map((x) => <li key={x}>{x}</li>)}</ul></Panel>}
        </div>
      </div>
      {w.trades > 0 && <div className="cols two">{PARTS.filter(([k]) => d[k].length > 0).map(([k, name]) => <Panel key={k} title={name} flush><Parts d={d} k={k} /></Panel>)}</div>}
      {d.forecasts.length > 0 && <Panel title="Forecasts in this time" help="record" flush><div className="table-wrap"><table className="slim pad"><thead><tr><th>Forecast</th><th className="right">Finished</th><th className="right">Apart in time</th><th className="right">Right</th><th className="right">Usual answer</th><th className="right">Inside the 80% range</th><th className="right">Waiting</th></tr></thead><tbody>{d.forecasts.map((x) => { const say = (v: number | undefined) => (x.enough && v !== undefined ? pct(v * 100, 0) : x.done ? "Too few" : DASH); return <tr key={`${x.name}${String(x.hours)}`}><td>{x.name}, {x.hours}h</td><td className="right num">{x.done}</td><td className="right num">{x.separate}</td><td className="right num">{say(x.right)}</td><td className="right num">{say(x.usual_right)}</td><td className="right num">{say(x.inside)}</td><td className="right num">{x.WAITING}</td></tr>; })}</tbody></table></div></Panel>}
      <p className="tiny faint">{d.costs_note} Times are {d.zone}. Report {d.run}.</p>
    </>
  );
}

export function ReportsScreen() {
  const [ledger, setLedger] = useState<(typeof LEDGERS)[number][0]>("PAPER");
  const [kind, setKind] = useState<(typeof KINDS)[number][0]>("week");
  const [days, setDays] = useState({ from: "", to: "" });
  const ready = kind !== "custom" || (days.from !== "" && days.to !== "" && days.from <= days.to);
  const range = kind === "custom" && ready ? `?start=${String(midnight(days.from))}&end=${String(midnight(days.to) + DAY)}` : "";
  const { data: d, isError } = useReport(ledger, kind, range, ready);
  return (
    <div className="page">
      <header><h1>Reports</h1><div className="row wrap">{(["pdf", "html", "csv"] as const).map((form) => <a key={form} className="btn sm plain-link" aria-disabled={!ready} href={ready ? `/api/report-file/${ledger}/${kind}.${form}${range}` : undefined} download><Download size={14} />{form === "pdf" ? "PDF" : form === "html" ? "Web page" : "Spreadsheet"}</a>)}</div></header>
      <div className="row wrap"><Segmented label="Account" value={ledger} options={LEDGERS} onChange={setLedger} /><Segmented label="Time" value={kind} options={KINDS} onChange={setKind} /></div>
      {kind === "custom" && <div className="row wrap"><Field label="From"><input type="date" value={days.from} onChange={(e) => setDays({ ...days, from: e.target.value })} /></Field><Field label="To"><input type="date" value={days.to} onChange={(e) => setDays({ ...days, to: e.target.value })} /></Field>{days.from && days.to && !ready && <p className="small muted">The end is before the start.</p>}</div>}
      {!ready ? <Panel title="Pick days"><Empty>Choose the first and the last day.</Empty></Panel> : isError ? <Panel title="Report"><Empty>The report could not be made.</Empty></Panel> : d ? <Body d={d} /> : <Skeleton height={300} />}
    </div>
  );
}
