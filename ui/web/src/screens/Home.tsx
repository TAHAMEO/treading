import { Bell, Calculator as CalcIcon, CalendarCheck, ChevronRight, Trash2 } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { Sparkline } from "../charts/line";
import { Chip, Empty, Field, LiveNumber, Panel, Result, Stat, StatusChip } from "../design/components";
import { useCommand } from "../lib/api";
import { atShort, money, percent, price, share } from "../lib/format";
import { useUi } from "../lib/store";
import type { Forecast, Instrument, Job, Overview } from "../lib/types";
import { useInstrument } from "./shared";

function Markets({ o }: { o: Overview }) {
  const { set, go } = useUi();
  const open = (i: Instrument) => { set({ symbol: i.symbol }); go("chart"); };
  return (
    <Panel title="Markets" help="markets" flush>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Market</th><th className="right">Price</th><th className="right">24 hours</th><th>Last 24 hours</th><th>Status</th><th><span className="sr">Open</span></th></tr></thead>
          <tbody>
            {o.instruments.map((i) => {
              const q = i.channels.find((c) => c.id === "quote")!;
              return (
                <tr key={i.symbol} className="click" onClick={() => open(i)}>
                  <td><strong style={{ fontWeight: 500 }}>{i.name}</strong><div className="tiny faint">{i.note}</div></td>
                  <td className="right"><LiveNumber value={i.bid ? Number(i.bid) : null} text={price(i.bid, i.decimals)} /></td>
                  <td className="right"><Result value={i.change_24h} text={percent(i.change_24h)} /></td>
                  <td><Sparkline values={i.closes} /></td>
                  <td><div className="row wrap"><StatusChip status={q.status} text={q.text} />{i.simulated && <Chip tone="lab">Made up</Chip>}{!i.market_open && <Chip>Closed</Chip>}</div>{q.status !== "VERIFIED" && <div className="tiny faint" style={{ maxWidth: 260, whiteSpace: "normal", marginTop: 4 }}>{q.text}</div>}</td>
                  <td><button className="icon-btn" aria-label={`Open the ${i.name} chart`} onClick={(e) => { e.stopPropagation(); open(i); }}><ChevronRight size={16} /></button></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

/** How much of the expected range today has already used. */
function Travelled({ f }: { f: Forecast }) {
  const end = Math.max(f.wide_pct, f.so_far_pct) * 1.08;
  const at = (v: number) => `${(v / end) * 100}%`;
  const used = f.so_far_pct / f.typical_pct;
  return (
    <div>
      <div className="travel" role="img" aria-label={`So far today price has travelled ${price(f.so_far_pct, 2)}%. A typical finish is ${price(f.typical_pct, 2)}%, a wide one ${price(f.wide_pct, 2)}%.`}>
        <i style={{ width: at(f.so_far_pct) }} /><u style={{ left: at(f.typical_pct) }} /><u className="wide" style={{ left: at(f.wide_pct) }} />
      </div>
      <p className="small">So far today: <span className="num">{price(f.so_far_pct, 2)}%</span>, {used >= 0.995 ? "already a typical full day" : `${share(used)} of a typical full day`}.</p>
    </div>
  );
}

function Range({ i, job }: { i: Instrument; job: Job }) {
  const f = i.forecast;
  const today = i.closes;
  const now = Number(i.bid ?? today.at(-1) ?? 0);
  const { send, busy } = useCommand();
  const real = i.symbol.endsWith("-PERP");
  return (
    <Panel title="How far price may travel" help="range">
      {!f ? <Empty action={real ? <button className="btn" disabled={busy || job.running} onClick={() => void send("DOWNLOAD_HISTORY", { symbol: i.symbol })}>{job.running ? job.text : "Download history"}</button> : undefined}>{real ? `The app works this out from ${i.name} history. Downloading it takes about half a minute and is free.` : "This needs real price history, which is available for the OKX markets."}</Empty> : (
        <div className="stack">
          <dl className="stats">
            <Stat label="Typical day"><span className="num">{price(f.typical_pct, 2)}%</span></Stat>
            <Stat label="Wide day"><span className="num">{price(f.wide_pct, 2)}%</span></Stat>
            <Stat label="In price, typical"><span className="num">{price((now * f.typical_pct) / 100, i.decimals)}</span></Stat>
          </dl>
          {f.bars_seen > 0 && <Travelled f={f} />}
          <p className="small muted">For the day that ends at {atShort(f.for_day + 86_400_000)}, from its high to its low. No direction is implied. {f.bars_seen > 0 ? "Updated every 15 minutes. At this hour on" : "On"} {f.scored_days} past days, the range stayed inside "wide" on {share(f.inside_wide)} of them, and the forecast's error was {f.better_than_naive ? `${share(1 - f.error / f.naive_error)} smaller than` : "no better than"} simply expecting a day like the last ones.</p>
        </div>
      )}
    </Panel>
  );
}

export function NewsPanel({ o }: { o: Overview }) {
  const { send, busy } = useCommand();
  const [name, setName] = useState("");
  const [at, setAt] = useState("");
  const add = async (e: SubmitEvent) => {
    e.preventDefault();
    if ((await send("ADD_EVENT", { name, ts: new Date(at).getTime() }, "Event added.")).ok) { setName(""); setAt(""); }
  };
  return (
    <Panel title="News" help="news" actions={o.news_checked ? <Chip tone="ok">Checked today</Chip> : <Chip tone="warn">Not checked today</Chip>}>
      <div className="stack">
        {!o.news_checked && (
          <div className="stack-2"><p className="small muted">Look at any economic calendar, add the big events below, then confirm. New paper trades on live markets wait for this.</p>
            <button className="btn solid" disabled={busy} onClick={() => void send("CONFIRM_NEWS", {}, "Confirmed for today.")}><CalendarCheck size={16} />I checked today's calendar</button></div>
        )}
        {o.events.length > 0 && <ul className="stack-2 small">{o.events.map((e) => <li key={e.id} className="row"><span className="num faint">{atShort(e.ts)}</span><span className="grow">{e.name}</span><button className="icon-btn" aria-label={`Remove ${e.name}`} onClick={() => void send("DELETE_EVENT", { id: e.id })}><Trash2 size={14} /></button></li>)}</ul>}
        <details><summary>Add an event</summary>
          <form className="stack-2" onSubmit={(e) => void add(e)}><Field label="Name"><input required maxLength={100} placeholder="US jobs report" value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="Your local time"><input required type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} /></Field><button className="btn" disabled={busy}>Add event</button></form>
        </details>
      </div>
    </Panel>
  );
}

function Alerts({ o, inst }: { o: Overview; inst: Instrument }) {
  const { send, busy } = useCommand();
  const [level, setLevel] = useState("");
  const add = async (e: SubmitEvent) => { e.preventDefault(); if ((await send("ADD_ALERT", { symbol: inst.symbol, price: level }, "Alert set.")).ok) setLevel(""); };
  const of = (s: string) => o.instruments.find((i) => i.symbol === s);
  return (
    <Panel title="Price alerts" help="alerts">
      <form className="row" style={{ alignItems: "end" }} onSubmit={(e) => void add(e)}>
        <div className="grow"><Field label={`Tell me when ${inst.name} reaches`}><input required inputMode="decimal" pattern="[0-9]+(\.[0-9]+)?" placeholder={price(inst.bid, inst.decimals).replaceAll(",", "")} value={level} onChange={(e) => setLevel(e.target.value)} /></Field></div>
        <button className="btn" disabled={busy}><Bell size={14} />Set</button>
      </form>
      {o.alerts.length > 0 && <ul className="small stack-2" style={{ marginTop: 12 }}>{o.alerts.map((a) => <li key={a.id} className="row"><span className="grow">{of(a.symbol)?.name} <span className="num">{price(a.price, of(a.symbol)?.decimals ?? 2)}</span></span>{a.fired_ts ? <Chip tone="info">Reached {atShort(a.fired_ts)}</Chip> : <Chip>Waiting</Chip>}<button className="icon-btn" aria-label="Remove alert" onClick={() => void send("DELETE_ALERT", { id: a.id })}><Trash2 size={14} /></button></li>)}</ul>}
    </Panel>
  );
}

interface CalcResult { volume: string; loss_at_stop: string; side: string; reason: string | null }
const failed = (reason: string): CalcResult => ({ volume: "", loss_at_stop: "", side: "", reason });
function Calculator({ inst, equity }: { inst: Instrument; equity: string }) {
  const [f, setF] = useState({ equity: "", risk_pct: "0.5", entry: "", stop: "" });
  const [r, setR] = useState<CalcResult | null>(null);
  const change = (k: keyof typeof f) => (e: { target: { value: string } }) => { setF({ ...f, [k]: e.target.value }); setR(null); };
  const run = async (e: SubmitEvent) => {
    e.preventDefault();
    const q = new URLSearchParams({ symbol: inst.symbol, ...f });
    try {
      const a = await fetch(`/api/calculator?${q}`);
      setR(a.ok ? ((await a.json()) as CalcResult) : failed("Check the numbers. Risk can be at most 2%."));
    } catch { setR(failed("MarketMind is not answering.")); }
  };
  const input = (k: keyof typeof f, label: string, ph: string) => <Field label={label}><input required inputMode="decimal" pattern="[0-9]+(\.[0-9]+)?" placeholder={ph} value={f[k]} onChange={change(k)} /></Field>;
  return (
    <Panel title="Position size" help="calculator">
      <form className="stack-2" onSubmit={(e) => void run(e)}>
        <div className="fields">{input("equity", "Account, USD", Number(equity) > 0 ? Number(equity).toFixed(0) : "10000")}{input("risk_pct", "Risk, %", "0.5")}{input("entry", "Entry price", price(inst.ask, inst.decimals).replaceAll(",", ""))}{input("stop", "Stop price", "")}</div>
        <button className="btn"><CalcIcon size={14} />Work out the size</button>
      </form>
      {r && <p className="small" style={{ marginTop: 12 }} role="status">{r.reason ? <span className="muted">{r.reason}</span> : <><strong className="num">{r.volume}</strong> {inst.volume_name} {r.side === "long" ? "to buy" : "to sell"}. Hitting the stop would cost about <strong className="num">{money(r.loss_at_stop)}</strong> USD, costs included.</>}</p>}
    </Panel>
  );
}

export function HomeScreen({ o }: { o: Overview }) {
  const { go, set, account } = useUi();
  const inst = useInstrument(o);
  const a = o.accounts[account];
  const empty = Number(a.balance) === 0 && Number(a.equity) === 0;
  return (
    <div className="page">
      <header><h1>Home</h1></header>
      <div className="cols main-side">
        <div className="stack"><Markets o={o} /><div className="cols two"><Range i={inst} job={o.job} /><Calculator inst={inst} equity={a.equity} /></div></div>
        <div className="stack">
          <Panel title={account === "PAPER" ? "Paper account" : "Practice account"} help="paper" actions={<button className="btn sm" onClick={() => go("paper")}>Open</button>}>
            {empty ? <Empty action={<button className="btn solid" onClick={() => go("paper")}>Add starting money</button>}>This account is empty. Give it some pretend money to begin.</Empty> : <>
              <div className="hero num">{money(a.equity)}</div><p className="small muted">USD now, open trades included. Open result <Result value={a.floating} />. At risk {money(a.open_risk)}.</p></>}
          </Panel>
          <Panel title="Setups right now" help="setups" actions={<button className="btn sm" onClick={() => go("setups")}>Open</button>}>
            <p className="muted">{o.setups === 0 ? "None. Most of the time there is nothing to do, and that is normal." : `${o.setups} waiting. Each lasts until its next candle closes.`}</p>
          </Panel>
          <NewsPanel o={o} />
          <Alerts o={o} inst={inst} />
          {!o.instruments.find((i) => i.symbol === "XAUUSD")?.bid && <Panel title="Your broker's gold price" help="mt5"><p className="small muted">Not connected. The app can show your MetaTrader 5 price using its look-only password.</p><button className="btn sm" style={{ marginTop: 10 }} onClick={() => { set({ symbol: "XAUUSD" }); go("settings"); }}>Set up</button></Panel>}
        </div>
      </div>
    </div>
  );
}
