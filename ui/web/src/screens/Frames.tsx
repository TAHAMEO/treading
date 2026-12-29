import { ArrowDown, ArrowUp, Minus } from "lucide-react";
import { Panel, Skeleton } from "../design/components";
import { useFrames } from "../lib/api";
import { atShort, price, share } from "../lib/format";
import { useUi } from "../lib/store";
import { TIME_NAMES, TIMES } from "../lib/times";
import type { Frame, Instrument, LastBreak, Timeframe } from "../lib/types";

const WAY = { "1": "up", "0": "no trend", "-1": "down" } as const;
export const wayOf = (f: Frame | undefined) => (f?.ready ? WAY[`${f.trend}`] : null);

function Arrow({ f, size = 12 }: { f: Frame | undefined; size?: number }) {
  const way = wayOf(f);
  if (way === "up") return <ArrowUp size={size} className="up" aria-hidden="true" />;
  if (way === "down") return <ArrowDown size={size} className="down" aria-hidden="true" />;
  return <Minus size={size} className="faint" aria-hidden="true" />;
}

/** Picks the candle length and shows at the same time which way each one points. */
export function FramePicker({ inst, value, onChange }: { inst: Instrument; value: Timeframe; onChange: (t: Timeframe) => void }) {
  const frames = useFrames(inst.symbol).data?.frames;
  return (
    <div className="seg frames" role="group" aria-label="Timeframe">
      {TIMES.map(([id, label, name]) => {
        const f = frames?.find((x) => x.timeframe === id);
        const way = wayOf(f);
        return <button key={id} aria-pressed={id === value} aria-label={`${name}${way ? `, ${way}` : ""}`} title={way ? `${name}: ${way === "no trend" ? "no clear trend" : `price is ${way === "up" ? "above" : "below"} its average`}` : name} onClick={() => onChange(id)}>{label}<Arrow f={f} /></button>;
      })}
    </div>
  );
}

/** Buy signals against sell signals, as one split bar with its numbers. */
export function Votes({ buys, sells }: { buys: number; sells: number }) {
  return <div className="votes" role="img" aria-label={`${buys} indicators last said buy, ${sells} said sell`}><span className="num">{buys}</span><div className="winloss" aria-hidden="true">{buys > 0 && <i style={{ flexGrow: buys }} />}{sells > 0 && <b style={{ flexGrow: sells }} />}</div><span className="num">{sells}</span></div>;
}

/** Where price is between the lowest and highest price of the last 55 candles. */
export function Channel({ f, decimals, words }: { f: Frame; decimals: number; words?: boolean }) {
  if (f.place === null || f.place === undefined) return <span className="faint">–</span>;
  return (
    <div>
      <div className="channel" role="img" aria-label={`Price is ${share(f.place)} of the way from the low at ${price(f.low, decimals)} to the high at ${price(f.high, decimals)}.`}><i style={{ left: `${Math.max(0, Math.min(1, f.place)) * 100}%` }} /></div>
      {words && <div className="row between tiny faint num"><span>{price(f.low, decimals)}</span><span>{price(f.high, decimals)}</span></div>}
    </div>
  );
}

export function BreakWord({ b }: { b: LastBreak }) {
  return <><span className={b.side === "long" ? "up" : "down"}>{b.side === "long" ? "Up" : "Down"}</span>, <span className="num">{share(b.score)}</span></>;
}

const restless = (v: number | null | undefined) => (v === null || v === undefined ? "–" : v < 1 / 3 ? "Calm" : v < 2 / 3 ? "Usual" : "Busy");

export function agreeText(a: { up: number; down: number; all: number }): string {
  if (!a.all) return "Waiting for candles.";
  if (a.up === a.all || a.down === a.all) return `All ${a.all} timeframes point ${a.up ? "up" : "down"}.`;
  if (Math.abs(a.up - a.down) <= 1) return `The timeframes disagree: ${a.up} point up, ${a.down} down.`;
  return `${Math.max(a.up, a.down)} of ${a.all} timeframes point ${a.up > a.down ? "up" : "down"}.`;
}

/** One market on every candle length at once. */
export function FramesPanel({ inst }: { inst: Instrument }) {
  const { data } = useFrames(inst.symbol);
  const { timeframe, set } = useUi();
  return (
    <Panel title="Every timeframe at once" help="frames" flush>
      {!data ? <div style={{ padding: 16 }}><Skeleton height={300} /></div> : <>
        <p className="lead">{agreeText(data.agreement)} <span className="muted">This describes the market now. It does not predict the next move.</span></p>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Timeframes"><table className="board frames-table">
          <thead><tr><th>Candles</th><th>Trend</th><th>Indicators: last said buy, sell</th><th>Place in its range</th><th>Market</th><th className="right" title="Costs of one trade against the money at risk, with our stop">Cost of a trade</th><th className="right">Newest breakout, score</th></tr></thead>
          <tbody>{data.frames.map((f) => (
            <tr key={f.timeframe} aria-selected={f.timeframe === timeframe}>
              <td><button className="link" aria-pressed={f.timeframe === timeframe} onClick={() => set({ timeframe: f.timeframe })}>{TIME_NAMES[f.timeframe]}</button></td>
              {!f.ready ? <td colSpan={6} className="faint">{f.text}</td> : <>
                <td><span className="row" style={{ gap: 6 }}><Arrow f={f} size={14} />{wayOf(f) === "up" ? "Up" : wayOf(f) === "down" ? "Down" : "None"}</span></td>
                <td><Votes buys={f.buys ?? 0} sells={f.sells ?? 0} /></td><td style={{ minWidth: 130 }}><Channel f={f} decimals={inst.decimals} /></td>
                <td>{restless(f.restless)}</td><td className="right num">{f.cost === null || f.cost === undefined ? "–" : share(f.cost, 1)}</td>
                <td className="right">{f.last_break ? <span title={atShort(f.last_break.ts)}><BreakWord b={f.last_break} /></span> : <span className="faint">–</span>}</td></>}
            </tr>))}</tbody>
        </table></div></>}
    </Panel>
  );
}
