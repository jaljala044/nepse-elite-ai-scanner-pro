"""Independent-review attestation loading for research admission.

Attestation records are the only path by which ``independent_review``,
``research_rights``, ``official_fields`` and ``independent_corroboration``
may become True. A record grants nothing by existing: it must name a
reviewer, cite an evidence reference, carry a timezone-aware review
timestamp at or before the admission cutoff, and explicitly set the
claimed field to ``true``. Malformed or future-dated records are ignored
(fail closed), never repaired.
"""
import csv
import io
from dataclasses import dataclass

from .research_evidence_adapter import timestamp

FIELDS = ("independent_review", "research_rights",
          "official_fields", "independent_corroboration")
REQUIRED = ("symbol", "date", "reviewer", "evidence_ref", "reviewed_at")


@dataclass(frozen=True)
class Attestation:
    symbol: str
    date: str
    reviewer: str
    evidence_ref: str
    reviewed_at: str
    fields: tuple[str, ...]


def _parse(row):
    try:
        if any(not (row.get(k) or "").strip() for k in REQUIRED):
            return None
        timestamp(row["reviewed_at"])  # validates tz-aware ISO
    except (KeyError, ValueError, TypeError, AttributeError):
        return None
    fields = tuple(f for f in FIELDS if (row.get(f) or "").strip().lower() == "true")
    if not fields:
        return None
    return Attestation(row["symbol"].strip(), row["date"].strip(),
                       row["reviewer"].strip(), row["evidence_ref"].strip(),
                       row["reviewed_at"].strip(), fields)


def load_attestations(csv_bytes, cutoff):
    """Return {(symbol, date): Attestation}; invalid/future records dropped."""
    cutoff_ts = timestamp(cutoff)
    out = {}
    for row in csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig"), newline="")):
        att = _parse(row)
        if att is None or timestamp(att.reviewed_at) > cutoff_ts:
            continue
        key = (att.symbol, att.date)
        if key in out:
            raise ValueError("conflicting attestation for key")
        out[key] = att
    return out


def attested_fields(attestations, symbol, date):
    """Evidence kwargs granted by a valid attestation, else empty."""
    att = attestations.get((symbol, date))
    return {f: True for f in att.fields} if att else {}
