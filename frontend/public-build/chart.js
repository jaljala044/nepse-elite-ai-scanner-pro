"use strict";
(() => {
const el=id=>document.getElementById(id), svg=el("price-chart");
const ns="http://www.w3.org/2000/svg";
let reviewed=false, drawings=[], anchor=null, scenarioPlan=null; let rows=[],events=[],symbol="",generation=0,structureGeneration=0;
function status(id,msg){const target=el(id);if(target)target.textContent=msg;}
function node(tag,attrs,text){const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;svg.append(n);return n;}
function bucket(day,frame){if(frame==="monthly")return day.slice(0,7);const d=new Date(day+"T00:00:00Z");const shift=day<"2026-04-06"?d.getUTCDay():(d.getUTCDay()+6)%7;d.setUTCDate(d.getUTCDate()-shift);return d.toISOString().slice(0,10);}
function aggregate(frame){if(frame==="daily")return rows;const m=new Map();for(const r of rows){const k=bucket(r.date,frame),a=m.get(k);if(a){a.high=Math.max(a.high,r.high);a.low=Math.min(a.low,r.low);a.close=r.close;a.volume+=r.volume;a.date=r.date;}else m.set(k,{...r});}return [...m.values()].slice(0,-1);}
function renderIndicatorPanel(host,p,count){
 const make=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;};
 const heading=document.createElement("h4");heading.textContent=p.label;host.append(heading);
 const series=p.series.map(s=>({...s,values:s.values.slice(-count)}));
 const vals=series.flatMap(s=>s.values.filter(Number.isFinite));
 const note=document.createElement("p");note.textContent=series.map(s=>s.label+": "+(Number.isFinite(s.values.at(-1))?s.values.at(-1).toFixed(2):"Insufficient history")).join(" · ");host.append(note);
 if(!vals.length)return;
 const guides=p.guides||[],min=p.bounds?.[0]??Math.min(...vals,...guides),max=p.bounds?.[1]??Math.max(...vals,...guides),span=max-min||1;
 const y=v=>110-(v-min)/span*90,x=i=>10+920/count*(i+.5);
 const graph=make("svg",{viewBox:"0 0 1000 125",width:"100%",height:panelHeight,preserveAspectRatio:"none",role:"img","aria-label":p.label+" over same visible observations as price"});
 for(const v of guides)graph.append(make("line",{x1:10,x2:930,y1:y(v),y2:y(v),stroke:"#64748b","stroke-dasharray":"4 4"}));
 for(const s of series){let d="",started=false;s.values.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}if(s.histogram){graph.append(make("rect",{x:x(i)-920/count*.3,y:Math.min(y(0),y(v)),width:920/count*.6,height:Math.abs(y(v)-y(0)),fill:v>=0?"#45d6a0":"#ef6874",opacity:.55*lineOpacity}));return;}d+=(started?" L":" M")+x(i)+" "+y(v);started=true;});if(d)graph.append(make("path",{d,fill:"none",stroke:s.color,"stroke-width":lineWidth,"stroke-dasharray":lineStyle==="dashed"?"6 4":lineStyle==="dotted"?"1 4":"none",opacity:lineOpacity}));}
 graph.append(make("text",{x:935,y:24,fill:"#98a8bc","font-size":12},max.toFixed(2)),make("text",{x:935,y:110,fill:"#98a8bc","font-size":12},min.toFixed(2)));
 host.append(graph);
}
function smoothingMethod(smoothing){return {SMMA:"wilder",SMA:"sma",EMA:"ema",WMA:"wma",VWMA:"vwma"}[smoothing]||null;}
function hasSmoothingMethod(api,smoothing){const method=smoothingMethod(smoothing);return Boolean(method&&typeof api?.[method]==="function");}
const periodDefaults=Object.freeze({"ema9":9,"ema21":21,"ema200":200,"ema55":55,"ema20":20,"ema50":50,"sma50":50,"bands":20,"rsi":14,"rsi-smoothing":14,"atr":14,"rvol":20,"macd-fast":12,"macd-slow":26,"macd-signal":9}), colorDefaults=Object.freeze({"ema9":"#eab308","ema21":"#fb923c","ema200":"#f472b6","ema55":"#60a5fa","ema20":"#45d6a0","ema50":"#f0d78e","sma50":"#c084fc","bands":"#a78bfa"});
let periods={...periodDefaults},colors={...colorDefaults},bandMultiplier=2,rsiSmoothing="SMMA",psarStep=.02,psarMax=.2,lineWidth=1.7,lineStyle="solid",lineOpacity=1,panelHeight=125;
const settingsKey="nepse-chart-indicator-settings-v1";
const visibilityIds=["chart-price-markers","chart-ema9","chart-ema21","chart-ema200","chart-ema55","chart-ema20","chart-ema50","chart-sma50","chart-bands","chart-rsi","chart-macd","chart-atr","chart-rvol","chart-obv","chart-mfi","chart-adx","chart-supertrend","chart-psar","chart-swings","chart-levels","chart-profile"];
const visibilityDefaults=Object.freeze(Object.fromEntries(visibilityIds.map(id=>[id,!!el(id)?.checked])));
const defaultSettings=()=>({version:1,periods:{...periodDefaults},colors:{...colorDefaults},bandMultiplier:2,visibility:{...visibilityDefaults},rsiSmoothing:"SMMA",psarStep:.02,psarMax:.2,lineWidth:1.7,lineStyle:"solid",lineOpacity:1,panelHeight:125});
const cloneSettings=r=>({version:1,periods:{...r.periods},colors:{...r.colors},bandMultiplier:r.bandMultiplier,visibility:{...r.visibility},rsiSmoothing:r.rsiSmoothing,psarStep:r.psarStep,psarMax:r.psarMax,lineWidth:r.lineWidth,lineStyle:r.lineStyle,lineOpacity:r.lineOpacity,panelHeight:r.panelHeight});
function normalizeSettings(record){
 if(!record||typeof record!=="object"||Array.isArray(record)||record.version!==1||!record.periods||!record.colors||!record.visibility)return null;
 const defaults=defaultSettings();
 const normalized={...defaults,periods:{...defaults.periods,...record.periods},colors:{...defaults.colors,...record.colors},visibility:{...defaults.visibility,...record.visibility}};
 for(const key of ["bandMultiplier","rsiSmoothing","psarStep","psarMax","lineWidth","lineStyle","lineOpacity","panelHeight"])if(record[key]!==undefined)normalized[key]=record[key];
 return validSettings(normalized)?normalized:null;
}
function validSettings(record){
 if(!record||record.version!==1||!record.periods||!record.colors||!record.visibility)return false;
 return Object.keys(periodDefaults).every(k=>Number.isInteger(record.periods[k])&&record.periods[k]>=1&&record.periods[k]<=1000)
 &&record.periods["macd-fast"]<record.periods["macd-slow"]
 &&Object.keys(colorDefaults).every(k=>typeof record.colors[k]==="string"&&/^#[0-9a-f]{6}$/i.test(record.colors[k]))
 &&Number.isFinite(record.bandMultiplier)&&record.bandMultiplier>=.1&&record.bandMultiplier<=10
 &&visibilityIds.every(id=>typeof record.visibility[id]==="boolean")
 &&["SMMA","SMA","EMA","WMA","VWMA"].includes(record.rsiSmoothing)
 &&Number.isFinite(record.psarStep)&&record.psarStep>=0.001&&Number.isFinite(record.psarMax)&&record.psarMax>=record.psarStep&&record.psarMax<=1
 &&Number.isFinite(record.lineWidth)&&record.lineWidth>=.5&&record.lineWidth<=5
 &&["solid","dashed","dotted"].includes(record.lineStyle)
 &&Number.isFinite(record.lineOpacity)&&record.lineOpacity>=.1&&record.lineOpacity<=1
 &&Number.isInteger(record.panelHeight)&&record.panelHeight>=100&&record.panelHeight<=250;
}
let savedSettings=defaultSettings();
const settingsDraftVersions=new Map();
function markSettingsDraft(id){settingsDraftVersions.set(id,(settingsDraftVersions.get(id)||0)+1);}
function captureSettingsDrafts(){return new Map(settingsDraftVersions);}
function clearCapturedSettingsDrafts(snapshot){for(const [id,version] of snapshot)if(settingsDraftVersions.get(id)===version)settingsDraftVersions.delete(id);}
function syncSettings(record,updateControls=false){
 if(updateControls){
  for(const [key,value] of Object.entries(record.periods)){const id="chart-period-"+key,input=el(id);if(input&&!settingsDraftVersions.has(id))input.value=value;}
  for(const [key,value] of Object.entries(record.colors)){const id="chart-color-"+key,input=el(id);if(input&&!settingsDraftVersions.has(id))input.value=value;}
  const controlValues={"band-multiplier":record.bandMultiplier,"rsi-smoothing-type":record.rsiSmoothing,"psar-step":record.psarStep,"psar-max":record.psarMax,"line-width":record.lineWidth,"line-style":record.lineStyle,"line-opacity":record.lineOpacity,"panel-height":record.panelHeight};
  for(const [id,value] of Object.entries(controlValues)){const controlId="chart-"+id,input=el(controlId);if(input&&!settingsDraftVersions.has(controlId))input.value=value;}
  for(const id of visibilityIds){const input=el(id);if(input)input.checked=record.visibility[id];}
 }
 periods={...record.periods};colors={...record.colors};bandMultiplier=record.bandMultiplier;rsiSmoothing=record.rsiSmoothing;psarStep=record.psarStep;psarMax=record.psarMax;lineWidth=record.lineWidth;lineStyle=record.lineStyle;lineOpacity=record.lineOpacity;panelHeight=record.panelHeight;savedSettings=cloneSettings(record);
}
let unsavedSettingsPatch={};
function mergeSettingsPatch(a,b){
 return {...a,...b,periods:{...(a.periods||{}),...(b.periods||{})},colors:{...(a.colors||{}),...(b.colors||{})},visibility:{...(a.visibility||{}),...(b.visibility||{})}};
}
function applySettingsPatch(record,patch){
 const merged={...record,periods:{...record.periods,...(patch.periods||{})},colors:{...record.colors,...(patch.colors||{})},visibility:{...record.visibility,...(patch.visibility||{})}};
 for(const key of ["bandMultiplier","rsiSmoothing","psarStep","psarMax","lineWidth","lineStyle","lineOpacity","panelHeight"])if(patch[key]!==undefined)merged[key]=patch[key];
 return merged;
}
async function persistSettingsPatch(patch){
 unsavedSettingsPatch=mergeSettingsPatch(unsavedSettingsPatch,patch);
 try{
  const locks=globalThis.navigator?.locks;
  if(!locks||typeof locks.request!=="function")return false;
  const saved=await locks.request(settingsKey,{mode:"exclusive"},async()=>{
   const raw=localStorage.getItem(settingsKey),latest=raw===null?defaultSettings():normalizeSettings(JSON.parse(raw));
   if(!latest)return false;
   const merged=applySettingsPatch(latest,unsavedSettingsPatch);
   if(!validSettings(merged))return false;
   localStorage.setItem(settingsKey,JSON.stringify(merged));
   const verifyRaw=localStorage.getItem(settingsKey);if(verifyRaw===null)return false;
   const verified=normalizeSettings(JSON.parse(verifyRaw));if(!verified)return false;
   syncSettings(verified,true);unsavedSettingsPatch={};return true;
  });
  return saved===true;
 }catch{return false;}
}
async function reconcileSettingsFromStorage(){
 try{
  const raw=localStorage.getItem(settingsKey),record=raw===null?defaultSettings():normalizeSettings(JSON.parse(raw));
  if(!record)return;
  const current=applySettingsPatch(record,unsavedSettingsPatch);
  if(!validSettings(current))return;
  syncSettings(current,true);draw();
 }catch{}
}

function restoreIndicatorSettings(){
 try{
  const raw=localStorage.getItem(settingsKey);
  if(raw===null){syncSettings(defaultSettings(),true);return;}
  const record=normalizeSettings(JSON.parse(raw));
  if(!record){syncSettings(defaultSettings(),true);status("chart-settings-status","Saved indicator settings invalid or unsupported; factory defaults retained.");return;}
  syncSettings(record,true);status("chart-settings-status","Saved browser indicator settings restored. Scanner strategy unchanged.");
 }catch{syncSettings(defaultSettings(),true);status("chart-settings-status","Saved indicator settings unavailable; factory defaults retained.");}
}
async function visibilityChanged(id){
 const saved=await persistSettingsPatch({visibility:{[id]:!!el(id)?.checked}});
 status("chart-settings-status",saved?"Chart visibility saved without replacing other tabs' settings.":"Chart visibility applied in memory; browser storage unavailable.");draw();
}
if(typeof globalThis.addEventListener==="function")globalThis.addEventListener("storage",async event=>{
 if(event.key===settingsKey||event.key===null)await reconcileSettingsFromStorage();
 if(event.key===layoutKey||event.key===null)refreshLayouts();
});
async function applyIndicatorSettings({fullSnapshot=false}={}){
 const appliedDrafts=captureSettingsDrafts();
 const next={...periods};
 for(const key of Object.keys(periodDefaults)){const input=el("chart-period-"+key),raw=input?.value,v=input&&raw!==""?Number(raw):periods[key];if(!Number.isInteger(v)||v<1||v>1000){status("chart-settings-status","Invalid period: "+key+". Previous settings retained.");return false;}next[key]=v;}
 const multiplierInput=el("chart-band-multiplier"),m=multiplierInput&&multiplierInput.value!==""?Number(multiplierInput.value):bandMultiplier;
 if(!Number.isFinite(m)||m<.1||m>10||next["macd-fast"]>=next["macd-slow"]){status("chart-settings-status","Invalid multiplier or MACD periods. Previous settings retained.");return false;}
 const nextColors={...colors};
 for(const key of Object.keys(colorDefaults)){const input=el("chart-color-"+key);if(!input)continue;const v=input.value;if(!/^#[0-9a-f]{6}$/i.test(v)){status("chart-settings-status","Invalid color. Previous settings retained.");return false;}nextColors[key]=v;}
 const smoothing=el("chart-rsi-smoothing-type")?.value||rsiSmoothing;
 if(!["SMMA","SMA","EMA","WMA","VWMA"].includes(smoothing)||!hasSmoothingMethod(globalThis.NepseIndicators,smoothing)){status("chart-settings-status","Selected RSI smoothing is unavailable in the loaded indicator library; previous settings retained.");return false;}
 const stepInput=el("chart-psar-step"),maxInput=el("chart-psar-max"),step=stepInput&&stepInput.value!==""?Number(stepInput.value):psarStep,max=maxInput&&maxInput.value!==""?Number(maxInput.value):psarMax;
 if(!Number.isFinite(step)||!Number.isFinite(max)||step<0.001||max<step||max>1){status("chart-settings-status","Invalid PSAR acceleration. Previous settings retained.");return false;}
 if(el("chart-psar")?.checked&&typeof globalThis.NepseIndicators?.psar!=="function"){status("chart-settings-status","Parabolic SAR is unavailable in the loaded indicator library; previous settings retained.");return false;}
 const widthInput=el("chart-line-width"),opacityInput=el("chart-line-opacity"),heightInput=el("chart-panel-height"),styleInput=el("chart-line-style");
 const width=widthInput&&widthInput.value!==""?Number(widthInput.value):lineWidth,opacity=opacityInput&&opacityInput.value!==""?Number(opacityInput.value):lineOpacity,height=heightInput&&heightInput.value!==""?Number(heightInput.value):panelHeight,style=styleInput?.value||lineStyle;
 if(!Number.isFinite(width)||width<.5||width>5||!Number.isFinite(opacity)||opacity<.1||opacity>1||!Number.isInteger(height)||height<100||height>250||!["solid","dashed","dotted"].includes(style)){status("chart-settings-status","Invalid display style. Previous settings retained.");return false;}
 const changedPeriods={},changedColors={};
 for(const key of Object.keys(periodDefaults)){
  if(fullSnapshot||next[key]!==savedSettings.periods[key]||Object.prototype.hasOwnProperty.call(unsavedSettingsPatch.periods||{},key)||settingsDraftVersions.has("chart-period-"+key))changedPeriods[key]=next[key];
 }
 for(const key of Object.keys(colorDefaults)){
  if(fullSnapshot||nextColors[key].toLowerCase()!==savedSettings.colors[key].toLowerCase()||Object.prototype.hasOwnProperty.call(unsavedSettingsPatch.colors||{},key)||settingsDraftVersions.has("chart-color-"+key))changedColors[key]=nextColors[key];
 }
 const patch={periods:changedPeriods,colors:changedColors};
 if(fullSnapshot)patch.visibility=Object.fromEntries(visibilityIds.map(id=>[id,!!el(id)?.checked]));
 const scalar={bandMultiplier:m,rsiSmoothing:smoothing,psarStep:step,psarMax:max,lineWidth:width,lineStyle:style,lineOpacity:opacity,panelHeight:height};
 const scalarControlIds={bandMultiplier:"chart-band-multiplier",rsiSmoothing:"chart-rsi-smoothing-type",psarStep:"chart-psar-step",psarMax:"chart-psar-max",lineWidth:"chart-line-width",lineStyle:"chart-line-style",lineOpacity:"chart-line-opacity",panelHeight:"chart-panel-height"};
 for(const [key,value] of Object.entries(scalar))if(fullSnapshot||value!==savedSettings[key]||Object.prototype.hasOwnProperty.call(unsavedSettingsPatch,key)||settingsDraftVersions.has(scalarControlIds[key]))patch[key]=value;
 periods=next;colors=nextColors;bandMultiplier=m;rsiSmoothing=smoothing;psarStep=step;psarMax=max;lineWidth=width;lineStyle=style;lineOpacity=opacity;panelHeight=height;
 const saved=await persistSettingsPatch(patch);
 if(saved){clearCapturedSettingsDrafts(appliedDrafts);syncSettings(savedSettings,true);}
 status("chart-settings-status",saved?"Chart-only settings saved and merged with the latest browser state. Scanner strategy unchanged.":"Chart-only settings applied in memory; browser storage unavailable. Scanner strategy unchanged.");draw();return true;
}
async function resetIndicatorSettings(){
 const resetDraftIds=[...Object.keys(periodDefaults).map(key=>"chart-period-"+key),...Object.keys(colorDefaults).map(key=>"chart-color-"+key),"chart-band-multiplier","chart-rsi-smoothing-type","chart-psar-step","chart-psar-max","chart-line-width","chart-line-style","chart-line-opacity","chart-panel-height"];
 for(const id of resetDraftIds)markSettingsDraft(id);
 const appliedDrafts=captureSettingsDrafts();
 for(const [key,v] of Object.entries(periodDefaults)){const input=el("chart-period-"+key);if(input)input.value=v;}
 for(const [key,v] of Object.entries(colorDefaults)){const input=el("chart-color-"+key);if(input)input.value=v;}
 const defaults=defaultSettings();
 const controlValues={"band-multiplier":2,"rsi-smoothing-type":"SMMA","psar-step":.02,"psar-max":.2,"line-width":1.7,"line-style":"solid","line-opacity":1,"panel-height":125};
 for(const [id,value] of Object.entries(controlValues)){const input=el("chart-"+id);if(input)input.value=value;}
 for(const id of visibilityIds){const input=el(id);if(input)input.checked=visibilityDefaults[id];}
 periods={...defaults.periods};colors={...defaults.colors};bandMultiplier=2;rsiSmoothing="SMMA";psarStep=.02;psarMax=.2;lineWidth=1.7;lineStyle="solid";lineOpacity=1;panelHeight=125;
 const saved=await persistSettingsPatch(defaults);
 if(saved){clearCapturedSettingsDrafts(appliedDrafts);syncSettings(savedSettings,true);}
 status("chart-settings-status",saved?"Factory defaults restored and saved.":"Factory defaults restored in memory; browser storage unavailable.");draw();
}
// Saved layouts use stable IDs and an exclusive browser lock; unsafe concurrent writes are refused.
const layoutKey="nepse.chart.layouts.v1";
const layoutChecks=["price-markers","ema9","ema21","ema200","ema55","ema20","ema50","sma50","bands","rsi","macd","atr","rvol","obv","mfi","adx","supertrend","psar","swings","levels","profile"];
function validLayout(x){
 if(!x||x.version!==1||!["daily","weekly","monthly"].includes(x.frame)||!Number.isInteger(x.count)||x.count<20||x.count>200)return false;
 if(!x.periods||!Object.keys(periodDefaults).every(k=>Number.isInteger(x.periods[k])&&x.periods[k]>=1&&x.periods[k]<=1000)||x.periods["macd-fast"]>=x.periods["macd-slow"])return false;
 if(!x.colors||!Object.keys(colorDefaults).every(k=>typeof x.colors[k]==="string"&&/^#[0-9a-f]{6}$/i.test(x.colors[k])))return false;
 if(!x.checks||!layoutChecks.every(k=>typeof x.checks[k]==="boolean"))return false;
 const bounded=(v,a,b)=>Number.isFinite(v)&&v>=a&&v<=b;
 return ["SMMA","SMA","EMA","WMA","VWMA"].includes(x.smoothing)&&bounded(x.multiplier,.1,10)&&bounded(x.step,.001,1)&&bounded(x.max,x.step,1)&&bounded(x.width,.5,5)&&bounded(x.opacity,.1,1)&&Number.isInteger(x.height)&&bounded(x.height,100,250)&&["solid","dashed","dotted"].includes(x.style);
}
function newLayoutId(){return globalThis.crypto?.randomUUID?.()||("layout-"+Date.now().toString(36)+"-"+Math.random().toString(36).slice(2));}
function readLayouts(){
 const raw=localStorage.getItem(layoutKey);if(!raw)return [];
 if(raw.length>100000)throw Error("Layout storage exceeds limit");
 const parsed=JSON.parse(raw);if(!Array.isArray(parsed)||parsed.length>20)throw Error("Invalid saved layouts");
 const entries=parsed.map(e=>{
  if(!e||typeof e.name!=="string"||!e.name.trim()||e.name.length>40||!validLayout(e.layout))throw Error("Invalid saved layouts");
  const id=typeof e.id==="string"&&e.id.trim()&&e.id.length<=128?e.id:"legacy:"+e.name;
  return {...e,id};
 });
 if(new Set(entries.map(e=>e.name)).size!==entries.length||new Set(entries.map(e=>e.id)).size!==entries.length)throw Error("Duplicate saved layout identity");
 return entries;
}
function refreshLayouts(){
 const list=el("chart-layout-list");if(!list)return;
 const selected=list.value;list.replaceChildren();
 const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="Select a saved layout";list.append(placeholder);
 let entries=[];try{entries=readLayouts();for(const e of entries){const option=document.createElement("option");option.value=e.id;option.textContent=e.name;list.append(option);}}
 catch(e){status("chart-layout-status","Cannot read layouts: "+e.message);}
 list.value=entries.some(e=>e.id===selected)?selected:"";
}
function snapshotLayout(){return {version:1,frame:el("chart-frame").value,count:Number(el("chart-count").value),periods:{...periods},colors:{...colors},checks:Object.fromEntries(layoutChecks.map(k=>[k,!!el("chart-"+k)?.checked])),smoothing:rsiSmoothing,multiplier:bandMultiplier,step:psarStep,max:psarMax,width:lineWidth,opacity:lineOpacity,height:panelHeight,style:lineStyle};}
async function restoreLayout(x){
 if(!validLayout(x))throw Error("Invalid layout");
 if(!hasSmoothingMethod(globalThis.NepseIndicators,x.smoothing))throw Error("This layout requires an RSI smoothing method unavailable in the loaded indicator library.");
 if(x.checks.psar&&typeof globalThis.NepseIndicators?.psar!=="function")throw Error("This layout requires Parabolic SAR unavailable in the loaded indicator library.");
 for(const k of Object.keys(periodDefaults)){const input=el("chart-period-"+k);if(input)input.value=x.periods[k];}
 for(const k of Object.keys(colorDefaults)){const input=el("chart-color-"+k);if(input)input.value=x.colors[k];}
 const controls={"rsi-smoothing-type":x.smoothing,"band-multiplier":x.multiplier,"psar-step":x.step,"psar-max":x.max,"line-width":x.width,"line-opacity":x.opacity,"panel-height":x.height,"line-style":x.style};
 for(const [id,value] of Object.entries(controls)){const input=el("chart-"+id);if(input)input.value=value;}
 for(const k of layoutChecks){const input=el("chart-"+k);if(input)input.checked=x.checks[k];}
 const previousFrame=el("chart-frame").value;el("chart-frame").value=x.frame;el("chart-count").value=x.count;
 if(await applyIndicatorSettings({fullSnapshot:true})!==true)throw Error("Saved layout could not be applied; previous applied settings remain active.");
 if(previousFrame!==x.frame)el("chart-frame").dispatchEvent(new Event("change",{bubbles:true}));
}
async function withLayoutLock(task){
 const locks=globalThis.navigator?.locks;
 if(!locks||typeof locks.request!=="function")throw Error("Safe multi-tab layout editing requires browser Web Locks; use a supported current browser.");
 return locks.request(layoutKey,{mode:"exclusive"},task);
}
async function layoutAction(action){
 try{
  await withLayoutLock(async()=>{
   const entries=readLayouts(),list=el("chart-layout-list"),selected=list.value;
   if(action==="save"){
    const name=el("chart-layout-name").value.trim();if(!name||name.length>40)throw Error("Use a name of 1–40 characters");
    if(entries.some(e=>e.name===name))throw Error("Name already exists; choose a new name or delete the old layout");
    if(entries.length>=20)throw Error("Maximum 20 layouts");
    const layout=snapshotLayout();if(!validLayout(layout))throw Error("Invalid applied settings");
    let id=newLayoutId();while(entries.some(e=>e.id===id))id=newLayoutId();
    const next=[...entries,{id,name,layout}];localStorage.setItem(layoutKey,JSON.stringify(next));
    if(!readLayouts().some(e=>e.id===id))throw Error("Layout save could not be verified; retry.");
    refreshLayouts();list.value=id;status("chart-layout-status","Saved applied settings on this browser only.");
   }else{
    const entry=entries.find(e=>e.id===selected);
    if(!entry){refreshLayouts();throw Error("Saved layout changed in another tab or is no longer available. The list was refreshed; select it again.");}
    if(action==="load"){await restoreLayout(entry.layout);status("chart-layout-status","Loaded browser-local layout.");}
    else if(action==="delete"){
     const next=entries.filter(e=>e.id!==entry.id);localStorage.setItem(layoutKey,JSON.stringify(next));
     if(readLayouts().some(e=>e.id===entry.id))throw Error("Layout deletion could not be verified; retry.");
     refreshLayouts();status("chart-layout-status","Deleted layout.");
    }
   }
  });
 }catch(e){status("chart-layout-status",e.message);}
}

function zoneLifecycle(input){
 const map=new Map();
 for(const e of input){
  if(!e||typeof e.zone_id!=="string"||!e.zone_id||typeof e.date!=="string")continue;
  if(["fvg","order_block"].includes(e.type)){
   if(map.has(e.zone_id)||!Number.isFinite(e.lower)||!Number.isFinite(e.upper)||e.lower<=0||e.lower>e.upper||!["bullish","bearish"].includes(e.direction))continue;
   map.set(e.zone_id,{...e,state:"untested",lastDate:e.date,lastEvidence:e.evidence});
  }else{
   const z=map.get(e.zone_id);
   if(!z||z.state==="invalidated"||e.date<z.lastDate)continue;
   if(e.type==="zone_invalidated"||e.type==="zone_retest"){
    z.state=e.type==="zone_invalidated"?"invalidated":"tested";z.lastDate=e.date;z.lastEvidence=e.evidence;
   }
  }
 }
 return [...map.values()];
}
function filteredZones(){
 const kind=el("chart-zone-type")?.value||"all",state=el("chart-zone-state")?.value||"active";
 return zoneLifecycle(events).filter(z=>(kind==="all"||z.type===kind)&&(state==="all"||(state==="active"&&z.state!=="invalidated")||state===z.state));
}
function showZoneEvidence(zones,frame){
 const host=el("chart-zone-evidence"),summary=el("chart-zone-summary");
 if(!host||!summary)return;
 host.replaceChildren();
 if(!reviewed||frame!=="daily"){summary.textContent=frame!=="daily"?"Reviewed daily zones are not projected onto weekly or monthly charts.":"Reviewed evidence unavailable. Load structure.";return;}
 summary.textContent=zones.length+" matching zones · latest reviewed event state · showing up to 100";
 if(!zones.length)return;
 const table=document.createElement("table");table.className="v31-table";
 const head=document.createElement("thead"),hr=document.createElement("tr");
 for(const value of ["Type","Direction","Range","Formed","Status","Last event","Evidence references"]){const cell=document.createElement("th");cell.textContent=value;hr.append(cell);}head.append(hr);table.append(head);
 const body=document.createElement("tbody");
 for(const z of zones.slice(-100).reverse()){
  const row=document.createElement("tr");
  const evidence=[...(z.evidence||[]),...(z.lastEvidence||[])].filter(x=>x&&typeof x==="object").map(x=>[x.date,x.source_id,x.evidence_id].filter(v=>typeof v==="string").join(" / "));
  for(const value of [z.type,z.direction,z.lower.toFixed(2)+" – "+z.upper.toFixed(2),z.date,z.state,z.lastDate,[...new Set(evidence)].slice(0,8).join("; ")||"Unavailable"]){const cell=document.createElement("td");cell.textContent=value;row.append(cell);}body.append(row);
 }
 table.append(body);host.append(table);
}
function draw(){svg.onclick=svg.onpointermove=svg.onpointerleave=null;svg.replaceChildren();status("chart-readout","");const frame=el("chart-frame").value, history=aggregate(frame), data=history.slice(-Number(el("chart-count").value));
const zones=reviewed&&frame==="daily"?filteredZones():[];showZoneEvidence(zones,frame);
const I=globalThis.NepseIndicators,featureWarnings=[],overlays=[];
const close=history.map(r=>r.close);
const panels=[];
const markerEnabled=!!el("chart-price-markers")?.checked,markers=markerEnabled&&typeof I?.priceMarkers==="function"?I.priceMarkers(rows,data):null;
if(markerEnabled&&I&&typeof I.priceMarkers!=="function")featureWarnings.push("Price markers unavailable in this cached indicator library; reload to synchronize chart assets.");
const markerHost=el("chart-price-marker-summary");
if(markerHost)markerHost.textContent=markers?"Latest observed daily session "+markers.session.date+": H "+markers.session.high.toFixed(2)+" / L "+markers.session.low.toFixed(2)+" / Close "+markers.session.close.toFixed(2)+" · Previous observed close "+(markers.previous?markers.previous.close.toFixed(2)+" ("+markers.previous.date+")":"Unavailable")+" · Visible "+frame+" range H "+markers.visible.high.toFixed(2)+" / L "+markers.visible.low.toFixed(2)+" · Last plotted close "+markers.visible.lastClose.toFixed(2)+" ("+markers.visible.lastDate+") · Not a live quote":(!markerEnabled?"Price markers disabled.":I&&typeof I.priceMarkers!=="function"?"Price markers unavailable in this cached indicator library; reload to synchronize chart assets.":"Load observed history to inspect price markers.");
const panelHost=el("chart-indicator-panels");
if(panelHost)panelHost.replaceChildren();
const indicatorStatus=el("chart-indicator-status");
const structureHost=el("chart-level-summary");
const levels=I&&typeof I.structureLevels==="function"&&history.length&&el("chart-levels")?.checked?I.structureLevels(history):null;
if(I&&el("chart-levels")?.checked&&typeof I.structureLevels!=="function")featureWarnings.push("Support/resistance levels unavailable in this cached indicator library.");
if(structureHost)structureHost.textContent=levels?["support","resistance"].map(k=>k+": "+(levels[k]?levels[k].price.toFixed(2)+" (confirmed "+levels[k].confirmedDate+")":"Unavailable")).join(" · ")+" · Inferred chart levels":"Enable confirmed levels to inspect structure.";
const visiblePlan=frame==="daily"&&scenarioPlan?.symbol===symbol&&scenarioPlan?.date===rows.at(-1)?.date?scenarioPlan.geometry:null;

if(indicatorStatus)indicatorStatus.textContent=data.length?(I?"Observed bars only; not certified.":"Indicator library unavailable."):"Load history to calculate indicators.";
if(I&&data.length){for(const [id,fn,n,color] of [["chart-ema9","ema",9,"#eab308"],["chart-ema21","ema",21,"#fb923c"],["chart-ema200","ema",200,"#f472b6"],["chart-ema55","ema",55,"#60a5fa"],["chart-ema20","ema",20,"#45d6a0"],["chart-ema50","ema",50,"#f0d78e"],["chart-sma50","sma",50,"#c084fc"]]){if(el(id)?.checked){const key=id.slice(6),p=periods[key];if(typeof I[fn]!=="function"){featureWarnings.push(fn.toUpperCase()+" unavailable in this cached indicator library.");continue;}overlays.push({label:fn.toUpperCase()+" "+p,values:I[fn](close,p).slice(-data.length),color:colors[key]});}}}
if(I&&data.length){
 if(el("chart-bands")?.checked){if(typeof I.bands==="function"){const b=I.bands(close,periods.bands,bandMultiplier);for(const k of ["upper","middle","lower"])overlays.push({label:"BB "+periods.bands+" / "+bandMultiplier+" "+k,values:b[k].slice(-data.length),color:colors.bands});}else featureWarnings.push("Bollinger Bands unavailable in this cached indicator library.");}
 if(el("chart-supertrend")?.checked){if(typeof I.supertrend==="function"){const st=I.supertrend(history);overlays.push({label:"Supertrend 10 / 3",values:st.line.slice(-data.length),color:"#2dd4bf"});}else featureWarnings.push("Supertrend unavailable in this cached indicator library.");}
 if(el("chart-rsi")?.checked){
   if(typeof I.rsi==="function"){
    const rsi=I.rsi(close,periods.rsi),n=periods["rsi-smoothing"],method=smoothingMethod(rsiSmoothing),smooth=method&&I[method],series=[{label:"RSI",values:rsi,color:"#a78bfa"}];
    if(typeof smooth==="function"){const smoothed=rsiSmoothing==="VWMA"?smooth(rsi,history.map(r=>r.volume),n):smooth(rsi,n);series.push({label:rsiSmoothing,values:smoothed,color:"#eab308"});}
    else featureWarnings.push("RSI "+rsiSmoothing+" smoothing unavailable in this cached indicator library; reload to synchronize chart assets.");
    panels.push({label:"RSI "+periods.rsi+" / "+rsiSmoothing+" "+n,series,bounds:[0,100],guides:[30,70]});
   }else featureWarnings.push("RSI unavailable in this cached indicator library.");
  }
  if(el("chart-psar")?.checked){if(typeof I.psar==="function"){const p=I.psar(history,psarStep,psarMax);overlays.push({label:"Parabolic SAR "+psarStep+" / "+psarMax,values:p.line.slice(-data.length),color:"#fbbf24",dots:true});}else featureWarnings.push("Parabolic SAR unavailable in this cached indicator library; reload to synchronize chart assets.");}
  if(el("chart-macd")?.checked){if(typeof I.macd==="function"){const m=I.macd(close,periods["macd-fast"],periods["macd-slow"],periods["macd-signal"]);panels.push({label:"MACD "+["macd-fast","macd-slow","macd-signal"].map(k=>periods[k]).join(" / "),series:[{label:"MACD",values:m.line,color:"#60a5fa"},{label:"Signal",values:m.signal,color:"#eab308"},{label:"Histogram",values:m.histogram,color:"#94a3b8",histogram:true}],guides:[0]});}else featureWarnings.push("MACD unavailable in this cached indicator library.");}
 if(el("chart-atr")?.checked){if(typeof I.atr==="function")panels.push({label:"ATR "+periods.atr,series:[{label:"ATR",values:I.atr(history,periods.atr),color:"#f0d78e"}]});else featureWarnings.push("ATR unavailable in this cached indicator library.");}
 if(el("chart-rvol")?.checked){if(typeof I.rvol==="function")panels.push({label:"Relative volume "+periods.rvol,series:[{label:"RVOL",values:I.rvol(history,periods.rvol),color:"#45d6a0"}],guides:[1]});else featureWarnings.push("Relative volume unavailable in this cached indicator library.");}
 if(el("chart-obv")?.checked){if(typeof I.obv==="function")panels.push({label:"On-balance volume",series:[{label:"OBV",values:I.obv(history),color:"#60a5fa"}]});else featureWarnings.push("OBV unavailable in this cached indicator library.");}
 if(el("chart-mfi")?.checked){if(typeof I.mfi==="function")panels.push({label:"Money flow index 14",series:[{label:"MFI",values:I.mfi(history,14),color:"#a78bfa"}],bounds:[0,100],guides:[20,80]});else featureWarnings.push("MFI unavailable in this cached indicator library.");}
 if(el("chart-adx")?.checked){if(typeof I.adx==="function"){const d=I.adx(history);panels.push({label:"ADX 14 / directional movement",series:[{label:"ADX",values:d.adx,color:"#f0d78e"},{label:"+DI",values:d.diPlus,color:"#45d6a0"},{label:"-DI",values:d.diMinus,color:"#ef6874"}],bounds:[0,100],guides:[25]});}else featureWarnings.push("ADX unavailable in this cached indicator library.");}
 if(panelHost)for(const p of panels)renderIndicatorPanel(panelHost,p,data.length);
}
if(indicatorStatus){const summary=overlays.map(o=>o.label+": "+(Number.isFinite(o.values.at(-1))?o.values.at(-1).toFixed(2):"Insufficient history"));indicatorStatus.textContent=[...summary,...featureWarnings,"Research only"].join(" · ");}document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{rows:data.map(r=>({...r})),frame}}));if(!data.length)return;const W=920, top=20, bottom=310, markerPrices=markers&&frame==="daily"&&el("chart-price-markers")?.checked&&markers.previous?[markers.previous.close]:[],lo=Math.min(...data.map(r=>r.low),...overlays.flatMap(o=>o.values.filter(Number.isFinite)),...(visiblePlan?[visiblePlan.stop]:[]),...markerPrices),hi=Math.max(...data.map(r=>r.high),...overlays.flatMap(o=>o.values.filter(Number.isFinite)),...(visiblePlan?[visiblePlan.target]:[]),...markerPrices),span=hi-lo||Math.max(1,hi*.01),y=p=>bottom-(p-lo)/span*(bottom-top),step=W/data.length,vmax=Math.max(1,...data.map(r=>r.volume));for(let i=0;i<=5;i++){const p=lo+span*i/5;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#293749"});node("text",{x:935,y:y(p)+4,fill:"#98a8bc","font-size":12},p.toFixed(2));}
data.forEach((r,i)=>{const x=10+step*(i+.5),c=r.close>=r.open?"#45d6a0":"#ef6874";node("line",{x1:x,x2:x,y1:y(r.high),y2:y(r.low),stroke:c});node("rect",{x:x-step*.32,y:Math.min(y(r.open),y(r.close)),width:Math.max(1,step*.64),height:Math.max(1,Math.abs(y(r.close)-y(r.open))),fill:c});node("rect",{x:x-step*.32,y:410-r.volume/vmax*75,width:Math.max(1,step*.64),height:r.volume/vmax*75,fill:c,opacity:.65});if(i%Math.max(1,Math.floor(data.length/5))===0)node("text",{x,y:430,fill:"#98a8bc","font-size":11},r.date);});
for(const o of overlays){let d="",started=false;o.values.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}if(o.dots){node("circle",{cx:10+step*(i+.5),cy:y(v),r:lineWidth+.8,fill:o.color,opacity:lineOpacity,"pointer-events":"none","data-indicator":o.label});return;}d+=(started?" L":" M")+(10+step*(i+.5))+" "+y(v);started=true;});if(d)node("path",{d,fill:"none",stroke:o.color,"stroke-width":lineWidth,"stroke-dasharray":lineStyle==="dashed"?"6 4":lineStyle==="dotted"?"1 4":"none",opacity:lineOpacity,"pointer-events":"none","data-indicator":o.label});}
if(I&&el("chart-swings")?.checked){if(typeof I.swings!=="function")featureWarnings.push("Swing pivots unavailable in this cached indicator library.");else{const offset=history.length-data.length;for(const pivot of I.swings(history,3)){const i=pivot.index-offset;if(i<0||i>=data.length)continue;const x=10+step*(i+.5);node("circle",{cx:x,cy:y(pivot.price),r:3,fill:pivot.type==="high"?"#f0d78e":"#45d6a0","data-pivot":pivot.type,"data-confirmed-date":pivot.confirmedDate});node("text",{x,y:y(pivot.price)+(pivot.type==="high"?-6:14),fill:"#cbd5e1","font-size":10},pivot.type==="high"?"SH":"SL");}}}
if(reviewed&&frame==="daily"){
 const index=new Map(data.map((r,i)=>[r.date,i])),first=data[0].date,last=data.at(-1).date;
 for(const e of events){
  const i=index.get(e.date);if(i===undefined)continue;
  const x=10+step*(i+.5);
  if(["bos","choch"].includes(e.type)&&Number.isFinite(e.level)&&e.level>=lo&&e.level<=hi)node("text",{x,y:Math.max(12,y(e.level)-5),fill:"#f0d78e","font-size":10},e.type.toUpperCase());
  if(el("chart-liquidity")?.checked){
   if(["equal_highs","equal_lows"].includes(e.type)&&Number.isFinite(e.lower)&&Number.isFinite(e.upper)&&e.lower<=e.upper){
    const p=e.type==="equal_highs"?e.upper:e.lower;
    if(p>=lo&&p<=hi){node("line",{x1:x,x2:930,y1:y(p),y2:y(p),stroke:"#a78bfa","stroke-dasharray":"4 4","pointer-events":"none"});node("text",{x,y:y(p)-4,fill:"#a78bfa","font-size":10},e.type==="equal_highs"?"EQH":"EQL");}
   }
   if(e.type==="liquidity_sweep"&&Number.isFinite(e.level)&&e.level>=lo&&e.level<=hi)node("text",{x,y:y(e.level)+12,fill:"#f0d78e","font-size":10},e.side==="high"?"High sweep":"Low sweep");
  }
 }
 for(const z of zones){
  if(z.date>last||(z.state==="invalidated"&&z.lastDate<first))continue;
  const start=z.date<first?10:index.has(z.date)?10+step*(index.get(z.date)+.5):null;
  const end=z.state==="invalidated"&&z.lastDate<=last?(index.has(z.lastDate)?10+step*(index.get(z.lastDate)+.5):null):930;
  const lower=Math.max(lo,z.lower),upper=Math.min(hi,z.upper);
  if(start===null||end===null||end<=start||upper<lower)continue;
  const color=z.state==="invalidated"?"#64748b":z.direction==="bullish"?"#45d6a0":"#ef6874";
  const rect=node("rect",{x:start,y:y(upper),width:end-start,height:Math.max(1,y(lower)-y(upper)),fill:color,opacity:z.state==="tested"?.22:.12,stroke:color,"stroke-dasharray":z.state==="untested"?"4 3":"none","pointer-events":"none","data-zone-state":z.state});
  const tip=document.createElementNS(ns,"title");tip.textContent=z.type+" · "+z.state+" · "+z.date+" · inferred chart zone";rect.append?.(tip);
 }
}
const xAt=i=>10+step*(i+.5);
const line=(x1,y1,x2,y2,color="#b2a5ff")=>node("line",{x1,y1,x2,y2,stroke:color,"stroke-width":1.2,"pointer-events":"none"});
const label=(x,p,t,color="#b2a5ff")=>{if(p>=lo&&p<=hi)node("text",{x,y:y(p)-3,fill:color,"font-size":11},t);};
if(levels){for(const [k,p,color] of [["Support",levels.support,"#45d6a0"],["Resistance",levels.resistance,"#f0d78e"]]){if(p&&p.price>=lo&&p.price<=hi){line(10,y(p.price),930,y(p.price),color);label(15,p.price,k+" "+p.price.toFixed(2),color);}}}
if(visiblePlan){for(const [name,price,color] of [["Hyp. entry",visiblePlan.entry,"#60a5fa"],["Hyp. stop",visiblePlan.stop,"#ef6874"],["Hyp. target",visiblePlan.target,"#45d6a0"]]){line(10,y(price),930,y(price),color);label(15,price,name+" "+price.toFixed(2),color);}}
const ipda=Number(el("chart-ipda").value);
if(ipda&&reviewed&&frame==="daily"&&rows.length>=ipda){const w=rows.slice(-ipda),h=Math.max(...w.map(r=>r.high)),l=Math.min(...w.map(r=>r.low)),m=(h+l)/2;for(const [p,t] of [[h,"Range high"],[m,"Equilibrium"],[l,"Range low"]]){if(p>=lo&&p<=hi){line(10,y(p),930,y(p),"#f0d78e");label(15,p,t+" "+ipda,"#f0d78e");}}for(const [a,b,color] of [[m,h,"#ef6874"],[l,m,"#45d6a0"]]){const aa=Math.max(lo,a),bb=Math.min(hi,b);if(bb>aa)node("rect",{x:10,y:y(bb),width:920,height:y(aa)-y(bb),fill:color,opacity:.07,"pointer-events":"none"});}}
if(el("chart-profile").checked){const priceLo=Math.min(...data.map(r=>r.low)),priceHi=Math.max(...data.map(r=>r.high)),priceSpan=priceHi-priceLo||Math.max(1,priceHi*.01);const bins=Array(24).fill(0);for(const r of data){const a=Math.max(0,Math.min(23,Math.floor((r.low-priceLo)/priceSpan*24))),b=Math.max(a,Math.min(23,Math.floor((r.high-priceLo)/priceSpan*24)));for(let j=a;j<=b;j++)bins[j]+=r.volume/(b-a+1);}const max=Math.max(...bins),total=bins.reduce((a,b)=>a+b,0);if(max>0){const poc=bins.indexOf(max);let a=poc,b=poc,v=max;while(v<total*.7&&(a>0||b<23)){if(a>0&&(b===23||bins[a-1]>=bins[b+1]))v+=bins[--a];else v+=bins[++b];}bins.forEach((v,i)=>node("rect",{x:930-140*v/max,y:y(priceLo+priceSpan*(i+1)/24),width:140*v/max,height:Math.abs(y(priceLo+priceSpan/24)-y(priceLo)),fill:i>=a&&i<=b?"#648bd9":"#64748b",opacity:.36,"pointer-events":"none"}));for(const [p,t] of [[priceLo+priceSpan*(poc+.5)/24,"POC"],[priceLo+priceSpan*a/24,"VAL"],[priceLo+priceSpan*(b+1)/24,"VAH"]]){line(790,y(p),930,y(p),"#9dbbff");label(730,p,t,"#9dbbff");}}}
for(const d of drawings.filter(d=>d.frame===frame)){const a=data.findIndex(r=>r.date===d.a.date),b=data.findIndex(r=>r.date===d.b.date);if(a<0||b<0)continue;const x1=xAt(a),x2=xAt(b),y1=y(d.a.price),y2=y(d.b.price);if(d.tool==="horizontal")line(10,y1,930,y1);if(d.tool==="trend")line(x1,y1,x2,y2);if(d.tool==="rectangle")node("rect",{x:Math.min(x1,x2),y:Math.min(y1,y2),width:Math.abs(x2-x1),height:Math.abs(y2-y1),fill:"#b2a5ff",opacity:.18,stroke:"#b2a5ff"});if(d.tool==="channel"){line(x1,y1,x2,y2);line(x1,y1+Math.abs(y2-y1)*.25,x2,y2+Math.abs(y2-y1)*.25);}if(d.tool==="fib"){for(const f of [0,.236,.382,.5,.618,.786,1]){const p=d.b.price+(d.a.price-d.b.price)*f;line(Math.min(x1,x2),y(p),930,y(p));label(Math.min(x1,x2),p,(f*100).toFixed(1)+"% "+p.toFixed(2));}}}
svg.onclick=ev=>{const tool=el("chart-tool").value;if(tool==="none")return;const point=svg.createSVGPoint();point.x=ev.clientX;point.y=ev.clientY;const p=point.matrixTransform(svg.getScreenCTM().inverse());if(p.x<10||p.x>930||p.y<20||p.y>310)return;const i=Math.min(data.length-1,Math.floor((p.x-10)/step)),a={date:data[i].date,price:lo+(bottom-p.y)/(bottom-top)*span};if(tool==="horizontal"){drawings.push({tool,frame,a,b:a});draw();return;}if(!anchor){anchor=a;status("drawing-status","Select second point.");}else{drawings.push({tool,frame,a:anchor,b:a});anchor=null;status("drawing-status","Drawing added.");draw();}};
if(markers&&el("chart-price-markers")?.checked){
 const v=markers.visible;
 for(const [kind,i,p,color] of [["Visible high",v.highIndex,v.high,"#f0d78e"],["Visible low",v.lowIndex,v.low,"#45d6a0"]]){
  const x=10+step*(i+.5),yy=y(p),right=x>800;
  node("circle",{cx:x,cy:yy,r:3.5,fill:color,"data-price-marker":kind,"pointer-events":"none"});
  node("text",{x:x+(right?-6:6),y:Math.max(12,Math.min(326,yy+(kind==="Visible high"?-7:14))),"text-anchor":right?"end":"start",fill:color,"font-size":11,"pointer-events":"none"},kind+" "+p.toFixed(2));
 }
 if(frame==="daily"&&markers.previous){const p=markers.previous.close;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#94a3b8","stroke-dasharray":"5 4","data-price-marker":"previous-observed-close","pointer-events":"none"});node("text",{x:15,y:Math.max(12,y(p)-5),fill:"#94a3b8","font-size":11,"pointer-events":"none"},"Prev observed close "+p.toFixed(2));}
 const p=v.lastClose;node("line",{x1:10+step*(data.length-.5),x2:930,y1:y(p),y2:y(p),stroke:"#60a5fa","data-price-marker":"last-plotted-close","pointer-events":"none"});node("text",{x:925,y:Math.max(12,y(p)-5),"text-anchor":"end",fill:"#60a5fa","font-size":11,"pointer-events":"none"},"Last close "+p.toFixed(2));
}
const cross=node("line",{x1:0,x2:0,y1:10,y2:410,stroke:"#98a8bc","stroke-dasharray":"4 4",visibility:"hidden"});svg.onpointermove=ev=>{const rect=svg.getBoundingClientRect(),px=(ev.clientX-rect.left)*1000/rect.width,i=Math.max(0,Math.min(data.length-1,Math.floor((px-10)/step))),r=data[i],x=10+step*(i+.5);cross.setAttribute("x1",x);cross.setAttribute("x2",x);cross.setAttribute("visibility","visible");status("chart-readout",r.date+"  O "+r.open+"  H "+r.high+"  L "+r.low+"  C "+r.close+"  V "+r.volume);};svg.onpointerleave=()=>cross.setAttribute("visibility","hidden");}
function resetScenario(){scenarioPlan=null;for(const id of ["chart-plan-entry","chart-plan-stop","chart-plan-target"])if(el(id))el(id).value="";if(el("chart-plan-status"))status("chart-plan-status","No hypothetical plan. Enter levels after loading daily history.");}
function clearHistory(){resetScenario();++generation;++structureGeneration;rows=[];events=[];symbol="";reviewed=false;drawings=[];anchor=null;draw();status("chart-status","Historical observations not loaded.");status("structure-status","Structural evidence not loaded.");}
document.addEventListener("nepse:symbol-open",event=>{if(event.detail?.symbol!==symbol)clearHistory();});
async function load(){clearHistory();const id=generation;const s=el("chart-symbol").value.trim().toUpperCase();if(!/^[A-Z0-9]{1,20}$/.test(s)){status("chart-status","Enter a valid equity symbol.");return;}status("chart-status","Loading historical observations…");try{const response=await fetch("/v1/data/"+encodeURIComponent(s),{cache:"no-store",signal:AbortSignal.timeout(10000)});if(!response.ok)throw Error("History unavailable");const d=await response.json();if(id!==generation)return;if(!Array.isArray(d.rows))throw Error("Invalid history");const seen=new Set();const normalized=d.rows.map(r=>{const a={date:String(r.date)};for(const k of ["open","high","low","close","volume"])a[k]=r[k];if(!/^\d{4}-\d{2}-\d{2}$/.test(a.date)||seen.has(a.date)||!["open","high","low","close","volume"].every(k=>Number.isFinite(a[k]))||a.low<=0||a.volume<0||a.high<Math.max(a.open,a.close,a.low)||a.low>Math.min(a.open,a.close))throw Error("Invalid or duplicate OHLCV");seen.add(a.date);return a;}).sort((a,b)=>a.date.localeCompare(b.date));if(!normalized.length)throw Error("No historical data");rows=normalized.filter(r=>r.date>="2015-01-01");if(!rows.length)throw Error("No primary history (2015 onward); older archive is not charted.");symbol=s;status("chart-status",s+" · "+rows.length+" raw observed candles · primary history 2015 onward · "+(normalized.length-rows.length)+" older rows withheld · not independently certified");draw();}catch(e){if(id===generation)status("chart-status",e.message);}}
async function structure(){if(!symbol||!rows.length)return;const id=generation,request=++structureGeneration;events=[];reviewed=false;draw();status("structure-status","Checking reviewed evidence…");try{const res=await fetch("/v1/scan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbols:[symbol],as_of:rows.at(-1).date}),signal:AbortSignal.timeout(15000)});if(!res.ok)throw Error("Structure unavailable");const d=await res.json();if(id!==generation||request!==structureGeneration)return;const r=d.results?.[0];if(r?.symbol!==symbol||r?.eligibility?.eligible!==true||r?.market_structure?.status!=="screened"){status("structure-status","UNKNOWN — reviewed evidence unavailable; overlays withheld.");return;}reviewed=true;events=(Array.isArray(r.market_structure.events)?r.market_structure.events:[]).filter(e=>e&&typeof e.date==="string"&&e.date<=rows.at(-1).date&&Array.isArray(e.evidence)&&e.evidence.length>0).sort((a,b)=>a.date.localeCompare(b.date));status("structure-status",events.length+" reviewed structural events; daily overlays only.");draw();}catch(e){if(id===generation&&request===structureGeneration)status("structure-status","UNKNOWN — "+e.message);}}
restoreIndicatorSettings();
const draftSettingIds=[...Object.keys(periodDefaults).map(key=>"chart-period-"+key),...Object.keys(colorDefaults).map(key=>"chart-color-"+key),"chart-band-multiplier","chart-rsi-smoothing-type","chart-psar-step","chart-psar-max","chart-line-width","chart-line-style","chart-line-opacity","chart-panel-height"];
for(const id of draftSettingIds){const control=el(id);control?.addEventListener("input",()=>markSettingsDraft(id));control?.addEventListener("change",()=>markSettingsDraft(id));}
for(const action of ["save","load","delete"])el("chart-layout-"+action)?.addEventListener("click",()=>{void layoutAction(action);});
refreshLayouts();
el("chart-settings-apply").addEventListener("click",async()=>{await applyIndicatorSettings();});
el("chart-settings-reset").addEventListener("click",async()=>{await resetIndicatorSettings();});
for(const id of visibilityIds)el(id)?.addEventListener("change",async()=>{await visibilityChanged(id);});
for(const id of ["chart-zone-type","chart-zone-state","chart-liquidity"])el(id)?.addEventListener("change",draw);
el("chart-plan-run")?.addEventListener("click",()=>{
  scenarioPlan=null;
  const values=["chart-plan-entry","chart-plan-stop","chart-plan-target"].map(id=>Number(el(id)?.value));
  const geometry=globalThis.NepseIndicators?.scenario(...values);
  if(!symbol||!rows.length||el("chart-frame").value!=="daily"||!geometry){status("chart-plan-status","Load daily history and enter positive prices with stop < entry < target.");draw();return;}
  scenarioPlan={symbol,date:rows.at(-1).date,geometry};
  status("chart-plan-status",symbol+" · "+scenarioPlan.date+" · Hypothetical only · gross R:R "+geometry.rr.toFixed(2)+":1 · price risk "+geometry.riskPct.toFixed(2)+"% · "+(geometry.rr<2?"Below 2:1 research threshold.":"Gross threshold only; costs and eligibility not verified.")+" No entry, fill or stop event inferred.");
  draw();
});
el("chart-plan-clear")?.addEventListener("click",()=>{resetScenario();draw();});
for(const id of ["chart-plan-entry","chart-plan-stop","chart-plan-target"])el(id)?.addEventListener("input",()=>{scenarioPlan=null;status("chart-plan-status","Inputs changed — recalculate hypothetical geometry.");draw();});

el("chart-ipda").addEventListener("change",()=>{status("drawing-status",reviewed?"IPDA uses reviewed daily bars only.":"Load reviewed structure before IPDA overlays.");draw();});el("chart-tool").addEventListener("change",()=>{anchor=null;status("drawing-status","Select chart points.");});el("chart-clear").addEventListener("click",()=>{drawings=[];anchor=null;draw();});el("chart-frame").addEventListener("change",()=>{anchor=null;resetScenario();});el("chart-load").addEventListener("click",load);el("chart-frame").addEventListener("change",draw);el("chart-count").addEventListener("input",draw);el("chart-structure").addEventListener("click",structure);el("chart-full").addEventListener("click",async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await el("chart-panel").requestFullscreen();}catch{status("chart-status","Full screen unavailable in this browser.");}});
})();