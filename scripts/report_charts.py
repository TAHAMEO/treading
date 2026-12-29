"""Draws the graphs of docs/REPORT_EN.md as plain SVG files from docs/quality/measurements_2.0.json and the long check."""

import json
from html import escape
from pathlib import Path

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


def times(rows: list[dict]) -> None:
    """Each wait as a share of what it was, so that seconds and milliseconds can stand side by side."""
    s = Svg(40 + 44 * len(rows), "Waiting time in version 2.0 as a share of version 1.1")
    x0, w = 270, 250
    s.bar(x0, 10, 12, 10, TRACK)
    s.text(x0 + 18, 19, "Version 1.1 = 100%", 12, SOFT)
    s.bar(x0 + 150, 10, 12, 10, BLUE)
    s.text(x0 + 168, 19, "Version 2.0", 12, SOFT)
    for i, r in enumerate(rows):
        y, share = 40 + i * 44, r["new"] / r["old"]
        s.text(x0 - 14, y + 16, r["what"], 13, INK, "end")
        s.bar(x0, y + 4, w, 16, TRACK)
        s.bar(x0, y + 4, w * min(share, 1), 16, BLUE, f"{r['what']}: {r['old']} to {r['new']} {r['unit']}")
        change = f"{abs(1 - share):.0%} {'less' if share < 1 else 'more'}"
        s.text(x0 + w + 14, y + 16, change, 13, INK, bold=True)
        s.text(x0 + w + 88, y + 16, f"{r['old']:g} → {r['new']:g} {r['unit']}", 12, SOFT)
    s.save("times")


def won_lost(rows: list[tuple[str, dict]]) -> None:
    s = Svg(36 + 42 * len(rows), "Share of trades won and lost by each idea in the long check")
    x0, w = 200, 420
    s.bar(x0, 10, 12, 10, BLUE)
    s.text(x0 + 18, 19, "Won", 12, SOFT)
    s.bar(x0 + 70, 10, 12, 10, ORANGE)
    s.text(x0 + 88, 19, "Lost", 12, SOFT)
    for i, (name, r) in enumerate(rows):
        y, won = 36 + i * 42, w * r["win_rate"]
        s.text(x0 - 14, y + 17, name, 13, INK, "end", i == 0)
        s.bar(x0, y + 3, won - 1, 20, BLUE, f"{name}: won {r['win_rate']:.1%}")
        s.bar(x0 + won + 1, y + 3, w - won - 1, 20, ORANGE, f"{name}: lost {1 - r['win_rate']:.1%}")
        s.text(x0 + 8, y + 18, f"{r['win_rate']:.0%}", 13, "#ffffff", bold=True)
        s.text(x0 + w - 8, y + 18, f"{1 - r['win_rate']:.0%}", 13, INK, "end", True)
        s.text(x0 + w + 12, y + 17, f"{r['trades']:,} trades", 12, SOFT)
    s.save("won-lost")


def averages(rows: list[tuple[str, dict]]) -> None:
    low, high = -0.2, 0.8
    x0, w = 200, 420
    s = Svg(64 + 34 * len(rows), "Average result per trade with its likely range")

    def at(v: float) -> float:
        return x0 + w * (v - low) / (high - low)

    bottom = 20 + 34 * len(rows)
    for v in (-0.2, 0.0, 0.2, 0.4, 0.6, 0.8):
        s.line(at(v), 12, at(v), bottom, INK if v == 0 else LINE)
        s.text(at(v), bottom + 17, "0" if v == 0 else signed(v, 1), 12, SOFT, "middle")
    s.text(at(0.3), bottom + 36, "Average result per trade after costs, in R (1 R = the amount risked)", 12, SOFT, "middle")
    for i, (name, r) in enumerate(rows):
        y, color = 30 + i * 34, BLUE if r["low"] > 0 else GREY
        s.text(x0 - 14, y + 4, name, 13, INK, "end", i == 0)
        s.line(at(r["low"]), y, at(r["high"]), y, color, 3)
        s.parts.append(
            f'<circle cx="{at(r["mean_r"]):.1f}" cy="{y}" r="6" fill="{color}" stroke="#fff" stroke-width="2">'
            f"<title>{escape(name)}: {signed(r['mean_r'], 3)} R</title></circle>"
        )
        s.text(x0 + w + 12, y + 4, f"{signed(r['mean_r'])} R", 13, INK, bold=True)
    s.save("averages")


def years(rows: list[list[float]]) -> None:
    s = Svg(250, "Trend follow, average result per trade in each year")
    x0, zero, step, scale = 40, 185, 78, 360
    s.line(x0 - 10, zero, WIDTH - 20, zero, INK)
    for i, (year, mean, trades) in enumerate(rows):
        x, h = x0 + i * step, abs(mean) * scale
        up = mean > 0
        s.bar(x, zero - h if up else zero, 44, h, BLUE if up else ORANGE, f"{year}: {signed(mean, 3)} R, {trades} trades")
        s.text(x + 22, zero - h - 7 if up else zero + h + 16, signed(mean), 13, INK, "middle", True)
        s.text(x + 22, 236, str(year), 12, SOFT, "middle")
    s.text(x0 - 10, 16, "Average R per trade, all 13 markets, after costs", 12, SOFT)
    s.save("years")


def growth(points: list[list[float]]) -> None:
    s = Svg(290, "A paper account following the trend idea on a gold token, Bitcoin and Ether")
    x0, x1, y0, y1 = 56, 690, 240, 30
    t0, t1 = points[0][0], points[-1][0]
    top = 60

    def at(t: float, v: float) -> tuple[float, float]:
        return x0 + (x1 - x0) * (t - t0) / (t1 - t0), y0 - (y0 - y1) * (v + 10) / (top + 10)

    for v in (0, 20, 40, 60):
        _, y = at(t0, v)
        s.line(x0, y, x1, y, INK if v == 0 else LINE)
        s.text(x0 - 8, y + 4, f"{v}%", 12, SOFT, "end")
    year_ms = 31_557_600_000
    for year in range(2022, 2027):
        t = (year - 1970) * year_ms
        if t0 - year_ms / 12 <= t <= t1:
            s.text(max(at(t, 0)[0], x0), y0 + 22, str(year), 12, SOFT, "middle")
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in (at(t, v) for t, v in points))
    s.parts.append(f'<polyline points="{path}" fill="none" stroke="{BLUE}" stroke-width="2" stroke-linejoin="round"/>')
    x, y = at(*points[-1])
    s.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{BLUE}" stroke="#fff" stroke-width="2"/>')
    s.text(x + 10, y + 5, f"{signed(points[-1][1], 0)}%", 13, INK, bold=True)
    s.text(x0, 16, "Change of the account, risking 0.5% per trade, after costs", 12, SOFT)
    s.save("growth")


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


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    m = json.loads((ROOT / "docs" / "quality" / "measurements_2.0.json").read_text(encoding="utf-8"))
    ideas = json.loads((ROOT / "marketmind" / "research" / "long_check.json").read_text(encoding="utf-8"))["ideas"]
    names = {
        "trend_follow|4h": "Trend follow, 4h", "squeeze_breakout|4h": "Squeeze breakout, 4h",
        "squeeze_breakout|1h": "Squeeze breakout, 1h", "sweep_reversal|4h": "Sweep and return, 4h",
        "sweep_reversal|1h": "Sweep and return, 1h",
    }  # fmt: skip
    rows = [(n, ideas[k]["all"]) for k, n in names.items()]
    trend = ideas["trend_follow|4h"]
    times(m["times"])
    won_lost(rows)
    averages([rows[0], *((f"   {g}", r) for g, r in trend["groups"].items()), *rows[1:]])
    years(trend["years"])
    growth(m["growth"])
    caught(m["caught"])


if __name__ == "__main__":
    main()
