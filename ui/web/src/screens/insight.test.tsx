import { render, screen } from "@testing-library/react";
import * as fc from "fast-check";
import { describe, expect, it, vi } from "vitest";
import type { IndicatorCell, LongSummary } from "../lib/types";

vi.mock("lightweight-charts", () => ({ LineStyle: {}, TickMarkType: {} }));
const { agreeText } = await import("./Frames");
const { shade, verdictLine } = await import("./Indicators");
const { ScoreCard, worth, YearBars } = await import("./Plan");

const cell = (verdict: IndicatorCell["verdict"], trades = 100): IndicatorCell => ({ trades, win_rate: 0.5, mean_r: -0.1, low: -0.2, high: 0.1, before_costs: 0, verdict });

describe("words that sum up numbers", () => {
  it("says how far the timeframes agree, and never hides a disagreement", () => {
    expect(agreeText({ up: 0, down: 0, all: 0 })).toBe("Waiting for candles.");
    expect(agreeText({ up: 9, down: 0, all: 9 })).toBe("All 9 timeframes point up.");
    expect(agreeText({ up: 5, down: 4, all: 9 })).toBe("The timeframes disagree: 5 point up, 4 down.");
    expect(agreeText({ up: 2, down: 7, all: 9 })).toBe("7 of 9 timeframes point down.");
    void fc.assert(fc.property(fc.nat(9), fc.nat(9), (up, down) => {
      fc.pre(up + down > 0 && up + down <= 9);
      const text = agreeText({ up, down, all: 9 });
      if (up < 9 && down < 9 && Math.abs(up - down) > 1) expect(text).toContain(up > down ? `${up} of 9 timeframes point up` : `${down} of 9 timeframes point down`);
    }));
  });
  it("counts the table of indicators exactly", () => {
    render(<p>{verdictLine({ a: { "1h": cell("LOST", 1000), "4h": cell("UNCLEAR") }, b: { "1h": cell("LOST"), "4h": cell("TOO_FEW", 5) } }, "gold")}</p>);
    expect(screen.getByText("None of the 4 combinations came out clearly ahead on gold.")).toBeTruthy();
    expect(screen.getByText(/2 lost money, 2 are too close to call. That is 1,205 trades/)).toBeTruthy();
    render(<p>{verdictLine({ a: { "1h": cell("EARNED"), "4h": cell("LOST") } }, "crypto")}</p>);
    expect(screen.getByText("1 of 2 combinations came out clearly ahead on crypto.")).toBeTruthy();
  });
  it("calls an idea ahead only when even its low end is above zero", () => {
    const x = (low: number, high: number) => worth({ low, high } as LongSummary)[0];
    expect([x(0.01, 0.2), x(-0.01, 0.2), x(0, 0.2), x(-0.3, -0.1)]).toEqual(["Came out ahead", "Not proven", "Not proven", "Lost money"]);
  });
});

it("colours results by sign and size, and leaves zero and unknown plain", () => {
  expect([shade(null), shade(0)]).toEqual([undefined, undefined]);
  expect(shade(0.1)).toContain("--up");
  expect(shade(-0.1)).toContain("--down");
  const deep = (v: number) => Number(/ (\d+)%/.exec(shade(v)!)![1]);
  expect(deep(0.05)).toBeLessThan(deep(0.2));
  expect(deep(5)).toBe(deep(0.25));
});

it("shows a score with what it needs and why", () => {
  render(<ScoreCard b={{ ts: 1_790_000_000_000, side: "short", score: 0.55, needed: 0.62, liked: false, price: 100, reasons: [{ text: "Most timeframes point the same way", helps: true }, { text: "A weak candle", helps: false }] }} />);
  expect(screen.getByRole("img", { name: "Score 55%, it needs 62%" })).toBeTruthy();
  expect(screen.getByText("Not good enough")).toBeTruthy();
  expect(screen.getAllByLabelText(/Helps|Hurts/).map((x) => x.textContent)).toEqual(["+", "\u2212"]);
});

it("puts every bar's number into words too", () => {
  render(<YearBars what="year" rows={[{ name: "2025", mean: 0.14, trades: 192 }, { name: "2026", mean: -0.01, trades: 1190 }]} />);
  expect(screen.getByRole("img", { name: "Average result per trade by year: 2025 +0.14 R, 2026 \u22120.01 R" })).toBeTruthy();
  expect(screen.getByTitle("2026: \u22120.01 R per trade, 1,190 trades")).toBeTruthy();
});
