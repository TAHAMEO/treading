import type { Timeframe } from "./types";

/** Every candle length, short to long: the short label and the plain name. */
export const TIMES = [
  ["1m", "1m", "1 minute"], ["5m", "5m", "5 minutes"], ["10m", "10m", "10 minutes"], ["15m", "15m", "15 minutes"], ["30m", "30m", "30 minutes"],
  ["1h", "1h", "1 hour"], ["2h", "2h", "2 hours"], ["3h", "3h", "3 hours"], ["4h", "4h", "4 hours"], ["1d", "1D", "1 day"],
] as const satisfies readonly (readonly [Timeframe, string, string])[];
export const TIME_NAMES: Record<string, string> = Object.fromEntries(TIMES.map(([id, , name]) => [id, name]));
export const TIME_LABELS: Record<string, string> = Object.fromEntries(TIMES.map(([id, label]) => [id, label]));
