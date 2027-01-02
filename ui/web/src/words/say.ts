import { BOOK } from "./book";

export type Language = "en" | "ur";
let now: Language = "en";
export const language = (): Language => now;
export function speak(l: Language): void { now = l; }

/** A sentence with {} in it: what stands there is carried over in the same order, or by number as {1}, {2}. */
interface Pattern { test: RegExp; to: string; own: number }
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
let patterns: Map<string, Pattern[]> | null = null;
const ANY = "";
const NONE: Pattern[] = [];
const first = (s: string) => /^[A-Za-z']+/.exec(s)?.[0] ?? ANY;

function book(): Map<string, Pattern[]> {
  if (patterns) return patterns;
  patterns = new Map();
  for (const [from, to] of Object.entries(BOOK)) {
    if (!from.includes("{}")) continue;
    const key = from.startsWith("{}") || /^[A-Za-z']+\{/.test(from) ? ANY : first(from);
    const list = patterns.get(key) ?? [];
    list.push({ test: new RegExp(`^${from.split("{}").map(escape).join("(.*?)")}$`, "s"), to, own: from.replace(/[^A-Za-z]/g, "").length });
    patterns.set(key, list);
  }
  // The sentence with the most words of its own is tried first, so "{} ago" never swallows a longer one.
  for (const list of patterns.values()) list.sort((x, y) => y.own - x.own);
  return patterns;
}

const MOST = 4000;
const known = new Map<string, string | null>();
export const missing = new Set<string>();
if (import.meta.env.DEV) Object.assign(globalThis, { missing });

function look(text: string): string | null {
  const exact = BOOK[text];
  if (exact !== undefined) return exact;
  const before = known.get(text);
  if (before !== undefined) return before;
  const found = filled(text) ?? listed(text);
  if (known.size >= MOST) known.clear();
  known.set(text, found);
  return found;
}

/** What was filled in is often a word of its own, such as a market or a direction. */
function piece(held: string): string {
  const core = held.trim();
  if (!LETTERS.test(core) || PLAIN.test(core)) return held;
  const found = look(core);
  if (found === null) { lack(core); return held; }
  return held.replace(core, () => found);
}

/** "{} of {}" may only join small things. Without this it would tear a whole sentence apart at its first "of". */
const SMALL = 32;
const fits = (p: Pattern, held: string[]) => held.every((x, i) => (p.own > 7 && i > 0) || ((p.own > 7 || x.length <= SMALL) && !/[.!?] /.test(x)));

function filled(text: string): string | null {
  const all = book();
  for (const p of [...(all.get(first(text)) ?? NONE), ...(all.get(ANY) ?? NONE)]) {
    const m = p.test.exec(text);
    if (!m || !fits(p, m.slice(1))) continue;
    let i = 0;
    return p.to.replace(/\{(\d?)\}/g, (_, n: string) => piece(m[n ? Number(n) : ++i] ?? ""));
  }
  return null;
}

/** "Trend, Volatility" and "1 hour, up": every part has to be known, or nothing is touched. */
function listed(text: string): string | null {
  const parts = text.split(", ");
  if (parts.length < 2 || parts.length > 8) return null;
  const out = parts.map((x) => (LETTERS.test(x) ? BOOK[x] : x));
  return out.every((x) => x !== undefined) ? out.join(", ") : null;
}

const LETTERS = /[a-z]{2}/i;
/** Dates and amounts read the same in both languages. */
const PLAIN = /^[^a-z]*(?:\d{1,2} [A-Z][a-z]{2}(?: \d{4})?(?:, [\d:]+)?|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day \d{1,2} [A-Z][a-z]+|USD|PKT|UTC|[\d.,]+ ?(?:ms|[KMG]B|min|[RKMhmsd]))$/;
const lack = (text: string) => { if (missing.size < MOST) missing.add(text); };
/** The same text in the chosen language. What the book does not know stays English, never empty. */
export function t(text: string): string {
  if (now === "en" || !LETTERS.test(text)) return text;
  const core = text.trim();
  if (PLAIN.test(core)) return text;
  const found = look(core);
  if (found === null) { lack(core); return text; }
  return text.replace(core, () => found);
}

const MARK = 0xe000;
const MARKS = /[\ue000-\uf8ff]/;
/** A sentence with pieces inside it, such as a bold number, is looked up as one sentence and the pieces are put back. */
export function sayAll(given: unknown[]): unknown[] {
  const children = given.map((c) => (Array.isArray(c) ? sayAll(c) : c));
  if (!children.some((c) => typeof c === "string" && LETTERS.test(c))) return children;
  const pieces: unknown[] = [];
  const whole = children.map((c) => {
    if (typeof c === "string" || typeof c === "number") return String(c);
    if (c === null || c === undefined || typeof c === "boolean") return "";
    pieces.push(c);
    return String.fromCharCode(MARK + pieces.length - 1);
  }).join("");
  const found = pieces.length > 200 ? null : look(whole.trim());
  if (found === null) return children.map((c) => (typeof c === "string" ? t(c) : c));
  if (!pieces.length) return [found];
  return found.split(/([\ue000-\uf8ff])/).map((c) => (MARKS.test(c) ? pieces[c.charCodeAt(0) - MARK] : c)).filter((c) => c !== "");
}
