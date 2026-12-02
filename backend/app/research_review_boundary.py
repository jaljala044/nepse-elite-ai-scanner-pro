"""Offline evidence review; no licensing or production admission is inferred."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from .research_evidence_adapter import verify_capture, timestamp
from .research_admission_inventory import valid_bar

FIELDS = ("open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class ProviderCapture:
    provider: str
    lineage: str
    raw: bytes
    digest: str
    size: int
    captured_at: str
    available_at: str
    # The parser must be separately reviewed; caller-provided rows alone
    # are not evidence of what the raw bytes contain.


def review_rights_document(raw, expected_hash):
    """Check document integrity, never infer a legal grant from its existence."""
    return {"document_integrity": bool(raw) and sha256(raw).hexdigest() == expected_hash,
            "rights_verified": False, "admission_allowed": False}


def compare_candidate_bars(first, second, first_row, second_row, cutoff):
    """Compare normalized candidate fields; independence remains review-only."""
    captures = [verify_capture(c.raw, c.digest, c.size, c.captured_at,
                               c.available_at, cutoff) for c in (first, second)]
    integrity = all(c.integrity_valid and c.causal for c in captures)
    distinct_claims = bool(first.provider.strip() and second.provider.strip()
                           and first.lineage.strip() and second.lineage.strip()
                           and first.provider.strip().casefold() != second.provider.strip().casefold()
                           and first.lineage.strip().casefold() != second.lineage.strip().casefold()
                           and first.digest != second.digest)
    same_key = (first_row.get("symbol") == second_row.get("symbol")
                and bool(first_row.get("symbol"))
                and first_row.get("date") == second_row.get("date")
                and bool(first_row.get("date")))
    equal_fields = (same_key and valid_bar(first_row) and valid_bar(second_row)
                    and all(Decimal(str(first_row[k])) == Decimal(str(second_row[k]))
                            for k in FIELDS))
    return {"capture_integrity_and_causality": integrity,
            "distinct_claimed_lineages": distinct_claims,
            "candidate_ohlcv_match": equal_fields,
            "review_candidate": integrity and distinct_claims and equal_fields,
            "independent_corroboration_verified": False,
            "rights_verified": False, "scanner_admission": False,
            "production_admission": False}


def consensus_review_keys(csv_bytes):
    """Load a cross-source consensus matrix into corroboration candidates.

    Accepts the exception-evidence consensus matrix format
    (``symbol,date,...,chukul_all_ohlc_match,sharesansar_all_ohlc_match,...``)
    and returns ``{(symbol, date)}`` for rows where a secondary archive
    reproduces the full OHLC tuple. These are *review candidates* for the
    ``independent_corroboration`` evidence field — the matrix is derived
    evidence, so callers must still route them through attestation before
    treating corroboration as verified. Malformed rows are skipped.
    """
    import csv
    import io
    keys = set()
    for row in csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig"), newline="")):
        symbol, day = (row.get("symbol") or "").strip(), (row.get("date") or "").strip()
        if not symbol or not day:
            continue
        if (row.get("chukul_all_ohlc_match") or "").strip().lower() == "true" or \
           (row.get("sharesansar_all_ohlc_match") or "").strip().lower() == "true":
            keys.add((symbol, day))
    return keys
