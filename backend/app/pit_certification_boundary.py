"""P0 certified consumer bridge. Review-only producer evidence never admits.
No caller-supplied policy anchor. No positive cache. Existing release approval
and CA gates remain mandatory. Until an independently qualified admission
contract exists, even authenticated PIT evidence is restricted.
"""
from .pit_active_trust import _active_registry

def certification_trust_snapshot():
    try:
        _, registry_sha, version, snapshot = _active_registry()
        _, anchor_sha, policy_sha = snapshot
        return {"status":"REVIEW_ONLY","active_registry_sha256":registry_sha,
                "active_registry_version":version,"active_policy_sha256":policy_sha,
                "active_policy_anchor_sha256":anchor_sha,
                "admission_allowed":False,"admitted_records":0}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        return {"status":"RESTRICTED","reason":str(exc) if not isinstance(exc,OSError)
                else "trust_registry_unavailable","admission_allowed":False,"admitted_records":0}

def enforce_certification(verdict):
    """Never convert the producer's AUTHENTICATED_REVIEW_ONLY into admission."""
    trust = certification_trust_snapshot()
    return {**verdict, "status":"BLOCKED","admission_allowed":False,
            "production_promotion_allowed":False,"admitted_records":0,
            "pit_trust":trust,"reasons":[*verdict.get("reasons",[]),
                trust.get("reason","independent_pit_admission_contract_required")]}
