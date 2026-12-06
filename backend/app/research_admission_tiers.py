"""Research-only classification; never authorizes canonical admission or trading."""
from dataclasses import dataclass
from enum import Enum


class Tier(str, Enum):
    A = "VERIFIED_EVIDENCE"
    B = "CORROBORATED_RESEARCH"
    C = "EXPLORATORY_ONLY"
    D = "QUARANTINED"


@dataclass(frozen=True)
class Evidence:
    provenance: bool = False
    research_rights: bool = False
    valid_ohlcv: bool = False
    conflict_free: bool = False
    unique_key: bool = False
    available_at_cutoff: bool = False
    project_open: bool = False
    explicit_closure: bool = False
    verified_open: bool = False
    current_identity: bool = False
    effective_lifecycle: bool = False
    independent_corroboration: bool = False
    official_fields: bool = False
    independent_review: bool = False


@dataclass(frozen=True)
class Assessment:
    tier: Tier
    reasons: tuple[str, ...]
    canonical_admission: bool = False
    training_admission: bool = False
    production_signals: bool = False


def classify(e: Evidence) -> Assessment:
    # Unknown hard-gate facts default to false. Never repair source rows.
    hard = ("provenance", "research_rights", "valid_ohlcv", "conflict_free",
            "unique_key", "available_at_cutoff")
    failures = tuple(k for k in hard if getattr(e, k) is not True)
    if e.explicit_closure is not False:
        failures += ("explicit_closure",)
    if failures:
        return Assessment(Tier.D, failures)
    research = ("project_open", "current_identity", "independent_corroboration")
    missing = tuple(k for k in research if getattr(e, k) is not True)
    if missing:
        return Assessment(Tier.C, missing)
    verified = ("verified_open", "effective_lifecycle", "official_fields",
                "independent_review")
    missing = tuple(k for k in verified if getattr(e, k) is not True)
    if missing:
        return Assessment(Tier.B, missing)
    return Assessment(Tier.A, ())
