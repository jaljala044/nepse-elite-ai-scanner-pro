"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const PENDING_TRANSACTION_STORAGE_KEY = "nepse.portfolio.pending-transaction.v1";
  function readPendingTransactions() {
    try {
      const raw = window.sessionStorage.getItem(PENDING_TRANSACTION_STORAGE_KEY);
      if (raw === null) return {};
      const value = JSON.parse(raw);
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
      return entries;
    } catch (_) { return { __legacy_or_invalid: { invalid: true } }; }
  }
  const state = {
    portfolios: [], portfoliosLoaded: false, accountScope: "", activeId: "", generation: 0, keyCounter: 0,
    transactionDraftPortfolioId: "", preferenceDraftPortfolioId: "",
    pendingTransactions: readPendingTransactions(), pendingTransaction: null,
    // Forced privacy cleanup must bypass the user-discard guard without
    // retiring the opaque key needed for authenticated reconciliation.
    forcePrivateReset: false,
    // Malformed or inaccessible persisted state is represented by { invalid: true } above.
    pendingTransactionStorageInvalid: false
  };

  const money = value => window.NepsePortfolioFormat.money(value);
  function canonicalDecimal(value) {
    const text = String(value);
    if (!/^(?:0|[1-9]\d*)(?:\.\d+)?$/.test(text)) return null;
    const [whole, fraction = ""] = text.split(".");
    const normalizedFraction = fraction.replace(/0+$/, "");
    return normalizedFraction ? whole + "." + normalizedFraction : whole;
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
    byId("portfolio-name").textContent = "No portfolio selected";
    byId("portfolio-valuation-note").textContent =
      "Market value and unrealized P&L remain UNKNOWN until eligible timestamped price evidence is connected.";
    for (const id of ["portfolio-positions", "portfolio-allocation", "portfolio-transactions", "portfolio-preferences"]) {
      byId(id).replaceChildren();
    }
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
        "portfolio-transaction-form", "portfolio-preference-form"
      ]) byId(id).reset();
    } finally {
      state.forcePrivateReset = false;
    }
    byId("portfolio-tx-fees").value = "0";
    renderPortfolioOptions();
    clearPortfolioView();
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
  async function loadPortfolio(id, generation, expectedTransaction = null, expectedPreference = null) {
    const encoded = encodeURIComponent(id);
    const [detail, positions, transactions, preferences] = await Promise.all([
      request("/v1/portfolios/" + encoded),
      request("/v1/portfolios/" + encoded + "/positions"),
      request("/v1/portfolios/" + encoded + "/transactions"),
      request("/v1/portfolios/" + encoded + "/preferences")
    ]);
    if (generation !== state.generation) return false;
    if (!detail || detail.id !== id
        || positions.portfolio_id !== id
        || transactions.portfolio_id !== id
        || preferences.portfolio_id !== id
        || !Array.isArray(positions.positions)
        || !Array.isArray(transactions.transactions)
        || !Array.isArray(preferences.preferences)) {
      throw new Error("Portfolio readback did not match the requested portfolio identity.");
    }
    byId("portfolio-name").textContent = detail.name || "Private portfolio";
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
      state.pendingTransaction = state.pendingTransactions[state.accountScope] || null;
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
      setFormStatus("Pending transaction storage is unavailable or malformed. No transaction will be submitted until the original retry identity is recovered or cleared through an authenticated reconciliation.", true);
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
        const scopedPending = { ...pending, account_scope: state.accountScope };
        const nextEntries = { ...state.pendingTransactions, [state.accountScope]: scopedPending };
        window.sessionStorage.setItem(PENDING_TRANSACTION_STORAGE_KEY,
          JSON.stringify({ version: 2, entries: nextEntries }));
        state.pendingTransactions = nextEntries;
        state.pendingTransaction = scopedPending;
      } catch (_) {
        setFormStatus("This browser cannot safely retain the retry key. The transaction was not sent; enable session storage and retry.", true);
        return;
      }
      state.pendingTransaction = pending;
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
      if (!clearPendingTransactionIfCurrent(pending)) return;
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
        clearPendingTransactionIfCurrent(pending);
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
      const entry = stored[scope];
      if (!entry || entry.key !== pending.key || entry.portfolio_id !== pending.portfolio_id) return false;
      const nextEntries = { ...stored };
      delete nextEntries[scope];
      window.sessionStorage.setItem(PENDING_TRANSACTION_STORAGE_KEY,
        JSON.stringify({ version: 2, entries: nextEntries }));
      state.pendingTransactions = nextEntries;
    } catch (_) { return false; }
    state.pendingTransaction = null;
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
      const found = await request("/v1/portfolios/transactions/idempotency?idempotency_key=" + encodeURIComponent(pending.key));
      if (!found || found.portfolio_id !== pending.portfolio_id || typeof found.id !== "string") {
        setFormStatus("A prior transaction retry could not be reconciled. Keep the original target and key; no new transaction has been submitted.", true);
        return;
      }
      const verified = await refresh(pending.portfolio_id, found);
      if (verified) {
        if (!clearPendingTransactionIfCurrent(pending)) return;
        clearRecoveredDraftIfMatches(pending.portfolio_id, found);
        setFormStatus("Recovered and verified a previously submitted transaction. No duplicate was created.");
        return;
      }
      // An archived portfolio is intentionally absent from normal portfolio
      // listings. Verify its immutable ledger through the owner's opaque-key
      // recovery endpoint before clearing the only retry identity.
      const recovery = await request("/v1/portfolios/transactions/idempotency-ledger?idempotency_key="
        + encodeURIComponent(pending.key));
      const recovered = recovery?.transaction;
      const ledgerContainsExactWrite = recovery?.portfolio_id === pending.portfolio_id
        && recovery?.archived === true
        && recovered?.id === found.id
        && recovered?.portfolio_id === pending.portfolio_id
        && Array.isArray(recovery.transactions)
        && recovery.transactions.some(item => item.id === found.id
          && item.portfolio_id === pending.portfolio_id
          && item.symbol === found.symbol
          && item.side === found.side
          && item.quantity === found.quantity
          && item.price === found.price
          && item.fees === found.fees
          && item.trade_date === found.trade_date);
      if (!ledgerContainsExactWrite) {
        setFormStatus("A prior transaction exists, but its exact archived-ledger readback is not yet verified. Keep the original retry key.", true);
        return;
      }
      if (!clearPendingTransactionIfCurrent(pending)) return;
      clearRecoveredDraftIfMatches(pending.portfolio_id, found);
      setFormStatus("Recovered and verified the transaction in its archived portfolio ledger. The immutable ledger was retained; no duplicate was created.");
    } catch (error) {
      if (error.status === 404) {
        // A 404 from the active lookup can mean either "not committed" or
        // "portfolio archived". Ask the owner-only immutable-ledger route
        // before deciding whether the retry identity can be retired.
        let archivedLookupMissing = false;
        try {
          const archived = await request("/v1/portfolios/transactions/idempotency-ledger?idempotency_key="
            + encodeURIComponent(pending.key));
          const recovered = archived?.transaction;
          const exactArchivedWrite = archived?.portfolio_id === pending.portfolio_id
            && recovered?.portfolio_id === pending.portfolio_id
            && typeof recovered?.id === "string"
            && Array.isArray(archived.transactions)
            && archived.transactions.some(item => item.id === recovered.id
              && item.portfolio_id === pending.portfolio_id
              && item.symbol === recovered.symbol && item.side === recovered.side
              && item.quantity === recovered.quantity && item.price === recovered.price
              && item.fees === recovered.fees && item.trade_date === recovered.trade_date);
          if (!exactArchivedWrite) {
            setFormStatus("The archived-ledger lookup did not verify the exact pending transaction. Keep the original key.", true);
            return;
          }
          if (!clearPendingTransactionIfCurrent(pending)) return;
          setFormStatus("Recovered and verified the committed transaction through its owner-only immutable ledger. No duplicate was created.");
          return;
        } catch (ledgerError) {
          if (ledgerError.status === 404) archivedLookupMissing = true;
          else {
            setFormStatus("Archived-ledger reconciliation is unavailable. Keep the original retry key.", true);
            return;
          }
        }
        const targetLoaded = await refresh(pending.portfolio_id);
        if (targetLoaded) {
          setFormStatus("No committed transaction was found for the pending key. Re-enter the exact original details to safely retry.", true);
        } else if (archivedLookupMissing && state.portfoliosLoaded
                   && !state.portfolios.some(portfolio => portfolio.id === pending.portfolio_id)) {
          if (!clearPendingTransactionIfCurrent(pending)) return;
          setFormStatus("No committed transaction exists and the original portfolio is no longer active. The retry identity is safely retired; select an active portfolio to start a new draft.", true);
        } else {
          setFormStatus("The original portfolio or its ledger is unavailable. The pending key is retained; no replacement transaction was submitted.", true);
        }
      } else {
        setFormStatus("Pending transaction reconciliation is unavailable. Keep the same opaque retry key; do not start another transaction.", true);
      }
    }
  }
  refresh().then(() => {
    if (state.pendingTransaction) reconcilePendingTransaction();
    else if (state.pendingTransactionStorageInvalid) {
      setFormStatus("Stored pending transaction identity is malformed or inaccessible. No new transaction will be submitted until the retry state is safely recovered.", true);
    }
  });
})();
