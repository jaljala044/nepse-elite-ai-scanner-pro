"use strict";
(() => {
  const el = id => document.getElementById(id);
  const key = "nepse.broker.research-layouts.v1";
  const fields = [
    "broker-symbol", "broker-start", "broker-end", "broker-filter",
    "broker-context-mode", "broker-context-symbol", "broker-ledger-date", "broker-ledger-window"
  ];
  const nameInput = el("broker-layout-name");
  const list = el("broker-layout-list");
  const status = el("broker-layout-status");
  if (!nameInput || !list || !status) return;
  let sequence = 0;

  function hasExactKeys(value, expected) {
    if (!value || typeof value !== "object" || Array.isArray(value)) return false;
    const actual = Object.keys(value).sort();
    const wanted = [...expected].sort();
    return actual.length === wanted.length && actual.every((key, index) => key === wanted[index]);
  }

  function validDate(value) {
    if (!value) return true;
    if (typeof value !== "string") return false;
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (!match) return false;
    const year = Number(match[1]), month = Number(match[2]), day = Number(match[3]);
    if (month < 1 || month > 12 || day < 1) return false;
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const monthDays = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    return day <= monthDays[month - 1];
  }

  function validateValues(values) {
    if (!hasExactKeys(values, fields)) throw Error("Saved broker layout fields contain missing or unexpected keys.");
    const choices = {
      "broker-filter": ["all", "buy", "sell"],
      "broker-context-mode": ["ledger", "context", "concentration", "rotation", "stock-leaders", "broker-leaders", "swing", "positional"],
      "broker-ledger-window": ["weekly", "monthly", "yearly"]
    };
    for (const field of fields) {
      if (typeof values[field] !== "string" || values[field].length > 80) throw Error("Saved broker layout fields are invalid.");
      if (choices[field] && !choices[field].includes(values[field])) throw Error("Saved broker layout contains an unsupported " + field + " value.");
    }
    for (const field of ["broker-start", "broker-end", "broker-ledger-date"]) {
      if (!validDate(values[field])) throw Error("Saved broker layout contains an invalid date.");
    }
  }

  function readLayouts() {
    const raw = localStorage.getItem(key);
    if (raw === null) return [];
    const rows = JSON.parse(raw);
    if (!Array.isArray(rows) || rows.length > 20) throw Error("Saved broker layouts are invalid.");
    const seen = new Set();
    for (const row of rows) {
      if (!hasExactKeys(row, ["id", "name", "values"]) ||
          typeof row.id !== "string" || !/^[a-z0-9-]{1,80}$/.test(row.id) ||
          typeof row.name !== "string" || !row.name.trim() || row.name.length > 40 ||
          !row.values || typeof row.values !== "object" || Array.isArray(row.values) ||
          seen.has(row.id)) throw Error("Saved broker layouts are invalid.");
      seen.add(row.id);
      validateValues(row.values);
    }
    return rows;
  }

  function refresh() {
    const rows = readLayouts();
    const fragment = document.createDocumentFragment();
    const empty = document.createElement("option");
    empty.value = "";
    empty.textContent = "Select a saved broker layout";
    fragment.append(empty);
    for (const row of rows) {
      const option = document.createElement("option");
      option.value = row.id;
      option.textContent = row.name;
      fragment.append(option);
    }
    list.replaceChildren(fragment);
  }

  function snapshot() {
    const values = {};
    for (const field of fields) {
      const node = el(field);
      if (!node) throw Error("Broker layout field is missing: " + field);
      values[field] = String(node.value || "");
    }
    validateValues(values);
    return values;
  }

  function save() {
    try {
      const name = nameInput.value.trim();
      if (!name || name.length > 40) throw Error("Enter a broker layout name (1–40 characters).");
      const rows = readLayouts();
      if (rows.length >= 20) throw Error("The 20-layout limit has been reached. Delete an old layout first.");
      if (rows.some(row => row.name.toLocaleLowerCase() === name.toLocaleLowerCase())) {
        throw Error("A broker layout with that name already exists.");
      }
      const id = "broker-layout-" + Date.now().toString(36) + "-" + (++sequence).toString(36);
      const next = [...rows, {id, name, values:snapshot()}];
      localStorage.setItem(key, JSON.stringify(next));
      const verified = readLayouts();
      if (!verified.some(row => row.id === id && row.name === name)) {
        throw Error("Saved broker layout could not be verified in browser storage.");
      }
      refresh();
      list.value = id;
      status.textContent = "Broker research layout saved in this browser. Credentials and uploaded evidence files are never saved.";
    } catch (error) {
      status.textContent = "Broker layout not saved — " + error.message;
    }
  }

  function load() {
    try {
      const row = readLayouts().find(item => item.id === list.value);
      if (!row) throw Error("Select a saved broker layout.");
      for (const field of fields) {
        const node = el(field);
        node.value = row.values[field];
        node.dispatchEvent(new Event("change", {bubbles:true}));
      }
      status.textContent = "Loaded broker layout: " + row.name + ". Run the research query to refresh evidence.";
    } catch (error) {
      status.textContent = "Broker layout not loaded — " + error.message;
    }
  }

  function remove() {
    try {
      const rows = readLayouts();
      const next = rows.filter(row => row.id !== list.value);
      if (next.length === rows.length) throw Error("Select a saved broker layout.");
      localStorage.setItem(key, JSON.stringify(next));
      refresh();
      status.textContent = "Broker research layout deleted from this browser.";
    } catch (error) {
      status.textContent = "Broker layout not deleted — " + error.message;
    }
  }

  el("broker-layout-save").addEventListener("click", save);
  el("broker-layout-load").addEventListener("click", load);
  el("broker-layout-delete").addEventListener("click", remove);
  try { refresh(); }
  catch (error) { status.textContent = "Saved broker layouts unavailable — " + error.message; }
})();