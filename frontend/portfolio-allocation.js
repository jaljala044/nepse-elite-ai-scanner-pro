"use strict";
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.NepsePortfolioAllocation = api;
})(typeof globalThis === "object" ? globalThis : this, function () {
  function parseDecimal(value) {
    const match = /^([+]?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(String(value ?? "").trim());
    if (!match) return null;
    const exponent = Number(match[4] || 0);
    if (!Number.isSafeInteger(exponent) || Math.abs(exponent) > 1000) return null;
    const digits = (match[2] + (match[3] || "")).replace(/^0+(?=\d)/, "");
    const decimalPlaces = (match[3] || "").length - exponent;
    if (decimalPlaces < 0) return { digits: BigInt(digits || "0") * (10n ** BigInt(-decimalPlaces)), scale: 0 };
    return { digits: BigInt(digits || "0"), scale: decimalPlaces };
  }

  function allocation(positions) {
    if (!Array.isArray(positions)) return null;
    if (!positions.length) return [];
    const seen = new Set();
    const parsed = [];
    let maxScale = 0;
    for (const position of positions) {
      const symbol = String(position?.symbol || "").trim().toUpperCase();
      const amount = parseDecimal(position?.cost_basis);
      if (!/^[A-Z0-9]{1,20}$/.test(symbol) || seen.has(symbol) || !amount) return null;
      seen.add(symbol);
      if (position?.quantity !== undefined) {
        const quantity = parseDecimal(position.quantity);
        if (!quantity) return null;
        if (quantity.digits === 0n && amount.digits === 0n) continue;
        if (quantity.digits === 0n || amount.digits <= 0n) return null;
      } else if (amount.digits <= 0n) return null;
      maxScale = Math.max(maxScale, amount.scale);
      parsed.push({ symbol, cost_basis: String(position.cost_basis), amount });
    }
    if (parsed.length === 0) return [];
    const normalized = parsed.map(item => ({
      symbol: item.symbol,
      cost_basis: item.cost_basis,
      value: item.amount.digits * (10n ** BigInt(maxScale - item.amount.scale))
    }));
    const total = normalized.reduce((sum, item) => sum + item.value, 0n);
    if (total <= 0n) return null;
    const shares = normalized.map(item => {
      const numerator = item.value * 10000n;
      return { symbol: item.symbol, cost_basis: item.cost_basis, share_bps: Number(numerator / total), remainder: numerator % total };
    });
    // Largest-remainder apportionment keeps displayed shares at exactly 100.00%.
    const unassigned = 10000 - shares.reduce((sum, item) => sum + item.share_bps, 0);
    const remainderOrder = [...shares].sort((a, b) => a.remainder === b.remainder ? a.symbol.localeCompare(b.symbol) : a.remainder > b.remainder ? -1 : 1);
    for (let index = 0; index < unassigned; index += 1) remainderOrder[index].share_bps += 1;
    return shares.map(({ remainder, ...item }) => item).sort((a, b) => b.share_bps - a.share_bps || a.symbol.localeCompare(b.symbol));
  }

  function percent(shareBps) {
    if (!Number.isInteger(shareBps) || shareBps < 0 || shareBps > 10000) return "UNKNOWN";
    return Math.floor(shareBps / 100) + "." + String(shareBps % 100).padStart(2, "0") + "%";
  }

  // Descriptive concentration of recorded acquisition cost, not market-value
  // exposure, volatility, suitability or an investment-risk score.
  function concentration(rows) {
    if (!Array.isArray(rows) || rows.length === 0) return null;
    // Recompute and compare the supplied shares so this helper cannot accept a
    // detached/tampered percentage array unrelated to the underlying ledger.
    const canonical = allocation(rows);
    if (!canonical || canonical.length !== rows.length) return null;
    const expected = new Map(canonical.map(row => [row.symbol, row.share_bps]));
    if (rows.some(row => expected.get(String(row?.symbol || "").trim().toUpperCase()) !== row?.share_bps)) return null;
    const seen = new Set();
    let totalBps = 0;
    let squares = 0n;
    let largest = null;
    for (const row of canonical) {
      const symbol = row.symbol;
      const share = row.share_bps;
      if (!/^[A-Z0-9]{1,20}$/.test(symbol) || seen.has(symbol)
          || !Number.isInteger(share) || share < 0 || share > 10000) return null;
      seen.add(symbol);
      totalBps += share;
      const value = BigInt(share);
      squares += value * value;
      if (!largest || share > largest.share_bps
          || (share === largest.share_bps && symbol.localeCompare(largest.symbol) < 0)) {
        largest = { symbol, share_bps: share };
      }
    }
    if (totalBps !== 10000 || squares <= 0n) return null;
    const hhiBps = Number((squares + 5000n) / 10000n);
    const effectivePositionsCenti = Number((10000000000n + squares / 2n) / squares);
    if (!Number.isSafeInteger(hhiBps) || !Number.isSafeInteger(effectivePositionsCenti)) return null;
    return {
      position_count: rows.length,
      largest_symbol: largest.symbol,
      largest_share_bps: largest.share_bps,
      hhi_bps: hhiBps,
      effective_positions_centi: effectivePositionsCenti
    };
  }

  function effectivePositions(value) {
    if (!Number.isSafeInteger(value) || value < 100 || value > 1000000) return "UNKNOWN";
    return Math.floor(value / 100) + "." + String(value % 100).padStart(2, "0");
  }

  return Object.freeze({ allocation, percent, concentration, effectivePositions });
});
