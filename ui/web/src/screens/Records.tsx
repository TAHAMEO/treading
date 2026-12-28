import { Download, Undo2 } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { Chip, Empty, Field, Panel, Result, Segmented, Skeleton, Stat } from "../design/components";
import { useCommand, useRecords } from "../lib/api";
import { atShort, money, quantity } from "../lib/format";
import type { Records } from "../lib/types";

const NAMES: Record<string, string> = { INVESTING: "Investments", REAL_RECORD: "Real account diary", PAPER: "Paper account", PRACTICE: "Practice account" };
const KINDS: Record<string, string> = { DEPOSIT: "Money in", WITHDRAWAL: "Money out", TRADE_PNL: "Trade result", FEE: "Fee", BUY: "Bought", SELL: "Sold", REVERSAL: "Reversed", COST: "Costs" };
const NUM = "[0-9]+(\\.[0-9]+)?";

function InvestForm() {
  const { send, busy } = useCommand();
  const blank = { kind: "BUY", asset: "GOLD", quantity: "", price: "", fee: "0", note: "" };
  const [f, setF] = useState(blank);
  const on = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: SubmitEvent) => { e.preventDefault(); if ((await send("ADD_INVESTMENT", { ...f, asset: f.asset.toUpperCase(), fee: f.fee || "0" }, "Saved.")).ok) setF({ ...blank, asset: f.asset }); };
  return <Panel title="Add a purchase or sale" help="investing"><form className="stack-2" onSubmit={(e) => void submit(e)}><div className="fields"><Field label="What happened"><select value={f.kind} onChange={on("kind")}><option value="BUY">I bought</option><option value="SELL">I sold</option></select></Field><Field label="Asset"><input required pattern="[A-Za-z0-9]{2,10}" value={f.asset} onChange={on("asset")} /></Field><Field label="Quantity"><input required pattern={NUM} inputMode="decimal" value={f.quantity} onChange={on("quantity")} /></Field><Field label="Price each, USD"><input required pattern={NUM} inputMode="decimal" value={f.price} onChange={on("price")} /></Field><Field label="Fee, USD"><input pattern={NUM} inputMode="decimal" value={f.fee} onChange={on("fee")} /></Field></div><Field label="Note"><input maxLength={500} value={f.note} onChange={on("note")} /></Field><button className="btn" disabled={busy}>Save</button></form></Panel>;
}

function DiaryForm() {
  const { send, busy } = useCommand();
  const [f, setF] = useState({ kind: "DEPOSIT", amount: "", note: "" });
  const on = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: SubmitEvent) => { e.preventDefault(); if ((await send("ADD_ENTRY", { ledger: "REAL_RECORD", ...f }, "Saved.")).ok) setF({ ...f, amount: "", note: "" }); };
  const result = f.kind === "TRADE_PNL";
  return <Panel title="Add to the diary" help="real"><form className="stack-2" onSubmit={(e) => void submit(e)}><div className="fields"><Field label="What happened"><select value={f.kind} onChange={on("kind")}><option value="DEPOSIT">Money in</option><option value="WITHDRAWAL">Money out</option><option value="TRADE_PNL">Trade result</option><option value="FEE">Fee</option></select></Field><Field label="Amount, USD"><input required pattern={result ? `-?${NUM}` : NUM} value={f.amount} onChange={on("amount")} /></Field></div>{result && <p className="tiny faint">For a loss, start with a minus sign.</p>}<Field label="Note"><input maxLength={500} value={f.note} onChange={on("note")} /></Field><button className="btn" disabled={busy}>Save</button></form></Panel>;
}

function Ledger({ d, name }: { d: Records; name: string }) {
  const { send, busy } = useCommand();
  const l = d.ledgers[name];
  if (!l) return null;
  const title = NAMES[name] ?? name;
  const canReverse = name === "INVESTING" || name === "REAL_RECORD";
  return (
    <Panel title={title} help="ledger" flush actions={<>{l.intact ? <Chip tone="ok">Unchanged since written</Chip> : <Chip tone="bad">Changed outside the app</Chip>}<a className="btn sm" style={{ color: "inherit", textDecoration: "none" }} href="/api/export/records.csv" download><Download size={14} />Spreadsheet</a></>}>
      {l.entries.length === 0 ? <Empty>Nothing written here yet.</Empty> : <div className="table-wrap" style={{ maxHeight: 520, overflow: "auto" }} tabIndex={0} role="region" aria-label={`${title} entries`}><table>
        <thead><tr><th>No.</th><th>When</th><th>What</th><th>Note</th><th className="right">Amount, USD</th><th /></tr></thead>
        <tbody>{l.entries.map((e) => <tr key={e.id} className={e.reversed ? "faint" : ""}><td className="num faint">{e.seq}</td><td className="num">{atShort(e.ts)}</td><td>{KINDS[e.kind] ?? e.kind}{e.meta.asset ? ` ${quantity(e.meta.quantity)} ${e.meta.asset}` : ""}{e.reversed && ", reversed"}</td><td style={{ maxWidth: 260 }}>{e.note}</td><td className="right"><Result value={e.amount} /></td><td className="right">{canReverse && !e.reversed && e.kind !== "REVERSAL" && <button className="btn sm" disabled={busy} title="Adds an opposite entry. Both stay in the list." onClick={() => void send("REVERSE_ENTRY", { entry_id: e.id, note: "Entered by mistake" }, "Reversed.")}><Undo2 size={14} />Reverse</button>}</td></tr>)}</tbody>
      </table></div>}
    </Panel>
  );
}

export function RecordsScreen() {
  const { data: d } = useRecords();
  const [tab, setTab] = useState<"INVESTING" | "REAL_RECORD" | "PAPER" | "PRACTICE">("INVESTING");
  return (
    <div className="page">
      <header><h1>Records</h1><Segmented label="Record book" value={tab} onChange={setTab} options={[["INVESTING", "Investments"], ["REAL_RECORD", "Real account"], ["PAPER", "Paper"], ["PRACTICE", "Practice"]] as const} /></header>
      {!d ? <Skeleton height={300} /> : <div className={tab === "INVESTING" || tab === "REAL_RECORD" ? "cols main-side" : "cols"}>
        <div className="stack">
          {tab === "INVESTING" && <Panel title="What you hold" help="investing" flush>{d.holdings.length ? <div className="table-wrap"><table><thead><tr><th>Asset</th><th className="right">Quantity</th><th className="right">Average price</th><th className="right">Paid</th><th className="right">Worth now</th><th className="right">Gain</th></tr></thead><tbody>{d.holdings.map((h) => <tr key={h.asset}><td>{h.asset}</td><td className="right num">{quantity(h.quantity)}</td><td className="right num">{money(h.average_price)}</td><td className="right num">{money(h.cost)}</td><td className="right num">{money(h.value)}</td><td className="right"><Result value={h.gain} /></td></tr>)}</tbody></table><p className="tiny faint" style={{ padding: "8px 16px 12px" }}>A dash means the app has no price source for that asset.</p></div> : <Empty>No holdings yet.</Empty>}</Panel>}
          {tab !== "INVESTING" && <Panel title="Balance"><dl className="stats"><Stat label="USD"><span className="num">{money(d.ledgers[tab]?.balance)}</span></Stat><Stat label="Entries"><span className="num">{d.ledgers[tab]?.count}</span></Stat></dl></Panel>}
          <Ledger d={d} name={tab} />
        </div>
        {tab === "INVESTING" && <InvestForm />}{tab === "REAL_RECORD" && <DiaryForm />}
      </div>}
    </div>
  );
}
