export type Status = "VERIFIED" | "COLLECTING" | "STALE" | "INVALID" | "NOT_CONNECTED" | "NOT_SUPPORTED_FOR_INSTRUMENT";
export type Side = "long" | "short";
export type Dir = "up" | "down" | "none";
export type Timeframe = "1m" | "5m" | "10m" | "15m" | "30m" | "1h" | "2h" | "3h" | "4h" | "1d";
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
  risk_per_trade_pct: string; max_daily_loss_pct: string; max_weekly_loss_pct: string; max_open_risk_pct: string; max_open_trades: number; max_drawdown_pct: string; drawdown_from_ts: number; one_per_group: boolean; auto_idea: "smart_breakout" | "trend_follow" | "high_win_rate"; read_news: boolean; gold_costs: "okx" | "broker"; max_cost_share_pct: string; max_leverage: string; news_block_minutes: number;
  kill_switch: boolean; auto_paper: boolean; crypto_paper_trading: boolean; record_market_data: boolean; news_checked_day: string; mt5_enabled: boolean; mt5_login: number | null; mt5_server: string; mt5_symbol: string;
  language: "en" | "ur"; setup_done: boolean; simple_view: boolean; watchlist: string[]; desktop_notices: boolean; skip_range: boolean; jobs_paused: boolean; challenge_on: boolean; challenge_risk_pct: string; local_model: string; max_group_risk_pct: string;
}
export interface Account { balance: string; floating: string; equity: string; day_start: string; week_start: string; peak: string; open_risk: string; open_trades: string }
export interface Notice { id: string; ts: number; kind: string; text: string }
export interface Job { running: boolean; text: string; error: string }
export interface AlertRow { id: number; symbol: string; above: number; price: string; created_ts: number; fired_ts: number | null }
export interface NewsEvent { id: number; ts: number; name: string }
export interface Overview {
  now: number; version: string; settings: Settings; instruments: Instrument[]; accounts: { PAPER: Account; PRACTICE: Account }; setups: number; system_errors: string[]; sessions: string[];
  gold_open: boolean; news_checked: boolean; news_by_app: boolean; next_news: { ts: number; name: string } | null; events: NewsEvent[]; alerts: AlertRow[]; job: Job; notices: Notice[]; online: boolean;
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
  id: string; symbol: string; timeframe: Timeframe; strategy: string; side: Side; created_ts: number; expires_ts: number; entry: number; stop: number; target: number | null; trail: number; half: number; half_price: number | null; score: number | null; reason: string; long_check: LongResult | null; taken: boolean; late: boolean;
  strategy_name: string; idea: string; instrument: string; decimals: number; simulated: boolean; volume_name: string; verdict: "ELIGIBLE" | "BLOCKED"; primary: Check | null; checks: Check[]; live_entry: string | null;
  size: { volume: string; risk_budget: string; loss_at_stop: string; cost_at_stop: string; notional: string } | null; research: ResearchVerdict; groups: Groups; readings: Reading[];
}
export interface Idea { id: string; name: string; idea: string; filter: string; timeframes: Timeframe[] }
export interface Score { trades: number; wins: number; losses: number; win_rate: number | null; average_win: number | null; average_loss: number | null; mean_r: number | null; total_r: number }
export interface Part { trades: number; win_rate: number; mean_r: number }
export interface LongSummary extends Part { low: number; high: number; profit_factor: number; average_win: number; average_loss: number; worst_drop_r: number; losing_run: number }
export type CostGroup = "gold_broker" | "gold_okx" | "crypto";
export interface LongResult {
  all: LongSummary; without_filter: LongSummary; filter: string; groups: Record<CostGroup, LongSummary>; sides: Record<Side, Part>; timeframes: Record<string, Part>; years: (Part & { year: number })[]; per_year: number;
  /** Which part speaks for the market on screen. Missing in the table of all ideas. */
  group?: CostGroup;
}
export interface LongCheck { made: string; until: string; ideas: Record<string, LongResult> }
export interface PlanLevel { side: Side; price: number; stop: number; target: number | null; half: number | null }
export interface PlanTrade { side: Side; from: number; to: number; entry: number; exit: number; stop: number; r: number; reason: string; half_ts: number | null }
/** The newest breakout and what the scorer said about it. */
export interface LastBreak { ts: number; side: Side; score: number; needed: number; liked: boolean; price: number; reasons: { text: string; helps: boolean }[] }
export interface PlanIdea { id: string; name: string; idea: string; timeframes: Timeframe[]; research: ResearchVerdict }
export type PlanFit = PlanIdea & { fits: true; text: string; levels: PlanLevel[]; signal: boolean; running: PlanTrade | null; trades: PlanTrade[]; score: Score; since: number | null; long_check: LongResult; last_break: LastBreak | null; auto: boolean };
export interface Plan { symbol: string; timeframe: Timeframe; ideas: (PlanFit | (PlanIdea & { fits: false }))[] }
export type IndicatorVerdict = "EARNED" | "LOST" | "UNCLEAR" | "TOO_FEW";
export interface IndicatorCell { trades: number; win_rate: number | null; mean_r: number | null; low: number | null; high: number | null; before_costs: number | null; verdict: IndicatorVerdict }
export interface IndicatorAbout { id: string; name: string; kind: string; what: string; signal: string }
export interface IndicatorRow extends IndicatorAbout { now: { side: Side; bars_ago: number; ts: number; price: number } | null; score: Score; trades: PlanTrade[] }
export interface Indicators {
  symbol: string; timeframe: Timeframe; group: "gold" | "crypto"; since: number | null; costs: string; rows: IndicatorRow[]; about: IndicatorAbout[];
  check: { made: string; times: Timeframe[]; markets: Record<"gold" | "crypto", { from_ts: number; to_ts: number; table: Record<string, Record<string, IndicatorCell>> }> };
}
/** The lines of one indicator. With `levels` it gets its own strip below the candles. */
export interface IndicatorLines { symbol: string; timeframe: Timeframe; id: string; levels: number[] | null; ts: number[]; lines: Record<string, (number | null)[]> }
export interface Frame {
  timeframe: Timeframe; status: Status; text: string; ready: boolean; trend: -1 | 0 | 1; buys?: number; sells?: number; move?: number | null; place?: number | null; high?: number; low?: number;
  restless?: number | null; cost?: number | null; closed_ts?: number; last_break: LastBreak | null;
}
export interface Frames { symbol: string; frames: Frame[]; agreement: { up: number; down: number; all: number } }
/** `fan` holds five lines: the 5, 25, 50, 75 and 95 in 100 marks after each number of trades in `points`. */
export interface Expect {
  idea: string; risk_pct: number; trades: number; years: number; drawn_from: number; typical: number; bad: number; good: number; losing_year: number; fall: number; bad_fall: number; losing_run: number; bad_losing_run: number;
  points: number[]; fan: number[][];
}
export interface Setups { setups: Setup[]; strategies: Idea[] }
export interface OpenTrade { id: number; symbol: string; name: string; strategy: string; timeframe: string; side: Side; volume: string; volume_name: string; entry: string; stop: string; target: string | null; trail: number; half: string | null; half_ts: number; banked_gross: string; banked_costs: string; open_risk: string; score: number | null; risk: string; opened_ts: number; decimals: number; note: string; reason: string; price: string | null; floating: string | null }
export interface ClosedTrade { id: number; symbol: string; name: string; strategy: string; timeframe: string; side: Side; volume: string; entry: string; exit: string; opened_ts: number; closed_ts: number; exit_reason: string; gross: string; costs: string; net: string; r: number; half_ts: number; score: number | null; note: string; reason: string; decimals: number; tags: string; picture: boolean; units: string; stop: string; target: string; risk: string }
export interface Paper {
  ledger: "PAPER" | "PRACTICE" | "CHALLENGE";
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
export interface Research { data: { symbol: string; name: string; bars: number; first_ts: number | null; last_ts: number | null }[]; results: StudyLine[]; strategies: Idea[]; trials: number; job: Job; long_check: LongCheck; dial: Dial }
export interface LargeTraders { error: string; rank: number | null; weeks: [ts: number, long: number, short: number, net: number, oi: number][] }
export interface Diagnostics {
  now: number; version: string; system: string; python: string; uptime_ms: number; loop_ms: number; system_errors: string[]; tasks: { name: string; running: boolean }[];
  feeds: { symbol: string; name: string; connected: boolean; message: string; book: string; gaps: number; trades: number; quote_age_ms: number | null }[];
  recording: { files: number; bytes: number; problem: string }; database_bytes: number; crashes: string[]; log: { ts: number; level: string; where: string; msg: string }[];
}

/* News, prediction, risk, own trades and other platforms */
export interface Effect { what: string; n: number; move_pct: number; usual_pct: number; times: number; surprises?: number; against?: number; goes_on?: number }
export interface CalendarRow { ts: number; name: string; country: string; impact: string; forecast: string; previous: string; stops: boolean; effect: Effect | null }
export interface HeadlineRow { ts: number; title: string; source: string; link: string; tone: -1 | 0 | 1; guess: boolean; reasons: { text: string; side: number }[] }
export interface ToneSummary { headlines: number; up: number; down: number; silent: number; share_up: number | null; word: "UP" | "DOWN" | "MIXED" | "UNKNOWN"; reasons: { text: string; side: number; count: number }[] }
export type NewsMarket = "gold" | "crypto";
export interface News {
  now: number; on: boolean; covered: boolean; confirmed: boolean; calendar_ts: number; headlines_ts: number; errors: Record<string, string>; block_minutes: number; calendar: CalendarRow[];
  next: { ts: number; name: string; blocking: boolean } | null; headlines: Partial<Record<NewsMarket, HeadlineRow[]>>; summary: Partial<Record<NewsMarket, ToneSummary>>; mood: [ts: number, value: number, word: string][];
  record: { headlines: number; days: number; same_day: number; next_day: number; always_up: number }; measured: string; own: NewsEvent[];
}
export interface PastGuess { ts: number; price: number; end: number; low: number; high: number; up: number | null; inside: boolean; right: boolean | null }
export interface Horizon {
  hours: number; until: number; up: number | null; low: number; half_low: number; half_high: number; high: number; tested: { moments: number; right: number; plain: number; sure_right: number; inside_half: number; inside_most: number; direction: number };
  live: { moments: number; from: number | null; inside_most: number | null; inside_half: number | null; right?: number | null; last: PastGuess[] };
}
export interface Prediction { symbol: string; decimals: number; note: string; found: { made_ts: number; price: number; tested_on: string; horizons: Horizon[] } | null; big_news: { ts: number; name: string }[]; headlines: ToneSummary | null }
export interface Need { win_rate: number; needed: number; average_win: number; average_loss: number; mean_r: number; low: number; high: number; trades: number; runs: { length: number; chance: number }[] }
export interface Risk {
  ledger: "PAPER" | "PRACTICE"; names: Record<string, string>; risk_per_trade_pct: string; equity: number; stake: number; stake_share: number | null; worth: number; leverage: number | null; bad_day: number | null; bad_day_share: number | null;
  gaps: { move_pct: number; loss: number; share: number | null }[]; links: { a: string; b: string; link: number | null; hours: number }[]; limits: { name: string; used: string; limit: string; share: string | null; what: string }[];
  positions: { market: string; name: string; side: Side; worth: number; at_stop: number; share: number | null }[]; ideas: Record<string, Need>;
}
export interface RealPosition { symbol: string; side: Side; size: number; entry: number; price: number; result: number }
export interface Connections {
  online: boolean;
  binance: {
    prices: { symbol: string; name: string; decimals: number; ours: number | null; bid: number; ask: number; gap_pct: number | null; same: boolean }[]; prices_ts: number; prices_error: string; has_key: boolean; account_error: string;
    account: { checked_ts: number; balances: { asset: string; free: number; locked: number }[]; positions: (RealPosition & { closed_by_force_at: number })[]; results: { ts: number; symbol: string; kind: string; amount: number; asset: string }[]; notes: string[] } | null;
  };
  mt5: { on: boolean; connected: boolean; message: string; symbol: string; exness: boolean; account: { broker: string; currency: string; balance: number; equity: number; margin_level: number | null; symbol: string; positions: (RealPosition & { stop: number | null })[] } | null };
}
export interface Habit { name: string; trades: number; wins: number; total: number; win_rate: number | null; average: number | null; average_win: number | null; average_loss: number | null }
export interface Review extends Omit<Habit, "name"> {
  from: number; to: number; profit_factor: number | null; win_rate_low: number; win_rate_high: number; needed_win_rate: number | null; losing_run: number; biggest_fall: number; best: number; worst: number; without_stop: number | null; win_minutes: number | null; loss_minutes: number | null;
  symbols: Habit[]; sides: Habit[]; hours: Habit[]; days: Habit[]; curve: [number, number][]; lessons: { kind: "good" | "bad" | "note"; text: string }[];
}
export interface OwnTrades { trades: { opened: number | null; closed: number; symbol: string; side: Side | ""; size: number | null; entry: number | null; exit: number | null; stop: number | null; net: number }[]; review: Review | null }
export interface Dial { rows: { target: number; won: number; mean_r: number }[]; chosen: number; fresh: { markets: number; trades: number; won: number; mean_r: number; low: number; high: number } }

/* The answer of the moment, the forecast record, the small-account challenge, reports, the assistant and the app's own health */
export interface Wait { timeframe: string; side: Side; price: number; away_pct: number | null }
export interface MarketNow { symbol: string; name: string; decimals: number; price: number | null; live: boolean; message: string; quote_age_ms: number | null; open: boolean; kind: string; waits: Wait[] }
export interface SetupNow { id: string; symbol: string; market: string; timeframe: Timeframe; strategy: string; strategy_name: string; side: Side; reason: string; decimals: number; entry: number | string; stop: number | string; target: number | string | null; score: number | null; earned: boolean; blocker: { name: string; message: string } | null; next: string; expires_ts: number; expected: { trades: number; win_rate: number; mean_r: number; low: number; high: number; needed: number } }
export interface ForecastNow { symbol: string; hours: number; made_ts: number; until_ts: number; price: number; low: number; half_low: number; mid: number; half_high: number; high: number; up: number; flat: number; down: number; band: number; model: string }
export interface Today { now: number; action: "LOOK" | "WAIT"; best: SetupNow | null; setups: SetupNow[]; reasons: string[]; next: string[]; markets: MarketNow[]; account: Account; fall_pct: string | null; review: boolean; opened_today: number; forecasts: Record<string, ForecastNow[]> }
export interface Marks { model: string | null; done: number; separate: number; enough: boolean; WAITING: number; NO_PRICE: number; DECLINED: number; right?: number; usual_right?: number; inside?: number; inside_half?: number; log_loss?: number; usual_log_loss?: number; error?: number; table?: number[][]; bands?: { from: number; to: number; said: number | null; came: number | null; count: number }[] }
export interface ForecastRow { id: number; made_ts: number; until_ts: number; state: string; why: string; price: number | null; low: number | null; high: number | null; up: number | null; flat: number | null; down: number | null; end: number | null; came: "UP" | "FLAT" | "DOWN" | null; inside: boolean | null }
export interface ForecastHorizon { hours: number; newest: ForecastNow | null; tested: { moments: number; shares: number[]; right: number; commonest: number; trees_right: number; log_loss: number; log_loss_fixed: number; trees_log_loss: number }; champion: Marks; challenger: Marks; latest: ForecastRow[] }
export interface ForecastRecord { symbol: string; decimals: number; note: string; real: boolean; horizons: ForecastHorizon[]; least: number }
interface IdeaMarks { trades: number; win_rate: number | null; mean_r: number | null; low: number | null; high: number | null; factor: number | null; drop: number }
export interface CostCase { trades: number; win_rate: number; mean_r: number; factor: number }
export interface Models {
  models: { id: string; made_ts: number; state: string; hash: string; since_ts: number; about: { name?: string; what?: string; learned?: string; inputs?: string; limits?: string } }[]; moves: { ts: number; model: string; what: string; why: string }[];
  duel: { moments: number; separate: number; days: number; lead: number | null; low: number | null; high: number | null; ready: boolean }; idea: { days: number; need_days: number; need_trades: number; champion: IdeaMarks; challenger: IdeaMarks; lead_low: number | null; lead_high: number | null; ready: boolean };
  skipped: { blocker: string; text: string; seen: number; done: number; mean_r: number | null; win_rate: number | null }[]; need_days: number; need_moments: number; skip_range: boolean; costs: Record<string, Record<"1" | "1.5" | "2", CostCase>>;
}
export interface RiskPlan { risk: number; days: number; reached: number; lost_half: number; average: number; best: number; worst: number }
export interface BoldPlan { market: string; at: string; stop: number; side: string; days: number; reached: number; empty: number; average: number }
export interface ChallengeRow { id: number; started_ts: number; ended_ts: number | null; start: string; goal: string; final: string | null; ending: string | null }
export interface Challenge {
  now: number; current: ChallengeRow | null; past: ChallengeRow[]; on: boolean; risk_pct: string; fits: { name: string; risk: number }[]; paper: Paper; left_out: { ts: number; what: string; text: string } | null;
  measured: { first_day: number; last_day: number; start: number; goal: number; fair_limit: number; plans: RiskPlan[]; bold: BoldPlan[]; bold_all: { tries: number; reached: number; empty: number }; slow: { risk: number; early: number; middle: number; late: number; year: number }[] };
}
export interface Backups { copies: { name: string; bytes: number; ts: number }[]; waiting: boolean; newest_ts: number | null }
export interface KeptJob { name: string; title: string; what: string; due_ts: number; started_ts: number | null; ended_ts: number | null; good_ts: number | null; note: string; fails: number; every_ms: number; running: boolean }
export interface AppHealth { jobs: KeptJob[]; paused: boolean; backup: Backups; records: string; computer: Computer; local: { name: string; bytes?: number }[]; advice: { name: string; size: string; licence: string; ram_gb: number; command: string; site: string } | null; chosen: string; claude_ts: number | null; version: string; reviews: { ts: number; kind: string }[] }
export interface Computer { system: string; processors: number; ram_gb: number | null; ram_free_gb: number | null; disk_free_gb: number | null; graphics: string; zone: string; utc_offset_min: number }
export interface Answered { question: string; topic: string; lines: string[]; cards: { title: string; source: string; ts: number; screen: string; facts: string[] }[]; worded_by: string; seconds: number | null; note: string; ts: number; shared: string }
interface ReportPart { name: string; trades: number; win_rate: number | null; expectancy: number | null; net: number; few: boolean }
export interface Report {
  run: string; made_ts: number; version: string; ledger: string; source: string; kind: string; from: number; to: number; zone: string; costs_note: string;
  whole: { trades: number; won: number; lost: number; even: number; few: boolean; win_rate: number | null; net: number; costs: number; profit_factor: number | null; expectancy: number | null; low: number | null; high: number | null; losing_run: number };
  account: { start: number | null; end: number | null; growth: number | null; fall: number | null; flows: number | null; curve: [number, number][] }; ideas: ReportPart[]; markets: ReportPart[]; sessions: ReportPart[]; reasons: ReportPart[];
  forecasts: { name: string; hours: number; done: number; separate: number; enough: boolean; right?: number; usual_right?: number; inside?: number; WAITING: number; DECLINED: number }[]; signals: { seen: number; blocked: number }; missing: string[]; to_do: string[]; urdu: string[];
}
export interface WhatIf { ok: boolean; reason: string | null; volume: string; volume_name: string; budget: string; cases: { name: string; loss: string; pct: string | null }[]; equity: string; margin: string; notional: string; day_left_after: string; open_left_after: string; saved_pct: string }
