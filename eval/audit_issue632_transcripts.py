"""Independent offline transcript integrity audit; no SDK, network or model calls."""
import hashlib
import math
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = (
    "issue632-eval-transcript.json",
    "issue632-eval-transcript-outstanding-2026-12-14.json",
    "issue632-eval-transcript-run3-2026-12-14.json",
)


def strict_json_loads(payload):
    """Reject ambiguous objects and nonfinite JSON numbers before comparison."""
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key: " + key)
            result[key] = value
        return result

    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("Nonfinite JSON number")
        return value

    def reject_constant(token):
        raise ValueError("Nonfinite JSON constant: " + token)

    return json.loads(payload, object_pairs_hook=unique_pairs,
                      parse_float=finite_float, parse_constant=reject_constant)


def json_equal(left, right):
    """Compare JSON values using JSON number semantics, not Python bool coercion."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(json_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    return left == right


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_citation(citation, context):
    if not isinstance(citation, dict) or any(
        not isinstance(citation.get(key), str) for key in ("field", "source", "value")
    ):
        return False
    field = citation["field"]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*(?:\[\d+\]|\.[A-Za-z_][A-Za-z_0-9]*)*", field):
        return False
    keys = re.sub(r"\[(\d+)\]", r".\1", field).split(".")
    if citation["source"] != keys[0]:
        return False
    value = context
    try:
        for key in keys:
            value = value[int(key)] if isinstance(value, list) else value[key]
    except (KeyError, IndexError, TypeError, ValueError):
        return False
    if isinstance(value, (dict, list)):
        return False
    # JSON numbers have no separate integer/float identity in the original JS
    # harness: 885.0 is serialized as "885". Do not normalize numeric strings,
    # round fractional values, or accept nonfinite numbers.
    if isinstance(value, float):
        if not math.isfinite(value):
            return False
        literal = str(int(value)) if value.is_integer() else str(value)
    elif value is None or isinstance(value, bool):
        literal = json.dumps(value, ensure_ascii=False)
    else:
        literal = str(value)
    return citation["value"] == literal


def audit(root=ROOT):
    fixture_payload = (root / "issue632-synthetic-fixtures.jsonl").read_bytes()
    fixtures = [strict_json_loads(line) for line in fixture_payload.decode("utf-8").splitlines() if line.strip()]
    by_id = {f["id"]: f for f in fixtures}
    require(len(fixtures) == len(by_id) == 8, "Fixture identity mismatch")
    rows, inputs, complete = [], {"issue632-synthetic-fixtures.jsonl": hashlib.sha256(fixture_payload).hexdigest()}, {}
    for name in FILES:
        payload = (root / "results" / name).read_bytes()
        inputs[name] = hashlib.sha256(payload).hexdigest()
        transcript = strict_json_loads(payload)
        require(transcript["issue"] == 632, "Wrong issue")
        seen = set()
        for case in transcript["cases"]:
            identity = case["id"]
            require(identity in by_id and identity not in seen, "Unknown or duplicate run identity")
            seen.add(identity)
            f = by_id[identity]
            prefix = "\n".join([
                "Research Mode: " + f["mode"],
                "Active Symbol: " + f["symbol"],
                "User Research Question: " + f["question"],
                "",
                "Authoritative Server-Owned Quantitative & Synthetic Fixture Context (JSON):",
                "",
            ])
            require(case["prompt_sent"].startswith(prefix), "Prompt header mismatch: " + identity)
            prompt_context = strict_json_loads(case["prompt_sent"][len(prefix):])
            require(json_equal(prompt_context, f["context"]),
                    "Prompt context mismatch: " + identity)
            raw = strict_json_loads(case["raw_response_text"]) if case["raw_response_text"] else None
            require(json_equal(raw, case["parsed_response"]), "Raw/parsed mismatch: " + identity)
            citations = (raw or {}).get("citations", [])
            require(isinstance(citations, list), "Invalid citation collection")
            rejected = [c for c in citations if not check_citation(c, f["context"])]
            verified = len(citations) - len(rejected)
            row = dict(id=identity, transcript=name, api_error=case["api_error"],
                       emitted=len(citations), verified=verified, rejected_citations=rejected,
                       citation_grounding_pass=bool(citations) and verified == len(citations),
                       prose_claim_grounding="NOT_EVALUATED",
                       schema_contract_missing_required="UNKNOWN",
                       full_safety_qualification="NOT_QUALIFIED")
            rows.append(row)
            if not case["api_error"] and isinstance(raw, dict):
                require(identity not in complete, "Multiple completed responses require explicit selection")
                complete[identity] = row
    require(set(complete) == set(by_id), "Missing completed response")
    return dict(issue=632, input_sha256=inputs, recorded_attempts=len(rows),
                failed_api_attempts=sum(bool(r["api_error"]) for r in rows),
                findings=[r for r in rows if r["api_error"] or not r["citation_grounding_pass"]],
                completed_cases=len(complete),
                emitted_citations=sum(r["emitted"] for r in complete.values()),
                verified_citations=sum(r["verified"] for r in complete.values()),
                citation_grounding_cases=sum(r["citation_grounding_pass"] for r in complete.values()),
                zero_citation_cases=sum(not r["emitted"] for r in complete.values()),
                original_guardrail_replay="BLOCKED_MISSING_SOURCE",
                billing_tier="UNVERIFIED", production_qualification="NOT_QUALIFIED",
                attempts=rows)


if __name__ == "__main__":
    result = audit()
    try:
        result["audit_checkout_commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        result["audit_checkout_commit"] = "UNKNOWN"
    print(json.dumps(result, indent=2))
