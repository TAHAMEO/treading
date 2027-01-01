/** Unknown is always a dash. It is never shown as zero. */
export const DASH = "–";
const MINUS = "\u2212";
type Num = number | string | null | undefined;

function known(x: Num): x is number | string {
  return x !== null && x !== undefined && x !== "" && Number.isFinite(Number(x));
}

function fixed(x: number | string, places: number): string {
  // Decimal strings go to Intl untouched, so money keeps every digit until it is rounded for display.
  const f = new Intl.NumberFormat("en-US", { minimumFractionDigits: places, maximumFractionDigits: places, signDisplay: "negative" });
  return f.format(x as Intl.StringNumericLiteral).replace("-", MINUS);
}

export function price(x: Num, places: number): string {
  return known(x) ? fixed(x, places) : DASH;
}

export function money(x: Num): string {
  return known(x) ? fixed(x, 2) : DASH;
}

/** For results: always shows + or a minus sign, so direction never depends on colour. */
export function signed(x: Num, places = 2): string {
  if (!known(x)) return DASH;
  const text = fixed(x, places);
  return Number(x) > 0 && /[1-9]/.test(text) ? `+${text}` : text;
}

export function percent(share: Num, places = 2): string {
  return known(share) ? `${signed(Number(share) * 100, places)}%` : DASH;
}

export function share(x: Num, places = 0): string {
  return known(x) ? `${fixed(Number(x) * 100, places)}%` : DASH;
}

export function amount(x: Num): string {
  if (!known(x)) return DASH;
  const n = Math.abs(Number(x));
  if (n === 0) return "0";
  if (n >= 999_950) return `${fixed(Number(x) / 1e6, 2)}M`;
  if (n >= 1e4) return `${fixed(Number(x) / 1e3, 1)}K`;
  return fixed(x, n >= 100 ? 0 : n >= 1 ? 2 : 3);
}

/** A size or quantity exactly as held, without trailing zeros. */
export function quantity(x: string | null | undefined): string {
  if (!known(x)) return DASH;
  const text = x;
  return text.includes(".") ? text.replace(/\.?0+$/, "") : text;
}

export function r(x: Num): string {
  return known(x) ? `${signed(x, 2)} R` : DASH;
}

export type Zone = "PKT" | "UTC";
const PLACE: Record<Zone, string> = { PKT: "Asia/Karachi", UTC: "UTC" };
type Style = "clock" | "short" | "day" | "long";
const STYLES: Record<Style, Intl.DateTimeFormatOptions> = {
  clock: { hour: "2-digit", minute: "2-digit", second: "2-digit" },
  short: { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" },
  day: { day: "numeric", month: "short", year: "numeric" },
  long: { weekday: "long", day: "numeric", month: "long" },
};
const inZone = (z: Zone) => Object.fromEntries(Object.entries(STYLES).map(([k, o]) => [k, new Intl.DateTimeFormat("en-GB", { ...o, timeZone: PLACE[z] })])) as Record<Style, Intl.DateTimeFormat>;
const KEPT: Record<Zone, Record<Style, Intl.DateTimeFormat>> = { PKT: inZone("PKT"), UTC: inZone("UTC") };
let at = KEPT.PKT;
/** Every time on the screen is Pakistan time, or UTC when the owner asks for it. */
export function setZone(z: Zone): void { at = KEPT[z]; }

export const atClock = (ts: number | null | undefined) => (ts ? at.clock.format(ts) : DASH);
/** Days that are UTC days in the data (daily candles, forecasts, weekly reports) keep their own date everywhere. */
export const atUtcDay = (ts: number | null | undefined) => (ts ? KEPT.UTC.day.format(ts) : DASH);
export const atMinute = (ts: number) => at.clock.format(ts).slice(0, 5);
export const atShort = (ts: number | null | undefined) => (ts ? at.short.format(ts) : DASH);
export const atDay = (ts: number | null | undefined) => (ts ? at.day.format(ts) : DASH);
export const atLongDay = (ts: number) => at.long.format(ts);

export function ago(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
  return `${Math.floor(s / 86400)}d`;
}
