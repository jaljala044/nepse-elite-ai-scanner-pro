"use strict";
(function(root,factory){const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;root.NepsePortfolioBreakEven=api;})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const FEE_DECIMAL=/^(?:0|[1-9]\d*)(?:\.\d{1,2})?$/;
  const LEDGER_DECIMAL=/^(?:0|[1-9]\d*)(?:\.\d{1,36})?$/;
  function normalizeLedgerDecimal(value){
    if(typeof value!=="string"||value.length>96)return null;
    const match=/^(0|[1-9]\d*)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(value);
    if(!match)return null;
    const fraction=match[2]||"",exponent=Number(match[3]||0);
    if(!Number.isSafeInteger(exponent)||Math.abs(exponent)>96)return null;
    let digits=(match[1]+fraction).replace(/^0+(?=\d)/,"");
    let scaleDigits=fraction.length-exponent;
    if(scaleDigits<0){digits+="0".repeat(-scaleDigits);scaleDigits=0;}
    if(scaleDigits>36||digits.length>96)return null;
    const point=digits.length-scaleDigits;
    const plain=point<=0?"0."+"0".repeat(-point)+digits
      :point>=digits.length?digits+"0".repeat(point-digits.length)
      :digits.slice(0,point)+"."+digits.slice(point);
    return LEDGER_DECIMAL.test(plain)&&plain.length<=96?plain:null;
  }
  function parseDecimal(value,field,pattern){
    if(typeof value!=="string"||value.length>96||!pattern.test(value))throw new TypeError(field+" must be a non-negative decimal");
    const [whole,fraction=""]=value.split(".");
    return {units:BigInt(whole+fraction),scaleDigits:fraction.length};
  }
  function parseWholeQuantity(value){
    if(typeof value!=="string"||!/^(?:0|[1-9]\d*)(?:\.0+)?$/.test(value))return null;
    const whole=value.split(".")[0],shares=BigInt(whole);
    return shares>0n?{shares,canonical:shares.toString()}:null;
  }
  function formatScaled(units,scaleDigits){
    const displayScale=Math.max(2,scaleDigits);
    const scaled=units*10n**BigInt(displayScale-scaleDigits);
    const whole=scaled/10n**BigInt(displayScale);
    const fraction=(scaled%10n**BigInt(displayScale)).toString().padStart(displayScale,"0");
    const trimmed=fraction.replace(/0+$/,"");
    return whole.toString()+"."+(trimmed.length<2?trimmed.padEnd(2,"0"):trimmed);
  }
  function calculate({quantity,costBasis,sellFeeBps=0,sellTaxBps=0,fixedSellFee="0"}){
    const parsedQuantity=parseWholeQuantity(quantity);
    if(!parsedQuantity)return null;
    if(!Number.isInteger(sellFeeBps)||!Number.isInteger(sellTaxBps)||sellFeeBps<0||sellTaxBps<0||sellFeeBps+sellTaxBps>=10000)return null;
    let cost,fee;
    try{
      const normalizedCostBasis=normalizeLedgerDecimal(costBasis);
      if(normalizedCostBasis===null)return null;
      cost=parseDecimal(normalizedCostBasis,"costBasis",LEDGER_DECIMAL);
      fee=parseDecimal(fixedSellFee,"fixedSellFee",FEE_DECIMAL);
    }catch{return null;}
    if(cost.units<=0n)return null;
    const scaleDigits=Math.max(cost.scaleDigits,2);
    const scale=10n**BigInt(scaleDigits);
    const costUnits=cost.units*10n**BigInt(scaleDigits-cost.scaleDigits);
    const feeUnits=fee.units*10n**BigInt(scaleDigits-fee.scaleDigits);
    const totalCostUnits=costUnits+feeUnits;
    const retained=BigInt(10000-sellFeeBps-sellTaxBps);
    // Convert exact NPR cost to paisa and apply the combined gross-proceeds
    // retention factor. Only the final per-share price is rounded upward.
    const numerator=totalCostUnits*10000n*100n;
    const denominator=scale*parsedQuantity.shares*retained;
    const breakEvenPaisa=(numerator+denominator-1n)/denominator;
    const formatPaisa=p=>(p/100n).toString()+"."+(p%100n).toString().padStart(2,"0");
    return {breakEvenPrice:formatPaisa(breakEvenPaisa),
      costBasis:formatScaled(cost.units,cost.scaleDigits),
      fixedSellFee:formatScaled(fee.units,fee.scaleDigits),
      sellFeeBps,sellTaxBps,quantity:parsedQuantity.canonical,calculation:"ceil_to_paisa",
      assumption:"Sell fee and tax percentages are both applied to gross sale proceeds; fixed sell fee is deducted once."};
  }
  return {calculate};
});
