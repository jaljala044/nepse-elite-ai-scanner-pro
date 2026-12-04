"""T14 — historical correction impact (research-only).

Consumes correction-request ledgers (Agent-10 v5 schema: per-field
original_value -> proposed_value with source hashes,
disposition/scope/binding fields and admission_status) and produces
BEFORE/AFTER research comparisons.

Hard rules:
- Corrections are PROPOSALS. admission_status is never upgraded
  here; every derived artifact is labelled research_only and
  admitted_records stays 0.
- `load_correction_ledger` splits accepted proposals into
  `replay_eligible` (all restriction dimensions verified) and
  `inventory_only` (valid proposals that fail a replay restriction —
  visible in inventory, never applied to bars).
- Rejected rows: malformed identity/date, non-PROPOSED status,
  non-numeric or incompatible values, missing provenance hashes.
- `replay_with_corrections` returns NEW bar dicts — inputs are never
  mutated. A correction is applied only when the bar's existing value
  matches the ledger's original_value, and the resulting OHLC
  geometry / nonnegative volume validates; otherwise the bar's
  corrections are reverted and reported.
- Missing ledger or unreadable input fails closed.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from decimal import Decimal

LEDGER_STATUSES = {"PROPOSED_REPAIR_PENDING_RELEASE_GATE",
                   "PROPOSED", "STAGED"}
PRICE_FIELDS = {"open", "high", "low", "close"}
REPLAY_FIELDS = PRICE_FIELDS | {"volume"}

# Agent-10 disposition / scope / binding allowlists. Anything outside
# these (or missing where provenance is mandatory) blocks replay.
_CHRONOLOGY_OK = {"session_verified"}
_LIFECYCLE_OK = {"in_scope_2015plus"}
_CALENDAR_OK = {"VERIFIED_OPEN"}
_CA_RESTRICTIONS_OK = {"none", "none_known"}
_PRICE_BASIS_OK = {"raw", "unadjusted"}
_VALUE_BINDING_OK = {"PRIMARY_VALUE_MATCH"}
_REPLACEMENT_VERIFIED_OK = {"VERIFIED_BYTES"}
EXCLUDED_GEOMETRY_BLOCKER = \
    "agent10_excluded_invalid_geometry_experiment"
EXCLUDED_KEYS_UNVERIFIED = "excluded_keys_unverified"
# Canonical Agent-10 excluded-21 artifact digest
# (agent10_l5_excluded_21_keys_2026-12-03.json @3fad0e9c,
# sha256 published in AGENT10_FREEZE_HANDOFF_2026-12-03.md)
AGENT10_EXCLUDED21_SHA256 = (
    "84375d9ecb4c41539d431e37d02fa804564b6a17fd91610d6d643"
    "fe919a2430a")
# Canonical staged-replay population size (Agent-10 owner package
# 1,397 keys @3fad0e9c). Staged mode fails closed on any other
# count — the population is pinned, not caller-declared.
AGENT10_STAGED_POPULATION_COUNT = 1397
# Canonical digest of the exact staged membership: sha256 over the
# sorted JSON list of [symbol, trade_date, field, original_value,
# proposed_value] for all 1,397 replay-eligible records derived from
# agent10_correction_request_ledger_v5_2026-12-03.csv @3fad0e9c +
# the canonical excluded-21 artifact. Binds membership AND the
# proposed correction values — a substituted ledger with the same
# count but different cells/values cannot pass (final handoff item 1).
AGENT10_STAGED_MEMBERSHIP_SHA256 = (
    "61010c5c38345de20fe23e0233233441d8ac47e849c15919277d8c6048e7"
    "bb07")
EXCLUDED_DISPOSITIONS = {"REJECT_INVALID_GEOMETRY"}


def _s(d):
    if d is None:
        return None
    return format(d.normalize(), "f")


def _d(v):
    try:
        x = Decimal(str(v))
    except Exception:
        return None
    return x if x.is_finite() else None


def _valid_date(s):
    """Accept only YYYY-MM-DD ISO calendar dates; never normalize input."""
    value = str(s)
    if (len(value) != 10 or value[4:5] != "-" or value[7:8] != "-"
            or not (value[:4] + value[5:7] + value[8:]).isdigit()):
        return False
    try:
        date.fromisoformat(value)
        return True
    except (ValueError, TypeError):
        return False


def _restriction_blockers(r, field):
    """Return list of replay blockers for an otherwise-valid proposal.
    Empty list => replay_eligible."""
    b = []
    if field not in REPLAY_FIELDS:
        b.append(f"field_not_replayable:{field}")
    if str(r.get("chronology_status", "")) not in _CHRONOLOGY_OK:
        b.append(f"chronology:{r.get('chronology_status')}")
    if str(r.get("lifecycle_eligibility", "")) not in _LIFECYCLE_OK:
        b.append(f"lifecycle:{r.get('lifecycle_eligibility')}")
    if str(r.get("calendar_status", "")) not in _CALENDAR_OK:
        b.append(f"calendar:{r.get('calendar_status')}")
    if str(r.get("corporate_action_restrictions", "")) \
            not in _CA_RESTRICTIONS_OK:
        b.append(
            f"ca_restriction:{r.get('corporate_action_restrictions')}")
    if str(r.get("price_basis", "")) not in _PRICE_BASIS_OK:
        b.append(f"price_basis:{r.get('price_basis')}")
    if str(r.get("value_binding", "")) not in _VALUE_BINDING_OK:
        b.append(f"value_binding:{r.get('value_binding')}")
    if str(r.get("replacement_verified", "")) \
            not in _REPLACEMENT_VERIFIED_OK:
        b.append(f"replacement_verified:{r.get('replacement_verified')}")
    return b


def load_excluded_geometry_keys(path, expected_sha256=None):
    """Load Agent-10's excluded invalid-geometry key artifact
    (agent10_l5_excluded_21_keys_*.json). Returns a set of
    (symbol, trade_date, field) cells that must NEVER be replayed —
    the original candles violate OHLC geometry, so the proposals are
    invalid-geometry experiments, not staged corrections.

    When ``expected_sha256`` is supplied the artifact bytes must
    match exactly — a substituted or mutated exclusion artifact is
    rejected. Fail-closed: unreadable/malformed/mismatched ->
    empty set plus error."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as exc:
        return set(), f"excluded_keys_unreadable:{exc}"
    if expected_sha256 is not None:
        import hashlib
        actual = hashlib.sha256(raw).hexdigest()
        if actual != str(expected_sha256).lower():
            return set(), ("excluded_keys_sha256_mismatch:"
                           f"expected={expected_sha256}:"
                           f"actual={actual}")
    try:
        doc = json.loads(raw)
    except (OSError, ValueError) as exc:
        return set(), f"excluded_keys_unreadable:{exc}"
    keys = doc.get("keys") if isinstance(doc, dict) else None
    if not isinstance(keys, list):
        return set(), "excluded_keys_malformed"
    # strict schema: declared count must equal actual, every entry a
    # dict with valid identity/date/field/disposition, keys unique
    declared_count = doc.get("count")
    if isinstance(declared_count, int) \
            and declared_count != len(keys):
        return set(), ("excluded_keys_count_mismatch:"
                       f"declared={declared_count}:"
                       f"actual={len(keys)}")
    out = set()
    for k in keys:
        if not isinstance(k, dict):
            return set(), "excluded_keys_malformed"
        sym = str(k.get("symbol", "")).strip().upper()
        day = str(k.get("trade_date", "")).strip()
        field = str(k.get("affected_field", "")).strip().lower()
        disp = str(k.get("disposition", "")).strip()
        if not sym or not _valid_date(day) or not field \
                or (disp and disp not in EXCLUDED_DISPOSITIONS):
            return set(), "excluded_keys_malformed"
        cell = (sym, day, field)
        if cell in out:
            return set(), "excluded_keys_duplicate"
        out.add(cell)
    return out, None


def load_correction_ledger(path, excluded_keys_path=None):
    """Load a correction-request ledger (CSV or JSON). Returns
    {records, rejected, summary}. Fail-closed on unreadable input.

    Each accepted record carries `replay_eligible` plus `blockers`.
    `records` are inventory-visible proposals; only replay_eligible
    ones may be applied by replay_with_corrections.

    `excluded_keys_path` optionally points at Agent-10's
    excluded-invalid-geometry key artifact; matching cells are
    demoted to inventory_only with blocker
    `agent10_excluded_invalid_geometry_experiment` and counted
    separately — the 1,397 staged corrections and the 21
    invalid-geometry experiments stay distinct populations.
    """
    excluded, excl_err = (set(), None)
    if excluded_keys_path:
        # QA-A3-05: the exclusion artifact is ALWAYS verified against
        # the canonical Agent-10 digest — no caller-controlled digest.
        excluded, excl_err = load_excluded_geometry_keys(
            excluded_keys_path,
            expected_sha256=AGENT10_EXCLUDED21_SHA256)
    p = str(path)
    rows = []
    try:
        if p.endswith(".json"):
            with open(p) as f:
                doc = json.load(f)
            if isinstance(doc, list):
                rows = doc
            elif isinstance(doc, dict):
                rows = doc.get("requests", doc)
                if isinstance(rows, dict):
                    rows = rows.get("records", [])
            else:
                rows = []
            if not isinstance(rows, list):
                rows = []
        else:
            with open(p, newline="") as f:
                rows = list(csv.DictReader(f))
    except (OSError, ValueError) as exc:
        return {"records": [], "rejected": [{"reason":
                                             f"ledger_unreadable:{exc}"}],
                "summary": {"total": 0}}
    records, rejected = [], []
    for i, r in enumerate(rows or []):
        if not isinstance(r, dict):
            rejected.append({"row": i, "reason": "row_malformed"})
            continue
        sym = str(r.get("symbol", "")).strip().upper()
        day = str(r.get("trade_date", "")).strip()
        field = str(r.get("affected_field", "")).strip().lower()
        status = str(r.get("admission_status", ""))
        if not sym or not _valid_date(day) or not field:
            rejected.append({"row": i, "reason": "identity_or_field"})
            continue
        if status not in LEDGER_STATUSES:
            rejected.append({"row": i, "symbol": sym,
                             "reason": f"admission_status:{status}"})
            continue
        ov, pv = _d(r.get("original_value")), _d(r.get("proposed_value"))
        if ov is None or pv is None:
            rejected.append({"row": i, "symbol": sym,
                             "reason": "value_not_numeric"})
            continue
        # incompatible proposed values: prices must be positive,
        # volume nonnegative
        if (field in PRICE_FIELDS and pv <= 0) or \
                (field == "volume" and pv < 0):
            rejected.append({"row": i, "symbol": sym,
                             "reason": "incompatible_proposed_value"})
            continue
        # missing provenance: both source hashes are mandatory
        if not str(r.get("original_source_hash") or "").strip() \
                or not str(r.get("replacement_source_hash")
                           or "").strip():
            rejected.append({"row": i, "symbol": sym,
                             "reason": "missing_provenance"})
            continue
        blockers = _restriction_blockers(r, field)
        if excl_err:
            # fail closed: unverifiable exclusion evidence means the
            # invalid-geometry population cannot be separated — no
            # record is replay-eligible under this load.
            blockers.append(EXCLUDED_KEYS_UNVERIFIED)
        if (sym, day, field) in excluded:
            blockers.append(EXCLUDED_GEOMETRY_BLOCKER)
        records.append({
            "symbol": sym, "trade_date": day, "field": field,
            "original_value": str(ov), "proposed_value": str(pv),
            "price_basis": r.get("price_basis"),
            "admission_status": status,
            "replay_eligible": not blockers,
            "blockers": blockers,
            "correction_rationale": r.get("correction_rationale"),
            "original_source_hash": r.get("original_source_hash"),
            "replacement_source_hash":
                r.get("replacement_source_hash"),
            "value_binding": r.get("value_binding"),
            "population": r.get("population"),
            "chronology_status": r.get("chronology_status"),
            "lifecycle_eligibility":
                r.get("lifecycle_eligibility"),
            "calendar_status": r.get("calendar_status"),
            "corporate_action_restrictions":
                r.get("corporate_action_restrictions"),
            "replacement_verified": r.get("replacement_verified"),
            "confidence": r.get("confidence"),
            "conflict_group": r.get("conflict_group"),
        })
    eligible = [r for r in records if r["replay_eligible"]]
    excl_count = sum(
        1 for r in records
        if "agent10_excluded_invalid_geometry_experiment"
        in r["blockers"])
    return {"records": records, "rejected": rejected,
            "replay_eligible": eligible,
            "excluded_invalid_geometry": excl_count,
            "excluded_keys_error": excl_err,
            "summary": {
                "total_rows": len(rows or []),
                "accepted_proposals": len(records),
                "replay_eligible": len(eligible),
                "inventory_only": len(records) - len(eligible),
                "excluded_invalid_geometry": excl_count,
                "rejected_rows": len(rejected),
                "fields": sorted({r["field"] for r in records}),
                "symbols": len({r["symbol"] for r in records}),
                "admitted_records": 0,
                "note": ("all rows are PROPOSED corrections pending "
                         "release gate; nothing here is admitted")}}


def impact_summary(records):
    """Before/after deltas per (symbol, date, field) — research only.
    Deltas are computed for replay-eligible proposals only;
    inventory-only proposals are counted but never diffed."""
    by_key, by_symbol, by_field = {}, {}, {}
    inventory_cells = set()
    for r in records or []:
        k = (r["symbol"], r["trade_date"], r["field"])
        if r.get("replay_eligible") is not True:
            inventory_cells.add(k)
            continue
        by_key.setdefault(k, {"original": r["original_value"],
                              "proposed": r["proposed_value"],
                              "count": 0})
        by_key[k]["count"] += 1
        by_symbol[r["symbol"]] = by_symbol.get(r["symbol"], 0) + 1
        by_field[r["field"]] = by_field.get(r["field"], 0) + 1
    deltas = []
    for (sym, day, field), v in sorted(by_key.items()):
        o, p = _d(v["original"]), _d(v["proposed"])
        deltas.append({
            "symbol": sym, "trade_date": day, "field": field,
            "original_value": v["original"],
            "proposed_value": v["proposed"],
            "abs_delta": _s(abs(p - o)) if o is not None
            and p is not None else None,
            "pct_delta": _s((p - o) / o * 100)
            if o not in (None, Decimal(0)) and p is not None
            else None,
            "conflicting_proposals": v["count"] > 1})
    return {"label": "correction_impact_research_only",
            "distinct_cells": len(by_key),
            "inventory_only_cells": len(inventory_cells),
            "by_symbol": by_symbol, "by_field": by_field,
            "deltas": deltas,
            "admitted_records": 0}


def _bar_geometry_ok(b):
    """Validate OHLC geometry and nonnegative volume on a bar dict.
    Missing fields are not penalized; present-but-non-numeric or
    inconsistent values fail."""
    vals = {}
    for f in PRICE_FIELDS | {"volume"}:
        if f in b and b[f] is not None:
            d = _d(b[f])
            if d is None:
                return False, f"non_numeric:{f}"
            vals[f] = d
    if "volume" in vals and vals["volume"] < 0:
        return False, "negative_volume"
    px = [vals[f] for f in PRICE_FIELDS if f in vals]
    if px and any(v <= 0 for v in px):
        return False, "nonpositive_price"
    if {"open", "high", "low", "close"} <= set(vals):
        o, h, l, c = (vals[f] for f in
                      ("open", "high", "low", "close"))
        if not (l <= o <= h and l <= c <= h):
            return False, "ohlc_geometry"
    return True, None


def _record_replay_ok(r):
    """Revalidate a record at the replay boundary — the caller flag
    is NEVER trusted alone (QA-A3-01). Re-checks status enum,
    field, numeric compatible values, provenance hashes, every
    restriction dimension via _restriction_blockers, the exclusion
    marker embedded by the loader, and replay_eligible itself."""
    if not isinstance(r, dict):
        return False
    if r.get("replay_eligible") is not True:
        return False
    _bl = r.get("blockers") or []
    if EXCLUDED_GEOMETRY_BLOCKER in _bl \
            or EXCLUDED_KEYS_UNVERIFIED in _bl:
        return False
    field = str(r.get("field", "")).strip().lower()
    if field not in REPLAY_FIELDS:
        return False
    sym = str(r.get("symbol", "")).strip().upper()
    day = str(r.get("trade_date", "")).strip()
    if not sym or not _valid_date(day):
        return False
    if str(r.get("admission_status", "")) not in LEDGER_STATUSES:
        return False
    if _restriction_blockers(r, field):
        return False
    if not str(r.get("original_source_hash") or "").strip() \
            or not str(r.get("replacement_source_hash")
                       or "").strip():
        return False
    ov, pv = _d(r.get("original_value")), _d(r.get("proposed_value"))
    if ov is None or pv is None:
        return False
    if (field in PRICE_FIELDS and pv <= 0) or \
            (field == "volume" and pv < 0):
        return False
    if r.get("staged_member") is True:
        # replay-time tamper evidence: the record's membership row
        # hash must match its current field values exactly
        row = [sym, day, field, str(ov), str(pv)]
        expect = hashlib.sha256(
            json.dumps(row, separators=(",", ":")).encode()
        ).hexdigest()
        if r.get("membership_row_sha256") != expect:
            return False
    return True


def load_staged_corrections(ledger_path, excluded_keys_path):
    """Staged-only replay population (Agent-10's 1,397 owner-package
    scope). REQUIRES the canonical Agent-10 exclusion artifact —
    bytes are verified against the hard-coded
    AGENT10_EXCLUDED21_SHA256 digest; callers CANNOT supply or
    substitute a digest (QA-A3-05). Missing, unreadable, malformed,
    count-mismatched, duplicate-keyed, sha-mismatched or
    wrong-population excluded-key evidence blocks the mode entirely,
    and the resulting staged key set must equal exactly
    AGENT10_STAGED_POPULATION_COUNT (1,397) members — the 21
    invalid-geometry experiments can never leak into staged replay."""
    if not excluded_keys_path:
        return {"status": "BLOCKED",
                "reason": "excluded_keys_artifact_required",
                "records": [], "key_set": set(),
                "admitted_records": 0}
    _, excl_err = load_excluded_geometry_keys(
        excluded_keys_path,
        expected_sha256=AGENT10_EXCLUDED21_SHA256)
    if excl_err:
        return {"status": "BLOCKED", "reason": excl_err,
                "records": [], "key_set": set(),
                "admitted_records": 0}
    out = load_correction_ledger(
        ledger_path, excluded_keys_path=excluded_keys_path)
    staged = [r for r in out["replay_eligible"]]
    key_set = {(r["symbol"], r["trade_date"], r["field"])
               for r in staged}
    if len(key_set) != AGENT10_STAGED_POPULATION_COUNT:
        return {"status": "BLOCKED",
                "reason": ("staged_population_count_mismatch:"
                           f"expected={AGENT10_STAGED_POPULATION_COUNT}:"
                           f"actual={len(key_set)}"),
                "records": [], "key_set": set(),
                "admitted_records": 0,
                "summary": out["summary"]}
    # trusted-digest binding: exact staged membership AND correction
    # values must hash to the canonical Agent-10 digest
    membership_rows = sorted(
        [r["symbol"], r["trade_date"], r["field"],
         r["original_value"], r["proposed_value"]]
        for r in staged)
    membership_sha = hashlib.sha256(
        json.dumps(membership_rows, separators=(",", ":"))
        .encode()).hexdigest()
    if membership_sha != AGENT10_STAGED_MEMBERSHIP_SHA256:
        return {"status": "BLOCKED",
                "reason": "staged_membership_digest_mismatch",
                "records": [], "key_set": set(),
                "admitted_records": 0,
                "summary": out["summary"]}
    for r in staged:
        r["staged_member"] = True
        # per-record tamper evidence: sha256 over the canonical
        # membership row — replay re-verifies so post-load mutation
        # of symbol/date/field/values fails closed
        row = [r["symbol"], r["trade_date"], r["field"],
               r["original_value"], r["proposed_value"]]
        r["membership_row_sha256"] = hashlib.sha256(
            json.dumps(row, separators=(",", ":")).encode()
        ).hexdigest()
    return {"status": "OK",
            "records": staged,
            "key_set": key_set,
            "excluded_invalid_geometry":
                out.get("excluded_invalid_geometry", 0),
            "summary": out["summary"],
            "admitted_records": 0,
            "label": "staged_corrections_research_only"}


def replay_with_corrections(bars, records,
                            staged_key_set=None):
    """Return corrected COPIES of bars for research replay.

    ``staged_key_set``, when provided, restricts replay to the
    hash-bound staged population returned by
    ``load_staged_corrections`` — records outside it are skipped.
    Records marked ``staged_member`` by the staged loader can NEVER
    replay without ``staged_key_set`` membership: omitting the
    restriction fails closed (item: staged replay cannot omit its
    verified membership restriction).

    bars: list of dicts with symbol/date/field keys. Only exact
    (symbol, trade_date, field) matches are replaced, and only when:
      - the record is replay_eligible (records lacking the flag are
        treated as ineligible — fail closed),
      - the bar's existing value equals the ledger original_value,
      - the resulting bar passes OHLC-geometry / volume validation.
    Originals are never mutated. Conflicting proposals for the same
    cell are NOT applied and reported.
    """
    # Replay-time tamper evidence: when a staged key set is bound,
    # the COMPLETE canonical staged membership must be present and
    # hash to the trusted digest. A subset, superset, mutated row or
    # forged staged_member record changes the digest -> every staged
    # record is skipped (fail closed). Unmarked records are never
    # admitted under a staged key set.
    staged_ok = False
    if staged_key_set is not None:
        staged_rows = []
        for r in records or []:
            if isinstance(r, dict) and r.get("staged_member") is True:
                row = [r.get("symbol"), r.get("trade_date"),
                       r.get("field"), r.get("original_value"),
                       r.get("proposed_value")]
                if all(v is not None for v in row):
                    staged_rows.append(row)
        if len(staged_rows) == AGENT10_STAGED_POPULATION_COUNT:
            sha = hashlib.sha256(json.dumps(
                sorted(staged_rows), separators=(",", ":"))
                .encode()).hexdigest()
            staged_ok = (sha == AGENT10_STAGED_MEMBERSHIP_SHA256)

    idx, conflicts = {}, set()
    for r in records or []:
        if not _record_replay_ok(r):
            continue
        k = (r["symbol"], r["trade_date"], r["field"])
        if r.get("staged_member") is True:
            # staged records can NEVER replay without their verified
            # membership restriction — omitting staged_key_set or
            # tampering with membership fails closed
            if not staged_ok or k not in staged_key_set:
                continue
        elif staged_key_set is not None:
            # staged mode accepts ONLY loader-marked staged members —
            # an unmarked forged record inside the key set cannot
            # inject a substitute correction
            continue
        ent = idx.setdefault(k, {"proposed": r["proposed_value"],
                                 "originals": set()})
        if ent["proposed"] != r["proposed_value"]:
            conflicts.add(k)
        ent["originals"].add(_d(r["original_value"]))
    out, applied = [], 0
    value_mismatches, bad_geometry = [], []
    for b in bars or []:
        b = dict(b)
        sym = str(b.get("symbol", "")).upper()
        # Do not truncate: malformed dates must never alias a valid ledger key.
        day = str(b.get("date", b.get("trade_date", "")))
        touched, saved = [], {}
        for field in sorted(REPLAY_FIELDS):
            k = (sym, day, field)
            if k in conflicts or k not in idx or field not in b:
                continue
            rec = idx[k]
            cur = _d(b[field])
            if cur is None or cur not in rec["originals"]:
                value_mismatches.append(
                    f"{sym}|{day}|{field}")
                continue
            saved[field] = b[field]
            b[field] = rec["proposed"]
            touched.append(field)
        if touched:
            ok, why = _bar_geometry_ok(b)
            if ok:
                b["correction_applied"] = True
                b["correction_fields"] = sorted(touched)
                applied += 1
            else:
                for field, val in saved.items():
                    b[field] = val
                bad_geometry.append(f"{sym}|{day}:{why}")
        out.append(b)
    return {"bars": out, "bars_corrected": applied,
            "conflicting_cells_skipped": sorted(
                f"{s}|{d}|{f}" for s, d, f in conflicts),
            "value_mismatches": sorted(set(value_mismatches)),
            "bars_rejected_invalid_geometry": sorted(
                set(bad_geometry)),
            "label": "research_replay_corrections_unadmitted",
            "admitted_records": 0}
