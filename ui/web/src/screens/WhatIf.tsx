import { useQuery } from "@tanstack/react-query";
import { useDeferredValue, useState } from "react";
import { Field, Panel, Stat } from "../design/components";
import { get } from "../lib/api";
import { money, price, quantity } from "../lib/format";
import type { Instrument, WhatIf } from "../lib/types";

const PLAIN = /^\d+(\.\d+)?$/;
/** Another risk, entry or stop, worked out without changing anything. */
export function WhatIfPanel({ inst }: { inst: Instrument }) {
  const now = Number(inst.ask ?? 0);
  const [f, setF] = useState({ side: "long", entry: "", stop: "", risk: 0.5 });
  const start = (x: number) => (x > 0 ? x.toFixed(inst.decimals) : "");
  const entry = f.entry || start(now);
  const stop = f.stop || start(now * (f.side === "long" ? 0.99 : 1.01));
  // An empty box follows the live price, but the question is asked again only after a real move, not at every tick.
  const ask = useDeferredValue(`what-if?symbol=${inst.symbol}&side=${f.side}&entry=${f.entry || start(round(now))}&stop=${f.stop || start(round(now) * (f.side === "long" ? 0.99 : 1.01))}&risk_pct=${String(f.risk)}`);
  const good = PLAIN.test(entry) && PLAIN.test(stop) && Number(entry) > 0 && Number(stop) > 0;
  const { data: d, isError } = useQuery({ queryKey: ["what-if", ask], queryFn: () => get<WhatIf>(ask), enabled: good, placeholderData: (old) => old });
  return (
    <Panel title="What if I risk more or less?" help="whatif">
      <div className="stack">
        <div className="fields"><Field label="Direction"><select value={f.side} onChange={(e) => setF({ ...f, side: e.target.value, stop: "" })}><option value="long">Buy</option><option value="short">Sell</option></select></Field>
          <Field label="Entry"><input inputMode="decimal" placeholder={start(now)} value={f.entry} onChange={(e) => setF({ ...f, entry: e.target.value.trim() })} /></Field><Field label="Stop"><input inputMode="decimal" placeholder={stop} value={f.stop} onChange={(e) => setF({ ...f, stop: e.target.value.trim() })} /></Field></div>
        <label className="slide"><span className="row between"><span>Risk on this trade</span><strong className="num">{price(f.risk, 2)}%</strong></span><input type="range" min={0.05} max={2} step={0.05} value={f.risk} onChange={(e) => setF({ ...f, risk: Number(e.target.value) })} /></label>
        {!good ? <p className="small muted">{now > 0 ? "Write the prices as plain numbers." : "No live price, so write an entry and a stop."}</p> : isError ? <p className="small muted">Check the numbers.</p> : d && (!d.ok ? <p className="small muted" role="status">{d.reason}</p> : <>
          <dl className="stats"><Stat label="Size"><span className="num">{quantity(d.volume)}</span> <span className="small faint">{d.volume_name}</span></Stat><Stat label="Worth, USD"><span className="num">{money(d.notional)}</span></Stat></dl>
          <div className="table-wrap"><table className="slim"><thead><tr><th>What happens</th><th className="right">Loss, USD</th><th className="right">Of the account</th></tr></thead><tbody>{d.cases.map((c) => <tr key={c.name}><td>{c.name}</td><td className="right num">{money(c.loss)}</td><td className="right num">{c.pct === null ? "–" : `${price(c.pct, 2)}%`}</td></tr>)}</tbody></table></div>
          <p className="small muted">{Number(d.day_left_after) < 0 ? "This would not fit the daily limit any more, so the app would refuse it." : <>After this loss, <span className="num">{money(d.day_left_after)}</span> USD of the daily limit would be left.</>} Your saved risk is {d.saved_pct}%.</p></>)}
      </div>
    </Panel>
  );
}

/** Four leading digits are enough to ask again. */
const round = (x: number) => (x > 0 ? Number(x.toPrecision(4)) : 0);
