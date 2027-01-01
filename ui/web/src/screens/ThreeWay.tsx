import { ArrowDown, ArrowUp, Equal } from "lucide-react";
import { useState } from "react";
import { Chip, Empty, Panel, Segmented, Skeleton } from "../design/components";
import { useForecasts } from "../lib/api";
import { atShort, price, share } from "../lib/format";
import type { ForecastHorizon, ForecastNow, ForecastRecord, ForecastRow, Instrument } from "../lib/types";

const NAMES: Record<number, string> = { 1: "Next hour", 4: "Next 4 hours", 24: "Next 24 hours" };
const CAME: Record<string, string> = { UP: "Up", FLAT: "Flat", DOWN: "Down" };

/** Three shares that always add up to one. The widths are the shares. */
function Split({ f }: { f: Pick<ForecastNow, "up" | "flat" | "down"> }) {
  const parts = [["down", "Down", f.down, ArrowDown], ["flat", "Flat", f.flat, Equal], ["up", "Up", f.up, ArrowUp]] as const;
  return (
    <div><div className="split3" aria-hidden="true">{parts.map(([k, , v]) => <i key={k} className={k} style={{ flexGrow: v }} />)}</div>
      <div className="row between small">{parts.map(([k, name, v, Icon]) => <span key={k} className="row" style={{ gap: 4 }}><Icon size={13} className={k === "flat" ? "faint" : k} aria-hidden="true" />{name} <strong className="num">{share(v)}</strong></span>)}</div></div>
  );
}

function Newest({ h, decimals, least }: { h: ForecastHorizon; decimals: number; least: number }) {
  const f = h.newest, c = h.champion;
  const top = f ? Math.max(f.up, f.flat, f.down) : 0;
  return (
    <Panel title={NAMES[h.hours]} label={`${NAMES[h.hours] ?? ""}, three ways`} help="record">
      {!f ? <Empty>The next one is made at the full hour.</Empty> : <div className="stack">
        <Split f={f} />
        <p className="small">{top < 0.4 ? "Nearly equal. This says: nobody knows." : `"${CAME[f.up === top ? "UP" : f.flat === top ? "FLAT" : "DOWN"]!}" is a little more likely than the others.`}</p>
        <p className="small muted">Flat means less than <span className="num">{price(f.band * 100, 2)}%</span> either way, about what a trade costs. In 8 of 10 cases it should end between <span className="num">{price(f.low, decimals)}</span> and <span className="num">{price(f.high, decimals)}</span>. Made {atShort(f.made_ts)}, over at {atShort(f.until_ts)}.</p>
      </div>}
      <div className="table-wrap" style={{ marginTop: 12 }}><table className="slim"><thead><tr><th /><th className="right">Test years</th><th className="right">Live here</th></tr></thead><tbody>
        <tr><td>Right, of three answers</td><td className="right num">{share(h.tested.right)}</td><td className="right num">{c.enough ? share(c.right) : "–"}</td></tr>
        <tr><td>Always the usual answer</td><td className="right num">{share(h.tested.commonest)}</td><td className="right num">{c.enough ? share(c.usual_right) : "–"}</td></tr>
        <tr><td>Ended inside the 80% range</td><td className="right faint">–</td><td className="right num">{c.enough ? share(c.inside) : "–"}</td></tr>
        <tr><td>Finished, of them apart in time</td><td className="right num">{h.tested.moments.toLocaleString("en-US")}</td><td className="right num">{c.done}, {c.separate}</td></tr></tbody></table></div>
      {!c.enough && <p className="tiny faint" style={{ marginTop: 8 }}>Shares show up after {least} finished forecasts that do not overlap.</p>}
    </Panel>
  );
}

const WHY: Record<string, string> = { WAITING: "Still open", NO_PRICE: "No price at the end", DECLINED: "Not made" };
function Row({ x, decimals }: { x: ForecastRow; decimals: number }) {
  const said = x.up === null || x.flat === null || x.down === null ? null : Math.max(x.up, x.flat, x.down) === x.flat ? "FLAT" : x.up >= x.down ? "UP" : "DOWN";
  return <tr><td className="num small">{atShort(x.made_ts)}</td><td className="right num">{price(x.price, decimals)}</td><td className="right num small">{x.low === null ? "–" : `${price(x.low, decimals)} to ${price(x.high, decimals)}`}</td><td>{said ? CAME[said] : "–"}</td><td className="right num">{price(x.end, decimals)}</td><td>{x.came ? <span className="row" style={{ gap: 6 }}>{CAME[x.came]}<Chip tone={x.came === said ? "ok" : ""}>{x.came === said ? "Right" : "Wrong"}</Chip>{x.inside === false && <Chip tone="warn">Outside</Chip>}</span> : <span className="small muted" title={x.why}>{WHY[x.state] ?? x.state}</span>}</td></tr>;
}

function History({ d }: { d: ForecastRecord }) {
  const [hours, setHours] = useState<"1" | "4" | "24">("1");
  const h = d.horizons.find((x) => String(x.hours) === hours)!;
  return (
    <Panel title="Every forecast, written down before its time" help="record" flush actions={<Segmented label="How far ahead" value={hours} onChange={setHours} options={[["1", "1 hour"], ["4", "4 hours"], ["24", "24 hours"]] as const} />}>
      {h.latest.length === 0 ? <Empty>Nothing written down yet. The first one is made at the next full hour while the app runs.</Empty> : <div className="table-wrap scroll-tall" tabIndex={0} role="region" aria-label="Forecast history"><table className="slim pad"><thead><tr><th>Made</th><th className="right">Price then</th><th className="right">8 of 10 range</th><th>Said</th><th className="right">Ended at</th><th>Came</th></tr></thead><tbody>{h.latest.map((x) => <Row key={x.id} x={x} decimals={d.decimals} />)}</tbody></table></div>}
      <p className="small muted board-note">These rows cannot be changed or deleted, by nobody, this app included. Waiting {h.champion.WAITING}, without a price at the end {h.champion.NO_PRICE}, not made {h.champion.DECLINED}.</p>
    </Panel>
  );
}

/** Up, flat or down for each time ahead, with the record that says how much it is worth. */
export function ThreeWay({ inst }: { inst: Instrument }) {
  const { data: d } = useForecasts(inst.symbol);
  if (inst.simulated) return null;
  if (!d) return <Skeleton height={260} />;
  return <>{d.note && <p className="small muted" role="status">{d.note}</p>}<div className="cols three">{d.horizons.map((h) => <Newest key={h.hours} h={h} decimals={d.decimals} least={d.least} />)}</div><History d={d} /></>;
}
