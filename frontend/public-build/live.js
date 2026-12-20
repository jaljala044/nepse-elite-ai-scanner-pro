/* Provisional live-market panel + unified company profile.
 * Polls /v1/live/* every 45s; never displays data as certified. */
"use strict";
(() => {
  const el = id => document.getElementById(id);
  let timer = null;
  let universeCache = null;
  let profileGeneration = 0, quoteGeneration = 0, floorsheetGeneration = 0;
  let activeSymbol = "";

  const fmt = (v, d = 2) => (typeof v === "number" && isFinite(v))
    ? v.toLocaleString("en-US", { maximumFractionDigits: d }) : "—";
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const pct = v => (typeof v === "number" && isFinite(v)) ? (v > 0 ? "+" : "") + fmt(v) + "%" : "—";
  function validSourceTimestamp(raw) {
    if (typeof raw !== "string") return null;
    const normalized = /Z|[+-](?:0\\d|1[0-4]):[0-5]\\d$/.test(raw) ? raw : raw + "+05:45";
    const match = normalized.match(/^(\d{4})-(\d{2})-(\d{2})T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(Z|[+-](?:0\d|1[0-4]):[0-5]\d)$/);
    if (!match) return null;
    const year = Number(match[1]), month = Number(match[2]), day = Number(match[3]);
    const offset = match[5];
    if (year < 1 || month < 1 || month > 12 || day < 1 ||
        day > new Date(Date.UTC(year, month, 0)).getUTCDate()) return null;
    if (offset !== "Z" && offset.slice(1, 3) === "14" && offset.slice(4) !== "00") return null;
    return Number.isFinite(Date.parse(normalized)) ? normalized : null;
  }

  function quoteFreshnessLabel(freshness) {
    const raw = freshness && freshness.last_updated;
    const timestamp = validSourceTimestamp(raw);
    if (!timestamp) return "FRESHNESS UNKNOWN — source timestamp unavailable or invalid";
    const age = Number.isFinite(freshness.age_seconds) && freshness.age_seconds >= 0
      ? " · " + Math.round(freshness.age_seconds / 60) + "m old" : "";
    return "as of " + esc(timestamp) + age + (freshness.stale === true ? " · STALE" : "");
  }

  async function j(url, opts) {
    const r = await fetch(url, opts ? { ...opts, cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(25000) } : { cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(25000) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }
  const post = (url, body) => j(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

  /* ---------- status ---------- */
  function renderStatus(s) {
    const host = el("live-status");
    if (!host || !s) return;
    const m = s.market || {};
    const delay = s.data_delay_seconds;
    const delayTxt = delay == null ? "unknown" : delay < 60 ? delay + "s" : Math.round(delay / 60) + "m";
    const open = m.scheduled_session === "OPEN";
    const phaseTxt = { PRE_OPEN: "pre-open", CONTINUOUS_TRADING: "continuous trading",
      CLOSING_SESSION: "closing session", AFTER_CLOSE: "after close",
      HOLIDAY_OR_NON_SESSION: "holiday / non-session" }[m.phase] || m.phase || "";
    host.innerHTML =
      `<span class="live-badge ${open ? "open" : "closed"}">${open ? "MARKET OPEN" : "MARKET CLOSED"}</span>` +
      ` <strong>Nepal time:</strong> ${esc(m.npt_datetime || "—")} (${esc(m.weekday || "")})` +
      ` · <strong>Phase:</strong> ${esc(phaseTxt)}` +
      ` · <strong>Session basis:</strong> ${esc((m.session_basis || "?").replaceAll("_", " "))}${m.calendar_evidence_status ? " (" + esc(m.calendar_evidence_status) + ")" : ""}` +
      ` · <strong>Latest quote:</strong> ${esc(s.latest_quote_timestamp || "none")}` +
      ` · <strong>Delay:</strong> ${delayTxt}` +
      ` · <strong>Symbols quoting:</strong> ${s.symbols_quoting ?? "—"}` +
      (s.stale ? ` · <span class="live-stale">STALE — ${esc(s.stale_reason || "data delayed")}</span>` : "");
  }

  /* ---------- market ---------- */
  function provenanceNote(m, keys) {
    const p = m.provenance || {};
    const times = keys.map(k => p[k]?.retrieved_at_utc).filter(Boolean).sort();
    return times.length ? `<p><small>Source retrieved: ${esc(times[times.length - 1])} UTC · payload SHA-256 recorded per file.</small></p>` : "";
  }

  function barChart(title, items, valueKey, labelKey, color) {
    // items: [{label, value}] — horizontal bars, honest scale.
    const vals = items.map(i => i.value).filter(v => typeof v === "number" && isFinite(v));
    if (!vals.length) return "";
    const max = Math.max(...vals.map(Math.abs), 1e-9);
    const w = 560, rowH = 22, pad = 4;
    const h = items.length * rowH + 8;
    let rects = "";
    items.forEach((it, i) => {
      const v = it.value;
      if (typeof v !== "number" || !isFinite(v)) return;
      const bw = Math.max(2, Math.abs(v) / max * (w / 2 - 60));
      const x = v >= 0 ? w / 2 : w / 2 - bw;
      const y = i * rowH + 2;
      rects += `<text x="4" y="${y + 15}" class="lc-label">${esc(String(it.label).slice(0, 18))}</text>` +
        `<rect x="${w / 2}" y="${y}" width="1" height="16" fill="#3a4a5c"/>` +
        `<rect x="${x}" y="${y}" width="${bw}" height="16" fill="${v >= 0 ? color : "#e08a8a"}" rx="2"/>` +
        `<text x="${v >= 0 ? x + bw + 4 : x - 4}" y="${y + 13}" class="lc-val" text-anchor="${v >= 0 ? "start" : "end"}">${fmt(v)}</text>`;
    });
    return `<h4>${esc(title)}</h4><svg viewBox="0 0 ${w} ${h}" class="live-chart" role="img" aria-label="${esc(title)}">${rects}</svg>`;
  }

  function renderMarket(m) {
    const sum = el("live-summary");
    if (sum && m.summary?.status === "ok") {
      sum.innerHTML = m.summary.data.map(x =>
        `<div class="live-stat"><small>${esc(x.detail)}</small><strong>${fmt(x.value, 0)}</strong></div>`).join("");
    } else if (sum) sum.innerHTML = '<p class="unavailable">Market summary unavailable.</p>';

    const fr = el("live-freshness");
    if (fr) fr.textContent = "Live freshness unavailable.";
    if (m.freshness?.status === "computed") {
      const f = m.freshness;
      const txt = `Live feed freshness (provisional, uncertified — separate from certified history): newest quote ${Math.round(f.newest_age_seconds / 60)}m · median ${Math.round(f.median_age_seconds / 60)}m · oldest ${Math.round(f.oldest_age_seconds / 60)}m ago · ${f.stale_symbols_gt_15min}/${f.symbols_with_timestamp} symbols older than 15 min`;
      if (fr) fr.textContent = txt;
    }
    if (typeof window.renderLiveFreshness === "function") {
      window.renderLiveFreshness({ status: "fulfilled", value: m });
    }

    const idx = el("live-indices");
    if (idx) idx.textContent = "Market indices unavailable.";
    if (idx && m.indices?.status === "ok" && Array.isArray(m.indices.data)) {
      idx.innerHTML = provenanceNote(m, ["market/indices.json"]) +
        "<table class='live-table'><thead><tr><th>Index</th><th>Value</th><th>Change</th><th>Chg %</th><th>High</th><th>Low</th><th>Prev close</th><th>Check</th><th>As of</th></tr></thead><tbody>" +
        m.indices.data.map(i => `<tr><td>${esc(i.index)}</td><td>${fmt(i.currentValue ?? i.close)}</td><td>${fmt(i.change)}</td><td>${pct(i.perChange)}</td><td>${fmt(i.high)}</td><td>${fmt(i.low)}</td><td>${fmt(i.previousClose)}</td><td class="${i.arithmetic_check === "consistent" ? "up" : "down"}">${esc(i.arithmetic_check || "?")}</td><td>${esc((i.generatedTime || "").slice(0, 16).replace("T", " "))}</td></tr>`).join("") +
        "</tbody></table>";
    }

    const br = el("live-breadth");
    if (br) br.textContent = "Market breadth unavailable.";
    if (br && m.breadth?.status === "computed_from_live_quotes") {
      br.innerHTML = `<span class="up">▲ ${m.breadth.advancing}</span> · <span class="down">▼ ${m.breadth.declining}</span> · <span>— ${m.breadth.unchanged}</span> <small>(from ${m.breadth.advancing + m.breadth.declining + m.breadth.unchanged} live quotes)</small>`;
    }

    const tops = el("live-tops");
    if (tops) tops.textContent = "Market movers unavailable.";
    if (tops && m.top_stocks?.status === "ok") {
      const t = m.top_stocks.data || {};
      const block = (title, rows, cols) => rows?.length
        ? `<h4>${title}</h4><table class="live-table"><thead><tr>${cols.map(c => `<th>${c[0]}</th>`).join("")}</tr></thead><tbody>` +
          rows.slice(0, 10).map(r => `<tr>${cols.map(c => `<td>${esc(String(c[1](r) ?? "—"))}</td>`).join("")}</tr>`).join("") + "</tbody></table>"
        : "";
      // Graphical movers: % change for top gainers and losers.
      const gainItems = (t.top_gainer || []).slice(0, 10).map(r => ({ label: r.symbol, value: r.percentageChange }));
      const lossItems = (t.top_loser || []).slice(0, 10).map(r => ({ label: r.symbol, value: r.percentageChange }));
      tops.innerHTML =
        barChart("Top gainers — % change", gainItems, null, null, "#45d6c5") +
        barChart("Top losers — % change", lossItems, null, null, "#45d6c5") +
        block("Top gainers", t.top_gainer, [["Symbol", r => r.symbol], ["LTP", r => fmt(r.ltp)], ["Chg %", r => pct(r.percentageChange)], ["Name", r => r.securityName]]) +
        block("Top losers", t.top_loser, [["Symbol", r => r.symbol], ["LTP", r => fmt(r.ltp)], ["Chg %", r => pct(r.percentageChange)], ["Name", r => r.securityName]]) +
        block("Top turnover", t.top_turnover, [["Symbol", r => r.symbol], ["Turnover", r => fmt(r.turnover, 0)], ["Close", r => fmt(r.closingPrice)], ["Name", r => r.securityName]]) +
        block("Most traded", t.top_trade, [["Symbol", r => r.symbol], ["Shares", r => fmt(r.shareTraded, 0)], ["Close", r => fmt(r.closingPrice)], ["Name", r => r.securityName]]) +
        provenanceNote(m, ["market/top_stocks.json"]);
    }

    const sec = el("live-sectors");
    if (sec) {
      const sv = Array.isArray(m.sector_values) ? m.sector_values : [];
      if (sv.length) {
        const chgItems = sv.filter(s => typeof s.previous_value === "number" && s.value)
          .map(s => ({ label: s.indexName || s.indexCode,
            value: (s.value - s.previous_value) / s.previous_value * 100 }));
        sec.innerHTML =
          barChart("Sector indices — % change vs previous session", chgItems, null, null, "#45d6c5") +
          "<table class='live-table'><thead><tr><th>Sector index</th><th>Value</th><th>Prev</th><th>Chg %</th><th>Turnover</th><th>Volume</th><th>Trades</th><th>As of</th></tr></thead><tbody>" +
          sv.map(s => {
            const chg = (typeof s.value === "number" && typeof s.previous_value === "number" && s.previous_value)
              ? pct((s.value - s.previous_value) / s.previous_value * 100) : "forming";
            return `<tr><td>${esc(s.indexName || s.indexCode)}${s.intraday_forming ? " <small>(forming)</small>" : ""}</td><td>${fmt(s.value)}</td><td>${fmt(s.previous_value)}</td><td>${chg}</td><td>${fmt(s.turnover, 0)}</td><td>${fmt(s.volume, 0)}</td><td>${fmt(s.trades, 0)}</td><td>${esc(s.as_of || "—")}</td></tr>`;
          }).join("") + "</tbody></table>" + provenanceNote(m, ["market/sector_indices.json"]);
      } else {
        sec.innerHTML = '<p class="unavailable">Sector index values unavailable — source returned metadata only.</p>';
      }
    }
  }

  async function poll() {
    try {
      const [st, mk] = await Promise.all([j("/v1/live/status"), j("/v1/live/market")]);
      renderStatus(st);
      renderMarket(mk);
      if (activeSymbol) renderQuote(activeSymbol);
      const badge = el("live-data-badge");
      if (badge) badge.textContent = st.stale ? "LIVE DATA STALE" : "LIVE (provisional)";
    } catch (e) {
      const host = el("live-status");
      if (host) host.innerHTML = `<span class="live-stale">LIVE DATA UNAVAILABLE — ${esc(e.message)}. Certified historical data unaffected.</span>`;
      renderMarket({});
      if (typeof window.renderLiveFreshness === "function") {
        window.renderLiveFreshness({ status: "rejected", reason: e });
      }
      const badge = el("live-data-badge");
      if (badge) badge.textContent = "LIVE DATA UNAVAILABLE";
      if (activeSymbol) renderQuote(activeSymbol);
    }
  }

  /* ---------- company profile ---------- */
  const FIN_LABELS = {
    eps: "EPS", pe_ratio: "P/E", pb_ratio: "P/B", price_to_book: "P/B",
    price_to_earnings: "P/E", roe: "ROE", return_on_equity: "ROE",
    revenue: "Revenue", net_income: "Net income", total_revenue: "Revenue",
    book_value: "Book value", dividend: "Dividend", market_cap: "Market cap",
    earning_per_share: "EPS", price_earnings: "P/E", price_book: "P/B"
  };
  const finVal = (metrics, unavailable, names) => {
    for (const n of names) {
      if (metrics && metrics[n] != null) return metrics[n];
    }
    return null;
  };

  async function universeEntry(symbol) {
    if (!universeCache) {
      try {
        const d = await j("/v1/universe/symbols");
        universeCache = new Map((d.symbols || []).map(s => [s.symbol, s]));
      } catch (_) { universeCache = new Map(); }
    }
    return universeCache.get(symbol) || null;
  }

  async function renderProfile(symbol) {
    const host = el("company-profile");
    if (!host) return;
    symbol = (symbol || "").trim().toUpperCase();
    const current = ++profileGeneration;
    if (!symbol) { host.hidden = true; host.innerHTML = ""; return; }
    host.hidden = false;
    host.textContent = symbol + " — Loading research profile…";
    const [universeRes, quoteRes, finRes, scanRes] = await Promise.allSettled([
      universeEntry(symbol),
      j("/v1/live/quote/" + encodeURIComponent(symbol)),
      j("/v1/research/financial-overview?symbol=" + encodeURIComponent(symbol)),
      post("/v1/scan", { symbols: [symbol], as_of: null })
    ]);
    if (current !== profileGeneration) return;
    const ue = universeRes.status === "fulfilled" ? universeRes.value : null;
    const q = quoteRes.status === "fulfilled" && quoteRes.value?.symbol === symbol ? quoteRes.value : null;
    const it = q?.intraday && q.intraday.status !== "unavailable" ? q.intraday : null;
    const fin = finRes.status === "fulfilled" && finRes.value?.symbol === symbol ? finRes.value : null;
    const horizons = {};
    if (scanRes.status === "fulfilled") {
      const r = (scanRes.value.results || []).find(row => row.symbol === symbol) || {};
      Object.assign(horizons, r.horizon_actions || {});
      horizons._status = r.data_status || r.status || "unknown";
    }
    // Financial metrics with human labels; unavailable stays unavailable.
    const finHtml = (() => {
      const sections=[fin?.valuation,fin?.fundamentals].filter(s=>s?.status==="OK");
      const find=keys=>{
        for(const section of sections)for(const k of keys){
          const raw=section.metrics?.[k]; const v=raw&&typeof raw==="object"?raw.value:raw;
          if(v!==null&&v!==undefined&&String(v).trim()!==""&&Number.isFinite(Number(v)))return Number(v);
        }
        return null;
      };
      const cell=(label,v)=>`<div class="cp-metric"><small>${label}</small><strong>${v==null?"unavailable":fmt(v)}</strong></div>`;
      return `<div class="cp-fin">${cell("EPS",find(["eps","earning_per_share","earnings_per_share"]))}${cell("P/E",find(["pe","pe_ratio","price_earnings","price_to_earnings"]))}${cell("P/B",find(["pb","pb_ratio","price_book","price_to_book"]))}${cell("Book value",find(["book_value","book_value_per_share"]))}</div>`;
    })();
    const hz = ["t_plus_2", "swing", "positional", "investment"]
      .map(k => `${k.replace("t_plus_2", "T+2")}: ${horizons[k] || "UNKNOWN"}`).join(" · ");
    const fs = q?.floorsheet_session;
    host.hidden = false;
    host.innerHTML =
      `<div class="cp-head"><strong>${esc(symbol)}</strong>` +
      (ue?.name ? ` <span>${esc(ue.name)}</span>` : "") +
      (ue?.sector ? ` <small>· ${esc(ue.sector)}</small>` : "") +
      (ue && ue.price_history !== "loaded" ? ` <small class="live-stale">· candidate only — no certified price history</small>` : "") +
      `</div>` +
      (it ? `<div class="cp-quote"><strong>LTP ${fmt(it.ltp)}</strong> ` +
        `<span class="${(it.change || 0) > 0 ? "up" : (it.change || 0) < 0 ? "down" : ""}">${(it.change || 0) > 0 ? "+" : ""}${fmt(it.change)} (${pct(it.percent_change)})</span> · ` +
        `O ${fmt(it.open)} H ${fmt(it.high)} L ${fmt(it.low)} · ` +
        `Vol ${fmt(it.volume, 0)} · Turnover ${fmt(it.turnover, 0)} · Trades ${fmt(it.trades, 0)} · Prev ${fmt(it.previous_close)}</div>` :
        `<div class="cp-quote unavailable">No live quote${it ? "" : " — symbol not in today's feed"}${fs ? ` · last floorsheet ${esc(fs.session)} close ${fmt(fs.close)}` : ""}</div>`) +
      (q ? `<div class="cp-meta"><small>Quote ${quoteFreshnessLabel(q.freshness || {})} · provisional</small></div>` : `<div class="cp-meta"><small>Quote freshness unavailable — live quote request failed.</small></div>`) +
      finHtml +
      `<div class="cp-horizons"><small>Four-horizon research (auto-scan, research-only): ${esc(hz)}</small></div>`;
  }

  /* ---------- floorsheet ---------- */
  function fsSymbolValue() {
    return (el("live-fs-symbol")?.value || el("chart-symbol")?.value || "").trim().toUpperCase();
  }

  async function loadFloorsheet() {
    const sym = fsSymbolValue();
    const host = el("live-fs-results");
    const status = el("live-fs-status");
    const current = ++floorsheetGeneration;
    if (!host) return;
    host.replaceChildren();
    if (!sym) { if (status) status.textContent = "Enter a symbol."; return; }
    const date = el("live-fs-date")?.value || "";
    if (status) status.textContent = "Loading floorsheet…";
    try {
      const q = new URLSearchParams();
      if (date) q.set("date", date);
      const d = await j("/v1/live/floorsheet/" + encodeURIComponent(sym) + (q.size ? "?" + q : ""));
      if (current !== floorsheetGeneration) return;
      if (!["ok", "no_contracts"].includes(d.status) || d.symbol !== sym) {
        host.innerHTML = "";
        if (status) status.textContent = "UNAVAILABLE — " + (d.reason || d.status) +
          (d.available_sessions?.length ? " Sessions: " + d.available_sessions.join(", ") : "");
        return;
      }
      const st = d.symbol_totals || {};
      const v = d.validation || {};
      const transactions = Array.isArray(d.transactions) ? d.transactions : null;
      const trades = Number.isSafeInteger(st.trades) && st.trades >= 0 ? st.trades : null;
      if (!transactions || trades === null || transactions.length > trades) {
        if (status) status.textContent = "UNAVAILABLE — floorsheet transaction coverage is missing or inconsistent.";
        return;
      }
      const rejectedKnown = Number.isSafeInteger(v.total) && v.total >= 0;
      const acceptedKnown = Number.isSafeInteger(v.accepted) && v.accepted >= 0;
      const sourceTradesKnown = Number.isSafeInteger(d.session_totals?.market_trades) &&
        d.session_totals.market_trades > 0;
      const verifiedZero = d.status === "no_contracts" && trades === 0 &&
        transactions.length === 0 && d.transactions_truncated !== true &&
        rejectedKnown && v.total === 0 && acceptedKnown && sourceTradesKnown &&
        v.accepted === d.session_totals.market_trades;
      const partial = d.transactions_truncated === true || transactions.length < trades ||
        !rejectedKnown || v.total > 0 ||
        (d.status === "no_contracts" && !verifiedZero);
      const coverage = partial ? "PARTIAL COVERAGE"
        : verifiedZero ? "VERIFIED ZERO IN SUPPLIED PROVISIONAL FEED"
        : "CONTRACT ROWS RETURNED";
      let html = `<p><strong>${esc(d.symbol)}</strong> · session ${esc(d.session)} · ` +
        `${fmt(st.qty, 0)} shares · ${fmt(st.amount, 0)} Rs · ${fmt(trades, 0)} trades · provisional · ${coverage}` +
        (!rejectedKnown ? ` · <span class="live-stale">validation rejection count unavailable</span>` :
          v.total > 0 ? ` · <span class="live-stale">${v.total} rows rejected by validation</span>` : "") + `</p>`;
      if (d.top_buyers?.length) html += "<h4>Top buyers (broker channels — not ownership)</h4><table class='live-table'><tbody>" +
        d.top_buyers.slice(0, 8).map(b => `<tr><td>${esc(b.name)}</td><td>${fmt(b.qty, 0)}</td></tr>`).join("") + "</tbody></table>";
      if (d.top_sellers?.length) html += "<h4>Top sellers</h4><table class='live-table'><tbody>" +
        d.top_sellers.slice(0, 8).map(b => `<tr><td>${esc(b.name)}</td><td>${fmt(b.qty, 0)}</td></tr>`).join("") + "</tbody></table>";
      html += "<h4>Transactions (latest first)</h4><div class='live-fs-scroll'><table class='live-table'><thead><tr><th>Time</th><th>Contract</th><th>Buyer</th><th>Seller</th><th>Qty</th><th>Rate</th><th>Amount</th></tr></thead><tbody>" +
        transactions.map(t => `<tr><td>${esc(t.time)}</td><td>${esc(t.contract_id)}</td><td>${esc(t.buyer.name)}</td><td>${esc(t.seller.name)}</td><td>${fmt(t.qty, 0)}</td><td>${fmt(t.rate)}</td><td>${fmt(t.amount, 0)}</td></tr>`).join("") +
        "</tbody></table></div>" + (d.transactions_truncated ? "<p><small>Showing first 2000 of " + fmt(st.trades, 0) + " trades.</small></p>" : "");
      host.innerHTML = html;
      if (status) status.textContent = coverage + " · " + trades + " contracts · session " + d.session +
        (partial ? " · some contract rows are withheld or truncated" : "") +
        (!rejectedKnown ? " · rejection count unavailable" : v.total > 0 ? ` · ${v.total} rejected` : "") +
        (verifiedZero ? " · zero is scoped to this supplied provisional feed, not certification of full-market completeness" : "");
    } catch (e) {
      if (current !== floorsheetGeneration) return;
      host.innerHTML = "";
      if (status) status.textContent = "UNAVAILABLE — " + e.message;
    }
  }

  /* ---------- symbol context sync ---------- */
  function propagateSymbol(symbol) {
    symbol = (symbol || "").trim().toUpperCase();
    if (!symbol) return;
    for (const id of ["live-fs-symbol", "broker-symbol", "financial-symbol"]) {
      const n = el(id);
      if (n) n.value = symbol;
    }
    const scan = el("scan-symbols");
    if (scan) scan.value = symbol;
  }

  /* Open a company profile for ANY candidate symbol — loaded or
   * candidate-only. Certified history, live quote, floorsheet,
   * fundamentals and scan each load independently; unsupported pieces
   * render their own unavailable state instead of blocking the profile. */
  async function openSymbol(symbol) {
    symbol = (symbol || "").trim().toUpperCase();
    if (!/^[A-Z0-9._-]{1,20}$/.test(symbol)) return false;
    activeSymbol = symbol;
    for (const id of ["chart-symbol", "broker-symbol", "live-fs-symbol",
                      "financial-symbol", "scan-symbols"]) {
      const n = el(id);
      if (n) n.value = symbol;
    }
    document.dispatchEvent(new CustomEvent("nepse:symbol-open", {detail:{symbol}}));
    renderProfile(symbol);
    renderQuote(symbol);
    loadFloorsheet();
    // Profile renders async — scroll once it is visible.
    setTimeout(() => {
      if (activeSymbol !== symbol) return;
      const detail = el("stock-details");
      const p = el("company-profile");
      const target = detail && !detail.hidden ? detail : (p && !p.hidden) ? p : document.querySelector("main");
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 120);
    return true;
  }
  window.__nepseOpenSymbol = openSymbol;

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
    const chartSym = el("chart-symbol");
    const onSymbol = () => {
      const v = (chartSym?.value || "").trim().toUpperCase();
      if (v === activeSymbol) return;
      activeSymbol = v;
      propagateSymbol(v);
      if (v) document.dispatchEvent(new CustomEvent("nepse:symbol-open", {detail:{symbol:v}}));
      renderProfile(v);
      renderQuote(v);
      loadFloorsheet();
    };
    if (chartSym) {
      chartSym.addEventListener("change", onSymbol);
      chartSym.addEventListener("input", () => { /* profile updates on change/blur only */ });
    }
    const chartLoad = el("chart-load");
    if (chartLoad) chartLoad.addEventListener("click", onSymbol);
    // Broker symbol changes also drive the profile.
    const brokerSym = el("broker-symbol");
    if (brokerSym) brokerSym.addEventListener("change", () => {
      const v = brokerSym.value.trim().toUpperCase();
      if (v && !(chartSym?.value || "").trim()) { if (chartSym) chartSym.value = v; onSymbol(); }
    });
  }

  function renderQuote(symbol) {
    const host = el("live-quote-strip");
    if (!host) return;
    symbol = (symbol || "").trim().toUpperCase();
    const current = ++quoteGeneration;
    if (!symbol) { host.innerHTML = '<span class="unavailable">Select a symbol to see its provisional live quote.</span>'; return; }
    host.textContent = "Loading "+symbol+" provisional quote…";
    j("/v1/live/quote/" + encodeURIComponent(symbol)).then(q => {
      if (current !== quoteGeneration) return;
      if (q?.symbol !== symbol) throw Error("quote symbol mismatch");
      const it = q?.intraday;
      const fs = q?.floorsheet_session;
      if (!it || it.status === "unavailable") {
        host.innerHTML = `<span class="unavailable">No live quote for this symbol${it?.reason ? " — " + esc(it.reason) : ""}.</span>` +
          (fs ? ` <span>Last floorsheet session ${esc(fs.session)}: close ${fmt(fs.close)} · ${fmt(fs.volume, 0)} sh · ${fmt(fs.trades, 0)} trades (provisional)</span>` : "");
        return;
      }
      const chgCls = (it.change || 0) > 0 ? "up" : (it.change || 0) < 0 ? "down" : "";
      const f = q.freshness || {};
      host.innerHTML =
        `<strong>LTP ${fmt(it.ltp)}</strong> ` +
        `<span class="${chgCls}">${(it.change || 0) > 0 ? "+" : ""}${fmt(it.change)} (${pct(it.percent_change)})</span> · ` +
        `O ${fmt(it.open)} H ${fmt(it.high)} L ${fmt(it.low)} · ` +
        `Vol ${fmt(it.volume, 0)} · Turnover ${fmt(it.turnover, 0)} · Trades ${fmt(it.trades, 0)} · ` +
        `Prev close ${fmt(it.previous_close)}` +
        ` · <small>${quoteFreshnessLabel(f)}</small>` +
        (fs ? ` <br><small>Last floorsheet ${esc(fs.session)}: O ${fmt(fs.open)} H ${fmt(fs.high)} L ${fmt(fs.low)} C ${fmt(fs.close)} · ${fmt(fs.volume, 0)} sh · ${fmt(fs.amount, 0)} Rs · ${fmt(fs.trades, 0)} trades</small>` : "");
    }).catch(e => {
      if (current !== quoteGeneration) return;
      host.innerHTML = `<span class="unavailable">Live quote unavailable — ${esc(e.message)}</span>`;
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
