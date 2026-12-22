"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const state = { portfolios: [], activeId: "", generation: 0, authEpoch: 0, saving: false, pendingTrade: null };
  const money = value => window.NepsePortfolioFormat.money(value);
  const allocation = positions => window.NepsePortfolioAllocation.allocation(positions);
  const node = (tag, value, className) => {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = String(value);
    if (className) el.className = className;
    return el;
  };
  async function request(path, method = "GET", payload) {
    const epoch = state.authEpoch;
    const headers = { "Accept": "application/json" };
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    const response = await fetch(path, {
      method, cache: "no-store", credentials: "same-origin",
      headers, body: payload === undefined ? undefined : JSON.stringify(payload),
      signal: AbortSignal.timeout(12000)
    });
    if (epoch !== state.authEpoch) {
      // The session changed while this request was in flight. Its payload may
      // belong to the previous identity, so it must never reach the DOM.
      throw new Error("Private session changed. Reload the private view.");
    }
    if (response.status === 401 || response.status === 403) {
      invalidatePrivateState();
      throw new Error("Private session unavailable. Sign in through the configured account gateway.");
    }
    if (!response.ok) throw new Error("Portfolio API unavailable (HTTP " + response.status + ").");
    return response.status === 204 ? null : response.json();
  }
  function table(host, headings, rows, emptyText) {
    host.replaceChildren();
    if (!rows.length) {
      host.append(node("p", emptyText, "portfolio-empty"));
      return;
    }
    const wrapper = node("div", undefined, "portfolio-table-wrap");
    const t = node("table");
    const thead = t.createTHead().insertRow();
    for (const heading of headings) thead.append(node("th", heading));
    const tbody = t.createTBody();
    for (const values of rows) {
      const tr = tbody.insertRow();
      for (const value of values) tr.append(node("td", value));
    }
    wrapper.append(t);
    host.append(wrapper);
  }
  function setStatus(value) { byId("portfolio-status").textContent = value; }
  function invalidatePrivateState() {
    // Bump both counters so every response already in flight is discarded and
    // any later render is dropped, then wipe whatever the DOM still shows.
    state.authEpoch++;
    state.generation++;
    state.portfolios = [];
    state.activeId = "";
    state.pendingTrade = null;
    renderPortfolioOptions();
    byId("portfolio-create").hidden = true;
    clearPortfolioView();
    setStatus("Private session unavailable. Sign in through the configured account gateway.");
  }
  function clearPortfolioView() {
    byId("portfolio-edit").hidden = true;
    byId("portfolio-entry").hidden = true;
    byId("portfolio-edit-name").value = "";
    byId("portfolio-name").textContent = "No portfolio selected";
    byId("portfolio-valuation-note").textContent =
      "Market value and unrealized P&L remain UNKNOWN until eligible timestamped price evidence is connected.";
    for (const id of ["portfolio-positions", "portfolio-allocation", "portfolio-transactions", "portfolio-preferences", "portfolio-dashboard", "portfolio-alerts", "portfolio-notify-list"]) {
      byId(id).replaceChildren();
    }
  }
  function renderPortfolioOptions() {
    const select = byId("portfolio-select");
    select.replaceChildren();
    for (const p of state.portfolios) {
      const option = node("option", p.name);
      option.value = p.id;
      select.append(option);
    }
    select.value = state.activeId;
    byId("portfolio-name").textContent = state.portfolios.find(p => p.id === state.activeId)?.name || "No portfolio selected";
  }
  async function loadPortfolio(id, generation) {
    const [detail, positions, transactions, preferences, dashboard, alerts, notifyPrefs] = await Promise.all([
      request("/v1/portfolios/" + encodeURIComponent(id)),
      request("/v1/portfolios/" + encodeURIComponent(id) + "/positions"),
      request("/v1/portfolios/" + encodeURIComponent(id) + "/transactions"),
      request("/v1/portfolios/" + encodeURIComponent(id) + "/preferences"),
      request("/v1/portfolios/" + encodeURIComponent(id) + "/dashboard"),
      request("/v1/portfolios/" + encodeURIComponent(id) + "/alerts"),
      request("/v1/portfolios/" + encodeURIComponent(id) + "/notification-preferences")
    ]);
    if (generation !== state.generation) return false;
    byId("portfolio-name").textContent = detail.name || "Private portfolio";
    byId("portfolio-edit-name").value = detail.name || "";
    byId("portfolio-edit").hidden = false;
    byId("portfolio-entry").hidden = false;
    const positionRows = (positions.positions || []).map(p => [
      p.symbol, p.quantity, money(p.average_cost), money(p.cost_basis),
      money(p.realized_pnl), "UNKNOWN", "UNKNOWN", String(p.valuation_status || "UNKNOWN").replaceAll("_", " "),
      String(p.corporate_action_status || "UNKNOWN").replaceAll("_", " ")
    ]);
    table(byId("portfolio-positions"),
      ["Symbol", "Quantity", "Average cost", "Cost basis", "Realized P&L", "Market value", "Unrealized P&L", "Valuation", "Corporate-action adjustment"],
      positionRows, "No recorded positions in this portfolio.");
    const allocationRows = allocation(positions.positions || []);
    table(byId("portfolio-allocation"),
      ["Symbol", "Ledger cost basis", "Share of recorded cost basis"],
      allocationRows === null ? [] : allocationRows.map(item => [item.symbol, money(item.cost_basis), window.NepsePortfolioAllocation.percent(item.share_bps)]),
      allocationRows === null ? "Allocation unavailable: one or more ledger cost-basis values failed validation." : "No positive recorded cost basis to allocate.");
    const transactionRows = (transactions.transactions || []).map(t => [
      t.trade_date, t.symbol, t.side, t.quantity, money(t.price), money(t.fees)
    ]);
    table(byId("portfolio-transactions"),
      ["Trade date", "Symbol", "Side", "Quantity", "Price", "Fees"],
      transactionRows, "No transactions recorded.");
    const preferenceRows = (preferences.preferences || []).map(p => [
      p.symbol, p.horizon, p.risk_preference, p.updated_at || p.created_at || "—"
    ]);
    table(byId("portfolio-preferences"),
      ["Symbol", "Investment horizon", "Risk preference", "Last updated"],
      preferenceRows, "No holding preferences recorded.");
    const totals = dashboard.totals || {};
    const concentration = dashboard.concentration || {};
    table(byId("portfolio-dashboard"),
      ["Metric", "Value"],
      [
        ["Positions", String(totals.position_count ?? "—")],
        ["Transactions", String(totals.transaction_count ?? "—")],
        ["Recorded cost basis", money(totals.cost_basis)],
        ["Realized P&L (ledger)", money(totals.realized_pnl)],
        ["Market value", totals.market_value == null
          ? (totals.partial_market_value == null ? "UNKNOWN" : "PARTIAL " + money(totals.partial_market_value))
          : money(totals.market_value)],
        ["Valuation status", String(totals.valuation_status || "UNKNOWN").replaceAll("_", " ")],
        ["Valuation coverage", String(totals.valuation_coverage ?? "0/0") +
          (totals.missing_price_count ? " (" + totals.missing_price_count + " missing)" : "")],
        ["Top-1 cost-basis weight", concentration.top1_weight == null ? "—" : window.NepsePortfolioAllocation.percent(Math.round(Number(concentration.top1_weight) * 10000))],
        ["HHI (cost basis)", concentration.hhi == null ? "—" : String(concentration.hhi)],
        ["Concentration", String(concentration.concentration_label || "—").replaceAll("_", " ")]
      ], [], "Dashboard unavailable.");
    const alertRows = (alerts.alerts || []).map(a => [
      a.alert_type, a.symbol || "portfolio", a.state,
      a.last_fired_at || "never"
    ]);
    table(byId("portfolio-alerts"),
      ["Type", "Scope", "State", "Last fired"],
      alertRows, "No alerts defined.");
    const notifyRows = (notifyPrefs.preferences || []).map(p => [
      p.channel, p.destination, p.enabled ? "enabled" : "disabled",
      p.updated_at || p.created_at || "—"
    ]);
    table(byId("portfolio-notify-list"),
      ["Channel", "Destination", "State", "Updated"],
      notifyRows, "No notification preferences.");
    byId("portfolio-valuation-note").textContent =
      positions.valuation_note || "Market value and unrealized P&L remain UNKNOWN until eligible timestamped price evidence is connected.";
    setStatus("Private portfolio loaded. Data is held in page memory only; no browser storage or market-price inference is used.");
  }
  async function refresh() {
    const generation = ++state.generation;
    setStatus("Loading private portfolio data…");
    byId("portfolio-create").hidden = true;
    clearPortfolioView();
    try {
      const response = await request("/v1/portfolios");
      if (generation !== state.generation) return;
      byId("portfolio-create").hidden = false;
      state.portfolios = Array.isArray(response.portfolios) ? response.portfolios : [];
      if (!state.portfolios.length) {
        state.activeId = "";
        renderPortfolioOptions();
        clearPortfolioView();
        byId("portfolio-create").hidden = false;
        setStatus("No private portfolios found for this account.");
        return true;
      }
      if (!state.portfolios.some(p => p.id === state.activeId)) state.activeId = state.portfolios[0].id;
      renderPortfolioOptions();
      await loadPortfolio(state.activeId, generation);
      return generation === state.generation;
    } catch (error) {
      if (generation !== state.generation) return;
      byId("portfolio-create").hidden = true;
      state.portfolios = [];
      state.activeId = "";
      renderPortfolioOptions();
      clearPortfolioView();
      setStatus(error.message || "Private portfolio unavailable.");
      return false;
    }
  }
  async function save(operation) {
    if (state.saving) return;
    const epoch = state.authEpoch;
    state.saving = true;
    const controls = ["portfolio-select", "portfolio-refresh", "portfolio-create", "portfolio-edit", "portfolio-transaction", "portfolio-preference", "portfolio-alert-add", "portfolio-alert-eval", "portfolio-notify"];
    const disabled = controls.flatMap(id => {
      const control = byId(id);
      return control.tagName === "FORM" ? [...control.elements] : [control];
    });
    disabled.forEach(control => { control.disabled = true; });
    try {
      await operation();
      const refreshed = await refresh();
      return refreshed === true && epoch === state.authEpoch;
    } catch (error) {
      await refresh();
      setStatus(error.message || "Portfolio change could not be confirmed.");
    } finally {
      disabled.forEach(control => { control.disabled = false; });
      state.saving = false;
    }
  }
  async function saveName(event, create) {
    event.preventDefault();
    const input = byId(create ? "portfolio-create-name" : "portfolio-edit-name");
    const name = input.value.trim();
    if (!name || (!create && !state.activeId)) {
      setStatus("Enter a portfolio name.");
      return;
    }
    const path = create ? "/v1/portfolios" : "/v1/portfolios/" + encodeURIComponent(state.activeId);
    await save(async () => {
      const portfolio = await request(path, create ? "POST" : "PATCH", { name });
      state.activeId = portfolio.id;
      if (create) input.value = "";
    });
  }
  async function saveTransaction(event) {
    event.preventDefault();
    if (!state.activeId) { setStatus("Select a portfolio first."); return; }
    const symbol = byId("portfolio-tx-symbol").value.trim().toUpperCase();
    const side = byId("portfolio-tx-side").value;
    const quantity = byId("portfolio-tx-quantity").value;
    const price = byId("portfolio-tx-price").value;
    const trade_date = byId("portfolio-tx-date").value;
    const fees = byId("portfolio-tx-fees").value || "0";
    if (!/^[A-Z0-9]{1,20}$/.test(symbol) || !["BUY", "SELL"].includes(side) ||
        !(Number(quantity) > 0) || !(Number(price) > 0) || !/^\d{4}-\d{2}-\d{2}$/.test(trade_date) ||
        !(Number(fees) >= 0)) {
      setStatus("Enter a valid symbol, side, positive quantity, positive price, trade date and non-negative fees.");
      return;
    }
    const portfolioId = state.activeId;
    const trade = { symbol, side, quantity, price, fees, trade_date };
    const signature = JSON.stringify([portfolioId, trade]);
    await save(async () => {
      if (state.pendingTrade?.signature !== signature) {
        const key = globalThis.crypto?.randomUUID
          ? globalThis.crypto.randomUUID() : "web-" + Date.now() + "-" + Math.random().toString(36).slice(2);
        state.pendingTrade = { signature, key };
      }
      await request("/v1/portfolios/" + encodeURIComponent(portfolioId) + "/transactions",
        "POST", { ...trade, idempotency_key: state.pendingTrade.key });
      state.pendingTrade = null;
      byId("portfolio-tx-symbol").value = "";
      byId("portfolio-tx-quantity").value = "";
      byId("portfolio-tx-price").value = "";
      byId("portfolio-tx-date").value = "";
      byId("portfolio-tx-fees").value = "0";
    });
  }
  async function savePreference(event) {
    event.preventDefault();
    if (!state.activeId) { setStatus("Select a portfolio first."); return; }
    const symbol = byId("portfolio-pref-symbol").value.trim().toUpperCase();
    const horizon = byId("portfolio-pref-horizon").value;
    const risk_preference = byId("portfolio-pref-risk").value;
    if (!/^[A-Z0-9]{1,20}$/.test(symbol)) {
      setStatus("Enter a valid symbol.");
      return;
    }
    await save(async () => {
      await request("/v1/portfolios/" + encodeURIComponent(state.activeId) + "/preferences/" +
        encodeURIComponent(symbol), "PUT", { horizon, risk_preference });
      byId("portfolio-pref-symbol").value = "";
    });
  }
  byId("portfolio-create").addEventListener("submit", event => saveName(event, true));
  byId("portfolio-transaction").addEventListener("submit", saveTransaction);
  byId("portfolio-preference").addEventListener("submit", savePreference);
  byId("portfolio-edit").addEventListener("submit", event => saveName(event, false));
  byId("portfolio-delete").addEventListener("click", async () => {
    if (!state.activeId || state.saving || !window.confirm("Remove this portfolio from your list?")) return;
    const path = "/v1/portfolios/" + encodeURIComponent(state.activeId);
    await save(async () => {
      await request(path, "DELETE");
      state.activeId = "";
    });
  });
  async function saveNotification(event) {
    event.preventDefault();
    if (!state.activeId) { setStatus("Select a portfolio first."); return; }
    const channel = byId("portfolio-notify-channel").value;
    const destination = byId("portfolio-notify-destination").value.trim();
    const enabled = byId("portfolio-notify-enabled").checked;
    if (!destination) { setStatus("Enter a notification destination."); return; }
    await save(async () => {
      await request("/v1/portfolios/" + encodeURIComponent(state.activeId) +
        "/notification-preferences", "PUT",
        { channel, destination, enabled });
      byId("portfolio-notify-destination").value = "";
    });
  }
  byId("portfolio-notify").addEventListener("submit", saveNotification);
  byId("portfolio-refresh").addEventListener("click", refresh);
  byId("portfolio-alert-add").addEventListener("click", async () => {
    if (!state.activeId || state.saving) return;
    const alert_type = byId("portfolio-alert-type").value;
    const symbol = byId("portfolio-alert-symbol").value.trim().toUpperCase();
    const needsSymbol = ["concentration", "target", "stop_loss", "entry_zone", "breakout", "price"].includes(alert_type);
    if (needsSymbol && !/^[A-Z0-9]{1,20}$/.test(symbol)) {
      setStatus("Enter a valid symbol for this alert type.");
      return;
    }
    await save(async () => {
      await request("/v1/portfolios/" + encodeURIComponent(state.activeId) + "/alerts",
        "POST", { alert_type, symbol: needsSymbol ? symbol : null, params: {} });
    });
  });
  byId("portfolio-alert-eval").addEventListener("click", async () => {
    if (!state.activeId || state.saving) return;
    let result;
    const saved = await save(async () => {
      result = await request("/v1/portfolios/" + encodeURIComponent(state.activeId) +
        "/alerts/evaluate", "POST", {});
    });
    if (saved) {
      const triggered = (result.results || []).filter(r => r.status === "triggered");
      const unavailable = (result.results || []).filter(r => r.status === "unavailable").length;
      setStatus("Alert evaluation complete: " + triggered.length + " triggered, " +
        unavailable + " unavailable (insufficient verified evidence).");
    }
  });
  // Back/forward cache and identity changes: clear private values before the
  // page is snapshotted, and re-validate from scratch when it is restored.
  window.addEventListener("pagehide", () => { invalidatePrivateState(); });
  window.addEventListener("pageshow", event => {
    if (event.persisted) { invalidatePrivateState(); refresh(); }
  });
  byId("portfolio-select").addEventListener("change", async event => {
    state.activeId = event.target.value;
    const generation = ++state.generation;
    setStatus("Loading selected portfolio…");
    clearPortfolioView();
    try { await loadPortfolio(state.activeId, generation); }
    catch (error) {
      if (generation === state.generation) {
        clearPortfolioView();
        setStatus(error.message || "Portfolio unavailable.");
      }
    }
  });
  refresh();
})();
