"""Owner settings. Limits have hard ceilings that the app will not go past."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    risk_per_trade_pct: Decimal = Field(default=Decimal("0.5"), gt=0, le=2)
    max_daily_loss_pct: Decimal = Field(default=Decimal("2"), gt=0, le=5)
    max_open_risk_pct: Decimal = Field(default=Decimal("2"), gt=0, le=6)
    max_open_trades: int = Field(default=3, ge=1, le=10)
    max_cost_share_pct: Decimal = Field(default=Decimal("25"), gt=0, le=50)
    max_leverage: Decimal = Field(default=Decimal("10"), ge=1, le=30)
    news_block_minutes: int = Field(default=30, ge=5, le=240)
    kill_switch: bool = False
    crypto_paper_trading: bool = False
    auto_paper: bool = False
    record_market_data: bool = False
    news_checked_day: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    mt5_enabled: bool = False
    mt5_login: int | None = Field(default=None, ge=1, le=2**53)
    mt5_server: str = Field(default="", max_length=100)
    mt5_symbol: str = Field(default="XAUUSD", min_length=1, max_length=40, pattern=r"^[\w.#+\-]+$")
