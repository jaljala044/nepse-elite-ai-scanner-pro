"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const path=require("node:path");
const root=__dirname;
const chartSource=fs.readFileSync(path.join(root,"chart.js"),"utf8");
const periodDefaults={"ema9":9,"ema55":55,"ema20":20,"ema50":50,"sma50":50,"bands":20,"rsi":14,"rsi-smoothing":14,"atr":14,"rvol":20,"macd-fast":12,"macd-slow":26,"macd-signal":9};
const colorDefaults={"ema9":"#eab308","ema55":"#60a5fa","ema20":"#45d6a0","ema50":"#f0d78e","sma50":"#c084fc","bands":"#a78bfa"};
const visibilityIds=["chart-ema9","chart-ema55","chart-ema20","chart-ema50","chart-sma50","chart-bands","chart-rsi","chart-macd","chart-atr","chart-rvol","chart-obv","chart-mfi","chart-swings","chart-adx","chart-supertrend","chart-levels","chart-profile"];
const settingsKey="nepse-chart-indicator-settings-v1";
function record({rsi=14,ema9=false}={}) {
  return {version:1,periods:{...periodDefaults,rsi},colors:{...colorDefaults},bandMultiplier:2,
    visibility:Object.fromEntries(visibilityIds.map(id=>[id,id==="chart-rsi"?true:id==="chart-ema9"?ema9:false]))};
}
class Element {
  constructor(id){this.id=id;this.value="";this.checked=false;this.textContent="";this.listeners={};this.children=[];this.style={};}
  addEventListener(type,fn){(this.listeners[type]??=[]).push(fn);}
  fire(type,event={}){for(const fn of this.listeners[type]||[])fn({type,target:this,...event});}
  replaceChildren(...children){this.children=[...children];}
  append(...children){this.children.push(...children);}
  setAttribute(name,value){this[name]=String(value);}
}
class Storage {
  constructor(value){this.value=value;this.failWrites=false;}
  getItem(key){if(key!==settingsKey)return null;return this.value;}
  setItem(key,value){if(this.failWrites)throw new Error("storage write denied");if(key===settingsKey)this.value=String(value);}
}
function harness(initialValue){
  const elements=new Map();
  const get=id=>{if(!elements.has(id))elements.set(id,new Element(id));return elements.get(id);};
  get("chart-frame").value="daily";get("chart-count").value="80";get("chart-ipda").value="0";get("chart-tool").value="none";
  for(const [key,value] of Object.entries(colorDefaults))get("chart-color-"+key).value=value;
  get("chart-band-multiplier").value="2";
  const documentListeners={};
  const document={getElementById:get,addEventListener(type,fn){(documentListeners[type]??=[]).push(fn);},dispatchEvent(){return true;}};
  const globalListeners={};
  const localStorage=new Storage(initialValue);
  class CustomEvent{constructor(type,init={}){this.type=type;this.detail=init.detail;}}
  const context={document,localStorage,CustomEvent,console:{log(){},warn(){},error(){}},addEventListener(type,fn){(globalListeners[type]??=[]).push(fn);}};
  vm.runInNewContext(chartSource,context,{filename:"chart.js"});
  return {elements,get,documentListeners,globalListeners,localStorage};
}
function testFailedResetSurvivesNextVisibilitySave(){
  const h=harness(JSON.stringify(record({rsi:11})));
  h.localStorage.failWrites=true;
  h.get("chart-settings-reset").fire("click");
  assert.equal(JSON.parse(h.localStorage.value).periods.rsi,11,"failed reset must not claim persistence");
  assert.equal(Number(h.get("chart-period-rsi").value),14,"reset remains applied in memory");
  h.localStorage.failWrites=false;
  h.get("chart-ema9").checked=true;
  h.get("chart-ema9").fire("change");
  const saved=JSON.parse(h.localStorage.value);
  assert.equal(saved.periods.rsi,14,"visibility save must carry forward the pending applied reset");
  assert.equal(saved.visibility["chart-ema9"],true);
}
function testFailedApplySurvivesNextVisibilitySave(){
  const h=harness(JSON.stringify(record({rsi:11})));
  h.get("chart-period-rsi").value="14";
  h.localStorage.failWrites=true;
  h.get("chart-settings-apply").fire("click");
  assert.equal(JSON.parse(h.localStorage.value).periods.rsi,11,"failed Apply must not claim persistence");
  h.localStorage.failWrites=false;
  h.get("chart-ema9").checked=true;
  h.get("chart-ema9").fire("change");
  assert.equal(JSON.parse(h.localStorage.value).periods.rsi,14,"visibility save must retain failed applied settings");
}
function testUnsavedFormDraftIsNotPersistedByVisibilitySave(){
  const h=harness(JSON.stringify(record({rsi:11})));
  h.get("chart-period-rsi").value="13";
  h.get("chart-ema9").checked=true;
  h.get("chart-ema9").fire("change");
  const saved=JSON.parse(h.localStorage.value);
  assert.equal(saved.periods.rsi,11,"unsaved period draft must not leak into a visibility-only write");
  assert.equal(h.get("chart-period-rsi").value,"13","unsaved draft remains visible");
  assert.equal(saved.visibility["chart-ema9"],true);
}
function testStaleStorageNotificationReadsCurrentStoredRecord(){
  const latest=record({rsi:12,ema9:true}),stale=record({rsi:11,ema9:false});
  const h=harness(JSON.stringify(record({rsi:11,ema9:false})));
  h.localStorage.value=JSON.stringify(latest);
  for(const fn of h.globalListeners.storage||[])fn({key:settingsKey,newValue:JSON.stringify(stale)});
  assert.equal(Number(h.get("chart-period-rsi").value),12,"stale event payload must not roll back newer persisted settings");
  assert.equal(h.get("chart-ema9").checked,true,"current stored visibility must win over stale notification");
}
function testResetRepairsMalformedStoredJson(){
  const h=harness("{");
  h.get("chart-settings-reset").fire("click");
  const saved=JSON.parse(h.localStorage.value);
  assert.equal(saved.version,1);
  assert.equal(saved.periods.rsi,14);
  assert.equal(saved.visibility["chart-rsi"],true);
}
function testDatedLatestCandleLabelCannotBecomeStale(){
  for(const file of ["stock-details.js","public-build/stock-details.js"]){
    const source=fs.readFileSync(path.join(root,file),"utf8");
    assert.match(source,/Latest observed candle · /);
    assert.doesNotMatch(source,/Today's observed candle/);
  }
}
testFailedResetSurvivesNextVisibilitySave();
testFailedApplySurvivesNextVisibilitySave();
testUnsavedFormDraftIsNotPersistedByVisibilitySave();
testStaleStorageNotificationReadsCurrentStoredRecord();
testResetRepairsMalformedStoredJson();
testDatedLatestCandleLabelCannotBecomeStale();
assert.equal(fs.readFileSync(path.join(root,"chart.js"),"utf8"),fs.readFileSync(path.join(root,"public-build/chart.js"),"utf8"));
console.log("Chart settings: pending applied state, unsaved drafts, stale storage events, malformed reset recovery and dated latest-candle label passed.");
