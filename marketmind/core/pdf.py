"""A small PDF writer: text, lines and bars on A4. Enough for the reports, so no extra package is needed."""

from __future__ import annotations

import zlib
from collections.abc import Sequence

WIDTH, HEIGHT, EDGE = 595.0, 842.0, 48.0
Colour = tuple[float, float, float]
INK: Colour = (0.09, 0.1, 0.13)
SOFT: Colour = (0.38, 0.4, 0.46)
RULE: Colour = (0.84, 0.85, 0.88)
NARROW, WIDE = "iljtfr.,:;'|!() ", "mwMW%@"


def measure(text: str, size: float) -> float:
    """Roughly how wide a line is. Good enough to wrap and to line up numbers."""
    units = sum(0.3 if c in NARROW else 0.86 if c in WIDE else 0.68 if c.isupper() else 0.54 for c in text)
    return units * size


def _safe(text: str) -> bytes:
    """Letters that the built-in font does not have become a question mark."""
    for bad, good in (("−", "-"), ("–", "-"), ("—", "-"), ("’", "'"), ("“", '"'), ("”", '"'), ("→", "->"), ("…", "...")):
        text = text.replace(bad, good)
    raw = text.encode("cp1252", "replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").replace(b"\r", b" ").replace(b"\n", b" ")


class Pdf:
    def __init__(self, title: str) -> None:
        self.title = title
        self.pages: list[list[bytes]] = []
        self.y = 0.0
        self.page()

    def page(self) -> None:
        self.pages.append([])
        self.y = HEIGHT - EDGE

    def room(self, height: float) -> None:
        if self.y - height < EDGE:
            self.page()

    def put(self, x: float, y: float, text: str, size: float = 10, bold: bool = False, colour: Colour = INK) -> None:
        head = f"BT /F{2 if bold else 1} {size:g} Tf {_rgb(colour)} rg {x:.1f} {y:.1f} Td (".encode()
        self.pages[-1].append(head + _safe(text) + b") Tj ET")

    def text(self, words: str, size: float = 10, bold: bool = False, colour: Colour = INK, gap: float = 4) -> None:
        line = ""
        for word in [*words.split(), ""]:
            longer = f"{line} {word}".strip()
            if word and measure(longer, size) <= WIDTH - 2 * EDGE:
                line = longer
                continue
            if line:
                self.room(size * 1.4)
                self.y -= size * 1.4
                self.put(EDGE, self.y, line, size, bold, colour)
            line = word
        self.y -= gap

    def box(self, x: float, y: float, w: float, h: float, colour: Colour) -> None:
        self.pages[-1].append(f"{_rgb(colour)} rg {x:.1f} {y:.1f} {w:.1f} {h:.1f} re f".encode())

    def table(self, rows: Sequence[Sequence[str]], widths: Sequence[float]) -> None:
        """The first row is the heading. The first column stands left, the others right."""
        full = WIDTH - 2 * EDGE
        for i, row in enumerate(rows):
            self.room(17)
            self.y -= 15
            x = EDGE
            for k, (cell, share) in enumerate(zip(row, widths, strict=True)):
                w = share * full
                shown = cell
                while shown and measure(shown, 8.5) > w - 6:
                    shown = shown[:-1]
                at = x if k == 0 else x + w - measure(shown, 8.5)
                self.put(at, self.y, shown, 8.5, i == 0, SOFT if i == 0 else INK)
                x += w
            self.box(EDGE, self.y - 4.5, full, 0.5, RULE)
        self.y -= 10

    def line_chart(self, values: Sequence[float], height: float, colour: Colour) -> None:
        if len(values) < 2:
            return
        self.room(height + 12)
        low, high = min(values), max(values)
        span = (high - low) or 1.0
        full, base = WIDTH - 2 * EDGE, self.y - height
        points = [(EDGE + full * i / (len(values) - 1), base + height * (v - low) / span) for i, v in enumerate(values)]
        path = f"{_rgb(colour)} RG 1.6 w 1 J 1 j {points[0][0]:.1f} {points[0][1]:.1f} m "
        path += " ".join(f"{x:.1f} {y:.1f} l" for x, y in points[1:]) + " S"
        self.box(EDGE, base, full, 0.5, RULE)
        self.pages[-1].append(path.encode())
        self.y = base - 12

    def done(self) -> bytes:
        objects: list[bytes] = []
        kids = " ".join(f"{5 + 2 * i} 0 R" for i in range(len(self.pages)))
        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(self.pages)} >>".encode())
        objects += [
            f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>".encode()
            for name in ("Helvetica", "Helvetica-Bold")
        ]
        for i, parts in enumerate(self.pages):
            foot = f"BT /F1 8 Tf {_rgb(SOFT)} rg {EDGE} 28 Td (".encode() + _safe(
                f"{self.title}   {i + 1} / {len(self.pages)}"
            )
            body = zlib.compress(b"\n".join([*parts, foot + b") Tj ET"]))
            objects.append(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH:g} {HEIGHT:g}] /Contents {6 + 2 * i} 0 R "
                "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>".encode()
            )
            objects.append(f"<< /Length {len(body)} /Filter /FlateDecode >>\nstream\n".encode() + body + b"\nendstream")
        objects.append(b"<< /Title (" + _safe(self.title) + b") /Producer (MarketMind) >>")
        out, places = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for n, body in enumerate(objects, 1):
            places.append(len(out))
            out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
        start = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{p:010} 00000 n \n".encode() for p in places)
        out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {len(objects)} 0 R >>\n".encode()
        out += f"startxref\n{start}\n%%EOF\n".encode()
        return bytes(out)


def _rgb(c: Colour) -> str:
    return " ".join(f"{v:g}" for v in c)
