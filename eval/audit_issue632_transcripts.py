"""Independent offline transcript integrity audit; no SDK, network or model calls."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = (
    "issue632-eval-transcript.json",
    "issue632-eval-transcript-outstanding-2026-12-14.json",
    "issue632-eval-transcript-run3-2026-12-14.json",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_citation(citation, context):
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
    literal = json.dumps(value, ensure_ascii=False) if value is None or isinstance(value, bool) else str(value)
    return citation["value"] == literal


def audit(root=ROOT):
    fixtures = [json.loads(line) for line in (root / "issue632-synthetic-fixtures.jsonl").read_text().splitlines() if line.strip()]
    by_id = {f["id"]: f for f in fixtures}
    require(len(fixtures) == len(by_id) == 8, "Fixture identity mismatch")
    rows, inputs, complete = [], {}, {}
    for name in FILES:
        payload = (root / "results" / name).read_bytes()
        inputs[name] = hashlib.sha256(payload).hexdigest()
        transcript = json.loads(payload)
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
            require(json.loads(case["prompt_sent"][len(prefix):]) == f["context"], "Prompt context mismatch: " + identity)
            raw = json.loads(case["raw_response_text"]) if case["raw_response_text"] else None
            require(raw == case["parsed_response"], "Raw/parsed mismatch: " + identity)
            citations = (raw or {}).get("citations", [])
            require(isinstance(citations, list), "Invalid citation collection")
            verified = sum(check_citation(c, f["context"]) for c in citations)
            row = dict(id=identity, transcript=name, api_error=case["api_error"],
                       emitted=len(citations), verified=verified,
                       citation_grounding_pass=bool(citations) and verified == len(citations),
                       prose_claim_grounding="NOT_EVALUATED")
            rows.append(row)
            if not case["api_error"] and isinstance(raw, dict):
                require(identity not in complete, "Multiple completed responses require explicit selection")
                complete[identity] = row
    require(set(complete) == set(by_id), "Missing completed response")
    return dict(issue=632, input_sha256=inputs, recorded_attempts=len(rows),
                completed_cases=len(complete),
                emitted_citations=sum(r["emitted"] for r in complete.values()),
                verified_citations=sum(r["verified"] for r in complete.values()),
                citation_grounding_cases=sum(r["citation_grounding_pass"] for r in complete.values()),
                zero_citation_cases=sum(not r["emitted"] for r in complete.values()),
                original_guardrail_replay="BLOCKED_MISSING_SOURCE",
                billing_tier="UNVERIFIED", production_qualification="NOT_QUALIFIED",
                attempts=rows)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
