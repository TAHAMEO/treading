import * as fc from "fast-check";
import { describe, expect, it, vi } from "vitest";
import type { LongResult, OpenTrade, PlanFit } from "../lib/types";

vi.mock("lightweight-charts", () => ({}));
const { freeSpot, indexAt, worthShowing } = await import("./zones");
const { boxes } = await import("../screens/Plan");

const HOUR = 3_600_000;
const idea = (x: Partial<PlanFit> = {}): PlanFit => ({
  id: "trend_follow", name: "Trend follow", idea: "", timeframes: ["4h"], research: "NOT_TESTED", fits: true, text: "", signal: false, running: null, since: 0, long_check: {} as LongResult, last_break: null, auto: true,
  levels: [{ side: "long", price: 110, stop: 100, target: null, half: null }, { side: "short", price: 90, stop: 100, target: null, half: null }],
  trades: [{ side: "long", from: 0, to: 2 * HOUR, entry: 100, exit: 104, stop: 98, r: 1.5, reason: "STOP", half_ts: null }, { side: "short", from: 3 * HOUR, to: 5 * HOUR, entry: 100, exit: 101, stop: 101, r: -1, reason: "STOP", half_ts: null }],
  score: { trades: 2, wins: 1, losses: 1, win_rate: 0.5, average_win: 1.5, average_loss: -1, mean_r: 0.25, total_r: 0.5 }, ...x,
});
const own = { id: 7, strategy: "trend_follow", side: "long", opened_ts: HOUR, entry: "105", stop: "101", target: null, half: null, half_ts: 0 } as OpenTrade;
const all = { plan: true, past: true };
const kinds = (b: { kind: string; label: string }[]) => b.map((x) => `${x.kind} ${x.label}`);

describe("what the chart draws", () => {
  it("shows waiting levels and finished trades with their results", () => {
    expect(kinds(boxes(idea(), [], HOUR, null, all))).toEqual(["past +1.50 R", "past \u22121.00 R", "wait Buy above", "wait Sell below"]);
    expect(kinds(boxes(idea(), [], HOUR, null, { plan: false, past: false }))).toEqual([]);
    expect(boxes(undefined, [], HOUR, null, all)).toEqual([]);
  });
  it("names a fresh signal and the sweep idea in their own words", () => {
    const [level] = idea().levels;
    expect(kinds(boxes(idea({ signal: true, levels: [level!], trades: [] }), [], HOUR, null, all))).toEqual(["wait Buy now, near"]);
    expect(kinds(boxes(idea({ id: "sweep_reversal", trades: [] }), [], HOUR, null, all))).toEqual(["wait Buy back above", "wait Sell back below"]);
  });
  it("draws the owner's own trade instead of the rule's trade or its levels", () => {
    const running = { side: "long" as const, from: 0, to: HOUR, entry: 100, exit: 103, stop: 99, r: 0.5, reason: "OPEN", half_ts: null };
    expect(kinds(boxes(idea({ running, levels: [], trades: [] }), [], HOUR, null, all))).toEqual(["open Rule bought"]);
    const got = boxes(idea({ running, trades: [] }), [own], HOUR, null, all);
    expect(kinds(got)).toEqual(["open Paper trade 7"]);
    expect([got[0]!.entry, got[0]!.stop, got[0]!.target]).toEqual([105, 101, null]);
    expect(kinds(boxes(idea({ trades: [] }), [{ ...own, strategy: "own" }], HOUR, null, all))).toEqual(["wait Buy above", "wait Sell below", "open Paper trade 7"]);
  });
  it("shows where half is closed, until it has been", () => {
    const [level] = idea().levels;
    expect(boxes(idea({ levels: [{ ...level!, half: 115 }], trades: [] }), [], HOUR, null, all).map((b) => b.half)).toEqual([115]);
    expect(boxes(undefined, [{ ...own, half: "107" }, { ...own, half: "107", half_ts: 5 }], HOUR, null, all).map((b) => b.half)).toEqual([107, null]);
  });
  it("shows nothing from the future in replay", () => {
    void fc.assert(fc.property(fc.integer({ min: 0, max: 8 * HOUR }), (now) => {
      const seen = boxes(idea(), [own], HOUR, now, all);
      expect(seen.every((b) => b.kind === "past" && b.to! + HOUR <= now)).toBe(true);
      expect(seen.length).toBe([2, 5].filter((h) => (h + 1) * HOUR <= now).length);
    }));
  });
});

it("finds the candle that holds a moment", () => {
  void fc.assert(fc.property(fc.uniqueArray(fc.nat(10_000), { minLength: 1 }), fc.nat(10_000), (raw, ts) => {
    const times = raw.sort((a, b) => a - b);
    expect(indexAt(times, ts)).toBe(Math.max(0, times.filter((t) => t <= ts).length - 1));
  }));
});

it("never prints two labels on top of each other", () => {
  void fc.assert(fc.property(fc.array(fc.integer({ min: 0, max: 200 }), { maxLength: 9 }), (ys) => {
    const used: number[] = [];
    ys.forEach((y) => freeSpot(y, used));
    const sorted = used.sort((a, b) => a - b);
    for (let i = 1; i < sorted.length; i++) expect(sorted[i]! - sorted[i - 1]!).toBeGreaterThanOrEqual(14);
  }));
});

it("does not squash the candles for a level that is far away", () => {
  expect(worthShowing([95, 111, 121.9, 122.1, 77.9, 78.1], 100, 110)).toEqual([95, 111, 121.9]);
});
