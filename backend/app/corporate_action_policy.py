"""Corporate-action evidence qualification with fail-closed chart markers.

Only issuer-primary or depository evidence can produce confirmed chart
markers. Secondary publisher claims remain visible as unqualified candidates;
they are never promoted merely because a feed labels them ``confirmed``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal


ACTION_TYPES = {"bonus", "right", "split", "cash_dividend", "merger", "symbol_change", "other"}
APPROVED_POLICIES = {"raw_unadjusted_v1"}
ALLOWED_SOURCE_TIERS = {
    # Retain the legacy NEPSE tier for parsing old evidence only. New
    # marker/adjustment qualification follows the owner's no-NEPSE-
    # collection policy and uses issuer/depository primary evidence.
    "primary_nepse_notice", "issuer_primary_notice", "cdsc_notice",
    "secondary_notice", "secondary_archive", "third_party", "unknown",
}
PRIMARY_MARKER_SOURCE_TIERS = {"issuer_primary_notice", "cdsc_notice"}
PRIMARY_ADJUSTMENT_SOURCE_TIERS = {"issuer_primary_notice", "cdsc_notice"}


def _time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("corporate-action timestamps must be timezone-aware")
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class CorporateActionEvidence:
    action_id: str
    security_id: str
    action_type: str
    ex_date: date
    announced_at: str
    available_at: str
    source_id: str
    source_tier: str
    evidence_id: str
    factor: str | None = None
    status: str = "confirmed"

    def __post_init__(self):
        identifiers = (self.action_id, self.security_id, self.source_id,
                       self.source_tier, self.evidence_id)
        if any(not isinstance(value, str) or not value.strip() for value in identifiers):
            raise ValueError("corporate action identifiers, source tier and evidence are required")
        if self.action_type not in ACTION_TYPES:
            raise ValueError("unsupported corporate action type")
        if self.source_tier not in ALLOWED_SOURCE_TIERS:
            raise ValueError("unsupported corporate action source tier")
        if self.status not in {"confirmed", "provisional", "cancelled", "disputed"}:
            raise ValueError("unsupported corporate action status")
        if not isinstance(self.ex_date, date):
            raise ValueError("ex_date must be a date")
        if not isinstance(self.announced_at, str) or not isinstance(self.available_at, str):
            raise ValueError("corporate-action timestamps must be ISO-8601 strings")
        announced, available = _time(self.announced_at), _time(self.available_at)
        if available < announced:
            raise ValueError("available_at cannot precede announced_at")
        if self.factor is not None:
            try:
                value = Decimal(self.factor)
            except (TypeError, ValueError, ArithmeticError) as exc:
                raise ValueError("factor must be a finite positive decimal") from exc
            if not value.is_finite() or value <= 0:
                raise ValueError("factor must be a finite positive decimal")


def corporate_action_as_known(actions: list[CorporateActionEvidence], *,
                              security_id: str, decision_time: str) -> dict:
    cutoff = _time(decision_time)
    visible = [a for a in actions if a.security_id == security_id
               and _time(a.available_at) <= cutoff]
    selected = [a for a in visible
                if a.status == "confirmed" and a.source_tier in PRIMARY_MARKER_SOURCE_TIERS]
    selected.sort(key=lambda a: (a.ex_date, a.action_id))
    excluded = sorted(
        ({"action_id": a.action_id, "status": a.status, "evidence_id": a.evidence_id}
         for a in visible if a.status != "confirmed"),
        key=lambda row: row["action_id"],
    )
    unqualified = sorted(
        ({"action_id": a.action_id, "status": a.status, "evidence_id": a.evidence_id,
          "source_tier": a.source_tier, "reason": "issuer_or_depository_primary_source_required"}
         for a in visible if a.status == "confirmed"
         and a.source_tier not in PRIMARY_MARKER_SOURCE_TIERS),
        key=lambda row: row["action_id"],
    )
    return {
        "security_id": security_id,
        "decision_time": cutoff.isoformat().replace("+00:00", "Z"),
        "actions": selected,
        "visible_action_count": len(visible),
        "excluded_visible_actions": excluded,
        "unqualified_visible_actions": unqualified,
        "evidence_ids": sorted({a.evidence_id for a in visible}),
        "all_visible_actions_confirmed": all(a.status == "confirmed" for a in visible),
        "all_visible_actions_marker_qualified": len(selected) == len(visible),
    }


def evaluate_adjustment_eligibility(action: CorporateActionEvidence, *,
                                    policy_version: str,
                                    decision_time: str,
                                    independently_reviewed: bool = False) -> dict:
    """No adjusted series is emitted; this only records a fail-closed eligibility decision."""
    visible = _time(action.available_at) <= _time(decision_time)
    primary_source = action.source_tier in PRIMARY_ADJUSTMENT_SOURCE_TIERS
    factor_present = action.factor is not None
    eligible = (policy_version in APPROVED_POLICIES and visible
                and action.status == "confirmed" and primary_source
                and factor_present and independently_reviewed)
    if eligible:
        reason = "eligible_for_separate_review"
    elif policy_version not in APPROVED_POLICIES:
        reason = "unapproved_policy"
    elif not visible:
        reason = "not_yet_available_at_decision_time"
    elif action.status != "confirmed":
        reason = "action_not_confirmed"
    elif not primary_source:
        reason = "primary_source_required"
    elif not factor_present:
        reason = "verified_adjustment_factor_required"
    else:
        reason = "independent_review_required"
    return {
        "action_id": action.action_id,
        "eligible_for_adjustment_review": eligible,
        "adjustment_applied": False,
        "raw_price_series_mutated": False,
        "source_tier": action.source_tier,
        "factor_present": factor_present,
        "reason": reason,
        "policy_version": policy_version,
    }
