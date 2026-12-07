/* Release-status panel — unified F03 renderer.
 * Displays ONLY API-backed values from /v1/release-status (canonical;
 * /v1/research/release-status returns the identical payload). Every
 * field the API cannot verify renders as UNKNOWN/UNAVAILABLE; nothing
 * is hardcoded. Handles both flat fields and nested detail objects. */
(async () => {
  const el = (id) => document.getElementById(id);
  const host = el("release-status-results");
  const status = el("release-status-note") || el("release-status-status");
  if (!host || !status) return;
  const UNK = (v) => v === undefined || v === null || v === "" ||
    v === "UNKNOWN" || v === "UNAVAILABLE" ||
    (typeof v === "object" && v !== null && v.status === "UNAVAILABLE");
  const fmt = (v) => {
    if (UNK(v)) {
      if (v && typeof v === "object" && v.reason) return `UNAVAILABLE (${v.reason})`;
      return "UNKNOWN";
    }
    if (v === false) return "DISABLED";
    if (v === true) return "yes";
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  };
  const dig = (o, k) => (o && typeof o === "object" ? o[k] : undefined);
  function render(d) {
    host.replaceChildren();
    const dl = document.createElement("dl");
    const cert = d.certification || {};
    const turn = d.turnover_coverage || {};
    const phd = d.pending_human_decisions;
    const layers = d.certification_layers || {};
    const recommendation = d.production_recommendations ??
      (d.production_recommendations_enabled === true ? "ENABLED" :
        d.production_recommendations_enabled === false ? "DISABLED" : "UNKNOWN");
    const rows = [
      ["Active generation", d.active_generation],
      ["Previous generation", d.previous_generation],
      ["Generation updated", d.generation_updated_at],
      ["Imported generations", d.imported_generations],
      ["Latest certified session (ledger only)", d.latest_certified_session],
      ["Latest loaded research session", d.latest_loaded_session],
      ["Latest ledger session", d.latest_ledger_session],
      ["App interactive-upload ingest session", d.app_latest_ingest_session],
      ["App ingest session semantics", d.app_latest_ingest_session_semantics],
      ["Certification coverage", d.certification_coverage],
      ["Eligible records", cert.eligible_records ?? d.eligible_records],
      ["Blocked/unverified", cert.blocked_or_unverified ?? d.blocked_records],
      ["Ledger rows", cert.ledger_rows],
      ["Authorized records", d.authorized_records],
      ["Admitted records", d.admitted_records],
      ["Restricted records", dig(phd, "held_records") ?? d.restricted_records],
      ["Quarantined records", d.quarantined_records],
      ["Turnover sidecar rows", turn.sidecar_rows ?? turn.sidecar_status],
      ["Turnover gap-fill rows (active generation)", turn.gap_fill_rows ?? turn.gap_fill_status],
      ["Turnover corroborated", turn.corroboration_exact_agree ?? turn.corroboration_status],
      ["Pending human decisions",
        typeof phd === "object" && phd !== null
          ? `held=${fmt(dig(phd, "held_records"))} owner_pending=${fmt(dig(phd, "owner_decisions_pending"))}`
          : phd],
      ["CA restrictions", d.ca_restrictions],
      ["Suspension restrictions", d.suspension_restrictions],
      ["Factual-complete records",
        dig(dig(layers, "factual_completeness"), "COMPLETE")],
      ["Mandatory-cert blocked",
        dig(dig(layers, "mandatory_certification"),
            "BLOCKED_MISSING_MANDATORY_EVIDENCE")],
      ["App ingest session", d.app_latest_ingest_session],
      ["Production recommendations", recommendation],
      ["Research only", d.research_only],
    ];
    if (d.generations && typeof d.generations === "object") {
      for (const [bid, g] of Object.entries(d.generations)) {
        rows.push([`Generation ${bid}`, `tables=${g.tables} rows=${g.rows}`]);
      }
    }
    for (const [label, key] of rows) {
      const dt = document.createElement("dt"); dt.textContent = label;
      const dd = document.createElement("dd"); dd.textContent = fmt(key);
      dl.append(dt, dd);
    }
    host.append(dl);
    const warns = Array.isArray(d.missing_data_warnings) ? d.missing_data_warnings : [];
    if (warns.length) {
      const w = document.createElement("ul");
      warns.forEach((x) => { const li = document.createElement("li"); li.textContent = x; w.append(li); });
      host.after(w);
    }
    const notes = Array.isArray(d.notes) ? d.notes.join(" · ") : "";
    status.textContent =
      `Staging DB: ${fmt(d.staging_db)}` +
      (notes ? ` — ${notes}` : "") +
      ` · production recommendations ${fmt(recommendation)}`;
  }
  try {
    const r = await fetch("/v1/release-status", { cache: "no-store", signal: AbortSignal.timeout(15000) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    if (!d || d.schema !== "nepse-release-status/1") throw new Error("invalid payload");
    render(d);
  } catch (e) {
    status.textContent = `UNKNOWN — release status unavailable (${e.message}). No certification or freshness is assumed.`;
    host.replaceChildren();
  }
})();
