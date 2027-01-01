import { CandlestickChart } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { CheckRow, Chip, Empty, Field, Note, Panel, Skeleton, Stat } from "../design/components";
import { useCommand, useSetups } from "../lib/api";
import { useUi } from "../lib/store";
import { ago, money, price, r, share } from "../lib/format";
import type { Overview, ResearchVerdict, Setup } from "../lib/types";
import { worth } from "./Plan";
import { EvidenceList, GroupSummary, useInstrument } from "./shared";

const RESEARCH: Record<ResearchVerdict, [string, "ok" | "warn" | "lab" | ""]> = { PASSED: ["Passed research", "ok"], NOT_PROVEN: ["Not proven", "lab"], TOO_FEW_TRADES: ["Too few trades to know", "lab"], NOT_TESTED: ["Not tested yet", "lab"] };
export function ResearchChip({ verdict }: { verdict: ResearchVerdict }) { const [w, t] = RESEARCH[verdict]; return <Chip tone={t}>{w}</Chip>; }
export const SideWord = ({ side }: { side: "long" | "short" }) => <span className={side === "long" ? "up" : "down"}>{side === "long" ? "Buy" : "Sell"}</span>;

function Detail({ s, now }: { s: Setup; now: number }) {
  const { send, busy } = useCommand();
  const ok = s.verdict === "ELIGIBLE";
  const from = Number(s.live_entry ?? s.entry);
  const reward = s.target === null ? null : (s.target - from) / (from - s.stop);
  const { set, go } = useUi();
  const show = () => { set({ symbol: s.symbol, timeframe: s.timeframe, idea: s.strategy, indicatorOn: false }); go("chart"); };
  const long = s.long_check && worth(s.long_check.all);
  const against = s.readings.filter((x) => x.availability === "VERIFIED" && x.direction === (s.side === "long" ? "down" : "up")).slice(0, 6);
  const failed = s.checks.filter((c) => !c.passed);
  return (
    <div className="stack">
      <Panel title={<><SideWord side={s.side} /> {s.instrument}, {s.timeframe}</>} label="Setup" actions={<>{s.simulated && <Chip tone="lab">Practice data</Chip>}{long && <Chip tone={long[1]}>{long[0]}</Chip>}</>}>
        <div className="stack">
          <div><p className={`verdict ${ok ? "ok" : "bad"}`}>{ok ? "ELIGIBLE for paper trading" : "BLOCKED"}</p><p className="muted">{ok ? "It passed every safety check. That is not a sign that it will win." : s.primary?.message}</p></div>
          <p>{s.strategy_name}. {s.reason}</p>
          <dl className="stats">
            <Stat label="Entry, about"><span className="num">{price(s.live_entry ?? s.entry, s.decimals)}</span></Stat><Stat label="Stop"><span className="num">{price(s.stop, s.decimals)}</span></Stat><Stat label="Target"><span className="num">{s.target === null ? "None" : price(s.target, s.decimals)}</span></Stat>
            {s.score !== null && <Stat label="Score"><span className="num">{share(s.score)}</span></Stat>}{reward !== null && <Stat label="Target against stop"><span className="num">{r(reward)}</span></Stat>}
          </dl>
          {s.half_price !== null ? <p className="small muted">Half is closed at about <span className="num">{price(s.half_price, s.decimals)}</span>. Then the stop moves to the entry, and the rest follows price.</p> : s.target === null && <p className="small muted">There is no target. The stop follows price and closes the trade when the move turns.</p>}
          {s.size && <p className="small muted">Size <span className="num">{s.size.volume}</span> {s.volume_name}. If the stop is hit you lose about <span className="num">{money(s.size.loss_at_stop)}</span> USD, of which <span className="num">{money(s.size.cost_at_stop)}</span> is costs.</p>}
          <div className="row"><button className="btn solid" disabled={!ok || busy || s.taken} onClick={() => void send("TAKE_SETUP", { setup_id: s.id }, "Paper trade opened.")}>{s.taken ? "Paper trade taken" : "Open paper trade"}</button><button className="btn" onClick={show}><CandlestickChart size={16} />Show on the chart</button><span className="small faint">Expires in {ago(s.expires_ts - now)}</span></div>
          {s.late && !s.taken && <p className="small muted">This signal is no longer fresh. The app takes trades by itself only in the first quarter of a candle, as in the long check. You can still take it by hand, but price may have moved.</p>}
          {!ok && failed.length > 1 && <p className="small muted">{failed.length} checks did not pass. The first one is the main reason.</p>}
        </div>
      </Panel>
      <Panel title={`Safety checks, ${s.checks.length - failed.length} of ${s.checks.length} passed`}><div className="checks">{[...failed, ...s.checks.filter((c) => c.passed)].map((c) => <CheckRow key={c.code} ok={c.passed}><span>{c.name}</span><div className="muted">{c.message}</div></CheckRow>)}</div></Panel>
      <Panel title="What speaks against it" help="evidence">{against.length || s.long_check ? <ul className="plain small">{s.long_check && <li>In the long check this idea lost <span className="num">{share(1 - s.long_check.all.win_rate)}</span> of its trades. This can be one of them.</li>}{against.map((x) => <li key={x.id}>{x.name}: {x.text}</li>)}</ul> : <p className="small muted">No reading points the other way.</p>}</Panel>
      <Panel title="Evidence when it appeared" help="evidence"><div className="stack"><GroupSummary groups={s.groups} /><details><summary>All readings</summary><EvidenceList readings={s.readings} /></details></div></Panel>
    </div>
  );
}

const NUMBER = "[0-9]+(\\.[0-9]+)?";
function OwnTrade({ o }: { o: Overview }) {
  const inst = useInstrument(o);
  const { send, busy } = useCommand();
  const [f, setF] = useState({ side: "long", stop: "", target: "", note: "" });
  const change = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: SubmitEvent) => { e.preventDefault(); if ((await send("OPEN_OWN_TRADE", { symbol: inst.symbol, ...f }, "Paper trade opened.")).ok) setF({ ...f, stop: "", target: "", note: "" }); };
  return (
    <Panel title="Try your own idea" help="own">
      <form className="stack-2" onSubmit={(e) => void submit(e)}>
        <p className="small muted">{inst.name}, now <span className="num">{price(inst.bid, inst.decimals)}</span></p>
        <div className="fields">
          <Field label="Direction"><select value={f.side} onChange={change("side")}><option value="long">Buy</option><option value="short">Sell</option></select></Field>
          <Field label="Stop"><input required pattern={NUMBER} inputMode="decimal" value={f.stop} onChange={change("stop")} /></Field>
          <Field label="Target"><input required pattern={NUMBER} inputMode="decimal" value={f.target} onChange={change("target")} /></Field>
        </div>
        <Field label="Why? (for your journal)"><input maxLength={500} value={f.note} onChange={change("note")} /></Field>
        <button className="btn" disabled={busy}>Open paper trade</button>
      </form>
    </Panel>
  );
}

export function SetupsScreen({ o }: { o: Overview }) {
  const { data } = useSetups();
  const [picked, pick] = useState<string | null>(null);
  const s = data?.setups.find((x) => x.id === picked) ?? data?.setups[0];
  return (
    <div className="page">
      <header><h1>Setups</h1></header>
      <div className="cols main-side">
        <div>{!data ? <Skeleton height={320} /> : s ? <Detail key={s.id} s={s} now={o.now} /> : <Panel title="No setups right now"><Empty>The app checks every idea each time a candle closes. Most candles have no setup, and that is normal.</Empty></Panel>}</div>
        <div className="stack">
          {data && data.setups.length > 1 && <Panel title="Waiting" flush>{data.setups.map((x) => <button key={x.id} className="setup-row" aria-pressed={x.id === s?.id} onClick={() => pick(x.id)}><span><SideWord side={x.side} /> {x.instrument}, {x.timeframe}</span><Chip tone={x.verdict === "ELIGIBLE" ? "ok" : "bad"}>{x.verdict}</Chip><span className="small faint">{x.strategy_name}</span></button>)}</Panel>}
          <OwnTrade o={o} />
          <Panel title="The ideas" help="setups"><div className="stack">{data?.strategies.map((i) => <div key={i.id}><h3>{i.name}</h3><p className="small muted">{i.idea} Candles: {i.timeframes.join(", ")}.</p></div>)}<Note>Smart breakout, Trend follow and High win rate came out ahead in the long check, but not on every market alone. The other two lost money and are here to learn from. None of them is sure to make money.</Note></div></Panel>
        </div>
      </div>
    </div>
  );
}
