import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { CheckRow, Chip, Field, Note, Panel, Segmented, Setting, Skeleton, Stat, Switch } from "../design/components";
import { post, useCommand, useDiagnostics } from "../lib/api";
import { ago, atClock, atShort } from "../lib/format";
import { ACCENTS, useUi } from "../lib/store";
import type { Overview, Settings } from "../lib/types";
import { NewsPanel } from "./Home";

type LimitKey = "risk_per_trade_pct" | "max_daily_loss_pct" | "max_open_risk_pct" | "max_open_trades" | "max_cost_share_pct" | "max_leverage" | "news_block_minutes";
const LIMITS: [LimitKey, string, string, number, number, number][] = [
  ["risk_per_trade_pct", "Risk per trade, %", "Of the account. At most 2.", 0.01, 2, 0.01], ["max_daily_loss_pct", "Daily loss limit, %", "New trades stop for the day. At most 5.", 0.1, 5, 0.1],
  ["max_open_risk_pct", "Total open risk, %", "All open trades together. At most 6.", 0.1, 6, 0.1], ["max_open_trades", "Open trades", "At most 10.", 1, 10, 1],
  ["max_cost_share_pct", "Costs, % of stop distance", "Trades with higher costs are refused. At most 50.", 1, 50, 1], ["max_leverage", "Position against account", "Times the account. At most 30.", 1, 30, 1], ["news_block_minutes", "Minutes around news", "From 5 to 240.", 5, 240, 5],
];

function Limits({ s }: { s: Settings }) {
  const { send, busy } = useCommand();
  const [f, setF] = useState<Partial<Record<LimitKey, string>>>({});
  const save = async (e: SubmitEvent) => { e.preventDefault(); if ((await send("UPDATE_SETTINGS", { changes: f }, "Limits saved.")).ok) setF({}); };
  return <Panel title="Your limits" help="limits"><form className="stack" onSubmit={(e) => void save(e)}><div className="fields" style={{ alignItems: "start", gridTemplateColumns: "repeat(auto-fill, minmax(210px, 1fr))", rowGap: 20 }}>{LIMITS.map(([k, name, hint, lo, hi, step]) => <Field key={k} label={name} hint={hint}><input type="number" required min={lo} max={hi} step={step} value={f[k] ?? String(s[k])} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>)}</div><button className="btn solid" style={{ justifySelf: "start" }} disabled={busy || Object.keys(f).length === 0}>Save limits</button></form></Panel>;
}

function Mt5({ s, text }: { s: Settings; text: string }) {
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
    await send("UPDATE_SETTINGS", { changes: { mt5_enabled: true, mt5_login: Number(f.login), mt5_server: f.server, mt5_symbol: f.symbol } }, "Saved. Connecting now.");
  };
  return <Panel title="Your broker's gold price (MetaTrader 5)" help="mt5"><form className="stack" onSubmit={(e) => void save(e)}><p className="small muted">{text}</p><div className="fields"><Field label="Account number"><input required pattern="[0-9]+" inputMode="numeric" autoComplete="off" value={f.login} onChange={on("login")} /></Field><Field label="Server"><input required value={f.server} onChange={on("server")} placeholder="Broker-Server" /></Field><Field label="Gold symbol"><input required value={f.symbol} onChange={on("symbol")} /></Field><Field label="Investor password"><input type="password" autoComplete="off" required={!s.mt5_enabled} value={f.password} onChange={on("password")} /></Field></div><p className="tiny faint">Use the investor password, never the main one. It goes into Windows' own password store, not into the app's files. Works only on Windows with MetaTrader 5 installed.</p><div className="row"><button className="btn" disabled={busy}>Connect</button>{s.mt5_enabled && <button type="button" className="btn" disabled={busy} onClick={() => void send("UPDATE_SETTINGS", { changes: { mt5_enabled: false } }, "Disconnected.")}>Disconnect</button>}</div></form></Panel>;
}

interface ClaudeInfo { found: boolean; connected: boolean; snippet: string; claude_code: string }
function Claude() {
  const client = useQueryClient();
  const toast = useUi((x) => x.toast);
  const { data: c } = useQuery({ queryKey: ["claude"], queryFn: async () => (await (await fetch("/api/claude")).json()) as ClaudeInfo });
  const connect = async () => { const a = await post("claude", {}); toast(a.ok ? "ok" : "bad", a.ok ? "Done. Close Claude completely and open it again." : (a.error ?? "That did not work.")); await client.invalidateQueries({ queryKey: ["claude"] }); };
  const copy = (t: string) => void navigator.clipboard.writeText(t).then(() => toast("ok", "Copied."), () => toast("bad", "Copy did not work. Select the text instead."));
  return (
    <Panel title="Connect Claude" help="claude" actions={c?.connected ? <Chip tone="ok">Connected</Chip> : <Chip>Not connected</Chip>}>
      {!c ? <Skeleton height={100} /> : <div className="stack">
        <p className="small muted">Once connected, ask Claude things like "Why is the latest gold setup blocked?" or "Look at my paper trades. What do I keep doing wrong?" Claude can read. It cannot trade or change anything. What it reads is sent to Claude like any other message.</p>
        {c.found && !c.connected && <button className="btn solid" style={{ justifySelf: "start" }} onClick={() => void connect()}>Connect Claude Desktop</button>}
        {!c.found && <p className="small">Claude Desktop was not found on this computer. Install it, open it once, then come back.</p>}
        <details><summary>Set it up by hand</summary><div className="stack-2"><p className="small muted">Claude Code</p><pre tabIndex={0}>{c.claude_code}</pre><button className="btn sm" style={{ justifySelf: "start" }} onClick={() => copy(c.claude_code)}><Copy size={14} />Copy</button><p className="small muted">Claude Desktop settings file</p><pre tabIndex={0}>{c.snippet}</pre><button className="btn sm" style={{ justifySelf: "start" }} onClick={() => copy(c.snippet)}><Copy size={14} />Copy</button></div></details></div>}
    </Panel>
  );
}

function Health() {
  const { data: d } = useDiagnostics();
  const expert = useUi((s) => s.expert);
  if (!d) return <Skeleton height={300} />;
  return (
    <div className="stack">
      <Panel title="Is everything working?" help="health" actions={<a className="btn sm" style={{ color: "inherit", textDecoration: "none" }} href="/api/debug-bundle" download><Download size={14} />Help file</a>}>
        <div className="stack">
          <CheckRow ok={d.system_errors.length === 0}>{d.system_errors.length ? d.system_errors.join(" ") : "No problems found."}</CheckRow>
          <dl className="stats"><Stat label="Running for"><span className="num">{ago(d.uptime_ms)}</span></Stat><Stat label="Work per step"><span className="num">{d.loop_ms.toFixed(1)} ms</span></Stat><Stat label="Saved data"><span className="num">{((d.database_bytes + d.recording.bytes) / 1e6).toFixed(1)} MB</span></Stat><Stat label="Version"><span className="num">{d.version}</span></Stat></dl>
          {d.recording.problem && <Note tone="warn">{d.recording.problem}</Note>}{d.crashes.length > 0 && <Note tone="warn">{d.crashes.length} crash reports are saved. The help file includes them. It has no passwords or account numbers.</Note>}
        </div>
      </Panel>
      <Panel title="Data sources" flush><div className="table-wrap"><table><thead><tr><th>Source</th><th>Connection</th><th className="right">Price age</th><th>Order book</th><th className="right">Breaks fixed</th></tr></thead><tbody>{d.feeds.map((f) => <tr key={f.symbol}><td>{f.name}</td><td>{f.connected ? <Chip tone="ok">Connected</Chip> : <span className="small muted">{f.message || "Not connected"}</span>}</td><td className="right num">{f.quote_age_ms === null ? "–" : ago(f.quote_age_ms)}</td><td className="small">{f.book.toLowerCase().replaceAll("_", " ")}</td><td className="right num">{f.gaps}</td></tr>)}</tbody></table></div></Panel>
      {expert && <Panel title="Log"><pre style={{ maxHeight: 280 }} tabIndex={0}>{[...d.log].reverse().map((l) => `${atClock(l.ts)} ${l.level} ${l.where}: ${l.msg}`).join("\n") || "Empty"}</pre></Panel>}
    </div>
  );
}

export function SettingsScreen({ o }: { o: Overview }) {
  const ui = useUi();
  const { send, busy } = useCommand();
  const [tab, setTab] = useState<"limits" | "connections" | "look" | "health">(ui.symbol === "XAUUSD" ? "connections" : "limits");
  const names = { crypto_paper_trading: "Crypto paper trading", record_market_data: "Record market data", auto_paper: "Paper trade by itself" };
  const toggle = (k: keyof typeof names) => <Switch on={o.settings[k]} disabled={busy} label={names[k]} onChange={(v) => void send("UPDATE_SETTINGS", { changes: { [k]: v } })} />;
  const mt5 = o.instruments.find((i) => i.symbol === "XAUUSD");
  return (
    <div className="page" style={{ maxWidth: 1060 }}>
      <header><h1>Settings</h1><Segmented label="Section" value={tab} onChange={setTab} options={[["limits", "Limits"], ["connections", "Connections"], ["look", "Look"], ["health", "Health"]] as const} /></header>
      {tab === "limits" && <><Limits s={o.settings} /><Panel title="Choices"><Setting title="Crypto paper trading" control={toggle("crypto_paper_trading")}>Lets you paper trade Bitcoin and Ether too. While it is off they can only be watched.</Setting><Setting title="Paper trade by itself" control={toggle("auto_paper")}>Takes every allowed setup of ideas that came out ahead in the long check (now only Trend follow), one trade per market. Paper money only. For Bitcoin and Ether, crypto paper trading must be on too.</Setting><Setting title="Record market data" control={toggle("record_market_data")}>Saves order-book and trade data to this computer for later research. It can use a few hundred MB a day.</Setting></Panel><NewsPanel o={o} /></>}
      {tab === "connections" && <><Claude /><Mt5 key={String(o.settings.mt5_login)} s={o.settings} text={mt5?.message || mt5?.channels.find((c) => c.id === "quote")?.text || ""} /></>}
      {tab === "look" && <Panel title="Look"><Setting title="Theme" control={<Segmented label="Theme" value={ui.theme} options={[["dark", "Dark"], ["light", "Light"]] as const} onChange={(theme) => ui.set({ theme })} />} /><Setting title="Colour" control={<div className="row" role="group" aria-label="Colour">{ACCENTS.map(([id, name]) => <button key={id} className="swatch" data-accent={id} aria-label={name} title={name} aria-pressed={ui.accent === id} onClick={() => ui.set({ accent: id })}><i /></button>)}</div>}>For buttons and menus. Prices and warnings keep their own colours.</Setting><Setting title="Expert view" control={<Switch on={ui.expert} label="Expert view" onChange={(expert) => ui.set({ expert })} />}>Shows more chart lines and the technical log.</Setting><Setting title="Movement" control={<Switch on={ui.motion} label="Movement" onChange={(motion) => ui.set({ motion })} />}>Off removes animation. Your computer's own setting is followed too.</Setting><Setting title="Welcome guide" control={<button className="btn sm" onClick={() => ui.set({ welcomed: false })}>Show again</button>} />{ui.expert && <Setting title="Component gallery" control={<button className="btn sm" onClick={() => ui.go("gallery")}>Open</button>}>Every building block of the screens, for developers.</Setting>}</Panel>}
      {tab === "health" && <Health />}
      <p className="tiny faint">Last update {atShort(o.now)}</p>
    </div>
  );
}
