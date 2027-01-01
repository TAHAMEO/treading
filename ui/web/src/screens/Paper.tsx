import { useQueryClient } from "@tanstack/react-query";
import { Download, Image as ImageIcon } from "lucide-react";
import { type SubmitEvent, useMemo, useState } from "react";
import { LineChart } from "../charts/line";
import { Chip, Empty, Field, Panel, Result, Segmented, Skeleton, Stat } from "../design/components";
import { post, useCommand, usePaper } from "../lib/api";
import { atShort, money, price, quantity, r, share } from "../lib/format";
import { useUi } from "../lib/store";
import type { ClosedTrade, OpenTrade } from "../lib/types";
import { WinLoss } from "./Plan";
import { IDEA_NAMES } from "./Risk";
import { SideWord } from "./Setups";

const EXIT: Record<string, string> = { STOP: "Stop", TARGET: "Target", TIME: "Time limit", MANUAL: "You closed it" };

function Deposit({ ledger, first }: { ledger: string; first: boolean }) {
  const { send, busy } = useCommand();
  const [v, setV] = useState("10000");
  const add = (e: SubmitEvent) => { e.preventDefault(); void send("ADD_ENTRY", { ledger, kind: "DEPOSIT", amount: v, note: first ? "Starting money" : "Added money" }, "Money added."); };
  return <form className="row" style={{ alignItems: "end" }} onSubmit={add}><Field label={first ? "Starting money, USD" : "Add money, USD"}><input required inputMode="decimal" pattern="[0-9]+(\.[0-9]+)?" value={v} onChange={(e) => setV(e.target.value)} /></Field><button className={`btn ${first ? "solid" : ""}`} disabled={busy}>Add</button></form>;
}

function Journal({ t }: { t: ClosedTrade }) {
  const { send, busy } = useCommand();
  const [note, setNote] = useState(t.note);
  const [tags, setTags] = useState(t.tags);
  const toast = useUi((x) => x.toast);
  const client = useQueryClient();
  const picture = async (file: File | undefined) => {
    if (!file) return;
    const a = await post(`picture/${String(t.id)}`, file);
    toast(a.ok ? "ok" : "bad", a.ok ? "Picture saved." : (a.error ?? "That did not work."));
    await client.invalidateQueries();
  };
  const risk = Number(t.risk), net = Number(t.net);
  const plan = t.target && risk > 0 ? (Math.abs(Number(t.target) - Number(t.entry)) * Number(t.units)) / risk : null;
  return <div className="cols two"><div className="stack-2"><h3>Planned and real</h3>
    <div className="table-wrap"><table className="slim"><tbody><tr><td>Planned loss at the stop</td><td className="right num">{money(-risk)}</td></tr><tr><td>Real result</td><td className="right"><Result value={net} /></td></tr>{plan !== null && plan > 0 && <tr><td>Planned win at the target</td><td className="right num">{r(plan)}</td></tr>}<tr><td>Real result for 1 at risk</td><td className="right"><Result value={t.r} text={r(t.r)} /></td></tr></tbody></table></div>
    {t.r < -1.15 && <p className="small"><Chip tone="warn">Worse than planned</Chip> It lost more than the stop allowed for, because price jumped or costs were higher.</p>}
    <div className="stack-2"><h3>Picture</h3>{t.picture ? <><a href={`/api/picture/${String(t.id)}`} target="_blank" rel="noopener noreferrer"><img className="shot" src={`/api/picture/${String(t.id)}`} alt="What you saved for this trade" /></a><button className="btn sm" style={{ justifySelf: "start" }} disabled={busy} onClick={() => void send("REMOVE_PICTURE", { trade_id: t.id }, "Picture removed.")}>Remove the picture</button></> : <label className="btn sm" style={{ justifySelf: "start" }}>Add a picture<input type="file" className="sr" accept="image/png,image/jpeg" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; void picture(f); }} /></label>}<p className="tiny faint">PNG or JPEG, up to 4 MB. It stays on this computer.</p></div></div>
    <div className="stack-2"><form className="stack-2" onSubmit={(e) => { e.preventDefault(); void send("NOTE_TRADE", { trade_id: t.id, note }, "Note saved."); }}><p className="small muted">{t.reason}</p><Field label="Your note"><textarea maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What did you see? What would you do differently?" /></Field><button className="btn sm" style={{ justifySelf: "start" }} disabled={busy || note === t.note}>Save note</button></form>
      <form className="stack-2" onSubmit={(e) => { e.preventDefault(); void send("TAG_TRADE", { trade_id: t.id, tags: tags.split(",").map((x) => x.trim()).filter(Boolean) }, "Labels saved."); }}><Field label="Labels" hint="For example: followed plan, too early, news. Split them with commas."><input maxLength={200} value={tags} onChange={(e) => setTags(e.target.value)} /></Field><div className="row wrap">{["followed plan", "too early", "too late", "moved stop", "bored"].map((x) => <button key={x} type="button" className="btn sm pill" onClick={() => setTags([...new Set([...tags.split(",").map((y) => y.trim()).filter(Boolean), x])].join(", "))}>{x}</button>)}</div><button className="btn sm" style={{ justifySelf: "start" }} disabled={busy || tags === t.tags}>Save labels</button></form></div></div>;
}

function Open({ trades }: { trades: OpenTrade[] }) {
  const { send, busy } = useCommand();
  if (!trades.length) return <Empty>No open trades.</Empty>;
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>Trade</th><th className="right">Size</th><th className="right">Entry</th><th className="right">Now</th><th className="right">Stop</th><th className="right">Target</th><th className="right">Result, USD</th><th /></tr></thead>
      <tbody>{trades.map((t) => <tr key={t.id}><td><SideWord side={t.side} /> {t.name}<div className="tiny faint">{IDEA_NAMES[t.strategy] ?? t.strategy}{t.score !== null && `, score ${share(t.score)}`}</div><div className="tiny faint">{atShort(t.opened_ts)}</div></td><td className="right num">{quantity(t.volume)}</td><td className="right num">{price(t.entry, t.decimals)}</td><td className="right num">{price(t.price, t.decimals)}</td><td className="right num">{price(t.stop, t.decimals)}</td><td className="right num">{t.half_ts ? <span className="small"><Chip tone="ok">Half closed</Chip></span> : t.half !== null ? <><span className="small faint">Half at</span> {price(t.half, t.decimals)}</> : t.target === null ? <span className="small faint">Stop follows</span> : price(t.target, t.decimals)}</td><td className="right"><Result value={t.floating} /></td><td className="right"><button className="btn sm" disabled={busy} onClick={() => void send("CLOSE_TRADE", { trade_id: t.id })}>Close now</button></td></tr>)}</tbody>
    </table></div>
  );
}

function Closed({ trades }: { trades: ClosedTrade[] }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!trades.length) return <Empty>No finished trades yet.</Empty>;
  const t = trades.find((x) => x.id === open);
  return (
    <>
      <div className="table-wrap" style={{ maxHeight: 420, overflow: "auto" }} tabIndex={0} role="region" aria-label="Finished trades"><table>
        <thead><tr><th>Trade</th><th>Closed</th><th>Why</th><th className="right">Entry</th><th className="right">Exit</th><th className="right">Costs</th><th className="right">Result, USD</th><th className="right">Result</th><th /></tr></thead>
        <tbody>{trades.map((x) => <tr key={x.id} aria-selected={x.id === open}><td><SideWord side={x.side} /> {x.name}<div className="tiny faint">{IDEA_NAMES[x.strategy] ?? x.strategy}, {x.timeframe}</div></td><td className="num faint">{atShort(x.closed_ts)}</td><td>{EXIT[x.exit_reason] ?? x.exit_reason}{x.half_ts > 0 && <div className="tiny faint">Half closed early</div>}{x.tags && <div className="tiny faint">{x.tags.replaceAll(",", ", ")}</div>}</td><td className="right num">{price(x.entry, x.decimals)}</td><td className="right num">{price(x.exit, x.decimals)}</td><td className="right num">{money(x.costs)}</td><td className="right"><Result value={x.net} /></td><td className="right"><Result value={x.r} text={r(x.r)} /></td><td className="right"><button className="btn sm" aria-expanded={x.id === open} onClick={() => setOpen(x.id === open ? null : x.id)}>{x.note ? "Note" : "Add note"}{x.picture && <ImageIcon size={12} aria-label="has a picture" />}</button></td></tr>)}</tbody>
      </table></div>
      {t && <div style={{ padding: 16, borderTop: "1px solid var(--line)" }}><Journal key={t.id} t={t} /></div>}
    </>
  );
}

/** Which ideas earned and which lost, in this account only. */
function ByIdea({ trades }: { trades: ClosedTrade[] }) {
  const ids = [...new Set(trades.map((t) => t.strategy))];
  return (
    <div className="table-wrap"><table><thead><tr><th>Idea</th><th className="right">Trades</th><th className="right">Won</th><th className="right">Average</th><th className="right">Result, USD</th></tr></thead>
      <tbody>{ids.map((id) => { const own = trades.filter((t) => t.strategy === id); const sum = own.reduce((a, t) => a + Number(t.net), 0); return <tr key={id}><td>{IDEA_NAMES[id] ?? id}</td><td className="right num">{own.length}</td><td className="right num">{share(own.filter((t) => Number(t.net) > 0).length / own.length)}</td><td className="right"><Result value={own.reduce((a, t) => a + t.r, 0) / own.length} text={r(own.reduce((a, t) => a + t.r, 0) / own.length)} /></td><td className="right"><Result value={sum} /></td></tr>; })}</tbody></table></div>
  );
}

export function PaperScreen() {
  const { account, set } = useUi();
  const { data: all } = usePaper(account);
  const d = all?.ledger === account ? all : undefined;
  const curve = useMemo(() => [{ name: "Balance", tone: "main" as const, step: true, points: (d?.curve ?? []).map(([t, v]): [number, number] => [t, Number(v)]) }], [d?.curve]);
  const s = d?.stats;
  const fresh = d && d.curve.length === 0;
  return (
    <div className="page">
      <header><h1>Paper trading</h1><Segmented label="Account" value={account} options={[["PAPER", "Live prices"], ["PRACTICE", "Practice prices"]] as const} onChange={(a) => set({ account: a })} /></header>
      {!d || !s ? <Skeleton height={300} /> : fresh ? <Panel title={account === "PAPER" ? "Paper account" : "Practice account"} help="paper"><Empty action={<Deposit ledger={account} first />}>{account === "PAPER" ? "Trades here use live prices and pretend money." : "Trades here use made-up prices, so you can learn the app at any hour."}</Empty></Panel> : <>
        <Panel title={account === "PAPER" ? "Paper account" : "Practice account"} help="paper" actions={account === "PRACTICE" ? <Chip tone="lab">Made-up prices</Chip> : undefined}>
          <dl className="stats"><Stat label="Worth now, USD"><span className="num">{money(d.account.equity)}</span></Stat><Stat label="Balance"><span className="num">{money(d.account.balance)}</span></Stat><Stat label="Open result"><Result value={d.account.floating} /></Stat><Stat label="At risk now"><span className="num">{money(d.account.open_risk)}</span></Stat>
            <Stat label="Finished trades"><span className="num">{s.closed}</span></Stat><Stat label="Total result"><Result value={s.net} /></Stat><Stat label="Winners"><span className="num">{share(s.win_rate)}</span></Stat><Stat label="Average result"><Result value={s.average_r} text={r(s.average_r)} /></Stat><Stat label="Costs paid"><span className="num">{money(s.costs)}</span></Stat></dl>
          {s.closed > 0 && <div style={{ marginTop: 16, maxWidth: 420 }}><WinLoss won={s.win_rate} trades={s.closed} /></div>}
          {s.closed > 0 && s.closed < 100 && <p className="small muted" style={{ marginTop: 14 }}>{s.closed} trades is too few to judge an idea. Luck decides most of the result until there are 100 or more.</p>}
        </Panel>
        <Panel title="Open trades" flush><Open trades={d.open} /></Panel>
        <Panel title="Finished trades" flush actions={<a className="btn sm" style={{ color: "inherit", textDecoration: "none" }} href="/api/export/trades.csv" download><Download size={14} />Spreadsheet</a>}><Closed trades={d.closed} /></Panel>
        <div className="cols main-side"><Panel title="Balance over time" help="curve" flush>{curve[0]!.points.length > 1 ? <LineChart series={curve} height={220} format={money} label="Balance over time" /> : <Empty>The line starts after your first finished trade.</Empty>}</Panel><div className="stack">{d.closed.length > 0 && <Panel title="By idea" flush><ByIdea trades={d.closed} /></Panel>}<Panel title="Money"><Deposit ledger={account} first={false} /></Panel></div></div>
      </>}
    </div>
  );
}
