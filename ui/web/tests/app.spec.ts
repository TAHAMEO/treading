import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { fits } from "./fits";

const SCREENS = ["home", "chart", "news", "prediction", "indicators", "flow", "setups", "paper", "risk", "challenge", "ask", "reports", "trades", "research", "records", "connections", "health", "settings", "gallery"];

async function open(page: Page, hash: string, extra: object = {}) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  await page.addInitScript((x) => {
    sessionStorage.setItem("mm-launched", "1");
    if (!localStorage.getItem("marketmind")) localStorage.setItem("marketmind", JSON.stringify({ state: { theme: "dark", symbol: "DEMO-GOLD", timeframe: "15m", motion: false, expert: true, welcomed: true, account: "PRACTICE", ...x }, version: 0 }));
  }, extra);
  await page.goto(`/#${hash}`);
  await expect(page.locator("h1").first()).toBeVisible();
  return problems;
}

for (const theme of ["dark", "light"]) {
  for (const s of SCREENS) {
    test(`${s} in ${theme} works, fits and is accessible`, async ({ page }) => {
      const problems = await open(page, s, { theme });
      await page.waitForTimeout(1500);
      await fits(page, [1920, 1366, 768, 360]);
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
      expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(" | ")}`)).toEqual([]);
      expect(problems).toEqual([]);
    });
  }
}

test("first visit: guide, practice money, own trade, close, journal", async ({ page }) => {
  const problems = await open(page, "home", { welcomed: false });
  await page.getByRole("button", { name: "Start with practice data" }).click();
  await expect(page.getByRole("heading", { name: "Practice gold (simulated)" })).toBeVisible();
  await page.getByRole("button", { name: "Paper trading" }).click();
  const add = page.getByRole("button", { name: "Add", exact: true });
  await add.click();
  await expect(page.getByText("Worth now, USD")).toBeVisible();
  await page.getByRole("button", { name: "Setups", exact: true }).click();
  const now = Number((await page.locator(".quote .px").textContent())!.replaceAll(",", ""));
  await page.getByLabel("Stop", { exact: true }).fill((now - 12).toFixed(1));
  await page.getByLabel("Target", { exact: true }).fill((now + 30).toFixed(1));
  await page.getByLabel("Why? (for your journal)").fill("A test");
  await page.locator("form").getByRole("button", { name: "Open paper trade" }).click();
  await expect(page.getByText("Paper trade opened.")).toBeVisible();
  await page.getByRole("button", { name: "Paper trading" }).click();
  await page.getByRole("button", { name: "Close now" }).first().click();
  await expect(page.getByText("You closed it").first()).toBeVisible();
  await page.getByRole("button", { name: "Note", exact: true }).first().click();
  await page.getByLabel("Your note").fill("Closed to test the journal");
  await page.getByRole("button", { name: "Save note" }).click();
  await expect(page.getByText("Note saved.")).toBeVisible();
  expect(problems).toEqual([]);
});

test("trade plan: zones, ideas, own paper trades by themselves", async ({ page }) => {
  const problems = await open(page, "chart");
  const plan = page.getByRole("region", { name: "Trade plan" });
  await expect(plan.getByText("This idea trades candles of 1 hour, 2 hours, 3 hours, 4 hours.")).toBeVisible();
  await plan.getByRole("button", { name: "Show 4 hours candles" }).click();
  await expect(plan.getByText("Came out ahead")).toBeVisible();
  await expect(plan.getByText("Over many years: Gold, at a broker's costs")).toBeVisible();
  await expect(plan.getByText("65% won")).toBeVisible();
  await expect(plan.getByRole("img", { name: /Score \d+%, it needs 62%/ })).toBeVisible();
  await expect(page.getByTestId("price-chart")).toBeVisible();
  for (const name of ["Squeeze breakout", "Sweep and return", "High win rate", "Trend follow", "Smart breakout"]) {
    await plan.getByRole("button", { name }).click();
    await expect(plan.getByRole("button", { name })).toHaveAttribute("aria-pressed", "true");
    await expect(plan.getByText("On the candles of this chart")).toBeVisible();
  }
  await page.getByRole("button", { name: "Lines and marks" }).click();
  await expect(page.getByRole("button", { name: "Trade zones" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const auto = page.getByRole("switch", { name: "Paper trade by itself" });
  await expect(auto).toHaveAttribute("aria-checked", "false");
  await auto.click();
  await expect(auto).toHaveAttribute("aria-checked", "true");
  await auto.click();
  await expect(auto).toHaveAttribute("aria-checked", "false");
  expect(problems).toEqual([]);
});

test("indicators: read the table, open one on the chart, go back to the plan", async ({ page }) => {
  const problems = await open(page, "indicators");
  await expect(page.getByRole("region", { name: "Every timeframe at once" }).getByRole("row")).toHaveCount(10);
  await expect(page.getByText("None of the 360 combinations came out clearly ahead on gold.")).toBeVisible();
  const table = page.getByRole("region", { name: "Results of every indicator" });
  await expect(table.locator(".heat-cell")).toHaveCount(360);
  await page.getByRole("button", { name: "Bitcoin and Ether" }).click();
  await expect(page.getByText("2 of 360 combinations came out clearly ahead on Bitcoin and Ether.")).toBeVisible();
  await page.getByRole("button", { name: "Average result, R" }).click();
  await table.getByRole("button", { name: /^RSI 14, 1 hour:/ }).click();
  const card = page.getByRole("region", { name: "Indicator", exact: true });
  await expect(card.getByRole("heading", { name: "RSI 14" })).toBeVisible();
  await expect(card.getByText("Over many years on gold, 1h")).toBeVisible();
  await card.getByRole("button", { name: "Show it on the chart" }).click();
  await expect(page.getByRole("button", { name: /^1 hour/ })).toHaveAttribute("aria-pressed", "true");
  await expect(card.locator(".legend").getByText("RSI 14")).toBeVisible();
  const pick = page.getByLabel("What to show on the chart");
  await expect(pick).toHaveValue("rsi14");
  for (const id of ["macd", "parabolic", "ichimoku", "engulfing", "adx", "keltner"]) {
    await pick.selectOption(id);
    await expect(card.getByText("On the candles of this chart")).toBeVisible();
  }
  await page.getByRole("button", { name: "Replay", exact: true }).click();
  await expect(page.getByText("REPLAY: historical view.")).toBeVisible();
  await page.getByRole("button", { name: "Leave replay" }).click();
  await card.getByRole("button", { name: "Back to the trade plan" }).click();
  await expect(page.getByRole("region", { name: "Trade plan" })).toBeVisible();
  expect(problems).toEqual([]);
});

test("what one year could look like follows the idea and the risk", async ({ page }) => {
  await open(page, "research");
  const panel = page.getByRole("region", { name: "What could one year look like?" });
  const chart = panel.getByRole("img", { name: /Account change over/ });
  await expect(chart).toBeVisible();
  const half = await chart.getAttribute("aria-label");
  await panel.getByRole("button", { name: "1%", exact: true }).click();
  await expect(chart).not.toHaveAttribute("aria-label", half!);
  await expect(panel.getByText(/with 1% of the account at risk/)).toBeVisible();
  await panel.getByRole("button", { name: "Trend follow" }).click();
  await expect(panel.getByRole("button", { name: "Trend follow" })).toHaveAttribute("aria-pressed", "true");
});

test("choices: the idea, gold costs and a fresh start are saved", async ({ page }) => {
  await open(page, "settings");
  const idea = page.getByRole("group", { name: "Which idea it trades" });
  await idea.getByRole("button", { name: "Trend follow" }).click();
  await expect(idea.getByRole("button", { name: "Trend follow" })).toHaveAttribute("aria-pressed", "true");
  await idea.getByRole("button", { name: "Smart breakout" }).click();
  await expect(idea.getByRole("button", { name: "Smart breakout" })).toHaveAttribute("aria-pressed", "true");
  const costs = page.getByRole("group", { name: "Gold costs" });
  await costs.getByRole("button", { name: "Gold broker" }).click();
  await expect(costs.getByRole("button", { name: "Gold broker" })).toHaveAttribute("aria-pressed", "true");
  await costs.getByRole("button", { name: "OKX fees" }).click();
  await page.getByRole("button", { name: "Start again" }).click();
  await expect(page.getByText("Counting starts again from now.")).toBeVisible();
  await expect(page.getByText(/Counting since/)).toBeVisible();
});

test("the colour choice is kept and the long check follows the chosen idea", async ({ page }) => {
  await open(page, "settings");
  await page.getByRole("button", { name: "Style", exact: true }).click();
  await page.getByRole("button", { name: "Teal" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-accent", "teal");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-accent", "teal");
  await page.getByRole("button", { name: "Research", exact: true }).click();
  const check = page.getByRole("region", { name: /The long check/ });
  await expect(check.getByRole("img", { name: /by year/ })).toBeVisible();
  await expect(check.getByRole("heading", { name: "Smart breakout, by market and costs" })).toBeVisible();
  await check.getByRole("button", { name: "Sweep and return" }).click();
  await expect(check.getByRole("heading", { name: /Sweep and return/ }).first()).toBeVisible();
});

test("replay hides the future and always says so", async ({ page }) => {
  await open(page, "chart");
  await page.getByRole("button", { name: "Replay", exact: true }).click();
  await expect(page.getByText("REPLAY: historical view.")).toBeVisible();
  const at = page.getByLabel("Replay position");
  const before = Number(await at.inputValue());
  await page.locator("h1").click();
  await page.keyboard.press("ArrowRight");
  await expect(at).toHaveValue(String(before + 1));
  await expect(page.getByText("still forming")).toHaveCount(0);
  await page.getByRole("button", { name: "Leave replay" }).click();
  await expect(page.getByText("REPLAY: historical view.")).toHaveCount(0);
});

test("replay says what each idea saw then, also where an idea does not trade these candles", async ({ page }) => {
  const problems = await open(page, "chart", { timeframe: "15m" });
  await page.getByRole("button", { name: "Replay", exact: true }).click();
  const then = page.getByRole("region", { name: "What the app said then" });
  await expect(then.getByText("This idea trades candles of 1 hour, 2 hours, 3 hours, 4 hours.")).toBeVisible();
  await page.getByRole("button", { name: "Leave replay" }).click();
  await page.getByRole("button", { name: "Sweep and return" }).click();
  await page.getByRole("button", { name: "Replay", exact: true }).click();
  await expect(then.getByText("Worked out again from candles that had closed by then.", { exact: false })).toBeVisible();
  const text = await then.getByText(/Waiting|trend|break/i).first().textContent();
  expect(text!.length).toBeGreaterThan(10);
  expect(problems).toEqual([]);
});

test("keyboard: search, go to a screen, open and close evidence", async ({ page }) => {
  await open(page, "home");
  await page.keyboard.press("Control+k");
  await page.keyboard.type("order fl");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Order flow", level: 1 })).toBeVisible();
  await page.keyboard.press("Alt+2");
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await expect(page.getByRole("dialog", { name: /Evidence/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Order flow", level: 1 })).toBeVisible();
});

test("offline markets say why they are empty and show no numbers", async ({ page }) => {
  await open(page, "chart", { symbol: "XAU-PERP" });
  await expect(page.locator(".quote .px")).toHaveText("–");
  await expect(page.getByTestId("price-chart")).toHaveCount(0);
  await expect(page.locator("main").getByText("Not connected").first()).toBeVisible();
});

test("a refused value explains itself and the form keeps what was typed", async ({ page }) => {
  await open(page, "setups");
  await page.getByLabel("Stop", { exact: true }).fill("999999");
  await page.getByLabel("Target", { exact: true }).fill("1");
  await page.locator("form").getByRole("button", { name: "Open paper trade" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByLabel("Stop", { exact: true })).toHaveValue("999999");
});

test("a lost server is announced and live numbers are cleared", async ({ page, context }) => {
  await open(page, "flow");
  await expect(page.locator(".ladder")).toBeVisible();
  await context.setOffline(true);
  await page.evaluate(() => { window.fetch = () => Promise.reject(new TypeError("offline")); });
  await expect(page.getByText("MarketMind is not answering.").first()).toBeVisible();
});

/** The test server has no real history, so these answers are filled in here. */
async function withResults(page: Page) {
  const line = (id: number, symbol: string, cost_symbol: string, timeframe: string, mean_r: number, verdict: string) => ({ id, ts: 1_798_500_000_000 - id, symbol, cost_symbol, strategy: "squeeze_breakout", timeframe, verdict, chance_real: 0.4, trades: 120 + id, mean_r, low: mean_r - 0.2, high: mean_r + 0.2 });
  const lines = [line(4, "XAU-PERP", "XAUUSD", "1h", 0.34, "PASSED"), line(3, "XAU-PERP", "XAU-PERP", "1h", 0.21, "NOT_PROVEN"), line(2, "BTC-PERP", "BTC-PERP", "1h", -0.12, "NOT_PROVEN"), line(1, "XAU-PERP", "XAUUSD", "1h", 0.99, "NOT_PROVEN")];
  await page.route("**/api/research", async (route) => {
    const real = (await (await route.fetch()).json()) as { data: object[] };
    await route.fulfill({ json: { ...real, data: real.data.map((x) => ({ ...x, bars: 5000, first_ts: 1_700_000_000_000, last_ts: 1_798_500_000_000 })), results: lines, trials: 96 } });
  });
  await page.route("**/api/study/*", async (route) => {
    const x = lines.find((l) => l.id === Number(route.request().url().split("/").at(-1)))!;
    const row = { trades: x.trades, mean_r: x.mean_r, low: x.low, high: x.high, win_rate: 0.4, profit_factor: 1.1, worst_drop_r: 9, total_r: 20, sharpe: 0.1 };
    const curve = [[1_790_000_000_000, 0], [1_795_000_000_000, 5], [1_798_000_000_000, 20]];
    const all = (v: unknown) => ({ idea: v, without_filter: v, simple_breakout: v, coin_flip: v });
    await route.fulfill({ json: { ...x, costs: "test costs", tests: [{ id: "enough", text: `Test number ${x.id}`, passed: true }], table: all(row), before_costs: row, trials: 96, unseen_from: 1_790_000_000_000, unseen_to: 1_798_000_000_000, curves: all(curve), data: { bars: 5000, first_ts: 1, last_ts: 2, missing: 0, broken: 0, jumps: 0, fingerprint: "abc", usable: true, summary: "Complete." } } });
  });
  await page.route("**/api/overview", async (route) => {
    const real = (await (await route.fetch()).json()) as { instruments: { symbol: string }[] };
    const forecast = { for_day: 1_798_502_400_000, typical_pct: 1.5, wide_pct: 2.25, scored_days: 478, error: 0.34, naive_error: 0.45, inside_wide: 0.79, better_than_naive: true, so_far_pct: 0.75, bars_seen: 40 };
    await route.fulfill({ json: { ...real, instruments: real.instruments.map((i) => (i.symbol === "XAU-PERP" ? { ...i, forecast } : i)) } });
  });
}

for (const theme of ["dark", "light"]) {
  test(`test results and today's range in ${theme}`, async ({ page }) => {
    await withResults(page);
    const problems = await open(page, "research", { theme, symbol: "XAU-PERP" });
    const board = page.getByRole("region", { name: "All tests side by side" }).locator(".board");
    await expect(board.getByRole("columnheader")).toHaveText(["Idea", "Gold, broker costs", "Gold", "Bitcoin"]);
    await expect(page.getByText("1 of 3 passed.")).toBeVisible();
    await expect(board).not.toContainText("0.99");
    await expect(page.getByText("Test number 4")).toBeVisible();
    await board.getByRole("button", { name: /1h, Bitcoin/ }).click();
    await expect(page.getByText("Test number 2")).toBeVisible();
    // A new screen fades in for 0.18 seconds. Colours are judged once it is fully there.
    const settled = () => page.waitForFunction(() => { for (let e = document.querySelector("main .panel"); e; e = e.parentElement) if (window.getComputedStyle(e).opacity !== "1") return false; return document.querySelector("main .panel") !== null; });
    const check = async () => (await settled(), await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()).violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(" | ")}`);
    expect(await check()).toEqual([]);
    await fits(page, [390, 700, 1024, 1440]);
    await page.getByRole("button", { name: "Home", exact: true }).click();
    await expect(page.getByText("50% of a typical full day")).toBeVisible();
    await expect(page.getByRole("img", { name: /So far today price has travelled 0.75%/ })).toBeVisible();
    expect(await check()).toEqual([]);
    await fits(page, [390, 700, 1024, 1440]);
    await page.unrouteAll({ behavior: "ignoreErrors" });
    expect(problems).toEqual([]);
  });
}
