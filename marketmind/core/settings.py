"""Owner settings. Limits have hard ceilings that the app will not go past."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    risk_per_trade_pct: Decimal = Field(default=Decimal("0.5"), gt=0, le=2)
    max_daily_loss_pct: Decimal = Field(default=Decimal("2"), gt=0, le=5)
    max_weekly_loss_pct: Decimal = Field(default=Decimal("5"), gt=0, le=10)
    max_open_risk_pct: Decimal = Field(default=Decimal("2"), gt=0, le=6)
    max_open_trades: int = Field(default=3, ge=1, le=10)
    max_drawdown_pct: Decimal = Field(default=Decimal("10"), gt=0, le=25)
    drawdown_from_ts: int = Field(default=0, ge=0, le=4_102_444_800_000)
    one_per_group: bool = True
    max_group_risk_pct: Decimal = Field(default=Decimal("1"), gt=0, le=4)
    max_cost_share_pct: Decimal = Field(default=Decimal("25"), gt=0, le=50)
    max_leverage: Decimal = Field(default=Decimal("10"), ge=1, le=30)
    news_block_minutes: int = Field(default=30, ge=5, le=240)
    read_news: bool = True
    kill_switch: bool = False
    crypto_paper_trading: bool = False
    auto_paper: bool = False
    auto_idea: Literal["smart_breakout", "trend_follow", "high_win_rate"] = "smart_breakout"
    gold_costs: Literal["okx", "broker"] = "okx"
    record_market_data: bool = False
    news_checked_day: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    mt5_enabled: bool = False
    mt5_login: int | None = Field(default=None, ge=1, le=2**53)
    mt5_server: str = Field(default="", max_length=100)
    mt5_symbol: str = Field(default="XAUUSD", min_length=1, max_length=40, pattern=r"^[\w.#+\-]+$")
    language: Literal["en", "ur"] = "en"
    """ur is Urdu in Latin letters."""
    setup_done: bool = False
    simple_view: bool = False
    watchlist: tuple[Literal["XAU-PERP", "XAUUSD", "BTC-PERP", "ETH-PERP"], ...] = ("XAU-PERP", "BTC-PERP", "ETH-PERP")
    desktop_notices: bool = False
    skip_range: bool = False
    """Smart breakout stays out while the market runs sideways. Only allowed once the forward test has proven it."""
    jobs_paused: bool = False
    challenge_on: bool = False
    challenge_risk_pct: Decimal = Field(default=Decimal("1"), gt=0, le=2)
    local_model: str = Field(default="", max_length=100, pattern=r"^[\w.:/\-]*$")
    """The name of the language model on this computer that may word the assistant's answers. Empty: ready sentences."""


CAREFUL: dict[str, str] = {
    "risk_per_trade_pct": "0.25", "max_group_risk_pct": "0.5", "max_open_risk_pct": "1", "max_daily_loss_pct": "1",
    "max_weekly_loss_pct": "3", "max_drawdown_pct": "8",
}  # fmt: skip
"""The start that is offered to a new owner."""
DRAWDOWN_REVIEW = Decimal("5")
"""From this fall in percent on, the app asks the owner to look at what is going wrong. New trades still need every check."""
