import { useQueryClient } from "@tanstack/react-query";
import { ArchiveRestore, Download, FileUp, Play } from "lucide-react";
import { type ReactNode, useState } from "react";
import { CheckRow, Chip, Field, Modal, Note, Panel, Setting, Skeleton, Stat, Switch } from "../design/components";
import { post, useCommand, useDiagnostics, useHealth } from "../lib/api";
import { ago, atClock, atShort, price } from "../lib/format";
import { useUi } from "../lib/store";
import type { AppHealth, KeptJob, Overview } from "../lib/types";

const size = (bytes: number) => (bytes < 1e6 ? `${price(bytes / 1e3, 0)} KB` : `${price(bytes / 1e6, 1)} MB`);

function state(j: KeptJob, paused: boolean): [string, "ok" | "warn" | "bad" | "info" | ""] {
  if (j.running) return ["Running", "info"];
  if (j.fails > 0) return [`Failed ${String(j.fails)} times`, "bad"];
  if (paused) return ["Paused", "warn"];
  return j.good_ts ? ["Fine", "ok"] : ["Not run yet", ""];
}

function Jobs({ h, now }: { h: AppHealth; now: number }) {
  const { send, busy } = useCommand();
  return (
    <Panel title="Work the app does by itself" help="jobs" flush actions={<Switch on={!h.paused} disabled={busy} label="Automatic work" onChange={(v) => void send("UPDATE_SETTINGS", { changes: { jobs_paused: !v } }, v ? "Automatic work is on." : "Automatic work is paused.")} />}>
      <div className="table-wrap"><table><thead><tr><th>Work</th><th>State</th><th>Last time done</th><th>Next</th><th /></tr></thead><tbody>{h.jobs.map((j) => { const [word, tone] = state(j, h.paused); return <tr key={j.name}><td><strong>{j.title}</strong><p className="small muted">{j.what}</p>{j.note && <p className="small">{j.note}</p>}</td><td><Chip tone={tone}>{word}</Chip></td><td className="num small">{j.good_ts ? atShort(j.good_ts) : "–"}</td><td className="num small">{h.paused ? "–" : j.due_ts <= now ? "Soon" : atShort(j.due_ts)}</td><td className="right"><button className="btn sm" disabled={busy || j.running} aria-label={`Run now: ${j.title}`} onClick={() => void send("RUN_JOB", { name: j.name }, `Started: ${j.title}.`)}><Play size={13} />Run now</button></td></tr>; })}</tbody></table></div>
    </Panel>
  );
}

function Copies({ h }: { h: AppHealth }) {
  const { send, busy } = useCommand();
  const toast = useUi((s) => s.toast);
  const client = useQueryClient();
  const [sure, setSure] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [working, setWorking] = useState(false);
  const save = async () => {
    setWorking(true);
    try {
      const a = await fetch("/api/backup-file", { method: "POST", headers: { "Content-Type": "application/json", "X-MarketMind": "1" }, body: JSON.stringify({ password }) });
      if (!a.ok) { toast("bad", ((await a.json()) as { detail?: string }).detail ?? "The copy could not be made."); return; }
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await a.blob());
      link.download = /filename="(.+)"/.exec(a.headers.get("content-disposition") ?? "")?.[1] ?? "marketmind.db";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
      toast("ok", password ? "Locked copy saved. Without the password nobody can open it, you neither." : "Copy saved.");
    } catch { toast("bad", "MarketMind is not answering."); } finally { setWorking(false); }
  };
  const load = async (file: File | undefined) => {
    if (!file) return;
    setWorking(true);
    const a = await post("restore-file", file, { "X-Backup-Password": encodeURIComponent(password) });
    setWorking(false);
    toast(a.ok ? "ok" : "bad", a.ok ? "The copy is whole. It is put in place when the app starts again." : (a.error ?? "That did not work."));
    await client.invalidateQueries({ queryKey: ["health"] });
  };
  const b = h.backup;
  return (
    <Panel title="Backups" help="backups">
      <div className="stack">
        {b.waiting && <Note tone="warn"><p>A copy is waiting. Close MarketMind and start it again to put it in place. The records of today are kept beside it.</p><button className="btn sm" style={{ marginTop: 8 }} disabled={busy} onClick={() => void send("CANCEL_RESTORE", {}, "The records stay as they are.")}>Keep today's records instead</button></Note>}
        {b.copies.length ? <div className="table-wrap scroll-tall" style={{ maxHeight: 260 }} tabIndex={0} role="region" aria-label="Copies on this computer"><table className="slim"><thead><tr><th>Made</th><th className="right">Size</th><th /></tr></thead><tbody>{b.copies.map((c) => <tr key={c.name}><td className="num small" title={c.name}>{atShort(c.ts)}{c.name.startsWith("before") && <div className="tiny faint">{c.name}</div>}</td><td className="right num small">{size(c.bytes)}</td><td className="right"><button className="btn sm" disabled={busy} aria-label={`Go back to ${c.name}`} onClick={() => setSure(c.name)}><ArchiveRestore size={13} />Go back to this</button></td></tr>)}</tbody></table></div> : <p className="small muted">The first copy is made a few minutes after the start.</p>}
        <div className="stack-2"><h3>Keep a copy somewhere else</h3>
          <Field label="Password for the copy" hint="Empty: a plain copy. At least 8 characters to lock it."><input type="password" autoComplete="new-password" maxLength={200} value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <div className="row wrap"><button className="btn" disabled={working} onClick={() => void save()}><Download size={14} />Save a copy</button><label className={`btn ${working ? "off" : ""}`}><FileUp size={14} />Load a copy<input type="file" className="sr" accept=".db,.mmbackup" disabled={working} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; void load(f); }} /></label></div></div>
      </div>
      <Modal open={sure !== null} onClose={() => setSure(null)} label="Go back to a copy"><div className="stack" style={{ padding: 24 }}><h2>Go back to this copy?</h2><p className="muted">Everything after it leaves the screen: trades, notes, forecasts. Today's records are kept as a file beside it. It happens at the next start.</p><div className="row"><button className="btn solid" disabled={busy} onClick={() => { const name = sure!; setSure(null); void send("CHOOSE_BACKUP", { name }, "Ready. Close MarketMind and start it again."); }}>Yes, at the next start</button><button className="btn" onClick={() => setSure(null)}>No</button></div></div></Modal>
    </Panel>
  );
}

function Machine({ h }: { h: AppHealth }) {
  const c = h.computer;
  const gb = (x: number | null) => (x === null ? "–" : `${price(x, 0)} GB`);
  return (
    <Panel title="This computer"><div className="stack"><dl className="stats"><Stat label="Processors"><span className="num">{c.processors}</span></Stat><Stat label="Memory"><span className="num">{gb(c.ram_gb)}</span></Stat><Stat label="Memory free"><span className="num">{gb(c.ram_free_gb)}</span></Stat><Stat label="Disk free"><span className="num">{gb(c.disk_free_gb)}</span></Stat></dl>
      <p className="small muted">{c.graphics || "No graphics card was found. The app does not need one."}</p><p className="small muted">Records: <span className="num">{h.records}</span></p></div></Panel>
  );
}

function Parts(): ReactNode {
  const { data: d } = useDiagnostics();
  const expert = useUi((s) => s.expert);
  if (!d) return <Skeleton height={300} />;
  return (
    <>
      <Panel title="Is everything working?" help="health" actions={<a className="btn sm plain-link" href="/api/debug-bundle" download><Download size={14} />Help file</a>}>
        <div className="stack">
          <CheckRow ok={d.system_errors.length === 0}>{d.system_errors.length ? d.system_errors.join(" ") : "No problems found."}</CheckRow>
          <dl className="stats"><Stat label="Running for"><span className="num">{ago(d.uptime_ms)}</span></Stat><Stat label="Work per step"><span className="num">{d.loop_ms.toFixed(1)} ms</span></Stat><Stat label="Saved data"><span className="num">{size(d.database_bytes + d.recording.bytes)}</span></Stat><Stat label="Version"><span className="num">{d.version}</span></Stat></dl>
          {d.recording.problem && <Note tone="warn">{d.recording.problem}</Note>}{d.crashes.length > 0 && <Note tone="warn">{d.crashes.length} crash reports are saved. The help file includes them. It has no passwords or account numbers.</Note>}
        </div>
      </Panel>
      <Panel title="Data sources" flush><div className="table-wrap"><table><thead><tr><th>Source</th><th>Connection</th><th className="right">Price age</th><th>Order book</th><th className="right">Breaks fixed</th></tr></thead><tbody>{d.feeds.map((f) => <tr key={f.symbol}><td>{f.name}</td><td>{f.connected ? <Chip tone="ok">Connected</Chip> : <span className="small muted">{f.message || "Not connected"}</span>}</td><td className="right num">{f.quote_age_ms === null ? "–" : ago(f.quote_age_ms)}</td><td className="small">{f.book.toLowerCase().replaceAll("_", " ")}</td><td className="right num">{f.gaps}</td></tr>)}</tbody></table></div></Panel>
      {expert && <Panel title="Log"><pre style={{ maxHeight: 280 }} tabIndex={0}>{[...d.log].reverse().map((l) => `${atClock(l.ts)} ${l.level} ${l.where}: ${l.msg}`).join("\n") || "Empty"}</pre></Panel>}
    </>
  );
}

function Helpers({ h, now }: { h: AppHealth; now: number }) {
  const go = useUi((s) => s.go);
  return (
    <Panel title="Language helpers">
      <Setting title="On this computer" control={h.local.length ? <Chip tone="ok">{h.chosen || "Found, not used"}</Chip> : <Chip>Not installed</Chip>}>{h.local.length ? "Choose it on the Ask screen." : "Not needed. Answers come from ready sentences."}</Setting>
      <Setting title="Claude" control={<button className="btn sm" onClick={() => go("connections")}>Connect or disconnect</button>}>{h.claude_ts ? `Last read ${ago(now - h.claude_ts)} ago.` : "Has not read anything since the app started."}</Setting>
      {h.reviews.length > 0 && <Setting title="Last look back" control={<span className="num small">{atShort(h.reviews[0]!.ts)}</span>}>Written down every week, so the numbers of that day can be found again.</Setting>}
    </Panel>
  );
}

export function HealthScreen({ o }: { o: Overview }) {
  const { data: h } = useHealth();
  return (
    <div className="page">
      <header><h1>Health</h1></header>
      <Parts />
      {!h ? <Skeleton height={260} /> : <><Jobs h={h} now={o.now} /><div className="cols two"><Copies h={h} /><div className="stack"><Machine h={h} /><Helpers h={h} now={o.now} /></div></div></>}
    </div>
  );
}
