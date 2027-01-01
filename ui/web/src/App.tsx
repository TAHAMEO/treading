import { AnimatePresence, LayoutGroup, motion, MotionConfig } from "motion/react";
import { Command } from "cmdk";
import { BookOpen, CandlestickChart, FlaskConical, Gauge, GraduationCap, Home as HomeIcon, Layers, ListChecks, type LucideIcon, Moon, Newspaper, NotebookPen, OctagonX, Plug, Search, Settings as SettingsIcon, ShieldCheck, Sun, Telescope, WifiOff } from "lucide-react";
import { Component, Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import { Chip, LiveNumber, Modal, Note, StatusChip, ToastCard } from "./design/components";
import { SLIDE, spring, time } from "./design/motion";
import { useCommand, useOverview } from "./lib/api";
import { price } from "./lib/format";
import { type Screen, useUi } from "./lib/store";
import { TIMES } from "./lib/times";
import type { Instrument, Overview } from "./lib/types";
import { ChartScreen } from "./screens/Chart";
import { ConnectionsScreen } from "./screens/Connections";
import { FlowScreen } from "./screens/Flow";
import { Gallery } from "./screens/Gallery";
import { HomeScreen } from "./screens/Home";
import { IndicatorsScreen } from "./screens/Indicators";
import { NewsScreen } from "./screens/News";
import { PaperScreen } from "./screens/Paper";
import { PredictionScreen } from "./screens/Prediction";
import { RecordsScreen } from "./screens/Records";
import { ResearchScreen } from "./screens/Research";
import { RiskScreen } from "./screens/Risk";
import { SettingsScreen } from "./screens/Settings";
import { SetupsScreen } from "./screens/Setups";
import { TradesScreen } from "./screens/Trades";

const NAV: [Screen, string, LucideIcon][] = [
  ["home", "Home", HomeIcon], ["chart", "Chart", CandlestickChart], ["news", "News", Newspaper], ["prediction", "Prediction", Telescope], ["indicators", "Indicators", Gauge], ["flow", "Order flow", Layers],
  ["setups", "Setups", ListChecks], ["paper", "Paper trading", NotebookPen], ["risk", "Risk", ShieldCheck],
  ["trades", "My trades", GraduationCap], ["research", "Research", FlaskConical], ["records", "Records", BookOpen],
  ["connections", "Connections", Plug], ["settings", "Settings", SettingsIcon],
];
/** Small headings above the first screen of each group. */
const GROUPS: Partial<Record<Screen, string>> = { home: "Look", setups: "Trade on paper", trades: "Learn", connections: "App" };
const VIEW: Record<Screen, (p: { o: Overview }) => ReactNode> = {
  home: HomeScreen, chart: ChartScreen, news: NewsScreen, prediction: PredictionScreen, indicators: IndicatorsScreen, flow: FlowScreen, setups: SetupsScreen, paper: PaperScreen, risk: RiskScreen, trades: TradesScreen, connections: ConnectionsScreen, research: ResearchScreen, records: RecordsScreen, settings: SettingsScreen, gallery: Gallery,
};

/** A crash in one screen leaves the rest of the app working. */
class Guard extends Component<{ children: ReactNode }, { error: Error | null }> {
  override state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  override render() {
    if (!this.state.error) return this.props.children;
    return <div className="page"><Note tone="bad"><p>This screen stopped working. The rest of the app still runs.</p><p className="faint num">{this.state.error.message}</p><button className="btn sm" style={{ marginTop: 8 }} onClick={() => this.setState({ error: null })}>Try again</button></Note></div>;
  }
}

function MarketPicker({ o, inst }: { o: Overview; inst: Instrument }) {
  const set = useUi((s) => s.set);
  const quote = inst.channels.find((c) => c.id === "quote");
  return (
    <div className="quote">
      <select aria-label="Market" value={inst.symbol} onChange={(e) => set({ symbol: e.target.value })}>
        {o.instruments.map((i) => <option key={i.symbol} value={i.symbol}>{i.name}</option>)}
      </select>
      <LiveNumber className="px" value={inst.bid ? Number(inst.bid) : null} text={price(inst.bid, inst.decimals)} />
      {quote && quote.status !== "VERIFIED" && <StatusChip status={quote.status} text={quote.text} />}
      {inst.simulated && <Chip tone="lab">Practice data</Chip>}
    </div>
  );
}

function Palette({ o }: { o: Overview | undefined }) {
  const { palette, set, go, theme } = useUi();
  const { send } = useCommand();
  const close = () => set({ palette: false });
  const run = (f: () => void) => () => { close(); f(); };
  return (
    <Modal open={palette} onClose={close} label="Search and commands" className="palette">
      <Command label="Search and commands">
        <Command.Input placeholder="Go to a screen, pick a market, or run a command" autoFocus />
        <Command.List>
          <Command.Empty>Nothing found.</Command.Empty>
          <Command.Group heading="Go to">{NAV.map(([id, name, Icon]) => <Command.Item key={id} value={`go ${name}`} onSelect={run(() => go(id))}><Icon size={16} />{name}</Command.Item>)}</Command.Group>
          <Command.Group heading="Market">{o?.instruments.map((i) => <Command.Item key={i.symbol} value={`market ${i.name} ${i.symbol}`} onSelect={run(() => set({ symbol: i.symbol }))}>{i.name}</Command.Item>)}</Command.Group>
          <Command.Group heading="Timeframe">{TIMES.map(([t, , name]) => <Command.Item key={t} value={`timeframe ${t} ${name}`} onSelect={run(() => { set({ timeframe: t }); go("chart"); })}>{name} chart</Command.Item>)}</Command.Group>
          <Command.Group heading="Commands">
            {o && !o.news_checked && <Command.Item onSelect={run(() => void send("CONFIRM_NEWS", {}, "News calendar confirmed for today."))}>I checked today's news calendar</Command.Item>}
            <Command.Item onSelect={run(() => set({ theme: theme === "dark" ? "light" : "dark" }))}>Switch to {theme === "dark" ? "light" : "dark"} theme</Command.Item>
            {o && <Command.Item onSelect={run(() => void send("UPDATE_SETTINGS", { changes: { kill_switch: !o.settings.kill_switch } }))}>{o.settings.kill_switch ? "Turn off the stop switch" : "Stop all new paper trades"}</Command.Item>}
          </Command.Group>
        </Command.List>
      </Command>
    </Modal>
  );
}

const STEPS: [string, string][] = [
  ["Look", "MarketMind shows live gold and crypto futures prices from a free public source. Nothing here needs an account."],
  ["Practise", "Paper trades use made-up money. The app cannot place a real order anywhere: that code does not exist."],
  ["Check", "Every number says where it comes from. If something is missing or late, the app says so. It never fills a gap with a guess."],
];
function Welcome() {
  const { welcomed, set, go } = useUi();
  const done = () => set({ welcomed: true });
  return (
    <Modal open={!welcomed} onClose={done} label="Welcome">
      <div className="stack" style={{ padding: 28 }}>
        <h1>Welcome to MarketMind</h1>
        {STEPS.map(([title, text]) => <div key={title}><h2>{title}</h2><p className="muted">{text}</p></div>)}
        <p className="muted">Every panel has a small question mark that explains it in plain words. Ctrl+K finds anything.</p>
        <div className="row"><button className="btn solid" onClick={() => { done(); set({ symbol: "DEMO-GOLD", account: "PRACTICE" }); go("chart"); }}>Start with practice data</button><button className="btn" onClick={done}>Go to live prices</button></div>
      </div>
    </Modal>
  );
}

const LAUNCH_MS = 1000;
function Launch() {
  const [show, setShow] = useState(() => !sessionStorage.getItem("mm-launched") && useUi.getState().motion && !matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    if (!show) return;
    sessionStorage.setItem("mm-launched", "1");
    const end = () => setShow(false);
    const t = setTimeout(end, LAUNCH_MS);
    window.addEventListener("keydown", end);
    window.addEventListener("pointerdown", end);
    return () => { clearTimeout(t); window.removeEventListener("keydown", end); window.removeEventListener("pointerdown", end); };
  }, [show]);
  return (
    <AnimatePresence>
      {show && (
        <motion.div className="launch" exit={{ opacity: 0 }} transition={time.quick} aria-hidden="true">
          <svg width="120" height="72" viewBox="0 0 32 20" fill="none"><motion.path d="M3 15l6-10 6 7 5-9 9 13" stroke="var(--accent)" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={time.standard} /></svg>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function App() {
  const ui = useUi();
  const { data: o, isError } = useOverview();
  const { send, busy } = useCommand();
  const inst = o?.instruments.find((i) => i.symbol === ui.symbol) ?? o?.instruments[0];
  const seen = useRef<Set<string> | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = ui.theme;
    root.dataset.accent = ui.accent;
    root.dataset.motion = ui.motion ? "on" : "off";
  }, [ui.theme, ui.motion, ui.accent]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); useUi.setState((s) => ({ palette: !s.palette })); }
      if (e.altKey && /^[1-9]$/.test(e.key)) { e.preventDefault(); useUi.getState().go(NAV[Number(e.key) - 1]![0]); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  const toast = ui.toast;
  useEffect(() => {
    if (!o) return;
    // Notices from before the page was opened are not repeated as pop-ups.
    if (seen.current === null) { seen.current = new Set(o.notices.map((n) => n.id)); return; }
    for (const n of o.notices) if (!seen.current.has(n.id)) { seen.current.add(n.id); toast(n.kind, n.text, n.id); }
  }, [o, toast]);

  const View = VIEW[ui.screen];
  const problem = isError ? "MarketMind is not answering. Numbers on this page may be old. Check that its window is still open." : o?.system_errors[0];
  return (
    <MotionConfig reducedMotion={ui.motion ? "user" : "always"}>
      <div className="app">
        <div className="brand"><img src="/icon.svg" width="26" height="26" alt="" /><span>MarketMind</span></div>
        <div className="top">
          {o && inst && <MarketPicker o={o} inst={inst} />}
          <div className="grow" />
          {o && <span className="small faint hide-small">{o.gold_open ? "Gold market open" : "Gold market closed"}{o.sessions.length > 0 && `, ${o.sessions.join(" and ")}`}</span>}
          <button className="btn sm" onClick={() => ui.set({ palette: true })} aria-label="Search and commands"><Search size={14} /><span className="hide-small">Search</span><kbd className="faint hide-small">Ctrl K</kbd></button>
          <button className="icon-btn" aria-label={ui.theme === "dark" ? "Light theme" : "Dark theme"} title="Change theme" onClick={() => ui.set({ theme: ui.theme === "dark" ? "light" : "dark" })}>{ui.theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}</button>
          {o && <button className="btn sm danger" disabled={busy} aria-label={o.settings.kill_switch ? "Allow new trades" : "Stop trading"} aria-pressed={o.settings.kill_switch} onClick={() => void send("UPDATE_SETTINGS", { changes: { kill_switch: !o.settings.kill_switch } })}><OctagonX size={14} /><span className="stop-label">{o.settings.kill_switch ? "Allow new trades" : "Stop trading"}</span></button>}
        </div>
        <LayoutGroup>
          <nav className="rail" aria-label="Screens">
            {NAV.map(([id, name, Icon]) => (
              <Fragment key={id}>{GROUPS[id] && <span className="group">{GROUPS[id]}</span>}<button title={name} aria-label={name} aria-current={ui.screen === id ? "page" : undefined} onClick={() => ui.go(id)}>
                {ui.screen === id && <motion.span layoutId="nav" className="active" transition={spring.snappy} />}
                <Icon size={18} /><span className="label">{name}</span>{id === "setups" && !!o?.setups && <span className="count num">{o.setups}</span>}
              </button></Fragment>
            ))}
          </nav>
        </LayoutGroup>
        <main tabIndex={-1}>
          {problem && <div className="banner alarm" role="alert">{isError ? <WifiOff size={16} /> : <OctagonX size={16} />}{problem}</div>}
          {o?.settings.kill_switch && <div className="banner alarm" role="status"><OctagonX size={16} />The stop switch is on. No new paper trade can open. Open ones still follow their stop and target.</div>}
          <Guard key={ui.screen}>
            <motion.div initial={{ opacity: 0, y: SLIDE / 2 }} animate={{ opacity: 1, y: 0 }} transition={time.quick}>
              {o && inst ? <View o={o} /> : <div className="page"><p className="muted" role="status">{isError ? "Waiting for MarketMind to answer." : "Connecting."}</p></div>}
            </motion.div>
          </Guard>
        </main>
      </div>
      <div className="toasts" aria-live="polite"><AnimatePresence>{ui.toasts.map((t) => <ToastCard key={t.id} kind={t.kind} text={t.text} onClose={() => ui.dismiss(t.id)} />)}</AnimatePresence></div>
      <Palette o={o} />
      {o && <Welcome />}
      <Launch />
    </MotionConfig>
  );
}
