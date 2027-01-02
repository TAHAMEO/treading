import * as fc from "fast-check";
import { expect, it, vi } from "vitest";
import { setZone } from "../lib/format";

vi.mock("lightweight-charts", () => ({ LineStyle: {}, CandlestickSeries: {}, LineSeries: {}, CrosshairMode: {}, TickMarkType: { Year: 0, Month: 1, DayOfMonth: 2, Time: 3, TimeWithSeconds: 4 }, createChart: vi.fn(), createSeriesMarkers: vi.fn() }));
const { TickMarkType } = await import("lightweight-charts");
const { knownAt, tick } = await import("./price");
const { niceStep } = await import("./canvas");

const event = fc.record({
  kind: fc.constantFrom("BOS", "FVG", "SWEEP_LOW"), direction: fc.constantFrom("up" as const, "down" as const), event_ts: fc.nat(1000), confirm_ts: fc.nat(1000), price: fc.constant(1),
  low: fc.constant(1), high: fc.constant(2), ended_ts: fc.option(fc.nat(1000)),
});

it("replay never shows anything that was not known yet", () => {
  void fc.assert(fc.property(fc.array(event), fc.nat(1000), (events, now) => {
    const seen = knownAt(events, now);
    expect(seen.length).toBe(events.filter((e) => e.confirm_ts <= now).length);
    for (const e of seen) {
      expect(e.confirm_ts).toBeLessThanOrEqual(now);
      if (e.ended_ts !== null) expect(e.ended_ts).toBeLessThanOrEqual(now);
    }
  }));
});

it("labels the time axis in the chosen time zone, and daily candles by their own date", () => {
  const midnightUtc = Date.UTC(2026, 6, 14);
  expect(tick(midnightUtc, TickMarkType.DayOfMonth, true)).toBe("14 Jul");
  expect([tick(midnightUtc, TickMarkType.Time, false), tick(midnightUtc, TickMarkType.DayOfMonth, false)]).toEqual(["05:00", "14 Jul 05:00"]);
  setZone("UTC");
  expect([tick(midnightUtc, TickMarkType.Time, false), tick(midnightUtc, TickMarkType.DayOfMonth, false)]).toEqual(["00:00", "14 Jul"]);
  setZone("PKT");
});

it("axis steps are round and give a sensible number of lines", () => {
  void fc.assert(fc.property(fc.double({ min: 1e-4, max: 1e7, noNaN: true }), fc.integer({ min: 1, max: 12 }), (span, count) => {
    const s = niceStep(span, count);
    expect(span / s).toBeLessThanOrEqual(count + 1e-6);
    expect(span / s).toBeGreaterThan(count / 2.6);
  }));
});
