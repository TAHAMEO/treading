"""Forty indicators, twenty classic and twenty newer ones, each with its usual signal. All are judged in the same simple way.

A signal at candle i uses candles 0..i only. 1 means buy, -1 means sell, 0 means nothing new.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from marketmind.features import newer
from marketmind.features.basics import (
    before,
    cci_line,
    channel,
    crossed,
    directional,
    flipped,
    new_state,
    pick,
    ratio,
    rsi,
    shift,
)  # fmt: skip
from marketmind.features.volatility import F, Series, atr, ema, rolling_max, rolling_min, rolling_std, sma


def supertrend(s: Series, w: int = 10, width: float = 3.0) -> tuple[F, F]:
    """Which way it points, and the line itself."""
    size = atr(s, w).tolist()
    high, low, close = s.high.tolist(), s.low.tolist(), s.close.tolist()
    out, line = np.zeros(len(s)), np.full(len(s), np.nan)
    top, bottom, way = float("inf"), float("-inf"), 1.0
    for i in range(1, len(s)):
        if not size[i] > 0:
            continue
        middle, reach = (high[i] + low[i]) / 2, width * size[i]
        top = middle + reach if middle + reach < top or close[i - 1] > top else top
        bottom = middle - reach if middle - reach > bottom or close[i - 1] < bottom else bottom
        if way > 0 and close[i] < bottom:
            way = -1.0
        elif way < 0 and close[i] > top:
            way = 1.0
        out[i], line[i] = way, bottom if way > 0 else top
    return out, line


def parabolic(s: Series, start: float = 0.02, limit: float = 0.2) -> tuple[F, F]:
    """Which way it points, and the dots themselves."""
    high, low = s.high.tolist(), s.low.tolist()
    out, dots = np.ones(len(s)), np.full(len(s), np.nan)
    way, best, dot, speed = 1, high[0], low[0], start
    for i in range(1, len(s)):
        dot += speed * (best - dot)
        near = (i - 1, max(i - 2, 0))
        if way > 0:
            dot = min(dot, *(low[k] for k in near))
            if low[i] <= dot:
                way, dot, best, speed = -1, max(best, high[i], high[i - 1]), low[i], start
            elif high[i] > best:
                best, speed = high[i], min(speed + start, limit)
        else:
            dot = max(dot, *(high[k] for k in near))
            if high[i] >= dot:
                way, dot, best, speed = 1, min(best, low[i], low[i - 1]), high[i], start
            elif low[i] < best:
                best, speed = low[i], min(speed + start, limit)
        out[i], dots[i] = way, dot
    return out, dots


def _middle(s: Series, w: int) -> F:
    return (rolling_max(s.high, w) + rolling_min(s.low, w)) / 2


# --- one function per indicator ---------------------------------------------------------------------------------------
def _ema_cross(s: Series) -> F:
    return crossed(ema(s.close, 20), ema(s.close, 50))


def _golden_cross(s: Series) -> F:
    return crossed(sma(s.close, 50), sma(s.close, 200))


def _price_ema200(s: Series) -> F:
    return crossed(s.close, ema(s.close, 200))


def _macd_lines(s: Series) -> tuple[F, F]:
    line = ema(s.close, 12) - ema(s.close, 26)
    signal = np.full(len(s), np.nan)
    if len(s) > 34:
        signal[25:] = ema(line[25:], 9)
    return line, signal


def _macd(s: Series) -> F:
    return crossed(*_macd_lines(s))


def _back_inside(x: F, low: float, high: float) -> F:
    was = before(x)
    return pick((was < low) & (x >= low), (was > high) & (x <= high))


def _rsi14(s: Series) -> F:
    return _back_inside(rsi(s.close, 14), 30, 70)


def _rsi2(s: Series) -> F:
    x = rsi(s.close, 2)
    was = before(x)
    return pick((x < 10) & (was >= 10), (x > 90) & (was <= 90))


def _stochastic_lines(s: Series) -> tuple[F, F]:
    high, low = rolling_max(s.high, 14), rolling_min(s.low, 14)
    fast = sma(np.where(np.isnan(high), 50.0, 100 * ratio(s.close - low, high - low)), 3)
    slow = np.full(len(s), np.nan)
    slow[2:] = sma(fast[2:], 3)
    return fast, slow


def _stochastic(s: Series) -> F:
    fast, slow = _stochastic_lines(s)
    turn = crossed(fast, slow)
    return pick((turn > 0) & (fast < 20), (turn < 0) & (fast > 80))


def _bands(s: Series) -> tuple[F, F]:
    middle, width = sma(s.close, 20), 2 * rolling_std(s.close, 20)
    return middle + width, middle - width


def _band_return(s: Series) -> F:
    upper, lower = _bands(s)
    was, was_up, was_low = before(s.close), before(upper), before(lower)
    return pick((was < was_low) & (s.close >= lower), (was > was_up) & (s.close <= upper))


def _band_break(s: Series) -> F:
    return _outside(s, *_bands(s))


def _outside(s: Series, upper: F, lower: F) -> F:
    return new_state(pick(s.close > upper, s.close < lower))


def _keltner_lines(s: Series) -> tuple[F, F]:
    middle, width = ema(s.close, 20), 2 * atr(s)
    return middle + width, middle - width


def _keltner(s: Series) -> F:
    return _outside(s, *_keltner_lines(s))


def _channel20(s: Series) -> F:
    return _outside(s, *channel(s, 20))


def _channel55(s: Series) -> F:
    return _outside(s, *channel(s, 55))


def _supertrend(s: Series) -> F:
    return flipped(supertrend(s)[0])


def _parabolic(s: Series) -> F:
    return flipped(parabolic(s)[0])


def _adx(s: Series) -> F:
    strength, plus, minus = directional(s)
    return np.where(strength > 25, crossed(plus, minus), 0.0)


def _cci(s: Series) -> F:
    x = cci_line(s)
    return new_state(pick(x > 100, x < -100))


def _momentum(s: Series) -> F:
    return crossed(s.close, shift(s.close, 12))


def _cloud(s: Series) -> tuple[F, F]:
    lead = shift((_middle(s, 9) + _middle(s, 26)) / 2, 26)
    slow = shift(_middle(s, 52), 26)
    return lead, slow


def _ichimoku(s: Series) -> F:
    lead, slow = _cloud(s)
    return _outside(s, np.fmax(lead, slow), np.fmin(lead, slow))


def _aroon_lines(s: Series) -> tuple[F, F]:
    """How recent the last high and the last low are. 25 is this candle, 0 is 25 candles ago."""
    up, down = np.full(len(s), np.nan), np.full(len(s), np.nan)
    if len(s) >= 26:
        up[25:] = 25 - np.argmax(sliding_window_view(s.high, 26)[:, ::-1], axis=1)
        down[25:] = 25 - np.argmin(sliding_window_view(s.low, 26)[:, ::-1], axis=1)
    return up, down


def _aroon(s: Series) -> F:
    return crossed(*_aroon_lines(s))


def _engulfing(s: Series) -> F:
    o, c, was_o, was_c = s.open, s.close, before(s.open), before(s.close)
    up = (was_c < was_o) & (c > o) & (c >= was_o) & (o <= was_c)
    return pick(up, (was_c > was_o) & (c < o) & (c <= was_o) & (o >= was_c))


@dataclass(frozen=True, slots=True)
class Indicator:
    id: str
    name: str
    kind: str
    what: str
    signal: str
    fn: Callable[[Series], F]
    lines: Callable[[Series], dict[str, F]]
    levels: tuple[float, ...] | None = None
    """Its own strip below the candles, with these marks. None: drawn over the candles."""
    new: bool = False


def _pair(a: str, b: str, make: Callable[[Series], tuple[F, F]]) -> Callable[[Series], dict[str, F]]:
    return lambda s: dict(zip((a, b), make(s), strict=True))


T, R, B, C, M = "Trend", "Turning point", "Breakout", "Candle shape", "Learning"
INDICATORS: dict[str, Indicator] = {
    i.id: i
    for i in (
        Indicator("ema_cross", "EMA 20 / 50 cross", T, "Two average prices, a quick one and a slow one.",
                  "Buy when the quick average moves above the slow one, sell when below.", _ema_cross,
                  lambda s: {"EMA 20": ema(s.close, 20), "EMA 50": ema(s.close, 50)}),
        Indicator("golden_cross", "Golden cross 50 / 200", T, "The same idea with much slower averages.",
                  "Buy when the 50 average moves above the 200, sell when below.", _golden_cross,
                  lambda s: {"Average 50": sma(s.close, 50), "Average 200": sma(s.close, 200)}),
        Indicator("price_ema200", "Price and EMA 200", T, "The long-term average price.",
                  "Buy when price closes above it, sell when below.", _price_ema200,
                  lambda s: {"EMA 200": ema(s.close, 200)}),
        Indicator("macd", "MACD", T, "How fast the quick average pulls away from the slow one.",
                  "Buy when MACD moves above its signal line, sell when below.", _macd,
                  _pair("MACD", "Signal", _macd_lines), (0,)),
        Indicator("adx", "ADX and DI", T, "How strong the trend is, and which side is pushing.",
                  "When the trend is strong (above 25), follow the side that takes the lead.", _adx,
                  lambda s: dict(zip(("ADX", "DI+", "DI-"), directional(s), strict=True)), (25,)),
        Indicator("supertrend", "Supertrend", T, "A line that trails price at three times its usual move.",
                  "Buy when price closes above the line, sell when below.", _supertrend,
                  lambda s: {"Supertrend": supertrend(s)[1]}),
        Indicator("parabolic", "Parabolic SAR", T, "Dots that follow price and speed up.",
                  "Buy or sell when price touches the dots and they change sides.", _parabolic,
                  lambda s: {"SAR": parabolic(s)[1]}),
        Indicator("ichimoku", "Ichimoku cloud", T, "A band built from old highs and lows.",
                  "Buy when price leaves the cloud upwards, sell when downwards.", _ichimoku,
                  _pair("Cloud, quick", "Cloud, slow", _cloud)),
        Indicator("aroon", "Aroon", T, "How long ago the last high and the last low were.",
                  "Buy when the newest high is more recent than the newest low, sell the other way.", _aroon,
                  _pair("Newest high", "Newest low", _aroon_lines), (0, 25)),
        Indicator("momentum", "Momentum (ROC 12)", T, "Price now against 12 candles ago.",
                  "Buy when it turns positive, sell when it turns negative.", _momentum,
                  lambda s: {"ROC 12, %": 100 * (ratio(s.close, shift(s.close, 12)) - 1)}, (0,)),
        Indicator("rsi14", "RSI 14", R, "Whether price rose or fell too much, from 0 to 100.",
                  "Buy when it climbs back above 30, sell when it drops back below 70.", _rsi14,
                  lambda s: {"RSI 14": rsi(s.close, 14)}, (30, 70)),
        Indicator("rsi2", "RSI 2", R, "The same, but very quick.",
                  "Buy a sharp dip (below 10), sell a sharp jump (above 90).", _rsi2,
                  lambda s: {"RSI 2": rsi(s.close, 2)}, (10, 90)),
        Indicator("stochastic", "Stochastic", R, "Where price is inside its recent range.",
                  "Buy when it turns up from below 20, sell when it turns down from above 80.", _stochastic,
                  _pair("Quick", "Slow", _stochastic_lines), (20, 80)),
        Indicator("band_return", "Bollinger return", R, "Two bands that hold most of the usual movement.",
                  "Buy when price falls out below and comes back inside, sell the other way.", _band_return,
                  _pair("Upper band", "Lower band", _bands)),
        Indicator("cci", "CCI", B, "How far price is from its average, compared with usual.",
                  "Buy above 100, sell below -100.", _cci,
                  lambda s: {"CCI": cci_line(s)}, (-100, 100)),
        Indicator("band_break", "Bollinger break", B, "The same two bands, used the other way round.",
                  "Buy when price closes above the upper band, sell below the lower one.", _band_break,
                  _pair("Upper band", "Lower band", _bands)),
        Indicator("keltner", "Keltner break", B, "Bands at twice the usual candle size.",
                  "Buy when price closes above the upper band, sell below the lower one.", _keltner,
                  _pair("Upper band", "Lower band", _keltner_lines)),
        Indicator("channel20", "20-candle breakout", B, "The highest and lowest price of 20 candles.",
                  "Buy a close above the high, sell a close below the low.", _channel20,
                  _pair("High of 20", "Low of 20", lambda s: channel(s, 20))),
        Indicator("channel55", "55-candle breakout", B, "The highest and lowest price of 55 candles. Our ideas start here.",
                  "Buy a close above the high, sell a close below the low.", _channel55,
                  _pair("High of 55", "Low of 55", lambda s: channel(s, 55))),
        Indicator("engulfing", "Engulfing candle", C, "A candle that swallows the one before it.",
                  "Buy a rising one after a falling candle, sell the other way.", _engulfing,
                  lambda _: {}),
    )
}  # fmt: skip

NEWER = (
    Indicator("hull", "Hull average", T, "An average that follows price with little delay.",
              "Buy when the line turns up, sell when it turns down.", newer.hull_turn,
              lambda s: {"Hull 55": newer.hull(s)}, None, True),
    Indicator("kama", "Adaptive average (KAMA)", T, "An average that is quick in a clear move and slow otherwise.",
              "Buy when price closes above it, sell when below.", newer.kama_cross,
              lambda s: {"KAMA": newer.kama(s)}, None, True),
    Indicator("half_trend", "HalfTrend", T, "A stepped line that moves only in the direction of the trend.",
              "Buy when it changes to rising, sell when it changes to falling.", lambda s: flipped(newer.half_trend(s)[0]),
              lambda s: {"HalfTrend": newer.half_trend(s)[1]}, None, True),
    Indicator("ut_bot", "UT Bot", T, "A close stop that trails price by one usual candle.",
              "Buy when price closes above the stop, sell when below.", lambda s: flipped(newer.ut_bot(s)[0]),
              lambda s: {"UT Bot stop": newer.ut_bot(s)[1]}, None, True),
    Indicator("chandelier", "Chandelier exit", T, "A stop that hangs three usual candles below the highest price.",
              "Buy or sell when price closes beyond the stop.", lambda s: flipped(newer.chandelier(s)[0]),
              lambda s: {"Chandelier stop": newer.chandelier(s)[1]}, None, True),
    Indicator("ssl", "SSL channel", T, "The average of the highs and the average of the lows.",
              "Buy when price closes above both, sell when below both.", lambda s: flipped(newer.ssl(s)[0]),
              lambda s: dict(zip(("SSL up", "SSL down"), newer.ssl(s)[1:], strict=True)), None, True),
    Indicator("vortex", "Vortex", T, "Whether the upward or the downward swings are longer.",
              "Buy when the upward line takes the lead, sell when the other does.", lambda s: crossed(*newer.vortex(s)),
              _pair("Up", "Down", newer.vortex), (1,), True),
    Indicator("range_filter", "Range filter", T, "A line that ignores small moves and steps only on large ones.",
              "Buy when the line starts to rise, sell when it starts to fall.", lambda s: flipped(newer.range_filter(s)[0]),
              lambda s: {"Range filter": newer.range_filter(s)[1]}, None, True),
    Indicator("alligator", "Alligator", T, "Three averages that spread apart in a trend.",
              "Buy when they open upwards in order, sell when downwards.", newer.alligator_open,
              lambda s: dict(zip(("Jaw", "Teeth", "Lips"), newer.alligator(s), strict=True)), None, True),
    Indicator("fair_price", "VWAP", T, "The average price paid today, or this week on candles of 2 hours and more.",
              "Buy when price closes above it, sell when below.", newer.fair_cross,
              lambda s: {"VWAP": newer.fair_price(s)}, None, True),
    Indicator("wave_trend", "WaveTrend", R, "How stretched price is, as a smooth wave.",
              "Buy when the wave turns up from below -53, sell when it turns down from above 53.", newer.wave_turn,
              _pair("Wave", "Slow wave", newer.wave_trend), (-53, 53), True),
    Indicator("qqe", "QQE", R, "A smoothed RSI with a stop that follows it.",
              "Buy when the RSI passes above its stop, sell when below.", lambda s: crossed(*newer.qqe(s)),
              _pair("Smooth RSI", "Its stop", newer.qqe), (50,), True),
    Indicator("connors", "Connors RSI", R, "Three short measures of a sharp dip or jump in one number.",
              "Buy a sharp dip (below 10), sell a sharp jump (above 90).", newer.connors_turn,
              lambda s: {"Connors RSI": newer.connors(s)}, (10, 90), True),
    Indicator("fisher", "Fisher transform", R, "Price in its recent range, sharpened so that turns stand out.",
              "Buy when it turns up, sell when it turns down.", lambda s: crossed(*newer.fisher(s)),
              _pair("Fisher", "One candle ago", newer.fisher), (0,), True),
    Indicator("squeeze", "Squeeze Momentum", B, "Quiet spells, and which way price pushes when they end.",
              "When the quiet spell ends, follow the push.", newer.squeeze_release,
              lambda s: {"Push": newer.squeeze_momentum(s)[0]}, (0,), True),
    Indicator("narrow_break", "Narrow candle break", B, "The narrowest candle of seven, often before a larger move.",
              "Buy a close above it, sell a close below it.", newer.narrow_break, lambda _: {}, None, True),
    Indicator("day_break", "Yesterday's high and low", B, "The high and low of the day before, or the week before.",
              "Buy a close above the high, sell a close below the low.", newer.day_break,
              _pair("Yesterday's high", "Yesterday's low", newer.day_before), None, True),
    Indicator("structure", "Break of structure", B, "The last clear high and low. Part of Smart Money Concepts.",
              "Buy a close above the last high, sell a close below the last low.", newer.structure_break,
              _pair("Last high", "Last low", newer.structure_lines), None, True),
    Indicator("gap_return", "Fair value gap", C, "A hole that a fast move left. Part of Smart Money Concepts.",
              "When price comes back to the hole and is pushed away, follow the push.", newer.gap_return,
              _pair("Gap below", "Gap above", newer.price_gaps), None, True),
    Indicator("look_alike", "Look-alikes (Lorentzian)", M, "The eight past moments most like now, and what came next.",
              "Buy when most of them rose, sell when most of them fell.", newer.look_alike_turn,
              lambda s: {"Rose minus fell": newer.look_alikes(s)}, (0,), True),
)  # fmt: skip
INDICATORS |= {i.id: i for i in NEWER}
