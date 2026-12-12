(async () => {
  const status = document.getElementById("historical-certification-status");
  const results = document.getElementById("historical-certification-results");
  const provenance = document.getElementById("historical-certification-source");
  if (!status || !results || !provenance) return;

  const format = new Intl.NumberFormat("en");
  const display = (value) => {
    if (Number.isSafeInteger(value) && value >= 0) return format.format(value);
    if (value === "HOLD" || value === "DISABLED") return value;
    return "Not reported";
  };

  function group(title, entries) {
    const section = document.createElement("div");
    const heading = document.createElement("h3");
    heading.textContent = title;
    const list = document.createElement("dl");
    for (const [label, value] of entries) {
      const term = document.createElement("dt");
      term.textContent = label;
      const detail = document.createElement("dd");
      detail.textContent = display(value);
      list.append(term, detail);
    }
    section.append(heading, list);
    return section;
  }

  try {
    const response = await fetch("/v1/research/historical-certification", {
      cache: "no-store", signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) throw new Error("Certification evidence unavailable");
    const report = await response.json();
    const source = report.source;
    if (report.schema_version !== "nepse-historical-certification/1"
        || source?.repository !== "jaljala044/Nepse-master-data"
        || !/^[a-f0-9]{40}$/.test(source.commit)
        || !Number.isSafeInteger(source.workflow_run)) {
      throw new Error("Unrecognized certification evidence");
    }
    results.replaceChildren(
      group("Raw historical evidence", [
        ["Records assessed", report.ledger_records],
        ["Raw OHLC with existing ledger attestation", report.raw_ohlc_ledger_attested],
        ["Volume unverified", report.volume_unverified],
        ["Owner verification", report.owner_verified],
        ["Independent provider verification", report.independent_provider_verified],
      ]),
      group("Owner dispositions under review", [
        ["Supplied pending verification", report.owner_dispositions.supplied_pending],
        ["Possible repeats on hold", report.owner_dispositions.repeat_holds],
        ["Owner value conflicts on hold", report.owner_dispositions.conflict_holds],
        ["Owner no-trade assertions on hold", report.owner_dispositions.no_trade_holds],
      ]),
      group("Turnover evidence", [
        ["Floorsheet corroboration", report.turnover.floorsheet_corroborated],
        ["Official corroboration", report.turnover.official_corroborated],
        ["Exact matches awaiting independent lineage", report.turnover.matched_lineage_pending],
        ["Conflicts", report.turnover.conflicts],
        ["Rounding variances", report.turnover.rounding_variances],
        ["Unverified", report.turnover.unverified],
      ]),
      group("Historical restrictions", [
        ["Corporate action clearance unverified", report.ca_unverified],
        ["Point-in-time availability unverified", report.pit_unverified],
        ["Adjusted series unverified", report.adjusted_series_unverified],
      ]),
      group("Production eligibility", [
        ["Diagnostic clear candidates", report.production_eligible_records],
        ["Blocked", report.blocked_records],
        ["Admitted", report.admitted_records],
        ["Production", report.production],
        ["Production AI", report.production_ai],
        ["Production BUY", report.production_buy],
      ]),
    );
    const link = document.createElement("a");
    link.href = `https://github.com/${source.repository}/actions/runs/${source.workflow_run}`;
    link.textContent = `Master-data diagnostic · ${source.commit.slice(0, 12)}`;
    provenance.replaceChildren(link);
    provenance.hidden = false;
    status.textContent = "Research-only snapshot from a qualified hosted run. Evidence categories can overlap across panels.";
  } catch {
    results.replaceChildren();
    provenance.replaceChildren();
    provenance.hidden = true;
    status.textContent = "Historical certification evidence unavailable.";
  }
})();
