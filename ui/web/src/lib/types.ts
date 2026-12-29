export type Status = "VERIFIED" | "COLLECTING" | "STALE" | "INVALID" | "NOT_CONNECTED" | "NOT_SUPPORTED_FOR_INSTRUMENT";
export type Side = "long" | "short";
export type Dir = "up" | "down" | "none";
export type Timeframe = "1m" | "5m" | "15m" | "1h" | "4h" | "1d";
export type BarRow = [ts: number, open: number, high: number, low: number, close: number, volume: number, closed: boolean];
export type TradeRow = [id: number, ts: number, price: number, qty: number, buy: boolean];
export type Level = [price: number, size: number];
export type HeatRow = [ts: number, mid: number, bids: Level[], asks: Level[]];

export interface Forecast { for_day: number; typical_pct: number; wide_pct: number; scored_days: number; error: number; naive_error: number; inside_wide: number | null; better_than_naive: boolean; so_far_pct: number; bars_seen: number }
export interface Channel { id: string; name: string; status: Status; text: string }
export interface Instrument {
  symbol: string; name: string; note: string; source: string; kind: string; unit: string; decimals: number; simulated: boolean; is_gold: boolean; is_crypto: boolean;
  volume_name: string; contract_size: string; message: string; bid: string | null; ask: string | null; quote_ts: number | null; change_24h: number | null;
  channels: Channel[]; closes: number[]; forecast: Forecast | null; market_open: boolean; costs: { name: string; fee_bps: string; slippage: string; assumed_spread: string; holding_bps_per_8h: string };
}
export interface Settings {
  risk_per_trade_pct: string; max_daily_loss_pct: string; max_open_risk_pct: string; max_open_trades: number; max_cost_share_pct: string; max_leverage: string; news_block_minutes: number;
  kill_switch: boolean; auto_paper: boolean; crypto_paper_trading: boolean; record_market_data: boolean; news_checked_day: string; mt5_enabled: boolean; mt5_login: number | null; mt5_server: string; mt5_symbol: string;
}
export interface Account { balance: string; floating: string; equity: string; day_start: string; open_risk: string; open_trades: string }
export interface Notice { id: string; ts: number; kind: string; text: string }
export interface Job { running: boolean; text: string; error: string }
export interface AlertRow { id: number; symbol: string; above: number; price: string; created_ts: number; fired_ts: number | null }
export interface NewsEvent { id: number; ts: number; name: string }
export interface Overview {
  now: number; version: string; settings: Settings; instruments: Instrument[]; accounts: { PAPER: Account; PRACTICE: Account }; setups: number; system_errors: string[]; sessions: string[];
  gold_open: boolean; news_checked: boolean; events: NewsEvent[]; alerts: AlertRow[]; job: Job; notices: Notice[]; online: boolean;
}
export interface StructureEvent { kind: string; direction: Dir; event_ts: number; confirm_ts: number; price: number; low: number | null; high: number | null; ended_ts: number | null }
export interface ChartData {
  symbol: string; timeframe: Timeframe; step: number; status: Status; text: string; bars: BarRow[]; line_ts?: number[]; lines: Record<string, (number | null)[]>;
  events: StructureEvent[]; profile: { prices: number[]; volumes: number[]; poc: number; value_low: number; value_high: number } | null; vwap: number | null; state: string | null;
}
export interface Wall { side: "bid" | "ask"; price: number; size: number; age_ms: number }
export interface Live {
  symbol: string; now: number; bid: string | null; ask: string | null; quote_ts: number | null;
  book: { status: Status; text: string; state: string; gaps: number; bids: Level[]; asks: Level[]; imbalance: number | null; walls: Wall[] };
  trades: TradeRow[]; minute: BarRow[]; heat: HeatRow[]; notices: Notice[];
}
export interface FootBar { ts: number; buy: number; sell: number; levels: [price: number, buy: number, sell: number][]; open: number | null; close: number | null }
export interface Flow {
  status: Record<"trades" | "open_interest" | "funding" | "liquidations", { status: Status; text: string }>; bucket: number; started_ts: number | null; footprint: FootBar[];
  running_delta: [number, number][]; large_from: number | null; large: TradeRow[]; open_interest: [number, number][]; funding_rate: number | null; funding_next_ts: number | null;
  liquidations: [ts: number, price: number, qty: number, long: boolean][];
}
export interface Reading { id: string; group: string; name: string; availability: Status; text: string; direction: Dir; value: number | null; source: string; as_of: number | null }
export interface Groups { up: string[]; down: string[]; none: string[]; missing: string[] }
export interface Evidence { symbol: string; timeframe: Timeframe; groups: Groups; readings: Reading[] }
export interface Check { order: number; code: string; name: string; passed: boolean; message: string }
export type ResearchVerdict = "PASSED" | "NOT_PROVEN" | "TOO_FEW_TRADES" | "NOT_TESTED";
export interface Setup {
  id: string; symbol: string; timeframe: Timeframe; strategy: string; side: Side; created_ts: number; expires_ts: number; entry: number; stop: number; target: number | null; trail: number; reason: string; long_check: LongResult | null; taken: boolean;
  strategy_name: string; idea: string; instrument: string; decimals: number; simulated: boolean; volume_name: string; verdict: "ELIGIBLE" | "BLOCKED"; primary: Check | null; checks: Check[]; live_entry: string | null;
  size: { volume: string; risk_budget: string; loss_at_stop: string; cost_at_stop: string; notional: string } | null; research: ResearchVerdict; groups: Groups; readings: Reading[];
}
export interface Idea { id: string; name: string; idea: string; filter: string; timeframes: Timeframe[] }
export interface Score { trades: number; wins: number; losses: number; win_rate: number | null; average_win: number | null; average_loss: number | null; mean_r: number | null; total_r: number }
export interface LongSummary { trades: number; win_rate: number; mean_r: number; low: number; high: number; profit_factor: number; average_win: number; average_loss: number; worst_drop_r: number }
export interface LongResult { all: LongSummary; groups: Record<string, LongSummary>; markets_up: number; markets: number; years: [year: number, mean: number, trades: number][] }
export interface LongCheck { made: string; until: string; ideas: Record<string, LongResult> }
export interface PlanLevel { side: Side; price: number; stop: number; target: number | null }
export interface PlanTrade { side: Side; from: number; to: number; entry: number; exit: number; stop: number; r: number; reason: string }
export interface PlanIdea { id: string; name: string; idea: string; timeframes: Timeframe[]; research: ResearchVerdict }
export type PlanFit = PlanIdea & { fits: true; text: string; levels: PlanLevel[]; signal: boolean; running: PlanTrade | null; trades: PlanTrade[]; score: Score; since: number; long_check: LongResult | null; auto: boolean };
export interface Plan { symbol: string; timeframe: Timeframe; ideas: (PlanFit | (PlanIdea & { fits: false }))[] }
export interface Setups { setups: Setup[]; strategies: Idea[] }
export interface OpenTrade { id: number; symbol: string; name: string; strategy: string; timeframe: string; side: Side; volume: string; volume_name: string; entry: string; stop: string; target: string | null; trail: number; risk: string; opened_ts: number; decimals: number; note: string; reason: string; price: string | null; floating: string | null }
export interface ClosedTrade { id: number; symbol: string; name: string; strategy: string; timeframe: string; side: Side; volume: string; entry: string; exit: string; opened_ts: number; closed_ts: number; exit_reason: string; gross: string; costs: string; net: string; r: number; note: string; reason: string; decimals: number }
export interface Paper {
  ledger: "PAPER" | "PRACTICE";
  account: Account; open: OpenTrade[]; closed: ClosedTrade[]; curve: [number, string][];
  stats: { closed: number; net: string; win_rate: number | null; average_win: string | null; average_loss: string | null; average_r: number | null; costs: string };
}
export interface Entry { id: number; seq: number; kind: string; amount: string; ts: number; note: string; meta: Record<string, string>; reversed: boolean; hash: string }
export interface Records { holdings: { asset: string; quantity: string; cost: string; average_price: string; value: string | null; gain: string | null }[]; ledgers: Record<string, { balance: string; intact: boolean; count: number; entries: Entry[] }> }
export interface Summary { trades: number; mean_r: number | null; low: number | null; high: number | null; win_rate: number | null; profit_factor: number | null; worst_drop_r: number; total_r: number; sharpe: number | null }
export type RunName = "idea" | "without_filter" | "simple_breakout" | "coin_flip";
export interface DataCheck { bars: number; first_ts: number; last_ts: number; missing: number; broken: number; jumps: number; fingerprint: string; usable: boolean; summary: string }
export interface Study {
  id: number; ts: number; symbol: string; cost_symbol: string; strategy: string; timeframe: string; costs: string; verdict: ResearchVerdict; tests: { id: string; text: string; passed: boolean }[];
  table: Record<RunName, Summary>; before_costs: Summary; chance_real: number | null; trials: number; unseen_from: number; unseen_to: number; curves: Record<RunName, [number, number][]>; data: DataCheck;
}
/** One line per finished test. The full test is loaded only when it is opened. */
export interface StudyLine { id: number; ts: number; symbol: string; cost_symbol: string; strategy: string; timeframe: string; verdict: ResearchVerdict; chance_real: number | null; trades: number; mean_r: number | null; low: number | null; high: number | null }
export interface Research { data: { symbol: string; name: string; bars: number; first_ts: number | null; last_ts: number | null }[]; results: StudyLine[]; strategies: Idea[]; trials: number; job: Job; long_check: LongCheck }
export interface LargeTraders { error: string; rank: number | null; weeks: [ts: number, long: number, short: number, net: number, oi: number][] }
export interface Diagnostics {
  now: number; version: string; system: string; python: string; uptime_ms: number; loop_ms: number; system_errors: string[]; tasks: { name: string; running: boolean }[];
  feeds: { symbol: string; name: string; connected: boolean; message: string; book: string; gaps: number; trades: number; quote_age_ms: number | null }[];
  recording: { files: number; bytes: number; problem: string }; database_bytes: number; crashes: string[]; log: { ts: number; level: string; where: string; msg: string }[];
}
