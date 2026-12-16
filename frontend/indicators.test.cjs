"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const I=require("./indicators.js");
assert.deepEqual(I.sma([1,2,3,4],3),[null,null,2,3]);
assert.deepEqual(I.ema([1,2,3,4],3),[null,null,2,3]);
assert.deepEqual(I.rsi([1,2,3,4],2),[null,null,100,100]);
assert.deepEqual(I.rsi([4,3,2,1],2),[null,null,0,0]);
assert.deepEqual(I.rsi([2,2,2,2],2),[null,null,50,50]);
assert.deepEqual(I.ema([1,2,null,3,4],2),[null,1.5,null,null,3.5]);
assert.throws(()=>I.sma([1,2],0),RangeError);
assert.throws(()=>I.macd([1,2],5,3,2),RangeError);
const rows=[{date:"2025-01-01",open:10,high:12,low:9,close:11,volume:100},{date:"2025-01-02",open:15,high:16,low:14,close:15,volume:200},{date:"2025-01-03",open:15,high:16,low:13,close:14,volume:300}];
assert.deepEqual(I.atr(rows,2),[null,4,3.5]);
assert.deepEqual(I.obv(rows),[0,200,-100]);
assert.deepEqual(I.rvol(rows,2),[null,null,2]);
const a=Array.from({length:100},(_,i)=>i+1);
for(const n of [9,55])assert.deepEqual(I.ema(a,n).slice(0,80),I.ema(a.slice(0,80),n));
for(const name of ["indicators.js","chart.js","index.html","stock-details.js","sw.js"])assert.deepEqual(fs.readFileSync(__dirname+"/"+name),fs.readFileSync(__dirname+"/public-build/"+name));
console.log("Indicator regression assertions passed");

const b=I.bands([2,2,2,2],3,2);
assert.deepEqual(b.upper,[null,null,2,2]);
assert.deepEqual(b.lower,b.upper);
const m=I.macd(Array(40).fill(10));
assert.equal(m.line[24],null);
assert.equal(m.line[25],0);
assert.equal(m.signal[32],null);
assert.equal(m.signal[33],0);
assert.equal(m.histogram[39],0);
assert.throws(()=>I.atr([...rows].reverse(),2),TypeError);
assert.deepEqual(I.rvol(rows.map(r=>({...r,volume:0})),2),[null,null,null]);

const series=Array.from({length:60},(_,i)=>({date:new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10),open:10+i,high:12+i,low:9+i,close:11+i,volume:100}));
assert.equal(I.mfi(series,14)[13],null);
assert.equal(I.mfi(series,14)[14],100);
assert.equal(I.adx(series,14).adx[26],null);
assert.equal(I.adx(series,14).adx[27],100);
assert.equal(I.supertrend(series).line[8],null);
assert.ok(I.supertrend(series).line.slice(9).every(Number.isFinite));
assert.throws(()=>I.supertrend(series,10,0),RangeError);
for(const fn of [r=>I.adx(r).adx,r=>I.adx(r).diPlus,r=>I.supertrend(r).line,r=>I.mfi(r)])assert.deepEqual(fn(series).slice(0,40),fn(series.slice(0,40)));
const pivotRows=[10,11,12,20,12,11,10].map((v,i)=>({...series[i],open:v,high:v+1,low:v-1,close:v}));
assert.deepEqual(I.swings(pivotRows.slice(0,6)),[]);
assert.deepEqual(I.swings(pivotRows).map(p=>[p.type,p.index,p.confirmedIndex]),[["high",3,6]]);
assert.throws(()=>I.sma(Array(3),2),TypeError);
assert.throws(()=>I.adx(Array(3)),TypeError);

assert.deepEqual(I.scenario(100,90,120),{entry:100,stop:90,target:120,risk:10,reward:20,rr:2,riskPct:10});
for(const args of [[100,110,120],[100,90,80],[0,0,1],[NaN,90,120],["100",90,120]])assert.equal(I.scenario(...args),null);
assert.equal(I.structureLevels(pivotRows.slice(0,6)).resistance,null);
assert.equal(I.structureLevels(pivotRows).resistance.price,21);
assert.equal(I.structureLevels(pivotRows).resistance.confirmedDate,pivotRows[6].date);

// Configurable chart periods retain causal prefixes and warmup behavior.
for(const n of [1,7,31,1000]){for(const fn of [I.ema,I.sma,I.rsi])assert.deepEqual(fn(a,n).slice(0,80),fn(a.slice(0,80),n));}
assert.deepEqual(I.bands([1,2,3],3,1).middle,[null,null,2]);
assert.equal(I.macd(a,5,10,3).signal[10],null);
assert.ok(Number.isFinite(I.macd(a,5,10,3).signal[11]));
assert.equal(I.atr(series,7)[5],null);
assert.equal(I.rvol(series,7)[7],1);
const chartSource=fs.readFileSync(__dirname+"/chart.js","utf8"),chartHtml=fs.readFileSync(__dirname+"/index.html","utf8");
for(const id of ["chart-period-ema9","chart-period-ema55","chart-period-ema20","chart-period-ema50","chart-period-sma50","chart-period-bands","chart-period-rsi","chart-period-atr","chart-period-rvol","chart-period-macd-fast","chart-period-macd-slow","chart-period-macd-signal","chart-color-ema9","chart-color-ema55","chart-color-ema20","chart-color-ema50","chart-color-sma50","chart-color-bands","chart-band-multiplier","chart-settings-apply","chart-settings-reset","chart-settings-status"])assert.ok(chartHtml.includes('id="'+id+'"'),id);
assert.ok(chartSource.includes('next["macd-fast"]>=next["macd-slow"]'));
assert.ok(chartSource.includes('typeof I.wilder==="function"'));
assert.ok(chartSource.includes("storage"));
assert.ok(chartSource.includes("persistSettingsPatch"));

// CH02: RSI smoothing is causal and does not fill warmup gaps.
const rs=I.rsi(a,14), sm=I.wilder(rs,14);
assert.equal(sm[26],null);assert.equal(sm[27],100);
assert.deepEqual(sm.slice(0,80),I.wilder(I.rsi(a.slice(0,80),14),14));
assert.ok(chartHtml.includes('id="chart-rsi" checked'));
assert.ok(chartHtml.includes('id="chart-period-rsi-smoothing"'));

 // Exercise real chart initialization and settings event handlers with an isolated DOM/storage fixture.
{
 const vm=require("node:vm");
 const key="nepse-chart-indicator-settings-v1";
 function boot(store, failRead=false, failWrite=false, legacyMissing=new Set()){
  const elements=new Map(), listeners=new Map(), globalListeners=new Map();
  for(const m of chartHtml.matchAll(/<(?:input|select)\b[^>]*id="(chart-[^"]+)"[^>]*>/g)){
   const tag=m[0];elements.set(m[1],{value:tag.match(/\bvalue="([^"]*)"/)?.[1]||"",checked:/\bchecked\b/.test(tag)});
  }
  function element(id){if(legacyMissing.has(id))return null;if(!elements.has(id))elements.set(id,{});const e=elements.get(id);e.addEventListener=(type,fn)=>listeners.set(id+":"+type,[...(listeners.get(id+":"+type)||[]),fn]);e.replaceChildren=()=>{};return e;}
  element("chart-frame").value="daily";element("chart-count").value="80";
  const document={getElementById:element,addEventListener:(type,fn)=>listeners.set("document:"+type,[...(listeners.get("document:"+type)||[]),fn]),dispatchEvent:()=>{}};
  const localStorage={getItem:k=>{if(failRead)throw Error("denied");return store.get(k)??null;},setItem:(k,v)=>{if(failWrite)throw Error("quota");store.set(k,v);}};
  vm.runInNewContext(chartSource,{document,localStorage,CustomEvent:class{},console,addEventListener:(type,fn)=>globalListeners.set(type,[...(globalListeners.get(type)||[]),fn])});
  return {element,fire:(id,type,event={})=>{for(const fn of listeners.get(id+":"+type)||[])fn(event);},emit:(type,event={})=>{for(const fn of globalListeners.get(type)||[])fn(event);}};
 }
 const store=new Map(), first=boot(store);
 first.element("chart-period-rsi").value="11";
 first.element("chart-period-rsi-smoothing").value="7";
 first.element("chart-period-bands").value="30";
 first.element("chart-band-multiplier").value="2.5";
 first.element("chart-color-bands").value="#123abc";
 first.element("chart-bands").checked=true;first.fire("chart-bands","change");
 first.fire("chart-settings-apply","click");
 first.element("chart-rsi").checked=false;first.fire("chart-rsi","change");
 const saved=JSON.parse(store.get(key));
 assert.equal(saved.version,1);assert.equal(saved.periods.rsi,11);assert.equal(saved.periods["rsi-smoothing"],7);
 assert.equal(saved.periods.bands,30);assert.equal(saved.bandMultiplier,2.5);assert.equal(saved.colors.bands,"#123abc");
 assert.equal(saved.visibility["chart-rsi"],false);assert.equal(saved.visibility["chart-bands"],true);
 const restored=boot(store);
 assert.equal(Number(restored.element("chart-period-rsi").value),11);
 assert.equal(Number(restored.element("chart-period-rsi-smoothing").value),7);
 assert.equal(restored.element("chart-bands").checked,true);
 assert.equal(restored.element("chart-rsi").checked,false);
 restored.element("chart-frame").value="weekly";restored.fire("chart-frame","change");
 restored.fire("document","nepse:symbol-open",{detail:{symbol:"NABIL"}});
 assert.deepEqual(JSON.parse(store.get(key)),saved);
 assert.equal(Number(restored.element("chart-period-rsi").value),11);
 restored.element("chart-period-rsi").value="0";restored.fire("chart-settings-apply","click");
 assert.deepEqual(JSON.parse(store.get(key)),saved);
 restored.fire("chart-settings-reset","click");
 const defaults=JSON.parse(store.get(key));assert.equal(defaults.periods.rsi,14);assert.equal(defaults.periods["rsi-smoothing"],14);
 assert.equal(defaults.bandMultiplier,2);assert.equal(defaults.visibility["chart-rsi"],true);assert.equal(defaults.visibility["chart-bands"],false);
 for(const raw of ["{",JSON.stringify({...saved,version:2}),JSON.stringify({...saved,periods:{...saved.periods,rsi:"11"}}),JSON.stringify({...saved,colors:{...saved.colors,bands:"red"}}),JSON.stringify({...saved,bandMultiplier:0}),JSON.stringify({...saved,visibility:{...saved.visibility,"chart-rsi":1}})]){
  const broken=new Map([[key,raw]]), app=boot(broken);
  assert.equal(Number(app.element("chart-period-rsi").value),14);assert.equal(app.element("chart-rsi").checked,true);assert.equal(broken.get(key),raw);
 }
 const denied=boot(new Map(),true,true);
 denied.element("chart-period-rsi").value="19";denied.fire("chart-settings-apply","click");
 assert.match(denied.element("chart-settings-status").textContent,/storage unavailable/);
 denied.fire("chart-settings-reset","click");assert.equal(Number(denied.element("chart-period-rsi").value),14);

 // Two-tab regression: a visibility-only edit must merge with the latest
 // persisted record instead of overwriting another tab's newer RSI period.
 const shared=new Map(),tabA=boot(shared),tabB=boot(shared);
 tabA.element("chart-period-rsi").value="12";
 tabA.fire("chart-settings-apply","click");
 tabB.element("chart-ema9").checked=true;
 tabB.fire("chart-ema9","change");
 let merged=JSON.parse(shared.get(key));
 assert.equal(merged.periods.rsi,12);
 assert.equal(merged.visibility["chart-ema9"],true);
 assert.equal(Number(tabB.element("chart-period-rsi").value),12);
 tabA.element("chart-period-ema9").value="15"; // unsaved local draft survives remote storage sync
 tabA.emit("storage",{key,newValue:shared.get(key)});
 assert.equal(Number(tabA.element("chart-period-rsi").value),12);
 assert.equal(Number(tabA.element("chart-period-ema9").value),15);
 tabB.element("chart-period-bands").value="30";
 tabB.fire("chart-settings-apply","click");
 merged=JSON.parse(shared.get(key));
 assert.equal(merged.periods.rsi,12);
 assert.equal(merged.periods.bands,30);

 // Mixed PWA generations: newer chart.js must tolerate the older shell
 // without the newly introduced RSI smoothing control.
 const legacy=boot(new Map(),false,false,new Set(["chart-period-rsi-smoothing"]));
 legacy.fire("chart-settings-apply","click");
 legacy.fire("chart-settings-reset","click");
 assert.equal(Number(legacy.element("chart-period-rsi").value),14);
 const stockDetailsSource=fs.readFileSync(__dirname+"/stock-details.js","utf8");
 assert.ok(stockDetailsSource.includes("if(!host||!range||!sessionStatus)return;"));
 assert.ok(stockDetailsSource.includes("setTextIfPresent"));
 assert.ok(stockDetailsSource.includes("clearIfPresent"));
 assert.ok(!stockDetailsSource.includes('el("sd-session-status").textContent'));
 assert.ok(!stockDetailsSource.includes('el("sd-session-candle").replaceChildren()'));
 assert.ok(!stockDetailsSource.includes('el("sd-year-range").textContent'));
 assert.ok(stockDetailsSource.includes("function renderOverview(rows)"));
 assert.ok(stockDetailsSource.includes("render(rows);renderOverview(rows)"));
 assert.ok(stockDetailsSource.includes("setTextIfPresent"));
 assert.ok(fs.readFileSync(__dirname+"/index.html","utf8").includes('id="sd-session-candle"'));
 const serviceWorkerSource=fs.readFileSync(__dirname+"/sw.js","utf8");
 assert.match(serviceWorkerSource,/nepse-shell-v33/);
 const savedWithPsar=JSON.parse(store.get(key));
 assert.equal(savedWithPsar.psar.step,0.02);assert.equal(savedWithPsar.psar.max,0.2);
 const legacyRecord=JSON.parse(store.get(key));
 delete legacyRecord.periods.ema21;delete legacyRecord.periods.ema200;
 delete legacyRecord.colors.ema21;delete legacyRecord.colors.ema200;
 delete legacyRecord.visibility["chart-ema21"];delete legacyRecord.visibility["chart-ema200"];delete legacyRecord.visibility["chart-psar"];
 delete legacyRecord.psar;
 const legacyStore=new Map([[key,JSON.stringify(legacyRecord)]]),legacySettings=boot(legacyStore);
 assert.equal(Number(legacySettings.element("chart-period-ema21").value),21);
 assert.equal(Number(legacySettings.element("chart-period-ema200").value),200);
 assert.equal(Number(legacySettings.element("chart-psar-step").value),0.02);
 assert.equal(Number(legacySettings.element("chart-psar-max").value),0.2);
 legacySettings.element("chart-psar-step").value="0.03";
 legacySettings.element("chart-psar-max").value="0.25";
 legacySettings.fire("chart-settings-apply","click");
 const persistedPsar=JSON.parse(legacyStore.get(key));
 assert.equal(persistedPsar.psar.step,0.03);assert.equal(persistedPsar.psar.max,0.25);

}

 // CH03 weighted averages: complete trailing windows, null propagation and volume guards.
 assert.deepEqual(I.wma([1,2,3,4],3),[null,null,14/6,20/6]);
 assert.deepEqual(I.wma([1,null,3,4],2),[null,null,null,11/3]);
 assert.deepEqual(I.vwma([10,20,30],[1,3,2],2),[null,17.5,24]);
 assert.deepEqual(I.vwma([10,20,30],[0,0,2],2),[null,null,30]);
 assert.deepEqual(I.vwma([10,20,30],[1,null,2],2),[null,null,null]);
 assert.throws(()=>I.vwma([1],[1,2],1),TypeError);
 assert.throws(()=>I.vwma([1],[-1],1),TypeError);
 assert.throws(()=>I.wma([1],0),RangeError);
 assert.deepEqual(I.wma(a,7).slice(0,80),I.wma(a.slice(0,80),7));
 const weightedVolume=a.map(x=>x%7);
 assert.deepEqual(I.vwma(a,weightedVolume,7).slice(0,80),I.vwma(a.slice(0,80),weightedVolume.slice(0,80),7));
 assert.ok(chartHtml.includes('id="chart-wma20"'));
 assert.ok(chartHtml.includes('id="chart-vwma20"'));
 assert.ok(chartHtml.includes('id="chart-period-wma20"'));
 assert.ok(chartHtml.includes('id="chart-period-vwma20"'));
 assert.ok(chartSource.includes("I.wma(close,periods.wma20)"));
 assert.ok(chartSource.includes("I.vwma(close,volume,periods.vwma20)"));

 // CH04: EMA 21/200 and causal Parabolic SAR with reversals and warm-up handling.
 const sarFixture=[10,11,12,13,8,7,15,16].map((v,i)=>({date:"2025-01-"+String(i+1).padStart(2,"0"),open:v,close:v,high:v+1,low:v-1,volume:100}));
 const sarResult=I.psar(sarFixture);
 assert.equal(sarResult.line[0],null);
 assert.equal(sarResult.direction[1],"bullish");
 assert.equal(sarResult.line[1],9);
 assert.equal(sarResult.direction[4],"bearish");
 assert.equal(sarResult.direction[6],"bullish");
 for(let i=1;i<=sarFixture.length;i++){const prefix=I.psar(sarFixture.slice(0,i));assert.deepEqual(prefix.line,sarResult.line.slice(0,i));assert.deepEqual(prefix.direction,sarResult.direction.slice(0,i));}
 assert.throws(()=>I.psar(sarFixture,0.3,0.2),RangeError);
 for(const id of ["chart-ema21","chart-ema200","chart-psar","chart-psar-step","chart-psar-max"])assert.ok(chartHtml.includes('id="'+id+'"'));
 assert.ok(chartSource.includes("I.psar(history,psarStep,psarMax)"));

 // CH05 price markers separate the latest observed daily session from the visible chart range.
 const markerFixture=[10,11,12,13].map((v,i)=>({date:"2025-02-"+String(i+1).padStart(2,"0"),open:v,close:v+0.2,high:v+1,low:v-1,volume:100}));
 const markerResult=I.priceMarkers(markerFixture,markerFixture.slice(0,3));
 assert.equal(markerResult.session.date,"2025-02-04");
 assert.equal(markerResult.session.high,14);
 assert.equal(markerResult.session.low,12);
 assert.equal(markerResult.previous.date,"2025-02-03");
 assert.equal(markerResult.previous.close,12.2);
 assert.equal(markerResult.visible.high,13);
 assert.equal(markerResult.visible.highIndex,2);
 assert.equal(markerResult.visible.low,9);
 assert.equal(markerResult.visible.lowIndex,0);
 assert.equal(markerResult.visible.lastClose,12.2);
 assert.equal(I.priceMarkers(markerFixture.slice(0,1),markerFixture.slice(0,1)).previous,null);
 assert.equal(I.priceMarkers(markerFixture,[]),null);
 assert.ok(chartHtml.includes('id="chart-price-markers"'));
 assert.ok(chartHtml.includes('id="chart-price-marker-summary"'));
 assert.ok(chartSource.includes("I.priceMarkers(rows,data)"));
 assert.ok(chartSource.includes('data-price-marker":"previous-observed-close"'));
