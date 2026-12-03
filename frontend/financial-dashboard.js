/* Financial dashboard panel — Agent-2 contract renderer (P03).
 * Consumes /v1/research/financial-overview?symbol= and
 * /v1/research/financial-symbols. Renders ONLY API-backed values:
 * unavailable metrics show their reason string (never 0/blank);
 * publication vs acquisition dates are distinct; quarantined evidence
 * is counted and labelled, never shown as verified;
 * research_only=true / production_eligible=false always visible. */
(async () => {
  const el = (id) => document.getElementById(id);
  const host = el("financial-results");
  const status = el("financial-status");
  const symInput = el("financial-symbol");
  const runBtn = el("financial-run");
  if (!host || !status) return;

  const esc = (s) => String(s ?? "");
  const fmtNum = (v) => {
    if (v === null || v === undefined) return null;
    if (typeof v === "number") {
      return Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(v);
    }
    return String(v);
  };
  const UNK = (v) => v === undefined || v === null || v === "" || v === "UNKNOWN" || v === "UNAVAILABLE" ||
    (typeof v === "object" && v !== null && v.status === "UNAVAILABLE");
  const fmt = (v) => {
    if (UNK(v)) {
      if (v && typeof v === "object" && v.reason) return `UNAVAILABLE (${v.reason})`;
      return "unavailable";
    }
    if (typeof v === "object") return JSON.stringify(v);
    return esc(v);
  };

  function metricTable(title, metrics, unavailable, kind) {
    const wrap = document.createElement("div");
    const h = document.createElement("h3"); h.textContent = title; wrap.append(h);
    const dl = document.createElement("dl");
    const names = new Set([...Object.keys(metrics || {}), ...Object.keys(unavailable || {})]);
    for (const name of [...names].sort()) {
      const dt = document.createElement("dt"); dt.textContent = name + (kind && kind[name] ? ` (${kind[name]})` : "");
      const dd = document.createElement("dd");
      if (metrics && metrics[name] !== undefined && metrics[name] !== null) {
        dd.textContent = fmtNum(metrics[name]);
      } else {
        dd.textContent = `unavailable: ${fmt(unavailable ? unavailable[name] : "no_value")}`;
        dd.className = "unavailable";
      }
      dl.append(dt, dd);
    }
    wrap.append(dl);
    return wrap;
  }

  function kvTable(pairs) {
    const dl = document.createElement("dl");
    for (const [k, v] of pairs) {
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = fmt(v); dl.append(dt, dd);
    }
    return dl;
  }

  async function load() {
    const sym = (symInput && symInput.value || "").trim().toUpperCase();
    if (!sym) { status.textContent = "Enter a symbol (e.g. EBL)."; return; }
    status.textContent = `Loading ${sym}…`;
    try {
      const r = await fetch(`/v1/research/financial-overview?symbol=${encodeURIComponent(sym)}`, { cache: "no-store", signal: AbortSignal.timeout(15000) });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      host.replaceChildren();

      const banner = document.createElement("p");
      banner.textContent = `RESEARCH ONLY · production_eligible=${d.production_eligible} · action=${d.action || "RESEARCH_REVIEW_ONLY"}`;
      banner.className = "pill";
      host.append(banner);

      const rev = d.review || {};
      host.append(kvTable([
        ["Review status", rev.status],
        ["Review action", rev.action],
        ["Review reasons", Array.isArray(rev.reasons) ? rev.reasons.join("; ") : rev.reasons],
        ["Policy", rev.policy],
      ]));

      const f = d.fundamentals || {};
      if (f.status === "OK") {
        host.append(metricTable(`Statement metrics — ${f.reporting_period_label || f.reporting_period || ""}`, f.metrics, {}, null));
        host.append(kvTable([
          ["Sector", f.sector], ["Company", f.company_name],
          ["Published dates", Array.isArray(f.published_dates) ? `${f.published_dates.length} dates, latest ${f.published_dates[f.published_dates.length - 1] || "—"}` : f.published_dates],
          ["Fetched at (acquisition)", f.fetched_at],
          ["Available at", f.available_at],
          ["Source sha256", f.source_sha256],
          ["Parser", f.parser_version], ["Finality", f.finality_status],
          ["Validation", f.source_validation_status], ["Coverage", f.coverage],
        ]));
      } else {
        host.append(kvTable([["Fundamentals", fmt(f)]]));
      }

      const v = d.valuation || {};
      if (v.status === "OK") {
        host.append(metricTable("Valuation multiples & growth", v.metrics, v.unavailable, v.metric_kind));
        host.append(kvTable([
          ["Valuation status", v.valuation_status],
          ["Methodology", v.methodology],
          ["Basis", v.valuation_multiple_basis],
          ["Price input", v.inputs && v.inputs.price !== undefined ? `${v.inputs.price} @ ${v.inputs.price_date || "?"}` : "unavailable"],
          ["Price evidence tier", v.inputs && v.inputs.price_evidence_tier],
          ["Identity", v.inputs && v.inputs.identity ? `${v.inputs.identity.isin || "?"} ${v.inputs.identity.instrument_type || ""}` : "unavailable"],
          ["Identity status", v.inputs && v.inputs.security_identity_status],
          ["Coverage", v.completeness && v.completeness.coverage],
          ["Partial", v.completeness && v.completeness.partial],
          ["Published at", v.timestamps && v.timestamps.published_at],
          ["Acquired at", v.timestamps && v.timestamps.acquired_at],
          ["Decision at", v.timestamps && v.timestamps.decision_at],
          ["Authentication", v.authentication && v.authentication.binding ? `authenticated=${v.authentication.binding.authenticated} checks=${v.authentication.binding.checks_performed}` : "unavailable"],
        ]));
      } else {
        host.append(kvTable([["Valuation", fmt(v)]]));
      }

      const q = d.quarantine || {};
      host.append(kvTable([
        ["Quarantined metrics (this symbol)", q.quarantined_metrics],
        ["Prior-period conflicts (this symbol)", q.prior_conflicts],
        ["Dataset quarantined total", q.dataset ? q.dataset.quarantined_metrics_total : "unavailable"],
        ["Dataset prior conflicts total", q.dataset ? q.dataset.prior_conflicts_total : "unavailable"],
      ]));
      status.textContent = `Loaded ${sym} — research-only; unavailable values show reasons, quarantined evidence is never verified.`;
    } catch (e) {
      status.textContent = `UNKNOWN — financial overview unavailable (${e.message}).`;
      host.replaceChildren();
    }
  }

  if (runBtn) runBtn.addEventListener("click", load);
  if (symInput) symInput.addEventListener("keydown", (e) => { if (e.key === "Enter") load(); });

  // populate symbol dropdown from /v1/research/financial-symbols
  try {
    const r = await fetch("/v1/research/financial-symbols", { cache: "no-store", signal: AbortSignal.timeout(15000) });
    if (r.ok) {
      const d = await r.json();
      const list = el("financial-symbol-list");
      if (list && Array.isArray(d.symbols)) {
        const cap = document.createElement("p");
        cap.className = "eyebrow";
        cap.textContent = `${d.symbol_count} symbols with fundamentals/valuation evidence (read-only)`;
        list.append(cap);
        const grid = document.createElement("div");
        grid.className = "symbols";
        for (const s of d.symbols.slice(0, 300)) {
          const b = document.createElement("button");
          b.type = "button"; b.textContent = s.symbol;
          b.title = `review=${s.review_status || "none"} quarantined=${s.quarantined_metrics}`;
          b.addEventListener("click", () => { if (symInput) symInput.value = s.symbol; load(); });
          grid.append(b);
        }
        list.append(grid);
      }
    }
  } catch (e) { /* symbol list is optional enhancement */ }
})();
