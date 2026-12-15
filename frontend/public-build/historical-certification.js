(() => {
  const status = document.getElementById("historical-certification-status");
  const results = document.getElementById("historical-certification-results");
  const provenance = document.getElementById("historical-certification-source");
  const refresh = document.getElementById("historical-certification-refresh");
  if (!status || !results || !provenance || !refresh) return;

  const format = new Intl.NumberFormat("en");
  const display = (value) => {
    if (Number.isSafeInteger(value) && value >= 0) return format.format(value);
    if (["HOLD", "DISABLED", "CLOSED", "PENDING", "GENERATED", "PASS", "FAILED", "Unavailable"].includes(value)) return value;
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

  let pending = false;
  async function load() {
    if (pending) return;
    pending = true;
    refresh.disabled = true;
    results.replaceChildren();
    provenance.replaceChildren();
    provenance.hidden = true;
    status.textContent = "Loading qualified diagnostic…";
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
    const update = report.collection_update;
    const collectionPanel = update ? [group("Collection closure — owner-reported Phase 7", [
      ["Collection", update.collection],
      ["Owner review", update.owner_review],
      ["Original source turnover records", update.original_source_turnover],
      ["Reported Phase 7 candidate records", update.phase7_reported_candidates],
      ["Previously uncovered identities closed", update.closed_previously_uncovered],
      ["Technical certification", update.technical_certification],
      ["Final T04 physical snapshot", report.physical_t04 ? "GENERATED" : null],
    ])] : [];
    const t = report.physical_t04;
    const physicalPanel = t ? [group("T04 physical review — MacBook reported, checksum checks passed locally", [
      ["Turnover evidence coverage (%)", Math.floor(100 * (t.source_present + t.candidate_present) / report.ledger_records)],
      ["Original source records", t.source_present],
      ["Recovered candidate records", t.candidate_present],
      ["Missing evidence", t.missing],
      ["Technical review flags", t.review_flags],
      ["Distinct amount conflicts", t.distinct_amount_conflicts],
      ["Historical multi-source flags", t.baseline_multi_source],
      ["Rounding flags", t.rounding],
      ["Floorsheet flags", t.floorsheet],
      ["Owner-closed segment restriction", t.owner_closed_segment],
      ["Newly certified", t.newly_certified],
      ["Technical certification", t.technical_certification],
    ])] : [];
    const policy = report.owner_policy_review;
    const policyPanel = policy ? [group("Owner policy review — December 15, 2026 (draft PR reports, not certified)", [
      ["Policy register identities", policy.review_records],
      ["Restricted owner-approved turnover", policy.restricted_turnover],
      ["Owner-selected Chukul", policy.chukul_selected],
      ["Unresolved in this policy register", policy.unresolved_retained],
      ["Prior decisions preserved", policy.prior_preserved],
      ["November 29 approvals (subset of Chukul)", policy.specific_approvals],
      ["Reported exact-key matches", policy.exact_key_matches],
      ["Identity mismatches held", policy.identity_holds],
      ["Restricted overlay CI", policy.restricted_ci],
      ["Owner policy CI", policy.policy_ci],
      ["Approval artifact integrity", policy.approval_artifact_integrity],
      ["Later owner closure files", policy.later_closure_files_unavailable === true ? "Unavailable" : null],
      ["Policy records independently certified", policy.independently_certified],
      ["Policy records admitted", policy.admitted],
    ])] : [];
    results.replaceChildren(
      ...policyPanel,
      ...physicalPanel,
      ...collectionPanel,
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
      group("Turnover evidence — pinned hosted snapshot (not current collection backlog)", [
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
    if (update) {
      const closure = document.createElement("a");
      closure.href = `https://github.com/${source.repository}/blob/${update.source_commit}/evidence/issue109_owner_collection_closure_2026-12-13.json`;
      closure.textContent = "Owner collection closure — December 13";
      provenance.append(document.createTextNode(" · "), closure);
    }
    if (policy) {
      for (const [label, run] of [["Restricted overlay CI — PASS", policy.restricted_run], ["Owner policy CI — FAILED", policy.policy_run]]) {
        if (!Number.isSafeInteger(run) || run <= 0) throw new Error("Invalid policy run");
        const audit = document.createElement("a");
        audit.href = `https://github.com/${source.repository}/actions/runs/${run}`;
        audit.textContent = label;
        provenance.append(document.createTextNode(" · "), audit);
      }
    }
    provenance.hidden = false;
    status.textContent = "Research-only evidence: pinned hosted snapshot and dated review updates. Draft owner-policy figures are not independently certified. Categories can overlap across panels.";
  } catch {
    results.replaceChildren();
    provenance.replaceChildren();
    provenance.hidden = true;
    status.textContent = "Historical certification evidence unavailable.";
  } finally {
    pending = false;
    refresh.disabled = false;
  }
  }
  refresh.addEventListener("click", load);
  void load();
})();
