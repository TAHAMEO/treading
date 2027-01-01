import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Info, Trash2, Upload } from "lucide-react";
import { type ChangeEvent, useRef, useState } from "react";
import { LineChart } from "../charts/line";
import { Empty, Panel, Result, Skeleton, Stat } from "../design/components";
import { post, useCommand, useOwnTrades } from "../lib/api";
import { atDay, atShort, money, price, share } from "../lib/format";
import { useUi } from "../lib/store";
import type { Habit, OwnTrades, Review } from "../lib/types";
import { WinLoss } from "./Plan";
import { SideWord } from "./Setups";

function Import({ first }: { first: boolean }) {
  const client = useQueryClient();
  const toast = useUi((s) => s.toast);
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const read = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    const a = await post("journal", file);
    setBusy(false);
    const left = Number(a["left_out"] ?? 0);
    toast(a.ok ? "ok" : "bad", a.ok ? `${String(a["added"])} new trades of ${String(a["found"])} in the file.${left ? ` ${left} rows had no closing time or result and were left out.` : ""}` : (a.error ?? "That did not work."));
    await client.invalidateQueries();
  };
  return <><input ref={input} type="file" hidden accept=".csv,.html,.htm,.txt" aria-label="File with trades" onChange={(e) => void read(e)} /><button className={`btn ${first ? "solid" : "sm"}`} disabled={busy} onClick={() => input.current?.click()}><Upload size={14} />{busy ? "Reading" : "Bring in a file"}</button></>;
}

const ICONS = { good: [CircleCheck, "var(--ok)", "Good"], bad: [CircleAlert, "var(--bad)", "Costs you money"], note: [Info, "var(--info)", "Worth knowing"] } as const;
function Lessons({ v }: { v: Review }) {
  if (!v.lessons.length) return <p className="small muted">Nothing stands out.</p>;
  return <ul className="habits">{v.lessons.map((x) => { const [Icon, color, word] = ICONS[x.kind]; return <li key={x.text}><Icon size={16} color={color} aria-label={word} /><p>{x.text}</p></li>; })}</ul>;
}

function Habits({ title, rows }: { title: string; rows: Habit[] }) {
  if (!rows.length) return null;
  return <div className="stack-2"><h3>{title}</h3><div className="table-wrap"><table className="slim"><thead><tr><th>What</th><th className="right">Trades</th><th className="right">Won</th><th className="right">Result</th></tr></thead><tbody>{rows.map((x) => <tr key={x.name}><td>{x.name}</td><td className="right num">{x.trades}</td><td className="right num">{share(x.win_rate)}</td><td className="right"><Result value={x.total} /></td></tr>)}</tbody></table></div></div>;
}

/** Small prices, like a currency pair, need more digits. */
const paid = (x: number | null) => price(x, x !== null && Math.abs(x) < 20 ? 5 : 2);
const minutes = (m: number | null) => (m === null ? "–" : m < 90 ? `${price(m, 0)} min` : m < 2880 ? `${price(m / 60, 1)} h` : `${price(m / 1440, 1)} days`);
function Report({ d, v }: { d: OwnTrades; v: Review }) {
  return (
    <>
      <div className="cols main-side">
        <Panel title="Your result" actions={<span className="small faint">{atDay(v.from)} to {atDay(v.to)}</span>}>
          <div className="stack"><dl className="stats"><Stat label="Together"><Result value={v.total} /></Stat><Stat label="Trades"><span className="num">{v.trades}</span></Stat><Stat label="Average win"><Result value={v.average_win} /></Stat><Stat label="Average loss"><Result value={v.average_loss} /></Stat><Stat label="Needed to break even"><span className="num">{share(v.needed_win_rate)}</span></Stat><Stat label="Losses in a row"><span className="num">{v.losing_run}</span></Stat><Stat label="Deepest fall"><span className="num">{money(-v.biggest_fall || 0)}</span></Stat><Stat label="Winners held"><span className="num">{minutes(v.win_minutes)}</span></Stat><Stat label="Losers held"><span className="num">{minutes(v.loss_minutes)}</span></Stat></dl>
            <div style={{ maxWidth: 420 }}><WinLoss won={v.win_rate} trades={v.trades} /></div><p className="small muted">With {v.trades} trades, your true win rate is probably between {share(v.win_rate_low)} and {share(v.win_rate_high)}. Results are in the money of your account, after the costs in the file.</p></div>
        </Panel>
        <Panel title="What your trades show"><Lessons v={v} /></Panel>
      </div>
      {v.curve.length > 1 && <Panel title="Result over time" flush><LineChart series={[{ name: "Result", tone: "main", step: true, points: v.curve }]} height={220} format={money} label="Your result over time" zero /></Panel>}
      <Panel title="Where you win and lose"><div className="cols two"><Habits title="By market" rows={v.symbols} /><Habits title="By weekday" rows={v.days} /><Habits title="By hour of opening, UTC" rows={v.hours} /><Habits title="Buying and selling" rows={v.sides.map((x) => ({ ...x, name: x.name === "long" ? "Buy" : "Sell" }))} /></div></Panel>
      <Panel title="Newest trades" flush><div className="table-wrap scroll-tall" tabIndex={0} role="region" aria-label="Newest trades"><table><thead><tr><th>Trade</th><th>Closed</th><th className="right">Entry</th><th className="right">Exit</th><th className="right">Result</th></tr></thead><tbody>{d.trades.map((t, i) => <tr key={i}><td>{t.side && <SideWord side={t.side} />} {t.symbol}</td><td className="num faint">{atShort(t.closed)}</td><td className="right num">{paid(t.entry)}</td><td className="right num">{paid(t.exit)}</td><td className="right"><Result value={t.net} /></td></tr>)}</tbody></table></div></Panel>
    </>
  );
}

export function TradesScreen() {
  const { data: d } = useOwnTrades();
  const { send, busy } = useCommand();
  const [sure, setSure] = useState(false);
  const go = useUi((s) => s.go);
  const forget = async () => { await send("FORGET_TRADES", {}, "Removed from this app. Your account is not touched."); setSure(false); };
  return (
    <div className="page">
      <header><h1>My trades</h1>{d?.review && <div className="row"><Import first={false} />{sure ? <><button className="btn sm danger" disabled={busy} onClick={() => void forget()}>Yes, remove all</button><button className="btn sm" onClick={() => setSure(false)}>Keep</button></> : <button className="btn sm" onClick={() => setSure(true)}><Trash2 size={14} />Remove</button>}</div>}</header>
      {!d ? <Skeleton height={300} /> : d.review ? <Report d={d} v={d.review} /> : (
        <Panel title="Learn from your own trades" help="owntrades"><Empty action={<Import first />}>
          <div className="stack-2"><p>Bring in your finished trades and the app shows your real win rate, which habits cost you money, and where you are good.</p>
            <p className="small">Exness: Personal Area, History, export CSV. MetaTrader 5: History, right click, Report, HTML. Binance Futures: Orders, Trade History, Export. Or connect MetaTrader 5 under <button className="link up" onClick={() => go("connections")}>Connections</button> and they come in by themselves.</p></div></Empty></Panel>)}
    </div>
  );
}
