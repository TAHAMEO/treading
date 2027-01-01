import { ArrowRight, CandlestickChart, Check, Hourglass, MessageCircleQuestion } from "lucide-react";
import { motion } from "motion/react";
import { Chip, LiveNumber, Panel, Skeleton } from "../design/components";
import { spring } from "../design/motion";
import { useToday } from "../lib/api";
import { money, price, r, share } from "../lib/format";
import { useUi } from "../lib/store";
import type { MarketNow, SetupNow, Timeframe, Today, Wait } from "../lib/types";
import { SideWord } from "./Setups";

const KIND: Record<string, string> = { trend: "In a trend", breakout: "Quiet, may break out", range: "Sideways", stressed: "Wild", unknown: "No clear pattern" };
const NEAR = 0.5;

/** Price between the level it must close below and the level it must close above. The nearer the dot is to an end, the nearer a signal. */
function Road({ m, tf, go }: { m: MarketNow; tf: string; go: () => void }) {
  const of = (side: Wait["side"]) => m.waits.find((w) => w.timeframe === tf && w.side === side);
  const low = of("short"), high = of("long");
  if (!low || !high || m.price === null) return null;
  const at = Math.max(0, Math.min(1, (m.price - low.price) / (high.price - low.price || 1)));
  const away = (w: Wait) => Math.abs(w.away_pct ?? 0);
  const past = m.price <= low.price ? "below" : m.price >= high.price ? "above" : null;
  const nearest = away(low) < away(high) ? low : high;
  const text = past ? `Now ${past} the line. It counts only if the candle closes there.` : `${price(away(nearest), 2)}% to the ${nearest.side === "long" ? "buy" : "sell"} line`;
  return (
    <button className="road" onClick={go} aria-label={`${m.name}, ${tf} candles: ${text}`}>
      <span className="row between tiny"><span className="num down">{price(low.price, m.decimals)}</span><span className={past || away(nearest) < NEAR ? "near" : "faint"}>{text}</span><span className="num up">{price(high.price, m.decimals)}</span></span>
      <span className="track" aria-hidden="true"><motion.i animate={{ left: `${at * 100}%` }} transition={spring.gentle} className={past || away(nearest) < NEAR ? "hot" : ""} /></span>
      <span className="tiny faint">{tf} candles</span>
    </button>
  );
}

function MarketLine({ m }: { m: MarketNow }) {
  const { set, go } = useUi();
  const show = (timeframe: string) => () => { set({ symbol: m.symbol, timeframe: timeframe as Timeframe, indicatorOn: false }); go("chart"); };
  const frames = [...new Set(m.waits.map((w) => w.timeframe))];
  return (
    <li className="now-market">
      <div className="row between"><strong>{m.name}</strong><LiveNumber value={m.price} text={price(m.price, m.decimals)} /></div>
      <div className="row wrap small"><Chip tone={m.live ? "ok" : "warn"} title={m.message}>{m.live ? "Live" : "No live price"}</Chip><span className="muted">{!m.open ? "The main market is closed" : KIND[m.kind] ?? m.kind}</span></div>
      {frames.map((tf) => <Road key={tf} m={m} tf={tf} go={show(tf)} />)}
      {!frames.length && m.live && <p className="small muted">A trade is open here, or a signal is being checked.</p>}
    </li>
  );
}

function Best({ s }: { s: SetupNow }) {
  const { set, go } = useUi();
  const show = () => { set({ symbol: s.symbol, timeframe: s.timeframe, idea: s.strategy, indicatorOn: false }); go("chart"); };
  return (
    <div className="stack-2">
      <p><SideWord side={s.side} /> <strong>{s.market}</strong>, {s.timeframe}. {s.strategy_name}.</p>
      <dl className="stats"><div className="stat"><dt>Entry, about</dt><dd className="num">{price(s.entry, s.decimals)}</dd></div><div className="stat"><dt>Stop</dt><dd className="num">{price(s.stop, s.decimals)}</dd></div>{s.target !== null && <div className="stat"><dt>Target</dt><dd className="num">{price(s.target, s.decimals)}</dd></div>}<div className="stat"><dt>Average in the long check</dt><dd className="num">{r(s.expected.mean_r)}</dd></div></dl>
      <p className="small muted">This idea won {share(s.expected.win_rate)} of {s.expected.trades.toLocaleString("en-US")} past trades of this kind and needs {share(s.expected.needed)} to break even. That is not the chance of this one trade.</p>
      <div className="row wrap"><button className="btn solid" onClick={() => go("setups")}>See all checks<ArrowRight size={14} /></button><button className="btn" onClick={show}><CandlestickChart size={14} />Show on the chart</button></div>
    </div>
  );
}

/** The one question of the day: is there something to do, or not, and what would change that. */
function Answer({ t }: { t: Today }) {
  const go = useUi((s) => s.go);
  const look = t.action === "LOOK";
  return (
    <div className="now-answer">
      <div className={`lamp ${look ? "on" : ""}`} aria-hidden="true">{look ? <Check size={30} /> : <Hourglass size={28} />}</div>
      <div className="stack-2">
        <p className="now-word">{look ? "LOOK" : "WAIT"}</p>
        {t.best ? <Best s={t.best} /> : <>
          <div><h3>Why</h3><ul className="plain">{t.reasons.map((x) => <li key={x}>{x}</li>)}</ul></div>
          <div><h3>What has to happen next</h3><ul className="plain">{t.next.map((x) => <li key={x}>{x}</li>)}</ul></div>
          <p className="small muted">Waiting is a decision too. Most hours have no good trade.</p></>}
        {t.review && <p className="small"><Chip tone="warn">Time for a look back</Chip> The account is {price(t.fall_pct, 1)}% below its best. Look at the last trades before the next one.</p>}
        <button className="btn sm" style={{ justifySelf: "start" }} onClick={() => go("ask")}><MessageCircleQuestion size={14} />Ask about this</button>
      </div>
    </div>
  );
}

export function NowPanel() {
  const { data: t } = useToday();
  return (
    <Panel title="Right now" help="now" actions={t && Number(t.account.equity) > 0 ? <span className="small muted">Paper account <span className="num">{money(t.account.equity)}</span> USD</span> : undefined}>
      {!t ? <Skeleton height={260} /> : <div className="now"><Answer t={t} /><ul className="now-markets" aria-label="Markets">{t.markets.map((m) => <MarketLine key={m.symbol} m={m} />)}</ul></div>}
    </Panel>
  );
}
