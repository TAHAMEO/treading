import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { texts } from "../../scripts/texts";
import { BOOK } from "./book";
import { missing, sayAll, speak, t } from "./say";

beforeEach(() => speak("ur"));
afterEach(() => { speak("en"); missing.clear(); });

describe("one text", () => {
  it("does nothing in English", () => {
    speak("en");
    expect([t("Settings"), t("Trade on paper")]).toEqual(["Settings", "Trade on paper"]);
  });
  it("is looked up whole and keeps the space around it", () => {
    expect(t("Trade on paper")).toBe("Kaghazi trade");
    expect(t("  Trade on paper ")).toBe("  Kaghazi trade ");
  });
  it("carries over what was filled in, in the order the other language needs", () => {
    expect(t("5 of 9 trades are open.")).toBe("9 mein se 5 trades khuli hain.");
    expect(t("Price closed below its range of 55 candles.")).toBe("Price apni 55 candles ki range se neeche band hui.");
  });
  it("never lets a short pattern tear a sentence apart", () => {
    const odd = "Nobody has written this sentence of ours in the book. It goes to sleep.";
    expect(t(odd)).toBe(odd);
    expect(missing.has(odd)).toBe(true);
  });
  it("leaves numbers, dates and unknown words as they are", () => {
    for (const x of ["47,255.6", "2 Jan, 04:35", "Monday 28 December", "3.8 MB", "+0.08 R", "Zzyzx"]) expect(t(x)).toBe(x);
    expect([...missing]).toEqual(["Zzyzx"]);
  });
  it("joins a list only when every part is known", () => {
    expect(t("Trend, Large traders")).toBe("Trend, Bare traders");
    expect(t("Trend, Zzyzx")).toBe("Trend, Zzyzx");
  });
  it("survives characters that mean something to a pattern", () => {
    for (const x of ["a $& b", "$1 (x) [y] {z}", "x".repeat(20000)]) expect(t(x)).toBe(x);
  });
});

describe("a sentence with pieces inside", () => {
  it("is turned as one sentence, and every piece comes back once", () => {
    const bold = { piece: 1 };
    expect(sayAll([bold, " days reached 100 dollars"])).toEqual([bold, " din 100 dollar tak pahunche"].map((x) => x));
  });
  it("leaves pieces alone when no sentence is known", () => {
    const a = {}, b = {};
    expect(sayAll([a, "zz zz", b])).toEqual([a, "zz zz", b]);
  });
  it("works through the element maker, and leaves marked text and code alone", () => {
    render(<div><button aria-label="Show again">Settings</button><p>Look at <b>7</b> of it</p><p translate="no">Settings</p><pre>Settings</pre><p><strong>{17}</strong> days reached 100 dollars</p></div>);
    expect(screen.getByRole("button", { name: "Dobara dikhayein" })).toBeTruthy();
    expect(screen.getAllByText("Settings")).toHaveLength(3);
    expect(screen.getByText(/din 100 dollar tak pahunche/).textContent).toBe("17 din 100 dollar tak pahunche");
  });
});

/** Names, codes and examples that are the same in both languages. */
const SAME = /^(MarketMind|Ctrl K|PDF|Binance|Claude( Code)?|English|Roman Urdu|Khulasa|Iris|Teal|Rose|Gold|Bitcoin|Ether|Health|XAUUSD|Exness-MT5Real8|ollama\.com\/download|POST|Notification|[A-Z][A-Z_\d-]+|No\.|Abhi WAIT kyun hai\?|Is forecast ka .*|Meri sab se .*|Agar spread .*|Kya 20 dollar .*|(-?\d+(px)? ?)+|"JetBrains.*|600 11px.*|\(prefers.*|repeat\(.*|color-mix.*)$/;
const PLACES = /^[\s{},.:;()%+\-–/]*(KB|GB|MB|ms|USD|in|and|stop|score|Stop|Target|Price|In|to|of|at|R|x)?[\s{},.:;()%+\-–/]*(\{\}|stop \{\}|[\s{},.:;()])*$/;

describe("the word book", () => {
  it("knows every sentence the screens can show", () => {
    const lost = [...texts().keys()].filter((x) => BOOK[x] === undefined && !SAME.test(x) && !PLACES.test(x));
    expect(lost).toEqual([]);
  });
  it("fills every place exactly once", () => {
    const wrong = Object.entries(BOOK).filter(([from, to]) => {
      if (from === "{} candle{} ago") return false;
      let i = 0;
      const used = [...to.matchAll(/\{(\d?)\}/g)].map((m) => (m[1] ? Number(m[1]) : ++i)).sort((a, b) => a - b);
      return used.join() !== Array.from({ length: from.split("{}").length - 1 }, (_, n) => n + 1).join();
    });
    expect(wrong).toEqual([]);
  });
  it("uses Latin letters and no long dashes", () => {
    expect(Object.values(BOOK).filter((x) => /[\u0600-\u06ff\u2014]/.test(x))).toEqual([]);
  });
});
