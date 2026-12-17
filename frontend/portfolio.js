"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const state = { portfolios: [], activeId: "", generation: 0, transactionKey: "", keyCounter: 0 };
  const money = value => window.NepsePortfolioFormat.money(value);
  const allocation = positions => window.NepsePortfolioAllocation.allocation(positions);
  const node = (tag, value, className) => {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = String(value);
    if (className) el.className = className;
    return el;
  };
  function idempotencyKey() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    state.keyCounter += 1;
    return "portfolio-web-" + Date.now() + "-" + state.keyCounter;
  }
  async function request(path, { method = "GET", body } = {}) {
    const headers = { "Accept": "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const response = await fetch(path, {
      method, cache: "no-store", credentials: "same-origin", headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(12000)
    });
    if (response.status === 401 || response.status === 403) {
      const message = "Private session unavailable. Sign in through the configured account gateway.";
      clearPrivateState(message);
      setFormStatus(message, true);
      throw new Error(message);
    }
    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      const detail = typeof payload?.detail === "string" ? payload.detail : "";
      throw new Error(detail || "Portfolio API unavailable (HTTP " + response.status + ").");
    }
    if (response.status === 204) return null;
    return response.json();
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
  function percentageToBps(value) {
    if (typeof value !== "string" || !/^(?:0|[1-9]\d*)(?:\.\d{1,2})?$/.test(value.trim())) return null;
    const [whole, fraction = ""] = value.trim().split(".");
    const bps = Number(whole) * 100 + Number((fraction + "00").slice(0, 2));
    return Number.isSafeInteger(bps) && bps < 10000 ? bps : null;
  }
  function renderBreakEven(positions) {
    state.positions = Array.isArray(positions) ? positions : [];
    const select = byId("portfolio-breakeven-symbol");
    if (!select) return;
    const previous = select.value;
    select.replaceChildren();
    for (const position of state.positions.filter(p => Number(p.quantity) > 0)) {
      const option = node("option", position.symbol);
      option.value = position.symbol;
      select.append(option);
    }
    select.value = state.positions.some(p => p.symbol === previous && Number(p.quantity) > 0)
      ? previous : (select.options[0]?.value || "");
    updateBreakEven();
  }
  function updateBreakEven() {
    const output = byId("portfolio-breakeven-result");
    if (!output) return;
    const calculator = window.NepsePortfolioBreakEven;
    if (!calculator || typeof calculator.calculate !== "function") {
      output.textContent = "Scenario calculator unavailable. Private portfolio ledger data remains available.";
      return;
    }
    const symbol = byId("portfolio-breakeven-symbol").value;
    const position = state.positions.find(p => p.symbol === symbol && Number(p.quantity) > 0);
    if (!position) { output.textContent = "No open ledger position to calculate."; return; }
    const fee = percentageToBps(byId("portfolio-sell-fee-bps").value);
    const tax = percentageToBps(byId("portfolio-sell-tax-bps").value);
    const fixed = byId("portfolio-fixed-sell-fee").value.trim() || "0";
    const result = calculator.calculate({
      quantity: String(position.quantity), costBasis: String(position.cost_basis),
      sellFeeBps: fee, sellTaxBps: tax, fixedSellFee: fixed
    });
    output.textContent = result
      ? "Estimated break-even gross sale price: NPR " + result.breakEvenPrice + " per share. Ledger cost basis: NPR " + result.costBasis + ". User-entered assumptions only; not a tax or broker-fee determination."
      : "Scenario unavailable: enter valid non-negative rates (combined below 100%) and a fixed fee with at most two decimal places.";
  }
  function setStatus(value, error = false) {
    byId("portfolio-status").textContent = value;
    byId("portfolio-status").dataset.state = error ? "error" : "normal";
  }
  function setFormStatus(value, error = false) {
    byId("portfolio-form-status").textContent = value;
    byId("portfolio-form-status").dataset.state = error ? "error" : "normal";
  }
  function setBusy(form, busy) {
    for (const button of form.querySelectorAll('button[type="submit"]')) {
      button.disabled = busy;
    }
    form.setAttribute("aria-busy", busy ? "true" : "false");
  }
  function clearPortfolioView() {
    renderBreakEven([]);
    byId("portfolio-name").textContent = "No portfolio selected";
    byId("portfolio-valuation-note").textContent =
      "Market value and unrealized P&L remain UNKNOWN until eligible timestamped price evidence is connected.";
    for (const id of ["portfolio-positions", "portfolio-allocation", "portfolio-transactions", "portfolio-preferences"]) {
      byId(id).replaceChildren();
    }
  }
  function clearPrivateState(message) {
    // Invalidate every in-flight portfolio read before removing private data.
    state.generation += 1;
    state.portfolios = [];
    state.activeId = "";
    for (const id of [
      "portfolio-create-form", "portfolio-rename-form",
      "portfolio-transaction-form", "portfolio-preference-form"
    ]) byId(id).reset();
    byId("portfolio-tx-fees").value = "0";
    for (const id of ["portfolio-sell-fee-bps", "portfolio-sell-tax-bps", "portfolio-fixed-sell-fee"]) {
      if (byId(id)) byId(id).value = "0";
    }
    state.transactionKey = idempotencyKey();
    renderPortfolioOptions();
    clearPortfolioView();
    updateBreakEven();
    setStatus(message, true);
  }
  function renderPortfolioOptions() {
    const select = byId("portfolio-select");
    select.replaceChildren();
    if (!state.portfolios.length) {
      const option = node("option", "No portfolios");
      option.value = "";
      select.append(option);
    }
    for (const p of state.portfolios) {
      const option = node("option", p.name);
      option.value = p.id;
      select.append(option);
    }
    select.value = state.activeId;
    const active = state.portfolios.find(p => p.id === state.activeId);
    byId("portfolio-name").textContent = active?.name || "No portfolio selected";
    byId("portfolio-management").hidden = !active;
    byId("portfolio-transaction-form").hidden = !active;
    byId("portfolio-preference-form").hidden = !active;
    byId("portfolio-rename-name").value = active?.name || "";
  }
  async function loadPortfolio(id, generation) {
    const encoded = encodeURIComponent(id);
    const [detail, positions, transactions, preferences] = await Promise.all([
      request("/v1/portfolios/" + encoded),
      request("/v1/portfolios/" + encoded + "/positions"),
      request("/v1/portfolios/" + encoded + "/transactions"),
      request("/v1/portfolios/" + encoded + "/preferences")
    ]);
    if (generation !== state.generation) return;
    if (!detail || !Array.isArray(positions.positions)
        || !Array.isArray(transactions.transactions)
        || !Array.isArray(preferences.preferences)) {
      throw new Error("Portfolio response did not match the expected API contract.");
    }
    byId("portfolio-name").textContent = detail.name || "Private portfolio";
    renderBreakEven(positions.positions);
    const positionRows = positions.positions.map(p => [
      p.symbol, p.quantity, money(p.average_cost), money(p.cost_basis),
      money(p.realized_pnl), "UNKNOWN", "UNKNOWN",
      String(p.valuation_status || "UNKNOWN").replaceAll("_", " "),
      String(p.corporate_action_status || "UNKNOWN").replaceAll("_", " ")
    ]);
    table(byId("portfolio-positions"),
      ["Symbol", "Quantity", "Average cost", "Cost basis", "Realized P&L", "Market value", "Unrealized P&L", "Valuation", "Corporate-action adjustment"],
      positionRows, "No recorded positions in this portfolio.");
    const allocationRows = allocation(positions.positions);
    table(byId("portfolio-allocation"),
      ["Symbol", "Ledger cost basis", "Share of recorded cost basis"],
      allocationRows === null ? [] : allocationRows.map(item => [
        item.symbol, money(item.cost_basis),
        window.NepsePortfolioAllocation.percent(item.share_bps)
      ]),
      allocationRows === null
        ? "Allocation unavailable: one or more ledger cost-basis values failed validation."
        : "No positive recorded cost basis to allocate.");
    const transactionRows = transactions.transactions.map(t => [
      t.trade_date, t.symbol, t.side, t.quantity, money(t.price), money(t.fees)
    ]);
    table(byId("portfolio-transactions"),
      ["Trade date", "Symbol", "Side", "Quantity", "Price", "Fees"],
      transactionRows, "No transactions recorded.");
    const preferenceRows = preferences.preferences.map(p => [
      p.symbol, p.horizon, p.risk_preference, p.updated_at || p.created_at || "—"
    ]);
    table(byId("portfolio-preferences"),
      ["Symbol", "Investment horizon", "Risk preference", "Last updated"],
      preferenceRows, "No holding preferences recorded.");
    byId("portfolio-valuation-note").textContent =
      positions.valuation_note || "Market value and unrealized P&L remain UNKNOWN until eligible timestamped price evidence is connected.";
    setStatus("Private portfolio loaded. Values are ledger-derived; market valuation remains UNKNOWN without eligible timestamped prices.");
  }
  async function refresh() {
    const generation = ++state.generation;
    setStatus("Loading private portfolio data…");
    clearPortfolioView();
    try {
      const response = await request("/v1/portfolios");
      if (generation !== state.generation) return;
      if (!Array.isArray(response.portfolios)) throw new Error("Portfolio list response is invalid.");
      state.portfolios = response.portfolios;
      if (!state.portfolios.some(p => p.id === state.activeId)) {
        state.activeId = state.portfolios[0]?.id || "";
      }
      renderPortfolioOptions();
      if (!state.activeId) {
        clearPortfolioView();
        setStatus("No private portfolios found for this account.");
        return;
      }
      await loadPortfolio(state.activeId, generation);
    } catch (error) {
      if (generation !== state.generation) return;
      state.portfolios = [];
      state.activeId = "";
      renderPortfolioOptions();
      clearPortfolioView();
      setStatus(error.message || "Private portfolio unavailable.", true);
    }
  }

  byId("portfolio-create-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const name = byId("portfolio-create-name").value.trim();
    if (!name || name.length > 100) {
      setFormStatus("Enter a portfolio name between 1 and 100 characters.", true);
      return;
    }
    setBusy(form, true);
    setFormStatus("Creating portfolio…");
    try {
      const created = await request("/v1/portfolios", { method: "POST", body: { name } });
      if (!created || typeof created.id !== "string") throw new Error("Portfolio creation response is invalid.");
      state.activeId = created.id;
      byId("portfolio-create-name").value = "";
      await refresh();
      setFormStatus("Portfolio created.");
    } catch (error) {
      setFormStatus(error.message || "Could not create portfolio.", true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-rename-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!state.activeId) return;
    const name = byId("portfolio-rename-name").value.trim();
    if (!name || name.length > 100) {
      setFormStatus("Enter a portfolio name between 1 and 100 characters.", true);
      return;
    }
    setBusy(form, true);
    try {
      await request("/v1/portfolios/" + encodeURIComponent(state.activeId),
        { method: "PATCH", body: { name } });
      await refresh();
      setFormStatus("Portfolio renamed.");
    } catch (error) {
      setFormStatus(error.message || "Could not rename portfolio.", true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-archive").addEventListener("click", async () => {
    if (!state.activeId) return;
    if (!window.confirm("Archive this portfolio from your account? Its transaction ledger is retained; this does not erase financial records.")) return;
    const id = state.activeId;
    byId("portfolio-archive").disabled = true;
    try {
      await request("/v1/portfolios/" + encodeURIComponent(id), { method: "DELETE" });
      state.activeId = "";
      await refresh();
      setFormStatus("Portfolio archived. Its ledger remains retained.");
    } catch (error) {
      setFormStatus(error.message || "Could not archive portfolio.", true);
    } finally {
      byId("portfolio-archive").disabled = false;
    }
  });

  byId("portfolio-transaction-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!state.activeId) return;
    const symbol = byId("portfolio-tx-symbol").value.trim().toUpperCase();
    const side = byId("portfolio-tx-side").value;
    const quantity = byId("portfolio-tx-quantity").value.trim();
    const price = byId("portfolio-tx-price").value.trim();
    const fees = byId("portfolio-tx-fees").value.trim() || "0";
    const trade_date = byId("portfolio-tx-date").value;
    const decimal = /^(?:0|[1-9]\d*)(?:\.\d+)?$/;
    const validDate = /^\d{4}-\d{2}-\d{2}$/.test(trade_date)
      && !Number.isNaN(Date.parse(trade_date + "T00:00:00Z"))
      && new Date(trade_date + "T00:00:00Z").toISOString().slice(0, 10) === trade_date;
    if (!/^[A-Z0-9]{1,20}$/.test(symbol) || !["BUY", "SELL"].includes(side)
        || !/^[1-9]\d*$/.test(quantity) || !decimal.test(price)
        || !decimal.test(fees) || !validDate
        || /^0(?:\.0+)?$/.test(price)) {
      setFormStatus("Check the symbol, BUY/SELL side, whole-share quantity, positive price, non-negative fees and actual trade date.", true);
      return;
    }
    setBusy(form, true);
    setFormStatus("Saving ledger transaction…");
    try {
      await request("/v1/portfolios/" + encodeURIComponent(state.activeId) + "/transactions", {
        method: "POST",
        body: {
          symbol, side, quantity, price, fees, trade_date,
          idempotency_key: state.transactionKey || (state.transactionKey = idempotencyKey())
        }
      });
      state.transactionKey = idempotencyKey();
      form.reset();
      byId("portfolio-tx-fees").value = "0";
      await refresh();
      setFormStatus("Transaction recorded. Ledger accounting has been refreshed.");
    } catch (error) {
      setFormStatus(error.message || "Could not record transaction. Retrying keeps the same idempotency key.", true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-preference-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!state.activeId) return;
    const symbol = byId("portfolio-pref-symbol").value.trim().toUpperCase();
    const horizon = byId("portfolio-pref-horizon").value;
    const risk_preference = byId("portfolio-pref-risk").value;
    if (!/^[A-Z0-9]{1,20}$/.test(symbol)) {
      setFormStatus("Enter a valid holding symbol before saving preferences.", true);
      return;
    }
    setBusy(form, true);
    try {
      await request("/v1/portfolios/" + encodeURIComponent(state.activeId)
        + "/preferences/" + encodeURIComponent(symbol), {
        method: "PUT", body: { horizon, risk_preference }
      });
      await refresh();
      setFormStatus("Holding preferences saved.");
    } catch (error) {
      setFormStatus(error.message || "Could not save holding preferences.", true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-refresh").addEventListener("click", refresh);
  byId("portfolio-select").addEventListener("change", async event => {
    state.activeId = event.target.value;
    const generation = ++state.generation;
    setStatus("Loading selected portfolio…");
    clearPortfolioView();
    renderPortfolioOptions();
    if (!state.activeId) return;
    try {
      await loadPortfolio(state.activeId, generation);
    } catch (error) {
      if (generation === state.generation) {
        clearPortfolioView();
        setStatus(error.message || "Portfolio unavailable.", true);
      }
    }
  });
  state.transactionKey = idempotencyKey();
  for (const id of ["portfolio-breakeven-symbol", "portfolio-sell-fee-bps", "portfolio-sell-tax-bps", "portfolio-fixed-sell-fee"]) {
    byId(id)?.addEventListener("input", updateBreakEven);
    byId(id)?.addEventListener("change", updateBreakEven);
  }
  refresh();
})();
