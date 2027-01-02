"""Every sentence the engine sends to the screen has its Roman Urdu in the word book."""

import json
import re

from scripts import server_texts

ROOT = server_texts.ROOT.parent


# Names, technical marks, and notes that only go to Claude or into a report file.
NOT_ON_SCREEN = {
    'Nothing left this computer.',
    'Shows this app only.',
    'Replay. Nothing after this moment is used.',
    'MarketMind {} on this computer',
    'Prices are from OKX, not from your broker.',
    'R is the amount at risk',
    'Allowed means as a paper trade. Past shares are not the chance of this one trade.',
    'Forecasts made every hour overlap in time. Only `separate` counts as independent.',
    'USD and R',
    'Simulated trades on live prices. No real money.',
    'Below 90 days and 200 moments nothing is proven.',
    'Referrer-Policy',
    'Cache-Control',
    'MetaTrader 5',
    'America/New_York',
    'Asia/Tokyo',
    'Europe/London',
    'MarketMind Binance read-only key',
    'MarketMind MT5 investor password',
    'User-Agent',
    '{}{}\\b(?:{})\\b|(?:weak(?:er)?|soft(?:er)?|falling) (?:us )?dollar',
    '{}{}\\b(?:{})\\b|(?:strong(?:er)?|firm(?:er)?|rising) (?:us )?dollar',
}  # fmt: skip
LINE = re.compile(r'^\s*("(?:[^"\\]|\\.)*"): ("(?:[^"\\]|\\.)*")', re.M)


def book() -> dict[str, str]:
    text = (ROOT / "ui/web/src/words/book.ts").read_text(encoding="utf-8")
    return {json.loads(a): json.loads(b) for a, b in LINE.findall(text)}


def test_the_word_book_knows_every_sentence_of_the_engine():
    words = book()
    assert len(words) > 2000
    unknown = {text: where for text, where in server_texts.texts().items() if text not in words}
    # A report file is written in English, with its summary in Roman Urdu.
    assert {t for t, where in unknown.items() if where != "api/reports.py"} == NOT_ON_SCREEN
