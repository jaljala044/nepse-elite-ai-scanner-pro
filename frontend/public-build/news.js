/* NEPSE news and notices: source-linked, read-only, fail-closed rendering. */
"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const panel = $("news-items");
  const status = $("news-status");
  if (!panel || !status) return;
  const categories = ["AGM/SGM","Dividend","Rights","Book closure","Financial reports",
    "Trading halt/resumption","Listing/delisting","Appointment","NEPSE circular/news","General"];
  let activeSymbol = "";
  let stockRequest = null;
  let marketRequest = null;

  function option(label, value) {
    const node = document.createElement("option");
    node.value = value; node.textContent = label; return node;
  }
  function addFilters() {
    const select = $("news-category");
    if (select && select.options.length <= 1) {
      categories.forEach(value => select.append(option(value, value)));
    }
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
      host.append(textNode("p", "news-empty", emptyMessage || "No matching news records are available."));
      return;
    }
    const fragment = document.createDocumentFragment();
    rows.forEach(item => {
      const article = document.createElement("article");
      article.className = "news-card";
      const meta = textNode("div", "news-meta",
        [item.symbol || "MARKET", item.category || "General",
          item.record_type || "notice", "THIRD-PARTY MIRROR"].join(" · "));
      const heading = textNode("h3", "", item.title);
      const timing = item.published_at
        ? "Published " + item.published_at
        : item.timestamp_status === "timezone_missing"
          ? "Source supplied a publication time, but no timezone; exact time is unverified."
          : item.published_date
            ? "Source date " + item.published_date + " (time not supplied)."
            : "Publication time/date not supplied by source.";
      const retrieved = textNode("p", "news-timing", timing + " · Retrieved " + (item.retrieved_at || "unknown"));
      const links = document.createElement("div");
      links.className = "news-links";
      if (item.attachment_url) {
        const a = textNode("a", "", "Open NEPSE-hosted attachment (not independently verified)");
        a.href = item.attachment_url; a.target = "_blank"; a.rel = "noopener noreferrer";
        links.append(a);
      }
      const source = textNode("a", "", "View source dataset");
      source.href = item.source_record_url; source.target = "_blank"; source.rel = "noopener noreferrer";
      links.append(source);
      article.append(meta, heading);
      article.append(retrieved, links);
      fragment.append(article);
    });
    host.append(fragment);
  }
  async function requestFeed(query, requestOwner) {
    const controller = new AbortController();
    if (requestOwner === "stock") {
      if (stockRequest) stockRequest.abort();
      stockRequest = controller;
    } else {
      if (marketRequest) marketRequest.abort();
      marketRequest = controller;
    }
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch("/v1/news?" + query.toString(), {
        cache: "no-store", signal: controller.signal, headers: {"Accept":"application/json"}
      });
      if (!response.ok) throw new Error("News service returned HTTP " + response.status);
      const data = await response.json();
      if (data.status !== "available" || !Array.isArray(data.items)) {
        throw new Error("News feed is unavailable; no records are being displayed as current.");
      }
      return data;
    } finally {
      clearTimeout(timeout);
      if (requestOwner === "stock" && stockRequest === controller) stockRequest = null;
      if (requestOwner === "market" && marketRequest === controller) marketRequest = null;
    }
  }
  async function loadMarket() {
    const q = new URLSearchParams({limit:"300"});
    const symbol = $("news-symbol")?.value.trim().toUpperCase();
    const category = $("news-category")?.value;
    const type = $("news-type")?.value;
    const from = $("news-from")?.value, to = $("news-to")?.value;
    if (symbol) q.set("symbol", symbol);
    if (category) q.set("category", category);
    if (type) q.set("record_type", type);
    if (from) q.set("date_from", from);
    if (to) q.set("date_to", to);
    status.textContent = "Loading source-linked notices and disclosures…";
    panel.replaceChildren();
    try {
      const data = await requestFeed(q, "market");
      const count = data.count ?? data.items.length;
      const failedFeeds = Array.isArray(data.errors) ? data.errors.length : 0;
      status.textContent = count + " records · " + data.source + " · retrieved " + data.retrieved_at +
        " · source freshness not independently verified" + (failedFeeds ? " · " + failedFeeds + " source feed(s) unavailable" : "") + ".";
      renderItems(panel, data.items, "No records match these filters.");
    } catch (error) {
      if (error.name === "AbortError") return;
      status.textContent = "UNAVAILABLE — " + error.message;
      renderItems(panel, [], "No news data is being shown because the feed could not be verified.");
    }
  }
  async function loadStock() {
    const host = $("sd-news-items"), stockStatus = $("sd-news-status");
    if (!host || !stockStatus || !activeSymbol) return;
    const q = new URLSearchParams({symbol:activeSymbol,limit:"300"});
    stockStatus.textContent = "Loading disclosures for " + activeSymbol + "…";
    host.replaceChildren();
    try {
      const data = await requestFeed(q, "stock");
      const failedFeeds = Array.isArray(data.errors) ? data.errors.length : 0;
      stockStatus.textContent = data.count + " records for " + activeSymbol +
        " · source freshness not independently verified" + (failedFeeds ? " · " + failedFeeds + " source feed(s) unavailable" : "") + ".";
      renderItems(host, data.items, "No notices for " + activeSymbol + " are available in this feed.");
    } catch (error) {
      if (error.name === "AbortError") return;
      stockStatus.textContent = "UNAVAILABLE — " + error.message;
      renderItems(host, [], "No stock-specific news is being shown.");
    }
  }
  addFilters();
  $("news-apply")?.addEventListener("click", loadMarket);
  $("news-refresh")?.addEventListener("click", loadMarket);
  $("news-symbol")?.addEventListener("keydown", e => { if (e.key === "Enter") loadMarket(); });
  $("sd-button-news")?.addEventListener("click", loadStock);
  document.addEventListener("nepse:symbol-open", event => {
    activeSymbol = String(event.detail?.symbol || "").trim().toUpperCase();
    if (stockRequest) stockRequest.abort();
    stockRequest = null;
    const stockStatus = $("sd-news-status"), host = $("sd-news-items");
    if (stockStatus) stockStatus.textContent = activeSymbol
      ? "News for " + activeSymbol + " loads when the News tab is opened."
      : "Select a valid symbol.";
    if (host) host.replaceChildren();
  });
  loadMarket();
})();
