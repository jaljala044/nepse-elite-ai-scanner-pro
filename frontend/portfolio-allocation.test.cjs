"use strict";
const assert = require("node:assert/strict");
const { allocation, percent, concentration, effectivePositions } = require("./portfolio-allocation.js");

assert.deepEqual(allocation([
  { symbol: "CFCL", cost_basis: "1482500" },
  { symbol: "NABIL", cost_basis: "741250" },
]), [
  { symbol: "CFCL", cost_basis: "1482500", share_bps: 6667 },
  { symbol: "NABIL", cost_basis: "741250", share_bps: 3333 },
]);
assert.deepEqual(allocation([
  { symbol: "A", cost_basis: "1.25" },
  { symbol: "B", cost_basis: "2.5" },
]), [
  { symbol: "B", cost_basis: "2.5", share_bps: 6667 },
  { symbol: "A", cost_basis: "1.25", share_bps: 3333 },
]);
assert.deepEqual(allocation([{ symbol: "A", cost_basis: "1e3" }, { symbol: "B", cost_basis: "1" }]), [
  { symbol: "A", cost_basis: "1e3", share_bps: 9990 },
  { symbol: "B", cost_basis: "1", share_bps: 10 },
]);
for (const invalid of [
  null, [{ symbol: "A", cost_basis: "0" }],
  [{ symbol: "A", cost_basis: "-1" }],
  [{ symbol: "A", cost_basis: "NaN" }],
  [{ symbol: "A", cost_basis: "Infinity" }],
  [{ symbol: "A", cost_basis: "1" }, { symbol: "A", cost_basis: "2" }],
  [{ symbol: "bad symbol", cost_basis: "1" }],
]) assert.equal(allocation(invalid), null);
assert.deepEqual(allocation([]), []);
assert.deepEqual(allocation([
  { symbol: "CLOSED", quantity: "0", cost_basis: "0" },
  { symbol: "OPEN", quantity: "5", cost_basis: "500" }
]), [{ symbol: "OPEN", cost_basis: "500", share_bps: 10000 }]);
assert.deepEqual(allocation([
  { symbol: "CLOSEDA", quantity: "0", cost_basis: "0" },
  { symbol: "CLOSEDB", quantity: "0.0", cost_basis: "0.00" }
]), []);
assert.equal(allocation([{ symbol: "INVALID_CLOSED", quantity: "0", cost_basis: "1" }]), null);
assert.equal(allocation([{ symbol: "INVALID_OPEN", quantity: "2", cost_basis: "0" }]), null);
assert.deepEqual(allocation([
  { symbol: "CLOSEDNUM", quantity: 0, cost_basis: 0 },
  { symbol: "OPENNUM", quantity: 10, cost_basis: "1000" }
]), [{ symbol: "OPENNUM", cost_basis: "1000", share_bps: 10000 }]);
const thirds = allocation([{symbol:"AAA",cost_basis:"1"},{symbol:"BBB",cost_basis:"1"},{symbol:"CCC",cost_basis:"1"}]);
assert.deepEqual(thirds,[{symbol:"AAA",cost_basis:"1",share_bps:3334},{symbol:"BBB",cost_basis:"1",share_bps:3333},{symbol:"CCC",cost_basis:"1",share_bps:3333}]);
assert.equal(thirds.reduce((sum,item)=>sum+item.share_bps,0),10000);
const six = allocation(["A","B","C","D","E","F"].map(symbol=>({symbol,cost_basis:"1"})));
assert.equal(six.reduce((sum,item)=>sum+item.share_bps,0),10000);
for (let count = 1; count <= 100; count += 1) {
  const equalCost = Array.from({length:count},(_,index)=>({symbol:`S${String(index).padStart(3,"0")}`,cost_basis:"1"}));
  const result = allocation(equalCost);
  assert.equal(result.reduce((sum,item)=>sum+item.share_bps,0),10000,`allocation total for ${count} positions`);
  assert.deepEqual(allocation([...equalCost].reverse()),result,`input-order invariance for ${count} positions`);
}
assert.equal(percent(6667), "66.67%");
assert.equal(percent(0), "0.00%");
assert.equal(percent(10001), "UNKNOWN");
console.log("portfolio ledger allocation: 14 assertions passed");

const twoHolding = concentration(allocation([
  { symbol: "CFCL", cost_basis: "1482500" },
  { symbol: "NABIL", cost_basis: "741250" },
]));
assert.deepEqual(twoHolding, {
  position_count: 2,
  largest_symbol: "CFCL",
  largest_share_bps: 6667,
  hhi_bps: 5556,
  effective_positions_centi: 180
});
assert.equal(effectivePositions(twoHolding.effective_positions_centi), "1.80");
assert.deepEqual(concentration(allocation([
  { symbol: "A", cost_basis: "1" },
  { symbol: "B", cost_basis: "1" },
  { symbol: "C", cost_basis: "1" },
  { symbol: "D", cost_basis: "1" }
])), {
  position_count: 4,
  largest_symbol: "A",
  largest_share_bps: 2500,
  hhi_bps: 2500,
  effective_positions_centi: 400
});
assert.deepEqual(concentration(allocation([{ symbol: "ONLY", cost_basis: "9" }])), {
  position_count: 1,
  largest_symbol: "ONLY",
  largest_share_bps: 10000,
  hhi_bps: 10000,
  effective_positions_centi: 100
});
assert.equal(concentration([]), null);
assert.equal(concentration(null), null);
assert.equal(concentration([{ symbol: "A", share_bps: 9999 }]), null);
assert.equal(concentration([{ symbol: "A", cost_basis: "1", share_bps: 9999 }]), null);
assert.equal(concentration([
  { symbol: "A", share_bps: 5000 }, { symbol: "A", share_bps: 5000 }
]), null);
assert.equal(concentration([
  { symbol: "A", share_bps: 5000 }, { symbol: "B", share_bps: 4999 }
]), null);
assert.equal(concentration([
  { symbol: "A", share_bps: 0 }, { symbol: "B", share_bps: 10000 }
]), null);
const oneHundredOne = concentration(allocation(
  Array.from({ length: 101 }, (_, index) => ({
    symbol: "S" + String(index).padStart(3, "0"), cost_basis: "1"
  }))
));
assert.ok(oneHundredOne);
assert.ok(oneHundredOne.effective_positions_centi > 10000);
assert.notEqual(effectivePositions(oneHundredOne.effective_positions_centi), "UNKNOWN");
const roundedZeroShare = allocation([
  { symbol: "SMALL", cost_basis: "1" },
  { symbol: "LARGE", cost_basis: "1000000" }
]);
assert.deepEqual(roundedZeroShare, [
  { symbol: "LARGE", cost_basis: "1000000", share_bps: 10000 },
  { symbol: "SMALL", cost_basis: "1", share_bps: 0 }
]);
assert.deepEqual(concentration(roundedZeroShare), {
  position_count: 2,
  largest_symbol: "LARGE",
  largest_share_bps: 10000,
  hhi_bps: 10000,
  effective_positions_centi: 100
});
assert.equal(effectivePositions(99), "UNKNOWN");
assert.equal(effectivePositions(1000001), "UNKNOWN");
console.log("portfolio cost-basis concentration: 14 additional assertions passed");
