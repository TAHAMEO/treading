"""Draws the graphs of docs/REPORT_EN.md as plain SVG files.

They come from the long check, the indicator table and docs/quality/measurements_4.0.json.
"""

import json
from html import escape
from pathlib import Path

from marketmind.engine.insight import expect
from marketmind.features.indicators import INDICATORS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images" / "report"
BLUE, ORANGE, GREY, TRACK = "#257de0", "#f47230", "#8a8a8a", "#e4e7ee"
INK, SOFT, LINE = "#191919", "#666666", "#d9dbe0"
WIDTH = 760


class Svg:
    def __init__(self, height: int, title: str) -> None:
        self.height, self.title = height, title
        self.parts: list[str] = []

    def text(
        self, x: float, y: float, text: str, size: int = 13, color: str = INK, anchor: str = "start", bold: bool = False
    ) -> None:
        look = f'font-size="{size}" fill="{color}" text-anchor="{anchor}"' + (' font-weight="600"' if bold else "")
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" {look}>{escape(text)}</text>')

    def bar(self, x: float, y: float, w: float, h: float, color: str, tip: str = "", r: float = 3) -> None:
        inner = f"<title>{escape(tip)}</title>" if tip else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h:.1f}" rx="{r}" fill="{color}">{inner}</rect>'
        )

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str = LINE, width: float = 1) -> None:
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}"/>'
        )

    def save(self, name: str) -> None:
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {self.height}" '
            f'width="{WIDTH}" height="{self.height}" '
            f'role="img" aria-label="{escape(self.title)}" font-family="Inter, Segoe UI, system-ui, sans-serif">'
        )
        back = f'<rect width="{WIDTH}" height="{self.height}" fill="#ffffff"/>'
        (OUT / f"{name}.svg").write_text(f"{head}{back}{''.join(self.parts)}</svg>\n", encoding="utf-8")


def signed(x: float, digits: int = 2) -> str:
    return f"{x:+.{digits}f}".replace("-", "−")


def won_lost(rows: list[tuple[str, dict]]) -> None:
    s = Svg(36 + 42 * len(rows), "Share of trades won and lost by each idea in the long check")
    x0, w = 200, 420
    s.bar(x0, 10, 12, 10, BLUE)
    s.text(x0 + 18, 19, "Won", 12, SOFT)
    s.bar(x0 + 70, 10, 12, 10, ORANGE)
    s.text(x0 + 88, 19, "Lost", 12, SOFT)
    for i, (name, r) in enumerate(rows):
        y, won = 36 + i * 42, w * r["win_rate"]
        s.text(x0 - 14, y + 17, name, 13, INK, "end", not name.startswith(" "))
        s.bar(x0, y + 3, won - 1, 20, BLUE, f"{name}: won {r['win_rate']:.1%}")
        s.bar(x0 + won + 1, y + 3, w - won - 1, 20, ORANGE, f"{name}: lost {1 - r['win_rate']:.1%}")
        s.text(x0 + 8, y + 18, f"{r['win_rate']:.0%}", 13, "#ffffff", bold=True)
        s.text(x0 + w - 8, y + 18, f"{1 - r['win_rate']:.0%}", 13, INK, "end", True)
        s.text(x0 + w + 12, y + 17, f"{r['trades']:,} trades", 12, SOFT)
    s.save("won-lost")


def averages(rows: list[tuple[str, dict]]) -> None:
    low, high = -0.2, 0.3
    x0, w = 200, 420
    s = Svg(64 + 34 * len(rows), "Average result per trade with its likely range")

    def at(v: float) -> float:
        return x0 + w * (v - low) / (high - low)

    bottom = 20 + 34 * len(rows)
    for v in (-0.2, -0.1, 0.0, 0.1, 0.2, 0.3):
        s.line(at(v), 12, at(v), bottom, INK if v == 0 else LINE)
        s.text(at(v), bottom + 17, "0" if v == 0 else signed(v, 1), 12, SOFT, "middle")
    s.text(at(0.05), bottom + 36, "Average result per trade after costs, in R (1 R = the amount risked)", 12, SOFT, "middle")
    for i, (name, r) in enumerate(rows):
        y, color = 30 + i * 34, BLUE if r["low"] > 0 else ORANGE if r["high"] < 0 else GREY
        s.text(x0 - 14, y + 4, name, 13, INK, "end", not name.startswith(" "))
        s.line(at(r["low"]), y, at(r["high"]), y, color, 3)
        s.parts.append(
            f'<circle cx="{at(r["mean_r"]):.1f}" cy="{y}" r="6" fill="{color}" stroke="#fff" stroke-width="2">'
            f"<title>{escape(name)}: {signed(r['mean_r'], 3)} R</title></circle>"
        )
        s.text(x0 + w + 12, y + 4, f"{signed(r['mean_r'])} R", 13, INK, bold=True)
    s.save("averages")


def years(rows: list[dict]) -> None:
    s = Svg(250, "Smart breakout, average result per trade in each year")
    x0, zero, step, scale = 40, 185, 78, 360
    s.line(x0 - 10, zero, WIDTH - 20, zero, INK)
    for i, row in enumerate(rows):
        year, mean, trades = row["year"], row["mean_r"], row["trades"]
        x, h = x0 + i * step, abs(mean) * scale
        up = mean > 0
        s.bar(x, zero - h if up else zero, 44, h, BLUE if up else ORANGE, f"{year}: {signed(mean, 3)} R, {trades} trades")
        s.text(x + 22, zero - h - 7 if up else zero + h + 16, signed(mean), 13, INK, "middle", True)
        s.text(x + 22, 236, str(year), 12, SOFT, "middle")
    s.text(x0 - 10, 16, "Average R per trade, gold, Bitcoin and Ether, after costs", 12, SOFT)
    s.save("years")


def one_year(e: dict) -> None:
    """The spread of 4,000 possible years: half of them in the darker band, nine of ten in the lighter one."""
    s = Svg(300, "What one year of Smart breakout could look like")
    x0, x1, y0, y1, low, high = 56, 620, 262, 34, -5, 25

    def at(n: float, v: float) -> str:
        return f"{x0 + (x1 - x0) * n / e['points'][-1]:.1f},{y0 - (y0 - y1) * (v * 100 - low) / (high - low):.1f}"

    for v in (-5, 0, 5, 10, 15, 20, 25):
        y = float(at(0, v / 100).split(",")[1])
        s.line(x0, y, x1, y, INK if v == 0 else LINE)
        s.text(x0 - 8, y + 4, f"{v}%".replace("-", "−"), 12, SOFT, "end")
    for inner, outer, color in ((0, 4, "#d6e7fb"), (1, 3, "#a9cdf5")):
        up = [at(n, v) for n, v in zip(e["points"], e["fan"][outer], strict=True)]
        down = [at(n, v) for n, v in zip(e["points"], e["fan"][inner], strict=True)]
        s.parts.append(f'<polygon points="{" ".join(up + down[::-1])}" fill="{color}"/>')
    middle = " ".join(at(n, v) for n, v in zip(e["points"], e["fan"][2], strict=True))
    s.parts.append(f'<polyline points="{middle}" fill="none" stroke="{BLUE}" stroke-width="2"/>')
    for name, v in (("Good year", e["good"]), ("Middle", e["typical"]), ("Bad year", e["bad"])):
        y = float(at(0, v).split(",")[1])
        s.text(x1 + 10, y + 4, f"{name} {signed(v * 100, 1)}%", 13, INK, bold=True)
    s.text(x0, 16, "Change of the account at 0.5% risk per trade, after costs", 12, SOFT)
    s.text(x0, y0 + 24, "Start of the year", 12, SOFT)
    s.text(x1, y0 + 24, f"After {e['trades']} trades", 12, SOFT, "end")
    s.save("one-year")


def heat(name: str, title: str, times: list[str], rows: list[tuple[str, dict]]) -> None:
    """Every indicator on every candle length. The number is the share won, the colour is what was left after costs."""
    x0, w, h = 190, 60, 24
    s = Svg(64 + h * len(rows), title)
    for i, t in enumerate(times):
        s.text(x0 + i * w + w / 2, 18, t, 12, SOFT, "middle")
    for j, (what, cells) in enumerate(rows):
        y = 28 + j * h
        s.text(x0 - 12, y + 16, what, 12, INK, "end")
        for i, t in enumerate(times):
            c = cells[t]
            strength = min(abs(c["mean_r"]) / 0.2, 1)
            end = (37, 125, 224) if c["mean_r"] > 0 else (244, 114, 48)
            color = "#" + "".join(f"{round(240 + (v - 240) * strength):02x}" for v in end)
            tip = f"{what}, {t}: won {c['win_rate']:.0%}, {signed(c['mean_r'], 3)} R, {c['trades']:,} trades"
            s.bar(x0 + i * w + 1, y + 1, w - 2, h - 2, color, tip)
            s.text(x0 + i * w + w / 2, y + 16, f"{c['win_rate']:.0%}", 12, INK, "middle", c["verdict"] == "EARNED")
    y = 28 + h * len(rows) + 10
    s.bar(x0, y, 12, 12, BLUE)
    s.text(x0 + 18, y + 11, "Earned after costs", 12, SOFT)
    s.bar(x0 + 160, y, 12, 12, ORANGE)
    s.text(x0 + 178, y + 11, "Lost after costs", 12, SOFT)
    s.text(x0 + 310, y + 11, "Number = share won. Bold = clearly ahead.", 12, SOFT)
    s.save(name)


def caught(rows: list[dict]) -> None:
    s = Svg(40 + 40 * len(rows), "Share of deliberate mistakes noticed by the tests")
    x0, w = 270, 380
    for i, r in enumerate(rows):
        y = 14 + i * 40
        s.text(x0 - 14, y + 16, r["what"], 13, INK, "end")
        s.bar(x0, y + 4, w, 16, TRACK)
        s.bar(x0, y + 4, w * r["share"] / 100, 16, BLUE, f"{r['what']}: {r['share']}%")
        s.text(x0 + w + 12, y + 17, f"{r['share']}%", 13, INK, bold=True)
    s.save("caught")


def dial(rows: list[dict]) -> None:
    """Two panels with one row each per target: the share won, and beside it what was left."""
    s = Svg(64 + 34 * len(rows), "The same trades with nearer and farther targets: share won, and the average result")
    left, right, w = 120, 450, 210
    s.text(left, 20, "Won", 13, INK, bold=True)
    s.text(right, 20, "Left per trade after costs", 13, INK, bold=True)
    most = max(r["mean_r"] for r in rows)
    for i, r in enumerate(rows):
        y, chosen = 34 + i * 34, r["target"] == 0.5
        s.text(left - 14, y + 15, f"{r['target']:g} R", 13, INK, "end", chosen)
        s.bar(left, y + 3, w, 16, TRACK)
        s.bar(left, y + 3, w * r["won"], 16, GREY, f"Target {r['target']} R: won {r['won']:.1%}")
        s.text(left + w + 10, y + 16, f"{r['won']:.0%}", 13, INK, bold=True)
        color = BLUE if r["mean_r"] > 0 else ORANGE
        s.bar(
            right,
            y + 3,
            max(2, w * abs(r["mean_r"]) / most),
            16,
            color,
            f"Target {r['target']} R: {signed(r['mean_r'], 3)} R",
        )
        s.text(right + max(2, w * abs(r["mean_r"]) / most) + 10, y + 16, f"{signed(r['mean_r'], 3)} R", 13, INK, bold=True)
    s.text(
        left,
        34 + 34 * len(rows) + 18,
        "Rows: where the trade is closed in profit. 1 R is the amount risked. Bold is in the app.",
        12,
        SOFT,
    )
    s.save("dial")


def news(rows: list[dict]) -> None:
    s = Svg(40 + 32 * len(rows), "How much farther gold moves in the half hour after each kind of news")
    x0, w, most = 300, 340, 6
    s.text(x0, 16, "Times the usual move of that half hour", 12, SOFT)
    for i, r in enumerate(rows):
        y = 26 + i * 32
        s.text(x0 - 14, y + 15, r["what"], 13, INK, "end")
        s.bar(x0, y + 3, w * r["times"] / most, 16, BLUE, f"{r['what']}: {r['move_pct']}% against {r['usual_pct']}%")
        s.text(x0 + w * r["times"] / most + 10, y + 16, f"{r['times']:.1f}x", 13, INK, bold=True)
    s.line(x0 + w / most, 24, x0 + w / most, 26 + 32 * len(rows), INK)
    s.save("news")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    research = ROOT / "marketmind" / "research"
    m = json.loads((ROOT / "docs" / "quality" / "measurements_4.0.json").read_text(encoding="utf-8"))
    ideas = json.loads((research / "long_check.json").read_text(encoding="utf-8"))["ideas"]
    table = json.loads((research / "indicator_check.json").read_text(encoding="utf-8"))
    smart, trend, often = ideas["smart_breakout"], ideas["trend_follow"], ideas["high_win_rate"]
    names = {"gold_broker": "Gold, broker costs", "gold_okx": "Gold, OKX fees", "crypto": "Bitcoin and Ether"}
    won_lost([
        ("High win rate (new)", often["all"]), ("Smart breakout", smart["all"]), ("Trend follow", trend["all"]),
        ("Squeeze breakout", ideas["squeeze_breakout"]["all"]), ("Sweep and return", ideas["sweep_reversal"]["all"]),
    ])  # fmt: skip
    averages([
        ("Smart breakout", smart["all"]), *((f"   {names[g]}", r) for g, r in smart["groups"].items()),
        ("   without the score", smart["without_filter"]),
        ("High win rate", often["all"]), *((f"   {names[g]}", r) for g, r in often["groups"].items()),
        ("   without the score", often["without_filter"]),
        ("Trend follow", trend["all"]), *((f"   {names[g]}", r) for g, r in trend["groups"].items()),
        ("   without the score", trend["without_filter"]),
        ("Squeeze breakout", ideas["squeeze_breakout"]["all"]), ("Sweep and return", ideas["sweep_reversal"]["all"]),
    ])  # fmt: skip
    years(smart["years"])
    one_year(expect("smart_breakout", 0.5))
    for market, title in (("gold", "Gold"), ("crypto", "Bitcoin and Ether")):
        rows = [(INDICATORS[k].name, cells) for k, cells in table["markets"][market]["table"].items()]
        heat(f"indicators-{market}", f"{title}: every indicator on every candle length", table["times"], rows)
    dial(json.loads((research / "win_dial.json").read_text(encoding="utf-8"))["rows"])
    events = json.loads((ROOT / "marketmind" / "news" / "effects.json").read_text(encoding="utf-8"))["events"]
    wanted = m["news"]
    found = {e["what"]: e for e in (events.values() if isinstance(events, dict) else events)}
    news([found[x] for x in wanted])
    caught(m["caught"])


if __name__ == "__main__":
    main()
