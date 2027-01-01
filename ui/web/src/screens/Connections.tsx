import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { CheckRow, Chip, Field, Note, Panel, Result, Skeleton, Stat } from "../design/components";
import { post, useCommand, useConnections } from "../lib/api";
import { amount, atShort, money, price, quantity } from "../lib/format";
import { useUi } from "../lib/store";
import type { Connections, Overview, RealPosition, Settings } from "../lib/types";
import { SideWord } from "./Setups";

function Positions({ rows }: { rows: (RealPosition & { more?: string })[] }) {
  if (!rows.length) return <p className="small muted">No open positions.</p>;
  return <div className="table-wrap"><table className="slim"><thead><tr><th>Open position</th><th className="right">Size</th><th className="right">Entry</th><th className="right">Now</th><th className="right">Result</th></tr></thead><tbody>{rows.map((p, i) => <tr key={i}><td><SideWord side={p.side} /> {p.symbol}{p.more && <div className="tiny faint">{p.more}</div>}</td><td className="right num">{quantity(String(p.size))}</td><td className="right num">{price(p.entry, 2)}</td><td className="right num">{price(p.price, 2)}</td><td className="right"><Result value={p.result} /></td></tr>)}</tbody></table></div>;
}

interface ClaudeInfo { found: boolean; connected: boolean; snippet: string; claude_code: string }
const ASK = ["Connect to MarketMind and give me a morning brief.", "Why is the latest gold setup blocked?", "I want to buy gold at 4,050 with a stop at 4,020. What speaks against it?", "Read my own trades. Which habits cost me the most?"];
function Claude() {
  const client = useQueryClient();
  const toast = useUi((x) => x.toast);
  const { data: c } = useQuery({ queryKey: ["claude"], queryFn: async () => (await (await fetch("/api/claude")).json()) as ClaudeInfo });
  const connect = async () => { const a = await post("claude", {}); toast(a.ok ? "ok" : "bad", a.ok ? "Done. Close Claude completely and open it again." : (a.error ?? "That did not work.")); await client.invalidateQueries({ queryKey: ["claude"] }); };
  const leave = async () => { const a = await post("claude/disconnect", {}); toast(a.ok ? "ok" : "bad", a.ok ? "Claude is disconnected. Close Claude completely and open it again." : (a.error ?? "That did not work.")); await client.invalidateQueries({ queryKey: ["claude"] }); };
  const copy = (t: string) => void navigator.clipboard.writeText(t).then(() => toast("ok", "Copied."), () => toast("bad", "Copy did not work. Select the text instead."));
  return (
    <Panel title="Claude" help="claude" actions={c?.connected ? <Chip tone="ok">Connected</Chip> : <Chip>Not connected</Chip>}>
      {!c ? <Skeleton height={100} /> : <div className="stack">
        <p className="small muted">Claude can read prices, setups, news, predictions, risk, tests and your trades here, and explain them in your language. It cannot trade or change anything. What it reads is sent to Claude like any other message, including your own trades and the balances of connected accounts, if you ask about them.</p>
        {c.found && !c.connected && <button className="btn solid" style={{ justifySelf: "start" }} onClick={() => void connect()}>Connect Claude Desktop</button>}
        {c.connected && <button className="btn sm" style={{ justifySelf: "start" }} onClick={() => void leave()}>Disconnect</button>}
        {!c.found && <p className="small">Claude Desktop was not found on this computer. Install it, open it once, then come back.</p>}
        <div className="stack-2"><h3>Things to ask</h3><ul className="small ask">{ASK.map((x) => <li key={x}><button className="link" onClick={() => copy(x)} title="Copy"><Copy size={12} aria-hidden="true" />{x}</button></li>)}</ul></div>
        <details><summary>Set it up by hand</summary><div className="stack-2"><p className="small muted">Claude Code</p><pre tabIndex={0}>{c.claude_code}</pre><button className="btn sm" style={{ justifySelf: "start" }} onClick={() => copy(c.claude_code)}><Copy size={14} />Copy</button><p className="small muted">Claude Desktop settings file</p><pre tabIndex={0}>{c.snippet}</pre><button className="btn sm" style={{ justifySelf: "start" }} onClick={() => copy(c.snippet)}><Copy size={14} />Copy</button></div></details></div>}
    </Panel>
  );
}

function Mt5({ s, m }: { s: Settings; m: Connections["mt5"] | undefined }) {
  const { send, busy } = useCommand();
  const toast = useUi((x) => x.toast);
  const [f, setF] = useState({ login: s.mt5_login ? String(s.mt5_login) : "", server: s.mt5_server, symbol: s.mt5_symbol, password: "" });
  const on = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = async (e: SubmitEvent) => {
    e.preventDefault();
    if (f.password) {
      const a = await post("mt5-password", { login: Number(f.login), password: f.password });
      if (!a.ok) return toast("bad", a.error ?? "The password could not be saved.");
    }
    setF({ ...f, password: "" });
    await send("UPDATE_SETTINGS", { changes: { mt5_enabled: true, mt5_login: Number(f.login), mt5_server: f.server.trim(), mt5_symbol: f.symbol.trim() } }, "Saved. Connecting now.");
  };
  const a = m?.account;
  return (
    <Panel title="Exness and other brokers (MetaTrader 5)" help="mt5" actions={m?.connected ? <Chip tone="ok">Connected</Chip> : <Chip>Not connected</Chip>}>
      <div className="stack">
        <p className="small muted">{m?.message}</p>
        {a && <><dl className="stats"><Stat label="Broker"><span className="small">{a.broker}</span></Stat><Stat label={`Balance, ${a.currency}`}><span className="num">{money(a.balance)}</span></Stat><Stat label={`Worth now, ${a.currency}`}><span className="num">{money(a.equity)}</span></Stat><Stat label="Gold is called"><span className="num">{a.symbol}</span></Stat></dl><Positions rows={a.positions.map((p) => ({ ...p, more: p.stop === null ? "No stop is set" : `Stop ${price(p.stop, 2)}` }))} /></>}
        <form className="stack" onSubmit={(e) => void save(e)}><div className="fields"><Field label="Account number"><input required pattern="[0-9]+" inputMode="numeric" autoComplete="off" value={f.login} onChange={on("login")} /></Field><Field label="Server"><input required value={f.server} onChange={on("server")} placeholder="Exness-MT5Real8" /></Field><Field label="Gold symbol"><input required value={f.symbol} onChange={on("symbol")} /></Field><Field label="Investor password"><input type="password" autoComplete="off" required={!s.mt5_enabled} value={f.password} onChange={on("password")} /></Field></div><p className="tiny faint">Use the investor password, never the main one. It goes into Windows' own password store, not into the app's files. Works only on Windows with MetaTrader 5 installed.</p><div className="row"><button className="btn" disabled={busy}>Connect</button>{s.mt5_enabled && <button type="button" className="btn" disabled={busy} onClick={() => void send("UPDATE_SETTINGS", { changes: { mt5_enabled: false } }, "Disconnected.")}>Disconnect</button>}</div></form>
        <details><summary>Steps for Exness</summary><ol className="steps small"><li>Install MetaTrader 5 from Exness on this computer and log in once.</li><li>In your Exness Personal Area, open the account's menu and look up its server, for example Exness-MT5Real8 or Exness-MT5Trial7 for a demo account.</li><li>In MetaTrader 5: Tools, Options, Server, Change. There you set the investor password, which can only look.</li><li>Fill in the form above. Leave the gold symbol as XAUUSD. Exness adds a letter (XAUUSDm on a Standard account, XAUUSDc on a cent account), and the app finds it by itself.</li><li>Your finished trades then appear under My trades. Without MetaTrader, export them as CSV from Exness and bring the file in there.</li></ol></details>
      </div>
    </Panel>
  );
}

const KINDS: [string, string][] = [["REALIZED_PNL", "Closed trades"], ["COMMISSION", "Fees"], ["FUNDING_FEE", "Funding"]];
function BinanceAccount({ b }: { b: Connections["binance"] }) {
  const a = b.account!;
  const coins = [...new Set(a.results.map((x) => x.asset))];
  return (
    <div className="stack">
      <p className="tiny faint">Read {atShort(a.checked_ts)}. Updated every 10 minutes.</p>
      <table className="slim"><thead><tr><th>Spot balance</th><th className="right">Free</th><th className="right">In orders</th></tr></thead><tbody>{a.balances.slice(0, 20).map((x) => <tr key={x.asset}><td>{x.asset}</td><td className="right num">{amount(x.free)}</td><td className="right num">{amount(x.locked)}</td></tr>)}</tbody></table>
      {a.notes.length === 0 && <><Positions rows={a.positions.map((p) => ({ ...p, more: p.closed_by_force_at > 0 ? `Closed by force at ${price(p.closed_by_force_at, 2)}` : "" }))} />
        {coins.length > 0 && <table className="slim"><thead><tr><th>Futures, last 90 days</th>{coins.map((c) => <th key={c} className="right">{c}</th>)}</tr></thead><tbody>{KINDS.map(([id, name]) => <tr key={id}><td>{name}</td>{coins.map((c) => <td key={c} className="right"><Result value={a.results.filter((x) => x.kind === id && x.asset === c).reduce((n, x) => n + x.amount, 0)} /></td>)}</tr>)}</tbody></table>}</>}
      {a.notes.map((n) => <p key={n} className="small muted">{n}</p>)}
    </div>
  );
}

function Binance({ c }: { c: Connections }) {
  const client = useQueryClient();
  const toast = useUi((x) => x.toast);
  const b = c.binance;
  const [f, setF] = useState({ key: "", secret: "" });
  const save = async (e: SubmitEvent) => {
    e.preventDefault();
    const a = await post("binance-key", { key: f.key.trim(), secret: f.secret.trim() });
    if (a.ok) setF({ key: "", secret: "" });
    toast(a.ok ? "ok" : "bad", a.ok ? "Saved. Checking it with Binance now." : (a.error ?? "That did not work."));
    await client.invalidateQueries();
  };
  const forget = async () => { const a = await post("binance-key/forget", {}); toast(a.ok ? "ok" : "bad", a.ok ? "The key is gone from this computer. Delete it on Binance too." : (a.error ?? "That did not work.")); await client.invalidateQueries(); };
  return (
    <Panel title="Binance" help="binance" actions={b.account ? <Chip tone="ok">Account connected</Chip> : b.prices_ts ? <Chip tone="info">Prices only</Chip> : <Chip>Not connected</Chip>}>
      <div className="stack">
        {b.prices.length > 0 ? <div className="table-wrap"><table className="slim"><thead><tr><th>Market</th><th className="right">Here</th><th className="right">Binance</th><th className="right">Difference</th></tr></thead><tbody>{b.prices.map((x) => <tr key={x.symbol}><td>{x.name}{!x.same && <div className="tiny faint">PAXG, a coin backed by gold</div>}</td><td className="right num">{price(x.ours, x.decimals)}</td><td className="right num">{price((x.bid + x.ask) / 2, x.decimals)}</td><td className="right num">{x.gap_pct === null ? "–" : `${price(x.gap_pct, 3)}%`}</td></tr>)}</tbody></table></div> : <p className="small muted">{c.online ? b.prices_error || "Reading prices." : "The app runs offline."}</p>}
        {b.prices.some((x) => x.same && Math.abs(x.gap_pct ?? 0) > 0.5) && <Note tone="warn">A price here is more than 0.5% away from Binance. One of the two may be late.</Note>}
        {b.prices.length > 0 && b.prices_error && <Note tone="warn">{b.prices_error} The prices above are from {atShort(b.prices_ts)}.</Note>}
        {b.account_error && <Note tone="bad">{b.account_error}</Note>}
        {b.account && <BinanceAccount b={b} />}
        {b.has_key ? <button className="btn sm" style={{ justifySelf: "start" }} onClick={() => void forget()}>Remove the key</button> : (
          <details><summary>Show my Binance account</summary><form className="stack" onSubmit={(e) => void save(e)}>
            <ol className="steps small"><li>On Binance: Account, API Management, Create API.</li><li>Leave only "Enable Reading" ticked. The app refuses a key that can trade or move money.</li><li>Copy both parts here. They go into this computer's password store.</li></ol>
            <div className="fields"><Field label="API key"><input required autoComplete="off" pattern="\s*[A-Za-z0-9]{16,128}\s*" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} /></Field><Field label="Secret key"><input required type="password" autoComplete="off" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} /></Field></div><button className="btn" style={{ justifySelf: "start" }}><KeyRound size={14} />Save and check</button></form></details>)}
      </div>
    </Panel>
  );
}

export function ConnectionsScreen({ o }: { o: Overview }) {
  const { data: c } = useConnections();
  return (
    <div className="page">
      <header><h1>Connections</h1></header>
      <Panel title="What a connection can and cannot do"><div className="checks"><CheckRow ok>It can read prices, balances and finished trades.</CheckRow><CheckRow ok>Passwords and keys stay in your computer's own password store.</CheckRow><CheckRow ok={false}>It cannot buy, sell, move or withdraw anything. That code does not exist.</CheckRow><CheckRow ok={false}>It does not accept a key or password that could.</CheckRow></div></Panel>
      <div className="cols two"><div className="stack"><Mt5 key={String(o.settings.mt5_login)} s={o.settings} m={c?.mt5} /></div><div className="stack">{c ? <Binance c={c} /> : <Skeleton height={200} />}<Claude /></div></div>
    </div>
  );
}
