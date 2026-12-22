"""Independent registry pins supplement, never replace, signed release approval."""
from .pit_active_trust import _active_registry
from .pit_evidence_candidates import canonical, digest, aware, SHA, NEPAL, day
from .pit_trusted_manifest import identity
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
        ledger_pin=envelope["record_eligibility"].get("certification_ledger_sha256")
        if not isinstance(ledger_pin,str) or not SHA.fullmatch(ledger_pin):
            return denied("certification_ledger_sha256_missing_or_invalid")
        binding["ledger_sha256"]=ledger_pin
        binding["approval_sha256"]=digest(canonical(approval))
        entries=registry.get("certified_bundles",[])
        matches=[e for e in entries if e.get("binding")==binding]
        if len(matches)!=1:
            return denied("pit_bundle_authorization_missing_or_ambiguous")
        entry=matches[0]
        reviewer=identity(entry["reviewer"])
        if reviewer.casefold()==identity(approval["reviewer"]).casefold():
            return denied("pit_independent_reviewer_required")
        authorities=registry["admission_reviewers"]
        if not isinstance(authorities,list) or reviewer not in authorities or entry["scope"]!="CERTIFIED_HISTORICAL_RESEARCH":
            return denied("pit_reviewer_unauthorized")
        if reviewer.casefold() in {x.casefold() for x in policy["revoked_reviewers"]} or digest(canonical(entry)) in policy["revoked_review_digests"]:
            return denied("pit_admission_revoked")
        now=datetime.now(timezone.utc)
        if not aware(entry["valid_from"])<=now<aware(entry["valid_until"]):
            return denied("pit_admission_expired")
        records=entry["records"]
        if not isinstance(records,dict) or not records:
            return denied("pit_record_authorizations_missing")
        for key, record in records.items():
            validate_record_authorization(key, record)
            if any(pin in policy["revoked_review_digests"] for pin in (digest(canonical(record)),record["source_sha256"])):
                return denied("pit_record_evidence_revoked")
        trust["status"]="AUTHORIZED_RESEARCH_ONLY"
        trust["entry_sha256"]=digest(canonical(entry))
        trust["valid_until"]=entry["valid_until"]
        return {**verdict,"pit_trust":trust,"pit_record_authorizations":records,
                "admitted_records":0}
    except (KeyError,ValueError,TypeError,AttributeError,OverflowError):
        return denied("pit_admission_contract_invalid")

def record_key(symbol, security_id, trade_date):
    return canonical([symbol, security_id, trade_date]).decode("utf-8")

def validate_record_authorization(key, record):
    if not isinstance(record,dict):
        raise ValueError("pit_record_schema")
    sym,sid,trade=(identity(record[k]) for k in ("symbol","security_id","trade_date"))
    if key != record_key(sym,sid,trade):
        raise ValueError("pit_record_key")
    for field in ("ledger_record_sha256","ohlcv_record_sha256","source_sha256"):
        if not isinstance(record[field],str) or not SHA.fullmatch(record[field]):
            raise ValueError("pit_record_digest")
    source=record["source_evidence"]
    if not isinstance(source,dict) or digest(canonical(source))!=record["source_sha256"]:
        raise ValueError("pit_source_digest")
    if source["ohlcv_record_sha256"]!=record["ohlcv_record_sha256"]:
        raise ValueError("pit_source_record_binding")
    identity(source["source_identity"])
    close,pub,rev,avail,ret=(aware(source[k]) for k in
        ("session_close_at","published_at","revision_published_at","available_at","retrieved_at"))
    if close.astimezone(NEPAL).date()!=day(trade) or not close<=pub<=rev<=avail<=ret<=datetime.now(timezone.utc):
        raise ValueError("pit_source_chronology")

def verify_bar_authorization(record, bar, cutoff):
    validate_record_authorization(record_key(record["symbol"],record["security_id"],record["trade_date"]),record)
    if digest(canonical(bar))!=record["ohlcv_record_sha256"]:
        raise ValueError("pit_ohlcv_record_digest")
    source=record["source_evidence"]
    if aware(bar["available_at"])!=aware(source["available_at"]):
        raise ValueError("pit_availability_binding")
    return aware(source["retrieved_at"])<=cutoff

def trust_is_current(previous):
    current=certification_trust_snapshot()
    return (current["status"]!="RESTRICTED"
            and all(current.get(k)==previous.get(k) for k in
                ("active_registry_sha256","active_registry_version","active_policy_sha256","active_policy_anchor_sha256"))
            and datetime.now(timezone.utc)<aware(previous["valid_until"]))
