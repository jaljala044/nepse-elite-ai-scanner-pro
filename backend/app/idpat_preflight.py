"""Read-only owner-runtime preflight; no HTTP call, writes or admissions."""
import argparse
import json
from datetime import date, datetime

from .idpat_deployment_readiness import load_deployment_idpat_gate_readiness
from .idpat_trusted_gate_bridge import GATE_ARTIFACTS, REQUIRED_ARTIFACTS


def build_preflight(*, decision_date, decision_time, environ=None):
    cutoff = None
    try:
        result = load_deployment_idpat_gate_readiness(
            decision_date=decision_date, decision_time=decision_time,
            environ=environ, offline_diagnostics=True,
        )
        cutoff = {"date": date.fromisoformat(decision_date).isoformat(),
                  "time": datetime.fromisoformat(decision_time.replace("Z", "+00:00")).isoformat()}
    except (ValueError, TypeError, OverflowError):
        result = {"status": "blocked", "reason": "invalid_decision_cutoff"}
    ready = result.get("status") == "ready_for_research_review"
    verified = sorted(result.get("gate_evidence", {}))
    # Deliberately exclude raw reports, source/evidence IDs, paths, and
    # configuration values; the report can be shared for blocker triage.
    return {
        "schema": "idpat_owner_preflight.v1",
        "status": "ready_for_research_review" if ready else "blocked",
        "reason": result.get("reason"),
        "decision_cutoff": cutoff,
        "missing_configuration": result.get("missing_configuration", []),
        "deployment_registry_sha256": result.get("deployment_registry_sha256"),
        "verified_gates": verified,
        "missing_gates": sorted(set(GATE_ARTIFACTS) - set(verified)),
        "blocked_gates": result.get("blocked_gates", []),
        "artifact_rejections": result.get("artifact_rejections", {}),
        "required_artifact_modules": list(REQUIRED_ARTIFACTS),
        "production_enabled": False,
        "symbol_qualified": False,
        "independent_acceptance_granted": False,
    }


def main(argv=None, *, environ=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decision-date", required=True)
    parser.add_argument("--decision-time", required=True)
    args = parser.parse_args(argv)
    report = build_preflight(decision_date=args.decision_date,
                             decision_time=args.decision_time, environ=environ)
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0 if report["status"] == "ready_for_research_review" else 2


if __name__ == "__main__":
    raise SystemExit(main())
