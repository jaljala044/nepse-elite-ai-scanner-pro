"use strict";
const assert=require("node:assert/strict");
const {calculate}=require("./portfolio-break-even.js");
assert.deepEqual(calculate({quantity:"2500",costBasis:"1482500"}).breakEvenPrice,"593.00");
assert.equal(calculate({quantity:"2500",costBasis:"1482500",sellFeeBps:100,sellTaxBps:500}).breakEvenPrice,"630.86");
assert.equal(calculate({quantity:"2500",costBasis:"1482500",sellFeeBps:100,sellTaxBps:500,fixedSellFee:"100"}).breakEvenPrice,"630.90");
assert.equal(calculate({quantity:"3",costBasis:"10",sellFeeBps:100,sellTaxBps:0}).breakEvenPrice,"3.37");
assert.equal(calculate({quantity:"3",costBasis:"3E-7"}).breakEvenPrice,"0.01");
assert.equal(calculate({quantity:"3",costBasis:"3e-7"}).costBasis,"0.0000003");
assert.equal(calculate({quantity:"2",costBasis:"1.001e2"}).breakEvenPrice,"50.05");
assert.equal(calculate({quantity:"3.00",costBasis:"10.00"}).breakEvenPrice,"3.34");
assert.equal(calculate({quantity:"2.0",costBasis:"20.0"}).breakEvenPrice,"10.00");
assert.equal(calculate({quantity:"1",costBasis:"10.005"}).breakEvenPrice,"10.01");
const partial=calculate({quantity:"3",costBasis:"200.6666666666666666666666666"});
assert.equal(partial.costBasis,"200.6666666666666666666666666");
assert.equal(partial.breakEvenPrice,"66.89");
for(const input of [
 {quantity:"0",costBasis:"10"},{quantity:"2",costBasis:"0"},
 {quantity:"2",costBasis:"NaN"},
 {quantity:"2",costBasis:"1e-37"},{quantity:"2",costBasis:"-3E-7"},
 {quantity:"2",costBasis:"1",sellFeeBps:10000},{quantity:"2",costBasis:"1",sellFeeBps:-1},
 {quantity:"2",costBasis:"1",sellFeeBps:5000,sellTaxBps:5000},
 {quantity:"3.1",costBasis:"10"},{quantity:"-3",costBasis:"10"}
])assert.equal(calculate(input),null);
console.log("portfolio break-even scenario: precision, quantity normalization and ceiling regressions passed");
