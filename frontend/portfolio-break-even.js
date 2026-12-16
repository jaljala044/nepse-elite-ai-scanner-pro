"use strict";
(function(root,factory){const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;root.NepsePortfolioBreakEven=api;})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const DECIMAL=/^(?:0|[1-9]\\d*)(?:\\.\\d{1,2})?$/;
  function toPaisa(value,field){
    if(typeof value!=="string"||!DECIMAL.test(value))throw new TypeError(field+" must be a non-negative decimal with at most two places");
    const [whole,fraction=""]=value.split(".");
    return BigInt(whole)*100n+BigInt((fraction+"00").slice(0,2));
  }
  function calculate({quantity,costBasis,sellFeeBps="0",sellTaxBps="0",fixedSellFee="0"}){
    if(typeof quantity!=="string"||!/^[1-9]\\d*$/.test(quantity))return null;
    if(!Number.isInteger(sellFeeBps)||!Number.isInteger(sellTaxBps)||sellFeeBps<0||sellTaxBps<0||sellFeeBps+sellTaxBps>=10000)return null;
    let cost,fee;
    try{cost=toPaisa(costBasis,"costBasis");fee=toPaisa(fixedSellFee,"fixedSellFee");}catch{return null;}
    if(cost<=0n)return null;
    const shares=BigInt(quantity),retained=BigInt(10000-sellFeeBps-sellTaxBps);
    const numerator=(cost+fee)*10000n,denominator=shares*retained;
    const breakEvenPaisa=(numerator+denominator-1n)/denominator;
    const format=p=>{const whole=p/100n,minor=(p%100n).toString().padStart(2,"0");return whole.toString()+"."+minor;};
    return {breakEvenPrice:format(breakEvenPaisa),costBasis:format(cost),fixedSellFee:format(fee),
      sellFeeBps,sellTaxBps,quantity,calculation:"ceil_to_paisa",
      assumption:"Sell fee and tax percentages are both applied to gross sale proceeds; fixed sell fee is deducted once."};
  }
  return {calculate};
});
