"use strict";
(() => {
  const root = document.getElementById("stock-detail-tabs");
  const panel = document.getElementById("stock-detail-tab-panel");
  const selectionStatus = document.getElementById("stock-detail-selection-status");
  if (!root || !panel || !selectionStatus) return;

  const tabs = [...root.querySelectorAll('[role="tab"][data-stock-tab]')];
  const definitions = {
    overview: {
      title: "Selected-stock overview",
      target: "#stock-overview-title",
      label: "Open daily OHLC and the observed 52-week range"
    },
    chart: {
      title: "Historical chart",
      target: "#price-chart",
      label: "Open the historical chart"
    },
    fundamental: {
      title: "Fundamental analysis",
      target: null,
      label: null
    },
    technical: {
      title: "Technical analysis",
      target: "#chart-indicator-status",
      label: "Open indicator controls and technical studies"
    },
    ai: {
      title: "AI analysis",
      target: "#scanner",
      label: "Open research scanner"
    },
    broker: {
      title: "Broker research",
      target: "#broker",
      label: "Open broker and floorsheet research"
    },
    news: {
      title: "Company news and announcements",
      target: "#company-news",
      label: "Open company headlines"
    }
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
    const strong = element("strong", label + ": ");
    const span = element("span", value || "UNKNOWN");
    row.append(strong, span);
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
      panel.append(element("p", "Select a symbol from the equity search to open its shared research context."));
      return;
    }
    panel.append(element("p", "Selected symbol: " + selectedSymbol + ". All symbol-specific views use this shared selection."));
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
    if (key === "fundamental") {
      panel.append(element("p",
        "UNKNOWN — no verified, point-in-time issuer financial-report feed is connected to this view. P/E, EPS, book value and other ratios are not inferred or fabricated."));
      panel.append(element("p",
        "A ratio can appear here only after its reporting period, publication time, source provenance and numeric inputs pass the fundamental-evidence contract."));
      return;
    }
    if (key === "technical") {
      addLine("Indicator status", currentText("chart-indicator-status", "Load observed history to calculate indicators"));
      addLine("Support / resistance", currentText("chart-level-summary", "UNKNOWN"));
      addLink(definition.target, definition.label);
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
    if (key === "news") {
      addLine("Company headlines", currentText("sd-news-status", "Load company headlines for this symbol"));
      addLine("Market headlines", currentText("news-status", "Market news has not been checked"));
      addLink(definition.target, definition.label);
      addLink("#news", "Open market-wide news and publisher filters");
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
      ? "Selected stock: " + selectedSymbol + ". Selection is shared across chart, technical, broker, scanner and news views."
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

  document.addEventListener("nepse:symbol-open", event => updateSymbol(event.detail?.symbol));
  document.addEventListener("nepse-chart-data", event => updateSymbol(event.detail?.symbol));
  selectTab("overview");
  updateSymbol("");
})();
