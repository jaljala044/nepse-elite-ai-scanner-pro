"""Private portfolio ledger with deterministic weighted-average accounting.

Market prices and corporate-action adjustments are intentionally not sourced here.
All monetary values are stored as decimal strings; no binary floats are used.
"""
from __future__ import annotations

import os
import re
import sqlite3
import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN, localcontext
from pathlib import Path
from uuid import uuid4

_SYMBOL = re.compile(r"[A-Z0-9]{1,20}")
_NAME_LIMIT = 100
MAX_TRANSACTION_QUANTITY = Decimal("9" * 64)
# Legacy ledgers may contain quantities far beyond the write cap (e.g.
# "1E+5000"). Decimal context precision must exceed their digit count
# so position/balance arithmetic stays exact instead of rounding or
# hitting Python's int<->str digit limit.
_LEDGER_DECIMAL_PRECISION = 10000


def _decimal(value, field: str, *, allow_zero: bool = False) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite decimal") from exc
    if not result.is_finite() or result < 0 or (not allow_zero and result == 0):
        raise ValueError(f"{field} must be {'non-negative' if allow_zero else 'positive'} and finite")
    return result


def _connect():
    path = Path(os.getenv("NEPSE_PORTFOLIO_DB", "private/portfolios.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Portfolio rows contain private financial information. Create the database
    # with restrictive permissions before SQLite opens it, and tighten existing
    # paths on every connection. O_NOFOLLOW prevents silently opening a symlink.
    os.chmod(path.parent, 0o700)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS portfolios (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_portfolios_owner ON portfolios(owner);
        CREATE TABLE IF NOT EXISTS portfolio_transactions (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
            quantity TEXT NOT NULL,
            price TEXT NOT NULL,
            fees TEXT NOT NULL,
            trade_date TEXT NOT NULL,
            idempotency_key TEXT,
            created_at TEXT NOT NULL,
            ledger_sequence INTEGER,
            UNIQUE(owner, idempotency_key)
        );
        CREATE INDEX IF NOT EXISTS idx_portfolio_tx_order
            ON portfolio_transactions(owner, portfolio_id, symbol, trade_date, created_at, id);
        CREATE TABLE IF NOT EXISTS portfolio_position_balances (
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            symbol TEXT NOT NULL,
            quantity TEXT NOT NULL,
            PRIMARY KEY(owner, portfolio_id, symbol)
        );
        CREATE TABLE IF NOT EXISTS portfolio_metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS portfolio_holding_preferences (
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            symbol TEXT NOT NULL,
            horizon TEXT NOT NULL,
            risk_preference TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(owner, portfolio_id, symbol)
        );
        CREATE INDEX IF NOT EXISTS idx_portfolio_preferences_owner
            ON portfolio_holding_preferences(owner, portfolio_id);
        CREATE TABLE IF NOT EXISTS portfolio_alert_rules (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            symbol TEXT NOT NULL,
            rule_type TEXT NOT NULL CHECK(rule_type IN (
                'price_above','price_below','volume_above','indicator_cross','level_touch'
            )),
            config_json TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            idempotency_key TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_portfolio_alert_owner
            ON portfolio_alert_rules(owner, portfolio_id, created_at, id);
    """)
    alert_columns = {row["name"] for row in con.execute("PRAGMA table_info(portfolio_alert_rules)")}
    if "idempotency_key" not in alert_columns:
        con.execute("ALTER TABLE portfolio_alert_rules ADD COLUMN idempotency_key TEXT")
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_portfolio_alert_idempotency "
        "ON portfolio_alert_rules(owner, idempotency_key) WHERE idempotency_key IS NOT NULL"
    )
    columns = {row["name"] for row in con.execute("PRAGMA table_info(portfolios)")}
    if "deleted_at" not in columns:
        con.execute("ALTER TABLE portfolios ADD COLUMN deleted_at TEXT")
    tx_columns = {row["name"] for row in con.execute("PRAGMA table_info(portfolio_transactions)")}
    if "ledger_sequence" not in tx_columns:
        con.execute("ALTER TABLE portfolio_transactions ADD COLUMN ledger_sequence INTEGER")
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_portfolio_tx_symbol_sequence "
        "ON portfolio_transactions(owner, portfolio_id, symbol, trade_date, ledger_sequence)"
    )
    # Repair any rows left without a sequence by an interrupted additive
    # migration. BEGIN IMMEDIATE in writers serializes future sequence allocation.
    next_sequence = con.execute(
        "SELECT COALESCE(MAX(ledger_sequence), 0) + 1 FROM portfolio_transactions"
    ).fetchone()[0]
    pending = con.execute(
        "SELECT id FROM portfolio_transactions WHERE ledger_sequence IS NULL "
        "ORDER BY trade_date, created_at, id"
    ).fetchall()
    for offset, row in enumerate(pending):
        con.execute(
            "UPDATE portfolio_transactions SET ledger_sequence=? WHERE id=?",
            (next_sequence + offset, row["id"]),
        )
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_portfolio_tx_sequence "
        "ON portfolio_transactions(ledger_sequence)"
    )
    con.commit()
    migrated = con.execute(
        "SELECT 1 FROM portfolio_metadata WHERE key='position_balances_v1'"
    ).fetchone()
    if migrated is None:
        con.execute("BEGIN IMMEDIATE")
        # Another connection may have completed the migration while this
        # connection waited for the writer reservation. Recheck under the lock.
        migrated = con.execute(
            "SELECT 1 FROM portfolio_metadata WHERE key='position_balances_v1'"
        ).fetchone()
        if migrated is None:
            rows = con.execute(
                """SELECT owner,portfolio_id,symbol,side,quantity
                   FROM portfolio_transactions
                   ORDER BY owner,portfolio_id,symbol,trade_date,ledger_sequence"""
            ).fetchall()
            balances = {}
            with localcontext() as ctx:
                ctx.prec = _LEDGER_DECIMAL_PRECISION
                for row in rows:
                    key = (row["owner"], row["portfolio_id"], row["symbol"])
                    quantity = Decimal(row["quantity"])
                    balance = balances.get(key, Decimal(0))
                    balance = balance + quantity if row["side"] == "BUY" else balance - quantity
                    if balance < 0:
                        raise ValueError("historical sells exceed buys for " + row["symbol"])
                    balances[key] = balance
            con.executemany(
                """INSERT INTO portfolio_position_balances(owner,portfolio_id,symbol,quantity)
                   VALUES (?,?,?,?)""",
                [(owner, portfolio_id, symbol, str(quantity))
                 for (owner, portfolio_id, symbol), quantity in balances.items()],
            )
            con.execute(
                "INSERT INTO portfolio_metadata(key,value) VALUES ('position_balances_v1','complete')"
            )
        con.commit()
    return con


def _portfolio(row):
    return {"id": row["id"], "name": row["name"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def create_portfolio(owner: str, name: str) -> dict:
    name = str(name).strip()
    if not name or len(name) > _NAME_LIMIT:
        raise ValueError("name must contain 1 to 100 characters")
    now = datetime.now(timezone.utc).isoformat()
    item_id = str(uuid4())
    with _connect() as con:
        con.execute(
            "INSERT INTO portfolios (id,owner,name,created_at,updated_at,deleted_at) VALUES (?,?,?,?,?,NULL)",
            (item_id, owner, name, now, now))
        row = con.execute("SELECT * FROM portfolios WHERE id=? AND owner=?",
                          (item_id, owner)).fetchone()
    return _portfolio(row)


def list_portfolios(owner: str) -> list[dict]:
    with _connect() as con:
        rows = con.execute("SELECT * FROM portfolios WHERE owner=? AND deleted_at IS NULL ORDER BY created_at,id",
                           (owner,)).fetchall()
    return [_portfolio(row) for row in rows]


def list_archived_portfolios(owner: str) -> list[dict]:
    with _connect() as con:
        rows = con.execute(
            """SELECT id,name,created_at,updated_at,deleted_at
               FROM portfolios WHERE owner=? AND deleted_at IS NOT NULL
               ORDER BY deleted_at,id""",
            (owner,),
        ).fetchall()
    return [
        {"id": row["id"], "name": row["name"], "created_at": row["created_at"],
         "updated_at": row["updated_at"], "archived_at": row["deleted_at"]}
        for row in rows
    ]


def get_portfolio(owner: str, portfolio_id: str) -> dict | None:
    with _connect() as con:
        row = con.execute("SELECT * FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
                          (portfolio_id, owner)).fetchone()
    return _portfolio(row) if row else None


def update_portfolio(owner: str, portfolio_id: str, name: str) -> dict | None:
    name = str(name).strip()
    if not name or len(name) > _NAME_LIMIT:
        raise ValueError("name must contain 1 to 100 characters")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        changed = con.execute(
            "UPDATE portfolios SET name=?,updated_at=? WHERE id=? AND owner=? AND deleted_at IS NULL",
            (name, now, portfolio_id, owner)).rowcount
        row = con.execute("SELECT * FROM portfolios WHERE id=? AND owner=?",
                          (portfolio_id, owner)).fetchone() if changed else None
    return _portfolio(row) if row else None


def delete_portfolio(owner: str, portfolio_id: str) -> bool:
    # A user-visible delete hides the portfolio but does not erase its immutable
    # transaction ledger. Any eventual privacy/account-erasure workflow is a
    # separate, explicit retention-policy operation.
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        changed = con.execute(
            "UPDATE portfolios SET deleted_at=?,updated_at=? "
            "WHERE id=? AND owner=? AND deleted_at IS NULL",
            (now, now, portfolio_id, owner)).rowcount
    return bool(changed)


def add_transaction(owner: str, portfolio_id: str, *, symbol: str, side: str,
                    quantity, price, fees=0, trade_date: str,
                    idempotency_key: str | None = None) -> dict:
    symbol = str(symbol).strip().upper()
    side = str(side).strip().upper()
    if not _SYMBOL.fullmatch(symbol):
        raise ValueError("symbol must be 1 to 20 uppercase letters or digits")
    if side not in {"BUY", "SELL"}:
        raise ValueError("side must be BUY or SELL")
    qty = _decimal(quantity, "quantity")
    if qty != qty.to_integral_value():
        raise ValueError("quantity must be a positive whole share count")
    qty = qty.to_integral_value()
    unit_price = _decimal(price, "price")
    fee = _decimal(fees, "fees", allow_zero=True)
    date_text = str(trade_date)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_text):
        raise ValueError("trade_date must be YYYY-MM-DD")
    try:
        normalized_date = date.fromisoformat(date_text).isoformat()
    except ValueError as exc:
        raise ValueError("trade_date must be YYYY-MM-DD") from exc
    if idempotency_key is not None:
        idempotency_key = str(idempotency_key).strip()
        if not idempotency_key or len(idempotency_key) > 200:
            raise ValueError("idempotency_key must contain 1 to 200 characters")
    transaction_id = str(uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        # Serialize the idempotency lookup + insert so concurrent replays cannot
        # race past the pre-insert check. SQLite grants the write reservation
        # before either request reads the idempotency key.
        con.execute("BEGIN IMMEDIATE")
        # Resolve an idempotency replay before checking whether its portfolio
        # is still active. A prior committed write remains recoverable after a
        # cross-tab archive; an unknown key still cannot write to an archived
        # target.
        if idempotency_key:
            prior = con.execute(
                "SELECT * FROM portfolio_transactions WHERE owner=? AND idempotency_key=?",
                (owner, idempotency_key)).fetchone()
            if prior:
                if (prior["portfolio_id"], prior["symbol"], prior["side"], Decimal(prior["quantity"]),
                    Decimal(prior["price"]), Decimal(prior["fees"]), prior["trade_date"]) != (
                    portfolio_id, symbol, side, qty, unit_price, fee, normalized_date):
                    raise ValueError("idempotency_key already used for a different transaction")
                return _transaction(prior)
        if qty > MAX_TRANSACTION_QUANTITY:
            raise ValueError("quantity exceeds supported whole share limit")
        portfolio = con.execute("SELECT id FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
                                (portfolio_id, owner)).fetchone()
        if portfolio is None:
            raise LookupError("portfolio not found")
        if side == "SELL":
            position = _calculate_positions(con, owner, portfolio_id).get(symbol)
            available = Decimal(position["quantity"]) if position else Decimal(0)
            if qty > available:
                raise ValueError("sell quantity exceeds available shares")
        ledger_sequence = con.execute(
            "SELECT COALESCE(MAX(ledger_sequence), 0) + 1 FROM portfolio_transactions"
        ).fetchone()[0]
        con.execute("""INSERT INTO portfolio_transactions
            (id,owner,portfolio_id,symbol,side,quantity,price,fees,trade_date,
             idempotency_key,created_at,ledger_sequence)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (transaction_id, owner, portfolio_id, symbol, side, str(qty), str(unit_price),
             str(fee), normalized_date, idempotency_key, now, ledger_sequence))
        # Recompute the complete chronological ledger before committing. This
        # rejects backdated sells that would make an earlier position negative.
        _calculate_positions(con, owner, portfolio_id)
        prior_balance = con.execute(
            """SELECT quantity FROM portfolio_position_balances
               WHERE owner=? AND portfolio_id=? AND symbol=?""",
            (owner, portfolio_id, symbol),
        ).fetchone()
        with localcontext() as ctx:
            ctx.prec = _LEDGER_DECIMAL_PRECISION
            balance = Decimal(prior_balance["quantity"]) if prior_balance else Decimal(0)
            balance = balance + qty if side == "BUY" else balance - qty
        if balance < 0:
            raise ValueError("portfolio holding ledger is invalid")
        con.execute(
            """INSERT INTO portfolio_position_balances(owner,portfolio_id,symbol,quantity)
               VALUES (?,?,?,?)
               ON CONFLICT(owner,portfolio_id,symbol)
               DO UPDATE SET quantity=excluded.quantity""",
            (owner, portfolio_id, symbol, str(balance)),
        )
        row = con.execute("SELECT * FROM portfolio_transactions WHERE id=?",
                          (transaction_id,)).fetchone()
    return _transaction(row)


def _transaction(row):
    return {key: row[key] for key in
            ("id", "portfolio_id", "symbol", "side", "quantity", "price", "fees",
             "trade_date", "created_at")}


def transaction_by_idempotency_key(owner: str, idempotency_key: str) -> dict | None:
    """Resolve an uncertain write using only the authenticated owner's opaque key."""
    key = str(idempotency_key).strip()
    if not key or len(key) > 200:
        raise ValueError("idempotency_key must contain 1 to 200 characters")
    with _connect() as con:
        row = con.execute(
            """SELECT tx.* FROM portfolio_transactions AS tx
               JOIN portfolios AS p ON p.id=tx.portfolio_id AND p.owner=tx.owner
               WHERE tx.owner=? AND tx.idempotency_key=?""",
            (owner, key),
        ).fetchone()
    return _transaction(row) if row else None


def transaction_reconciliation_by_idempotency_key(owner: str, idempotency_key: str) -> dict | None:
    """Return an owner's exact committed ledger for recovery, including archived portfolios.

    This narrow lookup is available only through an existing opaque transaction key.
    It does not make archived portfolios generally listable or writable.
    """
    key = str(idempotency_key).strip()
    if not key or len(key) > 200:
        raise ValueError("idempotency_key must contain 1 to 200 characters")
    with _connect() as con:
        # Connection setup may have repaired legacy ledger sequences.
        # Finish that migration before opening the read snapshot.
        con.commit()
        # Keep the transaction, ledger, and archive flag on one SQLite snapshot.
        con.execute("BEGIN")
        row = con.execute(
            """SELECT tx.* FROM portfolio_transactions AS tx
               JOIN portfolios AS p ON p.id=tx.portfolio_id AND p.owner=tx.owner
               WHERE tx.owner=? AND tx.idempotency_key=?""",
            (owner, key),
        ).fetchone()
        if row is None:
            return None
        ledger = con.execute(
            """SELECT tx.* FROM portfolio_transactions AS tx
               JOIN portfolios AS p ON p.id=tx.portfolio_id AND p.owner=tx.owner
               WHERE tx.owner=? AND tx.portfolio_id=?
               ORDER BY tx.trade_date,tx.ledger_sequence""",
            (owner, row["portfolio_id"]),
        ).fetchall()
        return {
            "transaction": _transaction(row),
            "portfolio_id": row["portfolio_id"],
            "archived": bool(con.execute(
                "SELECT deleted_at IS NOT NULL FROM portfolios WHERE id=? AND owner=?",
                (row["portfolio_id"], owner),
            ).fetchone()[0]),
            "transactions": [_transaction(item) for item in ledger],
        }


def _calculate_positions(con, owner: str, portfolio_id: str) -> dict[str, dict]:
    rows = con.execute("""SELECT * FROM portfolio_transactions
        WHERE owner=? AND portfolio_id=?
        ORDER BY trade_date,ledger_sequence""", (owner, portfolio_id)).fetchall()
    state: dict[str, dict[str, Decimal]] = {}
    for row in rows:
        symbol = row["symbol"]
        position = state.setdefault(symbol, {
            "quantity": Decimal(0), "cost_basis": Decimal(0), "realized_pnl": Decimal(0)
        })
        qty, price, fees = Decimal(row["quantity"]), Decimal(row["price"]), Decimal(row["fees"])
        shares = qty.to_integral_value(rounding=ROUND_DOWN)
        prior_quantity = position["quantity"]
        is_buy = row["side"] == "BUY"
        if not is_buy and shares > prior_quantity:
            raise ValueError(f"historical sells exceed buys for {symbol}")
        # Keep whole-share totals within the legacy ledger precision while
        # leaving money arithmetic at the established Decimal context.
        with localcontext() as ctx:
            ctx.prec = _LEDGER_DECIMAL_PRECISION
            position["quantity"] = prior_quantity + shares if is_buy else prior_quantity - shares
        if is_buy:
            position["cost_basis"] += qty * price + fees
        else:
            average_cost = position["cost_basis"] / prior_quantity
            position["realized_pnl"] += qty * price - fees - average_cost * qty
            position["cost_basis"] = average_cost * position["quantity"]
    result = {}
    for symbol, p in state.items():
        avg = p["cost_basis"] / Decimal(p["quantity"]) if p["quantity"] else Decimal(0)
        result[symbol] = {
            "symbol": symbol,
            "quantity": str(p["quantity"]),
            # The allocation parser consumes ordinary decimal notation; avoid\n            # scientific notation for extreme but valid legacy ledger values.\n            "cost_basis": format(p["cost_basis"], "f"),
            "average_cost": str(avg),
            "realized_pnl": str(p["realized_pnl"]),
            "market_value": None,
            "unrealized_pnl": None,
            "valuation_status": "price_not_supplied",
            "corporate_action_status": "not_adjusted_unless_verified_event_is_applied",
        }
    return result


def portfolio_positions(owner: str, portfolio_id: str) -> list[dict] | None:
    with _connect() as con:
        exists = con.execute("SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
                             (portfolio_id, owner)).fetchone()
        if not exists:
            return None
        return list(_calculate_positions(con, owner, portfolio_id).values())


def portfolio_transactions(owner: str, portfolio_id: str) -> list[dict] | None:
    with _connect() as con:
        exists = con.execute("SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
                             (portfolio_id, owner)).fetchone()
        if not exists:
            return None
        rows = con.execute("""SELECT * FROM portfolio_transactions
            WHERE owner=? AND portfolio_id=? ORDER BY trade_date,ledger_sequence""",
            (owner, portfolio_id)).fetchall()
    return [_transaction(row) for row in rows]


HOLDING_HORIZONS = {"short_term", "one_to_three_months", "three_to_six_months", "long_term"}
HOLDING_RISK_PREFERENCES = {"capital_protection", "balanced", "aggressive_growth"}


def set_holding_preference(owner: str, portfolio_id: str, *, symbol: str, horizon: str, risk_preference: str) -> dict:
    ticker = str(symbol).strip().upper()
    if not _SYMBOL.fullmatch(ticker):
        raise ValueError("symbol must be 1 to 20 uppercase letters or digits")
    if horizon not in HOLDING_HORIZONS:
        raise ValueError("unsupported investment horizon")
    if risk_preference not in HOLDING_RISK_PREFERENCES:
        raise ValueError("unsupported risk preference")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        exists = con.execute("SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL", (portfolio_id, owner)).fetchone()
        if exists is None:
            raise LookupError("portfolio not found")
        holding = con.execute(
            "SELECT 1 FROM portfolio_transactions WHERE owner=? AND portfolio_id=? AND symbol=? LIMIT 1",
            (owner, portfolio_id, ticker),
        ).fetchone()
        if holding is None:
            raise LookupError("holding not found")
        con.execute("INSERT INTO portfolio_holding_preferences (owner,portfolio_id,symbol,horizon,risk_preference,created_at,updated_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(owner,portfolio_id,symbol) DO UPDATE SET horizon=excluded.horizon,risk_preference=excluded.risk_preference,updated_at=excluded.updated_at", (owner, portfolio_id, ticker, horizon, risk_preference, now, now))
        row = con.execute("SELECT symbol,horizon,risk_preference,created_at,updated_at FROM portfolio_holding_preferences WHERE owner=? AND portfolio_id=? AND symbol=?", (owner, portfolio_id, ticker)).fetchone()
    return dict(row)


def list_holding_preferences(owner: str, portfolio_id: str) -> list[dict] | None:
    with _connect() as con:
        exists = con.execute("SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL", (portfolio_id, owner)).fetchone()
        if exists is None:
            return None
        rows = con.execute("SELECT symbol,horizon,risk_preference,created_at,updated_at FROM portfolio_holding_preferences WHERE owner=? AND portfolio_id=? ORDER BY symbol", (owner, portfolio_id)).fetchall()
    return [dict(row) for row in rows]


# SQLite stores quantities as text and the ledger uses Decimal arithmetic.
# Keep a generous 64-digit ceiling to reject pathological exponents without
# breaking exact large-share ledger reconciliations already supported by tests.
MAX_WHOLE_SHARE_QUANTITY = MAX_TRANSACTION_QUANTITY
ALERT_RULE_TYPES = {"price_above", "price_below", "volume_above", "indicator_cross", "level_touch"}
# Alert configuration shares the private accounting database. Bound the amount
# of preference data any owner can add so alert writes cannot grow without
# limit or monopolize the serialized SQLite writer.
ALERT_RULES_PER_PORTFOLIO_LIMIT = 50
ALERT_RULES_PER_OWNER_LIMIT = 200


def _alert_config(rule_type: str, config: dict) -> dict:
    if rule_type not in ALERT_RULE_TYPES or not isinstance(config, dict):
        raise ValueError("unsupported alert rule")
    allowed = {
        "price_above": {"threshold"},
        "price_below": {"threshold"},
        "volume_above": {"minimum_volume"},
        "indicator_cross": {"indicator", "period", "direction", "threshold"},
        "level_touch": {"level", "direction"},
    }[rule_type]
    if set(config) != allowed:
        raise ValueError("alert config fields do not match rule type")
    normalized = {}
    if rule_type in {"price_above", "price_below"}:
        value = _decimal(config["threshold"], "threshold")
        normalized["threshold"] = str(value)
    elif rule_type == "volume_above":
        value = _decimal(config["minimum_volume"], "minimum_volume")
        if value != value.to_integral_value():
            raise ValueError("minimum_volume must be a whole share count")
        normalized["minimum_volume"] = str(value)
    elif rule_type == "indicator_cross":
        indicator = str(config["indicator"]).strip().upper()
        if indicator not in {"RSI", "EMA", "SMA", "MACD"}:
            raise ValueError("unsupported alert indicator")
        period = config["period"]
        if type(period) is not int or not 1 <= period <= 500:
            raise ValueError("indicator period must be between 1 and 500")
        direction = str(config["direction"]).strip().lower()
        if direction not in {"cross_above", "cross_below"}:
            raise ValueError("unsupported indicator direction")
        threshold = _decimal(config["threshold"], "threshold", allow_zero=True)
        normalized.update(indicator=indicator, period=period, direction=direction,
                          threshold=str(threshold))
    else:
        level = _decimal(config["level"], "level")
        direction = str(config["direction"]).strip().lower()
        if direction not in {"touch", "cross_above", "cross_below"}:
            raise ValueError("unsupported level direction")
        normalized.update(level=str(level), direction=direction)
    return normalized


def create_alert_rule(owner: str, portfolio_id: str, *, symbol: str,
                      rule_type: str, config: dict, enabled: bool = False,
                      idempotency_key: str | None = None) -> dict:
    key = None if idempotency_key is None else str(idempotency_key).strip().lower()
    if key is not None and not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("idempotency_key must be a 64-character lowercase hexadecimal token")
    ticker = str(symbol).strip().upper()
    if not _SYMBOL.fullmatch(ticker):
        raise ValueError("symbol must be 1 to 20 uppercase letters or digits")
    if type(enabled) is not bool:
        raise ValueError("enabled must be boolean")
    normalized = _alert_config(rule_type, config)
    now = datetime.now(timezone.utc).isoformat()
    rule_id = str(uuid4())
    with _connect() as con:
        # Finish any additive migration, then serialize the open-holding check and insert.
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        prior = con.execute(
            """SELECT id,portfolio_id,symbol,rule_type,config_json,enabled,created_at,updated_at
               FROM portfolio_alert_rules WHERE owner=? AND idempotency_key=?""",
            (owner, key),
        ).fetchone() if key is not None else None
        if prior is not None:
            same_request = (
                prior["portfolio_id"] == portfolio_id
                and prior["symbol"] == ticker
                and prior["rule_type"] == rule_type
                and json.loads(prior["config_json"]) == normalized
                and bool(prior["enabled"]) is enabled
            )
            if not same_request:
                raise ValueError("idempotency_key already used for a different alert rule")
            return _alert_rule(prior)
        exists = con.execute(
            "SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
            (portfolio_id, owner),
        ).fetchone()
        if exists is None:
            raise LookupError("portfolio not found")
        portfolio_rule_count = con.execute(
            "SELECT COUNT(*) FROM portfolio_alert_rules WHERE owner=? AND portfolio_id=?",
            (owner, portfolio_id),
        ).fetchone()[0]
        owner_rule_count = con.execute(
            "SELECT COUNT(*) FROM portfolio_alert_rules WHERE owner=?",
            (owner,),
        ).fetchone()[0]
        if portfolio_rule_count >= ALERT_RULES_PER_PORTFOLIO_LIMIT:
            raise ValueError("portfolio alert rule limit reached")
        if owner_rule_count >= ALERT_RULES_PER_OWNER_LIMIT:
            raise ValueError("owner alert rule limit reached")

        # Re-validate the immutable chronological ledger before trusting a
        # cached balance. A corrupt/backdated ledger must fail closed rather
        # than create an alert against a stale position projection.
        positions = _calculate_positions(con, owner, portfolio_id)
        position = positions.get(ticker)
        open_quantity = Decimal(position["quantity"]) if position else Decimal(0)
        if open_quantity <= 0:
            raise LookupError("open holding not found")
        con.execute(
            """INSERT INTO portfolio_alert_rules
               (id,owner,portfolio_id,symbol,rule_type,config_json,enabled,created_at,updated_at,idempotency_key)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (rule_id, owner, portfolio_id, ticker, rule_type,
             json.dumps(normalized, sort_keys=True, separators=(",", ":")),
             int(enabled), now, now, key),
        )
        row = con.execute(
            """SELECT id,portfolio_id,symbol,rule_type,config_json,enabled,created_at,updated_at
               FROM portfolio_alert_rules WHERE id=? AND owner=?""",
            (rule_id, owner),
        ).fetchone()
    return _alert_rule(row)


def _alert_rule(row) -> dict:
    return {
        "id": row["id"], "portfolio_id": row["portfolio_id"],
        "symbol": row["symbol"], "rule_type": row["rule_type"],
        "config": json.loads(row["config_json"]), "enabled": bool(row["enabled"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def list_alert_rules(owner: str, portfolio_id: str) -> list[dict] | None:
    # Archived portfolios remain owner-readable for alert cleanup. Rule listing
    # does not make an archived portfolio writable or eligible for evaluation.
    with _connect() as con:
        exists = con.execute(
            "SELECT 1 FROM portfolios WHERE id=? AND owner=?",
            (portfolio_id, owner),
        ).fetchone()
        if exists is None:
            return None
        rows = con.execute(
            """SELECT id,portfolio_id,symbol,rule_type,config_json,enabled,created_at,updated_at
               FROM portfolio_alert_rules WHERE owner=? AND portfolio_id=?
               ORDER BY created_at,id""",
            (owner, portfolio_id),
        ).fetchall()
    return [_alert_rule(row) for row in rows]


def set_alert_rule_enabled(owner: str, portfolio_id: str, rule_id: str,
                           enabled: bool) -> dict | None:
    if type(enabled) is not bool:
        raise ValueError("enabled must be boolean")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as con:
        changed = con.execute(
            """UPDATE portfolio_alert_rules SET enabled=?,updated_at=?
               WHERE id=? AND owner=? AND portfolio_id=?
               AND EXISTS (SELECT 1 FROM portfolios p WHERE p.id=? AND p.owner=?
                           AND p.deleted_at IS NULL)""",
            (int(enabled), now, rule_id, owner, portfolio_id, portfolio_id, owner),
        ).rowcount
        if not changed:
            return None
        row = con.execute(
            """SELECT id,portfolio_id,symbol,rule_type,config_json,enabled,created_at,updated_at
               FROM portfolio_alert_rules WHERE id=? AND owner=? AND portfolio_id=?""",
            (rule_id, owner, portfolio_id),
        ).fetchone()
    return _alert_rule(row)


def delete_alert_rule(owner: str, portfolio_id: str, rule_id: str) -> bool:
    # Permit the owner to reclaim quota after archiving a portfolio. The
    # archived portfolio's immutable transaction ledger is not affected.
    with _connect() as con:
        return bool(con.execute(
            """DELETE FROM portfolio_alert_rules
               WHERE id=? AND owner=? AND portfolio_id=?
               AND EXISTS (SELECT 1 FROM portfolios p WHERE p.id=? AND p.owner=?)""",
            (rule_id, owner, portfolio_id, portfolio_id, owner),
        ).rowcount)
