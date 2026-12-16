"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs");
const html=fs.readFileSync(__dirname+"/index.html","utf8"),chart=fs.readFileSync(__dirname+"/chart.js","utf8"),css=fs.readFileSync(__dirname+"/styles.css","utf8"),build=fs.readFileSync(__dirname+"/build.mjs","utf8"),I=require("./indicators.js");
for(const id of ["chart-rsi-period","chart-rsi-smoothing","chart-rsi-smoothing-period","rsi-panel"])assert.ok(html.includes('id="'+id+'"'),"missing "+id);
assert.ok(html.indexOf('src="indicators.js"')<html.indexOf('src="chart.js"'),"indicator API must load before chart");
assert.ok(chart.includes("drawRsiPanel(fullData,data.length)"));
assert.ok(chart.includes("session completeness not certified"));
assert.ok(chart.includes("const redrawRsiOnly="));
assert.ok(css.includes(".rsi-panel{margin-top:14px;padding:0;border:0"),"RSI SVG must share the price chart content width");
assert.ok(chart.includes("api.rsi(close,period)"));
assert.ok(chart.includes("api.wilder(rsi,smoothPeriod)"));
assert.ok(chart.includes("nepse-chart-rsi-settings-v1"));
assert.ok(build.includes('"indicators.js"'));

(async()=>{
 const vm=require("node:vm"),listeners=new Map(),elements=new Map(),store=new Map();
 const make=()=>({value:"",checked:false,textContent:"",children:[],attributes:{},addEventListener(type,fn){const key=this.id+":"+type;listeners.set(key,[...(listeners.get(key)||[]),fn]);},append(...items){this.children.push(...items);},replaceChildren(...items){this.children=[...items];},setAttribute(k,v){this.attributes[k]=String(v);}});
 for(const match of html.matchAll(/<(?:input|select|button|svg|p|div|section)\b[^>]*id="([^"]+)"[^>]*>/g)){const e=make();e.id=match[1];const tag=match[0];e.value=tag.match(/\bvalue="([^"]*)"/)?.[1]||"";e.checked=/\bchecked\b/.test(tag);elements.set(e.id,e);}
 const el=id=>{if(!elements.has(id)){const e=make();e.id=id;elements.set(id,e);}return elements.get(id);};
 el("chart-frame").value="daily";el("chart-rsi-smoothing").value="SMMA";el("chart-symbol").value="NABIL";el("chart-count").value="80";el("chart-ipda").value="0";el("chart-tool").value="none";el("chart-profile").checked=false;
 let chartDataEvents=0;const document={getElementById:el,createElement:()=>make(),createElementNS:()=>make(),dispatchEvent:()=>{chartDataEvents++;},fullscreenElement:null};
 const bars=Array.from({length:60},(_,i)=>({date:new Date(Date.UTC(2026,0,1+i)).toISOString().slice(0,10),open:100+i,high:102+i,low:99+i,close:101+i,volume:1000+i}));
 const context={document,window:{NepseIndicators:I},localStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v)},CustomEvent:class{},AbortSignal,fetch:async()=>({ok:true,json:async()=>({rows:bars})}),console};
 vm.runInNewContext(chart,context);
 const fire=async(id,type)=>{for(const fn of listeners.get(id+":"+type)||[])await fn({});};
 await fire("chart-load","click");
 assert.equal(el("rsi-panel").children.length,4);
 assert.match(el("rsi-panel").children[0].textContent,/RSI 14 · SMMA 14/);
 assert.equal(el("rsi-panel").children[2].children.length,5); // three guides + two plotted series
 assert.match(el("rsi-panel").children[1].textContent,/session completeness not certified/);
 const rsiPath=el("rsi-panel").children[2].children.find(n=>n.attributes.stroke==="#45d6c5");
 assert.ok(rsiPath);
 const firstRsiX=Number(rsiPath.attributes.d.match(/M([0-9.]+)/)[1]);
 const firstValidRsiIndex=14;
 const expectedCandleX=10+(firstValidRsiIndex+.5)*920/60;
 const alignedCandle=el("price-chart").children.find(n=>n.attributes.stroke==="#45d6a0"&&Math.abs(Number(n.attributes.x1)-expectedCandleX)<0.001);
 assert.ok(alignedCandle,"corresponding price candle must exist");
 assert.ok(Math.abs(expectedCandleX-firstRsiX)<0.001,"RSI points must align with corresponding candle centers");
 const chartEventsAfterLoad=chartDataEvents;
 el("chart-rsi-smoothing").value="VWMA";await fire("chart-rsi-smoothing","change");
 assert.match(el("rsi-panel").children[0].textContent,/VWMA 14/);
 assert.equal(chartDataEvents,chartEventsAfterLoad,"RSI settings must not redraw or refit the price chart");
 assert.equal(JSON.parse(store.get("nepse-chart-rsi-settings-v1")).method,"VWMA");
 el("chart-rsi-period").value="10";await fire("chart-rsi-period","change");
 assert.equal(JSON.parse(store.get("nepse-chart-rsi-settings-v1")).period,10);
 assert.equal(chartDataEvents,chartEventsAfterLoad,"RSI period changes must preserve the price chart viewport");
 el("chart-count").value="20";await fire("chart-count","input");
 assert.equal(el("rsi-panel").children.length,4);
 listeners.clear();
 const missingRsi=new Set(["chart-rsi-period","chart-rsi-smoothing-period","chart-rsi-smoothing","rsi-panel"]);
 const documentWithoutRsi={...document,getElementById:id=>missingRsi.has(id)?null:el(id)};
 vm.runInNewContext(chart,{...context,document:documentWithoutRsi});
 await fire("chart-load","click");
 assert.ok(el("price-chart").children.length>0,"chart must remain functional without optional RSI markup");
 console.log("RSI chart UI contract assertions passed");
})().catch(error=>{console.error(error);process.exitCode=1;});

