import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { ago, amount, atClock, atDay, atLongDay, atMinute, atShort, atUtcDay, DASH, money, percent, price, quantity, r, setZone, share, signed } from "./format";

describe("numbers", () => {
  it("shows unknown as a dash, never as zero", () => {
    for (const x of [null, undefined, "", Number.NaN, Infinity]) {
      for (const f of [money, signed, percent, share, amount, r]) expect(f(x)).toBe(DASH);
      expect(price(x, 2)).toBe(DASH);
    }
    expect(money(0)).toBe("0.00");
    expect([DASH]).toEqual(["\u2013"]);
  });
  it("keeps every digit of a long amount", () => {
    expect(money("12345678901234567.89")).toBe("12,345,678,901,234,567.89");
  });
  it("always shows direction with a sign", () => {
    expect([signed(1.5), signed(-1.5), signed(0), signed(0.001), signed(-0.001)]).toEqual(["+1.50", "\u22121.50", "0.00", "0.00", "0.00"]);
  });
  it("never shows a sign on a value that rounds to zero", () => {
    void fc.assert(fc.property(fc.double({ min: -1e6, max: 1e6, noNaN: true }), (x) => {
      const t = signed(x);
      expect(/^[+\u2212]/.test(t)).toBe(/[1-9]/.test(t));
      if (t.startsWith("+")) expect(x).toBeGreaterThan(0);
      if (t.startsWith("\u2212")) expect(x).toBeLessThan(0);
    }));
  });
  it("shortens sizes and trims quantities without changing them", () => {
    expect([amount(1234567), amount(12345), amount(250), amount(2.5), amount(0.0125), amount(0)]).toEqual(["1.23M", "12.3K", "250", "2.50", "0.013", "0"]);
    expect([quantity("0.0500"), quantity("100"), quantity("1.000"), quantity(null)]).toEqual(["0.05", "100", "1", DASH]);
  });
  it("describes time passed", () => {
    expect([ago(-5), ago(5000), ago(120_000), ago(3_720_000), ago(2 * 86_400_000)]).toEqual(["0s", "5s", "2m", "1h 2m", "2d"]);
  });
  it("changes unit exactly at the edges", () => {
    expect([amount(1e6), amount(999_999), amount(999_949), amount(1e4), amount(9999), amount(100), amount(99.5), amount(1), amount(0.999)]).toEqual(["1.00M", "1.00M", "999.9K", "10.0K", "9,999", "100", "99.50", "1.00", "0.999"]);
    expect(amount(-12345)).toBe("\u221212.3K");
    const s = 1000, m = 60 * s, h = 60 * m;
    expect([ago(59 * s), ago(60 * s), ago(59 * m + 59 * s), ago(h), ago(24 * h - s), ago(24 * h), ago(47 * h)]).toEqual(["59s", "1m", "59m", "1h 0m", "23h 59m", "1d", "1d"]);
  });
  it("shows shares, percentages and R in their own way", () => {
    expect([percent(0.0125), percent(-0.0125, 1), share(0.256), share(0.256, 1), r(1.5), r("-0.25")]).toEqual(["+1.25%", "\u22121.3%", "26%", "25.6%", "+1.50 R", "\u22120.25 R"]);
    expect([price("3607.85", 1), price(0, 2), quantity("10.50"), quantity("1500")]).toEqual(["3,607.9", "0.00", "10.5", "1500"]);
  });
  it("writes times, and an unknown time as a dash", () => {
    const at = Date.UTC(2026, 6, 4, 21, 5, 7);
    expect([atClock(at), atMinute(at), atShort(at), atDay(at), atLongDay(at)]).toEqual(["02:05:07", "02:05", "5 Jul, 02:05", "5 Jul 2026", "Sunday 5 July"]);
    setZone("UTC");
    expect([atClock(at), atMinute(at), atShort(at), atDay(at), atLongDay(at)]).toEqual(["21:05:07", "21:05", "4 Jul, 21:05", "4 Jul 2026", "Saturday 4 July"]);
    setZone("PKT");
    expect(atUtcDay(Date.UTC(2026, 6, 4, 23, 59))).toBe("4 Jul 2026");
    for (const f of [atClock, atShort, atDay, atUtcDay]) expect([f(null), f(undefined)]).toEqual([DASH, DASH]);
  });
});
