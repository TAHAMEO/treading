import { useMemo, useState } from "react";
import { Footprint, Heatmap, Ladder, Tape, wallText } from "../charts/flow";
import { LineChart } from "../charts/line";
import { Chip, Panel, Segmented, Skeleton, Stat, StatusChip, Unavailable } from "../design/components";
import { useFlow, useLargeTraders, useLive } from "../lib/api";
import { amount, atClock, atShort, atUtcDay, percent, price, share, signed } from "../lib/format";
import type { Instrument, Overview, Status } from "../lib/types";
import { useInstrument } from "./shared";

const BUCKETS = [["1m", "1m"], ["5m", "5m"], ["15m", "15m"]] as const;
const compact = (v: number) => (v < 0 ? `\u2212${amount(-v)}` : amount(v));

function FlowBody({ inst }: { inst: Instrument }) {
  const [tf, setTf] = useState<"1m" | "5m" | "15m">("5m");
  const { live, tape, heat } = useLive(inst.symbol);
  const flow = useFlow(inst.symbol, tf).data;
  const traders = useLargeTraders(inst.is_gold).data;
  const has = (id: string) => inst.channels.find((c) => c.id === id);
  const bookOk = live?.book.status === "VERIFIED";
  const tradesState = flow?.status.trades;
  const tradesOk = tradesState?.status === "VERIFIED";
  const none = (s: { status: Status; text: string } | undefined, h: number) => (s ? <Unavailable status={s.status} text={s.text} /> : <Skeleton height={h} />);
  const delta = useMemo(() => [{ name: "Running delta", tone: "main" as const, points: flow?.running_delta ?? [] }], [flow?.running_delta]);
  const oi = useMemo(() => [{ name: "Open interest", tone: "main" as const, points: flow?.open_interest ?? [] }], [flow?.open_interest]);
  const weeks = useMemo(() => [{ name: "Funds, net contracts", tone: "main" as const, points: (traders?.weeks ?? []).map((w): [number, number] => [w[0], w[3]]) }], [traders?.weeks]);
  const liq = flow?.liquidations ?? [];
  const unsupported = has("book")?.status === "NOT_SUPPORTED_FOR_INSTRUMENT" && has("trades")?.status === "NOT_SUPPORTED_FOR_INSTRUMENT";
  if (unsupported) return (
    <div className="page"><header><h1>Order flow</h1></header>
      <Panel title={inst.name}><Unavailable status="NOT_SUPPORTED_FOR_INSTRUMENT" text={has("book")?.text ?? ""}><p className="small faint">For real gold order flow, choose the gold futures market at the top. It is a different market whose price moves closely with yours.</p></Unavailable></Panel></div>
  );
  return (
    <div className="page">
      <header><h1>Order flow</h1><div className="row">{inst.simulated && <Chip tone="lab">Practice data</Chip>}<span className="small faint">{inst.source}</span></div></header>
      <div className="cols main-side">
        <div className="stack">
          <Panel title="Waiting orders over time" help="heatmap" flush actions={<><div className="legend"><span><i style={{ background: "rgba(var(--heat),0.2)" }} />Few</span><span><i style={{ background: "rgba(var(--heat),0.9)" }} />Many</span></div>{live && <StatusChip status={live.book.status} text={live.book.text} />}</>}>
            {bookOk && heat.length > 3 ? <Heatmap rows={heat} decimals={inst.decimals} height={320} liquidations={liq} /> : bookOk ? <Skeleton height={320}>Collecting the first moments</Skeleton> : none(live?.book, 320)}
          </Panel>
          <Panel title="Buying and selling inside each candle" help="footprint" flush actions={<><div className="legend"><span><i style={{ background: "var(--down)" }} />Sold</span><span><i style={{ background: "var(--up)" }} />Bought</span></div><Segmented label="Candle size" value={tf} options={BUCKETS} onChange={setTf} /></>}>
            {tradesOk && flow ? <Footprint bars={flow.footprint} bucket={flow.bucket} decimals={inst.decimals} height={340} /> : none(tradesState, 340)}
          </Panel>
          <div className="cols two">
            <Panel title="Running delta" help="delta" flush actions={flow?.started_ts ? <span className="tiny faint">since {atClock(flow.started_ts)}</span> : undefined}>
              {tradesOk && delta[0]!.points.length > 1 ? <LineChart series={delta} height={190} format={compact} label="Running delta" zero /> : none(tradesState, 190)}
            </Panel>
            <Panel title="Open interest" help="oi" flush>
              {flow?.status.open_interest.status === "VERIFIED" && oi[0]!.points.length > 1 ? <LineChart series={oi} height={190} format={compact} label="Open interest" /> : none(flow?.status.open_interest, 190)}
            </Panel>
          </div>
          {inst.is_gold && <Panel title="How large funds are positioned" help="traders" flush actions={traders?.weeks.length ? <span className="tiny faint">week of {atUtcDay(traders.weeks.at(-1)![0])}</span> : undefined}>
            {traders?.weeks.length ? <><LineChart series={weeks} height={190} format={compact} label="Net fund positions in COMEX gold" zero />{traders.rank !== null && <p className="small muted" style={{ padding: "10px 16px 14px" }}>Higher than {share(traders.rank)} of the weeks shown. Extremes can last for months.</p>}</> : <Unavailable status="NOT_CONNECTED" text={traders?.error || "The weekly report has not been loaded yet."} />}
          </Panel>}
        </div>
        <div className="stack">
          <Panel title="Order book" help="ladder" flush>{live && bookOk ? <div style={{ padding: "8px 0" }}><Ladder book={live.book} decimals={inst.decimals} /></div> : none(live?.book, 560)}
            {live && bookOk && <div style={{ padding: "12px 16px", borderTop: "1px solid var(--line)" }}><h3>Large displayed orders</h3>{live.book.walls.length ? <ul className="small muted stack-2" style={{ marginTop: 6 }}>{live.book.walls.slice(0, 4).map((w) => <li key={`${w.side}${w.price}`}>{wallText(w, inst.decimals)}</li>)}</ul> : <p className="small muted">None near the price.</p>}</div>}
          </Panel>
          <Panel title="Funding and forced closes" help="liquidations">
            <dl className="stats"><Stat label="Funding rate"><span className="num">{percent(flow?.funding_rate, 4)}</span></Stat><Stat label="Next payment"><span className="num" style={{ fontSize: 15 }}>{atShort(flow?.funding_next_ts)}</span></Stat></dl>
            {flow?.status.liquidations.status === "VERIFIED" ? (liq.length ? <ul className="small stack-2" style={{ marginTop: 14 }}>{[...liq].reverse().slice(0, 6).map(([t, p, q, long]) => <li key={`${t}${p}${q}`} className="row between"><span className="faint num">{atShort(t)}</span><span>{long ? "Buyer closed" : "Seller closed"}</span><span className="num">{amount(q)} at {price(p, inst.decimals)}</span></li>)}</ul> : <p className="small muted" style={{ marginTop: 12 }}>None reported recently.</p>) : <p className="small muted" style={{ marginTop: 12 }}>{flow?.status.liquidations.text}</p>}
          </Panel>
          <Panel title="Trades" help="tape" flush>{tradesOk ? <div style={{ padding: "8px 0" }}><Tape trades={tape} decimals={inst.decimals} large={flow?.large_from ?? null} />{flow?.large_from != null && <p className="tiny faint" style={{ padding: "8px 16px 0" }}>Tinted rows are among the largest 1%, from {signed(flow.large_from).replace("+", "")} up.</p>}</div> : none(tradesState, 400)}</Panel>
        </div>
      </div>
    </div>
  );
}

export function FlowScreen({ o }: { o: Overview }) {
  const inst = useInstrument(o);
  return <FlowBody key={inst.symbol} inst={inst} />;
}
