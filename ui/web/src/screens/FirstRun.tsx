import { Cpu, HardDrive, MemoryStick, MonitorPlay } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useState } from "react";
import { CheckRow, Chip, Field, Modal, Segmented, Setting, Skeleton, Switch } from "../design/components";
import { time } from "../design/motion";
import { useCommand, useHealth } from "../lib/api";
import { price } from "../lib/format";
import { useUi } from "../lib/store";
import type { Overview } from "../lib/types";
import { speak } from "../words/say";

const WATCH = [["XAU-PERP", "Gold"], ["BTC-PERP", "Bitcoin"], ["ETH-PERP", "Ether"]] as const;
const CLOCK_OFF = 60_000;
const ENOUGH_DISK = 2, ENOUGH_RAM = 4;

/** What the app found on this computer. Nothing is downloaded or sent for it. */
function Machine({ o }: { o: Overview }) {
  const h = useHealth().data;
  if (!h) return <Skeleton height={180}>Looking at this computer</Skeleton>;
  const c = h.computer;
  const live = o.instruments.filter((i) => !i.simulated && i.bid !== null).length;
  const newest = Math.max(0, ...o.instruments.filter((i) => !i.simulated).map((i) => i.quote_ts ?? 0));
  const right = newest === 0 || Math.abs(o.now - newest) < CLOCK_OFF;
  const tile = (icon: ReactNode, name: string, value: string) => <div className="tile small">{icon}<span className="muted">{name}</span><strong>{value}</strong></div>;
  return (
    <div className="stack">
      <div className="machine">{tile(<Cpu size={18} />, "Processors", String(c.processors))}{tile(<MemoryStick size={18} />, "Memory", c.ram_gb === null ? "–" : `${price(c.ram_gb, 0)} GB`)}{tile(<HardDrive size={18} />, "Disk free", c.disk_free_gb === null ? "–" : `${price(c.disk_free_gb, 0)} GB`)}{tile(<MonitorPlay size={18} />, "Graphics", c.graphics || "Not needed")}</div>
      <div>
        <CheckRow ok={c.disk_free_gb === null || c.disk_free_gb >= ENOUGH_DISK}>{c.disk_free_gb !== null && c.disk_free_gb < ENOUGH_DISK ? "Little disk space is left. Free at least 2 GB." : "Enough disk space."}</CheckRow>
        <CheckRow ok={c.ram_gb === null || c.ram_gb >= ENOUGH_RAM}>{c.ram_gb !== null && c.ram_gb < ENOUGH_RAM ? "Little memory. The app runs, but close other programs." : "Enough memory."}</CheckRow>
        <CheckRow ok={right}>{newest === 0 ? "The clock could not be compared yet." : right ? "The clock agrees with the exchange." : "The clock of this computer is wrong by more than a minute. Set it to automatic in Windows."} Times are shown in Pakistan time, or in UTC with one press.</CheckRow>
        <CheckRow ok={live > 0}>{live > 0 ? `Live prices arrive from ${String(live)} markets.` : "No live prices yet. Without internet only the practice market works."}</CheckRow>
        <CheckRow ok>{h.local.length ? `A language model is here: ${h.local[0]!.name}.` : "No language model here. That is fine, the app does not need one and downloads nothing by itself."}</CheckRow>
      </div>
    </div>
  );
}

export function FirstRun({ o }: { o: Overview }) {
  const { welcomed, set, go, language } = useUi();
  const { send, busy } = useCommand();
  const [step, setStep] = useState(0);
  const [f, setF] = useState({ watchlist: ["XAU-PERP", "BTC-PERP", "ETH-PERP"] as string[], balance: "1000", desktop_notices: false, auto_paper: true });
  const done = () => set({ welcomed: true });
  const talk = (l: "en" | "ur") => { speak(l); set({ language: l }); };
  const notices = async (v: boolean) => { if (v && "Notification" in window && (await Notification.requestPermission()) !== "granted") return setF({ ...f, desktop_notices: false }); setF({ ...f, desktop_notices: v }); };
  const finish = async () => { if ((await send("FIRST_RUN", { ...f, language }, "Ready. Have fun, and take it slowly.")).ok) { set({ account: "PAPER", symbol: f.watchlist[0]! }); done(); go("home"); } };
  const pages: [string, ReactNode][] = [
    ["Welcome to MarketMind", <div className="stack" key="0">
      <Setting title="Language" control={<Segmented label="Language" value={language} options={[["en", "English"], ["ur", "Roman Urdu"]] as const} onChange={talk} />} />
      {([["Look", "Live gold, Bitcoin and Ether prices from a free public source. No account is needed."], ["Practise", "Trades use made-up money. The app cannot place a real order anywhere: that code does not exist."], ["Check", "Every number says where it comes from. What is missing or late is called missing or late."]] as const).map(([a, b]) => <div key={a}><h2>{a}</h2><p className="muted">{b}</p></div>)}
    </div>],
    ["Your computer", <Machine key="1" o={o} />],
    ["Your choices", <div key="2">
      <Setting title="Markets to watch" control={<div className="row wrap" role="group" aria-label="Markets to watch">{WATCH.map(([id, name]) => <button key={id} className="btn sm pill" aria-pressed={f.watchlist.includes(id)} onClick={() => setF({ ...f, watchlist: f.watchlist.includes(id) ? f.watchlist.filter((x) => x !== id) : [...f.watchlist, id] })}>{name}</button>)}</div>}>{f.watchlist.length === 0 ? "Choose at least one." : "You can change it in Settings."}</Setting>
      <Setting title="Paper money" control={<div style={{ width: 150 }}><Field label="US dollars"><input type="number" min={10} max={10000000} step={10} value={f.balance} onChange={(e) => setF({ ...f, balance: e.target.value })} /></Field></div>}>Made-up money to begin with. Near what you would really use teaches the most.</Setting>
      <Setting title="Paper trade by itself" control={<Switch on={f.auto_paper} label="Paper trade by itself" onChange={(v) => setF({ ...f, auto_paper: v })} />}>Takes every signal that passes all checks, with 0.25% risk each.</Setting>
      <Setting title="Messages on the desktop" control={<Switch on={f.desktop_notices} label="Messages on the desktop" onChange={(v) => void notices(v)} />}>For trades, price alerts and problems, while the app is open.</Setting>
    </div>],
  ];
  const last = step === pages.length - 1;
  const good = f.watchlist.length > 0 && Number(f.balance) >= 10;
  const [title, body] = pages[step]!;
  return (
    <Modal open={!welcomed && !o.settings.setup_done} onClose={done} label="Welcome" className="wizard">
      <div className="stack" style={{ padding: 28 }}>
        <div className="row between"><h1>{title}</h1><Chip>{step + 1} of {pages.length}</Chip></div>
        <div className="progress" aria-hidden="true">{pages.map((_, i) => <i key={i} className={i <= step ? "on" : ""} />)}</div>
        <AnimatePresence mode="wait" initial={false}><motion.div key={step} initial={{ opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0 }} transition={time.quick}>{body}</motion.div></AnimatePresence>
        <div className="row wrap between">
          <button className="btn" onClick={() => { done(); set({ symbol: "DEMO-GOLD", account: "PRACTICE" }); go("chart"); }}>Start with practice data</button>
          <div className="row">{step > 0 && <button className="btn" onClick={() => setStep(step - 1)}>Back</button>}{last ? <button className="btn solid" disabled={busy || !good} onClick={() => void finish()}>Start</button> : <button className="btn solid" onClick={() => setStep(step + 1)}>Next</button>}</div>
        </div>
      </div>
    </Modal>
  );
}
