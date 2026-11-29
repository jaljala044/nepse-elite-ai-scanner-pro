"""Derive Evidence booleans for research_admission_tiers.classify().

Every field is computed from validated inputs only: capture integrity and
causality come from research_evidence_adapter.verify_capture, session and
identity facts from the pinned reference registers, and lifecycle coverage
from effective-dated intervals. Rights, independent review, official-field
status and corroboration are never inferred — callers must pass explicit
review outcomes; the defaults keep them False so nothing self-certifies.
"""
from datetime import date

from .research_admission_inventory import CLOSED, canonical_date, valid_bar
from .research_admission_tiers import Evidence

VERIFIED_OPEN = {"verified_open", "verified_exceptional_open"}
OPEN_STATUSES = VERIFIED_OPEN | {"project_accepted_open"}


def _day(value):
    if not canonical_date(value):
        raise ValueError("noncanonical date")
    return date.fromisoformat(value)


def evidence_for_bar(row, *, capture=None, session_status=None,
                     current_identity=False, lifecycle_intervals=(),
                     conflicts=(), unique_key=False, corroborated=False,
                     official_fields=False, independent_review=False,
                     research_rights=False):
    """Build an Evidence record for one observation row.

    ``capture`` is a CaptureCheck from verify_capture (None -> provenance
    and availability fail closed). ``lifecycle_intervals`` yields mappings
    with ``effective_from``/``effective_to``/``review_status`` covering the
    row date; exactly one VERIFIED interval is required.
    """
    symbol, day_text = row.get("symbol"), row.get("date")
    if not symbol or not canonical_date(day_text):
        raise ValueError("invalid observation key")
    day = _day(day_text)
    conflict_keys = set()
    for s, d in conflicts:
        if not canonical_date(d):
            raise ValueError("invalid conflict date")
        conflict_keys.add((s, d))

    intervals = []
    for iv in lifecycle_intervals:
        start, end = _day(iv["effective_from"]), _day(iv["effective_to"]) if iv.get("effective_to") else date.max
        if start <= day <= end:
            intervals.append(iv)
    lifecycle_ok = (len(intervals) == 1
                    and intervals[0].get("review_status") == "VERIFIED")

    status = session_status
    return Evidence(
        provenance=bool(capture and capture.integrity_valid),
        research_rights=research_rights,
        valid_ohlcv=valid_bar(row),
        conflict_free=(symbol, day_text) not in conflict_keys,
        unique_key=unique_key,
        available_at_cutoff=bool(capture and capture.causal),
        project_open=status == "project_accepted_open",
        explicit_closure=status in CLOSED if status else False,
        verified_open=status in VERIFIED_OPEN if status else False,
        current_identity=current_identity,
        effective_lifecycle=lifecycle_ok,
        independent_corroboration=corroborated,
        official_fields=official_fields,
        independent_review=independent_review,
    )
