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

  function message(text) {
    status.textContent = text;
    status.hidden = false;
  }
  function clearMessage() {
    status.textContent = "";
    status.hidden = true;
  }

  function selectSymbol(value, sourceId = "") {
    const symbol = String(value || "").trim().toUpperCase();
    if (!/^[A-Z0-9._-]{1,20}$/.test(symbol)) return false;
    for (const id of ["chart-symbol", "broker-symbol", "broker-context-symbol", "news-symbol"]) {
      const field = document.getElementById(id);
      if (field && id !== sourceId) field.value = symbol;
    }
    const scan = document.getElementById("scan-symbols");
    if (scan) scan.value = symbol;
    document.dispatchEvent(new CustomEvent("nepse:symbol-open", {detail:{symbol}}));
    return true;
  }

  async function loadSymbols() {
    try {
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
      message("Symbol search unavailable — research API did not return a verified symbol list.");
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
      message("Symbol not found in the currently loaded API symbol list. No price or chart has been assumed.");
      return;
    }
    selectSymbol(symbol);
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
      const value = event.currentTarget.value.trim().toUpperCase();
      if (!value) return;
      if (!selectSymbol(value, id)) message("Enter a valid equity symbol to update the shared stock selection.");
    });
  }

  loadSymbols();
})();
