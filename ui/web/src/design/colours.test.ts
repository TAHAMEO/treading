import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

const css = readFileSync(`${import.meta.dirname}/tokens.css`, "utf8");
const block = (start: string) => {
  const i = css.indexOf(start);
  if (i < 0) throw new Error(`No colours for ${start}`);
  return Object.fromEntries([...css.slice(i, css.indexOf("}", i)).matchAll(/--([\w-]+): (#[0-9a-f]{6})/g)].map((m) => [m[1]!, m[2]!]));
};
const light = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((s, c, i) => s + c * [0.2126, 0.7152, 0.0722][i]!, 0);
const contrast = (a: string, b: string) => { const [x, y] = [light(a), light(b)]; return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };

const dark = block(":root {");
const day = { ...dark, ...block(':root[data-theme="light"]') };
const looks: [string, Record<string, string>][] = [["dark, iris", dark], ["light, iris", day]];
for (const a of ["teal", "rose", "gold"]) looks.push([`dark, ${a}`, { ...dark, ...block(`[data-accent="${a}"] {`) }], [`light, ${a}`, { ...day, ...block(`[data-theme="light"][data-accent="${a}"]`) }]);

it.each(looks)("every text colour can be read: %s", (_, c) => {
  for (const ground of ["canvas", "surface", "raised", "sunken"])
    for (const text of ["ink", "ink-2", "ink-3", "up", "down", "ok", "warn", "bad", "info", "lab", "accent"]) expect(contrast(c[text]!, c[ground]!), `${text} on ${ground}`).toBeGreaterThanOrEqual(4.5);
  expect(contrast(c["accent-ink"]!, c["accent-solid"]!), "main button").toBeGreaterThanOrEqual(4.5);
});

it("a colour choice never touches prices or warnings", () => {
  for (const a of ["teal", "rose", "gold"]) for (const start of [`[data-accent="${a}"] {`, `[data-theme="light"][data-accent="${a}"]`]) expect(Object.keys(block(start)).every((k) => k.startsWith("accent"))).toBe(true);
});
