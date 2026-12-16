"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const I=require("./indicators.js");
const chartSource=fs.readFileSync(__dirname+"/chart.js","utf8");
const chartHtml=fs.readFileSync(__dirname+"/index.html","utf8");
assert.match(chartSource, /\[m\.previous\?\.close,"Previous close","#94a3b8","6 4"\]/,
 "previous close must be drawn as a dashed reference line");
assert.match(chartSource, /52-week high\/low: UNKNOWN \(253 eligible exchange sessions/,
 "52-week context must remain unavailable without eligible session evidence");
assert.match(chartHtml, /id="chart-overview-summary"/,
 "selected-stock overview must expose the daily OHLC summary");
const key="nepse-chart-indicator-settings-v1",layoutKey="nepse.chart.layouts.v1";
function boot(store,failRead=false,failWrite=false,lockManager={request:async(name,options,task)=>task()}){
 const failures={read:failRead,write:failWrite},elements=new Map(),listeners=new Map(),globalListeners=new Map();
 for(const m of chartHtml.matchAll(/<(?:input|select)\b[^>]*id="(chart-[^"]+)"[^>]*>/g)){
  const tag=m[0];elements.set(m[1],{value:tag.match(/\bvalue="([^"]*)"/)?.[1]||"",checked:/\bchecked\b/.test(tag)});
 }
 function element(id){
  if(!elements.has(id))elements.set(id,{});
  const e=elements.get(id);
  e.addEventListener=(type,fn)=>listeners.set(id+":"+type,[...(listeners.get(id+":"+type)||[]),fn]);
  e.replaceChildren=()=>{};
  e.append=()=>{};
  e.setAttribute=()=>{};
  e.dispatchEvent=event=>{for(const fn of listeners.get(id+":"+event.type)||[])fn(event);};
  return e;
 }
 element("chart-frame").value="daily";element("chart-count").value="80";
 const document={getElementById:element,createElement:()=>({append(){},setAttribute(){}}),createElementNS:()=>({setAttribute(){},append(){}}),addEventListener:(type,fn)=>listeners.set("document:"+type,[...(listeners.get("document:"+type)||[]),fn]),dispatchEvent:()=>{}};
 const localStorage={getItem:k=>{if(failures.read)throw Error("denied");return store.get(k)??null;},setItem:(k,v)=>{if(failures.write)throw Error("quota");store.set(k,v);}};
 vm.runInNewContext(chartSource,{document,localStorage,CustomEvent:class{},Event:class{constructor(type){this.type=type;}},console,I,NepseIndicators:I,navigator:{locks:lockManager},addEventListener:(type,fn)=>globalListeners.set(type,[...(globalListeners.get(type)||[]),fn])});
 return {element,fire:async(id,type,event={})=>{for(const fn of listeners.get(id+":"+type)||[])await fn(event);},emit:async(type,event={})=>{for(const fn of globalListeners.get(type)||[])await fn(event);},setWriteAllowed:allowed=>{failures.write=!allowed;}};
}
(async()=>{
 const store=new Map(),app=boot(store);
 app.element("chart-period-rsi").value="11";
 app.element("chart-period-rsi-smoothing").value="7";
 app.element("chart-period-bands").value="30";
 app.element("chart-band-multiplier").value="2.5";
 app.element("chart-color-bands").value="#123abc";
 for(const id of ["chart-period-rsi","chart-period-rsi-smoothing","chart-period-bands","chart-band-multiplier","chart-color-bands"])await app.fire(id,"input");
 app.element("chart-bands").checked=true;await app.fire("chart-bands","change");
 await app.fire("chart-settings-apply","click");
 app.element("chart-rsi").checked=false;await app.fire("chart-rsi","change");
 const saved=JSON.parse(store.get(key));
 assert.equal(saved.version,1);assert.equal(saved.periods.rsi,11);assert.equal(saved.periods["rsi-smoothing"],7);
 assert.equal(saved.periods.bands,30);assert.equal(saved.bandMultiplier,2.5);assert.equal(saved.colors.bands,"#123abc");
 assert.equal(saved.visibility["chart-rsi"],false);assert.equal(saved.visibility["chart-bands"],true);
 const restored=boot(store);
 assert.equal(Number(restored.element("chart-period-rsi").value),11);
 assert.equal(Number(restored.element("chart-period-rsi-smoothing").value),7);
 assert.equal(restored.element("chart-bands").checked,true);
 assert.equal(restored.element("chart-rsi").checked,false);
 restored.element("chart-period-rsi").value="0";await restored.fire("chart-settings-apply","click");
 assert.deepEqual(JSON.parse(store.get(key)),saved);
 await restored.fire("chart-settings-reset","click");
 const defaults=JSON.parse(store.get(key));
 assert.equal(defaults.periods.rsi,14);assert.equal(defaults.periods["rsi-smoothing"],14);
 assert.equal(defaults.bandMultiplier,2);assert.equal(defaults.visibility["chart-rsi"],true);assert.equal(defaults.visibility["chart-bands"],false);
 for(const raw of ["{",JSON.stringify({...saved,version:2}),JSON.stringify({...saved,periods:{...saved.periods,rsi:"11"}}),JSON.stringify({...saved,colors:{...saved.colors,bands:"red"}}),JSON.stringify({...saved,bandMultiplier:0}),JSON.stringify({...saved,visibility:{...saved.visibility,"chart-rsi":1}})]){
  const broken=new Map([[key,raw]]),fallback=boot(broken);
  assert.equal(Number(fallback.element("chart-period-rsi").value),14);
  assert.equal(fallback.element("chart-rsi").checked,true);
  assert.equal(broken.get(key),raw);
 }
 const denied=boot(new Map(),true,true);
 denied.element("chart-period-rsi").value="19";await denied.fire("chart-settings-apply","click");
 assert.match(denied.element("chart-settings-status").textContent,/storage unavailable/);
 const flakyStore=new Map(),flaky=boot(flakyStore,false,true);
 flaky.element("chart-period-rsi").value="19";await flaky.fire("chart-settings-apply","click");
 assert.match(flaky.element("chart-settings-status").textContent,/storage unavailable/);
 flaky.setWriteAllowed(true);flaky.element("chart-ema9").checked=true;await flaky.fire("chart-ema9","change");
 assert.equal(JSON.parse(flakyStore.get(key)).periods.rsi,19);
 assert.equal(JSON.parse(flakyStore.get(key)).visibility["chart-ema9"],true);
 const layoutStore=new Map(),layout=boot(layoutStore);
 layout.element("chart-layout-name").value="Swing";
 await layout.fire("chart-layout-save","click");
 const savedLayouts=JSON.parse(layoutStore.get(layoutKey));
 assert.equal(savedLayouts.length,1);assert.equal(savedLayouts[0].name,"Swing");
 layout.element("chart-period-rsi").value="21";await layout.fire("chart-settings-apply","click");
 await layout.fire("chart-layout-load","click");
 assert.equal(Number(layout.element("chart-period-rsi").value),14);
 await layout.fire("chart-layout-delete","click");
 assert.deepEqual(JSON.parse(layoutStore.get(layoutKey)),[]);
 const noLocks=boot(new Map(),false,false,{});
 await noLocks.fire("chart-layout-save","click");
 assert.match(noLocks.element("chart-layout-status").textContent,/Web Locks/);
 console.log("NEPSE chart settings, storage isolation and saved-layout tests passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
