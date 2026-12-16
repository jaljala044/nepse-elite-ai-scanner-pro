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
assert.ok(chartSource.includes("hasSmoothingMethod(globalThis.NepseIndicators,smoothing)"));
assert.ok(chartSource.includes("if(fullSnapshot)patch.visibility=Object.fromEntries(visibilityIds.map"));
assert.ok(chartSource.includes("storage"));
assert.ok(chartSource.includes("persistSettingsPatch"));
 assert.ok(chartSource.includes("applyIndicatorSettings({fullSnapshot:true})"));
 assert.ok(chartSource.includes("if(fullSnapshot)patch.visibility="));

// CH02: RSI smoothing is causal and does not fill warmup gaps.
const rs=I.rsi(a,14), sm=I.wilder(rs,14);
assert.equal(sm[26],null);assert.equal(sm[27],100);
assert.deepEqual(sm.slice(0,80),I.wilder(I.rsi(a.slice(0,80),14),14));
assert.ok(chartHtml.includes('id="chart-rsi" checked'));
 assert.ok(chartHtml.includes('id="update-status"'));
assert.ok(chartHtml.includes('id="chart-period-rsi-smoothing"'));

 // Exercise real chart initialization and settings event handlers with an isolated DOM/storage fixture.
{
 (async()=>{
 const vm=require("node:vm");
 const key="nepse-chart-indicator-settings-v1";
 function boot(store, failRead=false, failWrite=false, legacyMissing=new Set(),lockManager={request:async(name,options,task)=>task()}){
  const failures={read:failRead,write:failWrite};
  const elements=new Map(), listeners=new Map(), globalListeners=new Map();
  for(const m of chartHtml.matchAll(/<(?:input|select)\b[^>]*id="(chart-[^"]+)"[^>]*>/g)){
   const tag=m[0];elements.set(m[1],{value:tag.match(/\bvalue="([^"]*)"/)?.[1]||"",checked:/\bchecked\b/.test(tag)});
  }
  function element(id){if(legacyMissing.has(id))return null;if(!elements.has(id))elements.set(id,{});const e=elements.get(id);e.addEventListener=(type,fn)=>listeners.set(id+":"+type,[...(listeners.get(id+":"+type)||[]),fn]);e.replaceChildren=()=>{};e.append=()=>{};return e;}
  element("chart-frame").value="daily";element("chart-count").value="80";
  const document={getElementById:element,createElement:()=>({}),addEventListener:(type,fn)=>listeners.set("document:"+type,[...(listeners.get("document:"+type)||[]),fn]),dispatchEvent:()=>{}};
  const localStorage={getItem:k=>{if(failures.read)throw Error("denied");return store.get(k)??null;},setItem:(k,v)=>{if(failures.write)throw Error("quota");store.set(k,v);}};
  vm.runInNewContext(chartSource,{document,localStorage,CustomEvent:class{},console,I,NepseIndicators:I,navigator:{locks:lockManager},addEventListener:(type,fn)=>globalListeners.set(type,[...(globalListeners.get(type)||[]),fn])});
  return {element,fire:async(id,type,event={})=>{for(const fn of listeners.get(id+":"+type)||[])await fn(event);},emit:async(type,event={})=>{for(const fn of globalListeners.get(type)||[])await fn(event);},setWriteAllowed:allowed=>{failures.write=!allowed;}};
 }
 const store=new Map(), first=boot(store);
 first.element("chart-period-rsi").value="11";
 first.element("chart-period-rsi-smoothing").value="7";
 first.element("chart-period-bands").value="30";
 first.element("chart-band-multiplier").value="2.5";
 first.element("chart-color-bands").value="#123abc";
 // Real browsers emit input as each control is edited, before a later visibility change can persist.
 for(const id of ["chart-period-rsi","chart-period-rsi-smoothing","chart-period-bands","chart-band-multiplier","chart-color-bands"])await first.fire(id,"input");
 first.element("chart-bands").checked=true;await first.fire("chart-bands","change");
 await first.fire("chart-settings-apply","click");
  const applyStatus=first.element("chart-settings-status").textContent;
 first.element("chart-rsi").checked=false;await first.fire("chart-rsi","change");
 const saved=JSON.parse(store.get(key));
 assert.equal(saved.version,1);assert.equal(saved.periods.rsi,11,"settings apply status: "+applyStatus);assert.equal(saved.periods["rsi-smoothing"],7);
 assert.equal(saved.periods.bands,30);assert.equal(saved.bandMultiplier,2.5);assert.equal(saved.colors.bands,"#123abc");
 assert.equal(saved.visibility["chart-rsi"],false);assert.equal(saved.visibility["chart-bands"],true);
 const restored=boot(store);
 assert.equal(Number(restored.element("chart-period-rsi").value),11);
 assert.equal(Number(restored.element("chart-period-rsi-smoothing").value),7);
 assert.equal(restored.element("chart-bands").checked,true);
 assert.equal(restored.element("chart-rsi").checked,false);
 restored.element("chart-frame").value="weekly";await restored.fire("chart-frame","change");
 await restored.fire("document","nepse:symbol-open",{detail:{symbol:"NABIL"}});
 assert.deepEqual(JSON.parse(store.get(key)),saved);
 assert.equal(Number(restored.element("chart-period-rsi").value),11);
 restored.element("chart-period-rsi").value="0";await restored.fire("chart-settings-apply","click");
 assert.deepEqual(JSON.parse(store.get(key)),saved);
 await restored.fire("chart-settings-reset","click");
 const defaults=JSON.parse(store.get(key));assert.equal(defaults.periods.rsi,14);assert.equal(defaults.periods["rsi-smoothing"],14);
 assert.equal(defaults.bandMultiplier,2);assert.equal(defaults.visibility["chart-rsi"],true);assert.equal(defaults.visibility["chart-bands"],false);
 for(const raw of ["{",JSON.stringify({...saved,version:2}),JSON.stringify({...saved,periods:{...saved.periods,rsi:"11"}}),JSON.stringify({...saved,colors:{...saved.colors,bands:"red"}}),JSON.stringify({...saved,bandMultiplier:0}),JSON.stringify({...saved,visibility:{...saved.visibility,"chart-rsi":1}})]){
  const broken=new Map([[key,raw]]), app=boot(broken);
  assert.equal(Number(app.element("chart-period-rsi").value),14);assert.equal(app.element("chart-rsi").checked,true);assert.equal(broken.get(key),raw);
 }
 const denied=boot(new Map(),true,true);
 denied.element("chart-period-rsi").value="19";await denied.fire("chart-settings-apply","click");
 assert.match(denied.element("chart-settings-status").textContent,/storage unavailable/);
 await denied.fire("chart-settings-reset","click");assert.equal(Number(denied.element("chart-period-rsi").value),14);
 const recoveryStore=new Map(),flaky=boot(recoveryStore,false,true);
 flaky.element("chart-period-rsi").value="19";await flaky.fire("chart-settings-apply","click");
 assert.match(flaky.element("chart-settings-status").textContent,/storage unavailable/);
 flaky.setWriteAllowed(true);flaky.element("chart-ema9").checked=true;await flaky.fire("chart-ema9","change");
 const recovered=JSON.parse(recoveryStore.get(key));
 assert.equal(recovered.periods.rsi,19);assert.equal(Number(flaky.element("chart-period-rsi").value),19);

 // A later Apply must replace an earlier applied-but-unsaved value, including an explicit revert.
 const revertStore=new Map(),reverting=boot(revertStore,false,true);
 reverting.element("chart-period-rsi").value="19";await reverting.fire("chart-settings-apply","click");
 reverting.setWriteAllowed(true);reverting.element("chart-period-rsi").value="14";
 await reverting.fire("chart-settings-apply","click");
 assert.equal(JSON.parse(revertStore.get(key)).periods.rsi,14);
 assert.equal(Number(reverting.element("chart-period-rsi").value),14);

 // Drafts remain independent from remote saved values across repeated updates.
 const draftStore=new Map(),draftA=boot(draftStore),draftB=boot(draftStore);
 draftA.element("chart-period-rsi").value="19";await draftA.fire("chart-period-rsi","input");
 draftA.element("chart-color-bands").value="#123abc";await draftA.fire("chart-color-bands","input");
 draftA.element("chart-band-multiplier").value="2.5";await draftA.fire("chart-band-multiplier","input");
 draftB.element("chart-period-rsi").value="19";
 draftB.element("chart-color-bands").value="#123abc";
 draftB.element("chart-band-multiplier").value="2.5";
 await draftB.fire("chart-settings-apply","click");
 await draftA.emit("storage",{key,newValue:draftStore.get(key)});
 assert.equal(Number(draftA.element("chart-period-rsi").value),19);
 assert.equal(draftA.element("chart-color-bands").value,"#123abc");
 assert.equal(Number(draftA.element("chart-band-multiplier").value),2.5);
 draftB.element("chart-period-rsi").value="20";
 draftB.element("chart-color-bands").value="#abcdef";
 draftB.element("chart-band-multiplier").value="3";
 await draftB.fire("chart-settings-apply","click");
 await draftA.emit("storage",{key,newValue:draftStore.get(key)});
 assert.equal(Number(draftA.element("chart-period-rsi").value),19);
 assert.equal(draftA.element("chart-color-bands").value,"#123abc");
 assert.equal(Number(draftA.element("chart-band-multiplier").value),2.5);
 await draftA.fire("chart-settings-apply","click");
 const appliedDraft=JSON.parse(draftStore.get(key));
 assert.equal(appliedDraft.periods.rsi,19);
 assert.equal(appliedDraft.colors.bands,"#123abc");
 assert.equal(appliedDraft.bandMultiplier,2.5);
 draftB.element("chart-period-rsi").value="21";
 await draftB.fire("chart-settings-apply","click");
 await draftA.emit("storage",{key,newValue:draftStore.get(key)});
 assert.equal(Number(draftA.element("chart-period-rsi").value),21);

 // Two-tab regression: a visibility-only edit must merge with the latest
 // persisted record instead of overwriting another tab's newer RSI period.
 let lockQueue=Promise.resolve();const sharedLocks={request:async(name,options,task)=>{const previous=lockQueue;let release;lockQueue=new Promise(resolve=>{release=resolve;});await previous;try{return await task();}finally{release();}}};
  const shared=new Map(),tabA=boot(shared,false,false,new Set(),sharedLocks),tabB=boot(shared,false,false,new Set(),sharedLocks);
 tabA.element("chart-period-rsi").value="12";
 tabB.element("chart-ema9").checked=true;
 await Promise.all([tabA.fire("chart-settings-apply","click"),tabB.fire("chart-ema9","change")]);
 let merged=JSON.parse(shared.get(key));
 assert.equal(merged.periods.rsi,12);
 assert.equal(merged.visibility["chart-ema9"],true);
 assert.equal(Number(tabB.element("chart-period-rsi").value),12);
 // Tab A has not received Tab B's storage event: applying another period must not
 // write its stale unchecked EMA9 box over Tab B's newer true value.
 tabA.element("chart-period-bands").value="25";
 await tabA.fire("chart-settings-apply","click");
 merged=JSON.parse(shared.get(key));
 assert.equal(merged.periods.bands,25);
 assert.equal(merged.visibility["chart-ema9"],true);
 tabA.element("chart-period-ema9").value="15";await tabA.fire("chart-period-ema9","input"); // unsaved local draft survives remote storage sync
 const staleNotification=JSON.stringify({...merged,visibility:{...merged.visibility,"chart-ema9":false}});
 await tabA.emit("storage",{key,newValue:staleNotification});
 assert.equal(tabA.element("chart-ema9").checked,true);
 assert.equal(Number(tabA.element("chart-period-rsi").value),12);
 assert.equal(Number(tabA.element("chart-period-ema9").value),15);
 tabB.element("chart-period-bands").value="30";
 await tabB.fire("chart-settings-apply","click");
 merged=JSON.parse(shared.get(key));
 assert.equal(merged.periods.rsi,12);
 assert.equal(merged.periods.bands,30);

 // Mixed PWA generations: newer chart.js must tolerate the older shell
 // without the newly introduced RSI smoothing control.
 const legacy=boot(new Map(),false,false,new Set(["chart-period-rsi-smoothing"]));
 await legacy.fire("chart-settings-apply","click");
 await legacy.fire("chart-settings-reset","click");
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
 assert.match(serviceWorkerSource,/nepse-shell-v32/);
 })().catch(error=>{console.error(error);process.exitCode=1;});
}

// CH03: trailing weighted averages, zero-volume windows and causal prefixes.
assert.deepEqual(I.wma([1,2,3,4],3),[null,null,14/6,20/6]);
assert.deepEqual(I.wma([1,null,3,4],2),[null,null,null,11/3]);
assert.deepEqual(I.vwma([10,20,30],[1,3,2],2),[null,17.5,24]);
assert.deepEqual(I.vwma([10,20,30],[0,0,2],2),[null,null,30]);
assert.deepEqual(I.vwma([10,20,30],[1,null,2],2),[null,null,null]);
assert.throws(()=>I.vwma([1],[1,2],1),TypeError);
assert.throws(()=>I.vwma([1],[-1],1),TypeError);
assert.throws(()=>I.wma([1],0),RangeError);
assert.deepEqual(I.wma(a,7).slice(0,80),I.wma(a.slice(0,80),7));
const weights=a.map(x=>x%7);
assert.deepEqual(I.vwma(a,weights,7).slice(0,80),I.vwma(a.slice(0,80),weights.slice(0,80),7));

// CH03 RSI smoothing options preserve null warmup and source/build parity.
assert.ok(chartHtml.includes('id="chart-rsi-smoothing-type"'));
for(const method of ["SMMA","SMA","EMA","WMA","VWMA"])assert.ok(chartHtml.includes(">"+method+"</option>"));
for(const fn of [I.wilder,I.sma,I.ema,I.wma]){const smoothed=fn(rs,14);assert.ok(smoothed.slice(0,27).every(v=>v===null));assert.deepEqual(smoothed.slice(0,80),fn(rs.slice(0,80),14));}
const weightedRsi=I.vwma(rs,weights,14);assert.ok(weightedRsi.slice(0,27).every(v=>v===null));assert.deepEqual(weightedRsi.slice(0,80),I.vwma(rs.slice(0,80),weights.slice(0,80),14));

// CH03: EMA 21/200 and PSAR synthetic regression fixtures.
const emaLongFixture=Array.from({length:250},(_,i)=>i+1);
for(const n of [21,200]){const result=I.ema(emaLongFixture,n);assert.ok(result.slice(0,n-1).every(v=>v===null));assert.equal(result[n-1],(n+1)/2);assert.deepEqual(result.slice(0,220),I.ema(emaLongFixture.slice(0,220),n));}
const sarFixture=[10,11,12,13,8,7,15,16].map((v,i)=>({date:"2025-01-"+String(i+1).padStart(2,"0"),open:v,close:v,high:v+1,low:v-1,volume:100}));
const sarResult=I.psar(sarFixture);assert.equal(sarResult.line[0],null);assert.equal(sarResult.direction[1],"bullish");assert.equal(sarResult.line[1],9);assert.equal(sarResult.direction[4],"bearish");assert.equal(sarResult.direction[6],"bullish");
for(let i=1;i<=sarFixture.length;i++){const prefix=I.psar(sarFixture.slice(0,i));assert.deepEqual(prefix.line,sarResult.line.slice(0,i));assert.deepEqual(prefix.direction,sarResult.direction.slice(0,i));}
assert.throws(()=>I.psar(sarFixture,0.3,0.2),RangeError);
for(const id of ["chart-ema21","chart-ema200","chart-psar","chart-psar-step","chart-psar-max"])assert.ok(chartHtml.includes('id="'+id+'"'));

// CH06: daily session must not be confused with visible aggregated range.
const markerFixture=I.priceMarkers(sarFixture,sarFixture.slice(0,4));
assert.deepEqual(markerFixture.session,{date:"2025-01-08",high:17,low:15,close:16});
assert.deepEqual(markerFixture.previous,{date:"2025-01-07",close:15});
assert.deepEqual(markerFixture.visible,{high:14,highIndex:3,low:9,lowIndex:0,lastClose:13,lastDate:"2025-01-04"});
assert.equal(I.priceMarkers(sarFixture.slice(0,1),sarFixture.slice(0,1)).previous,null);
assert.equal(I.priceMarkers([],[]),null);
assert.equal(I.priceMarkers(sarFixture,[]),null);
assert.ok(chartHtml.includes('id="chart-price-markers" checked'));

// CH04/05: execute layout validation from the real chart source in an isolated VM.
const vm=require("node:vm");
const defaultsCode=chartSource.slice(chartSource.indexOf("const periodDefaults="),chartSource.indexOf("\nlet periods="));
const validationCode=chartSource.slice(chartSource.indexOf("const layoutKey="),chartSource.indexOf("function readLayouts"));
const layoutTest=vm.runInNewContext(defaultsCode+validationCode+';({validLayout,example:{version:1,frame:"daily",count:80,periods:{...periodDefaults},colors:{...colorDefaults},checks:Object.fromEntries(layoutChecks.map(k=>[k,true])),smoothing:"SMMA",multiplier:2,step:.02,max:.2,width:1.7,opacity:1,height:125,style:"solid"}})');
assert.equal(layoutTest.validLayout(layoutTest.example),true);
for(const patch of [{version:2},{frame:"unknown"},{count:201},{opacity:0},{width:NaN},{height:99},{style:"invalid"},{step:.3,max:.2},{checks:{}},{periods:{}},{colors:{}}])assert.equal(layoutTest.validLayout({...layoutTest.example,...patch}),false);
for(const id of ["chart-layout-save","chart-layout-load","chart-layout-delete","chart-line-width","chart-line-opacity","chart-line-style","chart-panel-height"])assert.ok(chartHtml.includes('id="'+id+'"'));

assert.ok(chartSource.includes("step<0.001"),"SAR Apply must enforce the saved-layout minimum");
assert.ok(chartSource.includes('el("chart-frame").dispatchEvent(new Event("change",{bubbles:true}))'),"loading a different saved timeframe must persist the preference and run the frame-change reset");
const smoothingCode=chartSource.slice(chartSource.indexOf("function smoothingMethod"),chartSource.indexOf("const periodDefaults="));
const smoothingApi=vm.runInNewContext(smoothingCode+";({smoothingMethod,hasSmoothingMethod})");
const oldIndicatorApi={wilder(){},sma(){},ema(){}};
assert.equal(smoothingApi.hasSmoothingMethod(oldIndicatorApi,"SMMA"),true);
assert.equal(smoothingApi.hasSmoothingMethod(oldIndicatorApi,"WMA"),false);
assert.equal(smoothingApi.hasSmoothingMethod(oldIndicatorApi,"VWMA"),false);
assert.equal(smoothingApi.hasSmoothingMethod(I,"WMA"),true);
assert.equal(smoothingApi.hasSmoothingMethod(I,"VWMA"),true);

// A stale tab must not delete a replacement layout with the same name.
(async()=>{
const layoutRuntimeCode=chartSource.slice(chartSource.indexOf("const layoutKey="),chartSource.indexOf("function zoneLifecycle"));
// Loading a saved layout must explicitly replace every pending setting, even
// when the layout value equals the last persisted baseline.
const restoreOptions=[],restoreElements=new Map();
const restoreRuntime=vm.runInNewContext(layoutRuntimeCode+";({restoreLayout})",{
 periodDefaults:layoutTest.example.periods,colorDefaults:layoutTest.example.colors,
 el:id=>{if(!restoreElements.has(id))restoreElements.set(id,{value:"",checked:false,dispatchEvent(){}});return restoreElements.get(id);},
 hasSmoothingMethod:()=>true,NepseIndicators:{psar(){}},Event:class{},
 applyIndicatorSettings:async options=>{restoreOptions.push(options);return true;}
});
await restoreRuntime.restoreLayout(layoutTest.example);
assert.equal(restoreOptions[0].fullSnapshot,true);assert.deepEqual(Object.keys(restoreOptions[0]),["fullSnapshot"]);
const storedLayouts={value:JSON.stringify([{id:"original-id",name:"Primary",layout:layoutTest.example}])};
const layoutList={value:"",options:[],replaceChildren(){this.options=[];this.value="";},append(option){this.options.push(option);}};
const layoutElements={"chart-layout-list":layoutList,"chart-layout-name":{value:""}};
const layoutMessages=[];
const layoutRuntime=vm.runInNewContext(layoutRuntimeCode+";({refreshLayouts,layoutAction})",{
 periodDefaults:layoutTest.example.periods,colorDefaults:layoutTest.example.colors,
 el:id=>layoutElements[id],document:{createElement:()=>({})},
 localStorage:{getItem:()=>storedLayouts.value,setItem:(key,value)=>{storedLayouts.value=value;}},
 status:(id,message)=>layoutMessages.push(message),crypto:{randomUUID:()=>"generated-id"},
 navigator:{locks:{request:async(name,options,task)=>task()}}
});
layoutRuntime.refreshLayouts();
layoutList.value="original-id";
storedLayouts.value=JSON.stringify([{id:"replacement-id",name:"Primary",layout:layoutTest.example}]);
await layoutRuntime.layoutAction("delete");
assert.equal(JSON.parse(storedLayouts.value)[0].id,"replacement-id");
assert.match(layoutMessages.at(-1),/changed in another tab/);
assert.equal(layoutList.value,"");
layoutList.value="replacement-id";
await layoutRuntime.layoutAction("delete");
assert.deepEqual(JSON.parse(storedLayouts.value),[]);

// Concurrent saves in separate tabs serialize under the same origin lock;
// neither successful save can overwrite the other.
const concurrentStore={value:"[]"};let lockQueue=Promise.resolve(),layoutSequence=0;
const sharedLocks={request:async(name,options,task)=>{const previous=lockQueue;let release;lockQueue=new Promise(resolve=>{release=resolve;});await previous;try{return await task();}finally{release();}}};
function makeLayoutTab(name){
 const elements={"chart-layout-list":{value:"",replaceChildren(){this.value="";},append(){}},
  "chart-layout-name":{value:name},"chart-frame":{value:"daily"},"chart-count":{value:"80"}};
 const context={periodDefaults:layoutTest.example.periods,colorDefaults:layoutTest.example.colors,
  periods:{...layoutTest.example.periods},colors:{...layoutTest.example.colors},rsiSmoothing:"SMMA",
  bandMultiplier:2,psarStep:.02,psarMax:.2,lineWidth:1.7,lineStyle:"solid",lineOpacity:1,panelHeight:125,
  el:id=>elements[id],document:{createElement:()=>({})},
  localStorage:{getItem:()=>concurrentStore.value,setItem:(key,value)=>{concurrentStore.value=value;}},
  status:()=>{},crypto:{randomUUID:()=> "concurrent-"+(++layoutSequence)},navigator:{locks:sharedLocks}};
 return vm.runInNewContext(layoutRuntimeCode+";({layoutAction})",context);
}
const firstTab=makeLayoutTab("First"),secondTab=makeLayoutTab("Second");
await Promise.all([firstTab.layoutAction("save"),secondTab.layoutAction("save")]);
assert.deepEqual(JSON.parse(concurrentStore.value).map(x=>x.name).sort(),["First","Second"]);
})().catch(error=>{console.error(error);process.exitCode=1;});
