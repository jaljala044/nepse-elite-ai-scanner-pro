"use strict";
(() => {
  const nav = document.querySelector('nav[aria-label="Dashboard navigation"]');
  const header = document.querySelector("header");
  if (!nav || !header) return;
  document.body.classList.add("phase1-shell");

  const form = document.createElement("form");
  form.className = "phase1-search";
  form.setAttribute("role", "search");
  form.innerHTML = '<label><span class="sr-only">Search an equity symbol</span><input id="phase1-symbol-search" type="search" maxlength="80" placeholder="Search symbol or company name (e.g. CFCL, Nabil)" list="phase1-symbol-options" autocomplete="off" aria-label="Search an equity symbol"></label><datalist id="phase1-symbol-options"></datalist><button type="submit">Open symbol</button><span class="phase1-search-status" id="phase1-search-status" role="status" aria-live="polite" hidden></span>';
  header.append(form);

  const input = form.querySelector("input");
  const options = form.querySelector("datalist");
  const status = form.querySelector("#phase1-search-status");
  let symbols = new Set();
  let universe = new Map(); // symbol -> {name, sector, price_history, note, held_reasons}
  let nameIndex = new Map(); // lowercase name -> symbol

  function message(text) {
    status.textContent = text;
    status.hidden = false;
  }
  function clearMessage() {
    status.textContent = "";
    status.hidden = true;
  }

  async function loadSymbols() {
    try {
      // Preferred: full candidate universe with names + price-history
      // status. Fallback: bare loaded-symbol list.
      let entries = null;
      try {
        const ures = await fetch("/v1/universe/symbols", {cache:"no-store", signal:AbortSignal.timeout(10000)});
        if (ures.ok) {
          const up = await ures.json();
          if (Array.isArray(up.symbols)) entries = up.symbols;
        }
      } catch (_) { /* fall through to /v1/symbols */ }
      if (entries) {
        universe = new Map();
        nameIndex = new Map();
        const fragment = document.createDocumentFragment();
        for (const e of entries) {
          if (!e || typeof e.symbol !== "string") continue;
          const sym = e.symbol.trim().toUpperCase();
          universe.set(sym, e);
          if (e.price_history === "loaded") symbols.add(sym);
          if (typeof e.name === "string" && e.name.trim()) {
            nameIndex.set(e.name.trim().toLowerCase(), sym);
          }
          const opt = document.createElement("option");
          opt.value = sym;
          const label = [e.name, e.sector].filter(Boolean).join(" · ");
          opt.label = label ? `${sym} — ${label}` : sym;
          fragment.append(opt);
        }
        options.replaceChildren(fragment);
        message(`${universe.size} candidate symbols (${symbols.size} with verified price history) loaded from the research API.`);
        return;
      }
      const response = await fetch("/v1/symbols", {cache:"no-store", signal:AbortSignal.timeout(10000)});
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      if (!Array.isArray(payload.symbols)) throw new Error("Symbol list unavailable");
      symbols = new Set(payload.symbols.filter(value => typeof value === "string").map(value => value.trim().toUpperCase()));
      const fragment = document.createDocumentFragment();
      [...symbols].sort().forEach(symbol => {
        const option = document.createElement("option");
        option.value = symbol;
        fragment.append(option);
      });
      options.replaceChildren(fragment);
      message(symbols.size ? symbols.size + " symbols loaded from the research API." : "No symbols are currently loaded.");
    } catch (_) {
      symbols = new Set();
      universe = new Map();
      nameIndex = new Map();
      message("Symbol search unavailable — research API did not return a verified symbol list.");
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    let raw = input.value.trim();
    if (!raw) { message("Enter a symbol or company name."); return; }
    // Resolve company-name queries (case-insensitive) to symbols.
    let symbol = raw.toUpperCase();
    if (!symbols.has(symbol) && !universe.has(symbol)) {
      const byName = nameIndex.get(raw.toLowerCase());
      if (byName) symbol = byName;
    }
    if (!/^[A-Z0-9._-]{1,20}$/.test(symbol)) {
      message("Enter a valid equity symbol or company name.");
      return;
    }
    const entry = universe.get(symbol);
    if (entry && entry.price_history !== "loaded") {
      const why = (entry.held_reasons && entry.held_reasons.length)
        ? ` Held reasons: ${entry.held_reasons.join(", ")}.`
        : "";
      message(`${symbol}${entry.name ? " (" + entry.name + ")" : ""} is a candidate equity without verified price history in the active data generation — no chart or price is assumed.${why}`);
      return;
    }
    if (!symbols.has(symbol)) {
      message("Symbol not found in the currently loaded API symbol list. No price or chart has been assumed.");
      return;
    }
    const chartInput = document.getElementById("chart-symbol");
    const brokerInput = document.getElementById("broker-symbol");
    const scanInput = document.getElementById("scan-symbols");
    if (chartInput) chartInput.value = symbol;
    if (brokerInput) brokerInput.value = symbol;
    if (scanInput) scanInput.value = symbol;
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
  loadSymbols();
})();
