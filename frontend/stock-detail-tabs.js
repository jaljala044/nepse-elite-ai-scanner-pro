"use strict";
(() => {
  const root = document.getElementById("stock-detail-tabs");
  const panel = document.getElementById("stock-detail-tab-panel");
  const selectionStatus = document.getElementById("stock-detail-selection-status");
  if (!root || !panel || !selectionStatus) return;

  const tabs = [...root.querySelectorAll('[role="tab"][data-stock-tab]')];
  const definitions = {
    overview: {title:"Selected-stock overview", target:"#stock-overview-title", label:"Open observed daily OHLC and the 52-week range"},
    chart: {title:"Historical chart", target:"#price-chart", label:"Open the historical chart"},
    ai: {title:"AI scanner", target:"#scanner", label:"Open research scanner"},
    financials: {title:"Financials", target:null, label:null},
    broker: {title:"Broker activity", target:"#broker", label:"Open broker activity research"},
    floorsheet: {title:"Floorsheet", target:"#actual-profile", label:"Open reviewed floorsheet profile"}
  };
  let selectedSymbol = "";
  let activeTab = "overview";

  function element(tag, value, className) {
    const node = document.createElement(tag);
    if (value !== undefined) node.textContent = String(value);
    if (className) node.className = className;
    return node;
  }
  function addLink(target, label) {
    if (!target) return;
    const link = element("a", label, "stock-detail-tab-link");
    link.href = target;
    panel.append(link);
  }
  function addLine(label, value) {
    const row = element("p", undefined, "stock-detail-metric");
    row.append(element("strong", label + ": "), element("span", value || "UNKNOWN"));
    panel.append(row);
  }
  function currentText(id, fallback = "UNKNOWN") {
    const node = document.getElementById(id);
    const value = node?.textContent?.trim();
    return value || fallback;
  }
  function renderContent(key) {
    const definition = definitions[key];
    panel.replaceChildren();
    panel.setAttribute("aria-labelledby", "stock-detail-tab-" + key);
    panel.dataset.activeView = key;
    panel.append(element("h3", definition.title));
    if (!selectedSymbol) {
      panel.append(element("p", "Select a symbol from the validated candidate equity search to open its shared research context."));
      return;
    }
    panel.append(element("p", "Selected symbol: " + selectedSymbol + ". Symbol-specific views use this shared selection."));
    if (key === "overview") {
      addLine("Latest session", currentText("stock-overview-date"));
      addLine("Open", currentText("stock-overview-open"));
      addLine("High", currentText("stock-overview-high"));
      addLine("Low", currentText("stock-overview-low"));
      addLine("Close", currentText("stock-overview-close"));
      addLine("Observed 52-week range", currentText("stock-range-values", "Unavailable until sufficient daily history is observed"));
      addLink(definition.target, definition.label);
      return;
    }
    if (key === "financials") {
      panel.append(element("p", "UNKNOWN — no verified, point-in-time issuer financial-report feed is connected to this view. P/E, EPS, book value and other ratios are not inferred or fabricated."));
      panel.append(element("p", "A financial value can appear only after its reporting period, publication time, source provenance, units and numeric inputs pass the financial-evidence contract."));
      return;
    }
    if (key === "ai") {
      panel.append(element("p", "AI analysis and production recommendations are disabled by owner policy. This tab does not create BUY/SELL signals."));
      addLink(definition.target, definition.label);
      return;
    }
    if (key === "broker") {
      addLine("Broker flow", currentText("broker-status", "Reviewed broker evidence is unavailable"));
      addLine("Broker context", currentText("broker-context-status", "No broker context evidence loaded"));
      addLink(definition.target, definition.label);
      return;
    }
    if (key === "floorsheet") {
      addLine("Floorsheet evidence", currentText("profile-status", "Reviewed transaction evidence is unavailable"));
      panel.append(element("p", "A zero-result response is not proof of zero market trades unless source coverage and validation are complete. Partial, empty and unavailable evidence remain distinct."));
      addLink(definition.target, definition.label);
      return;
    }
    panel.append(element("p", "Historical OHLCV is loaded from the selected symbol's observed daily history. Weekly and monthly views remain separate aggregates."));
    addLink(definition.target, definition.label);
  }
  function selectTab(key, focus = false) {
    if (!definitions[key]) return;
    activeTab = key;
    tabs.forEach(tab => {
      const selected = tab.dataset.stockTab === key;
      tab.setAttribute("aria-selected", selected ? "true" : "false");
      tab.tabIndex = selected ? 0 : -1;
      if (selected) tab.classList.add("is-active");
      else tab.classList.remove("is-active");
    });
    if (focus) tabs.find(tab => tab.dataset.stockTab === key)?.focus();
    renderContent(key);
  }
  function updateSymbol(value) {
    const symbol = String(value || "").trim().toUpperCase();
    selectedSymbol = /^[A-Z0-9._-]{1,20}$/.test(symbol) ? symbol : "";
    selectionStatus.textContent = selectedSymbol
      ? "Selected stock: " + selectedSymbol + ". Selection is shared across overview, chart, scanner, financials, broker activity and floorsheet views."
      : "No stock selected. Search for a symbol to open its research views.";
    renderContent(activeTab);
  }
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => selectTab(tab.dataset.stockTab));
    tab.addEventListener("keydown", event => {
      let next = null;
      if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
      else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = tabs.length - 1;
      if (next === null) return;
      event.preventDefault();
      selectTab(tabs[next].dataset.stockTab, true);
    });
  });
  // The shell emits this event only after /v1/universe validation and allowlist checks.
  document.addEventListener("nepse:symbol-open", event => updateSymbol(event.detail?.symbol));
  selectTab("overview");
  updateSymbol("");
})();
