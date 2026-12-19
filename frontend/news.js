/* Multi-publisher NEPSE news headlines. Article text stays on publisher sites. */
"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const panel = $("news-items");
  const status = $("news-status");
  if (!panel || !status) return;
  const categories = ["Book closure","Dividend / bonus","AGM / SGM","Rights shares","IPO / FPO",
    "Financial reports","Financial results","Insurance","Banking","NEPSE / market","General market news"];
  const publishers = [
    ["artha_kendra","Artha Kendra"],["mero_lagani","Mero Lagani"],
    ["share_sansar","ShareSansar"],["nepali_paisa","Nepali Paisa"],
    ["insurance_khabar","Insurance Khabar"],["bajarko_chirfar","Bajarko Chirfar"],
    ["nepse_bajar","Nepse Bajar"]
  ];
  let activeSymbol = "";
  let stockRequest = null;
  let marketRequest = null;

  function option(label, value) {
    const node = document.createElement("option");
    node.value = value; node.textContent = label; return node;
  }
  function addFilters() {
    const category = $("news-category");
    if (category && category.options.length <= 1) categories.forEach(value => category.append(option(value, value)));
    const publisher = $("news-publisher");
    if (publisher && publisher.options.length <= 1) publishers.forEach(([id, name]) => publisher.append(option(name, id)));
  }
  function textNode(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = value || "";
    return node;
  }
  function renderItems(host, rows, emptyMessage) {
    host.replaceChildren();
    if (!rows.length) {
      host.append(textNode("p", "news-empty", emptyMessage || "No matching headlines are currently available."));
      return;
    }
    const fragment = document.createDocumentFragment();
    rows.forEach(item => {
      const article = document.createElement("article");
      article.className = "news-card";
      const meta = textNode("div", "news-meta",
        [item.publisher || "Publisher", item.category || "General market news", "SECONDARY PUBLISHER"].join(" · "));
      const heading = document.createElement("h3");
      const link = textNode("a", "news-headline", item.title);
      link.href = item.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      heading.append(link);
      const timing = item.published_label
        ? "Published: " + item.published_label
        : "Publisher did not provide a publication date.";
      const retrieved = textNode("p", "news-timing",
        timing + " · Checked " + (item.retrieved_at || "unknown"));
      const source = document.createElement("a");
      source.className = "news-source-link";
      source.href = item.publisher_listing_url;
      source.target = "_blank";
      source.rel = "noopener noreferrer";
      source.textContent = "More from " + (item.publisher || "publisher");
      article.append(meta, heading, retrieved, source);
      fragment.append(article);
    });
    host.append(fragment);
  }
  async function requestFeed(query, owner) {
    const controller = new AbortController();
    if (owner === "stock") {
      if (stockRequest) stockRequest.abort();
      stockRequest = controller;
    } else {
      if (marketRequest) marketRequest.abort();
      marketRequest = controller;
    }
    let deadlineExpired = false;
    const timeout = setTimeout(() => { deadlineExpired = true; controller.abort(); }, 20000);
    try {
      const response = await fetch("/v1/news?" + query.toString(), {
        cache: "no-store", signal: controller.signal, headers: {"Accept":"application/json"}
      });
      if (!response.ok) throw new Error("News service returned HTTP " + response.status);
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error("News response is incomplete.");
      return data;
    } catch (error) {
      if (deadlineExpired) throw new Error("News request timed out after 20 seconds. Retry.");
      throw error;
    } finally {
      clearTimeout(timeout);
      if (owner === "stock" && stockRequest === controller) stockRequest = null;
      if (owner === "market" && marketRequest === controller) marketRequest = null;
    }
  }
  function queryFilters() {
    const q = new URLSearchParams({limit:"300"});
    const symbol = $("news-symbol")?.value.trim().toUpperCase();
    const category = $("news-category")?.value;
    const publisher = $("news-publisher")?.value;
    const from = $("news-from")?.value, to = $("news-to")?.value;
    if (symbol) q.set("symbol", symbol);
    if (category) q.set("category", category);
    if (publisher) q.set("publisher", publisher);
    if (from) q.set("date_from", from);
    if (to) q.set("date_to", to);
    return q;
  }
  function sourceStatus(data) {
    const publishers = Array.isArray(data.publishers) ? data.publishers : [];
    const ready = publishers.filter(item => item.status === "available" || item.status === "empty").length;
    const failed = publishers.filter(item => item.status === "unavailable");
    const empty = publishers.filter(item => item.status === "empty");
    const pending = publishers.filter(item => item.status === "pending_approval");
    const deferred = publishers.filter(item => item.status === "deferred");
    return ready + "/7 publishers available · " + (data.count ?? data.items.length) +
      " headlines · checked " + (data.retrieved_at || "unknown") +
      (empty.length ? " · no headlines: " + empty.map(item => item.publisher).join(", ") : "") +
      (failed.length ? " · unavailable: " + failed.map(item => item.publisher).join(", ") : "") +
      (pending.length ? " · access review pending: " + pending.map(item => item.publisher).join(", ") : "") +
      (deferred.length ? " · next bounded refresh: " + deferred.map(item => item.publisher).join(", ") : "");
  }
  async function loadMarket() {
    const q = queryFilters();
    status.textContent = "Checking the seven news publishers…";
    panel.replaceChildren();
    try {
      const data = await requestFeed(q, "market");
      status.textContent = sourceStatus(data) + ". Publisher timestamps are displayed as supplied.";
      renderItems(panel, data.items, "No headlines match these filters.");
    } catch (error) {
      if (error.name === "AbortError") return;
      status.textContent = (error.name === "TimeoutError" ? "TIMED OUT — " : "UNAVAILABLE — ") + error.message;
      renderItems(panel, [], "No headlines are displayed because the news service could not be reached.");
    }
  }
  async function loadStock() {
    const host = $("sd-news-items"), stockStatus = $("sd-news-status");
    if (!host || !stockStatus || !activeSymbol) return;
    const requestedSymbol = activeSymbol;
    const q = new URLSearchParams({symbol:requestedSymbol,limit:"300"});
    stockStatus.textContent = "Searching publisher headlines for " + requestedSymbol + "…";
    host.replaceChildren();
    try {
      const data = await requestFeed(q, "stock");
      if (activeSymbol !== requestedSymbol) return;
      stockStatus.textContent = sourceStatus(data) + " · company symbol " + requestedSymbol + ".";
      const sourceRows = Array.isArray(data.publishers) ? data.publishers : [];
      const available = Number(data.available_publishers || 0);
      const total = Number(data.publisher_count || sourceRows.length);
      const successful = sourceRows.length
        ? sourceRows.filter(item => item.status === "available" || item.status === "empty").length
        : available;
      const pending = sourceRows.filter(item => item.status === "pending_approval").length;
      const deferred = sourceRows.filter(item => item.status === "deferred").length;
      const emptyMessage = successful === 0 && pending > 0
        ? "Company headlines are disabled until each publisher's access, reuse and request-rate review is accepted."
        : successful === 0 && deferred > 0
          ? "Publisher checks are being split into bounded refresh batches; retry after the next refresh."
          : successful === 0
            ? "No company headlines are shown because publisher coverage is unavailable."
            : successful < total && deferred > 0
              ? "No matching headline among checked publishers; remaining approved publishers are deferred to the next bounded refresh."
              : successful < total
                ? "No matching headline among successfully checked publishers; some publishers are unavailable or empty."
                : "No publisher headline contains the exact symbol " + requestedSymbol + ".";
      renderItems(host, data.items, emptyMessage);
    } catch (error) {
      if (error.name === "AbortError" || activeSymbol !== requestedSymbol) return;
      stockStatus.textContent = (error.name === "TimeoutError" ? "TIMED OUT — " : "UNAVAILABLE — ") + error.message;
      renderItems(host, [], "Company headlines are unavailable.");
    }
  }
  addFilters();
  $("news-apply")?.addEventListener("click", loadMarket);
  $("news-refresh")?.addEventListener("click", loadMarket);
  $("news-symbol")?.addEventListener("keydown", event => { if (event.key === "Enter") loadMarket(); });
  $("news-publisher")?.addEventListener("change", loadMarket);
  $("news-category")?.addEventListener("change", loadMarket);
  $("sd-button-news")?.addEventListener("click", loadStock);
  function selectStockSymbol(value) {
    const nextSymbol = String(value || "").trim().toUpperCase();
    if (nextSymbol === activeSymbol) return;
    activeSymbol = nextSymbol;
    if (stockRequest) stockRequest.abort();
    stockRequest = null;
    const stockStatus = $("sd-news-status"), host = $("sd-news-items");
    if (stockStatus) stockStatus.textContent = activeSymbol
      ? "Publisher headlines for " + activeSymbol + " load when Company News is opened."
      : "Select a valid chart symbol.";
    if (host) host.replaceChildren();
  }
  document.addEventListener("nepse:symbol-open", event => {
    selectStockSymbol(event.detail?.symbol);
  });
  document.addEventListener("nepse-chart-data", event => {
    // Empty symbol is an explicit chart reset and must clear the prior company.
    selectStockSymbol(event.detail?.symbol);
  });
  loadMarket();
})();
