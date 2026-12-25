"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const I=require("./indicators.js");
const chartSource=fs.readFileSync(__dirname+"/chart.js","utf8");
const chartHtml=fs.readFileSync(__dirname+"/index.html","utf8");
const key="nepse-chart-indicator-settings-v1",layoutKey="nepse.chart.layouts.v1",ownerBindingKey="nepse.chart.account-owner.v1",accountSnapshotKey="nepse.chart.account-snapshot.v1",syncStateKey="nepse.chart.account-sync.v1";
function boot(store,failRead=false,failWrite=false,lockManager={request:async(name,options,task)=>task()},fetcher=async()=>{throw Error("offline")},failOnceAt=null,failWriteKey=null){
 const failures={read:failRead,write:failWrite},elements=new Map(),listeners=new Map(),globalListeners=new Map(),blockedWriteKeys=new Set(failWriteKey?[failWriteKey]:[]);
 let writeCount=0,failAt=failOnceAt;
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
 const localStorage={getItem:k=>{if(failures.read)throw Error("denied");return store.get(k)??null;},setItem:(k,v)=>{writeCount++;if(failures.write||blockedWriteKeys.has(k))throw Error("quota");if(failAt===writeCount){failAt=null;throw Error("quota");}store.set(k,v);},removeItem:k=>{if(failures.write)throw Error("quota");store.delete(k);}};
 vm.runInNewContext(chartSource,{document,localStorage,fetch:fetcher,AbortSignal,CustomEvent:class{},Event:class{constructor(type){this.type=type;}},console,I,NepseIndicators:I,navigator:{locks:lockManager},addEventListener:(type,fn)=>globalListeners.set(type,[...(globalListeners.get(type)||[]),fn])});
 return {element,fire:async(id,type,event={})=>{for(const fn of listeners.get(id+":"+type)||[])await fn(event);},emit:async(type,event={})=>{for(const fn of globalListeners.get(type)||[])await fn(event);},settle:()=>new Promise(resolve=>setImmediate(resolve)),setWriteAllowed:allowed=>{failures.write=!allowed;},setWriteKeyAllowed:(key,allowed)=>{if(allowed)blockedWriteKeys.delete(key);else blockedWriteKeys.add(key);}};
}
(async()=>{
 const store=new Map(),app=boot(store);
 for(const [id,value] of [["chart-period-rsi","11"],["chart-period-rsi-smoothing","7"],["chart-period-bands","30"],["chart-band-multiplier","2.5"],["chart-color-bands","#123abc"],["chart-color-vwap","#123456"],["chart-panel-order","adx,rsi,macd,atr,rvol,obv,mfi"],["chart-panel-height-rsi","180"],["chart-panel-height-adx","200"]]){
  app.element(id).value=value;await app.fire(id,"input");
 }
 assert.equal(app.element("chart-period-bands").value,"30","test input draft is present before visibility change");
 app.element("chart-bands").checked=true;await app.fire("chart-bands","change");
 app.element("chart-vwap").checked=true;await app.fire("chart-vwap","change");
 assert.equal(app.element("chart-period-bands").value,"30","visibility save must preserve the unapplied period draft");
 await app.fire("chart-settings-apply","click");
 app.element("chart-rsi").checked=false;await app.fire("chart-rsi","change");
 const saved=JSON.parse(store.get(key));
 assert.equal(saved.version,1);assert.equal(saved.periods.rsi,11);assert.equal(saved.periods["rsi-smoothing"],7);
 assert.equal(saved.periods.bands,30);assert.equal(saved.bandMultiplier,2.5);assert.equal(saved.colors.bands,"#123abc");assert.equal(saved.visibility["chart-vwap"],true);assert.equal(saved.colors.vwap,"#123456");
 assert.deepEqual(saved.panelOrder,["adx","rsi","macd","atr","rvol","obv","mfi"]);
 assert.equal(saved.panelHeights.rsi,180);assert.equal(saved.panelHeights.adx,200);
 assert.equal(saved.visibility["chart-rsi"],false);assert.equal(saved.visibility["chart-bands"],true);
 const restored=boot(store);
 assert.equal(Number(restored.element("chart-period-rsi").value),11);
 assert.equal(Number(restored.element("chart-period-rsi-smoothing").value),7);
 assert.equal(restored.element("chart-bands").checked,true);
 assert.equal(restored.element("chart-rsi").checked,false);assert.equal(restored.element("chart-vwap").checked,true);assert.equal(restored.element("chart-color-vwap").value,"#123456");
 assert.equal(restored.element("chart-panel-order").value,"adx,rsi,macd,atr,rvol,obv,mfi");
 assert.equal(restored.element("chart-panel-height-rsi").value,180);assert.equal(restored.element("chart-panel-height-adx").value,200);
 restored.element("chart-period-rsi").value="0";await restored.fire("chart-settings-apply","click");
 assert.deepEqual(JSON.parse(store.get(key)),saved);
 await restored.fire("chart-settings-reset","click");
 const defaults=JSON.parse(store.get(key));
 assert.equal(defaults.periods.rsi,14);assert.equal(defaults.periods["rsi-smoothing"],14);
 assert.equal(defaults.bandMultiplier,2);assert.equal(defaults.visibility["chart-rsi"],true);assert.equal(defaults.visibility["chart-bands"],false);
 assert.deepEqual(defaults.panelOrder,["rsi","macd","atr","rvol","obv","mfi","adx"]);assert.equal(defaults.visibility["chart-vwap"],false);assert.equal(defaults.colors.vwap,"#22d3ee");assert.equal(defaults.panelHeights.rsi,125);
 for(const raw of ["{",JSON.stringify({...saved,version:2}),JSON.stringify({...saved,periods:{...saved.periods,rsi:"11"}}),JSON.stringify({...saved,colors:{...saved.colors,bands:"red"}}),JSON.stringify({...saved,bandMultiplier:0}),JSON.stringify({...saved,visibility:{...saved.visibility,"chart-rsi":1}}),JSON.stringify({...saved,panelOrder:["rsi","rsi","atr","rvol","obv","mfi","adx"]}),JSON.stringify({...saved,panelHeights:{...saved.panelHeights,rsi:99}})]){
  const broken=new Map([[key,raw]]),fallback=boot(broken);
  assert.equal(Number(fallback.element("chart-period-rsi").value),14);
  assert.equal(fallback.element("chart-rsi").checked,true);
  assert.equal(broken.get(key),raw);
 }
 const denied=boot(new Map(),true,true);
 denied.element("chart-period-rsi").value="19";await denied.fire("chart-settings-apply","click");
 assert.match(denied.element("chart-settings-status").textContent,/storage unavailable/);
 const flakyStore=new Map(),flaky=boot(flakyStore,false,true);
 flaky.element("chart-period-rsi").value="19";await flaky.fire("chart-period-rsi","input");await flaky.fire("chart-settings-apply","click");
 assert.match(flaky.element("chart-settings-status").textContent,/storage unavailable/);
 assert.equal(flakyStore.has(key),false);
 assert.equal(flakyStore.has("nepse.chart.account-sync.v1"),false);
 flaky.setWriteAllowed(true);flaky.element("chart-ema9").checked=true;await flaky.fire("chart-ema9","change");
 assert.equal(JSON.parse(flakyStore.get(key)).periods.rsi,19);
 assert.equal(JSON.parse(flakyStore.get(key)).visibility["chart-ema9"],true);
 // A refused dirty-marker write cannot publish local defaults or replace a
 // fetched account snapshot. Only the marker key fails; other storage writes work.
 const markerFailureStore=new Map();
 let releaseMarkerGet,markerPuts=0;
 const markerGetGate=new Promise(resolve=>{releaseMarkerGet=resolve;});
 const markerLayout={id:"account-layout",name:"Account Swing",layout:{version:1,frame:"daily",count:80,periods:{...defaults.periods},colors:{...defaults.colors},checks:Object.fromEntries(["price-markers","vwap","ema9","ema21","ema200","ema55","ema20","ema50","sma50","bands","rsi","macd","atr","rvol","obv","mfi","adx","supertrend","psar","swings","levels","profile"].map(k=>[k,k==="rsi"])) ,smoothing:"SMMA",multiplier:2,supertrendMultiplier:3,step:.02,max:.2,width:1.7,opacity:1,height:125,style:"solid"}};
 const markerFetch=async(url,options={})=>{
  if(options.method==="GET"){await markerGetGate;return {ok:true,status:200,json:async()=>({revision:0,settings:defaults,layouts:[markerLayout],owner_key:"c".repeat(64)})};}
  markerPuts++;return {ok:true,status:200,json:async()=>({revision:1})};
 };
 const markerFailureApp=boot(markerFailureStore,false,false,undefined,markerFetch,null,syncStateKey);
 markerFailureApp.element("chart-period-rsi").value="23";
 await markerFailureApp.fire("chart-period-rsi","input");
 await markerFailureApp.fire("chart-settings-apply","click");
 assert.equal(markerFailureStore.has(key),false);
 assert.equal(markerFailureStore.has(accountSnapshotKey),false);
 assert.equal(markerFailureStore.has(syncStateKey),false);
 markerFailureApp.setWriteKeyAllowed(syncStateKey,true);
 releaseMarkerGet();await markerFailureApp.settle();await markerFailureApp.settle();
 assert.equal(markerPuts,0);
 const markerInstalled=JSON.parse(markerFailureStore.get(accountSnapshotKey));
 assert.equal(markerInstalled.settings.periods.rsi,14);
 assert.equal(markerInstalled.layouts[0].name,"Account Swing");
 // Legacy local reads remain permissive, but account PUT diagnostics identify
 // a control-character layout by an escaped name and give a repair action.
 const strictOwner="a".repeat(64);
 const strictLayoutStore=new Map([
  [key,JSON.stringify(defaults)],
  [layoutKey,JSON.stringify([{id:"tab-layout",name:"Swing\tprivate",layout:markerLayout.layout}])],
  [ownerBindingKey,strictOwner],
  [syncStateKey,JSON.stringify({dirty:true,baseRevision:1,ownerKey:strictOwner,generation:1})]
 ]);
 let strictLayoutPuts=0;
 const strictLayoutFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:1,settings:defaults,layouts:[],owner_key:strictOwner})};
  strictLayoutPuts++;return {ok:true,status:200,json:async()=>({revision:2})};
 };
 const strictLayoutApp=boot(strictLayoutStore,false,false,undefined,strictLayoutFetch);
 await strictLayoutApp.settle();await strictLayoutApp.settle();
 assert.equal(strictLayoutPuts,0);
 assert.match(strictLayoutApp.element("chart-settings-status").textContent,/Swing\\u0009private/);
 assert.match(strictLayoutApp.element("chart-settings-status").textContent,/Rename or delete it before syncing/);
 const layoutStore=new Map(),layout=boot(layoutStore);
 layout.element("chart-layout-name").value="Swing";
 await layout.fire("chart-layout-save","click");
 const savedLayouts=JSON.parse(layoutStore.get(layoutKey));
 assert.equal(savedLayouts.length,1);assert.equal(savedLayouts[0].name,"Swing");
 layout.element("chart-period-rsi").value="21";await layout.fire("chart-period-rsi","input");await layout.fire("chart-settings-apply","click");
 await layout.fire("chart-layout-load","click");
 assert.equal(Number(layout.element("chart-period-rsi").value),14);
 await layout.fire("chart-layout-delete","click");
 assert.deepEqual(JSON.parse(layoutStore.get(layoutKey)),[]);
 const supertrendStore=new Map(),trend=boot(supertrendStore);
 trend.element("chart-period-supertrend").value="17";
 trend.element("chart-supertrend-multiplier").value="2.4";
 await trend.fire("chart-settings-apply","click");
 const trendSettings=JSON.parse(supertrendStore.get(key));
 assert.equal(trendSettings.periods.supertrend,17);
 assert.equal(trendSettings.supertrendMultiplier,2.4);
 const trendReload=boot(supertrendStore);
 assert.equal(Number(trendReload.element("chart-period-supertrend").value),17);
 assert.equal(Number(trendReload.element("chart-supertrend-multiplier").value),2.4);
 trendReload.element("chart-supertrend-multiplier").value="0";
 await trendReload.fire("chart-settings-apply","click");
 assert.deepEqual(JSON.parse(supertrendStore.get(key)),trendSettings);
 trendReload.element("chart-supertrend-multiplier").value="2.4";
 trendReload.element("chart-layout-name").value="Trend";
 await trendReload.fire("chart-layout-save","click");
 const [trendLayout]=JSON.parse(supertrendStore.get(layoutKey));
 assert.equal(trendLayout.layout.periods.supertrend,17);
 assert.equal(trendLayout.layout.supertrendMultiplier,2.4);
 await trendReload.fire("chart-settings-reset","click");
 assert.equal(Number(trendReload.element("chart-period-supertrend").value),10);
 assert.equal(Number(trendReload.element("chart-supertrend-multiplier").value),3);
 await trendReload.fire("chart-layout-load","click");
 assert.equal(Number(trendReload.element("chart-period-supertrend").value),17);
 assert.equal(Number(trendReload.element("chart-supertrend-multiplier").value),2.4);
 delete trendLayout.layout.periods.supertrend;
 delete trendLayout.layout.supertrendMultiplier;
 supertrendStore.set(layoutKey,JSON.stringify([trendLayout]));
 await trendReload.fire("chart-layout-load","click");
 assert.equal(Number(trendReload.element("chart-period-supertrend").value),10);
 assert.equal(Number(trendReload.element("chart-supertrend-multiplier").value),3);
 const noLocks=boot(new Map(),false,false,{});
 await noLocks.settle();
 await noLocks.fire("chart-layout-save","click");
 assert.match(noLocks.element("chart-layout-status").textContent,/Web Locks/);
 // Failed account writes survive reload and retry against the same base revision.
 const ownerA="a".repeat(64),ownerB="b".repeat(64);
 const pendingStore=new Map([[key,JSON.stringify({...defaults,periods:{...defaults.periods,rsi:23}})],[layoutKey,"[]"],[ownerBindingKey,ownerA]]);
 let pendingRevision=0,failFirstPut=true;
 const pendingFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:pendingRevision,settings:defaults,layouts:[],owner_key:ownerA})};
  const body=JSON.parse(options.body);
  if(failFirstPut){failFirstPut=false;throw Error("network unavailable");}
  if(body.expected_revision!==pendingRevision)return {ok:false,status:409,json:async()=>({detail:{current:{revision:pendingRevision}}})};
  pendingRevision++;
  return {ok:true,status:200,json:async()=>({revision:pendingRevision})};
 };
 const pendingFirst=boot(pendingStore,false,false,undefined,pendingFetch);await pendingFirst.settle();
 const pendingMarker=JSON.parse(pendingStore.get("nepse.chart.account-sync.v1"));assert.equal(pendingMarker.dirty,true);assert.equal(pendingMarker.baseRevision,0);assert.equal(pendingMarker.ownerKey,ownerA);assert.equal(pendingMarker.generation,1);
 assert.equal(JSON.parse(pendingStore.get(accountSnapshotKey)).settings.periods.rsi,23);
 const pendingSecond=boot(pendingStore,false,false,undefined,pendingFetch);await pendingSecond.settle();await pendingSecond.settle();
 assert.equal(pendingRevision,1);assert.equal(JSON.parse(pendingStore.get(syncStateKey)).dirty,false);
 assert.equal(pendingStore.get(ownerBindingKey),ownerA);
 assert.equal(JSON.parse(pendingStore.get(accountSnapshotKey)).settings.periods.rsi,23);
 assert.match(pendingSecond.element("chart-settings-status").textContent,/synchronized/);
 assert.match(pendingSecond.element("chart-layout-status").textContent,/synchronized/);
 // A second tab's edit advances the shared persisted generation while the first
 // tab's PUT is in flight. The first acknowledgement must not clear that edit.
 const multiStore=new Map();
 let multiRevision=1,releaseFirstPut,signalFirstPut;
 const firstPutStarted=new Promise(resolve=>{signalFirstPut=resolve;});
 const firstPutGate=new Promise(resolve=>{releaseFirstPut=resolve;});
 let accountSnapshot=defaults;
 const firstTabFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:multiRevision,settings:accountSnapshot,layouts:[],owner_key:ownerA})};
  const body=JSON.parse(options.body);
  if(body.expected_revision!==multiRevision)return {ok:false,status:409,json:async()=>({})};
  if(multiRevision===1){signalFirstPut();await firstPutGate;}
  if(body.expected_revision!==multiRevision)return {ok:false,status:409,json:async()=>({})};
  multiRevision++;accountSnapshot=body.snapshot.settings;
  return {ok:true,status:200,json:async()=>({revision:multiRevision})};
 };
 const secondTabFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:multiRevision,settings:accountSnapshot,layouts:[],owner_key:ownerA})};
  throw Error("second tab temporarily offline");
 };
 const sharedLocks={request:async(name,options,task)=>task()};
 const firstTab=boot(multiStore,false,false,sharedLocks,firstTabFetch);
 const secondTab=boot(multiStore,false,false,sharedLocks,secondTabFetch);
 await firstTab.settle();await secondTab.settle();
 firstTab.element("chart-period-rsi").value="21";
 await firstTab.fire("chart-settings-apply","click");
 let firstPutTimeout;
 await Promise.race([
  firstPutStarted,
  new Promise((_,reject)=>{firstPutTimeout=setTimeout(()=>reject(new Error("first tab never started its account PUT")),5000);}),
 ]);
 clearTimeout(firstPutTimeout);
 secondTab.element("chart-period-rsi").value="23";
 await secondTab.fire("chart-settings-apply","click");
 await secondTab.settle();
 const sharedDirty=JSON.parse(multiStore.get("nepse.chart.account-sync.v1"));
 assert.equal(sharedDirty.generation,2);
 releaseFirstPut();
 for(let i=0;i<8;i++){await firstTab.settle();await secondTab.settle();}
 assert.equal(multiRevision,3);
 assert.equal(accountSnapshot.periods.rsi,23);
 assert.equal(JSON.parse(multiStore.get(accountSnapshotKey)).settings.periods.rsi,23);
 assert.equal(JSON.parse(multiStore.get(syncStateKey)).dirty,false);
 // A delayed owner-A acknowledgement must not rewrite a snapshot installed
 // by another tab for owner B, and later retries must stay blocked.
 const ownerRaceStore=new Map();
 let releaseOwnerPut,signalOwnerPut,ownerRacePuts=0;
 const ownerPutStarted=new Promise(resolve=>{signalOwnerPut=resolve;});
 const ownerPutGate=new Promise(resolve=>{releaseOwnerPut=resolve;});
 const ownerRaceFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:1,settings:defaults,layouts:[],owner_key:ownerA})};
  ownerRacePuts++;signalOwnerPut();await ownerPutGate;
  return {ok:true,status:200,json:async()=>({revision:2})};
 };
 const ownerRaceApp=boot(ownerRaceStore,false,false,undefined,ownerRaceFetch);
 await ownerRaceApp.settle();await ownerRaceApp.settle();
 ownerRaceApp.element("chart-period-rsi").value="22";
 await ownerRaceApp.fire("chart-period-rsi","input");
 await ownerRaceApp.fire("chart-settings-apply","click");
 await ownerPutStarted;
 ownerRaceStore.set(accountSnapshotKey,JSON.stringify({version:1,settings:defaults,layouts:[],ownerKey:ownerB,revision:7}));
 await ownerRaceApp.emit("storage",{key:accountSnapshotKey});
 releaseOwnerPut();
 for(let i=0;i<8;i++)await ownerRaceApp.settle();
 const ownerRaceSnapshot=JSON.parse(ownerRaceStore.get(accountSnapshotKey));
 assert.equal(ownerRaceSnapshot.ownerKey,ownerB);
 assert.equal(ownerRaceSnapshot.revision,7);
 assert.equal(JSON.parse(ownerRaceStore.get(syncStateKey)).ownerKey,ownerA);
 assert.equal(JSON.parse(ownerRaceStore.get(syncStateKey)).dirty,true);
 assert.equal(ownerRacePuts,1);
 assert.equal(ownerRaceApp.element("chart-sync-conflict").hidden,false);
 assert.equal(Number(ownerRaceApp.element("chart-period-rsi").value),14,"another tab's owner switch must hide the prior owner's settings");
 // A competing account revision prompts rather than replacing an unsynchronized local copy.
 const conflictStore=new Map([[key,JSON.stringify({...defaults,periods:{...defaults.periods,rsi:24}})],[layoutKey,"[]"],[ownerBindingKey,ownerA],["nepse.chart.account-sync.v1",JSON.stringify({dirty:true,baseRevision:0,ownerKey:ownerA})]]);
 const conflictFetch=async()=>({ok:true,status:200,json:async()=>({revision:1,settings:defaults,layouts:[],owner_key:ownerB})});
 const conflictApp=boot(conflictStore,false,false,undefined,conflictFetch);await conflictApp.settle();
 assert.equal(conflictApp.element("chart-sync-conflict").hidden,false);
 assert.equal(JSON.parse(conflictStore.get(key)).periods.rsi,24);
 // Edits made while the first-time migration PUT is pending are sent after migration, not overwritten.
 const raceStore=new Map([[key,JSON.stringify(defaults)],[layoutKey,"[]"],[ownerBindingKey,ownerA]]);
 let raceRevision=0,releaseMigration;
 const migrationWait=new Promise(resolve=>{releaseMigration=resolve;});
 let firstPut=true;
 const raceFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:raceRevision,settings:defaults,layouts:[],owner_key:ownerA})};
  const body=JSON.parse(options.body);
  if(firstPut){firstPut=false;await migrationWait;}
  if(body.expected_revision!==raceRevision)return {ok:false,status:409,json:async()=>({detail:{current:{revision:raceRevision}}})};
  raceRevision++;
  return {ok:true,status:200,json:async()=>({revision:raceRevision,settings:body.snapshot.settings,layouts:body.snapshot.layouts})};
 };
 const raceApp=boot(raceStore,false,false,undefined,raceFetch);
 await new Promise(resolve=>setImmediate(resolve));
 raceApp.element("chart-period-rsi").value="27";
 await raceApp.fire("chart-period-rsi","input");
 await raceApp.fire("chart-settings-apply","click");
 releaseMigration();await raceApp.settle();await raceApp.settle();await raceApp.settle();
 assert.equal(raceRevision,2);
 assert.equal(JSON.parse(raceStore.get(accountSnapshotKey)).settings.periods.rsi,27);
 assert.equal(JSON.parse(raceStore.get(syncStateKey)).dirty,false);
 // Legacy browser data is not silently copied into a different account; import requires an explicit choice.
 const unboundStore=new Map([[key,JSON.stringify({...defaults,periods:{...defaults.periods,rsi:31}})],[layoutKey,"[]"],[ownerBindingKey,ownerA]]);
 let unboundPuts=0,unboundRevision=0;
 const unboundFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:unboundRevision,settings:defaults,layouts:[],owner_key:ownerB})};
  unboundPuts++;const body=JSON.parse(options.body);assert.equal(body.expected_revision,unboundRevision);
  unboundRevision++;return {ok:true,status:200,json:async()=>({revision:unboundRevision})};
 };
 const unboundApp=boot(unboundStore,false,false,undefined,unboundFetch);await unboundApp.settle();
 assert.equal(unboundPuts,0);assert.equal(unboundApp.element("chart-sync-conflict").hidden,false);
 assert.equal(JSON.parse(unboundStore.get(key)).periods.rsi,31);
 await unboundApp.fire("chart-sync-keep-local","click");await unboundApp.settle();await unboundApp.settle();
 assert.equal(unboundPuts,1);assert.equal(unboundRevision,1);assert.equal(JSON.parse(unboundStore.get(accountSnapshotKey)).ownerKey,ownerB);
 assert.equal(JSON.parse(unboundStore.get(accountSnapshotKey)).settings.periods.rsi,31);

 // A stale startup response from a slower tab cannot overwrite a newer installed account revision.
 const staleStore=new Map();
 let releaseOldSnapshot,signalOldSnapshotStarted;
 const oldSnapshotWait=new Promise(resolve=>{releaseOldSnapshot=resolve;});
 const oldSnapshotStarted=new Promise(resolve=>{signalOldSnapshotStarted=resolve;});
 const oldSnapshotFetch=async()=>{signalOldSnapshotStarted();await oldSnapshotWait;return {ok:true,status:200,json:async()=>({revision:1,settings:{...defaults,periods:{...defaults.periods,rsi:21}},layouts:[],owner_key:ownerA})};};
 const newSnapshotFetch=async()=>({ok:true,status:200,json:async()=>({revision:2,settings:{...defaults,periods:{...defaults.periods,rsi:32}},layouts:[],owner_key:ownerA})});
 const oldSnapshotApp=boot(staleStore,false,false,undefined,oldSnapshotFetch);
 await oldSnapshotStarted;
 const newSnapshotApp=boot(staleStore,false,false,undefined,newSnapshotFetch);
 await newSnapshotApp.settle();await newSnapshotApp.settle();
 assert.equal(JSON.parse(staleStore.get(accountSnapshotKey)).revision,2);
 releaseOldSnapshot();await oldSnapshotApp.settle();await oldSnapshotApp.settle();
 assert.equal(JSON.parse(staleStore.get(accountSnapshotKey)).settings.periods.rsi,32);
 assert.equal(JSON.parse(staleStore.get(accountSnapshotKey)).revision,2);

 // An incomplete startup snapshot write rolls back all keys, not just the first setting.
 const startupRollbackStore=new Map();
 const startupRollbackFetch=async()=>({ok:true,status:200,json:async()=>({revision:1,settings:defaults,layouts:[],owner_key:ownerA})});
 const startupRollbackApp=boot(startupRollbackStore,false,false,undefined,startupRollbackFetch,1);
 await startupRollbackApp.settle();await startupRollbackApp.settle();
 assert.equal(startupRollbackStore.has(key),false);
 assert.equal(startupRollbackStore.has(layoutKey),false);
 assert.equal(startupRollbackStore.has(ownerBindingKey),false);
 assert.equal(startupRollbackStore.has("nepse.chart.account-revision.v1"),false);

 // Account-bound browser preferences are not rendered before the owner lookup completes.
 let releaseOwnerLookup;
 const ownerLookupWait=new Promise(resolve=>{releaseOwnerLookup=resolve;});
 const boundStore=new Map([[key,JSON.stringify({...defaults,periods:{...defaults.periods,rsi:37}})],[layoutKey,"[]"],[ownerBindingKey,ownerA]]);
 const boundFetch=async()=>{await ownerLookupWait;return {ok:true,status:200,json:async()=>({revision:1,settings:defaults,layouts:[],owner_key:ownerB})};};
 const boundApp=boot(boundStore,false,false,undefined,boundFetch);
 assert.equal(boundApp.element("chart-period-rsi").value,14);
 releaseOwnerLookup();await boundApp.settle();await boundApp.settle();
 assert.equal(boundApp.element("chart-period-rsi").value,14);
 assert.equal(boundApp.element("chart-sync-conflict").hidden,false);

 // Keep-this-device rebases pending edits to the latest account revision before its single PUT.
 const rebaseStore=new Map([[key,JSON.stringify({...defaults,periods:{...defaults.periods,rsi:33}})],[layoutKey,"[]"],[ownerBindingKey,ownerA],["nepse.chart.account-sync.v1",JSON.stringify({dirty:true,generation:4,baseRevision:0,ownerKey:ownerA})],["nepse.chart.account-sync-generation.v1","4"],["nepse.chart.account-revision.v1",JSON.stringify({ownerKey:ownerA,revision:0})]]);
 let rebasePutRevision=null,rebaseRevision=1;
 const rebaseFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:rebaseRevision,settings:defaults,layouts:[],owner_key:ownerA})};
  const body=JSON.parse(options.body);rebasePutRevision=body.expected_revision;
  assert.equal(body.expected_revision,1);
  rebaseRevision++;
  return {ok:true,status:200,json:async()=>({revision:rebaseRevision})};
 };
 const rebaseApp=boot(rebaseStore,false,false,undefined,rebaseFetch);await rebaseApp.settle();
 assert.equal(rebaseApp.element("chart-sync-conflict").hidden,false);
 await rebaseApp.fire("chart-sync-keep-local","click");await rebaseApp.settle();await rebaseApp.settle();
 assert.equal(rebasePutRevision,1);
 assert.equal(JSON.parse(rebaseStore.get(syncStateKey)).dirty,false);
 assert.equal(JSON.parse(rebaseStore.get(accountSnapshotKey)).revision,2);
 // Browser and server agree on Unicode code-point identity limits.
 assert.match(chartHtml, /id="chart-sync-use-account"/);
 assert.match(chartHtml, /id="chart-sync-keep-local"/);
 const unicodeName="😀".repeat(40);
 const unicodeFetch=async()=>({ok:true,status:200,json:async()=>({revision:1,settings:defaults,layouts:[{id:"unicode-layout",name:unicodeName,layout:trendLayout.layout}],owner_key:ownerB})});
 const unicodeStore=new Map(),unicodeApp=boot(unicodeStore,false,false,undefined,unicodeFetch);await unicodeApp.settle();
 const unicodeSnapshot=JSON.parse(unicodeStore.get(accountSnapshotKey));
 assert.equal(unicodeSnapshot.layouts[0].name,unicodeName);
 assert.equal([...unicodeSnapshot.layouts[0].name].length,40);

 // Legacy names containing an internal tab remain readable, but new saves reject it.
 const legacyNameStore=new Map([[layoutKey,JSON.stringify([{id:"legacy-layout",name:"Swing\tprivate",layout:trendLayout.layout}])]]);
 const legacyNameApp=boot(legacyNameStore);
 legacyNameApp.element("chart-layout-list").value="legacy-layout";
 await legacyNameApp.fire("chart-layout-load","click");await legacyNameApp.settle();
 assert.match(legacyNameApp.element("chart-layout-status").textContent,/Loaded browser-local layout/);
 const unicodeSpaceStore=new Map(),unicodeSpaceApp=boot(unicodeSpaceStore);
 unicodeSpaceApp.element("chart-layout-name").value="\u0085Swing";
 await unicodeSpaceApp.fire("chart-layout-save","click");
 assert.match(unicodeSpaceApp.element("chart-layout-status").textContent,/without control characters/);
 assert.equal(unicodeSpaceStore.has(layoutKey),false);

 // Applying a saved layout must release the cross-tab mutation lock first.
 let lockDepth=0,appliedOutsideLock=false;
 const trackingLocks={request:async(name,options,task)=>{lockDepth++;try{return await task();}finally{lockDepth--;}}};
 const lockStore=new Map(),lockApp=boot(lockStore,false,false,trackingLocks);
 lockApp.element("chart-layout-name").value="Daily";
 await lockApp.fire("chart-layout-save","click");await lockApp.settle();
 lockApp.element("chart-frame").value="weekly";
 lockApp.element("chart-frame").addEventListener("change",()=>{appliedOutsideLock=lockDepth===0;});
 lockApp.element("chart-layout-list").value=JSON.parse(lockStore.get(layoutKey))[0].id;
 await lockApp.fire("chart-layout-load","click");await lockApp.settle();
 assert.equal(appliedOutsideLock,true);

 // A partial account-snapshot write rolls back every browser key atomically.
 const rollbackLocal={...defaults,periods:{...defaults.periods,rsi:31}};
 const rollbackStore=new Map([[key,JSON.stringify(rollbackLocal)],[layoutKey,"[]"],[ownerBindingKey,ownerA]]);
 const rollbackFetch=async()=>({ok:true,status:200,json:async()=>({revision:4,settings:defaults,layouts:[],owner_key:ownerB})});
 const rollbackApp=boot(rollbackStore,false,false,undefined,rollbackFetch,1);
 await rollbackApp.settle();
 await rollbackApp.fire("chart-sync-use-account","click");await rollbackApp.settle();await rollbackApp.settle();
 assert.equal(JSON.parse(rollbackStore.get(key)).periods.rsi,31);
 assert.equal(rollbackStore.get(layoutKey),"[]");
 assert.equal(rollbackStore.get(ownerBindingKey),ownerA);
 assert.equal(rollbackApp.element("chart-sync-conflict").hidden,false);

 // A refused Keep-this-device write is persisted as blocked and never retried on startup.
 const refusedStore=new Map([[key,JSON.stringify(rollbackLocal)],[layoutKey,"[]"],[ownerBindingKey,ownerA]]);
 let refusedPuts=0;
 const refusedFetch=async(url,options={})=>{
  if(options.method==="GET")return {ok:true,status:200,json:async()=>({revision:4,settings:defaults,layouts:[],owner_key:ownerB})};
  refusedPuts++;return {ok:false,status:503,json:async()=>({})};
 };
 const refusedApp=boot(refusedStore,false,false,undefined,refusedFetch);
 await refusedApp.settle();await refusedApp.fire("chart-sync-keep-local","click");await refusedApp.settle();await refusedApp.settle();
 assert.equal(refusedPuts,1);
 assert.equal(JSON.parse(refusedStore.get("nepse.chart.account-sync.v1")).blocked,true);
 // Ordinary edits cannot clear the explicit retry block after a refused save.
 refusedApp.element("chart-period-rsi").value="12";
 await refusedApp.fire("chart-period-rsi","input");
 await refusedApp.fire("chart-settings-apply","click");
 assert.equal(JSON.parse(refusedStore.get("nepse.chart.account-sync.v1")).blocked,true);
 assert.equal(refusedPuts,1);
 const refusedReload=boot(refusedStore,false,false,undefined,refusedFetch);
 await refusedReload.settle();await refusedReload.settle();
 assert.equal(refusedPuts,1);
 assert.equal(refusedReload.element("chart-sync-conflict").hidden,false);

 console.log("NEPSE chart settings, storage isolation and saved-layout tests passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
