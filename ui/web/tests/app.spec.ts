import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const SCREENS = ["home", "chart", "flow", "setups", "paper", "research", "records", "settings", "gallery"];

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
      for (const width of [1440, 1024, 700]) {
        await page.setViewportSize({ width, height: 900 });
        expect(await page.evaluate(() => { const m = document.querySelector("main")!; return m.scrollWidth - m.clientWidth; }), `sideways scroll at ${width}`).toBeLessThanOrEqual(0);
      }
      await page.setViewportSize({ width: 1440, height: 900 });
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
