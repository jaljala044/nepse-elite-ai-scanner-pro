"use strict";
const assert=require("node:assert/strict");
const I=require("./indicators.js");
assert.deepEqual(I.sma([1,2,3,4],3),[null,null,2,3]);
assert.deepEqual(I.ema([1,2,3,4],3),[null,null,2,3]);
assert.deepEqual(I.rsi([1,2,3,4],2),[null,null,100,100]);
assert.deepEqual(I.rsi([4,3,2,1],2),[null,null,0,0]);
assert.deepEqual(I.rsi([2,2,2,2],2),[null,null,50,50]);
assert.deepEqual(I.wma([1,2,3,4],3),[null,null,14/6,20/6]);
assert.deepEqual(I.vwma([1,2,3],[1,2,3],2),[null,5/3,13/5]);
assert.deepEqual(I.ema([1,2,null,3,4],2),[null,1.5,null,null,3.5]);
assert.throws(()=>I.sma([1,2],0),RangeError);
assert.throws(()=>I.macd([1,2],5,3,2),RangeError);
const rows=[{date:"2025-01-01",open:10,high:12,low:9,close:11,volume:100},{date:"2025-01-02",open:15,high:16,low:14,close:15,volume:200},{date:"2025-01-03",open:15,high:16,low:13,close:14,volume:300}];
assert.deepEqual(I.atr(rows,2),[null,4,3.5]);
assert.deepEqual(I.obv(rows),[0,200,-100]);
assert.deepEqual(I.rvol(rows,2),[null,null,2]);
const expectedBarVwap=[(12+9+11)/3,(((12+9+11)/3)*100+((16+14+15)/3)*200)/300,(((12+9+11)/3)*100+((16+14+15)/3)*200+((16+13+14)/3)*300)/600];
assert.ok(I.barVwap(rows).every((value,index)=>Math.abs(value-expectedBarVwap[index])<1e-12));
assert.deepEqual(I.barVwap(rows.map(r=>({...r,volume:0}))),[null,null,null]);
const a=Array.from({length:100},(_,i)=>i+1);
for(const n of [9,55])assert.deepEqual(I.ema(a,n).slice(0,80),I.ema(a.slice(0,80),n));
assert.deepEqual(I.rsi(a,14).slice(0,80),I.rsi(a.slice(0,80),14));
assert.deepEqual(I.wilder(I.rsi(a,14),14).slice(0,80),I.wilder(I.rsi(a.slice(0,80),14),14));
assert.throws(()=>I.atr([...rows].reverse(),2),TypeError);
assert.deepEqual(I.rvol(rows.map(r=>({...r,volume:0})),2),[null,null,null]);
const series=Array.from({length:60},(_,i)=>({date:new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10),open:10+i,high:12+i,low:9+i,close:11+i,volume:100}));
assert.deepEqual(I.barVwap(series).slice(0,40),I.barVwap(series.slice(0,40)),"bar VWAP estimate must be causal");
assert.equal(I.mfi(series,14)[13],null);
assert.equal(I.mfi(series,14)[14],100);
assert.equal(I.adx(series,14).adx[26],null);
assert.equal(I.adx(series,14).adx[27],100);
const markerRows=[{date:"2026-01-01",open:10,high:12,low:9,close:11,volume:100},{date:"2026-01-02",open:11,high:14,low:10,close:13,volume:120},{date:"2026-01-03",open:13,high:15,low:12,close:14,volume:140}];
const markers=I.priceMarkers(markerRows,markerRows.slice(1));
assert.deepEqual(markers.previous,{date:"2026-01-02",close:13});
assert.deepEqual(markers.session,{date:"2026-01-03",high:15,low:12,close:14});
assert.equal(markers.visible.high,15);
assert.equal(markers.visible.low,10);
assert.equal(markers.visible.lastDate,"2026-01-03");
const coincident=I.priceMarkerDisplay([{price:15,text:"Latest session high",color:"#eab308",dash:"none"},{price:15,text:"Visible high",color:"#60a5fa",dash:"2 3"},{price:10,text:"Latest session low",color:"#eab308",dash:"none"},{price:10,text:"Visible low",color:"#60a5fa",dash:"2 3"}]);
assert.equal(coincident.length,4);
for(const price of [15,10]){const group=coincident.filter(m=>m.price===price);assert.equal(group.length,2);assert.equal(group[0].x1,10);assert.equal(group[0].x2,470);assert.equal(group[1].x1,470);assert.equal(group[1].x2,930);assert.notEqual(group[0].labelX,group[1].labelX);assert.notEqual(group[0].labelOffsetY,group[1].labelOffsetY);}
assert.deepEqual(coincident.map(m=>m.dash),["none","2 3","none","2 3"]);
assert.ok(coincident.every(m=>m.price===15||m.price===10),"display lanes must not alter price coordinates");
assert.deepEqual(I.priceMarkerDisplay([{price:12,text:"Only",color:"#fff",dash:"6 4"}]).map(({x1,x2,labelX})=>({x1,x2,labelX})),[{x1:10,x2:930,labelX:15}]);
const nearby=I.priceMarkerDisplay([{price:109.99,text:"Session high",color:"#eab308",dash:"none"},{price:110,text:"Visible high",color:"#60a5fa",dash:"2 3"}],{min:90,max:130,height:290,threshold:12});
assert.equal(nearby.length,2);
assert.deepEqual(nearby.map(({x1,x2})=>({x1,x2})),[{x1:10,x2:470},{x1:470,x2:930}]);
assert.deepEqual(nearby.map(m=>m.price),[109.99,110],"nearby marker lanes must preserve exact prices");
assert.notEqual(nearby[0].labelOffsetY,nearby[1].labelOffsetY,"nearby marker labels must use distinct rows");
const transitive=I.priceMarkerDisplay([
 {price:110,text:"A",color:"#fff",dash:"none"},
 {price:109.3,text:"B",color:"#fff",dash:"none"},
 {price:110.7,text:"C",color:"#fff",dash:"none"},
 {price:111.4,text:"D",color:"#fff",dash:"none"},
 {price:90,text:"Visible low",color:"#fff",dash:"none"}
],{min:90,max:111.4,height:290,threshold:12});
assert.deepEqual(transitive.slice(0,4).map(m=>({x1:m.x1,x2:m.x2})).sort((a,b)=>a.x1-b.x1),[
 {x1:10,x2:240},{x1:240,x2:470},{x1:470,x2:700},{x1:700,x2:930}
],"transitive near-price markers must share one connected lane group");
const globalLabels=I.priceMarkerDisplay([
 {price:113,text:"High",color:"#fff",dash:"none"},
 {price:100,text:"Session low",color:"#fff",dash:"none"},
 {price:100,text:"Previous close",color:"#fff",dash:"none"},
 {price:100,text:"Visible low",color:"#fff",dash:"none"},
 {price:390,text:"Visible high",color:"#fff",dash:"none"}
],{min:100,max:390,height:290,threshold:12});
const labelY=globalLabels.map(m=>290-(m.price-100)/(390-100)*290-3+m.labelOffsetY).sort((a,b)=>a-b);
for(let n=1;n<labelY.length;n++)assert.ok(labelY[n]-labelY[n-1]>=12.9,"labels across distinct groups must not overlap");
assert.ok(labelY.every(y=>y>=12&&y<=288),"marker labels must remain inside the SVG viewport");

assert.throws(()=>I.priceMarkerDisplay(null),TypeError);

assert.equal(I.supertrend(series).line[8],null);
assert.ok(I.supertrend(series).line.slice(9).every(Number.isFinite));
assert.throws(()=>I.supertrend(series,10,0),RangeError);
for(const fn of [r=>I.adx(r).adx,r=>I.adx(r).diPlus,r=>I.supertrend(r).line,r=>I.mfi(r)])assert.deepEqual(fn(series).slice(0,40),fn(series.slice(0,40)));
assert.equal(I.macd(a,5,10,3).signal[10],null);
assert.ok(Number.isFinite(I.macd(a,5,10,3).signal[11]));
assert.throws(()=>I.sma(Array(3),2),TypeError);
assert.throws(()=>I.adx(Array(3)),TypeError);
const fs=require("node:fs");
const html=fs.readFileSync(__dirname+"/index.html","utf8");
const chart=fs.readFileSync(__dirname+"/chart.js","utf8");
assert.ok(html.indexOf('src="indicators.js"')<html.indexOf('src="chart.js"'),"indicator API loads before chart");
for(const id of ["chart-rsi","chart-vwap","chart-ema9","chart-ema21","chart-ema55","chart-ema200","chart-indicator-panels"])assert.ok(html.includes('id="'+id+'"'),id);
assert.ok(chart.includes("fullData=aggregate(frame)"),"indicators calculate from full available history before visible-range clipping");
assert.ok(chart.includes('rsiSmoothing="SMMA"')&&chart.includes("smoothingMethod(rsiSmoothing)")&&chart.includes('periods["rsi-smoothing"]'),"RSI defaults to configurable SMMA 14");
assert.ok(chart.includes("I[method](close,periods[key])")&&chart.includes("fullData=aggregate(frame)"),"configurable price overlays use full observed history");
assert.ok(chart.includes("o.values.slice(-data.length)"),"price scale uses only visible overlay values");
assert.ok(chart.includes("renderIndicatorPanel"),"indicator panel is rendered separately from price chart");
assert.ok(chart.includes("I.barVwap(fullData)")&&chart.includes("Bar VWAP estimate"),"bar VWAP is explicitly presented as an OHLCV estimate");
for(const name of ["indicators.js","chart.js","index.html"])assert.deepEqual(fs.readFileSync(__dirname+"/"+name),fs.readFileSync(__dirname+"/public-build/"+name),"source/public-build parity: "+name);
console.log("NEPSE indicator library and chart integration tests passed");
