"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const PENDING_TRANSACTION_STORAGE_KEY = "nepse.portfolio.pending-transaction.v1";
  function readPendingTransactions() {
    try {
      const raw = window.sessionStorage.getItem(PENDING_TRANSACTION_STORAGE_KEY);
      if (raw === null) return {};
      const value = JSON.parse(raw);
      const validLegacy = candidate => candidate && typeof candidate.key === "string"
        && candidate.key.length >= 1 && candidate.key.length <= 200
        && typeof candidate.portfolio_id === "string"
        && candidate.portfolio_id.length >= 1 && candidate.portfolio_id.length <= 128;
      // Keep a valid v1 key isolated until the authenticated owner lookup proves
      // which account owns it; never bind it to whichever account logs in next.
      if (value && value.version === undefined && validLegacy(value)
          && Object.keys(value).sort().join(",") === "key,portfolio_id") {
        return { __legacy_pending: { key: value.key, portfolio_id: value.portfolio_id, legacy: true } };
      }
      if (!value || value.version !== 2 || !value.entries
          || typeof value.entries !== "object" || Array.isArray(value.entries)) {
        return { __legacy_or_invalid: { invalid: true } };
      }
      const entries = {};
      for (const [scope, pending] of Object.entries(value.entries)) {
        if (!/^[0-9a-f]{64}$/.test(scope) || !pending
            || pending.account_scope !== scope
            || typeof pending.key !== "string" || pending.key.length < 1 || pending.key.length > 200
            || typeof pending.portfolio_id !== "string" || pending.portfolio_id.length < 1
            || pending.portfolio_id.length > 128) {
          return { __legacy_or_invalid: { invalid: true } };
        }
        entries[scope] = pending;
      }
      if (value.legacy !== undefined) {
        if (!validLegacy(value.legacy)
            || Object.keys(value.legacy).sort().join(",") !== "key,portfolio_id") {
          return { __legacy_or_invalid: { invalid: true } };
        }
        entries.__legacy_pending = { key: value.legacy.key,
          portfolio_id: value.legacy.portfolio_id, legacy: true };
      }
      return entries;
    } catch (_) { return { __legacy_or_invalid: { invalid: true } }; }
  }
  function persistPendingTransactions(entries) {
    const nextEntries = { ...entries };
    const legacy = nextEntries.__legacy_pending;
    delete nextEntries.__legacy_pending;
    if (!Object.keys(nextEntries).length && !legacy) {
      window.sessionStorage.removeItem(PENDING_TRANSACTION_STORAGE_KEY);
      return {};
    }
    const stored = { version: 2, entries: nextEntries };
    if (legacy) stored.legacy = { key: legacy.key, portfolio_id: legacy.portfolio_id };
    window.sessionStorage.setItem(PENDING_TRANSACTION_STORAGE_KEY, JSON.stringify(stored));
    return { ...nextEntries, ...(legacy ? { __legacy_pending: legacy } : {}) };
  }

  const state = {
    portfolios: [], positions: [], alerts: [], portfoliosLoaded: false, accountScope: "", legacyPendingIgnoredForScope: "",
    activeId: "", generation: 0, keyCounter: 0,
    transactionDraftPortfolioId: "", preferenceDraftPortfolioId: "", alertDraftPortfolioId: "",
    alertCreateAttempt: null,
    pendingTransactions: readPendingTransactions(), pendingTransaction: null,
    // Forced privacy cleanup must bypass the user-discard guard without
    // retiring the opaque key needed for authenticated reconciliation.
    forcePrivateReset: false,
    // Malformed or inaccessible persisted state is represented by { invalid: true } above.
    pendingTransactionStorageInvalid: false
  };

  const money = value => window.NepsePortfolioFormat.money(value);
  function canonicalDecimal(value) {
    const text = String(value).trim();
    const match = /^(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(text);
    if (!match) return null;
    const whole = match[1];
    const fraction = match[2] || "";
    const exponent = Number(match[3] || 0);
    if (!Number.isSafeInteger(exponent) || Math.abs(exponent) > 1000) return null;
    let digits = (whole + fraction).replace(/^0+/, "");
    if (!digits) return "0";
    let decimalPosition = whole.length + exponent;
    while (digits.endsWith("0")) digits = digits.slice(0, -1);
    decimalPosition -= (whole + fraction).length - (whole + fraction).replace(/^0+/, "").length;
    if (decimalPosition <= 0) return "0." + "0".repeat(-decimalPosition) + digits;
    if (decimalPosition >= digits.length) return digits + "0".repeat(decimalPosition - digits.length);
    return digits.slice(0, decimalPosition) + "." + digits.slice(decimalPosition);
  }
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
      const error = new Error(detail || "Portfolio API unavailable (HTTP " + response.status + ").");
      error.status = response.status;
      throw error;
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
    for (const control of form.querySelectorAll("button, input, select, textarea")) {
      control.disabled = busy;
    }
    form.setAttribute("aria-busy", busy ? "true" : "false");
  }
  function clearPortfolioView() {
    renderBreakEven([]);
    byId("portfolio-name").textContent = "No portfolio selected";
    byId("portfolio-valuation-note").textContent =
      "Market value and unrealized P&L remain UNKNOWN until eligible timestamped price evidence is connected.";
    for (const id of ["portfolio-positions", "portfolio-allocation", "portfolio-transactions", "portfolio-preferences", "portfolio-alert-rules"]) {
      byId(id).replaceChildren();
    }
    byId("portfolio-concentration").textContent =
      "Concentration is unavailable until positive recorded cost basis is present.";
    state.alerts = [];
    const archivedRules = byId("portfolio-archived-alert-rules");
    if (archivedRules) { archivedRules.replaceChildren(); archivedRules.hidden = true; }
    const archivedSelect = byId("portfolio-archived-alerts-select");
    if (archivedSelect) {
      archivedSelect.replaceChildren(node("option", "Load archived portfolios"));
      archivedSelect.disabled = true;
    }
    const alertStatus = byId("portfolio-alert-status");
    if (alertStatus) alertStatus.textContent = "";
  }
  function clearPrivateState(message) {
    // Invalidate every in-flight portfolio read before removing private data.
    // Authentication loss is a forced privacy boundary, not a user discard:
    // erase visible inputs even while retaining the pending retry identity.
    state.generation += 1;
    state.portfolios = [];
    state.portfoliosLoaded = false;
    state.activeId = "";
    state.forcePrivateReset = true;
    try {
      for (const id of [
        "portfolio-create-form", "portfolio-rename-form",
        "portfolio-transaction-form", "portfolio-preference-form",
        "portfolio-alert-form"
      ]) byId(id).reset();
    } finally {
      state.forcePrivateReset = false;
    }
    byId("portfolio-tx-fees").value = "0";
    for (const id of ["portfolio-sell-fee-bps", "portfolio-sell-tax-bps", "portfolio-fixed-sell-fee"]) {
      if (byId(id)) byId(id).value = "0";
    }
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
    byId("portfolio-alert-form").hidden = !active;
    byId("portfolio-rename-name").value = active?.name || "";
  }
  async function loadPortfolio(id, generation, expectedTransaction = null, expectedPreference = null) {
    const encoded = encodeURIComponent(id);
    const [detail, positions, transactions, preferences] = await Promise.all([
      request("/v1/portfolios/" + encoded),
      request("/v1/portfolios/" + encoded + "/positions"),
      request("/v1/portfolios/" + encoded + "/transactions"),
      request("/v1/portfolios/" + encoded + "/preferences")
    ]);
    if (generation !== state.generation) return false;
    let alerts;
    try {
      alerts = await request("/v1/portfolios/" + encoded + "/alerts");
    } catch (error) {
      // Alert configuration is an optional feature. Its outage must not hide
      // the user's ledger, positions or preferences. Authentication loss is
      // still a hard privacy boundary and invalidates this generation.
      if (generation !== state.generation) return false;
      alerts = { portfolio_id: id, unavailable: true, rules: [] };
    }
    if (generation !== state.generation) return false;
    if (!detail || detail.id !== id
        || positions.portfolio_id !== id
        || transactions.portfolio_id !== id
        || preferences.portfolio_id !== id
        || (!alerts.unavailable && (alerts.portfolio_id !== id
          || alerts.evaluation_status !== "disabled_until_verified_market_feed"
          || alerts.notification_delivery_enabled !== false
          || !Array.isArray(alerts.rules)))
        || !Array.isArray(positions.positions)
        || !Array.isArray(transactions.transactions)
        || !Array.isArray(preferences.preferences)) {
      throw new Error("Portfolio readback did not match the requested portfolio identity.");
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
    const concentration = allocationRows === null
      ? null : window.NepsePortfolioAllocation.concentration(allocationRows);
    const concentrationStatus = byId("portfolio-concentration");
    if (concentrationStatus) {
      if (allocationRows === null) {
        concentrationStatus.textContent = "Concentration unavailable: ledger cost-basis validation failed.";
      } else if (allocationRows.length === 0) {
        concentrationStatus.textContent = "No positive recorded cost basis is available to calculate concentration.";
      } else if (!concentration) {
        concentrationStatus.textContent = "Concentration unavailable: allocation-share validation failed.";
      } else {
        concentrationStatus.textContent =
          "Largest holding: " + concentration.largest_symbol + " (" +
          window.NepsePortfolioAllocation.percent(concentration.largest_share_bps) +
          "). Concentration index (HHI): " + concentration.hhi_bps.toLocaleString("en-US") +
          " / 10,000. Effective number of equally sized holdings: " +
          window.NepsePortfolioAllocation.effectivePositions(concentration.effective_positions_centi) +
          " across " + concentration.position_count + " positions.";
      }
    }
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
    state.alerts = alerts.unavailable ? [] : alerts.rules;
    renderAlertRules(state.alerts);
    byId("portfolio-alert-status").textContent = alerts.unavailable
      ? "Alert settings are temporarily unavailable. Your ledger and portfolio data loaded; saved alert rules were not changed."
      : "Stored rules only. Evaluation and notification delivery remain disabled.";
    byId("portfolio-valuation-note").textContent =
      positions.valuation_note || "Market value and unrealized P&L remain UNKNOWN until eligible timestamped price evidence is connected.";
    const transactionReadback = !expectedTransaction
      || (expectedTransaction.portfolio_id === id
        && transactions.transactions.some(item => item.id === expectedTransaction.id
        && item.portfolio_id === id
        && item.symbol === expectedTransaction.symbol
        && item.side === expectedTransaction.side
        && item.quantity === expectedTransaction.quantity
        && item.price === expectedTransaction.price
        && item.fees === expectedTransaction.fees
        && item.trade_date === expectedTransaction.trade_date));
    const preferenceReadback = !expectedPreference
      || preferences.preferences.some(item => item.symbol === expectedPreference.symbol
        && item.horizon === expectedPreference.horizon
        && item.risk_preference === expectedPreference.risk_preference);
    setStatus("Private portfolio loaded. Values are ledger-derived; market valuation remains UNKNOWN without eligible timestamped prices.");
    return transactionReadback && preferenceReadback;
  }
  function alertTypeChanged() {
    const type = byId("portfolio-alert-type").value;
    byId("portfolio-alert-threshold-wrap").hidden = !["price_above", "price_below"].includes(type);
    byId("portfolio-alert-volume-wrap").hidden = type !== "volume_above";
    byId("portfolio-alert-indicator-wrap").hidden = type !== "indicator_cross";
    byId("portfolio-alert-period-wrap").hidden = type !== "indicator_cross";
    byId("portfolio-alert-direction-wrap").hidden = !["indicator_cross", "level_touch"].includes(type);
    byId("portfolio-alert-level-wrap").hidden = type !== "level_touch";
    byId("portfolio-alert-indicator-threshold-wrap").hidden = type !== "indicator_cross";
    const direction = byId("portfolio-alert-direction");
    const touchOption = direction.querySelector('option[value="touch"]');
    if (touchOption) { touchOption.hidden = type === "indicator_cross"; touchOption.disabled = type !== "level_touch"; }
    if (type === "level_touch") direction.value = "touch";
    else if (type === "indicator_cross" && direction.value === "touch") direction.value = "cross_above";
  }

  function renderAlertRules(rules) {
    const host = byId("portfolio-alert-rules");
    host.replaceChildren();
    if (!rules.length) {
      host.append(node("p", "No alert rules configured for this portfolio.", "portfolio-empty"));
      return;
    }
    for (const rule of rules) {
      const card = node("article", undefined, "portfolio-alert-rule");
      const title = node("strong", rule.symbol + " · " + rule.rule_type.replaceAll("_", " "));
      const config = node("p", JSON.stringify(rule.config));
      const stateLabel = node("label", undefined, "portfolio-alert-toggle");
      const toggle = node("input");
      toggle.type = "checkbox";
      toggle.checked = rule.enabled === true;
      toggle.setAttribute("aria-label", "Enable saved alert rule for " + rule.symbol);
      stateLabel.append(toggle, document.createTextNode(" Saved rule enabled"));
      const status = node("p", "Evaluation disabled; notifications disabled.", "portfolio-help");
      const remove = node("button", "Delete rule", "danger-button");
      remove.type = "button";
      toggle.addEventListener("change", async () => {
        const target = state.activeId;
        const generation = state.generation;
        toggle.disabled = true;
        try {
          const updated = await request("/v1/portfolios/" + encodeURIComponent(target)
            + "/alerts/" + encodeURIComponent(rule.id), {
            method: "PATCH", body: { enabled: toggle.checked }
          });
          if (updated.id !== rule.id || updated.portfolio_id !== target
              || updated.enabled !== toggle.checked) throw new Error("Alert rule update readback did not match.");
          if (state.activeId !== target || state.generation !== generation) return;
          const refreshed = await refresh(target);
          if (state.activeId !== target || state.generation !== generation + 1) return;
          if (!refreshed) {
            setFormStatus("Alert rule update was not confirmed by portfolio readback.", true);
            return;
          }
          setFormStatus("Alert rule preference saved. Evaluation and notification delivery remain disabled.");
        } catch (error) {
          if (state.activeId === target && state.generation === generation) {
            toggle.checked = rule.enabled === true;
            setFormStatus(error.message || "Could not update alert rule.", true);
          }
        } finally { toggle.disabled = false; }
      });
      remove.addEventListener("click", async () => {
        const target = state.activeId;
        const generation = state.generation;
        remove.disabled = true;
        try {
          await request("/v1/portfolios/" + encodeURIComponent(target)
            + "/alerts/" + encodeURIComponent(rule.id), { method: "DELETE" });
          if (state.activeId !== target || state.generation !== generation) return;
          const refreshed = await refresh(target);
          if (state.activeId !== target || state.generation !== generation + 1) return;
          if (!refreshed) {
            setFormStatus("Alert rule deletion was not confirmed by portfolio readback.", true);
            return;
          }
          setFormStatus("Alert rule deleted. No alert evaluation or notification was performed.");
        } catch (error) {
          if (state.activeId === target && state.generation === generation) {
            setFormStatus(error.message || "Could not delete alert rule.", true);
            remove.disabled = false;
          }
        }
      });
      card.append(title, config, stateLabel, status, remove);
      host.append(card);
    }
  }

  byId("portfolio-archived-alerts-load").addEventListener("click", async () => {
    const button = byId("portfolio-archived-alerts-load");
    const select = byId("portfolio-archived-alerts-select");
    const host = byId("portfolio-archived-alert-rules");
    const generation = state.generation;
    const accountScope = state.accountScope;
    button.disabled = true;
    try {
      const response = await request("/v1/portfolios/archived");
      if (generation !== state.generation || accountScope !== state.accountScope) return;
      if (!Array.isArray(response.portfolios)) throw new Error("Archived portfolio response is invalid.");
      select.replaceChildren(node("option", "Select an archived portfolio"));
      for (const portfolio of response.portfolios) {
        if (!portfolio || typeof portfolio.id !== "string" || typeof portfolio.name !== "string") continue;
        const option = node("option", portfolio.name);
        option.value = portfolio.id;
        select.append(option);
      }
      select.disabled = response.portfolios.length === 0;
      host.replaceChildren();
      host.hidden = true;
      setFormStatus(response.portfolios.length
        ? "Archived portfolios loaded. Select one to review and remove its saved alert rules."
        : "No archived portfolios have saved alert rules to clean up.");
    } catch (error) {
      if (generation === state.generation && accountScope === state.accountScope) {
        setFormStatus(error.message || "Could not load archived portfolios.", true);
      }
    } finally {
      button.disabled = false;
    }
  });
  byId("portfolio-archived-alerts-select").addEventListener("change", async event => {
    const portfolioId = event.currentTarget.value;
    const host = byId("portfolio-archived-alert-rules");
    const generation = state.generation;
    const accountScope = state.accountScope;
    host.replaceChildren();
    host.hidden = !portfolioId;
    if (!portfolioId) return;
    try {
      const response = await request("/v1/portfolios/" + encodeURIComponent(portfolioId) + "/alerts");
      if (generation !== state.generation || accountScope !== state.accountScope
          || byId("portfolio-archived-alerts-select").value !== portfolioId) return;
      if (response.portfolio_id !== portfolioId || !Array.isArray(response.rules)) {
        throw new Error("Archived alert readback did not match the selected portfolio.");
      }
      if (!response.rules.length) {
        host.append(node("p", "No saved alert rules remain for this archived portfolio.", "portfolio-empty"));
      }
      for (const rule of response.rules) {
        const card = node("article", undefined, "portfolio-alert-rule");
        card.append(node("strong", rule.symbol + " · " + rule.rule_type.replaceAll("_", " ")));
        card.append(node("p", JSON.stringify(rule.config)));
        card.append(node("p", "Archived rule; evaluation and notification delivery are disabled.", "portfolio-help"));
        const remove = node("button", "Delete archived alert rule", "danger-button");
        remove.type = "button";
        remove.addEventListener("click", async () => {
          remove.disabled = true;
          try {
            await request("/v1/portfolios/" + encodeURIComponent(portfolioId)
              + "/alerts/" + encodeURIComponent(rule.id), { method: "DELETE" });
            if (generation !== state.generation || accountScope !== state.accountScope
                || byId("portfolio-archived-alerts-select").value !== portfolioId) return;
            const latest = await request("/v1/portfolios/" + encodeURIComponent(portfolioId) + "/alerts");
            if (generation !== state.generation || accountScope !== state.accountScope
                || byId("portfolio-archived-alerts-select").value !== portfolioId) return;
            if (latest.portfolio_id !== portfolioId || latest.rules.some(item => item.id === rule.id)) {
              throw new Error("Archived alert deletion was not confirmed by readback.");
            }
            byId("portfolio-archived-alerts-select").dispatchEvent(new Event("change"));
            setFormStatus("Archived alert rule deleted. The immutable portfolio ledger was not changed.");
          } catch (error) {
            if (generation === state.generation && accountScope === state.accountScope) {
              setFormStatus(error.message || "Could not delete archived alert rule.", true);
              remove.disabled = false;
            }
          }
        });
        card.append(remove);
        host.append(card);
      }
    } catch (error) {
      if (generation === state.generation && accountScope === state.accountScope) {
        setFormStatus(error.message || "Could not load archived alert rules.", true);
      }
    }
  });
  byId("portfolio-alert-type").addEventListener("change", alertTypeChanged);
  byId("portfolio-alert-form").addEventListener("input", () => {
    if (!state.alertDraftPortfolioId) state.alertDraftPortfolioId = state.activeId;
  });
  byId("portfolio-alert-form").addEventListener("reset", () => {
    state.alertDraftPortfolioId = "";
    state.alertCreateAttempt = null;
    window.setTimeout(alertTypeChanged, 0);
  });
  byId("portfolio-alert-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const target = state.activeId;
    const generation = state.generation;
    const draftPortfolio = state.alertDraftPortfolioId || target;
    if (!target) {
      setFormStatus("Select a portfolio before saving an alert rule.", true);
      return;
    }
    if (draftPortfolio !== target) {
      setFormStatus("Portfolio selection changed after this alert draft began. Re-enter the alert rule for the selected portfolio.", true);
      return;
    }
    const symbol = byId("portfolio-alert-symbol").value.trim().toUpperCase();
    const type = byId("portfolio-alert-type").value;
    if (!/^[A-Z0-9]{1,20}$/.test(symbol)) {
      setFormStatus("Enter a valid holding symbol.", true);
      return;
    }
    let config;
    if (type === "price_above" || type === "price_below") {
      config = { threshold: byId("portfolio-alert-threshold").value.trim() };
    } else if (type === "volume_above") {
      config = { minimum_volume: byId("portfolio-alert-volume").value.trim() };
    } else if (type === "indicator_cross") {
      config = {
        indicator: byId("portfolio-alert-indicator").value,
        period: Number(byId("portfolio-alert-period").value),
        direction: byId("portfolio-alert-direction").value,
        threshold: byId("portfolio-alert-indicator-threshold").value.trim()
      };
    } else {
      config = {
        level: byId("portfolio-alert-level").value.trim(),
        direction: byId("portfolio-alert-direction").value
      };
    }
    const payload = { symbol, rule_type: type, config, enabled: byId("portfolio-alert-enabled").checked };
    const fingerprint = JSON.stringify({ portfolio_id: target, ...payload });
    if (!state.alertCreateAttempt || state.alertCreateAttempt.fingerprint !== fingerprint) {
      const random = globalThis.crypto?.getRandomValues;
      if (typeof random !== "function") {
        setFormStatus("This browser cannot create a safe retry token for alert rules.", true);
        return;
      }
      const bytes = new Uint8Array(32);
      random.call(globalThis.crypto, bytes);
      const key = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
      state.alertCreateAttempt = { fingerprint, key };
    }
    setBusy(form, true);
    try {
      const created = await request("/v1/portfolios/" + encodeURIComponent(target) + "/alerts", {
        method: "POST",
        body: { ...payload, idempotency_key: state.alertCreateAttempt.key }
      });
      if (created.portfolio_id !== target || created.symbol !== symbol
          || created.rule_type !== type || !created.id
          || created.evaluation_status !== "disabled_until_verified_market_feed"
          || created.notification_delivery_enabled !== false) {
        throw new Error("Alert rule acknowledgement did not match the requested portfolio and disabled evaluator contract.");
      }
      if (state.activeId !== target || state.generation !== generation) return;
      const refreshed = await refresh(target);
      if (state.activeId !== target || state.generation !== generation + 1) return;
      if (!refreshed || !state.alerts.some(rule => rule.id === created.id && rule.portfolio_id === target
          && rule.symbol === symbol && rule.rule_type === type)) {
        throw new Error("Alert rule was acknowledged but exact portfolio readback is not verified.");
      }
      state.alertCreateAttempt = null;
      form.reset();
      setFormStatus("Alert rule saved and verified. Evaluation and notification delivery remain disabled.");
    } catch (error) {
      if (state.activeId === target
          && (state.generation === generation || state.generation === generation + 1)) {
        setFormStatus(error.message || "Could not save alert rule.", true);
      }
    } finally { setBusy(form, false); }
  });
  alertTypeChanged();

  async function refresh(preferredPortfolioId = "", expectedTransaction = null, expectedPreference = null) {
    const generation = ++state.generation;
    setStatus("Loading private portfolio data…");
    clearPortfolioView();
    try {
      const response = await request("/v1/portfolios");
      if (generation !== state.generation) return;
      if (!Array.isArray(response.portfolios)) throw new Error("Portfolio list response is invalid.");
      if (typeof response.account_scope !== "string" || !/^[0-9a-f]{64}$/.test(response.account_scope)) {
        throw new Error("Portfolio account scope is invalid; pending writes remain isolated.");
      }
      state.accountScope = response.account_scope;
      const legacyPending = state.pendingTransactions.__legacy_pending;
      if (!legacyPending) state.legacyPendingIgnoredForScope = "";
      const useLegacyPending = legacyPending
        && state.legacyPendingIgnoredForScope !== state.accountScope;
      state.pendingTransaction = state.pendingTransactions[state.accountScope]
        || (useLegacyPending ? { ...legacyPending, account_scope: state.accountScope, legacy: true } : null);
      state.pendingTransactionStorageInvalid = Boolean(state.pendingTransactions.__legacy_or_invalid);
      if (state.pendingTransaction) state.activeId = state.pendingTransaction.portfolio_id;
      state.portfolios = response.portfolios;
      state.portfoliosLoaded = true;
      if (preferredPortfolioId) {
        if (!state.portfolios.some(p => p.id === preferredPortfolioId)) {
          // The requested target may have been archived in another tab while
          // a mutation was awaiting readback. Do not let another portfolio
          // satisfy that readback, but reconcile the visible selection and
          // finish the loading state against the current account list.
          state.activeId = state.portfolios.some(p => p.id === state.activeId)
            ? state.activeId : (state.portfolios[0]?.id || "");
          renderPortfolioOptions();
          clearPortfolioView();
          setStatus("The requested portfolio is no longer active. Select an available portfolio and retry the readback.", true);
          return false;
        }
        state.activeId = preferredPortfolioId;
      } else if (!state.portfolios.some(p => p.id === state.activeId)) {
        state.activeId = state.portfolios[0]?.id || "";
      }
      renderPortfolioOptions();
      if (!state.activeId) {
        clearPortfolioView();
        setStatus("No private portfolios found for this account.");
        return false;
      }
      return await loadPortfolio(state.activeId, generation, expectedTransaction, expectedPreference);
    } catch (error) {
      if (generation !== state.generation) return;
      state.portfolios = [];
      state.portfoliosLoaded = false;
      state.activeId = "";
      renderPortfolioOptions();
      clearPortfolioView();
      setStatus(error.message || "Private portfolio unavailable.", true);
      return false;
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
      if (await refresh(created.id)) setFormStatus("Portfolio created.");
      else setFormStatus("Portfolio was created; ledger readback is not yet verified. Refresh before relying on it.", true);
    } catch (error) {
      setFormStatus(error.message || "Could not create portfolio.", true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-rename-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const targetPortfolioId = state.activeId;
    if (!targetPortfolioId || (state.transactionDraftPortfolioId && state.transactionDraftPortfolioId !== targetPortfolioId)
        || (state.preferenceDraftPortfolioId && state.preferenceDraftPortfolioId !== targetPortfolioId)) {
      setFormStatus("Portfolio selection changed after this draft began. Re-enter the draft for the selected portfolio.", true);
      return;
    }
    const name = byId("portfolio-rename-name").value.trim();
    if (!name || name.length > 100) {
      setFormStatus("Enter a portfolio name between 1 and 100 characters.", true);
      return;
    }
    setBusy(form, true);
    try {
      await request("/v1/portfolios/" + encodeURIComponent(targetPortfolioId),
        { method: "PATCH", body: { name } });
      if (!await refresh(targetPortfolioId)) throw new Error("Rename acknowledged; exact portfolio readback is not yet verified.");
      setFormStatus("Portfolio renamed.");
    } catch (error) {
      setFormStatus(error.message || "Could not rename portfolio.", true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-archive").addEventListener("click", async () => {
    if (!state.activeId) return;
    if (state.pendingTransaction?.portfolio_id === state.activeId) {
      setFormStatus("This portfolio has a transaction awaiting reconciliation. Verify the transaction before archiving it.", true);
      return;
    }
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
    if (state.pendingTransaction?.invalid) {
      setFormStatus("A saved pending transaction key is unreadable. No new transaction can be submitted until this recovery state is resolved.", true);
      return;
    }
    const targetPortfolioId = state.transactionDraftPortfolioId || state.activeId;
    if (!targetPortfolioId || targetPortfolioId !== state.activeId) {
      setFormStatus("Portfolio selection changed after this transaction draft began. Re-enter the transaction for the selected portfolio.", true);
      return;
    }
    if (state.pendingTransactionStorageInvalid) {
      setFormStatus("pending transaction key is unreadable; storage is unavailable or malformed. No transaction will be submitted until the original retry identity is recovered or cleared through authenticated reconciliation.", true);
      return;
    }
    if (state.pendingTransaction && state.pendingTransaction.portfolio_id !== targetPortfolioId) {
      setFormStatus("An earlier transaction still needs reconciliation in another portfolio. Resolve it before starting a new transaction.", true);
      return;
    }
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
    let pending = null;
    const createdPendingIdentity = !state.pendingTransaction;
    try {
      pending = state.pendingTransaction || { key: idempotencyKey(), portfolio_id: targetPortfolioId };
      try {
        // Reconfirm persistence on every attempt. Never send a write with an
        // idempotency key that cannot survive a reload or uncertain response.
        const scopedPending = { key: pending.key, portfolio_id: pending.portfolio_id,
          account_scope: state.accountScope };
        const nextEntries = { ...state.pendingTransactions, [state.accountScope]: scopedPending };
        state.pendingTransactions = persistPendingTransactions(nextEntries);
        // Ignore the legacy slot only after its scoped copy is durably stored.
        if (pending.legacy) state.legacyPendingIgnoredForScope = state.accountScope;
        pending = scopedPending;
        state.pendingTransaction = scopedPending;
      } catch (_) {
        setFormStatus("This browser cannot safely retain the retry key. The transaction was not sent; enable session storage and retry.", true);
        return;
      }
      const committed = await request("/v1/portfolios/" + encodeURIComponent(targetPortfolioId) + "/transactions", {
        method: "POST",
        body: {
          symbol, side, quantity, price, fees, trade_date,
          idempotency_key: state.pendingTransaction.key
        }
      });
      setFormStatus("Server acknowledged the transaction. Verifying the exact portfolio ledger…");
      if (!committed || typeof committed.id !== "string") throw new Error("Transaction acknowledgement did not include a verifiable transaction identity.");
      const acknowledgementMatchesIntent = committed.portfolio_id === targetPortfolioId
        && committed.symbol === symbol
        && committed.side === side
        && String(committed.quantity) === quantity
        && canonicalDecimal(committed.price) === canonicalDecimal(price)
        && canonicalDecimal(committed.fees) === canonicalDecimal(fees)
        && committed.trade_date === trade_date;
      if (!acknowledgementMatchesIntent) {
        throw new Error("Transaction acknowledgement does not match the submitted portfolio and transaction details. Keep the same retry key and reconcile before submitting again.");
      }
      // The acknowledgement has been checked against the submitted intent.
      // Use its canonical server representation for strict ledger readback;
      // equivalent decimal spellings (100 and 100.00) must not false-fail.
      const readback = await refresh(targetPortfolioId, committed);
      if (!readback) {
        setFormStatus("Transaction was acknowledged, but exact ledger readback is not verified. Keep the same draft and retry reconciliation; do not submit a new transaction.", true);
        return;
      }
      const cleanup = clearPendingTransactionIfCurrent(pending);
      if (cleanup === "storage") {
        setFormStatus("Transaction is verified in the selected portfolio ledger, but the retry key could not be cleared from browser storage. Keep the same identity and refresh reconciliation before another transaction.", true);
        return;
      }
      if (cleanup !== true) return;
      form.reset();
      byId("portfolio-tx-fees").value = "0";
      state.transactionDraftPortfolioId = "";
      setFormStatus("Transaction recorded and verified in the selected portfolio ledger.");
    } catch (error) {
      const idempotencyConflict = error.status === 422
        && /idempotency_key already used for a different transaction/i.test(error.message || "");
      if (idempotencyConflict) {
        setFormStatus("This retry key already belongs to a committed transaction. Keep it unchanged and refresh to reconcile the original ledger entry.", true);
        return;
      }
      // A first-attempt 422 is definitive: this new identity has no earlier
      // request that could still commit. Preserve the draft for correction.
      if (createdPendingIdentity && error.status === 422 && pending) {
        const cleanup = clearPendingTransactionIfCurrent(pending);
        if (cleanup === "storage") {
          setFormStatus("The server rejected this new transaction, but the browser could not clear its retry identity. Keep the draft and refresh reconciliation before submitting again.", true);
          return;
        }
      }
      // A rejected retry cannot rule out a delayed original request. Retain its identity.
      // A lost response can surface as TypeError, AbortError, or TimeoutError
      // depending on the browser/runtime. Treat every transport-level failure
      // without an HTTP status as an uncertain write and preserve the same key.
      const statusMessage = error.status === undefined
        ? "Could not record transaction. Retry with the same idempotency key if the write outcome is uncertain."
        : (error.message || "Could not record transaction. Retry with the same idempotency key if the write outcome is uncertain.");
      setFormStatus(statusMessage, true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-preference-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const targetPortfolioId = state.preferenceDraftPortfolioId || state.activeId;
    if (!targetPortfolioId || targetPortfolioId !== state.activeId) {
      setFormStatus("Portfolio selection changed after this preference draft began. Re-enter the preference for the selected portfolio.", true);
      return;
    }
    const symbol = byId("portfolio-pref-symbol").value.trim().toUpperCase();
    const horizon = byId("portfolio-pref-horizon").value;
    const risk_preference = byId("portfolio-pref-risk").value;
    if (!/^[A-Z0-9]{1,20}$/.test(symbol)) {
      setFormStatus("Enter a valid holding symbol before saving preferences.", true);
      return;
    }
    setBusy(form, true);
    try {
      await request("/v1/portfolios/" + encodeURIComponent(targetPortfolioId)
        + "/preferences/" + encodeURIComponent(symbol), {
        method: "PUT", body: { horizon, risk_preference }
      });
      if (!await refresh(targetPortfolioId, null, { symbol, horizon, risk_preference })) throw new Error("Preference saved; exact portfolio readback is not yet verified.");
      state.preferenceDraftPortfolioId = "";
      form.reset();
      setFormStatus("Holding preferences saved and verified in the selected portfolio.");
    } catch (error) {
      setFormStatus(error.message || "Could not save holding preferences.", true);
    } finally {
      setBusy(form, false);
    }
  });

  byId("portfolio-transaction-form").addEventListener("reset", event => {
    if (state.forcePrivateReset) {
      state.transactionDraftPortfolioId = "";
      return;
    }
    if (state.pendingTransaction) {
      event.preventDefault();
      setFormStatus("The transaction draft cannot be discarded while its original write is unresolved. Reconcile it first so the same transaction details and retry key remain available.", true);
      return;
    }
    state.transactionDraftPortfolioId = "";
  });
  byId("portfolio-preference-form").addEventListener("reset", () => {
    state.preferenceDraftPortfolioId = "";
  });
  byId("portfolio-transaction-form").addEventListener("input", () => {
    if (!state.transactionDraftPortfolioId) state.transactionDraftPortfolioId = state.activeId;
  });
  byId("portfolio-preference-form").addEventListener("input", () => {
    if (!state.preferenceDraftPortfolioId) state.preferenceDraftPortfolioId = state.activeId;
  });
  byId("portfolio-refresh").addEventListener("click", async () => {
    await refresh();
    await reconcilePendingTransaction();
  });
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
  function clearRecoveredDraftIfMatches(portfolioId, transaction) {
    if (state.transactionDraftPortfolioId !== portfolioId) return false;
    const matches = transaction?.portfolio_id === portfolioId
      && byId("portfolio-tx-symbol").value.trim().toUpperCase() === transaction.symbol
      && byId("portfolio-tx-side").value === transaction.side
      && byId("portfolio-tx-quantity").value.trim() === String(transaction.quantity)
      && canonicalDecimal(byId("portfolio-tx-price").value.trim()) === canonicalDecimal(transaction.price)
      && canonicalDecimal(byId("portfolio-tx-fees").value.trim() || "0") === canonicalDecimal(transaction.fees)
      && byId("portfolio-tx-date").value === transaction.trade_date;
    if (!matches) return false;
    byId("portfolio-transaction-form").reset();
    byId("portfolio-tx-fees").value = "0";
    state.transactionDraftPortfolioId = "";
    return true;
  }

  function clearPendingTransactionIfCurrent(pending) {
    const current = state.pendingTransaction;
    const scope = pending.account_scope || state.accountScope;
    if (!current || current.invalid || current.key !== pending.key
        || current.portfolio_id !== pending.portfolio_id
        || current.account_scope !== scope || !scope) return false;
    try {
      const stored = readPendingTransactions();
      const storageSlot = pending.legacy ? "__legacy_pending" : scope;
      const entry = stored[storageSlot];
      if (!entry || entry.key !== pending.key || entry.portfolio_id !== pending.portfolio_id) return false;
      const nextEntries = { ...stored };
      delete nextEntries[storageSlot];
      // A legacy key may have been copied into the authenticated account
      // scope before retry. Once the exact ledger row is verified, retire
      // only that matching legacy copy in the same storage update.
      const legacy = nextEntries.__legacy_pending;
      if (!pending.legacy && legacy && legacy.key === pending.key
          && legacy.portfolio_id === pending.portfolio_id) {
        delete nextEntries.__legacy_pending;
      }
      state.pendingTransactions = persistPendingTransactions(nextEntries);
      if (pending.legacy || !nextEntries.__legacy_pending) state.legacyPendingIgnoredForScope = "";
    } catch (_) { return "storage"; }
    state.pendingTransaction = null;
    return true;
  }

  function bindLegacyPendingToScope(pending) {
    const stored = readPendingTransactions();
    const legacy = stored.__legacy_pending;
    if (!legacy || legacy.key !== pending.key || legacy.portfolio_id !== pending.portfolio_id
        || !state.accountScope) return false;
    const existing = stored[state.accountScope];
    if (existing) {
      if (existing.key !== pending.key || existing.portfolio_id !== pending.portfolio_id) return false;
      state.pendingTransactions = stored;
      state.pendingTransaction = existing;
      return true;
    }
    const scoped = { key: pending.key, portfolio_id: pending.portfolio_id,
      account_scope: state.accountScope };
    state.pendingTransactions = persistPendingTransactions({
      ...stored, [state.accountScope]: scoped
    });
    state.legacyPendingIgnoredForScope = state.accountScope;
    state.pendingTransaction = scoped;
    return true;
  }

  async function reconcilePendingTransaction() {
    const pending = state.pendingTransaction;
    if (!pending) return;
    if (pending.invalid) {
      setFormStatus("A saved pending transaction key is unreadable. No new transaction can be submitted until this recovery state is resolved.", true);
      return;
    }
    try {
      // The opaque-key endpoint returns the exact owner-scoped ledger snapshot
      // for active and archived portfolios. Do not make preferences/valuation
      // hydration a prerequisite for releasing an already verified write.
      const recovery = await request("/v1/portfolios/transactions/reconcile-ledger", {
        method: "POST", body: { idempotency_key: pending.key }
      });
      const recovered = recovery?.transaction;
      const exactLedgerRow = Array.isArray(recovery?.transactions)
        ? recovery.transactions.find(item => item.id === recovered?.id)
        : null;
      const exact = recovery?.portfolio_id === pending.portfolio_id
        && typeof recovery?.archived === "boolean"
        && recovered?.id && recovered.portfolio_id === pending.portfolio_id
        && exactLedgerRow?.portfolio_id === pending.portfolio_id
        && exactLedgerRow.symbol === recovered.symbol
        && exactLedgerRow.side === recovered.side
        && exactLedgerRow.quantity === recovered.quantity
        && exactLedgerRow.price === recovered.price
        && exactLedgerRow.fees === recovered.fees
        && exactLedgerRow.trade_date === recovered.trade_date;
      if (!exact) {
        setFormStatus("A prior transaction exists, but its exact owner-scoped ledger readback is not verified. Keep the original retry key.", true);
        return;
      }
      const cleanup = clearPendingTransactionIfCurrent(pending);
      if (cleanup === "storage") {
        setFormStatus("The transaction is verified in the owner ledger, but its retry key could not be cleared from browser storage. Keep the key and retry reconciliation.", true);
        return;
      }
      if (cleanup !== true) return;
      clearRecoveredDraftIfMatches(pending.portfolio_id, recovered);
      if (recovery.archived === true) {
        setFormStatus("Recovered and verified the transaction in its archived portfolio ledger. The immutable ledger was retained; no duplicate was created.");
        return;
      }
      // Refresh the view only after the write is independently verified.
      // A preferences/valuation failure must not block transaction recovery.
      const hydrated = await refresh(pending.portfolio_id);
      setFormStatus(hydrated
        ? "Recovered and verified a previously submitted transaction. No duplicate was created."
        : "Transaction recovery is verified in the owner ledger. Portfolio view hydration is unavailable; retry refresh separately.");
    } catch (error) {
      if (error.status === 404) {
        // A ledger 404 alone is not enough to retire a retry identity: the
        // portfolio may still be active while its detail/readback endpoint is
        // temporarily unavailable. Confirm absence from the authenticated
        // account list before retiring the exact pending key.
        try {
          const account = await request("/v1/portfolios");
          const expectedScope = pending.account_scope || state.accountScope;
          if (!Array.isArray(account?.portfolios)
              || typeof account?.account_scope !== "string"
              || !/^[0-9a-f]{64}$/.test(account.account_scope)
              || !expectedScope || account.account_scope !== expectedScope) {
            throw new Error("Account ownership could not be verified.");
          }
          // This list response belongs to the exact retry identity that
          // initiated reconciliation. A delayed legacy lookup must not clear
          // or mask a newer transaction key (or a different signed-in account).
          const currentPending = state.pendingTransaction;
          if (!currentPending || currentPending.invalid
              || currentPending.key !== pending.key
              || currentPending.portfolio_id !== pending.portfolio_id
              || (currentPending.account_scope || state.accountScope) !== expectedScope
              || state.accountScope !== expectedScope) return;
          state.accountScope = account.account_scope;
          state.portfolios = account.portfolios;
          state.portfoliosLoaded = true;
          const targetActive = account.portfolios.some(item => item.id === pending.portfolio_id);
          if (targetActive) {
            await refresh(pending.portfolio_id);
            setFormStatus("No committed transaction was found for the pending key. The target portfolio is still active; keep the same identity and retry the exact original details.", true);
          } else if (pending.legacy) {
            state.legacyPendingIgnoredForScope = state.accountScope;
            state.pendingTransaction = null;
            await refresh();
            setFormStatus("A legacy retry key is preserved for its original account. It is not committed under this account; this account may continue.", true);
          } else {
            // The first 404 may race with a POST that commits just before
            // archival. Recheck the archived owner ledger after the account
            // list proves the target is unavailable. Only a second 404 is an
            // authoritative miss; any other failure preserves the retry key.
            try {
              const second = await request("/v1/portfolios/transactions/reconcile-ledger", {
                method: "POST", body: { idempotency_key: pending.key }
              });
              const row = second?.transaction;
              const ledgerRow = Array.isArray(second?.transactions)
                ? second.transactions.find(item => item.id === row?.id) : null;
              const exactSecond = second?.portfolio_id === pending.portfolio_id
                && second?.archived === true
                && row?.id && row.portfolio_id === pending.portfolio_id
                && ledgerRow?.portfolio_id === pending.portfolio_id
                && ledgerRow.symbol === row.symbol && ledgerRow.side === row.side
                && ledgerRow.quantity === row.quantity && ledgerRow.price === row.price
                && ledgerRow.fees === row.fees && ledgerRow.trade_date === row.trade_date;
              if (!exactSecond) throw new Error("Archived ledger readback is not exact.");
              const cleanup = clearPendingTransactionIfCurrent(pending);
              if (cleanup === "storage") {
                setFormStatus("The archived transaction is verified, but its retry key could not be cleared from browser storage. Keep the key and retry reconciliation.", true);
                return;
              }
              if (cleanup !== true) return;
              clearRecoveredDraftIfMatches(pending.portfolio_id, row);
              setFormStatus("Recovered and verified the transaction in its archived portfolio ledger. The immutable ledger was retained; no duplicate was created.");
              return;
            } catch (secondError) {
              if (secondError.status !== 404) throw secondError;
            }
            const cleanup = clearPendingTransactionIfCurrent(pending);
            if (cleanup === "storage") {
              setFormStatus("The archived ledger returned a confirmed miss, but the retry key could not be cleared from browser storage. Keep the key and retry reconciliation.", true);
              return;
            }
            if (cleanup !== true) return;
            await refresh();
            setFormStatus("No committed transaction exists for this account and the target portfolio is confirmed unavailable. The retry identity was safely retired; no replacement transaction was submitted.", true);
          }
        } catch (_) {
          setFormStatus("Transaction lookup returned 404, but the authenticated portfolio list could not confirm target absence. Keep the same opaque retry key; do not start another transaction.", true);
        }
      } else {
        setFormStatus("Pending transaction reconciliation is unavailable. Keep the same opaque retry key; do not start another transaction.", true);
      }
    }
  }

  for (const id of ["portfolio-breakeven-symbol", "portfolio-sell-fee-bps", "portfolio-sell-tax-bps", "portfolio-fixed-sell-fee"]) {
    byId(id)?.addEventListener("input", updateBreakEven);
    byId(id)?.addEventListener("change", updateBreakEven);
  }
  refresh().then(() => {
    if (state.pendingTransaction) reconcilePendingTransaction();
    else if (state.pendingTransactionStorageInvalid) {
      setFormStatus("Stored pending transaction key is unreadable or its account scope is unavailable. No new transaction will be submitted until the retry state is safely recovered.", true);
    }
  });
})();
