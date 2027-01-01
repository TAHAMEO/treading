"""Reads one headline: which market it is about, whether it speaks of rising or falling, and why.

Plain word rules, so every answer can be explained. It reads what a headline says. It does not know whether it is true.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

GOLD, COIN = "gold", "crypto"
UP = (
    r"rises?|rose|rising|gains?|gained|gaining|jumps?|jumped|surges?|surged|surging|soars?|soared|soaring|climbs?|climbed|"
    r"climbing|rall(?:y|ies|ied|ying)|rebounds?|rebounded|advances?|advanced|up|higher|highs?|firms?|firmer|recovers?|"
    r"recovered|spikes?|spiked|record|shines?|strengthens?|extends? gains|breaks? above|tops?|bullish|boosts?|boosted|lifts?|"
    r"lifted|outperforms?|inflows?|cuts? losses|reclaims?|reclaimed"
)
DOWN = (
    r"falls?|fell|falling|drops?|dropped|dropping|slips?|slipped|slipping|slides?|slid|sliding|declines?|declined|declining|"
    r"dips?|dipped|tumbles?|tumbled|plunges?|plunged|plunging|sinks?|sank|slumps?|slumped|down|lower|lows?|eases?|eased|"
    r"easing|retreats?|retreated|loses?|lost|losses|weakens?|weaker|weak|softer|crash(?:es|ed)?|pares?|sheds?|"
    r"under pressure|sell-?off|bearish|breaks? below|outflows?|liquidations?|drags?|dented?|dents|plummets?|plummeted|cools?|"
    r"subdued|worst|terrible"
)
SUBJECT = {
    GOLD: r"gold(?! coast| medal| star| rush| min| loan|man|en\b)|bullion|xau(?:/?usd)?|yellow metal|precious metals?",
    COIN: r"bitcoin|btc|ether(?:eum)?|eth|crypto(?:currenc(?:y|ies))?|digital assets?",
}
DOLLAR, NEAR = r"(?:dollar|greenback|dxy)", r"[^,;:]{0,25}"
# Words, what they mean, and which way that usually pushes gold and crypto: 1 up, -1 down, 0 no clear way.
DRIVERS: tuple[tuple[str, str, int, int], ...] = (
    (rf"{DOLLAR}{NEAR}\b(?:{DOWN})\b|(?:weak(?:er)?|soft(?:er)?|falling) (?:us )?dollar", "a weaker dollar", 1, 1),
    (rf"{DOLLAR}{NEAR}\b(?:{UP})\b|(?:strong(?:er)?|firm(?:er)?|rising) (?:us )?dollar", "a stronger dollar", -1, -1),
    (rf"yields?{NEAR}\b(?:{DOWN})\b|(?:lower|falling) (?:treasury |bond )?yields", "falling bond yields", 1, 1),
    (rf"yields?{NEAR}\b(?:{UP})\b|(?:higher|rising) (?:treasury |bond )?yields", "rising bond yields", -1, -1),
    (r"rate[- ]cut|cuts? (?:interest )?rates?|dovish|lower (?:interest )?rates", "talk of lower interest rates", 1, 1),
    (r"rate[- ]hike|(?:raises?|hikes?) (?:interest )?rates?|hawkish|higher for longer|higher (?:interest )?rates",
     "talk of higher interest rates", -1, -1),
    (r"\bwar\b|missile|invasion|invades?|air ?strikes?|geopolitic|tensions? (?:rise|grow|mount)|escalat|conflict|attacks?",
     "war or tension", 1, -1),
    (r"ceasefire|truce|peace (?:deal|talks|hopes)|de-escalat|tensions? (?:ease|cool)", "hopes of peace", -1, 1),
    (r"tariffs?|trade war|shutdown|debt ceiling|default|downgrade", "worry about trade or debt", 1, -1),
    (r"trade deal|deal hopes|risk[- ]on", "calmer markets", -1, 1),
    (r"haven (?:demand|buying|bid)|flight to safety|risk[- ]off", "a search for safety", 1, -1),
    (r"central banks?[^,;:]{0,30}(?:buy|bought|purchas|add)|gold reserves", "central banks buying gold", 1, 0),
    (rf"etfs?{NEAR}inflows?|inflows?{NEAR}etfs?", "money flowing into funds", 1, 1),
    (rf"etfs?{NEAR}outflows?|outflows?{NEAR}etfs?", "money leaving funds", -1, -1),
    (r"hack(?:ed|ers?|s)?\b|exploit|stolen|lawsuit|fraud|bankrupt", "trouble in crypto", 0, -1),
    (r"etf approv|approv\w+[^,;:]{0,20}etf|adoption|strategic reserve", "more use of crypto", 0, 1),
    (r"headwinds?", "a headwind", -1, -1),
    (r"tailwinds?", "a tailwind", 1, 1),
    (r"recession|slowdown|bank(?:ing)? crisis|job losses", "worry about the economy", 1, -1),
)  # fmt: skip
_DRIVERS = tuple((re.compile(words, re.IGNORECASE), why, gold, crypto) for words, why, gold, crypto in DRIVERS)
# A new part of the sentence ("as the dollar falls") no longer speaks about the market itself.
_BREAK = r"as|after|while|but|and|on|amid|despite|with|stocks?|shares?|miners?|dollar|oil"
_REACH = rf"(?:(?!\b(?:{_BREAK})\b)[^,;:|]){{0,45}}?"
_GUESS = re.compile(
    r"\b(?:could|may|might|will|would|forecasts?|predicts?|prediction|targets?|outlook|expects?|next year)\b", re.IGNORECASE
)
_ABOUT = {m: re.compile(rf"\b(?:{words})\b", re.IGNORECASE) for m, words in SUBJECT.items()}
_SAID = {
    m: tuple(re.compile(rf"\b(?:{words})\b{_REACH}\b({way})\b", re.IGNORECASE) for way in (UP, DOWN))
    for m, words in SUBJECT.items()
}


@dataclass(frozen=True, slots=True)
class Reading:
    about: tuple[str, ...]
    """Markets the headline names."""
    said: dict[str, int]
    """1: it says the price rose. -1: it says it fell. 0: it does not say."""
    reasons: dict[str, tuple[tuple[str, int], ...]]
    """What it names that usually helps (1) or hurts (-1) each market."""
    guess: bool
    """It speaks of what somebody expects, not of what happened."""

    def tone(self, market: str) -> int:
        """What it says about the price, or else what its reasons usually do."""
        total = self.said[market] or sum(side for _, side in self.reasons[market])
        return (total > 0) - (total < 0)


def _side(headline: str, market: str) -> int:
    rise, fall = (rule.search(headline) for rule in _SAID[market])
    if rise and fall:
        # Both are there ("slips from record high"): the word nearer to the market's name counts.
        return 1 if rise.end() < fall.end() else -1
    return 1 if rise else -1 if fall else 0


def read(headline: str) -> Reading:
    found = [(why, gold, crypto) for rule, why, gold, crypto in _DRIVERS if rule.search(headline)]
    return Reading(
        tuple(m for m, rule in _ABOUT.items() if rule.search(headline)),
        {m: _side(headline, m) for m in SUBJECT},
        {GOLD: tuple((w, g) for w, g, _ in found if g), COIN: tuple((w, c) for w, _, c in found if c)},
        bool(_GUESS.search(headline)),
    )
