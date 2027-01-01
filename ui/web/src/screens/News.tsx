import { CalendarCheck, ExternalLink, Trash2 } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { Chip, DirectionIcon, Empty, Field, Note, Panel, Segmented, Skeleton } from "../design/components";
import { useCommand, useNews } from "../lib/api";
import { ago, atMinute, atShort, price, share } from "../lib/format";
import type { CalendarRow, Dir, HeadlineRow, News, NewsMarket, ToneSummary } from "../lib/types";

const dirOf = (x: number): Dir => (x > 0 ? "up" : x < 0 ? "down" : "none");
const WORDS: Record<ToneSummary["word"], string> = { UP: "Mostly good for the price", DOWN: "Mostly bad for the price", MIXED: "Mixed", UNKNOWN: "Too little to say" };
const day = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long" });

/** What the titles of the last day say, as a split bar and its most common reasons. */
export function Tone({ s, name }: { s: ToneSummary | null | undefined; name: string }) {
  if (!s || s.up + s.down === 0) return <div className="stack-2"><h3>{name}</h3><p className="small muted">No clear titles in the last day.</p></div>;
  return (
    <div className="stack-2">
      <div className="row between wrap"><h3>{name}</h3><span className="small">{WORDS[s.word]}</span></div>
      <div><div className="winloss" aria-hidden="true">{s.up > 0 && <i style={{ flexGrow: s.up }} />}{s.down > 0 && <b style={{ flexGrow: s.down }} />}</div>
        <div className="row between small"><span><strong className="num">{s.up}</strong> good</span><span className="faint">{s.silent} say nothing clear</span><span><strong className="num">{s.down}</strong> bad</span></div></div>
      {s.reasons.length > 0 && <ul className="small">{s.reasons.slice(0, 4).map((x) => <li key={x.text + String(x.side)} className="row"><DirectionIcon dir={dirOf(x.side)} /><span className="grow">{x.text}</span><span className="num faint">{x.count}</span></li>)}</ul>}
    </div>
  );
}

function Next({ n }: { n: News }) {
  const { next, block_minutes: m } = n;
  const left = next ? next.ts - n.now : 0;
  return (
    <Panel title="Next big news" help="calendar" actions={n.covered ? <Chip tone="ok">Calendar read</Chip> : <Chip tone="warn">Calendar missing</Chip>}>
      {!next ? <p className="muted">{n.covered ? "No more big US news this week. The next week shows up when it begins." : "Unknown, because the calendar could not be read."}</p> : <div className="stack-2">
        <div className="hero num">{left > 0 ? `in ${ago(left)}` : "now"}</div><p><strong>{next.name}</strong> <span className="muted">{atShort(next.ts)}</span></p>
        <p className="small muted">{next.blocking ? `New paper trades on live markets are stopped until ${m} minutes after it.` : `New paper trades stop ${m} minutes before and start again ${m} minutes after.`}</p></div>}
    </Panel>
  );
}

function Mood({ n }: { n: News }) {
  const now = n.mood.at(-1);
  return (
    <Panel title="Crypto mood" help="mood">
      {!now ? <p className="muted">{n.errors["mood"] ?? "Not read yet."}</p> : <div className="stack-2">
        <div className="row" style={{ alignItems: "baseline" }}><span className="hero num">{now[1]}</span><span>{now[2]}</span></div>
        <div className="bars30" role="img" aria-label={`The last ${n.mood.length} days, from ${n.mood[0]![1]} to ${now[1]}`}>{n.mood.map(([ts, v, w]) => <i key={ts} title={`${atShort(ts)}: ${v}, ${w}`} style={{ height: `${Math.max(4, v)}%` }} />)}</div>
        <p className="tiny faint">0 is fear, 100 is greed. The last {n.mood.length} days.</p></div>}
    </Panel>
  );
}

const IMPACT: Record<string, ["bad" | "warn" | "", string]> = { High: ["bad", "Big"], Medium: ["warn", "Middle"], Low: ["", "Small"], Holiday: ["", "Holiday"] };
function Calendar({ n }: { n: News }) {
  const [show, setShow] = useState<"gold" | "big" | "all">("gold");
  const rows = n.calendar.filter((x) => show === "all" || (show === "big" ? x.impact === "High" : x.country === "USD" && x.impact !== "Low"));
  const days = new Map<string, CalendarRow[]>();
  for (const x of rows) days.set(day.format(x.ts), [...(days.get(day.format(x.ts)) ?? []), x]);
  return (
    <Panel title="This week's economic news" help="calendar" flush actions={<Segmented label="Show" value={show} onChange={setShow} options={[["gold", "US news"], ["big", "Big only"], ["all", "All"]] as const} />}>
      {n.calendar.length === 0 ? <Empty>{n.on ? (n.errors["calendar"] ?? "The app is reading the calendar.") : "Reading news is switched off, or the app runs offline."}</Empty> : rows.length === 0 ? <Empty>Nothing of this kind this week.</Empty> : (
        <div className="table-wrap scroll-tall" tabIndex={0} role="region" aria-label="Calendar"><table>
          <thead><tr><th>Time</th><th>News</th><th>Size</th><th className="right">Expected</th><th className="right">Before</th><th className="right">Moves gold</th></tr></thead>
          {[...days].map(([name, list]) => (
            <tbody key={name}><tr className="day"><th colSpan={6} scope="colgroup">{name}</th></tr>
              {list.map((x) => <tr key={`${x.ts}${x.country}${x.name}`} className={x.ts < n.now ? "gone" : ""}><td className="num">{atMinute(x.ts)}</td><td><span className="faint">{x.country}</span> {x.name}{x.effect && <div className="tiny faint">{x.effect.what}</div>}</td><td><Chip tone={IMPACT[x.impact]?.[0] ?? ""}>{IMPACT[x.impact]?.[1] ?? x.impact}</Chip></td><td className="right num">{x.forecast || "–"}</td><td className="right num">{x.previous || "–"}</td><td className="right num">{x.effect ? <span title={`${price(x.effect.move_pct, 2)}% in half an hour, usually ${price(x.effect.usual_pct, 2)}%, from ${x.effect.n} releases`}>{price(x.effect.times, 1)}x</span> : "–"}</td></tr>)}
            </tbody>))}
        </table></div>)}
      <p className="small muted board-note">{n.measured}. 5x means gold moved five times as far as in the same half hour on other days. Which way it goes on after the first jump could not be predicted: 40% to 59%, close to a coin flip.</p>
    </Panel>
  );
}

function Headline({ h, now }: { h: HeadlineRow; now: number }) {
  return (
    <li className="headline">
      <DirectionIcon dir={dirOf(h.tone)} />
      <div><a href={h.link} target="_blank" rel="noopener noreferrer">{h.title}<ExternalLink size={12} aria-label="Opens the article" /></a>
        <p className="tiny faint">{h.source}, {ago(now - h.ts)} ago{h.guess && ". A guess about the future, not counted"}{h.reasons.length > 0 && `. Names ${h.reasons.map((x) => x.text).join(", ")}`}</p></div>
    </li>
  );
}

const SHOWN = 20;
function Headlines({ n }: { n: News }) {
  const [market, setMarket] = useState<NewsMarket>("gold");
  const [all, setAll] = useState(false);
  const rows = n.headlines[market] ?? [];
  return (
    <Panel title="Headlines" help="headlines" flush actions={<Segmented label="Market" value={market} onChange={setMarket} options={[["gold", "Gold"], ["crypto", "Crypto"]] as const} />}>
      {rows.length === 0 ? <Empty>{n.on ? (n.errors["headlines"] ?? "No headlines yet.") : "Reading news is switched off, or the app runs offline."}</Empty> : <ul className="list">{rows.slice(0, all ? undefined : SHOWN).map((h) => <Headline key={h.link} h={h} now={n.now} />)}</ul>}
      {rows.length > SHOWN && <div style={{ padding: 12 }}><button className="btn sm" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button></div>}
    </Panel>
  );
}

function OwnEvents({ n }: { n: News }) {
  const { send, busy } = useCommand();
  const [name, setName] = useState("");
  const [at, setAt] = useState("");
  const add = async (e: SubmitEvent) => {
    e.preventDefault();
    if ((await send("ADD_EVENT", { name, ts: new Date(at).getTime() }, "Event added.")).ok) { setName(""); setAt(""); }
  };
  return (
    <Panel title="Your own events" help="ownnews">
      <div className="stack">
        {n.own.length > 0 && <ul className="stack-2 small">{n.own.map((e) => <li key={e.id} className="row"><span className="num faint">{atShort(e.ts)}</span><span className="grow">{e.name}</span><button className="icon-btn" aria-label={`Remove ${e.name}`} onClick={() => void send("DELETE_EVENT", { id: e.id })}><Trash2 size={14} /></button></li>)}</ul>}
        <form className="stack-2" onSubmit={(e) => void add(e)}><Field label="Name"><input required maxLength={100} placeholder="A speech" value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="Your local time"><input required type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} /></Field><button className="btn" disabled={busy}>Add event</button></form>
      </div>
    </Panel>
  );
}

/** Shown only while the app could not read the calendar itself. */
export function ConfirmNews({ covered, confirmed }: { covered: boolean; confirmed: boolean }) {
  const { send, busy } = useCommand();
  if (covered) return null;
  if (confirmed) return <Note>You confirmed today's calendar yourself. The app keeps trying to read it.</Note>;
  return (
    <Note tone="warn"><div className="stack-2"><p>The app could not read the economic calendar, so new paper trades on live markets wait. Look at any economic calendar, add the big events under "Your own events", then confirm.</p>
      <button className="btn sm" style={{ justifySelf: "start" }} disabled={busy} onClick={() => void send("CONFIRM_NEWS", {}, "Confirmed for today.")}><CalendarCheck size={16} />I checked today's calendar</button></div></Note>
  );
}

export function NewsScreen() {
  const { data: n } = useNews();
  if (!n) return <div className="page"><header><h1>News</h1></header><Skeleton height={300} /></div>;
  const r = n.record;
  return (
    <div className="page">
      <header><h1>News</h1><span className="small faint">{n.headlines_ts ? `Headlines read ${ago(n.now - n.headlines_ts)} ago` : "Not read yet"}</span></header>
      <ConfirmNews covered={n.covered} confirmed={n.confirmed} />
      <div className="cols three"><Next n={n} /><Panel title="What the titles say" help="headlines"><div className="stack"><Tone s={n.summary.gold} name="Gold" /><Tone s={n.summary.crypto} name="Bitcoin and Ether" /></div></Panel><Mood n={n} /></div>
      <div className="cols main-side"><div className="stack"><Calendar n={n} /><Headlines n={n} /></div>
        <div className="stack"><OwnEvents n={n} />
          <Panel title="Does reading headlines help?"><div className="stack-2 small"><p>Tested on {r.headlines.toLocaleString("en-US")} gold titles from 2016 to 2026, against the gold price.</p><p>The mood of a day's titles matched <strong>that day</strong> in <strong className="num">{share(r.same_day)}</strong> of {r.days} days. So the app reads them well.</p><p>It matched <strong>the next day</strong> in only <strong className="num">{share(r.next_day)}</strong>. Always saying "up" gives {share(r.always_up)}. So titles explain what happened. They do not tell you what comes next, and the app never changes a score because of them.</p></div></Panel></div></div>
    </div>
  );
}
