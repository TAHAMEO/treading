import { ArrowDown, ArrowUp, Check, Minus, X } from "lucide-react";
import { Chip, Empty, Note, Panel, Skeleton } from "../design/components";
import { usePrediction } from "../lib/api";
import { atShort, price, share } from "../lib/format";
import type { Horizon, Overview, PastGuess } from "../lib/types";
import { ModelsPanel } from "./Models";
import { Tone } from "./News";
import { useInstrument } from "./shared";
import { ThreeWay } from "./ThreeWay";

const NAMES: Record<number, string> = { 1: "Next hour", 4: "Next 4 hours", 24: "Next 24 hours" };

/** Where price should end: 8 of 10 cases in the light part, 5 of 10 in the dark part. */
function RangeBar({ h, now, decimals }: { h: Horizon; now: number; decimals: number }) {
  const pad = (h.high - h.low) * 0.12;
  const lo = Math.min(h.low, now) - pad, hi = Math.max(h.high, now) + pad;
  const at = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`;
  return (
    <div className="guess" role="img" aria-label={`Should end between ${price(h.low, decimals)} and ${price(h.high, decimals)} in 8 of 10 cases. Price is ${price(now, decimals)}.`}>
      <i style={{ left: at(h.low), right: `${100 - parseFloat(at(h.high))}%` }} /><b style={{ left: at(h.half_low), right: `${100 - parseFloat(at(h.half_high))}%` }} /><u style={{ left: at(now) }} />
    </div>
  );
}

function Lean({ h }: { h: Horizon }) {
  if (h.up === null) return <p className="row"><Minus size={16} className="faint" aria-hidden="true" /><span>{h.hours === 24 ? "No direction. Over a day it could not be told from a coin flip, so the app shows none." : "No direction. On this market it is no better than a coin flip."}</span></p>;
  const up = h.up > 0.5;
  const sure = Math.max(h.up, 1 - h.up);
  const Icon = up ? ArrowUp : ArrowDown;
  return <p className="row nowrap"><Icon size={16} className={up ? "up" : "down"} aria-hidden="true" /><span><span>{sure < 0.52 ? "Almost a coin flip:" : sure < 0.56 ? "Leans a little" : "Leans"}</span> <strong className={up ? "up" : "down"}>{up ? "up" : "down"}</strong>, <strong className="num">{share(sure)}</strong> against <span className="num">{share(1 - sure)}</span></span></p>;
}

function Card({ h, now, decimals }: { h: Horizon; now: number; decimals: number }) {
  return (
    <Panel title={NAMES[h.hours]} help="prediction" actions={<span className="small faint">until {atShort(h.until)}</span>}>
      <div className="stack">
        <div><div className="row between"><strong className="num">{price(h.low, decimals)}</strong><span className="small muted">8 of 10 times inside</span><strong className="num">{price(h.high, decimals)}</strong></div>
          <RangeBar h={h} now={now} decimals={decimals} />
          <p className="small muted">Half of the time between <span className="num">{price(h.half_low, decimals)}</span> and <span className="num">{price(h.half_high, decimals)}</span>. The mark is the price when it was made.</p></div>
        <Lean h={h} />
        <div className="table-wrap"><table className="slim"><thead><tr><th>How often it was right</th><th className="right">Test years</th><th className="right">This chart</th></tr></thead><tbody>
          <tr><td>Price stayed inside (should be 80%)</td><td className="right num">{share(h.tested.inside_most)}</td><td className="right num">{share(h.live.inside_most)}</td></tr>
          <tr><td>Inside the dark part (should be 50%)</td><td className="right num">{share(h.tested.inside_half)}</td><td className="right num">{share(h.live.inside_half)}</td></tr>
          {h.up !== null && <><tr><td>Direction</td><td className="right num">{share(h.tested.right, 1)}</td><td className="right num">{share(h.live.right, 1)}</td></tr><tr><td>Direction, its surest tenth</td><td className="right num">{share(h.tested.sure_right, 1)}</td><td className="right faint">–</td></tr></>}
          <tr><td>Guesses counted</td><td className="right num">{h.tested.moments.toLocaleString("en-US")}</td><td className="right num">{h.live.moments.toLocaleString("en-US")}</td></tr></tbody></table></div>
      </div>
    </Panel>
  );
}

const HIGH = 120;
function Past({ rows, decimals, hours }: { rows: PastGuess[]; decimals: number; hours: number }) {
  const lo = Math.min(...rows.flatMap((x) => [x.low, x.end])), hi = Math.max(...rows.flatMap((x) => [x.high, x.end]));
  const y = (v: number) => ((hi - v) / (hi - lo || 1)) * HIGH;
  const inside = rows.filter((x) => x.inside).length;
  return (
    <div className="stack-2"><h3>{NAMES[hours]}: {inside} of the last {rows.length} stayed inside</h3>
      <div className="past" role="img" aria-label={`${inside} of the last ${rows.length} ended inside the range`} style={{ height: HIGH + 24 }}>
        {rows.map((x) => <div key={x.ts} title={`${atShort(x.ts)}: range ${price(x.low, decimals)} to ${price(x.high, decimals)}, ended at ${price(x.end, decimals)}`}><i style={{ top: 8 + y(x.high), height: Math.max(3, y(x.low) - y(x.high)) }} /><b className={x.inside ? "" : "out"} style={{ top: 8 + y(x.end) }} /></div>)}
      </div>
      {rows.some((x) => x.right !== null) && <p className="small muted row wrap" style={{ gap: 4 }}>Direction: {rows.map((x) => x.right ? <Check key={x.ts} size={14} color="var(--ok)" aria-label="right" /> : <X key={x.ts} size={14} color="var(--bad)" aria-label="wrong" />)}</p>}
    </div>
  );
}

export function PredictionScreen({ o }: { o: Overview }) {
  const inst = useInstrument(o);
  const { data: p } = usePrediction(inst.symbol);
  const f = p?.found;
  return (
    <div className="page">
      <header><h1>Prediction</h1>{f && <span className="small faint">{inst.name}, made at {atShort(f.made_ts)} from a price of <span className="num">{price(f.price, p.decimals)}</span></span>}</header>
      {!p ? <Skeleton height={320} /> : <>
        {p.note && (f ? <Note tone="warn">{p.note}</Note> : <Panel title={inst.name}><Empty>{p.note}</Empty></Panel>)}
        {p.big_news.length > 0 && <Note tone="warn">Big news is coming: {p.big_news.map((x) => `${x.name} (${atShort(x.ts)})`).join(", ")}. Price can then jump far outside these ranges, because the model does not know about news.</Note>}
        {f && <>
          <div className="cols three">{f.horizons.map((h) => <Card key={h.hours} h={h} now={f.price} decimals={p.decimals} />)}</div>
          <div className="cols main-side">
            <Panel title="The newest guesses and what happened" help="guesses"><div className="cols three">{f.horizons.map((h) => h.live.last.length > 0 && <Past key={h.hours} rows={h.live.last} decimals={p.decimals} hours={h.hours} />)}</div></Panel>
            <Panel title="How to use this"><div className="stack-2 small">
              <p><strong>Use the range.</strong> A stop that sits inside it is hit often, just by ordinary movement. A target far outside it is rarely reached in that time.</p>
              <p><strong>Do not trade the direction alone.</strong> It is right a little more than half of the time, but what it wins is smaller than the fees. <Chip tone="warn">Too small to trade</Chip></p>
              <p className="muted">Test years: {f.tested_on}.</p></div>
              <div style={{ marginTop: 16 }}><Tone s={p.headlines} name="What the titles of the last day say" /></div></Panel>
          </div></>}
      </>}
      <ThreeWay inst={inst} />
      {!inst.simulated && <ModelsPanel />}
    </div>
  );
}
