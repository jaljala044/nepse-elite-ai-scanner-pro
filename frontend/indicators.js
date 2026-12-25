"use strict";
/* Research-only indicators on observed bars. No scanner scoring dependencies. */
(function(root){
  function period(n){if(!Number.isInteger(n)||n<1||n>1000)throw new RangeError("Invalid period");return n;}
  function values(a){if(!Array.isArray(a)||Array.from(a).some(v=>v!==null&&!Number.isFinite(v)))throw new TypeError("Invalid series");}
  function sma(a,n){period(n);values(a);let sum=0,count=0;return a.map((v,i)=>{if(v!==null){sum+=v;count++;}if(i>=n&&a[i-n]!==null){sum-=a[i-n];count--;}return count===n?sum/n:null;});}
  // Weighted averages require a complete trailing window; missing inputs are not zero.
  function wma(a,n){period(n);values(a);const divisor=n*(n+1)/2;
    return a.map((_,i)=>{if(i<n-1)return null;let sum=0;for(let j=0;j<n;j++){const v=a[i-n+1+j];if(v===null)return null;sum+=v*(j+1);}const result=sum/divisor;return Number.isFinite(result)?result:null;});}
  function vwma(a,volume,n){period(n);values(a);values(volume);
    if(a.length!==volume.length||volume.some(v=>v!==null&&v<0))throw new TypeError("Invalid aligned volume");
    return a.map((_,i)=>{if(i<n-1)return null;let sum=0,weight=0;for(let j=i-n+1;j<=i;j++){if(a[j]===null||volume[j]===null)return null;sum+=a[j]*volume[j];weight+=volume[j];}const result=weight>0?sum/weight:null;return Number.isFinite(result)?result:null;});}
  function smooth(a,n,k){period(n);values(a);let count=0,sum=0,prev=null;return a.map(v=>{if(v===null){count=0;sum=0;prev=null;return null;}if(prev===null){sum+=v;if(++count<n)return null;prev=sum/n;}else prev+=k*(v-prev);return prev;});}
  function ema(a,n){return smooth(a,n,2/(period(n)+1));}
  function wilder(a,n){return smooth(a,n,1/period(n));}
  function rsi(a,n=14){period(n);values(a);const delta=a.map((v,i)=>i&&v!==null&&a[i-1]!==null?v-a[i-1]:null);const g=wilder(delta.map(v=>v===null?null:Math.max(v,0)),n),l=wilder(delta.map(v=>v===null?null:Math.max(-v,0)),n);return g.map((v,i)=>v===null||l[i]===null?null:l[i]===0?v===0?50:100:100-100/(1+v/l[i]));}
  function macd(a,fast=12,slow=26,signal=9){period(fast);period(slow);period(signal);if(fast>=slow)throw new RangeError("Fast period must be smaller");const f=ema(a,fast),s=ema(a,slow),line=f.map((v,i)=>v===null||s[i]===null?null:v-s[i]),sig=ema(line,signal);return {line,signal:sig,histogram:line.map((v,i)=>v===null||sig[i]===null?null:v-sig[i])};}
  function bands(a,n=20,m=2){if(!Number.isFinite(m)||m<=0)throw new RangeError("Invalid multiplier");const middle=sma(a,n),sd=middle.map((v,i)=>v===null?null:Math.sqrt(a.slice(i-n+1,i+1).reduce((s,x)=>s+(x-v)**2,0)/n));return {middle,upper:middle.map((v,i)=>v===null?null:v+m*sd[i]),lower:middle.map((v,i)=>v===null?null:v-m*sd[i])};}
  function bars(rows){if(!Array.isArray(rows)||Array.from(rows).some((r,i)=>!r||!["open","high","low","close","volume"].every(k=>Number.isFinite(r[k]))||r.low<=0||r.high<Math.max(r.open,r.close,r.low)||r.low>Math.min(r.open,r.close)||r.volume<0||typeof r.date!=="string"||(i&&r.date<=rows[i-1].date)))throw new TypeError("Invalid ordered OHLCV");}
  function atr(rows,n=14){bars(rows);return wilder(rows.map((r,i)=>i?Math.max(r.high-r.low,Math.abs(r.high-rows[i-1].close),Math.abs(r.low-rows[i-1].close)):r.high-r.low),n);}
  function obv(rows){bars(rows);let total=0;return rows.map((r,i)=>{if(i)total+=Math.sign(r.close-rows[i-1].close)*r.volume;return total;});}
  function rvol(rows,n=20){bars(rows);const mean=sma(rows.map(r=>r.volume),n);return rows.map((r,i)=>i&&mean[i-1]>0?r.volume/mean[i-1]:null);}
  // Cumulative daily-bar VWAP estimate from typical price and observed bar volume.
  // This is not transaction-level or intraday VWAP; zero-volume prefixes remain null.
  function barVwap(rows){bars(rows);let weighted=0,volume=0;return rows.map(r=>{if(r.volume>0){weighted+=((r.high+r.low+r.close)/3)*r.volume;volume+=r.volume;}return volume>0?weighted/volume:null;});}
  // Strict pivots: a pivot is known only after n subsequent observations.
  function swings(rows,n=3){bars(rows);period(n);const out=[];for(let i=n;i+n<rows.length;i++){const r=rows[i],peers=rows.slice(i-n,i+n+1).filter((_,j)=>j!==n);if(peers.every(p=>p.high<r.high))out.push({type:"high",index:i,date:r.date,price:r.high,confirmedIndex:i+n,confirmedDate:rows[i+n].date});if(peers.every(p=>p.low>r.low))out.push({type:"low",index:i,date:r.date,price:r.low,confirmedIndex:i+n,confirmedDate:rows[i+n].date});}return out;}
  function mfi(rows,n=14){bars(rows);period(n);const typical=rows.map(r=>(r.high+r.low+r.close)/3);const p=typical.map((v,i)=>i?v>typical[i-1]?v*rows[i].volume:0:null),m=typical.map((v,i)=>i?v<typical[i-1]?v*rows[i].volume:0:null);const pos=sma(p,n),neg=sma(m,n);return pos.map((v,i)=>v===null||neg[i]===null?null:neg[i]===0?v===0?50:100:100-100/(1+v/neg[i]));}
  // Wilder directional movement; first DX uses n completed transitions.
  function adx(rows,n=14){bars(rows);period(n);const tr=rows.map((r,i)=>i?Math.max(r.high-r.low,Math.abs(r.high-rows[i-1].close),Math.abs(r.low-rows[i-1].close)):null);
    const dm=rows.map((r,i)=>{if(!i)return null;const u=r.high-rows[i-1].high,d=rows[i-1].low-r.low;return [u>d&&u>0?u:0,d>u&&d>0?d:0];});
    const a=wilder(tr,n),p=wilder(dm.map(v=>v===null?null:v[0]),n),m=wilder(dm.map(v=>v===null?null:v[1]),n);
    const diPlus=a.map((v,i)=>v===null?null:v===0?0:100*p[i]/v),diMinus=a.map((v,i)=>v===null?null:v===0?0:100*m[i]/v);
    const dx=diPlus.map((v,i)=>v===null?null:v+diMinus[i]===0?0:100*Math.abs(v-diMinus[i])/(v+diMinus[i]));
    return {adx:wilder(dx,n),diPlus,diMinus};}
  // ATR-based research overlay, initialized at the first complete ATR.
  function supertrend(rows,n=10,m=3){bars(rows);period(n);if(!Number.isFinite(m)||m<=0)throw new RangeError("Invalid multiplier");const a=atr(rows,n);let upper=null,lower=null,bull=false;const direction=[];const line=rows.map((r,i)=>{if(a[i]===null){direction.push(null);return null;}const mid=(r.high+r.low)/2,u=mid+m*a[i],l=mid-m*a[i];if(upper===null){upper=u;lower=l;bull=false;}else{upper=u<upper||rows[i-1].close>upper?u:upper;lower=l>lower||rows[i-1].close<lower?l:lower;bull=bull?r.close>=lower:r.close>upper;}direction.push(bull?"bullish":"bearish");return bull?lower:upper;});return {line,direction};}
  // Wilder-style PSAR, initialized from two observed bars. No backfilling.
  function psar(rows,step=0.02,max=0.2){bars(rows);if(!Number.isFinite(step)||!Number.isFinite(max)||step<=0||max<step||max>1)throw new RangeError("Invalid PSAR acceleration");
    const line=Array(rows.length).fill(null),direction=Array(rows.length).fill(null);if(rows.length<2)return {line,direction};
    let bull=rows[1].close>=rows[0].close,sar=bull?Math.min(rows[0].low,rows[1].low):Math.max(rows[0].high,rows[1].high),ep=bull?Math.max(rows[0].high,rows[1].high):Math.min(rows[0].low,rows[1].low),af=step;
    line[1]=sar;direction[1]=bull?"bullish":"bearish";
    for(let i=2;i<rows.length;i++){const r=rows[i],p=rows[i-1],q=rows[i-2];let next=sar+af*(ep-sar);
      if(bull){next=Math.min(next,p.low,q.low);if(r.low<next){bull=false;next=Math.max(ep,r.high);ep=r.low;af=step;}else if(r.high>ep){ep=r.high;af=Math.min(max,af+step);}}
      else{next=Math.max(next,p.high,q.high);if(r.high>next){bull=true;next=Math.min(ep,r.low);ep=r.high;af=step;}else if(r.low<ep){ep=r.low;af=Math.min(max,af+step);}}
      sar=next;line[i]=sar;direction[i]=bull?"bullish":"bearish";
    }return {line,direction};}
  // Nearest confirmed pivots on either side of the latest observed close.
  // No claim of current order-book liquidity or future support strength.
  function structureLevels(rows,n=3){bars(rows);period(n);if(!rows.length)return {support:null,resistance:null};const close=rows.at(-1).close,pivots=swings(rows,n);
    const nearest=(type,side)=>pivots.filter(p=>p.type===type&&side(p.price)).sort((a,b)=>Math.abs(a.price-close)-Math.abs(b.price-close)||b.index-a.index)[0]||null;
    return {support:nearest("low",v=>v<close),resistance:nearest("high",v=>v>close)};}
  // Distinct latest observed daily session and visible chart range. Never infer live prices.
  function priceMarkers(daily,visible){bars(daily);bars(visible);if(!daily.length||!visible.length)return null;
    const latest=daily.at(-1),previous=daily.length>1?daily.at(-2):null;
    let high=0,low=0;for(let i=1;i<visible.length;i++){if(visible[i].high>=visible[high].high)high=i;if(visible[i].low<=visible[low].low)low=i;}
    return {session:{date:latest.date,high:latest.high,low:latest.low,close:latest.close},previous:previous?{date:previous.date,close:previous.close}:null,visible:{high:visible[high].high,highIndex:high,low:visible[low].low,lowIndex:low,lastClose:visible.at(-1).close,lastDate:visible.at(-1).date}};
  }
  // Keep coincident marker prices exact while assigning separate horizontal lanes and labels.
  function priceMarkerDisplay(markers,options={}){
    if(!Array.isArray(markers))throw new TypeError("Markers must be an array");
    const min=Number.isFinite(options.min)?options.min:null,max=Number.isFinite(options.max)?options.max:null,height=Number.isFinite(options.height)&&options.height>0?options.height:null,threshold=Number.isFinite(options.threshold)?Math.max(0,options.threshold):0;
    const usePixels=min!==null&&max!==null&&max>min&&height!==null&&threshold>0;
    const sorted=markers.filter(marker=>marker&&Number.isFinite(marker.price)&&typeof marker.text==="string"&&typeof marker.color==="string"&&typeof marker.dash==="string")
      .map((marker,index)=>({...marker,_index:index,_pixel:usePixels?(marker.price-min)/(max-min)*height:marker.price}))
      .sort((a,b)=>a._pixel-b._pixel||a._index-b._index);
    // Connected components are formed from adjacent gaps, so A~B and B~C
    // remain one group even when A is farther than threshold from C.
    const groups=[];
    for(const marker of sorted){
      const group=groups.at(-1);
      if(!group||((usePixels?marker._pixel-group.items.at(-1)._pixel:marker.price-group.items.at(-1).price)>(usePixels?threshold:0))){
        groups.push({items:[marker]});
      }else group.items.push(marker);
    }
    const output=[];
    for(const group of groups){
      const count=group.items.length,width=920/count;
      group.items.forEach((marker,index)=>{
        const x1=10+index*width,x2=index===count-1?930:10+(index+1)*width;
        output.push({...marker,x1,x2,labelX:Math.max(15,Math.min(790,x1+5)),labelOffsetY:(index-(count-1)/2)*13});
      });
    }
    // Place every baseline in screen order, with a global minimum gap.
    // Reserve room for subsequent labels before clamping each row.
    if(usePixels){
      const ordered=output.slice().sort((a,b)=>(height-a._pixel-3+a.labelOffsetY)-(height-b._pixel-3+b.labelOffsetY)||a._index-b._index);
      const gap=Math.min(13,(height-14)/Math.max(1,ordered.length-1));
      let previous=12-gap;
      ordered.forEach((marker,index)=>{
        const natural=height-marker._pixel-3;
        const desired=natural+marker.labelOffsetY;
        const baseline=Math.max(previous+gap,Math.min(height-2-(ordered.length-1-index)*gap,desired));
        marker.labelOffsetY=baseline-natural;
        previous=baseline;
      });
    }
    return output.sort((a,b)=>a._index-b._index).map(({_index,_pixel,...marker})=>marker);
  }
  // User-entered hypothetical long geometry; not an evidence-qualified plan.
  function scenario(entry,stop,target){if(![entry,stop,target].every(v=>Number.isFinite(v)&&v>0)||!(stop<entry&&entry<target))return null;
    const risk=entry-stop,reward=target-entry,rr=reward/risk,riskPct=100*risk/entry;
    if(![risk,reward,rr,riskPct].every(Number.isFinite))return null;
    return {entry,stop,target,risk,reward,rr,riskPct};}
  const api=Object.freeze({sma,wma,vwma,ema,wilder,rsi,macd,bands,atr,obv,rvol,barVwap,swings,mfi,adx,supertrend,psar,structureLevels,priceMarkers,priceMarkerDisplay,scenario});
  if(typeof module==="object"&&module.exports)module.exports=api;else root.NepseIndicators=api;
})(typeof globalThis==="object"?globalThis:this);
