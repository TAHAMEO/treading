import { randomUUID } from "node:crypto";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { fits } from "./fits";

const SCREENS = ["home", "chart", "news", "prediction", "indicators", "flow", "setups", "paper", "risk", "challenge", "ask", "reports", "trades", "research", "records", "connections", "health", "settings"];
const HEAD = { "X-MarketMind": "1" };

async function open(page: Page, hash: string, extra: object = {}) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  await page.addInitScript((x) => {
    sessionStorage.setItem("mm-launched", "1");
    if (!localStorage.getItem("marketmind")) localStorage.setItem("marketmind", JSON.stringify({ state: { theme: "dark", symbol: "DEMO-GOLD", timeframe: "1h", motion: false, welcomed: true, account: "PRACTICE", ...x }, version: 4 }));
  }, extra);
  await page.goto(`/#${hash}`);
  await expect(page.locator("h1").first()).toBeVisible();
  return problems;
}
const command = async (page: Page, type: string, payload: object = {}) => (await (await page.request.post("/api/commands", { headers: HEAD, data: { id: randomUUID(), type, payload } })).json()) as { ok: boolean };

/** The server keeps one language for everybody, so this answer is changed on its way to one page only. */
async function inUrdu(page: Page) {
  await page.route("**/api/overview", async (route) => {
    const real = (await (await route.fetch()).json()) as { settings: object };
    await route.fulfill({ json: { ...real, settings: { ...real.settings, language: "ur" } } });
  });
}

for (const [i, s] of SCREENS.entries()) {
  const theme = i % 2 ? "light" : "dark";
  test(`${s} in Roman Urdu (${theme}) works, fits and is accessible`, async ({ page }) => {
    await inUrdu(page);
    const problems = await open(page, s, { theme, language: "ur" });
    await expect(page.getByRole("button", { name: /Trading rokein/ })).toBeVisible();
    await page.waitForTimeout(1200);
    await fits(page, [1920, 1366, 768, 360]);
    const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(" | ")}`)).toEqual([]);
    expect(problems).toEqual([]);
  });
}

test("first visit: three steps, the language changes at once, and the choices are sent", async ({ page }) => {
  await page.route("**/api/overview", async (route) => {
    const real = (await (await route.fetch()).json()) as { settings: object };
    await route.fulfill({ json: { ...real, settings: { ...real.settings, setup_done: false } } });
  });
  let sent: unknown;
  await page.route("**/api/commands", (r) => { sent = r.request().postDataJSON(); return r.fulfill({ json: { ok: true } }); });
  const problems = await open(page, "home", { welcomed: false });
  const wizard = page.getByRole("dialog");
  await wizard.getByRole("button", { name: "Next" }).click();
  await expect(wizard.getByText("Processors")).toBeVisible();
  await expect(wizard.getByText(/No live prices yet/)).toBeVisible();
  await wizard.getByRole("button", { name: "Back" }).click();
  await wizard.getByRole("button", { name: "Roman Urdu" }).click();
  await wizard.getByRole("button", { name: "Agla" }).click();
  await expect(wizard.getByRole("heading", { name: "Aap ka computer" })).toBeVisible();
  await wizard.getByRole("button", { name: "Agla" }).click();
  await wizard.getByRole("button", { name: "Ether" }).click();
  await wizard.getByRole("spinbutton").fill("5");
  await expect(wizard.getByRole("button", { name: "Shuru", exact: true })).toBeDisabled();
  await wizard.getByRole("spinbutton").fill("250");
  await wizard.getByRole("button", { name: "Shuru", exact: true }).click();
  await expect(wizard).toHaveCount(0);
  expect(sent).toMatchObject({ type: "FIRST_RUN", payload: { language: "ur", watchlist: ["XAU-PERP", "BTC-PERP"], balance: "250", auto_paper: true } });
  expect(problems).toEqual([]);
});

test("ask: an answer with its sources, an unknown question gets help, a wrong one is not lost", async ({ page }) => {
  const problems = await open(page, "ask");
  await page.getByRole("button", { name: "What if the spread doubles?" }).click();
  await expect(page.getByText(/double costs/).first()).toBeVisible();
  await expect(page.getByRole("list", { name: "Where this comes from" }).first()).toBeVisible();
  await page.getByLabel("Your question").fill("Tell me a joke");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/only answer from the app's own records/)).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveValue("");
  await page.getByRole("list", { name: "Where this comes from" }).first().getByRole("button").first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Ask" })).toHaveCount(0);
  expect(problems).toEqual([]);
});

test("20 to 100: start, one at a time, no second pocket, end; the dice game keeps count", async ({ page }) => {
  await command(page, "END_CHALLENGE");
  const problems = await open(page, "challenge");
  await expect(page.getByRole("img", { name: "Of 100 days, 17 reached the goal, 79 lost everything, 4 ended in between" })).toBeVisible();
  await page.getByRole("button", { name: "Start on paper" }).click();
  await expect(page.getByRole("img", { name: "The account is at 20.00 on the way from 20.00 to 100.00" })).toBeVisible();
  expect((await command(page, "BEGIN_CHALLENGE")).ok).toBe(false);
  expect((await command(page, "ADD_ENTRY", { ledger: "CHALLENGE", kind: "DEPOSIT", amount: "50" })).ok).toBe(false);
  await page.getByRole("group", { name: "Risk per trade" }).getByRole("button", { name: "2%", exact: true }).click();
  await expect(page.getByRole("group", { name: "Risk per trade" }).getByRole("button", { name: "2%", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Play 30 days" }).click();
  await page.getByRole("button", { name: "Play one day" }).click();
  await expect(page.getByText(/^31 days:/)).toBeVisible();
  await page.getByRole("button", { name: "End the challenge" }).click();
  await expect(page.getByRole("button", { name: "Start on paper" })).toBeVisible();
  expect(problems).toEqual([]);
});

test("20 to 100: a signal that was left out says why", async ({ page }) => {
  await page.route("**/api/challenge", async (route) => {
    const real = (await (await route.fetch()).json()) as object;
    const current = { id: 1, started_ts: 1_798_846_451_367, ended_ts: null, start: "20", goal: "100", end: null, ending: null };
    await route.fulfill({ json: { ...real, current, left_out: { ts: 1_798_846_451_367, what: "Bitcoin perpetual (OKX), 2h", text: "The market is closed." } } });
  });
  await open(page, "challenge");
  await expect(page.getByText(/Left out at 2 Jan, 04:34: Bitcoin perpetual \(OKX\), 2h\./)).toContainText("The market is closed.");
});

test("reports: each time span, own days, and three files that are what they say", async ({ page }) => {
  const problems = await open(page, "reports");
  const span = page.getByRole("group", { name: "Time" }).or(page.locator("header + * .seg, .page .seg")).filter({ hasText: "Quarter" }).first();
  for (const name of ["Month", "Quarter", "All", "Today"]) {
    await span.getByRole("button", { name, exact: true }).click();
    await expect(span.getByRole("button", { name, exact: true })).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("region", { name: "Khulasa" })).toBeVisible();
  }
  for (const [name, ending, start] of [["PDF", "pdf", "%PDF"], ["Spreadsheet", "csv", ""], ["Web page", "html", "<!"]] as const) {
    const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name }).or(page.getByRole("button", { name })).first().click()]);
    expect(file.suggestedFilename()).toMatch(new RegExp(`\\.${ending}$`));
    const { readFile } = await import("node:fs/promises");
    const body = await readFile(await file.path());
    expect(body.length).toBeGreaterThan(20);
    expect(body.toString("latin1").toLowerCase().startsWith(start.toLowerCase())).toBe(true);
  }
  expect(problems).toEqual([]);
});

test("health: work on and off, a locked copy out, a wrong password and the right one back in", async ({ page }) => {
  const problems = await open(page, "health");
  const work = page.getByRole("switch", { name: "Automatic work" });
  await work.click();
  await expect(page.getByText("Automatic work is paused.")).toBeVisible();
  await expect(page.getByRole("cell", { name: "Paused" }).first()).toBeVisible();
  await work.click();
  await expect(page.getByText("Automatic work is on.")).toBeVisible();
  await page.getByLabel("Password for the copy").fill("long enough word");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Save a copy" }).click()]);
  expect(file.suggestedFilename()).toMatch(/\.mmbackup$/);
  const path = await file.path();
  await page.getByLabel("Password for the copy").fill("not the password");
  await page.locator('input[type="file"]').setInputFiles({ name: "x.mmbackup", mimeType: "application/octet-stream", buffer: await (await import("node:fs/promises")).readFile(path) });
  await expect(page.locator(".toast.bad, [role=alert]").first()).toBeVisible();
  await page.getByLabel("Password for the copy").fill("long enough word");
  await page.locator('input[type="file"]').setInputFiles({ name: "x.mmbackup", mimeType: "application/octet-stream", buffer: await (await import("node:fs/promises")).readFile(path) });
  await expect(page.getByText(/A copy is waiting/)).toBeVisible();
  await page.getByRole("button", { name: "Keep today's records" }).click();
  await expect(page.getByText(/A copy is waiting/)).toHaveCount(0);
  expect(problems.filter((x) => !x.includes("400"))).toEqual([]);
});

test("what if: another risk is worked out and nothing is saved", async ({ page }) => {
  await command(page, "ADD_ENTRY", { ledger: "PRACTICE", kind: "DEPOSIT", amount: "10000" });
  const problems = await open(page, "risk");
  const panel = page.getByRole("region", { name: "What if I risk more or less?" });
  await panel.getByLabel("Entry").fill("3000");
  await panel.getByLabel("Stop").fill("2970");
  await expect(panel.getByText("Loss, USD")).toBeVisible();
  const before = await panel.getByRole("row").nth(1).textContent();
  await panel.getByRole("slider").fill("2");
  await expect.poll(() => panel.getByRole("row").nth(1).textContent()).not.toBe(before);
  await expect(panel.getByText(/Your saved risk is 0.25%|Your saved risk is 0.5%/)).toBeVisible();
  await panel.getByLabel("Stop").fill("3100");
  await expect(panel.getByRole("status")).toContainText("wrong side");
  expect(problems).toEqual([]);
});

test("journal: labels and a picture stay with the trade, a wrong file is refused", async ({ page }) => {
  await command(page, "ADD_ENTRY", { ledger: "PRACTICE", kind: "DEPOSIT", amount: "10000" });
  const problems = await open(page, "setups");
  const now = Number((await page.locator(".quote .px").textContent())!.replaceAll(",", ""));
  await page.getByLabel("Stop", { exact: true }).fill((now - 15).toFixed(1));
  await page.getByLabel("Target", { exact: true }).fill((now + 40).toFixed(1));
  await page.getByLabel("Why? (for your journal)").fill("Journal test");
  await page.locator("form").getByRole("button", { name: "Open paper trade" }).click();
  await expect(page.getByText("Paper trade opened.")).toBeVisible();
  await page.getByRole("button", { name: "Paper trading" }).click();
  await page.getByRole("button", { name: "Close now" }).first().click();
  await expect(page.getByText("You closed it").first()).toBeVisible();
  await page.getByRole("button", { name: "Note", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "Planned and real" })).toBeVisible();
  await page.getByLabel("Labels").fill("followed plan, too early");
  await page.getByRole("button", { name: "Save labels" }).click();
  await expect(page.getByText("Labels saved.")).toBeVisible();
  const box = page.locator('.page input[type="file"]');
  await box.setInputFiles({ name: "x.png", mimeType: "image/png", buffer: Buffer.from("not a picture") });
  await expect(page.getByText("Only PNG and JPEG pictures can be added.")).toBeVisible();
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
  await box.setInputFiles({ name: "x.png", mimeType: "image/png", buffer: png });
  await expect(page.getByRole("img", { name: "What you saved for this trade" })).toBeVisible();
  await page.getByRole("button", { name: "Remove the picture" }).click();
  await expect(page.getByRole("img", { name: "What you saved for this trade" })).toHaveCount(0);
  expect(problems).toEqual([]);
});

test("the clock changes between Pakistan time and UTC and stays that way", async ({ page }) => {
  await open(page, "home");
  const clock = page.locator(".top .clock");
  await expect(clock).toContainText("PKT");
  await clock.click();
  await expect(clock).toContainText("UTC");
  await page.reload();
  await expect(clock).toContainText("UTC");
});

test("no answer of the server can run as a program in the page", async ({ page }) => {
  const problems = await open(page, "ask");
  await page.getByLabel("Your question").fill('<img src=x onerror="window.hit=1"><script>window.hit=1</script>');
  await page.keyboard.press("Enter");
  await expect(page.locator(".question").first()).toContainText("<img src=x");
  expect(await page.evaluate(() => (window as { hit?: number }).hit)).toBeUndefined();
  expect(problems).toEqual([]);
});
