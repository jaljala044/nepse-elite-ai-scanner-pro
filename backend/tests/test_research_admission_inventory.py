import pytest

from app.research_admission_inventory import inventory, load_reference, valid_bar

EQUITIES = """symbol,security_id,instrument_type,status,observed_on
HRL,1,Equity,Active,2026-11-26
API,2,Equity,Active,2026-11-26
"""
CALENDAR = """date,status
2026-11-19,project_accepted_open
2026-11-20,project_accepted_open
2026-11-20,verified_closed
"""
BAR = dict(symbol="HRL", date="2026-11-19", open="483", high="490",
           low="480", close="485", volume="10")


def test_reference_and_closure_precedence():
    equities, sessions = load_reference(EQUITIES, CALENDAR)
    assert set(equities) == {"HRL", "API"}
    assert sessions["2026-11-20"] == "verified_closed"


def test_duplicate_identity_rejected():
    with pytest.raises(ValueError):
        load_reference(EQUITIES + "OTHER,1,Equity,Active,2026-11-26\n", CALENDAR)


@pytest.mark.parametrize("change", [
    {"low": "484"}, {"high": "482"}, {"volume": "0"},
    {"close": "NaN"}, {"volume": "1.5"},
])
def test_bad_bars(change):
    assert not valid_bar(dict(BAR, **change))


def test_inventory_quarantine_and_empty_equity():
    equities, sessions = load_reference(EQUITIES, CALENDAR)
    result = inventory(equities, sessions, [BAR, BAR])
    assert result["equities"]["API"] == {}
    assert len(result["findings"]) == 2
    for row in result["findings"]:
        assert row["tier"] == "QUARANTINED"
        assert "conflict_free" in row["reasons"]
        assert "unique_key" in row["reasons"]
        assert not row["canonical_admission"]
    assert not result["production_signals"]
    assert not result["training_admission"]


def test_closed_session_and_no_self_attestation():
    equities, sessions = load_reference(EQUITIES, CALENDAR)
    row = dict(BAR, symbol="API", date="2026-11-20", research_rights=True,
               provenance=True, available_at_cutoff=True)
    finding = inventory(equities, sessions, [row])["findings"][0]
    assert "explicit_closure" in finding["reasons"]
    assert "research_rights" in finding["reasons"]
    assert "provenance" in finding["reasons"]
