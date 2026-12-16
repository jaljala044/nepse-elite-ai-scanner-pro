"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const I = require("./indicators.js");
const source = fs.readFileSync(path.join(__dirname,"chart-indicators.js"),"utf8");
const chartSource = fs.readFileSync(path.join(__dirname,"chart.js"),"utf8");
const html = fs.readFileSync(path.join(__dirname,"index.html"),"utf8");
const build = fs.readFileSync(path.join(__dirname,"build.mjs"),"utf8");
const packageJson = JSON.parse(fs.readFileSync(path.join(__dirname,"package.json"),"utf8"));
const SETTINGS_KEY = "nepse.chart.indicators.v1";
const LAYOUTS_KEY = "nepse.chart.layouts.v1";
function element(id,tagName=id) {
  return {id,tagName,value:"",checked:false,textContent:"",hidden:false,style:{},children:[],attributes:{},listeners:{},parentElement:null,
    addEventListener(type,fn){(this.listeners[type] ||= []).push(fn);},
    append(node){node.parentElement=this;this.children.push(node);},
    replaceChildren(...nodes){this.children=[];for(const node of nodes)this.append(node);},
    setAttribute(key,value){this.attributes[key]=String(value);},
    focus(){this.focused=true;}
  };
}
function boot(initialStorage={}) {
  const elements=new Map(), listeners=new Map(), storage=new Map(Object.entries(initialStorage));
  const ids=[
    "chart-volume","chart-ind-rsi","chart-ind-rsi-smma","chart-ind-ema9","chart-ind-ema21","chart-ind-ema55","chart-ind-ema200",
    "chart-ind-bands","chart-ind-psar","chart-ind-supertrend","chart-ind-macd","chart-ind-adx","chart-ind-mfi",
    "chart-ind-period-ema9","chart-ind-period-ema21","chart-ind-period-ema55","chart-ind-period-ema200",
    "chart-ind-period-rsi","chart-ind-period-rsi-smma","chart-ind-period-bands","chart-ind-period-macd-fast",
    "chart-ind-period-macd-slow","chart-ind-period-macd-signal","chart-ind-period-atr","chart-ind-period-adx",
    "chart-ind-period-mfi","chart-ind-period-rvol","chart-ind-color-ema9","chart-ind-color-ema21",
    "chart-ind-color-ema55","chart-ind-color-ema200","chart-ind-color-bands","chart-ind-color-rsi",
    "chart-ind-color-rsi-smma","chart-ind-bands-multiplier","chart-ind-apply","chart-ind-reset",
    "chart-layout-name","chart-layout-select","chart-layout-save","chart-layout-load","chart-layout-delete",
    "chart-indicator-status","chart-indicator-readouts","chart-summary-date","chart-summary-ohlc",
    "chart-summary-range","chart-summary-prev-close","chart-summary-last-close","chart-summary-coverage",
    "rsi-chart","macd-chart","price-chart","chart-drawing-stage"
  ];
  ids.forEach(id=>elements.set(id,element(id)));
  const stage=elements.get("chart-drawing-stage");
  elements.get("price-chart").parentElement=stage;
  const document={
    readyState:"complete",
    getElementById:id=>elements.get(id)||null,
    createElementNS:(ns,tag)=>element(tag,tag),
    createElement:tag=>element(tag,tag),
    addEventListener(type,fn){(listeners.get(type)||listeners.set(type,[]).get(type)).push(fn);},
    dispatchEvent(event){for(const fn of listeners.get(event.type)||[])fn(event);return true;}
  };
  class CustomEvent { constructor(type,options={}){this.type=type;this.detail=options.detail;} }
  const localStorage={
    getItem:key=>storage.has(key)?storage.get(key):null,
    setItem:(key,value)=>storage.set(key,String(value))
  };
  let redraws=0;
  document.addEventListener("nepse-chart-redraw",()=>redraws++);
  const context={document,localStorage,NepseIndicators:I,CustomEvent,requestAnimationFrame:fn=>fn(),Date,Math,JSON,Number,Array,Object,String,Map,Set,console};
  vm.runInNewContext(source,context,{filename:"chart-indicators.js"});
  return {
    elements,storage,redraws:()=>redraws,
    dispatch:(type,detail)=>document.dispatchEvent(new CustomEvent(type,{detail})),
    click:async id=>{for(const fn of elements.get(id).listeners.click||[])await fn({type:"click"});}
  };
}
const daily=Array.from({length:300},(_,i)=>{
  const close=100+i*.08+Math.sin(i/5)*2;
  const date=new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10);
  return {date,open:close-.35,high:close+1.1,low:close-1.2,close,volume:1000+i*11};
});
const runtime=boot();
assert.equal(runtime.elements.get("chart-volume").checked,true);
assert.equal(runtime.elements.get("chart-ind-rsi").checked,true);
assert.equal(runtime.elements.get("chart-ind-rsi-smma").checked,true);
assert.equal(runtime.elements.get("chart-ind-ema9").checked,false);
runtime.dispatch("nepse-chart-data",{rows:daily.slice(-80),historyRows:daily,dailyRows:daily,frame:"daily",symbol:"NABIL"});
assert.equal(runtime.elements.get("chart-summary-date").textContent,daily.at(-1).date);
assert.match(runtime.elements.get("chart-summary-ohlc").textContent,/O .* H .* L .* C /);
assert.match(runtime.elements.get("chart-summary-range").textContent,/\d+\.\d{2} – \d+\.\d{2}/);
assert.equal(runtime.elements.get("chart-summary-coverage").textContent,"Observed 252-session range");
assert.match(runtime.elements.get("chart-indicator-readouts").textContent,/RSI 14:/);
assert.match(runtime.elements.get("chart-indicator-status").textContent,/Observed 300 daily bars/);
assert.ok(runtime.elements.get("rsi-chart").children.length>0);
const overlay=runtime.elements.get("chart-drawing-stage").children.find(x=>x.id==="chart-indicator-overlay");
assert.ok(overlay);
assert.ok(overlay.children.some(x=>x.tagName==="path"||x.tagName==="line"||x.tagName==="text"));

runtime.elements.get("chart-ind-ema9").checked=true;
runtime.elements.get("chart-ind-period-ema9").value="10";
await runtime.click("chart-ind-apply");
const saved=JSON.parse(runtime.storage.get(SETTINGS_KEY));
assert.equal(saved.visibility.ema9,true);
assert.equal(saved.periods.ema9,10);
assert.ok(runtime.redraws()>=1);
runtime.dispatch("nepse-chart-data",{rows:daily.slice(-80),historyRows:daily,dailyRows:daily,frame:"daily",symbol:"NABIL"});
assert.ok(runtime.elements.get("chart-drawing-stage").children.find(x=>x.id==="chart-indicator-overlay").children.some(x=>x.tagName==="path"));

runtime.elements.get("chart-layout-name").value="RSI default";
await runtime.click("chart-layout-save");
const layouts=JSON.parse(runtime.storage.get(LAYOUTS_KEY));
assert.equal(layouts.length,1);
runtime.elements.get("chart-ind-ema9").checked=false;
await runtime.click("chart-ind-apply");
runtime.elements.get("chart-layout-select").value=layouts[0].id;
await runtime.click("chart-layout-load");
assert.equal(runtime.elements.get("chart-ind-ema9").checked,true);
await runtime.click("chart-layout-delete");
assert.deepEqual(JSON.parse(runtime.storage.get(LAYOUTS_KEY)),[]);

const malformed=boot({[SETTINGS_KEY]:"{bad-json"});
assert.equal(malformed.elements.get("chart-ind-rsi").checked,true);
assert.equal(malformed.elements.get("chart-ind-rsi-smma").checked,true);

assert.match(chartSource,/historyRows:history\.map/);
assert.match(chartSource,/dailyRows:rows\.map/);
assert.match(chartSource,/nepse-chart-redraw/);
assert.match(chartSource,/chart-volume/);
assert.ok(html.indexOf('src="indicators.js"')<html.indexOf('src="chart-indicators.js"'));
assert.match(html,/id="chart-summary-range"/);
assert.match(html,/id="rsi-chart"/);
assert.match(build,/"indicators.js","chart-indicators.js"/);
assert.match(packageJson.scripts.check,/chart-indicators\.test\.cjs/);
console.log("Current-main chart indicator integration tests passed.");
