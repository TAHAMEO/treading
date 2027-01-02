import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { fits } from "./fits";

const HOUR = 3_600_000;
const NOW = Date.UTC(2026, 9, 14, 12);

async function open(page: Page, hash: string, answers: Record<string, object> = {}, extra: object = {}) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  for (const [path, body] of Object.entries(answers)) await page.route(`**/api/${path}`, (r) => r.fulfill({ json: body }));
  await page.addInitScript((x) => {
    sessionStorage.setItem("mm-launched", "1");
    if (!localStorage.getItem("marketmind")) localStorage.setItem("marketmind", JSON.stringify({ state: { theme: "dark", symbol: "DEMO-GOLD", timeframe: "15m", motion: false, welcomed: true, account: "PRACTICE", ...x }, version: 3 }));
  }, extra);
  await page.goto(`/#${hash}`);
  await expect(page.locator("h1").first()).toBeVisible();
  return problems;
}

async function readable(page: Page) {
  await fits(page, [1920, 1366, 768, 360]);
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(" | ")}`)).toEqual([]);
}

const tone = { headlines: 7, up: 2, down: 4, silent: 1, share_up: 0.33, word: "DOWN", reasons: [{ text: "a stronger dollar", side: -1, count: 3 }] };
const effect = { what: "The US jobs report", n: 192, move_pct: 0.69, usual_pct: 0.24, times: 2.9 };
const event = (hours: number, name: string, country: string, impact: string, stops: boolean) => ({ ts: NOW + hours * HOUR, name, country, impact, forecast: "1%", previous: "", stops, effect: stops ? effect : null });
const head = (title: string, side: number, guess: boolean, n: number) => ({ ts: NOW - HOUR * n, title, source: "Paper", link: `https://example.com/${n}`, market: "gold", said: side, tone: side, guess, reasons: [] });
const news = {
  now: NOW, on: true, covered: true, calendar_ts: NOW, headlines_ts: NOW, errors: {}, block_minutes: 30, confirmed: false,
  calendar: [event(2, "Jobs Report", "USD", "High", true), event(3, "Rate Decision", "EUR", "High", false), event(26, "Small Survey", "JPY", "Low", false)],
  next: { ts: NOW + 2 * HOUR, name: "Jobs Report", blocking: false },
  headlines: { gold: [head("Gold falls as dollar climbs", -1, false, 1), head("Gold could rise", 1, true, 2), ...Array.from({ length: 22 }, (_, i) => head(`Gold steady ${i}`, 0, false, i + 3))], crypto: [head("Bitcoin jumps", 1, false, 1)] },
  summary: { gold: tone, crypto: { ...tone, up: 0, down: 0, word: "UNKNOWN", reasons: [] } }, mood: [[NOW - 24 * HOUR, 20, "Fear"], [NOW, 30, "Fear"]],
  record: { headlines: 27706, days: 885, same_day: 0.701, next_day: 0.55, always_up: 0.531 }, measured: "Spot gold", own: [],
};

test("news: what comes next, the calendar, titles with reasons and safe links", async ({ page }) => {
  const problems = await open(page, "news", { news });
  const next = page.getByRole("region", { name: "Next big news" });
  await expect(next.getByText("in 2h")).toBeVisible();
  await expect(next.getByText(/stop 30 minutes before/)).toBeVisible();
  const week = page.getByRole("region", { name: "This week's economic news" });
  await expect(week.getByText("Jobs Report")).toBeVisible();
  await expect(week.getByText("2.9x")).toBeVisible();
  await expect(week.getByText("Rate Decision")).toHaveCount(0);
  await week.getByRole("button", { name: "Big only" }).click();
  await expect(week.getByText("Rate Decision")).toBeVisible();
  await week.getByRole("button", { name: "All", exact: true }).click();
  await expect(week.getByText("Small Survey")).toBeVisible();
  const titles = page.getByRole("region", { name: "Headlines" });
  const link = titles.getByRole("link", { name: /Gold falls as dollar climbs/ });
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");
  await expect(titles.getByText(/A guess about the future, not counted/)).toHaveCount(1);
  await expect(titles.getByRole("listitem")).toHaveCount(20);
  await titles.getByRole("button", { name: "Show all 24" }).click();
  await expect(titles.getByRole("listitem")).toHaveCount(24);
  await titles.getByRole("button", { name: "Crypto" }).click();
  await expect(titles.getByText("Bitcoin jumps")).toBeVisible();
  await readable(page);
  expect(problems).toEqual([]);
});

test("news: without a calendar the owner is asked, and can add and remove an event", async ({ page }) => {
  await open(page, "news");
  await expect(page.getByText(/could not read the economic calendar, so new paper trades/)).toBeVisible();
  await page.getByLabel("Name").fill("A speech");
  await page.getByLabel("Your local time").fill("2030-01-02T10:00");
  await page.getByRole("button", { name: "Add event" }).click();
  await expect(page.getByText("Event added.")).toBeVisible();
  await page.getByRole("button", { name: "Remove A speech" }).click();
  await expect(page.getByRole("button", { name: "Remove A speech" })).toHaveCount(0);
});

const past = Array.from({ length: 12 }, (_, i) => ({ ts: NOW - (13 - i) * HOUR, price: 100, end: i ? 101 : 110, low: 97, high: 103, up: 0.55, inside: i > 0, right: true }));
const horizon = (hours: number, up: number | null) => ({
  hours, until: NOW + hours * HOUR, up, low: 97, half_low: 99, half_high: 101.5, high: 103.5,
  tested: { moments: 43078, right: 0.541, plain: 0.504, sure_right: 0.593, inside_half: 0.502, inside_most: 0.797, direction: up === null ? 0 : 1 },
  live: { moments: 300, from: NOW, inside_most: 0.78, inside_half: 0.51, ...(up === null ? { last: past.map((x) => ({ ...x, up: null, right: null })) } : { right: 0.52, last: past }) },
});

test("prediction: a range with its record, a direction only where it was earned", async ({ page }) => {
  const found = { made_ts: NOW, price: 100, tested_on: "Made-up years", horizons: [horizon(1, 0.53), horizon(4, 0.4), horizon(24, null)] };
  const problems = await open(page, "prediction", { "prediction/DEMO-GOLD": { symbol: "DEMO-GOLD", decimals: 1, note: "", found, big_news: [{ ts: NOW, name: "Jobs Report" }], headlines: tone } });
  const hour = page.getByRole("region", { name: "Next hour" });
  await expect(hour.getByRole("img", { name: "Should end between 97.0 and 103.5 in 8 of 10 cases. Price is 100.0." })).toBeVisible();
  await expect(hour.getByText(/Leans a little/)).toBeVisible();
  await expect(hour.getByText(/against 47%/)).toContainText("up, 53% against 47%");
  await expect(hour.getByText("54.1%")).toBeVisible();
  await expect(page.getByRole("region", { name: "Next 4 hours" }).getByText(/against 40%/)).toContainText("down, 60% against 40%");
  const day = page.getByRole("region", { name: "Next 24 hours" });
  await expect(day.getByText(/No direction/)).toBeVisible();
  await expect(day.getByRole("cell", { name: "Direction", exact: true })).toHaveCount(0);
  await expect(page.getByText(/Big news is coming: Jobs Report/)).toBeVisible();
  await expect(page.getByText("Next hour: 11 of the last 12 stayed inside")).toBeVisible();
  await expect(page.getByText("Do not trade the direction alone.")).toBeVisible();
  await readable(page);
  expect(problems).toEqual([]);
});

test("prediction: made-up prices get no guess", async ({ page }) => {
  await open(page, "prediction");
  await expect(page.getByText(/made.up/i).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Next hour" })).toHaveCount(0);
});

test("my trades: bring in a file, read the lessons, remove it again", async ({ page }) => {
  const problems = await open(page, "trades");
  const rows = Array.from({ length: 30 }, (_, i) => { const d = `2026-06-${String((i % 28) + 1).padStart(2, "0")}T${i < 28 ? "08" : "15"}`; const won = i % 3 > 0; return `${i},${d}:00:00.000,${d}:${won ? "10" : "50"}:00.000,buy,0.1,XAUUSDm,3500,3501,3490,0,0,0,${won ? 10 : -30}`; });
  const file = `ticket,opening_time_utc,closing_time_utc,type,lots,symbol,opening_price,closing_price,stop_loss,take_profit,commission_usd,swap_usd,profit_usd\n${rows.join("\n")}\n`;
  await page.getByLabel("File with trades").setInputFiles({ name: "history.csv", mimeType: "text/csv", buffer: Buffer.from(file) });
  await expect(page.getByText("30 new trades of 30 in the file.")).toBeVisible();
  await expect(page.getByText("67% won")).toBeVisible();
  await expect(page.getByRole("region", { name: "What your trades show" }).getByText(/you need 75% just to break even/)).toBeVisible();
  await expect(page.getByRole("img", { name: /Your result over time/ })).toBeVisible();
  await readable(page);
  await page.getByLabel("File with trades").setInputFiles({ name: "photo.csv", mimeType: "text/csv", buffer: Buffer.from("not a list of trades") });
  await expect(page.locator(".toast.bad, [role=alert]").first()).toBeVisible();
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await page.getByRole("button", { name: "Yes, remove all" }).click();
  await expect(page.getByText("Learn from your own trades")).toBeVisible();
  expect(problems.filter((x) => !x.includes("400") && !x.includes("422"))).toEqual([]);
});

test("risk: limits fill up with an open trade, and every idea shows what it needs", async ({ page }) => {
  const risk = {
    ledger: "PRACTICE", names: { A: "Gold", B: "Bitcoin" }, risk_per_trade_pct: "0.5", equity: 9800, stake: 50, stake_share: 0.005, worth: 2000, leverage: 0.2, bad_day: 150, bad_day_share: 0.015,
    gaps: [{ move_pct: 5, loss: 100, share: 0.0102 }], links: [{ a: "A", b: "B", link: 0.88, hours: 700 }], positions: [{ market: "A", name: "Gold", side: "long", worth: 2000, at_stop: 50, share: 0.005 }],
    limits: [{ name: "Today", used: "200", limit: "200", share: "1", what: "Lost today." }, { name: "Open trades", used: "50", limit: "196", share: "0.255", what: "All stops." }],
    ideas: { high_win_rate: { win_rate: 0.722, needed: 0.687, average_win: 0.47, average_loss: -1.03, mean_r: 0.054, low: 0.02, high: 0.09, trades: 1689, runs: [{ length: 5, chance: 0.11 }, { length: 7, chance: 0.01 }] } },
  };
  const problems = await open(page, "risk", { "risk/PRACTICE": risk });
  await expect(page.getByText("New trades stopped")).toBeVisible();
  await expect(page.getByRole("meter", { name: "Today" })).toHaveAttribute("aria-valuenow", "100");
  await expect(page.getByRole("meter", { name: "Open trades" })).toHaveAttribute("aria-valuenow", "26");
  await expect(page.getByText("Almost one trade")).toBeVisible();
  await expect(page.getByRole("row", { name: /High win rate/ })).toContainText("72%69%+0.05 R11%1%");
  await readable(page);
  expect(problems).toEqual([]);
});

test("connections: prices side by side, an account, and a key that is checked", async ({ page }) => {
  const binance = {
    prices: [{ symbol: "BTC-PERP", name: "Bitcoin", decimals: 1, ours: 100, bid: 101, ask: 101, gap_pct: 1, same: true }], prices_ts: NOW, prices_error: "", has_key: true, account_error: "",
    account: { checked_ts: NOW, balances: [{ asset: "USDT", free: 12.5, locked: 1 }], positions: [{ symbol: "BTCUSDT", side: "long", size: 0.5, entry: 100, price: 110, result: 5, closed_by_force_at: 60 }], results: [{ ts: NOW, symbol: "BTCUSDT", kind: "REALIZED_PNL", amount: 7, asset: "USDT" }, { ts: NOW, symbol: "BTCUSDT", kind: "REALIZED_PNL", amount: -2, asset: "USDT" }], notes: [] },
  };
  const account = { broker: "Exness", currency: "USD", balance: 500, equity: 510, margin_level: null, symbol: "XAUUSDm", positions: [{ symbol: "XAUUSDm", side: "short", size: 0.1, entry: 3500, price: 3490, result: 10, stop: null }] };
  const problems = await open(page, "connections", { connections: { online: true, binance, mt5: { on: true, connected: true, message: "Connected", symbol: "XAUUSDm", exness: true, account } } });
  await expect(page.getByText(/more than 0.5% away/)).toBeVisible();
  await expect(page.getByText("Closed by force at 60.00")).toBeVisible();
  await expect(page.getByRole("row", { name: /Closed trades/ })).toContainText("+5.00");
  await expect(page.getByText("No stop is set")).toBeVisible();
  await readable(page);
  expect(problems).toEqual([]);
  await page.route("**/api/connections", (r) => r.fulfill({ json: { online: true, binance: { ...binance, prices_error: "Binance could not be reached." }, mt5: { on: false, connected: false, message: "", symbol: "", exness: false, account: null } } }));
  await page.reload();
  await expect(page.getByText(/could not be reached\. The prices above are from/)).toBeVisible();
});

test("connections: a password or key never stays on the screen", async ({ page }) => {
  await open(page, "connections");
  await page.getByText("Show my Binance account").click();
  let sent = "";
  await page.route("**/api/binance-key", (r) => { sent = r.request().postData() ?? ""; return r.fulfill({ json: { ok: true } }); });
  await page.getByLabel("API key").fill("k".repeat(32));
  await expect(page.getByLabel("Secret key")).toHaveAttribute("type", "password");
  await page.getByLabel("Secret key").fill("s".repeat(32));
  await page.getByRole("button", { name: "Save and check" }).click();
  await expect(page.getByText("Saved. Checking it with Binance now.")).toBeVisible();
  expect(JSON.parse(sent)).toEqual({ key: "k".repeat(32), secret: "s".repeat(32) });
  await expect(page.getByLabel("Secret key")).toHaveValue("");
  const message = await page.getByText("Saved. Checking it with Binance now.").boundingBox();
  const header = await page.locator("header").first().boundingBox();
  expect(message!.y, "a message never lies over the buttons at the top").toBeGreaterThan(header!.y + header!.height + 200);
});

test("home answers three questions and leads to each screen", async ({ page }) => {
  await open(page, "home");
  const today = page.getByRole("region", { name: "Today in one look" });
  for (const [question, title] of [["Is big news near?", "News"], ["Where may price go?", "Prediction"], ["How much may I still lose?", "Risk"]] as const) {
    await today.getByRole("button", { name: new RegExp(question.replace("?", "\\?")) }).click();
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await page.getByRole("button", { name: "Home", exact: true }).click();
  }
});

test("home says wait or look first, with reasons and what must happen next", async ({ page }) => {
  await open(page, "home");
  const now = page.getByRole("region", { name: "Right now" });
  await expect(now.getByText("WAIT", { exact: true })).toBeVisible();
  await expect(now.getByRole("heading", { name: "What has to happen first" }).or(now.getByText(/has to/)).first()).toBeVisible();
  await now.getByRole("button", { name: "Ask about this" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Ask" })).toBeVisible();
});

test("research shows the price of a high win rate", async ({ page }) => {
  await open(page, "research");
  const dial = page.getByRole("region", { name: /Why not 90% wins/ });
  await expect(dial.getByRole("row", { name: /0\.15 R/ })).toContainText("89%");
  await expect(dial.getByRole("row", { name: /0\.50 R/ })).toContainText("High win rate uses this");
  const check = page.getByRole("region", { name: /The long check/ });
  await check.getByRole("button", { name: "High win rate" }).click();
  await expect(check.getByRole("heading", { name: "High win rate, by market and costs" })).toBeVisible();
});
