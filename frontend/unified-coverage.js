"use strict";
(async () => {
  const el = id => document.getElementById(id);
  const host = el("unified-results"), status = el("unified-status"), filter = el("unified-filter");
  if (!host || !status || !filter) return;
  let rows = [];
  const fields = ["symbol","contiguous_observed_rows","trend_status","wyckoff_status","volume_status","smc_status","broker_status","relative_strength_status","sector_status","liquidity_status"];
  function render() {
    host.replaceChildren();
    const visible = rows.filter(r => r.symbol.includes(filter.value.trim().toUpperCase()));
    if (!visible.length) {
      if (rows.length) host.textContent = "No matching symbols.";
      return;
    }
    const table = document.createElement("table");
    for (const r of [Object.fromEntries(fields.map(k => [k,k.replaceAll("_"," ")])), ...visible]) {
      const tr = document.createElement("tr");
      for (const k of fields) {
        const td = document.createElement("td");
        td.textContent = String(r[k] ?? "UNKNOWN");
        tr.append(td);
      }
      table.append(tr);
    }
    host.append(table);
  }
  filter.addEventListener("input", render);
  try {
    const response = await fetch("/v1/research/unified-coverage", {cache:"no-store",signal:AbortSignal.timeout(15000)});
    if (!response.ok) throw Error("HTTP " + response.status);
    const d = await response.json();
    if (!d || d.status !== "archive_research_only" || d.production_eligible !== false ||
        !Array.isArray(d.rows) || !d.summary || typeof d.summary.as_of !== "string" ||
        !/^\d{4}-\d{2}-\d{2}$/.test(d.summary.as_of) ||
        d.rows.some(r => !r || typeof r.symbol !== "string" || !/^[A-Z0-9]{1,20}$/.test(r.symbol) ||
          r.as_of !== d.summary.as_of || fields.some(k => r[k] != null &&
            !["string","number"].includes(typeof r[k]))) ||
        new Set(d.rows.map(r => r.symbol)).size !== d.rows.length) throw Error("invalid research payload");
    rows = d.rows;
    status.textContent = rows.length ? rows.length + " candidate equities · as of " + d.summary.as_of +
      " · no production scores or recommendations · independent validation pending" :
      "No candidate equity rows returned · research only";
    render();
  } catch (error) {
    rows = [];
    host.replaceChildren();
    status.textContent = "UNKNOWN — research artifact unavailable or invalid." +
      (/^HTTP \d{3}$/.test(error?.message) ? " " + error.message : "");
  }
})();
