/* Release-status panel — displays ONLY API-backed values from
 * /v1/release-status. Every field the API cannot verify renders as
 * UNKNOWN; certification/freshness are never hardcoded. */
(async () => {
  const el = (id) => document.getElementById(id);
  const host = el("release-status-results");
  const status = el("release-status-note");
  if (!host) return;
  const FIELDS = [
    ["Active generation", "active_generation"],
    ["Previous generation", "previous_generation"],
    ["Generation updated", "generation_updated_at"],
    ["Imported generations", "imported_generations"],
    ["Latest certified session", "latest_certified_session"],
    ["Certification coverage", "certification_coverage"],
    ["Eligible records", "eligible_records"],
    ["Authorized records", "authorized_records"],
    ["Admitted records", "admitted_records"],
    ["Blocked records", "blocked_records"],
    ["Restricted records", "restricted_records"],
    ["Quarantined records", "quarantined_records"],
    ["Turnover coverage", "turnover_coverage"],
    ["Pending human decisions", "pending_human_decisions"],
    ["CA restrictions", "ca_restrictions"],
    ["Suspension restrictions", "suspension_restrictions"],
    ["App ingest session", "app_latest_ingest_session"],
    ["Production recommendations", "production_recommendations_enabled"],
    ["Research only", "research_only"],
  ];
  function fmt(v) {
    if (v === undefined || v === null || v === "") return "UNKNOWN";
    if (v === false) return "DISABLED";
    if (v === true) return "yes";
    return String(v);
  }
  function render(d) {
    host.replaceChildren();
    const dl = document.createElement("dl");
    for (const [label, key] of FIELDS) {
      const dt = document.createElement("dt"); dt.textContent = label;
      const dd = document.createElement("dd"); dd.textContent = fmt(d[key]);
      dl.append(dt, dd);
    }
    host.append(dl);
    const notes = Array.isArray(d.notes) ? d.notes.join(" · ") : "";
    status.textContent =
      `Staging DB: ${fmt(d.staging_db)}` +
      (notes ? ` — ${notes}` : "");
  }
  try {
    const r = await fetch("/v1/release-status", { cache: "no-store", signal: AbortSignal.timeout(10000) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    if (!d || d.schema !== "nepse-release-status/1") throw new Error("invalid payload");
    render(d);
  } catch (e) {
    status.textContent = `UNKNOWN — release status unavailable (${e.message}). No certification or freshness is assumed.`;
    host.replaceChildren();
  }
})();
