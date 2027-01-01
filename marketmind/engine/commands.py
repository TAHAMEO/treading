"""The only way to change anything. Commands run one at a time, each in one database transaction, and are logged.

Sending the same command twice (a double click, a retry) does the work once.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from marketmind.core.clock import now_ms, utc_day
from marketmind.core.instruments import INSTRUMENTS, get_instrument
from marketmind.core.settings import CAREFUL, Settings
from marketmind.core.types import TIMEFRAMES, Setup, Side
from marketmind.engine import backup, challenge, registry, shadow, store
from marketmind.engine.app import Engine
from marketmind.ledger.ledger import Kind, LedgerError, LedgerName
from marketmind.paper import fills
from marketmind.strategy.signals import STRATEGIES

log = logging.getLogger("marketmind.commands")
Money = Annotated[Decimal, Field(gt=0, le=Decimal("1e12"), allow_inf_nan=False, max_digits=24, decimal_places=8)]
Note = Annotated[str, Field(max_length=1000)]
Symbol = Annotated[str, Field(pattern=r"^[A-Z]+(-[A-Z]+)?$", max_length=20)]


class Refused(ValueError):
    """The command was refused. The message is safe to show."""


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Empty(Payload):
    pass


class SettingsChange(Payload):
    changes: dict[str, Any]


class TakeSetup(Payload):
    setup_id: str = Field(max_length=100)


class OwnTrade(Payload):
    symbol: Symbol
    side: Side
    stop: Money
    target: Money
    note: Note = ""


class TradeId(Payload):
    trade_id: int = Field(ge=1)


class TradeNote(TradeId):
    note: Note


class LedgerEntry(Payload):
    ledger: LedgerName
    kind: Literal["DEPOSIT", "WITHDRAWAL", "TRADE_PNL", "FEE"]
    amount: Annotated[Decimal, Field(allow_inf_nan=False, max_digits=24, decimal_places=8)]
    note: Note = ""


class Investment(Payload):
    kind: Literal["BUY", "SELL"]
    asset: str = Field(pattern=r"^[A-Z0-9]{2,10}$")
    quantity: Money
    price: Money
    fee: Annotated[Decimal, Field(ge=0, le=Decimal("1e12"), allow_inf_nan=False)] = Decimal(0)
    note: Note = ""


class Reverse(Payload):
    entry_id: int = Field(ge=1)
    note: Note = ""


class NewsEvent(Payload):
    ts: int = Field(ge=0, le=4_102_444_800_000)
    name: str = Field(min_length=1, max_length=100)


class ItemId(Payload):
    id: int = Field(ge=1)


class Alert(Payload):
    symbol: Symbol
    price: Money


class Tags(TradeId):
    tags: list[Annotated[str, Field(min_length=1, max_length=24, pattern=r"^[\w +\-]+$")]] = Field(max_length=8)


class NewChallenge(Payload):
    start: Annotated[Decimal, Field(ge=5, le=1000, allow_inf_nan=False, max_digits=6, decimal_places=2)] = challenge.START
    goal: Annotated[Decimal, Field(ge=6, le=100_000, allow_inf_nan=False, max_digits=8, decimal_places=2)] = challenge.GOAL


class Name(Payload):
    name: str = Field(min_length=1, max_length=80)


class FirstRun(Payload):
    language: Literal["en", "ur"]
    watchlist: list[Literal["XAU-PERP", "XAUUSD", "BTC-PERP", "ETH-PERP"]] = Field(min_length=1, max_length=4)
    balance: Annotated[Decimal, Field(ge=10, le=10_000_000, allow_inf_nan=False, max_digits=12, decimal_places=2)]
    desktop_notices: bool
    auto_paper: bool


class History(Payload):
    symbol: Symbol


class Study(Payload):
    symbol: Symbol
    strategy: str = Field(max_length=40)
    timeframe: Literal["15m", "1h", "2h", "3h", "4h"]
    cost_symbol: Symbol


Handler = Callable[[Any, int], dict[str, Any]]


class Commands:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.table: dict[str, tuple[type[Payload], Handler]] = {
            "UPDATE_SETTINGS": (SettingsChange, self._settings),
            "CONFIRM_NEWS": (Empty, self._confirm_news),
            "ADD_EVENT": (NewsEvent, self._add_event),
            "DELETE_EVENT": (ItemId, self._delete_event),
            "TAKE_SETUP": (TakeSetup, self._take_setup),
            "OPEN_OWN_TRADE": (OwnTrade, self._own_trade),
            "CLOSE_TRADE": (TradeId, self._close_trade),
            "NOTE_TRADE": (TradeNote, self._note_trade),
            "ADD_ENTRY": (LedgerEntry, self._entry),
            "ADD_INVESTMENT": (Investment, self._investment),
            "REVERSE_ENTRY": (Reverse, self._reverse),
            "ADD_ALERT": (Alert, self._add_alert),
            "DELETE_ALERT": (ItemId, self._delete_alert),
            "DOWNLOAD_HISTORY": (History, self._download),
            "RUN_STUDY": (Study, self._study),
            "FORGET_TRADES": (Empty, self._forget_trades),
            "RUN_ALL_STUDIES": (Empty, self._all_studies),
            "TAG_TRADE": (Tags, self._tag),
            "REMOVE_PICTURE": (TradeId, self._remove_picture),
            "BEGIN_CHALLENGE": (NewChallenge, self._begin_challenge),
            "END_CHALLENGE": (Empty, self._end_challenge),
            "RUN_JOB": (Name, self._run_job),
            "PROMOTE_MODEL": (Name, self._promote),
            "DROP_CHALLENGER": (Empty, self._drop_challenger),
            "MODEL_BACK": (Empty, self._model_back),
            "CHOOSE_BACKUP": (Name, self._choose_backup),
            "CANCEL_RESTORE": (Empty, self._cancel_restore),
            "FIRST_RUN": (FirstRun, self._first_run),
        }

    def run(self, command_id: str, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Runs on the engine's own thread, so commands can never overlap."""
        db = self.e.db
        text = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        done = db.execute("SELECT type, payload, ok, result FROM commands WHERE id = ?", (command_id,)).fetchone()
        if done:
            if (done["type"], done["payload"]) != (kind, text):
                return {"ok": False, "error": "This command number was already used for something else."}
            return {"ok": bool(done["ok"]), **json.loads(done["result"])}
        now = now_ms()
        entry = self.table.get(kind)
        if entry is None:
            return {"ok": False, "error": "Unknown command."}
        model, handler = entry
        before = self.e.settings
        db.execute("BEGIN IMMEDIATE")
        try:
            result = handler(model.model_validate(payload), now)
            self._log(command_id, now, kind, text, True, result)
            db.execute("COMMIT")
            log.info("command %s done", kind, extra={"cid": command_id})
            return {"ok": True, **result}
        except (Refused, LedgerError, ValidationError, ValueError) as error:
            db.execute("ROLLBACK")
            self.e.settings = before
            body = {"error": _explain(error)}
        except Exception as error:
            db.execute("ROLLBACK")
            self.e.settings = before
            log.exception("command %s failed", kind, extra={"cid": command_id})
            full = isinstance(error, sqlite3.OperationalError)
            body = {
                "error": "The change could not be saved. Check that your disk is not full."
                if full
                else "Something went wrong. Nothing was changed."
            }
        try:
            self._log(command_id, now, kind, text, False, body)
        except sqlite3.Error:
            log.exception("could not log a refused command")
        return {"ok": False, **body}

    def _log(self, command_id: str, now: int, kind: str, text: str, ok: bool, result: dict[str, Any]) -> None:
        self.e.db.execute(
            "INSERT INTO commands VALUES (?,?,?,?,?,?)", (command_id, now, kind, text, int(ok), json.dumps(result))
        )

    # --- settings, news, alerts ---------------------------------------------------------------------
    def _save(self, changes: dict[str, Any]) -> None:
        settings = Settings.model_validate({**self.e.settings.model_dump(), **changes})
        store.save_settings(self.e.db, settings)
        self.e.settings = settings

    def _settings(self, p: SettingsChange, now: int) -> dict[str, Any]:
        if "news_checked_day" in p.changes:
            raise Refused("Use the news confirmation button for this.")
        if p.changes.get("skip_range") is True and not shadow.compare(self.e.db, now)["ready"]:
            raise Refused("Not proven yet. The stricter idea first has to do better on live signals.")
        before = self.e.settings
        self._save(p.changes)
        if before.gold_costs != self.e.settings.gold_costs:
            if any(t.symbol == "XAU-PERP" for t in self.e.broker.open_trades()):
                raise Refused("Close your open gold trade first. Its costs cannot change halfway.")
            self.e.apply_costs()
        if any(k.startswith("mt5") and getattr(before, k) != getattr(self.e.settings, k) for k in p.changes):
            self.e.restart_mt5()
        return {}

    def _confirm_news(self, _: Empty, now: int) -> dict[str, Any]:
        self._save({"news_checked_day": utc_day(now)})
        return {}

    def _add_event(self, p: NewsEvent, _: int) -> dict[str, Any]:
        cur = self.e.db.execute("INSERT INTO events(ts, name) VALUES (?, ?)", (p.ts, p.name.strip()))
        return {"id": cur.lastrowid}

    def _delete_event(self, p: ItemId, _: int) -> dict[str, Any]:
        self.e.db.execute("DELETE FROM events WHERE id = ?", (p.id,))
        return {}

    def _add_alert(self, p: Alert, now: int) -> dict[str, Any]:
        get_instrument(p.symbol)
        quote = self.e.states[p.symbol].quote
        if quote is None:
            raise Refused("There is no live price for this instrument yet.")
        cur = self.e.db.execute(
            "INSERT INTO alerts(symbol, above, price, created_ts) VALUES (?,?,?,?)",
            (p.symbol, int(p.price > quote.mid), str(p.price), now),
        )
        return {"id": cur.lastrowid}

    def _delete_alert(self, p: ItemId, _: int) -> dict[str, Any]:
        self.e.db.execute("DELETE FROM alerts WHERE id = ?", (p.id,))
        return {}

    # --- paper trades ---------------------------------------------------------------------------------
    def _open(self, setup: Setup, now: int) -> dict[str, Any]:
        verdict = self.e.judge(setup, now)
        if verdict.primary is not None:
            raise Refused(f"Not allowed: {verdict.primary.message}")
        return {"trade_id": self.e.open_paper_trade(setup, now)}

    def _take_setup(self, p: TakeSetup, now: int) -> dict[str, Any]:
        setup = self.e.setups.get(p.setup_id)
        if setup is None:
            raise Refused("This setup has expired.")
        if self.e.taken(setup):
            raise Refused("This idea already has a paper trade on this market.")
        return self._open(setup, now)

    def _own_trade(self, p: OwnTrade, now: int) -> dict[str, Any]:
        get_instrument(p.symbol)
        quote = self.e.states[p.symbol].quote
        if quote is None:
            raise Refused("There is no live price for this instrument yet.")
        setup = Setup(
            f"own-{now}", p.symbol, "15m", "own_idea", p.side, now, now + 60_000, float(quote.mid), float(p.stop),
            float(p.target), "Your own idea.",
        )  # fmt: skip
        opened = self._open(setup, now)
        self.e.db.execute("UPDATE trades SET note = ? WHERE id = ?", (p.note.strip(), opened["trade_id"]))
        return opened

    def _close_trade(self, p: TradeId, now: int) -> dict[str, Any]:
        trade = next((t for t in self.e.broker.open_trades() if t.id == p.trade_id), None)
        if trade is None:
            raise Refused("That trade is not open.")
        state = self.e.states[trade.symbol]
        if state.quote is None or now - state.quote.ts > 15_000:
            raise Refused("There is no live price, so the trade cannot be closed fairly right now.")
        if now - max(trade.checked_ts, self.e.checked.get(trade.id, 0)) > 60_000:
            raise Refused("The app is still checking what happened while it was closed. Try again in a moment.")
        side_price = state.quote.bid if trade.is_long else state.quote.ask
        price = fills.exit_price(trade.is_long, side_price, Decimal(0), state.inst.costs.slippage)
        net = self.e.broker.close(trade, price, "MANUAL", now, state.inst)
        self.e.checked.pop(trade.id, None)
        self.e.settle_challenge(trade.ledger, now)
        return {"net": str(net)}

    def _note_trade(self, p: TradeNote, _: int) -> dict[str, Any]:
        if self.e.db.execute("UPDATE trades SET note = ? WHERE id = ?", (p.note, p.trade_id)).rowcount != 1:
            raise Refused("That trade does not exist.")
        return {}

    # --- records ----------------------------------------------------------------------------------------
    def _entry(self, p: LedgerEntry, now: int) -> dict[str, Any]:
        kind = Kind(p.kind)
        if p.ledger is LedgerName.CHALLENGE:
            raise Refused("Money cannot be added to a running challenge. That would hide how it really went.")
        if p.ledger in (LedgerName.PAPER, LedgerName.PRACTICE):
            if kind not in (Kind.DEPOSIT, Kind.WITHDRAWAL):
                raise Refused("Paper results come only from paper trades.")
            if kind is Kind.WITHDRAWAL and self.e.broker.open_trades(p.ledger):
                raise Refused("Close your open trades before taking money out.")
        amount = -abs(p.amount) if kind in (Kind.WITHDRAWAL, Kind.FEE) else p.amount
        return {"entry_id": self.e.ledger.post(p.ledger, kind, amount, now, p.note).id}

    def _investment(self, p: Investment, now: int) -> dict[str, Any]:
        return {"entry_id": self.e.ledger.invest(Kind(p.kind), p.asset, p.quantity, p.price, p.fee, now, p.note).id}

    def _reverse(self, p: Reverse, now: int) -> dict[str, Any]:
        row = self.e.db.execute("SELECT ledger, meta FROM ledger WHERE id = ?", (p.entry_id,)).fetchone()
        if row and row["ledger"] in ("PAPER", "PRACTICE", "CHALLENGE") and "trade" in json.loads(row["meta"]):
            raise Refused("Paper trade results cannot be reversed. That would hide a loss.")
        return {"entry_id": self.e.ledger.reverse(p.entry_id, now, p.note).id}

    def _forget_trades(self, _: Empty, __: int) -> dict[str, Any]:
        return {"removed": self.e.db.execute("DELETE FROM own_trades").rowcount}

    # --- journal, challenge, models, backups ------------------------------------------------------------
    def _tag(self, p: Tags, _: int) -> dict[str, Any]:
        text = ",".join(dict.fromkeys(t.strip().lower() for t in p.tags if t.strip()))
        if self.e.db.execute("UPDATE trades SET tags = ? WHERE id = ?", (text, p.trade_id)).rowcount != 1:
            raise Refused("That trade does not exist.")
        return {}

    def _remove_picture(self, p: TradeId, _: int) -> dict[str, Any]:
        self.e.db.execute("DELETE FROM pictures WHERE trade_id = ?", (p.trade_id,))
        return {}

    def _begin_challenge(self, p: NewChallenge, now: int) -> dict[str, Any]:
        if self.e.broker.open_trades(LedgerName.CHALLENGE):
            raise Refused("A trade of the last challenge is still open.")
        challenge.begin(self.e.db, self.e.ledger, p.start, p.goal, now)
        self._save({"challenge_on": True})
        return {}

    def _end_challenge(self, _: Empty, now: int) -> dict[str, Any]:
        if self.e.broker.open_trades(LedgerName.CHALLENGE):
            raise Refused("Close its open trade first.")
        challenge.end(self.e.db, self.e.ledger, "STOPPED", now)
        self._save({"challenge_on": False})
        return {}

    def _run_job(self, p: Name, _: int) -> dict[str, Any]:
        self.e.duties.run(p.name)
        return {}

    def _promote(self, p: Name, now: int) -> dict[str, Any]:
        registry.promote(self.e.db, p.name, self.e.duties.duel()["ready"], now)
        return {}

    def _drop_challenger(self, _: Empty, now: int) -> dict[str, Any]:
        registry.drop_challenger(self.e.db, now)
        return {}

    def _model_back(self, _: Empty, now: int) -> dict[str, Any]:
        return {"model": registry.go_back(self.e.db, now)}

    def _choose_backup(self, p: Name, _: int) -> dict[str, Any]:
        return backup.lay_ready(self.e.folder, p.name)

    def _cancel_restore(self, _: Empty, __: int) -> dict[str, Any]:
        (self.e.folder / backup.READY).unlink(missing_ok=True)
        return {}

    def _first_run(self, p: FirstRun, now: int) -> dict[str, Any]:
        """The careful limits are a start. They can be changed later, and never beyond the hard ceilings."""
        book, name = self.e.ledger, LedgerName.PAPER
        self._save({
            **CAREFUL, "language": p.language, "watchlist": tuple(dict.fromkeys(p.watchlist)), "setup_done": True,
            "desktop_notices": p.desktop_notices, "auto_paper": p.auto_paper,
            "crypto_paper_trading": any(s in ("BTC-PERP", "ETH-PERP") for s in p.watchlist),
        })  # fmt: skip
        if not book.entries(name):
            book.post(name, Kind.DEPOSIT, p.balance, now, "First paper balance")
        return {}

    # --- research ---------------------------------------------------------------------------------------
    def _download(self, p: History, _: int) -> dict[str, Any]:
        if get_instrument(p.symbol).source != "okx":
            raise Refused("History can be downloaded only for the OKX instruments.")
        if not self.e.online:
            raise Refused("The app was started in offline mode.")
        self.e.start_job(lambda: self.e.download_history(p.symbol), "Starting the download")
        return {}

    def _study(self, p: Study, _: int) -> dict[str, Any]:
        get_instrument(p.symbol)
        get_instrument(p.cost_symbol)
        if p.strategy not in STRATEGIES or p.timeframe not in TIMEFRAMES:
            raise Refused("Unknown idea or timeframe.")
        if INSTRUMENTS[p.cost_symbol].simulated:
            raise Refused("Practice costs cannot be used in a real test.")
        self.e.start_job(lambda: self.e.run_study(p.symbol, p.strategy, p.timeframe, p.cost_symbol), "Testing the idea")
        return {}

    def _all_studies(self, _: Empty, __: int) -> dict[str, Any]:
        self.e.start_job(self.e.run_all_studies, "Preparing the tests")
        return {}


def _explain(error: Exception) -> str:
    if isinstance(error, ValidationError):
        first = error.errors()[0]
        field = ".".join(str(x) for x in first["loc"] if x != "changes") or "value"
        return f"{field.replace('_', ' ').capitalize()}: {first['msg']}."
    return str(error)
