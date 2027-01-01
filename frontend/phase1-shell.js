"use strict";
(() => {
  const nav = document.querySelector('nav[aria-label="Dashboard navigation"]');
  const header = document.querySelector("header");
  if (!nav || !header) return;
  document.body.classList.add("phase1-shell");

  const form = document.createElement("form");
  form.className = "phase1-search";
  form.setAttribute("role", "search");
  form.innerHTML = '<label><span class="sr-only">Search an equity symbol</span><input id="phase1-symbol-search" type="search" maxlength="20" placeholder="Search symbol (e.g. CFCL)" list="phase1-symbol-options" autocomplete="off" aria-label="Search an equity symbol"></label><datalist id="phase1-symbol-options"></datalist><button type="submit">Open symbol</button><span class="phase1-search-status" id="phase1-search-status" role="status" aria-live="polite" hidden></span>';
  header.append(form);

  const input = form.querySelector("input");
  const options = form.querySelector("datalist");
  const status = form.querySelector("#phase1-search-status");
  let symbols = new Set();
  let selectedSymbol = "";
  let synchronizingSymbol = false;

  function message(text) {
    status.textContent = text;
    status.hidden = false;
  }
  function clearMessage() {
    status.textContent = "";
    status.hidden = true;
  }

  // A shared stock selection is accepted only from the structurally validated
  // candidate universe. This is not authoritative security-master membership.
  function selectSymbol(value, sourceId = "") {
    const symbol = String(value || "").trim().toUpperCase();
    if (!/^[A-Z0-9._-]{1,20}$/.test(symbol) || !symbols.has(symbol)) return false;
    selectedSymbol = symbol;
    synchronizingSymbol = true;
    try {
      for (const id of ["chart-symbol", "broker-symbol", "broker-context-symbol", "news-symbol", "scan-symbols"]) {
        const field = document.getElementById(id);
        if (!field || id === sourceId || field.value === symbol) continue;
        field.value = symbol;
        if (id === "broker-context-symbol") {
          // This field's change handler invalidates stale broker output but does
          // not execute a new evidence query.
          field.dispatchEvent(new Event("change", {bubbles:true}));
        } else if (id === "chart-symbol" || id === "broker-symbol" || id === "scan-symbols") {
          field.dispatchEvent(new Event("input", {bubbles:true}));
        }
      }
    } finally {
      synchronizingSymbol = false;
    }
    document.dispatchEvent(new CustomEvent("nepse:symbol-open", {detail:{symbol}}));
    return true;
  }

  async function loadSymbols() {
    try {
      const response = await fetch("/v1/universe", {cache:"no-store", signal:AbortSignal.timeout(10000)});
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      if (payload.manifest_structurally_validated !== true ||
          !Array.isArray(payload.symbols) ||
          payload.promotion_allowed !== false ||
          payload.membership_authoritatively_verified !== false) {
        throw new Error("Candidate universe unavailable");
      }
      const candidates = payload.symbols;
      if (!candidates.every(value => typeof value === "string" && /^[A-Z0-9._-]{1,20}$/.test(value)) ||
          new Set(candidates).size !== candidates.length ||
          payload.record_count !== candidates.length) throw new Error("Invalid candidate symbols");
      symbols = new Set(candidates);
      const fragment = document.createDocumentFragment();
      [...symbols].sort().forEach(symbol => {
        const option = document.createElement("option");
        option.value = symbol;
        fragment.append(option);
      });
      options.replaceChildren(fragment);
      message(symbols.size ? symbols.size + " candidate equities (secondary snapshot; historical data may be unavailable)." : "No candidate symbols are currently available.");
    } catch (_) {
      try {
        const archive = await window.NepseGithubData.loadUniverse();
        symbols = new Set(archive.symbols);
        const fragment = document.createDocumentFragment();
        [...symbols].forEach(symbol => { const option = document.createElement("option"); option.value = symbol; fragment.append(option); });
        options.replaceChildren(fragment);
        message(symbols.size + " candidate equities · GitHub snapshot " + archive.observedOn + " · membership not authoritative; price history is a separate archive.");
      } catch (_) {
        symbols = new Set();
        options.replaceChildren();
        message("Candidate universe unavailable from API and GitHub snapshot.");
      }
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const symbol = input.value.trim().toUpperCase();
    if (!/^[A-Z0-9._-]{1,20}$/.test(symbol)) {
      message("Enter a valid equity symbol.");
      return;
    }
    if (!symbols.has(symbol)) {
      message("Symbol not found in the candidate equity universe. No price or chart has been assumed.");
      return;
    }
    if (!selectSymbol(symbol)) {
      message("Symbol is not in the currently validated candidate equity universe.");
      return;
    }
    const chart = document.getElementById("chart");
    if (chart) chart.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",block:"start"});
    const load = document.getElementById("chart-load");
    if (load) load.click();
    message(symbol + " selected. Historical data will load only if the API provides it.");
  });

  const links = [...nav.querySelectorAll('a[href^="#"]')];
  const sections = links.map(link => document.querySelector(link.getAttribute("href"))).filter(Boolean);
  function activate(id) {
    links.forEach(link => {
      const active = link.getAttribute("href") === "#" + id;
      if (active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      const visible = entries.filter(entry => entry.isIntersecting).sort((a,b) => b.intersectionRatio-a.intersectionRatio)[0];
      if (visible) activate(visible.target.id);
    }, {rootMargin:"-18% 0px -68% 0px",threshold:[0,.15,.35,.6]});
    sections.forEach(section => observer.observe(section));
  }
  links.forEach(link => link.addEventListener("click", () => activate(link.hash.slice(1))));
  for (const id of ["chart-symbol", "broker-symbol", "broker-context-symbol", "news-symbol"]) {
    const field = document.getElementById(id);
    field?.addEventListener("change", event => {
      if (synchronizingSymbol) return;
      const value = event.currentTarget.value.trim().toUpperCase();
      if (!value) {
        event.currentTarget.value = selectedSymbol;
        message("Select a symbol from the validated candidate universe.");
        return;
      }
      if (!selectSymbol(value, id)) {
        event.currentTarget.value = selectedSymbol;
        message("Symbol not found in the validated candidate equity universe; the prior selection was retained.");
        return;
      }
      clearMessage();
      message(selectedSymbol + " selected across research views. Load history or run a new evidence query explicitly.");
    });
  }

  loadSymbols();
})();
