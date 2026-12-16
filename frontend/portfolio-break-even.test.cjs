"use strict";
const assert=require("node:assert/strict");
const {calculate}=require("./portfolio-break-even.js");
assert.deepEqual(calculate({quantity:"2500",costBasis:"1482500"}).breakEvenPrice,"593.00");
assert.equal(calculate({quantity:"2500",costBasis:"1482500",sellFeeBps:100,sellTaxBps:500}).breakEvenPrice,"630.86");
assert.equal(calculate({quantity:"2500",costBasis:"1482500",sellFeeBps:100,sellTaxBps:500,fixedSellFee:"100"}).breakEvenPrice,"630.90");
assert.equal(calculate({quantity:"3",costBasis:"10",sellFeeBps:100,sellTaxBps:0}).breakEvenPrice,"3.37");
for(const input of [{quantity:"0",costBasis:"10"},{quantity:"2",costBasis:"0"},{quantity:"2",costBasis:"NaN"},{quantity:"2",costBasis:"1.001"},{quantity:"2",costBasis:"1",sellFeeBps:10000},{quantity:"2",costBasis:"1",sellFeeBps:-1},{quantity:"2",costBasis:"1",sellFeeBps:5000,sellTaxBps:5000}])assert.equal(calculate(input),null);
console.log("portfolio break-even scenario: 11 assertions passed");
