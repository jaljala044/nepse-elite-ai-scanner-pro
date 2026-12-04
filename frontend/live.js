/* Provisional live-market panel — uncertified research data only.
 * Polls /v1/live/* every 45s; never displays data as certified. */
"use strict";
(() => {
  const el = id => document.getElementById(id);
  const NPT = "Asia/Kathmandu";
  let timer = null;
  let fsSymbol = "";
  let fsDate = "";

  const fmt = (v, d = 2) => (typeof v === "number" && isFinite(v))
    ? v.toLocaleString("en-US", { maximumFractionDigits: d }) : "—";
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  async function j(url) {
    const r = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(20000) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  function renderStatus(s) {
    const host = el("live-status");
    if (!host || !s) return;
    const m = s.market || {};
    const delay = s.data_delay_seconds;
    const delayTxt = delay == null ? "unknown" : delay < 60 ? delay + "s" : Math.round(delay / 60) + "m";
    // Trust the computed Sun–Thu 10:15–15:15 NPT schedule for open/closed;
    // the upstream status file can be stale after the session ends.
    const open = m.scheduled_session === "OPEN";
    const srcNote = s.source_is_open === true && !open ? " (source last reported open — feed may be stale)" : "";
    host.innerHTML =
      `<span class="live-badge ${open ? "open" : "closed"}">${open ? "MARKET OPEN" : "MARKET CLOSED"}</span>` + srcNote +
      ` <strong>Nepal time:</strong> ${esc(m.npt_datetime || "—")} (${esc(m.weekday || "")})` +
      ` · <strong>Computed session:</strong> ${esc(m.scheduled_session || "UNKNOWN")}` +
      ` · <strong>Latest quote:</strong> ${esc(s.latest_quote_timestamp || "none")}` +
      ` · <strong>Delay:</strong> ${delayTxt}` +
      ` · <strong>Symbols quoting:</strong> ${s.symbols_quoting ?? "—"}` +
      (s.stale ? ` · <span class="live-stale">STALE — ${esc(s.stale_reason || "data delayed")}</span>` : "");
  }

  function renderMarket(m) {
    const sum = el("live-summary");
    if (sum && m.summary?.status === "ok") {
      sum.innerHTML = m.summary.data.map(x =>
        `<div class="live-stat"><small>${esc(x.detail)}</small><strong>${fmt(x.value, 0)}</strong></div>`).join("");
    } else if (sum) sum.innerHTML = '<p class="unavailable">Market summary unavailable.</p>';

    const idx = el("live-indices");
    if (idx && m.indices?.status === "ok" && Array.isArray(m.indices.data)) {
      idx.innerHTML = "<table class='live-table'><thead><tr><th>Index</th><th>Close</th><th>Change</th><th>Chg %</th><th>High</th><th>Low</th><th>Prev close</th></tr></thead><tbody>" +
        m.indices.data.map(i => `<tr><td>${esc(i.index)}</td><td>${fmt(i.close)}</td><td>${fmt(i.change)}</td><td>${fmt(i.perChange)}%</td><td>${fmt(i.high)}</td><td>${fmt(i.low)}</td><td>${fmt(i.previousClose)}</td></tr>`).join("") +
        "</tbody></table>";
    }

    const br = el("live-breadth");
    if (br && m.breadth?.status === "computed_from_live_quotes") {
      br.innerHTML = `<span class="up">▲ ${m.breadth.advancing}</span> · <span class="down">▼ ${m.breadth.declining}</span> · <span>— ${m.breadth.unchanged}</span> <small>(from ${m.breadth.advancing + m.breadth.declining + m.breadth.unchanged} live quotes)</small>`;
    }

    const tops = el("live-tops");
    if (tops && m.top_stocks?.status === "ok") {
      const t = m.top_stocks.data || {};
      const block = (title, rows, cols) => rows?.length
        ? `<h4>${title}</h4><table class="live-table"><thead><tr>${cols.map(c => `<th>${c[0]}</th>`).join("")}</tr></thead><tbody>` +
          rows.slice(0, 10).map(r => `<tr>${cols.map(c => `<td>${esc(String(c[1](r) ?? "—"))}</td>`).join("")}</tr>`).join("") + "</tbody></table>"
        : "";
      tops.innerHTML =
        block("Top gainers", t.top_gainer, [["Symbol", r => r.symbol], ["LTP", r => fmt(r.ltp)], ["Chg %", r => fmt(r.percentageChange) + "%"], ["Name", r => r.securityName]]) +
        block("Top losers", t.top_loser, [["Symbol", r => r.symbol], ["LTP", r => fmt(r.ltp)], ["Chg %", r => fmt(r.percentageChange) + "%"], ["Name", r => r.securityName]]) +
        block("Top turnover", t.top_turnover, [["Symbol", r => r.symbol], ["Turnover", r => fmt(r.turnover, 0)], ["Close", r => fmt(r.closingPrice)], ["Name", r => r.securityName]]) +
        block("Most traded", t.top_trade, [["Symbol", r => r.symbol], ["Shares", r => fmt(r.shareTraded, 0)], ["Close", r => fmt(r.closingPrice)], ["Name", r => r.securityName]]);
    }

    const sec = el("live-sectors");
    if (sec && m.sector_indices?.status === "ok" && Array.isArray(m.sector_indices.data)) {
      sec.innerHTML = "<table class='live-table'><thead><tr><th>Sector index</th><th>Value</th><th>Change</th><th>Chg %</th></tr></thead><tbody>" +
        m.sector_indices.data.map(s => `<tr><td>${esc(s.indexName || s.indexCode)}</td><td>${fmt(s.value ?? s.close)}</td><td>${fmt(s.change ?? s.pointChange)}</td><td>${fmt(s.percentageChange ?? s.perChange)}%</td></tr>`).join("") +
        "</tbody></table>";
    }
  }

  async function poll() {
    try {
      const [st, mk] = await Promise.all([j("/v1/live/status"), j("/v1/live/market")]);
      renderStatus(st);
      renderMarket(mk);
      const badge = el("live-data-badge");
      if (badge) badge.textContent = st.stale ? "LIVE DATA STALE" : "LIVE (provisional)";
    } catch (e) {
      const host = el("live-status");
      if (host) host.innerHTML = `<span class="live-stale">LIVE DATA UNAVAILABLE — ${esc(e.message)}. Certified historical data unaffected.</span>`;
    }
  }

  function renderQuote(q) {
    const host = el("live-quote-strip");
    if (!host) return;
    const it = q?.intraday;
    const fs = q?.floorsheet_session;
    if (!it || it.status === "unavailable") {
      host.innerHTML = `<span class="unavailable">No live quote for this symbol${it?.reason ? " — " + esc(it.reason) : ""}.</span>` +
        (fs ? ` <span>Last floorsheet session ${esc(fs.session)}: close ${fmt(fs.close)} · ${fmt(fs.volume, 0)} sh · ${fmt(fs.trades, 0)} trades (provisional)</span>` : "");
      return;
    }
    const chgCls = (it.change || 0) > 0 ? "up" : (it.change || 0) < 0 ? "down" : "";
    host.innerHTML =
      `<strong>LTP ${fmt(it.ltp)}</strong> ` +
      `<span class="${chgCls}">${(it.change || 0) > 0 ? "+" : ""}${fmt(it.change)} (${fmt(it.percent_change)}%)</span> · ` +
      `O ${fmt(it.high === undefined ? it.ltp : it.open ?? it.ltp)} H ${fmt(it.high)} L ${fmt(it.low)} · ` +
      `Vol ${fmt(it.volume, 0)} · Turnover ${fmt(it.turnover, 0)} · Trades ${fmt(it.trades, 0)} · ` +
      `Prev close ${fmt(it.previous_close)} · <small>as of ${esc(it.last_updated || "?")} (provisional)</small>` +
      (fs ? ` <br><small>Last floorsheet ${esc(fs.session)}: O ${fmt(fs.open)} H ${fmt(fs.high)} L ${fmt(fs.low)} C ${fmt(fs.close)} · ${fmt(fs.volume, 0)} sh · ${fmt(fs.amount, 0)} Rs · ${fmt(fs.trades, 0)} trades</small>` : "");
  }

  async function loadQuote(symbol) {
    symbol = (symbol || "").trim().toUpperCase();
    const host = el("live-quote-strip");
    if (!host) return;
    if (!symbol) { host.innerHTML = '<span class="unavailable">Select a symbol to see its provisional live quote.</span>'; return; }
    try {
      renderQuote(await j("/v1/live/quote/" + encodeURIComponent(symbol)));
    } catch (e) {
      host.innerHTML = `<span class="unavailable">Live quote unavailable — ${esc(e.message)}</span>`;
    }
  }

  function fsSymbolValue() {
    const v = el("live-fs-symbol")?.value || el("chart-symbol")?.value || "";
    return v.trim().toUpperCase();
  }

  async function loadFloorsheet() {
    const sym = fsSymbolValue();
    const host = el("live-fs-results");
    const status = el("live-fs-status");
    if (!host) return;
    if (!sym) { if (status) status.textContent = "Enter a symbol."; return; }
    fsSymbol = sym; fsDate = el("live-fs-date")?.value || "";
    if (status) status.textContent = "Loading floorsheet…";
    try {
      const q = new URLSearchParams();
      if (fsDate) q.set("date", fsDate);
      const d = await j("/v1/live/floorsheet/" + encodeURIComponent(sym) + (q.size ? "?" + q : ""));
      if (d.status !== "ok") {
        host.innerHTML = "";
        if (status) status.textContent = "UNAVAILABLE — " + (d.reason || d.status) +
          (d.available_sessions?.length ? " Sessions: " + d.available_sessions.join(", ") : "");
        return;
      }
      const st = d.symbol_totals || {};
      let html = `<p><strong>${esc(d.symbol)}</strong> · session ${esc(d.session)} · ` +
        `${fmt(st.qty, 0)} shares · ${fmt(st.amount, 0)} Rs · ${fmt(st.trades, 0)} trades · provisional</p>`;
      if (d.top_buyers?.length) html += "<h4>Top buyers (broker channels — not ownership)</h4><table class='live-table'><tbody>" +
        d.top_buyers.slice(0, 8).map(b => `<tr><td>${esc(b.name)}</td><td>${fmt(b.qty, 0)}</td></tr>`).join("") + "</tbody></table>";
      if (d.top_sellers?.length) html += "<h4>Top sellers</h4><table class='live-table'><tbody>" +
        d.top_sellers.slice(0, 8).map(b => `<tr><td>${esc(b.name)}</td><td>${fmt(b.qty, 0)}</td></tr>`).join("") + "</tbody></table>";
      html += "<h4>Transactions (latest first)</h4><div class='live-fs-scroll'><table class='live-table'><thead><tr><th>Time</th><th>Contract</th><th>Buyer</th><th>Seller</th><th>Qty</th><th>Rate</th><th>Amount</th></tr></thead><tbody>" +
        (d.transactions || []).map(t => `<tr><td>${esc(t.time)}</td><td>${t.contract_id}</td><td>${esc(t.buyer.name)}</td><td>${esc(t.seller.name)}</td><td>${fmt(t.qty, 0)}</td><td>${fmt(t.rate)}</td><td>${fmt(t.amount, 0)}</td></tr>`).join("") +
        "</tbody></table></div>" + (d.transactions_truncated ? "<p><small>Showing first 2000 of " + fmt(st.trades, 0) + " trades.</small></p>" : "");
      host.innerHTML = html;
      if (status) status.textContent = d.status === "ok" ? `${st.trades} contracts · session ${d.session}` : "No contracts.";
    } catch (e) {
      host.innerHTML = "";
      if (status) status.textContent = "UNAVAILABLE — " + e.message;
    }
  }

  // Wire up on DOMContentLoaded (scripts load deferred at end of body).
  function init() {
    if (!el("live-status")) return;
    poll();
    timer = setInterval(poll, 45000);
    const rf = el("live-refresh");
    if (rf) rf.addEventListener("click", async () => {
      rf.disabled = true;
      try { await j("/v1/live/refresh"); } catch (_) { /* rate-limited or offline */ }
      await poll();
      rf.disabled = false;
    });
    const run = el("live-fs-run");
    if (run) run.addEventListener("click", loadFloorsheet);
    const sym = el("live-fs-symbol");
    if (sym) sym.addEventListener("keydown", e => { if (e.key === "Enter") loadFloorsheet(); });
    // Track the chart symbol for the quote strip.
    const chartSym = el("chart-symbol");
    if (chartSym) chartSym.addEventListener("change", () => loadQuote(chartSym.value));
    const chartLoad = el("chart-load");
    if (chartLoad) chartLoad.addEventListener("click", () => loadQuote(el("chart-symbol")?.value));
    // Seed floorsheet symbol from chart field when empty.
    const fsSymEl = el("live-fs-symbol");
    if (fsSymEl && chartSym && !fsSymEl.value) {
      const sync = () => { if (!fsSymEl.value && chartSym.value) fsSymEl.value = chartSym.value; };
      chartSym.addEventListener("change", sync);
      chartLoad?.addEventListener("click", sync);
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
