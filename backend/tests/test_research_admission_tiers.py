from dataclasses import replace

from app.research_admission_tiers import Assessment, Evidence, Tier, classify


BASE = Evidence(provenance=True, research_rights=True, valid_ohlcv=True,
                conflict_free=True, unique_key=True, available_at_cutoff=True)


def test_missing_evidence_quarantined():
    assert classify(Evidence()).tier == Tier.D


def test_exploratory():
    assert classify(BASE).tier == Tier.C


def test_corroborated_research_without_lifecycle():
    e = replace(BASE, project_open=True, current_identity=True,
                independent_corroboration=True)
    assert classify(e).tier == Tier.B


def test_verified_still_cannot_promote():
    e = replace(BASE, project_open=True, current_identity=True,
                independent_corroboration=True, verified_open=True,
                effective_lifecycle=True, official_fields=True,
                independent_review=True)
    assert classify(e) == Assessment(Tier.A, ())


def test_hard_gates_override_research():
    for key in ("provenance", "research_rights", "valid_ohlcv",
                "conflict_free", "unique_key", "available_at_cutoff"):
        assert classify(replace(BASE, **{key: False})).tier == Tier.D
    assert classify(replace(BASE, explicit_closure=True)).tier == Tier.D
