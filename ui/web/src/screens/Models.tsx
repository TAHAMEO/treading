import { RotateCcw } from "lucide-react";
import { Chip, Empty, Panel, Result, Setting, Skeleton, Switch } from "../design/components";
import { useCommand, useModels } from "../lib/api";
import { atShort, price, r, share } from "../lib/format";
import type { Models } from "../lib/types";
import { IDEA_NAMES } from "./Risk";

const STATE: Record<string, [string, "ok" | "lab" | ""]> = { CHAMPION: ["In charge", "ok"], CHALLENGER: ["Being tested", "lab"], READY: ["Waiting its turn", ""], RETIRED: ["Not used", ""] };
const MOVES: Record<string, string> = { PROMOTED: "Put in charge", ADDED: "Added", DROPPED: "Dropped", RETURNED: "Put back", CHAMPION: "Put in charge" };

/** How far a proof has come. Both bars have to be full, and the result clear, before anything may change. */
function Proof({ parts }: { parts: [string, number, number][] }) {
  return <ul className="limits">{parts.map(([name, have, need]) => <li key={name}><div className="row between small"><span>{name}</span><span className="num">{price(have, 0)} <span className="faint">of {need}</span></span></div><div className="meter" role="meter" aria-label={name} aria-valuemin={0} aria-valuemax={need} aria-valuenow={Math.min(need, Math.floor(have))}><i className="plain" style={{ width: share(Math.min(1, have / need), 1) }} /></div></li>)}</ul>;
}

/** The forecast models: who is in charge, who wants the place, and how the proof is going. */
export function ModelsPanel() {
  const { data: m } = useModels();
  const { send, busy } = useCommand();
  if (!m) return <Skeleton height={240} />;
  const challenger = m.models.find((x) => x.state === "CHALLENGER");
  const d = m.duel;
  return (
    <Panel title="Which forecast model is in charge" help="models" actions={m.moves.some((x) => x.what === "PROMOTED") ? <button className="btn sm" disabled={busy} onClick={() => void send("MODEL_BACK", {}, "The model before is in charge again.")}><RotateCcw size={13} />Go back to the one before</button> : undefined}>
      <div className="cols two">
        <div className="stack">{m.models.filter((x) => x.state !== "RETIRED").map((x) => { const [word, tone] = STATE[x.state] ?? [x.state, ""]; return <article key={x.id} className="level stack-2"><div className="row between wrap"><strong>{x.about.name ?? x.id}</strong><Chip tone={tone}>{word}</Chip></div><p className="small">{x.about.what}</p><details><summary>Model card</summary><dl className="small card-facts"><dt>Name</dt><dd className="num">{x.id}</dd><dt>Learned from</dt><dd>{x.about.learned}</dd><dt>Looks at</dt><dd>{x.about.inputs}</dd><dt>Limits</dt><dd>{x.about.limits}</dd><dt>Fingerprint</dt><dd className="num">{x.hash}</dd><dt>Since</dt><dd>{atShort(x.since_ts)}</dd></dl></details></article>; })}</div>
        <div className="stack">
          <h3>Is the challenger better?</h3>
          <Proof parts={[["Days side by side", d.days, m.need_days], ["Moments apart in time", d.separate, m.need_moments]]} />
          <p className="small">{d.lead === null ? "No finished forecast of both models yet." : d.low !== null && d.low > 0 ? "So far the challenger is clearly better." : d.high !== null && d.high < 0 ? "So far the challenger is clearly worse." : "So far nobody can tell which one is better."}</p>
          {challenger && <div className="row wrap"><button className="btn solid" disabled={busy || !d.ready} onClick={() => void send("PROMOTE_MODEL", { name: challenger.id }, "The challenger is in charge now.")}>Put the challenger in charge</button><button className="btn" disabled={busy} onClick={() => void send("DROP_CHALLENGER", {}, "The challenger was dropped.")}>Drop it</button></div>}
          {!d.ready && <p className="small muted">The button opens when both bars are full and the challenger is clearly better.</p>}
          {m.moves.length > 0 && <details><summary>What changed before</summary><ul className="small plain">{m.moves.map((x) => <li key={`${String(x.ts)}${x.model}${x.what}`}><span className="num faint">{atShort(x.ts)}</span> {x.model}: {MOVES[x.what] ?? x.what}. {x.why}</li>)}</ul></details>}
        </div>
      </div>
    </Panel>
  );
}

function Forward({ m }: { m: Models }) {
  const { send, busy } = useCommand();
  const i = m.idea;
  const row = (name: string, x: Models["idea"]["champion"]) => <tr><td>{name}</td><td className="right num">{x.trades}</td><td className="right num">{share(x.win_rate)}</td><td className="right">{x.mean_r === null ? "–" : <Result value={x.mean_r} text={r(x.mean_r)} />}</td><td className="right num">{x.factor === null ? "–" : price(x.factor, 2)}</td></tr>;
  return (
    <Panel title="One extra rule, tested forward" help="forward">
      <div className="stack">
        <p className="small">Smart breakout earned less while the market ran sideways. The extra rule stays out then. It is written down beside the idea from now on.</p>
        <div className="table-wrap"><table className="slim"><thead><tr><th /><th className="right">Trades</th><th className="right">Won</th><th className="right">Average</th><th className="right">Profit factor</th></tr></thead><tbody>{row("As it is", i.champion)}{row("Without sideways markets", i.challenger)}</tbody></table></div>
        <Proof parts={[["Days", i.days, i.need_days], ["Trades", i.challenger.trades, i.need_trades]]} />
        <Setting title="Use the extra rule" control={<Switch on={m.skip_range} disabled={busy || (!i.ready && !m.skip_range)} label="Use the extra rule" onChange={(skip_range) => void send("UPDATE_SETTINGS", { changes: { skip_range } })} />}>{i.ready ? "It has proven itself. The choice is yours." : "Opens when it has proven itself."}</Setting>
      </div>
    </Panel>
  );
}

const CASES = [["1", "Normal"], ["1.5", "One and a half"], ["2", "Double"]] as const;
function CostCases({ m }: { m: Models }) {
  const rows = Object.entries(m.costs);
  const most = Math.max(...rows.flatMap(([, x]) => Object.values(x).map((c) => Math.abs(c.mean_r))));
  return (
    <Panel title="If costs were higher" help="costcase" flush>
      <div className="table-wrap"><table className="slim pad"><thead><tr><th>Idea</th>{CASES.map(([k, name]) => <th key={k} className="right">{name}</th>)}<th className="right">Won, double costs</th></tr></thead><tbody>{rows.map(([id, x]) => <tr key={id}><td>{IDEA_NAMES[id] ?? id}</td>{CASES.map(([k]) => <td key={k} className="right" style={{ minWidth: 92 }}><Result value={x[k].mean_r} text={r(x[k].mean_r)} /><span className="mini" aria-hidden="true"><i className={x[k].mean_r < 0 ? "neg" : ""} style={{ width: `${(Math.abs(x[k].mean_r) / most) * 100}%` }} /></span></td>)}<td className="right num">{share(x["2"].win_rate)}</td></tr>)}</tbody></table></div>
      <p className="small muted board-note">Average result per trade for 1 at risk. At double costs none of the three good ideas is proven any more: the likely range of each then touches zero.</p>
    </Panel>
  );
}

function Refused({ m }: { m: Models }) {
  return (
    <Panel title="What the refused signals would have done" help="skipped" flush>
      {m.skipped.length === 0 ? <Empty>No signal has been refused yet.</Empty> : <div className="table-wrap"><table className="slim pad"><thead><tr><th>Reason</th><th className="right">Refused</th><th className="right">Finished</th><th className="right">Won</th><th className="right">Average</th></tr></thead><tbody>{m.skipped.map((x) => <tr key={x.blocker}><td>{x.text}</td><td className="right num">{x.seen}</td><td className="right num">{x.done}</td><td className="right num">{share(x.win_rate)}</td><td className="right">{x.mean_r === null ? "–" : <Result value={x.mean_r} text={r(x.mean_r)} />}</td></tr>)}</tbody></table></div>}
    </Panel>
  );
}

/** What is still being tested on live prices, beside the finished research. */
export function ForwardPanels() {
  const { data: m } = useModels();
  return m ? <><CostCases m={m} /><div className="cols two"><Forward m={m} /><Refused m={m} /></div></> : <Skeleton height={260} />;
}
