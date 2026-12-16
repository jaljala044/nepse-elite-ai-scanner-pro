"use strict";

(() => {
  const element = id => document.getElementById(id);
  const setStatus = message => { element("scan-status").textContent = message; };
  const bucketLabels = {
    research_only: "Research only",
    unknown_results: "Unknown evidence",
    out_of_scope: "Out of scope",
    universe_unavailable: "Universe unavailable"
  };

  let results = null;
  let generation = 0;
  let activeScan;

  function node(tag, label) {
    const item = document.createElement(tag);
    if (label !== undefined) item.textContent = String(label);
    return item;
  }

  const HORIZONS = [
    ["t_plus_2", "T+2"],
    ["swing", "Swing"],
    ["positional", "Positional"],
    ["investment", "Investment"]
  ];

  // A missing horizon is unavailable; never substitute another horizon's action.
  function horizonAction(result, key) {
    const source = result.horizon_actions && typeof result.horizon_actions === "object"
      ? result.horizon_actions
      : result.horizons && typeof result.horizons === "object" ? result.horizons : null;
    const value = source ? source[key] : undefined;
    if (typeof value === "string" && value.trim()) return value;
    if (value && typeof value === "object") {
      if (typeof value.horizon_action === "string" && value.horizon_action.trim()) return value.horizon_action;
      if (typeof value.action === "string" && value.action.trim()) return value.action;
      if (value.status === "withheld") return "UNKNOWN";
    }
    return "Unavailable";
  }

  function renderDetail(result) {
    const host = element("scan-detail");
    const title = node("h3", result.symbol + " evidence");
    title.tabIndex = -1;
    const reasons = Array.isArray(result.eligibility?.reasons) ? result.eligibility.reasons : [];
    const entries = {
      "Evidence status": result.data_status || result.status || "Unknown",
      "Eligibility": result.eligibility?.eligible === true ? "Reviewed for research" : "Not verified",
      "Reasons": reasons.join("; ") || "None reported",
      "Structure": result.market_structure?.status || "Unavailable",
      "Bias": result.market_structure?.bias || "Unavailable",
      "IDPAT": result.idpat_v3?.status || "Unavailable",
      "SMC confluence": result.smc_confluence?.status || "Unavailable",
      "Weekly bias": result.structure_timeframes?.weekly_bias || "Unavailable",
      ...Object.fromEntries(HORIZONS.map(([key, label]) => [label + " action", horizonAction(result, key)]))
    };
    const details = node("dl");
    for (const [key, value] of Object.entries(entries)) {
      details.append(node("dt", key), node("dd", value));
    }
    host.replaceChildren(title, details, node("h4", "Recent reviewed structural events"));
    const events = result.eligibility?.eligible === true && Array.isArray(result.market_structure?.events)
      ? result.market_structure.events.filter(event => Array.isArray(event?.evidence) && event.evidence.length)
      : [];
    if (events.length) {
      const list = node("ul");
      for (const event of events.slice(-15).reverse()) {
        list.append(node("li", [event.date, event.type, event.direction || event.side, event.level].filter(value => value != null).join(" ")));
      }
      host.append(list);
    } else {
      host.append(node("p", "No reviewed structural events available."));
    }
    title.focus();
  }

  function renderResults() {
    const host = element("scan-results");
    host.replaceChildren();
    element("scan-detail").replaceChildren();
    if (results === null) return;

    const counts = new Map(Object.keys(bucketLabels).map(key => [key, 0]));
    for (const row of results) {
      if (counts.has(row.result_bucket)) counts.set(row.result_bucket, counts.get(row.result_bucket) + 1);
    }
    const summary = node("dl");
    summary.className = "scan-summary";
    for (const [key, label] of Object.entries(bucketLabels)) {
      const card = node("div");
      card.append(node("dt", label), node("dd", counts.get(key)));
      summary.append(card);
    }
    const classifiedCount = [...counts.values()].reduce((total, count) => total + count, 0);
    if (results.length > classifiedCount) {
      const card = node("div");
      card.append(node("dt", "Unclassified"), node("dd", results.length - classifiedCount));
      summary.append(card);
    }
    host.append(summary);

    const filter = element("scan-filter").value;
    const visibleRows = filter === "all" ? results : results.filter(row => row.result_bucket === filter);
    if (!visibleRows.length) {
      host.append(node("p", results.length ? "No results in this category." : "No symbols were returned for this scan."));
      return;
    }

    const table = node("table");
    table.className = "scan-table";
    table.createCaption().textContent = visibleRows.length + " of " + results.length + " symbols";
    const head = table.createTHead().insertRow();
    for (const label of ["Symbol", "Category", "Evidence", "Structure", "T+2 action", "Swing action", "Positional action", "Investment action", "Details"]) {
      const header = node("th", label);
      header.scope = "col";
      head.append(header);
    }
    const body = table.createTBody();
    for (const result of visibleRows) {
      const row = body.insertRow();
      const symbol = node("th", result.symbol);
      symbol.scope = "row";
      row.append(symbol);
      row.append(
        node("td", Object.hasOwn(bucketLabels, result.result_bucket) ? bucketLabels[result.result_bucket] : "Unclassified"),
        node("td", result.data_status || result.status || "Unknown"),
        node("td", result.market_structure?.bias || "Unavailable"),
        ...HORIZONS.map(([key]) => node("td", horizonAction(result, key)))
      );
      const details = node("td");
      const inspect = node("button", "Inspect");
      inspect.type = "button";
      inspect.setAttribute("aria-label", "Inspect " + result.symbol + " evidence");
      inspect.addEventListener("click", () => renderDetail(result));
      details.append(inspect);
      row.append(details);
    }
    host.append(table);
  }

  function setBusy(busy) {
    element("scan-results").setAttribute("aria-busy", String(busy));
    element("scan-run").disabled = busy;
  }

  function invalidate() {
    activeScan?.abort();
    activeScan = undefined;
    setBusy(false);
    generation++;
    results = null;
    renderResults();
    setStatus("Inputs changed. Run scan again.");
  }

  async function scan() {
    if (element("scan-run").disabled) return;
    const current = ++generation;
    results = null;
    renderResults();
    const symbols = [...new Set(element("scan-symbols").value.split(",").map(s => s.trim().toUpperCase()).filter(Boolean))];
    if (symbols.length > 300 || symbols.some(symbol => !/^[A-Z0-9]{1,20}$/.test(symbol))) {
      setStatus("Enter up to 300 comma-separated symbols using letters and numbers.");
      return;
    }
    const controller = new AbortController();
    activeScan = controller;
    setBusy(true);
    setStatus("Checking research evidence…");
    try {
      const response = await fetch("/v1/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbols: symbols.length ? symbols : null, as_of: element("scan-date").value || null }),
        cache: "no-store",
        credentials: "same-origin",
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(60000)])
      });
      if (!response.ok) throw Error("HTTP " + response.status);
      let data;
      try {
        data = await response.json();
      } catch (error) {
        if (error instanceof SyntaxError) throw Error("Unexpected scanner response");
        throw error;
      }
      if (current !== generation) return;
      if (data?.mode !== "research_only" || !Array.isArray(data.results) ||
          data.results.some(row => typeof row?.symbol !== "string" || !/^[A-Z0-9]{1,20}$/.test(row.symbol))) {
        throw Error("Unexpected scanner response");
      }
      results = data.results;
      element("scan-filter").value = "all";
      renderResults();
      setStatus("Scan complete. Rankings and recommendations are disabled.");
    } catch (error) {
      if (current !== generation) return;
      results = null;
      renderResults();
      setStatus(error.name === "TimeoutError"
        ? "Scan timed out. Run scan again."
        : "Scan unavailable. " + error.message);
    } finally {
      if (current === generation) {
        activeScan = undefined;
        setBusy(false);
      }
    }
  }

  element("scan-filter").addEventListener("change", renderResults);
  const strategyMode = element("strategy-mode");
  if (strategyMode) strategyMode.addEventListener("change", renderResults);
  for (const id of ["scan-symbols", "scan-date"]) element(id).addEventListener("input", invalidate);
  document.addEventListener("nepse:symbol-open", invalidate);
  element("scan-symbols").addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.isComposing && !event.repeat) {
      event.preventDefault();
      scan();
    }
  });
  element("scan-run").addEventListener("click", scan);
})();
