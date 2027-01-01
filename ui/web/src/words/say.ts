import { BOOK } from "./book";

export type Language = "en" | "ur";
let now: Language = "en";
export const language = (): Language => now;
export function speak(l: Language): void { now = l; }

/** A sentence with {} in it: what stands there is carried over in the same order, or by number as {1}, {2}. */
interface Pattern { test: RegExp; to: string }
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
let patterns: Map<string, Pattern[]> | null = null;
const ANY = "";
const first = (s: string) => /^[A-Za-z']+/.exec(s)?.[0] ?? ANY;

function book(): Map<string, Pattern[]> {
  if (patterns) return patterns;
  patterns = new Map();
  for (const [from, to] of Object.entries(BOOK)) {
    if (!from.includes("{}")) continue;
    const key = from.startsWith("{}") || /^[A-Za-z']+\{/.test(from) ? ANY : first(from);
    const list = patterns.get(key) ?? [];
    list.push({ test: new RegExp(`^${from.split("{}").map(escape).join("(.*?)")}$`, "s"), to });
    patterns.set(key, list);
  }
  return patterns;
}

const MOST = 4000;
const known = new Map<string, string | null>();
export const missing = new Set<string>();

function look(text: string): string | null {
  const exact = BOOK[text];
  if (exact !== undefined) return exact;
  const before = known.get(text);
  if (before !== undefined) return before;
  let found: string | null = null;
  const all = book();
  for (const p of [...(all.get(first(text)) ?? []), ...(all.get(ANY) ?? [])]) {
    const m = p.test.exec(text);
    if (!m) continue;
    let i = 0;
    found = p.to.replace(/\{(\d?)\}/g, (_, n: string) => { const held = m[n ? Number(n) : ++i] ?? ""; return BOOK[held] ?? held; });
    break;
  }
  if (known.size >= MOST) known.clear();
  known.set(text, found);
  return found;
}

const LETTERS = /[a-z]{2}/i;
/** The same text in the chosen language. What the book does not know stays English, never empty. */
export function t(text: string): string {
  if (now === "en" || !LETTERS.test(text)) return text;
  const core = text.trim();
  const found = look(core);
  if (found === null) { if (missing.size < MOST) missing.add(core); return text; }
  return text.replace(core, () => found);
}

const MARK = 0xe000;
const MARKS = /[\ue000-\uf8ff]/;
/** A sentence with pieces inside it, such as a bold number, is looked up as one sentence and the pieces are put back. */
export function sayAll(given: unknown[]): unknown {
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
  if (!pieces.length) return found;
  return found.split(/([\ue000-\uf8ff])/).map((c) => (MARKS.test(c) ? pieces[c.charCodeAt(0) - MARK] : c)).filter((c) => c !== "");
}
