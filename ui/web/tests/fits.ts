import { expect, type Page } from "@playwright/test";

/** Nothing may stick out sideways. When something does, the message names it. */
export async function fits(page: Page, widths: number[]) {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const wide = () => page.evaluate(() => {
      const main = document.querySelector("main")!;
      if (main.scrollWidth <= main.clientWidth) return [];
      const edge = main.getBoundingClientRect().right;
      return [...main.querySelectorAll("*")].filter((e) => e.getBoundingClientRect().right > edge + 0.5 && !e.closest(".table-wrap, .scroll")).slice(0, 6).map((e) => `${e.tagName}.${e.getAttribute("class") ?? ""} ${(e.textContent ?? "").slice(0, 30)}`).concat("too wide");
    });
    // The live chart needs a moment to take on a new width.
    await expect.poll(wide, { message: `sideways scroll at ${width}`, timeout: 2000 }).toEqual([]);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}
