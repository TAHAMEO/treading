import { CornerDownLeft, FileText, MessageCircleQuestion } from "lucide-react";
import { motion } from "motion/react";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { Chip, Empty, Field, Note, Panel, Skeleton } from "../design/components";
import { time } from "../design/motion";
import { post, useCommand, useHealth } from "../lib/api";
import { ago, atShort } from "../lib/format";
import { type Screen, useUi } from "../lib/store";
import type { Answered, Overview } from "../lib/types";

const EXAMPLES = {
  en: ["Why wait right now?", "What is the record of the forecasts?", "What was my most expensive mistake?", "What if the spread doubles?", "Can 20 dollars become 100 in a day?"],
  ur: ["Abhi WAIT kyun hai?", "Is forecast ka record kya hai?", "Meri sab se mehngi ghalti kya thi?", "Agar spread double ho jaye to result kya hoga?", "Kya 20 dollar ek din mein 100 ban sakte hain?"],
};
const KEEP = 20;

function Reply({ a }: { a: Answered }) {
  const go = useUi((s) => s.go);
  return (
    <motion.li className="reply" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={time.standard}>
      <p className="question" translate="no">{a.question}</p>
      <div className="stack-2">{a.lines.map((x, i) => <p key={i} translate="no">{x}</p>)}</div>
      {a.note && <p className="small muted">{a.note}</p>}
      {a.cards.length > 0 && <ul className="sources" aria-label="Where this comes from">{a.cards.map((c) => <li key={c.title}><button className="source" onClick={() => go(c.screen as Screen)}><span className="row"><FileText size={14} aria-hidden="true" /><strong>{c.title}</strong></span><span className="tiny muted">{c.source}, {atShort(c.ts)}</span></button><details><summary>The facts</summary><ul className="small plain">{c.facts.map((f, i) => <li key={i}>{f}</li>)}</ul></details></li>)}</ul>}
      <p className="tiny faint">{a.worded_by ? `Worded by ${a.worded_by} on this computer in ${String(a.seconds)} seconds. ` : "Ready sentences filled with your records. "}{a.shared}</p>
    </motion.li>
  );
}

function Helpers({ o }: { o: Overview }) {
  const { data: h } = useHealth();
  const { send, busy } = useCommand();
  const go = useUi((s) => s.go);
  if (!h) return <Skeleton height={220} />;
  return (
    <div className="stack">
      <Panel title="On this computer" help="localai" actions={h.local.length ? <Chip tone="ok">Ollama found</Chip> : <Chip>Not installed</Chip>}>
        <div className="stack-2 small">
          {h.local.length ? <Field label="Who words the answers"><select value={o.settings.local_model} disabled={busy} onChange={(e) => void send("UPDATE_SETTINGS", { changes: { local_model: e.target.value } })}><option value="">Ready sentences (fastest)</option>{h.local.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}</select></Field>
            : <><p>Answers work without it. A free language model on this computer can word them more freely.</p>{h.advice && <><p className="muted">Fits this computer: {h.advice.name}, {h.advice.size}, licence {h.advice.licence}. The app never downloads it by itself.</p><p>1. Install Ollama from <a href={h.advice.site} target="_blank" rel="noopener noreferrer">ollama.com/download</a></p><p>2. Then run:</p><pre tabIndex={0}>{h.advice.command}</pre></>}</>}
          <p className="muted">It gets only the facts of the answer. If it writes a number that is not in them, its text is thrown away.</p>
        </div>
      </Panel>
      <Panel title="Claude" help="claude" actions={<button className="btn sm" onClick={() => go("connections")}>Set up</button>}>
        <div className="stack-2 small"><p>{h.claude_ts ? `Last read ${ago(o.now - h.claude_ts)} ago.` : "Has not read anything since the app started."}</p><p className="muted">Through your own Claude app. It can read and explain, never trade. What you ask there is sent to Claude.</p></div>
      </Panel>
    </div>
  );
}

export function AskScreen({ o }: { o: Overview }) {
  const { asked, set } = useUi();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const first = useRef(asked.length);
  useEffect(() => { if (asked.length !== first.current) end.current?.scrollIntoView({ block: "end" }); }, [asked.length]);
  const ask = async (question: string) => {
    if (!question.trim() || busy) return;
    setBusy(true);
    setError("");
    const a = await post("ask", { question });
    setBusy(false);
    if (a.error !== undefined) return setError(a.error);
    set({ asked: [...useUi.getState().asked, { ...(a as unknown as Answered), question }].slice(-KEEP) });
    setText("");
  };
  const submit = (e: SubmitEvent) => { e.preventDefault(); void ask(text); };
  return (
    <div className="page">
      <header><h1>Ask</h1>{asked.length > 0 && <button className="btn sm" onClick={() => set({ asked: [] })}>Clear</button>}</header>
      <div className="cols main-side">
        <Panel title="Ask about your own records" help="ask">
          <div className="stack">
            {asked.length === 0 && <Empty><MessageCircleQuestion size={28} aria-hidden="true" /><p>Ask in English or Roman Urdu. Every answer shows where it comes from.</p></Empty>}
            {asked.length > 0 && <ol className="talk">{asked.map((a) => <Reply key={`${String(a.ts)}${a.question}`} a={a} />)}</ol>}
            <div className="row wrap" role="group" aria-label="Examples">{EXAMPLES[o.settings.language].map((x) => <button key={x} className="btn sm pill" translate="no" disabled={busy} onClick={() => void ask(x)}>{x}</button>)}</div>
            {error && <Note tone="bad">{error}</Note>}
            <form className="row" onSubmit={submit}><div className="grow field"><input aria-label="Your question" maxLength={300} placeholder="Your question" value={text} onChange={(e) => setText(e.target.value)} /></div><button className="btn solid" disabled={busy || !text.trim()}><CornerDownLeft size={15} />{busy ? "Thinking" : "Ask"}</button></form>
            <div ref={end} />
          </div>
        </Panel>
        <Helpers o={o} />
      </div>
    </div>
  );
}
