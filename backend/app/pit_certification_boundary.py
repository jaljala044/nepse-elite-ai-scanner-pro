"""Independent registry pins supplement, never replace, signed release approval."""
from .pit_active_trust import _active_registry
from .pit_evidence_candidates import canonical, digest, aware
from datetime import datetime, timezone

def certification_trust_snapshot():
    try:
        raw, registry_sha, version, snapshot = _active_registry()
        policy, anchor_sha, policy_sha = snapshot
        from .pit_evidence_candidates import load_bound
        registry=load_bound(raw,registry_sha)
        return {"status":"REVIEW_ONLY","active_registry_sha256":registry_sha,
                "active_registry_version":version,"active_policy_sha256":policy_sha,
                "active_policy_anchor_sha256":anchor_sha,
                "admission_allowed":False,"admitted_records":0,
                "_registry":registry,"_policy":policy}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        return {"status":"RESTRICTED","reason":str(exc) if not isinstance(exc,OSError)
                else "trust_registry_unavailable","admission_allowed":False,"admitted_records":0}

def enforce_certification(verdict, *, envelope=None, approval=None):
    """Require independent active-registry authorization of exact signed bundle.
    Record authorizations are checked separately at the bar boundary."""
    trust=certification_trust_snapshot()
    registry=trust.pop("_registry",{})
    policy=trust.pop("_policy",{})
    def denied(reason):
        return {**verdict,"status":"BLOCKED","admission_allowed":False,
                "production_promotion_allowed":False,"admitted_records":0,
                "pit_trust":trust,"reasons":[*verdict.get("reasons",[]),reason]}
    if trust["status"]=="RESTRICTED":
        return denied(trust["reason"])
    if not envelope or not approval or verdict.get("admission_allowed") is not True:
        return denied("independent_pit_admission_contract_required")
    try:
        binding={k:envelope[k] for k in ("bundle_id","release_id","generation_id","dataset_sha256")}
        binding["ledger_sha256"]=envelope["record_eligibility"]["certification_ledger_sha256"]
        binding["approval_sha256"]=digest(canonical(approval))
        entries=registry.get("certified_bundles",[])
        matches=[e for e in entries if e.get("binding")==binding]
        if len(matches)!=1:
            return denied("pit_bundle_authorization_missing_or_ambiguous")
        entry=matches[0]
        reviewer=entry["reviewer"]
        if not isinstance(reviewer,str) or not reviewer.strip() or reviewer.casefold()==str(approval.get("reviewer","")).casefold():
            return denied("pit_independent_reviewer_required")
        if reviewer.casefold() in {x.casefold() for x in policy["revoked_reviewers"]} or digest(canonical(entry)) in policy["revoked_review_digests"]:
            return denied("pit_admission_revoked")
        now=datetime.now(timezone.utc)
        if not aware(entry["valid_from"])<=now<aware(entry["valid_until"]):
            return denied("pit_admission_expired")
        records=entry["records"]
        if not isinstance(records,dict) or not records:
            return denied("pit_record_authorizations_missing")
        return {**verdict,"pit_trust":trust,"pit_record_authorizations":records,
                "admitted_records":0}
    except (KeyError,ValueError,TypeError,AttributeError,OverflowError):
        return denied("pit_admission_contract_invalid")
