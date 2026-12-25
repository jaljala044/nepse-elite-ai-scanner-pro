"""CH07 chart preference snapshot validation, revision fencing and storage.

The authenticated HTTP boundary derives ownership from private_accounts.principal.
Its perimeter enforces same-origin writes and bounded request decoding. Preferences
remain until explicit owner-authorized deletion; no automatic expiry is applied.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import re
import sqlite3

MAX_BYTES = 128 * 1024
MAX_REVISION = 2**63 - 1
PERIODS = {
    "ema9": 9, "ema21": 21, "ema200": 200, "ema55": 55, "ema20": 20,
    "ema50": 50, "sma50": 50, "bands": 20, "rsi": 14, "rsi-smoothing": 14,
    "atr": 14, "rvol": 20, "macd-fast": 12, "macd-slow": 26,
    "macd-signal": 9, "supertrend": 10,
}
COLORS = {
    "ema9": "#eab308", "ema21": "#fb923c", "ema200": "#f472b6",
    "ema55": "#60a5fa", "ema20": "#45d6a0", "ema50": "#f0d78e",
    "sma50": "#c084fc", "bands": "#a78bfa", "vwap": "#22d3ee",
}
CHECKS = (
    "price-markers", "ema9", "ema21", "ema200", "ema55", "ema20", "ema50",
    "sma50", "bands", "rsi", "macd", "atr", "rvol", "obv", "mfi", "adx",
    "supertrend", "psar", "swings", "levels", "profile", "vwap",
)
_SCALARS = {
    "bandMultiplier": 2, "supertrendMultiplier": 3, "rsiSmoothing": "SMMA",
    "psarStep": .02, "psarMax": .2, "lineWidth": 1.7, "lineStyle": "solid",
    "lineOpacity": 1, "panelHeight": 125,
    "panelOrder": ["rsi", "macd", "atr", "rvol", "obv", "mfi", "adx"],
    "panelHeights": {key: 125 for key in ("rsi", "macd", "atr", "rvol", "obv", "mfi", "adx")},
}
_LAYOUT_TO_SETTINGS = {
    "multiplier": "bandMultiplier", "supertrendMultiplier": "supertrendMultiplier",
    "smoothing": "rsiSmoothing", "step": "psarStep", "max": "psarMax",
    "width": "lineWidth", "style": "lineStyle", "opacity": "lineOpacity",
    "height": "panelHeight", "panelOrder": "panelOrder", "panelHeights": "panelHeights",
}


class RevisionConflict(Exception):
    """A stale writer must choose explicitly rather than overwrite a snapshot."""

    def __init__(self, current):
        super().__init__("Chart preferences revision conflict")
        self.current = current


def factory_settings():
    settings = {
        "version": 1, "periods": dict(PERIODS), "colors": dict(COLORS),
        "visibility": {"chart-" + key: key in {"price-markers", "rsi"} for key in CHECKS},
        **_SCALARS,
    }
    settings["panelOrder"] = list(_SCALARS["panelOrder"])
    settings["panelHeights"] = dict(_SCALARS["panelHeights"])
    return settings


def _keys(value, expected):
    if type(value) is not dict or set(value) != set(expected):
        raise ValueError("Unexpected or missing chart preference fields")


def _integer(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def _number(value, lo, hi):
    return type(value) in (float, int) and lo <= value <= hi and math.isfinite(value)


def _text(value, maximum):
    return (type(value) is str and 1 <= len(value) <= maximum
            and value == value.strip() and all(ord(c) >= 32 and ord(c) != 127 for c in value))


def _settings(value):
    defaults = factory_settings()
    if type(value) is dict:
        value.setdefault("panelOrder", list(defaults["panelOrder"]))
        value.setdefault("panelHeights", dict(defaults["panelHeights"]))
    _keys(value, defaults)
    if not _integer(value["version"], 1, 1):
        raise ValueError("Unsupported settings version")
    periods, colors, visibility = value["periods"], value["colors"], value["visibility"]
    _keys(periods, PERIODS)
    _keys(colors, COLORS)
    _keys(visibility, defaults["visibility"])
    if (not all(_integer(v, 1, 1000) for v in periods.values())
            or periods["macd-fast"] >= periods["macd-slow"]
            or not all(type(v) is str and re.fullmatch(r"#[0-9a-fA-F]{6}", v)
                       for v in colors.values())
            or not all(type(v) is bool for v in visibility.values())
            or not _number(value["bandMultiplier"], .1, 10)
            or not _number(value["supertrendMultiplier"], .1, 10)
            or value["rsiSmoothing"] not in ("SMMA", "SMA", "EMA", "WMA", "VWMA")
            or not _number(value["psarStep"], .001, 1)
            or not _number(value["psarMax"], value["psarStep"], 1)
            or not _number(value["lineWidth"], .5, 5)
            or value["lineStyle"] not in ("solid", "dashed", "dotted")
            or not _number(value["lineOpacity"], .1, 1)
            or not _integer(value["panelHeight"], 100, 250)
            or type(value["panelOrder"]) is not list
            or len(value["panelOrder"]) != 7
            or not all(type(item) is str for item in value["panelOrder"])
            or set(value["panelOrder"]) != {"rsi", "macd", "atr", "rvol", "obv", "mfi", "adx"}
            or type(value["panelHeights"]) is not dict
            or set(value["panelHeights"]) != {"rsi", "macd", "atr", "rvol", "obv", "mfi", "adx"}
            or not all(_integer(v, 100, 250) for v in value["panelHeights"].values())):
        raise ValueError("Invalid chart settings")


def _layout(value):
    defaults = factory_settings()
    if type(value) is dict:
        value.setdefault("panelOrder", list(defaults["panelOrder"]))
        value.setdefault("panelHeights", dict(defaults["panelHeights"]))
    _keys(value, {"version", "frame", "count", "periods", "colors", "checks",
                  *_LAYOUT_TO_SETTINGS})
    if value["frame"] not in ("daily", "weekly", "monthly") or not _integer(value["count"], 20, 200):
        raise ValueError("Invalid saved layout range")
    _keys(value["checks"], CHECKS)
    _settings({
        "version": value["version"], "periods": value["periods"], "colors": value["colors"],
        "visibility": {"chart-" + key: v for key, v in value["checks"].items()},
        **{target: value[source] for source, target in _LAYOUT_TO_SETTINGS.items()},
    })


def _upgrade_known_chart_defaults(snapshot):
    """Add the newly introduced optional VWAP preference to older v1 snapshots only."""
    if type(snapshot) is not dict:
        return snapshot
    import copy
    value = copy.deepcopy(snapshot)
    settings = value.get("settings")
    if type(settings) is dict:
        colors = settings.get("colors")
        if type(colors) is dict and set(colors) == set(COLORS) - {"vwap"}:
            colors["vwap"] = COLORS["vwap"]
        visibility = settings.get("visibility")
        if type(visibility) is dict and set(visibility) == set(factory_settings()["visibility"]) - {"chart-vwap"}:
            visibility["chart-vwap"] = False
    layouts = value.get("layouts")
    if type(layouts) is list:
        for entry in layouts:
            if type(entry) is not dict or type(entry.get("layout")) is not dict:
                continue
            layout = entry["layout"]
            colors = layout.get("colors")
            if type(colors) is dict and set(colors) == set(COLORS) - {"vwap"}:
                colors["vwap"] = COLORS["vwap"]
            checks = layout.get("checks")
            if type(checks) is dict and set(checks) == set(CHECKS) - {"vwap"}:
                checks["vwap"] = False
    return value


def validate_snapshot(snapshot):
    """Return an independent canonical JSON snapshot; reject unknown data."""
    snapshot = _upgrade_known_chart_defaults(snapshot)
    _keys(snapshot, {"schema_version", "settings", "layouts"})
    if not _integer(snapshot["schema_version"], 1, 1):
        raise ValueError("Unsupported chart preference schema")
    _settings(snapshot["settings"])
    layouts = snapshot["layouts"]
    if type(layouts) is not list or len(layouts) > 20:
        raise ValueError("Invalid saved layout count")
    ids, names = set(), set()
    for entry in layouts:
        _keys(entry, {"id", "name", "layout"})
        if not _text(entry["id"], 128) or not _text(entry["name"], 40):
            raise ValueError("Invalid saved layout identity")
        if entry["id"] in ids or entry["name"] in names:
            raise ValueError("Duplicate saved layout identity")
        ids.add(entry["id"])
        names.add(entry["name"])
        _layout(entry["layout"])
    try:
        encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(encoded.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Chart preference snapshot exceeds limit")
        return json.loads(encoded)
    except (TypeError, UnicodeError, OverflowError) as exc:
        raise ValueError("Invalid chart preference JSON") from exc


def initialize(connection: sqlite3.Connection):
    """Explicit additive migration, separate from GET/PUT transactions."""
    if connection.in_transaction:
        raise ValueError("Chart preferences migration requires idle connection")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS chart_preferences (
            owner TEXT PRIMARY KEY NOT NULL,
            revision INTEGER NOT NULL CHECK(revision > 0),
            snapshot TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    connection.commit()


def _owner(owner):
    if type(owner) is not str or not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,200}", owner):
        raise ValueError("Invalid authenticated subject")


def read(connection: sqlite3.Connection, owner: str):
    _owner(owner)
    row = connection.execute(
        "SELECT revision,snapshot,updated_at FROM chart_preferences WHERE owner=?", (owner,)
    ).fetchone()
    if row is None:
        return {"schema_version": 1, "revision": 0, "settings": factory_settings(),
                "layouts": [], "updated_at": None}
    revision, raw, updated_at = row
    if not _integer(revision, 1, MAX_REVISION) or not isinstance(updated_at, str):
        raise ValueError("Invalid persisted chart preference metadata")
    checked = validate_snapshot(json.loads(raw))
    return {**checked, "revision": revision, "updated_at": updated_at}


def replace(connection: sqlite3.Connection, owner: str, expected_revision: int, snapshot):
    """Atomically compare-and-swap, returning the exact committed readback."""
    _owner(owner)
    if not _integer(expected_revision, 0, MAX_REVISION - 1):
        raise ValueError("Invalid expected revision")
    checked = validate_snapshot(snapshot)
    encoded = json.dumps(checked, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if connection.in_transaction:
        raise ValueError("Chart preference write requires idle connection")
    connection.execute("BEGIN IMMEDIATE")
    try:
        current = read(connection, owner)
        if current["revision"] != expected_revision:
            raise RevisionConflict(current)
        revision = expected_revision + 1
        updated_at = datetime.now(timezone.utc).isoformat()
        connection.execute("""
            INSERT INTO chart_preferences(owner, revision, snapshot, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,
                snapshot=excluded.snapshot, updated_at=excluded.updated_at
        """, (owner, revision, encoded, updated_at))
        verified = read(connection, owner)
        if verified != {**checked, "revision": revision, "updated_at": updated_at}:
            raise ValueError("Chart preference readback mismatch")
        connection.commit()
        return verified
    except BaseException:
        connection.rollback()
        raise
