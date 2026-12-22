"""Research-only T17 candle view. No inferred buckets or order-book claims."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from collections import defaultdict
from datetime import date, time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import agent6_history_runtime as a6

ROOT = Path(__file__).resolve().parents[2] / "data/reference/agent7-candles"
SOURCE_COMMIT = "4959b3da621240d971852de001048c14c8ac4fa0"
METHODOLOGY = "t17-t13-candles-1.3.2"
LEDGER_METHODOLOGY = "t13-strict-timestamp-2.6.3"
MANIFEST_SHA256 = "48132d054874b2dd7402b909768eddcc7e2bca7bb6c27ad3d32961ee2439a0f1"
CHECKPOINT_SHA256 = "a358b7d117fdfa053460e2028ebfaf0a8cbd10068a370153dbfdc6d443d5c811"
WIDTHS = {"5m":5,"15m":15,"30m":30,"60m":60}
SOURCES = {"hf","yonepse_tail","mazinod13"}
DEFAULT_DATE = "2026-11-27"


def _read(path, expected, cap=8*1024*1024):
    with path.open("rb") as f:
        raw = f.read(cap+1)
    if len(raw)>cap or hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError("agent7_digest_or_size_mismatch")
    return raw


def _number(value):
    v=Decimal(value)
    if not v.is_finite():
        raise ValueError("agent7_nonfinite")
    return v


def _minute(value):
    t=time.fromisoformat(value)
    if t.tzinfo is not None:
        raise ValueError("agent7_unexpected_timezone")
    return t.hour*60+t.minute


def _candle(row):
    interval=row["interval"]
    if interval not in (*WIDTHS,"SESSION") or row["evidence"]!="T13_VERIFIED":
        raise ValueError("agent7_interval_or_evidence_invalid")
    o,h,l,c,v,t,n=map(_number,(row[k] for k in ("open","high","low","close","volume","turnover","txn_count")))
    b=int(row["bucket_min"]); ties=int(row["ambiguous_ties"])
    first,last=time.fromisoformat(row["first_time"]),time.fromisoformat(row["last_time"])
    if (not Decimal(0)<l<=min(o,c)<=max(o,c)<=h
            or v<=0 or v!=v.to_integral_value() or n<=0 or n!=n.to_integral_value()
            or t<l*v or t>h*v or not 0<=ties<=n
            or first>last):
        raise ValueError("agent7_candle_arithmetic_invalid")
    if interval=="SESSION":
        if b!=0:
            raise ValueError("agent7_session_bucket_invalid")
    else:
        w=WIDTHS[interval]
        if b%w or not 0<=b<=_minute(row["first_time"])<=_minute(row["last_time"])<b+w:
            raise ValueError("agent7_bucket_boundary_invalid")
    return {"bucket_min":b,"open":str(o),"high":str(h),"low":str(l),"close":str(c),
            "volume":str(int(v)),"turnover":str(t),"txn_count":int(n),
            "first_time":row["first_time"],"last_time":row["last_time"],
            "ambiguous_ties":ties,"interval":interval}


def report(symbol, security_id, session_date=DEFAULT_DATE, interval="5m", source="yonepse_tail"):
    """Cached wrapper: key binds pin constants, effective mount root
    and stat signatures of every artifact the report can read, so any
    payload change misses and re-verifies digests. Failures are never
    cached; concurrent identical calls coalesce."""
    from . import runtime_cache as rc
    eroot = os.environ.get("NEPSE_T17_EVIDENCE_ROOT", "").strip()
    eff = Path(eroot).expanduser() if eroot else ROOT
    pair = f"{session_date}__{source}"
    key = ("a7", MANIFEST_SHA256, CHECKPOINT_SHA256, SOURCE_COMMIT,
           METHODOLOGY, LEDGER_METHODOLOGY, interval, source,
           session_date, symbol, str(security_id), eroot or "<bundled>",
           rc.tree_signature(ROOT), rc.tree_signature(a6.ROOT),
           rc.stat_signature(eff / "t13_ledger_parts" / f"{pair}.jsonl"),
           rc.stat_signature(eff / "t17_intraday" / f"{pair}.csv.gz"))
    return rc.get_or_compute(
        key, lambda: _report_uncached(symbol, security_id, session_date,
                                      interval, source))


def _report_uncached(symbol, security_id, session_date=DEFAULT_DATE, interval="5m", source="yonepse_tail"):
    base={"status":"UNAVAILABLE","symbol":symbol,"session_date":session_date,"interval":interval,
          "source":source,"rows":[],"research_only":True,"certified":False,
          "production_promotion_allowed":False,"admitted_records":0,
          "source_commit":SOURCE_COMMIT,"methodology":METHODOLOGY,
          "data_class":"research_candidate_intraday",
          "generation":{"manifest_sha256":MANIFEST_SHA256,
                        "checkpoint_sha256":CHECKPOINT_SHA256,
                        "candle_methodology":METHODOLOGY,
                        "ledger_methodology":LEDGER_METHODOLOGY},
          "note":"First/last executed prices, not official open/close. No raw-transaction revalidation, PIT certification or execution permission. Missing buckets are never filled."}
    if interval not in (*WIDTHS,"SESSION"):
        return {**base,"reasons":["unsupported_interval"]}
    if source not in SOURCES:
        return {**base,"reasons":["unsupported_source"]}
    try:
        day=date.fromisoformat(session_date)
        if day.isoformat()!=session_date or day>date.today():
            raise ValueError("agent7_invalid_session_date")
        # Server-owned path only. Bundled metadata pins govern external mounts.
        root=Path(os.environ["NEPSE_T17_EVIDENCE_ROOT"]).expanduser() if "NEPSE_T17_EVIDENCE_ROOT" in os.environ else ROOT
        if "NEPSE_T17_EVIDENCE_ROOT" in os.environ and not os.environ["NEPSE_T17_EVIDENCE_ROOT"].strip():
            raise ValueError("agent7_mount_empty")
        manifest=json.loads(_read(ROOT/"t17_intraday_manifest.json",MANIFEST_SHA256))
        ck=json.loads(_read(ROOT/"t13_ledger_checkpoint.json",CHECKPOINT_SHA256))
        if (manifest["methodology"]!=METHODOLOGY or manifest["admitted_records"]!=0
                or ck["methodology"]!=LEDGER_METHODOLOGY):
            raise ValueError("agent7_methodology_mismatch")
        pair=session_date+"__"+source
        meta=manifest["files"].get(pair)
        if not meta:
            return {**base,"reasons":["session_source_not_in_manifest"]}
        binding=ck["pair_hashes"][session_date+"|"+source]
        if (meta["pair"]!=session_date+"|"+source or meta["source"]!=source
                or binding["source_sha256"]!=meta["source_sha256"]):
            raise ValueError("agent7_source_binding_mismatch")
        lp=root/"t13_ledger_parts"/(pair+".jsonl")
        cp=root/"t17_intraday"/(pair+".csv.gz")
        if not lp.is_file() or not cp.is_file():
            return {**base,"reasons":["pinned_payload_not_mounted"]}
        ledger_raw=_read(lp,binding["output_sha256"])
        candle_raw=_read(cp,meta["sha256"])
        ledger={}
        for line in ledger_raw.splitlines():
            r=json.loads(line)
            if r["date"]!=session_date or r["source"]!=source or r["symbol"] in ledger:
                raise ValueError("agent7_ledger_scope_or_duplicate")
            ledger[r["symbol"]]=r
        eligible={s:r for s,r in ledger.items()
                  if r["decision"]=="VERIFIED_OC" and r.get("instrument_type")=="Equity"}
        r=eligible.get(symbol)
        if not r or r.get("security_id")!=str(security_id):
            return {**base,"reasons":["security_not_t13_verified_oc"]}
        if int(r["rounding_review"]) or int(r["quarantined_groups"]):
            return {**base,"reasons":["security_rounding_or_conflict_review"]}
        # Current identity & calendar restrictions do not certify old lifecycle.
        master_raw=(a6.ROOT/"security-master.csv").read_bytes()
        cal_raw=a6._read_parts("calendar",9)
        if (hashlib.sha256(master_raw).hexdigest()!=a6.PINS["master"] or
                hashlib.sha256(cal_raw).hexdigest()!=a6.PINS["calendar"]):
            raise ValueError("agent7_reference_digest_mismatch")
        identity=[m for m in a6._csv(master_raw) if m["symbol"]==symbol]
        session=[c for c in a6._csv(cal_raw) if c["date"]==session_date]
        if (len(identity)!=1 or identity[0]["security_id"]!=str(security_id)
                or identity[0]["instrument_class"]!="EQUITY"
                or identity[0]["snapshot_active_status"]!="A"
                or not identity[0]["listing_date"] or day<date.fromisoformat(identity[0]["listing_date"])
                or len(session)!=1 or session[0]["status"] not in a6.OPEN):
            return {**base,"reasons":["identity_listing_or_calendar_restriction"]}
        with gzip.GzipFile(fileobj=io.BytesIO(candle_raw)) as g:
            csv_raw=g.read(32*1024*1024+1)
        if len(csv_raw)>32*1024*1024:
            raise ValueError("agent7_decompressed_size_limit")
        seen=set(); syms=set(); selected=defaultdict(list)
        for row in a6._csv(csv_raw):
            s=row["symbol"]; key=(s,row["interval"],row["bucket_min"])
            if (row["date"]!=session_date or row["source"]!=source or key in seen or s not in eligible):
                raise ValueError("agent7_candle_scope_duplicate_or_ineligible")
            seen.add(key);syms.add(s)
            if s==symbol:
                selected[row["interval"]].append(_candle(row))
        if len(seen)!=meta["rows"] or len(syms)!=meta["symbols"] or len(selected["SESSION"])!=1:
            raise ValueError("agent7_manifest_population_mismatch")
        sess=selected["SESSION"][0]
        for k in ("open","high","low","close","volume","turnover"):
            if _number(sess[k])!=_number(r[k]):
                raise ValueError("agent7_session_ledger_mismatch:"+k)
        if sess["txn_count"]!=int(r["unique_contracts"]):
            raise ValueError("agent7_session_transaction_count_mismatch")
        for w in WIDTHS:
            seq=sorted(selected[w],key=lambda x:x["bucket_min"])
            if not seq or len({c["bucket_min"] for c in seq})!=len(seq):
                raise ValueError("agent7_missing_or_duplicate_interval")
            if (any(sum(_number(c[k]) for c in seq)!=_number(sess[k]) for k in ("volume","turnover","txn_count"))
                    or max(_number(c["high"]) for c in seq)!=_number(sess["high"])
                    or min(_number(c["low"]) for c in seq)!=_number(sess["low"])):
                raise ValueError("agent7_interval_totals_mismatch")
        # Producer SESSION tie count is always zero. Infer restriction
        # conservatively from actual 5m tie counts, never order equal timestamps.
        session_ties=sum(c["ambiguous_ties"] for c in selected["5m"])
        observed=sorted(selected[interval],key=lambda x:x["bucket_min"])
        usable=[c for c in observed if not c["ambiguous_ties"] and
                not (interval=="SESSION" and session_ties)]
        return {**base,"status":"RESEARCH_ONLY" if usable else "UNAVAILABLE",
                "rows":usable,"reasons":[] if usable else ["ambiguous_timestamp_sequencing"],
                "withheld_ambiguous_buckets":len(observed)-len(usable),
                "observed_buckets":len(observed),"session_ambiguous_timestamps":session_ties,
                "source_payload_sha256":meta["source_sha256"],
                "candle_sha256":meta["sha256"],"ledger_sha256":binding["output_sha256"],
                "calendar_status":session[0]["status"],"session_totals_reconciled":True}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, InvalidOperation, csv.Error, EOFError) as exc:
        return {**base,"reasons":["agent7_artifact_rejected:"+str(exc) if isinstance(exc,ValueError) and str(exc).startswith("agent7_") else "agent7_artifact_rejected:"+type(exc).__name__]}
