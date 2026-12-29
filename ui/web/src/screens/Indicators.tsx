import { CandlestickChart, Check, X } from "lucide-react";
import { Fragment, type ReactNode, useState } from "react";
import { INDICATOR_TONES } from "../charts/price";
import { Chip, Panel, Result, Segmented, Skeleton } from "../design/components";
import { useIndicators } from "../lib/api";
import { atDay, atUtcDay, price, r, share } from "../lib/format";
import { useUi } from "../lib/store";
import { TIME_LABELS, TIME_NAMES } from "../lib/times";
import type { IndicatorCell, IndicatorRow, Indicators, IndicatorVerdict, Instrument, Overview } from "../lib/types";
import { FramePicker, FramesPanel } from "./Frames";
import { WinLoss, YearBars } from "./Plan";
import { useInstrument } from "./shared";

export const VERDICTS: Record<IndicatorVerdict, [word: string, tone: "ok" | "bad" | "lab" | "", text: string]> = {
  EARNED: ["Clearly ahead", "ok", "Ahead even at the low end of its likely range."],
  LOST: ["Lost money", "bad", "Behind even at the high end of its likely range."],
  UNCLEAR: ["Could be luck", "lab", "The result is too close to zero to tell it from luck."],
  TOO_FEW: ["Too few trades", "", "Not enough trades to say anything."],
};
const FULL = 0.25;
const DEEPEST = 46;
/** Blue made money, amber lost it. The deeper the colour, the more per trade. */
export function shade(mean: number | null): string | undefined {
  if (mean === null || !mean) return undefined;
  return `color-mix(in srgb, var(${mean > 0 ? "--up" : "--down"}) ${Math.round(Math.min(1, Math.abs(mean) / FULL) * DEEPEST)}%, transparent)`;
}

/** The whole table in one honest sentence. */
export function verdictLine(table: Record<string, Record<string, IndicatorCell>>, market: string): ReactNode {
  const cells = Object.values(table).flatMap((x) => Object.values(x));
  const n = (v: IndicatorVerdict) => cells.filter((c) => c.verdict === v).length;
  const trades = cells.reduce((a, c) => a + c.trades, 0);
  return <><strong>{n("EARNED") ? `${n("EARNED")} of ${cells.length} combinations came out clearly ahead on ${market}.` : `None of the ${cells.length} combinations came out clearly ahead on ${market}.`}</strong> <span className="muted">{n("LOST")} lost money, {n("UNCLEAR") + n("TOO_FEW")} are too close to call. That is {trades.toLocaleString("en-US")} trades after costs. One indicator alone is not a trading plan.</span></>;
}

const said = (x: IndicatorRow) => (x.now ? <><span className={x.now.side === "long" ? "up" : "down"}>{x.now.side === "long" ? "Buy" : "Sell"}</span> <span className="faint">{x.now.bars_ago === 0 ? "just now" : `${x.now.bars_ago} ago`}</span></> : <span className="faint">–</span>);

function Heat({ d, metric, market }: { d: Indicators; metric: "win" | "mean"; market: "gold" | "crypto" }) {
  const { indicator, set, timeframe } = useUi();
  const { table } = d.check.markets[market];
  const kinds = [...new Set(d.about.map((x) => x.kind))];
  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Results of every indicator"><table className="heat">
      <thead><tr><th scope="col">Indicator</th><th scope="col">Last signal, {TIME_LABELS[d.timeframe]}</th>{d.check.times.map((t) => <th key={t} scope="col" className="cell" aria-label={TIME_NAMES[t]}>{TIME_LABELS[t]}</th>)}</tr></thead>
      <tbody>{kinds.map((kind) => (
        <Fragment key={kind}>
          <tr className="kind"><th colSpan={2 + d.check.times.length} scope="colgroup">{kind}</th></tr>
          {d.about.filter((x) => x.kind === kind).map((x) => {
            const live = d.rows.find((y) => y.id === x.id);
            return <tr key={x.id} aria-selected={x.id === indicator}>
              <th scope="row"><button className="link" aria-pressed={x.id === indicator} onClick={() => set({ indicator: x.id })}>{x.name}</button></th><td className="small">{live ? said(live) : <span className="faint">–</span>}</td>
              {d.check.times.map((t) => {
                const c = table[x.id]?.[t];
                if (!c || c.mean_r === null) return <td key={t} className="cell faint">–</td>;
                const [word] = VERDICTS[c.verdict];
                return <td key={t} className="cell"><button className="heat-cell num" style={{ background: shade(c.mean_r) }} aria-pressed={x.id === indicator && t === timeframe} aria-label={`${x.name}, ${TIME_NAMES[t]!}: ${share(c.win_rate)} won, ${r(c.mean_r)} per trade. ${word}.`} title={`${word}. ${share(c.win_rate)} of ${c.trades.toLocaleString("en-US")} trades won, ${r(c.mean_r)} per trade.`} onClick={() => set({ indicator: x.id, timeframe: t })}>
                  {metric === "win" ? share(c.win_rate) : price(c.mean_r, 2)}{c.verdict === "EARNED" ? <Check size={11} aria-hidden="true" /> : c.verdict !== "LOST" ? <sup aria-hidden="true">?</sup> : null}</button></td>;
              })}
            </tr>;
          })}
        </Fragment>))}</tbody>
    </table></div>
  );
}

/** Everything about one indicator: what it is, what it says now, what it did here and over many years. */
export function IndicatorCard({ d, inst, onChart, names }: { d: Indicators | undefined; inst: Instrument; onChart?: () => void; names?: string[] }) {
  const { indicator, timeframe, set } = useUi();
  const about = d?.about.find((x) => x.id === indicator) ?? d?.about[0];
  if (!d || !about) return <Panel title="Indicator"><Skeleton height={320} /></Panel>;
  const live = d.rows.find((x) => x.id === about.id);
  const row = d.check.markets[d.group].table[about.id] ?? {};
  const cell = row[timeframe];
  const market = d.group === "gold" ? "gold" : "Bitcoin and Ether";
  return (
    <Panel title={about.name} label="Indicator" help="indicator" actions={onChart ? undefined : <button className="icon-btn" aria-label="Back to the trade plan" title="Back to the trade plan" onClick={() => set({ indicatorOn: false })}><X size={16} /></button>}>
      <div className="stack">
        <div className="stack-2"><p>{about.what}</p><p className="small muted">{about.signal}</p></div>
        {names && names.length > 0 && <div className="legend">{names.map((n, i) => <span key={n}><i className="line" style={{ background: `var(--${(INDICATOR_TONES[i] ?? "ink3").replace(/(\d)/, "-$1")})` }} />{n}</span>)}</div>}
        {live && <div className="level">{live.now ? <><strong>Last signal: <span className={live.now.side === "long" ? "up" : "down"}>{live.now.side === "long" ? "buy" : "sell"}</span> at <span className="num">{price(live.now.price, inst.decimals)}</span></strong><p className="small muted">{live.now.bars_ago === 0 ? "On the newest candle" : `${live.now.bars_ago} candle${live.now.bars_ago === 1 ? "" : "s"} ago`} on the {TIME_LABELS[timeframe]} chart.</p></> : <p className="small muted">No signal on these candles.</p>}</div>}
        {live && <div className="stack-2"><h3>On the candles of this chart</h3><WinLoss won={live.score.win_rate} trades={live.score.trades} /><p className="tiny faint">Since {atDay(d.since)}, after costs. All together <Result value={live.score.total_r} text={r(live.score.total_r)} />. Too short a time to judge it.</p></div>}
        {cell && cell.mean_r !== null && <div className="stack-2">
          <div className="row between wrap"><h3>Over many years on {market}, {TIME_LABELS[timeframe]}</h3><Chip tone={VERDICTS[cell.verdict][1]}>{VERDICTS[cell.verdict][0]}</Chip></div>
          <WinLoss won={cell.win_rate} trades={cell.trades} />
          <p className="tiny faint">{VERDICTS[cell.verdict][2]} Average per trade {r(cell.mean_r)}, likely between {r(cell.low)} and {r(cell.high)}. Before costs it was {r(cell.before_costs)}.</p>
        </div>}
        <div className="stack-2"><h3>Average per trade by candle length, in R</h3><YearBars rows={d.check.times.flatMap((t) => { const c = row[t]; return c && c.mean_r !== null ? [{ name: TIME_LABELS[t]!, mean: c.mean_r, trades: c.trades }] : []; })} what="candle length" /></div>
        {onChart && <button className="btn solid" onClick={onChart}><CandlestickChart size={16} />Show it on the chart</button>}
      </div>
    </Panel>
  );
}

export function IndicatorsScreen({ o }: { o: Overview }) {
  const inst = useInstrument(o);
  const { timeframe, set, go } = useUi();
  const { data: d } = useIndicators(inst.symbol, timeframe);
  const [metric, setMetric] = useState<"win" | "mean">("win");
  const [other, setOther] = useState(false);
  const own = d?.group ?? (inst.is_gold ? "gold" : "crypto");
  const market = other ? (own === "gold" ? "crypto" : "gold") : own;
  const period = d?.check.markets[market];
  return (
    <div className="page">
      <header><div><h1>Indicators</h1><p className="small faint">{inst.name}</p></div><FramePicker inst={inst} value={timeframe} onChange={(t) => set({ timeframe: t })} /></header>
      <FramesPanel inst={inst} />
      <div className="cols main-side">
        <Panel title="What following each indicator did" help="indicators" flush>
          {!d || !period ? <div style={{ padding: 16 }}><Skeleton height={600} /></div> : <>
            <p className="lead">{verdictLine(period.table, market === "gold" ? "gold" : "Bitcoin and Ether")}</p>
            <div className="row wrap between" style={{ padding: "0 16px 12px" }}>
              <Segmented label="Market" value={market} options={[["gold", "Gold"], ["crypto", "Bitcoin and Ether"]] as const} onChange={(m) => setOther(m !== own)} />
              <Segmented label="Number" value={metric} options={[["win", "Trades won"], ["mean", "Average result, R"]] as const} onChange={setMetric} />
            </div>
            <Heat d={d} metric={metric} market={market} />
            <div className="legend" style={{ padding: "12px 16px 0" }}><span><i style={{ background: shade(FULL) }} />Made money</span><span><i style={{ background: shade(-FULL) }} />Lost money. Deeper colour: more per trade</span><span><Check size={11} /> Clearly ahead</span><span>? Could be luck</span></div>
            <p className="small muted board-note">Every indicator is judged the same way: follow each signal, with a stop two usual candles away and a target at the same distance. Without costs, a coin flip wins half of these. Prices from {atUtcDay(period.from_ts)} to {atUtcDay(period.to_ts)}, {market === "gold" ? "at a gold broker's costs" : "at the exchange's costs"}. Short candles do worst because costs eat a small stop. With 180 combinations, a few will look good by luck alone.</p>
          </>}
        </Panel>
        <IndicatorCard d={d} inst={inst} onChart={() => { set({ indicatorOn: true }); go("chart"); }} />
      </div>
    </div>
  );
}
