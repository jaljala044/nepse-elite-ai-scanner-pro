"use strict";
(() => {
  const manifestUrl = "https://raw.githubusercontent.com/jaljala044/nepse-elite-ai-scanner-pro/main/data/reference/nepse_active_equity_manifest_2026-11-26.csv";
  const historyBase = "https://raw.githubusercontent.com/jaljala044/nepse-smc-data/main/03_stock_charts_ohlcv/";
  function parseCsv(text) {
    return text.trim().split(/\r?\n/).slice(1).map(line => {
      const parts = line.split(",");
      return parts;
    });
  }
  async function loadUniverse() {
    const response = await fetch(manifestUrl, {cache:"no-store", signal:AbortSignal.timeout(12000)});
    if (!response.ok) throw new Error("GitHub candidate manifest unavailable");
    const text = await response.text();
    const lines = text.trim().split(/\r?\n/);
    if (lines.length !== 282 || lines[0] !== "symbol,security_id,security_name,sector,instrument_type,status,observed_on,source,source_url,source_snapshot_sha256") {
      throw new Error("Candidate manifest contract mismatch");
    }
    const symbols = [];
    for (const line of lines.slice(1)) {
      const p = line.split(",");
      const tail = p.slice(-6);
      if (p.length < 10 || tail[0] !== "Equity" || tail[1] !== "Active" || tail[2] !== "2026-11-26" || tail[3] !== "NepseAlpha" || !/^[A-Z0-9._-]{1,20}$/.test(p[0])) {
        throw new Error("Candidate manifest row failed validation");
      }
      symbols.push(p[0]);
    }
    if (new Set(symbols).size !== 281) throw new Error("Candidate manifest contains duplicate symbols");
    return {symbols: symbols.sort(), count: symbols.length, observedOn:"2026-11-26", source:"NepseAlpha", status:"secondary_candidate_snapshot"};
  }
  async function loadHistory(symbol, cutoff) {
    if (!/^[A-Z0-9.-]{1,16}$/.test(symbol)) throw new Error("Invalid symbol");
    const response = await fetch(historyBase + encodeURIComponent(symbol) + "_OHLCV.csv", {cache:"no-store", signal:AbortSignal.timeout(15000)});
    if (!response.ok) throw new Error("No GitHub OHLCV archive for " + symbol);
    const text = await response.text(), lines = text.trim().split(/\r?\n/);
    if (lines[0] !== "Date,Open,High,Low,Close,Volume") throw new Error("Unexpected OHLCV archive schema");
    const rows = [];
    for (const line of lines.slice(1)) {
      const p = line.split(",");
      if (p.length !== 6 || !/^\d{4}-\d{2}-\d{2}$/.test(p[0])) continue;
      const row = {date:p[0],open:Number(p[1]),high:Number(p[2]),low:Number(p[3]),close:Number(p[4]),volume:Number(p[5])};
      if (cutoff && row.date > cutoff) continue;
      if (![row.open,row.high,row.low,row.close,row.volume].every(Number.isFinite) || row.low <= 0 || row.volume < 0 || row.high < Math.max(row.open,row.close,row.low) || row.low > Math.min(row.open,row.close)) continue;
      rows.push(row);
    }
    if (!rows.length) throw new Error("No valid archived OHLCV rows for " + symbol);
    return {rows, source:"jaljala044/nepse-smc-data", status:"historical_archive_unverified", latest:rows[rows.length-1].date};
  }
  window.NepseGithubData = Object.freeze({loadUniverse, loadHistory});
})();
