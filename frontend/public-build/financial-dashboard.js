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
      const dt = document.createElement("dt");
      const pretty = String(name).replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
      const currencyMetrics = new Set(["eps", "bvps", "net_profit", "total_equity",
        "paid_up_capital", "total_assets", "interest_bearing_debt",
        "total_liabilities", "operating_income", "operating_revenue"]);
      const percentMetrics = new Set(["roe", "roa", "earnings_yield",
        "earnings_growth", "revenue_growth", "eps_growth", "net_profit_growth"]);
      const unit = currencyMetrics.has(name) ? " (NPR)"
        : percentMetrics.has(name) ? " (%)"
        : /(^|_)(ratio|pe|pb)(_|$)/i.test(name) ? " (x)" : "";
      dt.textContent = pretty + unit + (kind && kind[name] ? ` (${kind[name]})` : "");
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

  let loadGeneration = 0;
  async function load() {
    const requestId = ++loadGeneration;
    const sym = (symInput && symInput.value || "").trim().toUpperCase();
    if (!sym) { status.textContent = "Enter a symbol (e.g. EBL)."; return; }
    status.textContent = `Loading ${sym}…`;
    try {
      const r = await fetch(`/v1/research/financial-overview?symbol=${encodeURIComponent(sym)}`, { cache: "no-store", signal: AbortSignal.timeout(15000) });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      if (requestId !== loadGeneration) return;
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
      if (requestId !== loadGeneration) return;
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

        const search = document.createElement("input");
        search.type = "search";
        search.id = "financial-symbol-filter";
        search.placeholder = "Filter symbols…";
        search.setAttribute("aria-label", "Filter financial symbols");
        search.className = "financial-symbol-filter";
        list.append(search);

        const countNote = document.createElement("p");
        countNote.className = "eyebrow";
        countNote.id = "financial-symbol-count";
        list.append(countNote);

        const wrap = document.createElement("div");
        wrap.className = "financial-symbol-table-wrap";
        const table = document.createElement("table");
        table.className = "financial-symbol-table";
        const thead = table.createTHead();
        const hrow = thead.insertRow();
        const cols = [
          ["symbol", "Symbol"],
          ["review_status", "Review status"],
          ["quarantined_metrics", "Quarantined"],
          ["prior_conflicts", "Prior conflicts"]
        ];
        for (const [key, label] of cols) {
          const th = document.createElement("th");
          th.scope = "col";
          th.dataset.sort = key;
          th.setAttribute("aria-sort", "none");
          const sortButton = document.createElement("button");
          sortButton.type = "button";
          sortButton.textContent = label + " ⇅";
          sortButton.addEventListener("click", () => {
            if (sortKey === key) sortDir *= -1;
            else { sortKey = key; sortDir = key === "symbol" ? 1 : -1; }
            updateSortIndicators();
            render();
          });
          th.append(sortButton);
          hrow.append(th);
        }
        const tbody = table.createTBody();
        wrap.append(table);
        list.append(wrap);

        const rows = d.symbols.slice(0, 300).map(s => ({
          symbol: s.symbol || "",
          review_status: s.review_status || "none",
          quarantined_metrics: s.quarantined_metrics ?? 0,
          prior_conflicts: s.prior_conflicts ?? 0
        }));
        let sortKey = "symbol", sortDir = 1;
        const updateSortIndicators = () => {
          for (const th of hrow.children) {
            th.setAttribute("aria-sort", th.dataset.sort === sortKey
              ? (sortDir === 1 ? "ascending" : "descending") : "none");
          }
        };
        updateSortIndicators();
        const render = () => {
          const q = (search.value || "").trim().toUpperCase();
          const view = rows
            .filter(r => !q || r.symbol.includes(q) || String(r.review_status).toUpperCase().includes(q))
            .sort((a, b) => {
              const av = a[sortKey], bv = b[sortKey];
              const c = typeof av === "number" ? av - bv : String(av).localeCompare(String(bv));
              return c * sortDir;
            });
          countNote.textContent = `Showing ${view.length} of ${rows.length} symbols — click a column to sort.`;
          tbody.replaceChildren();
          for (const r of view) {
            const tr = document.createElement("tr");
            const tdSym = document.createElement("td");
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "financial-symbol-link";
            btn.textContent = r.symbol;
            btn.title = `review=${r.review_status} quarantined=${r.quarantined_metrics} prior_conflicts=${r.prior_conflicts}`;
            btn.addEventListener("click", () => { if (symInput) symInput.value = r.symbol; load(); });
            tdSym.append(btn);
            tr.append(tdSym);
            for (const key of ["review_status", "quarantined_metrics", "prior_conflicts"]) {
              const td = document.createElement("td");
              td.textContent = r[key];
              if (key !== "review_status") td.className = "num";
              tr.append(td);
            }
            tbody.append(tr);
          }
        };
        search.addEventListener("input", render);
        render();
      }
    }
  } catch (e) { /* symbol list is optional enhancement */ }
})();
