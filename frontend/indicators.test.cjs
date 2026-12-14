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
for(const name of ["indicators.js","chart.js","index.html","sw.js"])assert.deepEqual(fs.readFileSync(__dirname+"/"+name),fs.readFileSync(__dirname+"/public-build/"+name));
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

// CH02: RSI smoothing is causal and does not fill warmup gaps.
const rs=I.rsi(a,14), sm=I.wilder(rs,14);
assert.equal(sm[26],null);assert.equal(sm[27],100);
assert.deepEqual(sm.slice(0,80),I.wilder(I.rsi(a.slice(0,80),14),14));
assert.ok(chartHtml.includes('id="chart-rsi" checked'));
assert.ok(chartHtml.includes('id="chart-period-rsi-smoothing"'));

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
const defaultsCode=chartSource.slice(chartSource.indexOf("const periodDefaults="),chartSource.indexOf("function applyIndicatorSettings"));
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
const layoutRuntimeCode=chartSource.slice(chartSource.indexOf("const layoutKey="),chartSource.indexOf("function draw()"));
const storedLayouts={value:JSON.stringify([{id:"original-id",name:"Primary",layout:layoutTest.example}])};
const layoutList={value:"",options:[],replaceChildren(){this.options=[];this.value="";},append(option){this.options.push(option);}};
const layoutElements={"chart-layout-list":layoutList,"chart-layout-name":{value:""}};
const layoutMessages=[];
const layoutRuntime=vm.runInNewContext(layoutRuntimeCode+";({refreshLayouts,layoutAction})",{
 periodDefaults:layoutTest.example.periods,colorDefaults:layoutTest.example.colors,
 el:id=>layoutElements[id],document:{createElement:()=>({})},
 localStorage:{getItem:()=>storedLayouts.value,setItem:(key,value)=>{storedLayouts.value=value;}},
 status:(id,message)=>layoutMessages.push(message),crypto:{randomUUID:()=>"generated-id"}
});
layoutRuntime.refreshLayouts();
layoutList.value="original-id";
storedLayouts.value=JSON.stringify([{id:"replacement-id",name:"Primary",layout:layoutTest.example}]);
layoutRuntime.layoutAction("delete");
assert.equal(JSON.parse(storedLayouts.value)[0].id,"replacement-id");
assert.match(layoutMessages.at(-1),/changed in another tab/);
assert.equal(layoutList.value,"");
layoutList.value="replacement-id";
layoutRuntime.layoutAction("delete");
assert.deepEqual(JSON.parse(storedLayouts.value),[]);
