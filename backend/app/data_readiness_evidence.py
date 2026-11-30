"""Assemble scope-bound evidence for the fail-closed training gate."""
from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
import re

from app.training_readiness import REQUIRED_GATES, coverage_passes, evaluate_training_readiness

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _explicit_zero(value) -> bool:
    return type(value) is int and value == 0


def _aware_cutoff(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _valid_iso_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value))
    except ValueError:
        return False

