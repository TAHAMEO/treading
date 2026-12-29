"""Twenty well-known indicators, each with its textbook signal. All of them are judged in the same simple way.

A signal at candle i uses candles 0..i only. 1 means buy, -1 means sell, 0 means nothing new.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

from marketmind.features.volatility import F, Series, atr, ema, rolling_max, rolling_min, rolling_std, sma

Mask = NDArray[np.bool_]


def _before(x: F) -> F:
    return np.concatenate(([np.nan], x[:-1]))


def _pick(up: Mask, down: Mask) -> F:
    return np.where(up, 1.0, np.where(down, -1.0, 0.0))


def _crossed(a: F, b: F) -> F:
    """The candle on which `a` moves from one side of `b` to the other."""
    side = np.sign(a - b)
    was = _before(side)
    return _pick((side > 0) & (was <= 0), (side < 0) & (was >= 0))


def _new_state(state: F) -> F:
    """The first candle of each new state. A state of 0 is no signal."""
    return np.where(state != _before(state), state, 0.0)


def _flipped(state: F) -> F:
    was = _before(state)
    return _pick((state > 0) & (was < 0), (state < 0) & (was > 0))


def _wilder(x: F, w: int) -> F:
    """Wilder's average of everything after the first value."""
    out = np.full(len(x), np.nan)
    if len(x) > w:
        value = float(x[1 : w + 1].mean())
        out[w] = value
        for i in range(w + 1, len(x)):
            value += (float(x[i]) - value) / w
            out[i] = value
    return out


def _ratio(a: F, b: F) -> F:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(b != 0, a / b, 0.0)


def rsi(close: F, w: int) -> F:
    move = np.diff(close, prepend=close[:1])
    up, down = _wilder(np.maximum(move, 0), w), _wilder(np.maximum(-move, 0), w)
    return np.where(np.isnan(up), np.nan, np.where(up + down > 0, 100 * _ratio(up, up + down), 50.0))


def directional(s: Series, w: int = 14) -> tuple[F, F, F]:
    """ADX with its two direction lines."""
    up, down = np.diff(s.high, prepend=s.high[:1]), -np.diff(s.low, prepend=s.low[:1])
    size = atr(s, w)
    plus = 100 * _ratio(_wilder(np.where((up > down) & (up > 0), up, 0.0), w), size)
    minus = 100 * _ratio(_wilder(np.where((down > up) & (down > 0), down, 0.0), w), size)
    gap = np.nan_to_num(100 * _ratio(np.abs(plus - minus), plus + minus))
    strength = np.full(len(s), np.nan)
    if len(s) > 2 * w:
        strength[w - 1 :] = _wilder(gap[w - 1 :], w)
    return strength, plus, minus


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


def _shift(x: F, by: int) -> F:
    return np.concatenate((np.full(min(by, len(x)), np.nan), x[:-by]))


# --- one function per indicator ---------------------------------------------------------------------------------------
def _ema_cross(s: Series) -> F:
    return _crossed(ema(s.close, 20), ema(s.close, 50))


def _golden_cross(s: Series) -> F:
    return _crossed(sma(s.close, 50), sma(s.close, 200))


def _price_ema200(s: Series) -> F:
    return _crossed(s.close, ema(s.close, 200))


def _macd_lines(s: Series) -> tuple[F, F]:
    line = ema(s.close, 12) - ema(s.close, 26)
    signal = np.full(len(s), np.nan)
    if len(s) > 34:
        signal[25:] = ema(line[25:], 9)
    return line, signal


def _macd(s: Series) -> F:
    return _crossed(*_macd_lines(s))


def _back_inside(x: F, low: float, high: float) -> F:
    was = _before(x)
    return _pick((was < low) & (x >= low), (was > high) & (x <= high))


def _rsi14(s: Series) -> F:
    return _back_inside(rsi(s.close, 14), 30, 70)


def _rsi2(s: Series) -> F:
    x = rsi(s.close, 2)
    was = _before(x)
    return _pick((x < 10) & (was >= 10), (x > 90) & (was <= 90))


def _stochastic_lines(s: Series) -> tuple[F, F]:
    high, low = rolling_max(s.high, 14), rolling_min(s.low, 14)
    fast = sma(np.where(np.isnan(high), 50.0, 100 * _ratio(s.close - low, high - low)), 3)
    slow = np.full(len(s), np.nan)
    slow[2:] = sma(fast[2:], 3)
    return fast, slow


def _stochastic(s: Series) -> F:
    fast, slow = _stochastic_lines(s)
    turn = _crossed(fast, slow)
    return _pick((turn > 0) & (fast < 20), (turn < 0) & (fast > 80))


def _bands(s: Series) -> tuple[F, F]:
    middle, width = sma(s.close, 20), 2 * rolling_std(s.close, 20)
    return middle + width, middle - width


def _band_return(s: Series) -> F:
    upper, lower = _bands(s)
    was, was_up, was_low = _before(s.close), _before(upper), _before(lower)
    return _pick((was < was_low) & (s.close >= lower), (was > was_up) & (s.close <= upper))


def _band_break(s: Series) -> F:
    return _outside(s, *_bands(s))


def _outside(s: Series, upper: F, lower: F) -> F:
    return _new_state(_pick(s.close > upper, s.close < lower))


def _keltner_lines(s: Series) -> tuple[F, F]:
    middle, width = ema(s.close, 20), 2 * atr(s)
    return middle + width, middle - width


def _keltner(s: Series) -> F:
    return _outside(s, *_keltner_lines(s))


def _channel(s: Series, w: int) -> tuple[F, F]:
    return _before(rolling_max(s.high, w)), _before(rolling_min(s.low, w))


def _channel20(s: Series) -> F:
    return _outside(s, *_channel(s, 20))


def _channel55(s: Series) -> F:
    return _outside(s, *_channel(s, 55))


def _supertrend(s: Series) -> F:
    return _flipped(supertrend(s)[0])


def _parabolic(s: Series) -> F:
    return _flipped(parabolic(s)[0])


def _adx(s: Series) -> F:
    strength, plus, minus = directional(s)
    return np.where(strength > 25, _crossed(plus, minus), 0.0)


def _cci_line(s: Series) -> F:
    typical = (s.high + s.low + s.close) / 3
    x = np.full(len(s), np.nan)
    if len(s) >= 20:
        win = sliding_window_view(typical, 20)
        for a in range(0, len(win), 20_000):
            part = win[a : a + 20_000]
            mean = part.mean(axis=1)
            spread = np.abs(part - mean[:, None]).mean(axis=1)
            x[19 + a : 19 + a + len(part)] = _ratio(part[:, -1] - mean, 0.015 * spread)
    return x


def _cci(s: Series) -> F:
    x = _cci_line(s)
    return _new_state(_pick(x > 100, x < -100))


def _momentum(s: Series) -> F:
    return _crossed(s.close, _shift(s.close, 12))


def _cloud(s: Series) -> tuple[F, F]:
    lead = _shift((_middle(s, 9) + _middle(s, 26)) / 2, 26)
    slow = _shift(_middle(s, 52), 26)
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
    return _crossed(*_aroon_lines(s))


def _engulfing(s: Series) -> F:
    o, c, was_o, was_c = s.open, s.close, _before(s.open), _before(s.close)
    up = (was_c < was_o) & (c > o) & (c >= was_o) & (o <= was_c)
    return _pick(up, (was_c > was_o) & (c < o) & (c <= was_o) & (o >= was_c))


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


def _pair(a: str, b: str, make: Callable[[Series], tuple[F, F]]) -> Callable[[Series], dict[str, F]]:
    return lambda s: dict(zip((a, b), make(s), strict=True))


T, R, B, C = "Trend", "Turning point", "Breakout", "Candle shape"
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
                  lambda s: {"ROC 12, %": 100 * (_ratio(s.close, _shift(s.close, 12)) - 1)}, (0,)),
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
                  lambda s: {"CCI": _cci_line(s)}, (-100, 100)),
        Indicator("band_break", "Bollinger break", B, "The same two bands, used the other way round.",
                  "Buy when price closes above the upper band, sell below the lower one.", _band_break,
                  _pair("Upper band", "Lower band", _bands)),
        Indicator("keltner", "Keltner break", B, "Bands at twice the usual candle size.",
                  "Buy when price closes above the upper band, sell below the lower one.", _keltner,
                  _pair("Upper band", "Lower band", _keltner_lines)),
        Indicator("channel20", "20-candle breakout", B, "The highest and lowest price of 20 candles.",
                  "Buy a close above the high, sell a close below the low.", _channel20,
                  _pair("High of 20", "Low of 20", lambda s: _channel(s, 20))),
        Indicator("channel55", "55-candle breakout", B, "The highest and lowest price of 55 candles. Our ideas start here.",
                  "Buy a close above the high, sell a close below the low.", _channel55,
                  _pair("High of 55", "Low of 55", lambda s: _channel(s, 55))),
        Indicator("engulfing", "Engulfing candle", C, "A candle that swallows the one before it.",
                  "Buy a rising one after a falling candle, sell the other way.", _engulfing,
                  lambda _: {}),
    )
}  # fmt: skip
