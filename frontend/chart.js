"use strict";
(() => {
const el=id=>document.getElementById(id), svg=el("price-chart");
const ns="http://www.w3.org/2000/svg";
const I=globalThis.NepseIndicators;
let reviewed=false, drawings=[], anchor=null; let rows=[],events=[],symbol="",generation=0,structureGeneration=0,historyEnvelope=null;
function status(id,msg){el(id).textContent=msg;}
function node(tag,attrs,text){const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;svg.append(n);return n;}
function bucket(day,frame){if(frame==="monthly")return day.slice(0,7);const d=new Date(day+"T00:00:00Z");const shift=day<"2026-04-06"?d.getUTCDay():(d.getUTCDay()+6)%7;d.setUTCDate(d.getUTCDate()-shift);return d.toISOString().slice(0,10);}
function aggregate(frame){if(frame==="daily")return rows;const m=new Map();for(const r of rows){const k=bucket(r.date,frame),a=m.get(k);if(a){a.high=Math.max(a.high,r.high);a.low=Math.min(a.low,r.low);a.close=r.close;a.volume+=r.volume;a.date=r.date;}else m.set(k,{...r});}return [...m.values()].slice(0,-1);}
function smoothingMethod(smoothing){return {SMMA:"wilder",SMA:"sma",EMA:"ema",WMA:"wma",VWMA:"vwma"}[smoothing]||null;}
function hasSmoothingMethod(api,smoothing){const method=smoothingMethod(smoothing);return Boolean(method&&typeof api?.[method]==="function");}
const periodDefaults=Object.freeze({"ema9":9,"ema21":21,"ema200":200,"ema55":55,"ema20":20,"ema50":50,"sma50":50,"bands":20,"rsi":14,"rsi-smoothing":14,"atr":14,"rvol":20,"macd-fast":12,"macd-slow":26,"macd-signal":9,"supertrend":10}), colorDefaults=Object.freeze({"ema9":"#eab308","ema21":"#fb923c","ema200":"#f472b6","ema55":"#60a5fa","ema20":"#45d6a0","ema50":"#f0d78e","sma50":"#c084fc","bands":"#a78bfa","vwap":"#22d3ee"});
let periods={...periodDefaults},colors={...colorDefaults},bandMultiplier=2,supertrendMultiplier=3,rsiSmoothing="SMMA",psarStep=.02,psarMax=.2,lineWidth=1.7,lineStyle="solid",lineOpacity=1,panelHeight=125,panelOrder=["rsi","macd","atr","rvol","obv","mfi","adx"],panelHeights={rsi:125,macd:125,atr:125,rvol:125,obv:125,mfi:125,adx:125};
const settingsKey="nepse-chart-indicator-settings-v1";
// Shared across same-origin tabs so an in-flight remote acknowledgement cannot clear a newer local edit.
const syncStateKey="nepse.chart.account-sync.v1";
const syncGenerationKey="nepse.chart.account-sync-generation.v1";
const preferenceMutationLock="nepse.chart.preference-mutation.v1";
const ownerBindingKey="nepse.chart.account-owner.v1";
const accountRevisionKey="nepse.chart.account-revision.v1";
const accountSnapshotKey="nepse.chart.account-snapshot.v1";
function readAccountSnapshot(){
 const raw=localStorage.getItem(accountSnapshotKey);if(raw===null)return null;
 let value;try{value=JSON.parse(raw);}catch{throw Error("Invalid committed chart account snapshot.");}
 const ownerValid=value?.ownerKey===null||(typeof value?.ownerKey==="string"&&/^[a-f0-9]{64}$/.test(value.ownerKey));
 const revisionValid=value?.revision===null||(Number.isInteger(value?.revision)&&value.revision>=0);
 if(!value||value.version!==1||!normalizeSettings(value.settings)||!remoteLayoutsValid(value.layouts)
    ||!ownerValid||!revisionValid||(value.ownerKey===null)!==(value.revision===null)){
  throw Error("Invalid committed chart account snapshot.");
 }
 return value;
}
function writeAccountSnapshot(snapshot){
 if(!snapshot||snapshot.version!==1||!normalizeSettings(snapshot.settings)||!remoteLayoutsValid(snapshot.layouts)
    ||!(snapshot.ownerKey===null||(typeof snapshot.ownerKey==="string"&&/^[a-f0-9]{64}$/.test(snapshot.ownerKey)))
    ||!(snapshot.revision===null||(Number.isInteger(snapshot.revision)&&snapshot.revision>=0))
    ||((snapshot.ownerKey===null)!==(snapshot.revision===null))){
  throw Error("Invalid chart account snapshot.");
 }
 const serialized=JSON.stringify(snapshot);
 localStorage.setItem(accountSnapshotKey,serialized);
 if(localStorage.getItem(accountSnapshotKey)!==serialized)throw Error("Committed chart account snapshot could not be verified.");
 return snapshot;
}
function readLocalOwner(){
 const snapshot=readAccountSnapshot();
 return snapshot?snapshot.ownerKey:localStorage.getItem(ownerBindingKey);
}
function readLocalSettings(){
 const snapshot=readAccountSnapshot();
 if(snapshot)return normalizeSettings(snapshot.settings);
 const raw=localStorage.getItem(settingsKey);
 return raw===null?defaultSettings():normalizeSettings(JSON.parse(raw));
}
function readAccountRevision(){
 try{
  const snapshot=readAccountSnapshot();
  if(snapshot)return snapshot.ownerKey===null?null:{ownerKey:snapshot.ownerKey,revision:snapshot.revision};
  const raw=localStorage.getItem(accountRevisionKey);if(raw===null)return null;
  const value=JSON.parse(raw);
  if(!value||typeof value.ownerKey!=="string"||!/^[a-f0-9]{64}$/.test(value.ownerKey)||!Number.isInteger(value.revision)||value.revision<0)return {invalid:true};
  return value;
 }catch{return {invalid:true};}
}
function writeAccountRevision(ownerKey,revision){
 if(typeof ownerKey!=="string"||!/^[a-f0-9]{64}$/.test(ownerKey)||!Number.isInteger(revision)||revision<0)throw Error("Invalid account revision checkpoint.");
 const snapshot=readAccountSnapshot();
 if(snapshot){writeAccountSnapshot({...snapshot,ownerKey,revision});return;}
 localStorage.setItem(accountRevisionKey,JSON.stringify({ownerKey,revision}));
}
const visibilityIds=["chart-price-markers","chart-vwap","chart-ema9","chart-ema21","chart-ema200","chart-ema55","chart-ema20","chart-ema50","chart-sma50","chart-bands","chart-rsi","chart-macd","chart-atr","chart-rvol","chart-obv","chart-mfi","chart-adx","chart-supertrend","chart-psar","chart-swings","chart-levels","chart-profile"];
const visibilityDefaults=Object.freeze(Object.fromEntries(visibilityIds.map(id=>[id,!!el(id)?.checked])));
const panelKeys=["rsi","macd","atr","rvol","obv","mfi","adx"],defaultPanelOrder=()=>[...panelKeys],defaultPanelHeights=()=>Object.fromEntries(panelKeys.map(k=>[k,125]));
function validPanelOrder(v){return Array.isArray(v)&&v.length===panelKeys.length&&v.every(k=>typeof k==="string")&&new Set(v).size===panelKeys.length&&v.every(k=>panelKeys.includes(k));}
function validPanelHeights(v){return !!v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).length===panelKeys.length&&panelKeys.every(k=>Number.isInteger(v[k])&&v[k]>=100&&v[k]<=250);}
function parsePanelOrder(v){const order=String(v||"").split(",").map(k=>k.trim().toLowerCase());return validPanelOrder(order)?order:null;}
const defaultSettings=()=>({version:1,periods:{...periodDefaults},colors:{...colorDefaults},bandMultiplier:2,supertrendMultiplier:3,visibility:{...visibilityDefaults},rsiSmoothing:"SMMA",psarStep:.02,psarMax:.2,lineWidth:1.7,lineStyle:"solid",lineOpacity:1,panelHeight:125,panelOrder:defaultPanelOrder(),panelHeights:defaultPanelHeights()});
const cloneSettings=r=>({version:1,periods:{...r.periods},colors:{...r.colors},bandMultiplier:r.bandMultiplier,supertrendMultiplier:r.supertrendMultiplier,visibility:{...r.visibility},rsiSmoothing:r.rsiSmoothing,psarStep:r.psarStep,psarMax:r.psarMax,lineWidth:r.lineWidth,lineStyle:r.lineStyle,lineOpacity:r.lineOpacity,panelHeight:r.panelHeight,panelOrder:[...r.panelOrder],panelHeights:{...r.panelHeights}});
function normalizeSettings(record){
 if(!record||typeof record!=="object"||Array.isArray(record)||record.version!==1||!record.periods||!record.colors||!record.visibility)return null;
 const defaults=defaultSettings();
 const normalized={...defaults,periods:{...defaults.periods,...record.periods},colors:{...defaults.colors,...record.colors},visibility:{...defaults.visibility,...record.visibility}};
 for(const key of ["bandMultiplier","supertrendMultiplier","rsiSmoothing","psarStep","psarMax","lineWidth","lineStyle","lineOpacity","panelHeight"])if(record[key]!==undefined)normalized[key]=record[key];
 if(record.panelOrder!==undefined)normalized.panelOrder=record.panelOrder;
 if(record.panelHeights!==undefined)normalized.panelHeights={...defaults.panelHeights,...record.panelHeights};
 return validSettings(normalized)?normalized:null;
}
function validSettings(record){
 if(!record||record.version!==1||!record.periods||!record.colors||!record.visibility)return false;
 return Object.keys(periodDefaults).every(k=>Number.isInteger(record.periods[k])&&record.periods[k]>=1&&record.periods[k]<=1000)
 &&record.periods["macd-fast"]<record.periods["macd-slow"]
 &&Object.keys(colorDefaults).every(k=>typeof record.colors[k]==="string"&&/^#[0-9a-f]{6}$/i.test(record.colors[k]))
 &&Number.isFinite(record.bandMultiplier)&&record.bandMultiplier>=.1&&record.bandMultiplier<=10
 &&Number.isFinite(record.supertrendMultiplier)&&record.supertrendMultiplier>=.1&&record.supertrendMultiplier<=10
 &&visibilityIds.every(id=>typeof record.visibility[id]==="boolean")
 &&["SMMA","SMA","EMA","WMA","VWMA"].includes(record.rsiSmoothing)
 &&Number.isFinite(record.psarStep)&&record.psarStep>=0.001&&Number.isFinite(record.psarMax)&&record.psarMax>=record.psarStep&&record.psarMax<=1
 &&Number.isFinite(record.lineWidth)&&record.lineWidth>=.5&&record.lineWidth<=5
 &&["solid","dashed","dotted"].includes(record.lineStyle)
 &&Number.isFinite(record.lineOpacity)&&record.lineOpacity>=.1&&record.lineOpacity<=1
 &&Number.isInteger(record.panelHeight)&&record.panelHeight>=100&&record.panelHeight<=250
 &&validPanelOrder(record.panelOrder)&&validPanelHeights(record.panelHeights);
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
  const controlValues={"band-multiplier":record.bandMultiplier,"supertrend-multiplier":record.supertrendMultiplier,"rsi-smoothing-type":record.rsiSmoothing,"psar-step":record.psarStep,"psar-max":record.psarMax,"line-width":record.lineWidth,"line-style":record.lineStyle,"line-opacity":record.lineOpacity,"panel-height":record.panelHeight,"panel-order":record.panelOrder.join(",")};
  for(const key of panelKeys)controlValues["panel-height-"+key]=record.panelHeights[key];
  for(const [id,value] of Object.entries(controlValues)){const controlId="chart-"+id,input=el(controlId);if(input&&!settingsDraftVersions.has(controlId))input.value=value;}
  for(const id of visibilityIds){const input=el(id);if(input)input.checked=record.visibility[id];}
 }
 periods={...record.periods};colors={...record.colors};bandMultiplier=record.bandMultiplier;supertrendMultiplier=record.supertrendMultiplier;rsiSmoothing=record.rsiSmoothing;psarStep=record.psarStep;psarMax=record.psarMax;lineWidth=record.lineWidth;lineStyle=record.lineStyle;lineOpacity=record.lineOpacity;panelHeight=record.panelHeight;panelOrder=[...record.panelOrder];panelHeights={...record.panelHeights};savedSettings=cloneSettings(record);
}
let unsavedSettingsPatch={};
function mergeSettingsPatch(a,b){
 return {...a,...b,periods:{...(a.periods||{}),...(b.periods||{})},colors:{...(a.colors||{}),...(b.colors||{})},visibility:{...(a.visibility||{}),...(b.visibility||{})},panelHeights:{...(a.panelHeights||{}),...(b.panelHeights||{})}};
}
function applySettingsPatch(record,patch){
 const merged={...record,periods:{...record.periods,...(patch.periods||{})},colors:{...record.colors,...(patch.colors||{})},visibility:{...record.visibility,...(patch.visibility||{})}};
 for(const key of ["bandMultiplier","supertrendMultiplier","rsiSmoothing","psarStep","psarMax","lineWidth","lineStyle","lineOpacity","panelHeight","panelOrder"])if(patch[key]!==undefined)merged[key]=patch[key];
 if(patch.panelHeights)merged.panelHeights={...record.panelHeights,...patch.panelHeights};
 return merged;
}
async function persistSettingsPatch(patch){
 if(remoteConflict||!accountSnapshotVisible())return false;
 unsavedSettingsPatch=mergeSettingsPatch(unsavedSettingsPatch,patch);
 try{
  const locks=globalThis.navigator?.locks;
  if(!locks||typeof locks.request!=="function")return false;
  const saved=await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
   const snapshot=readAccountSnapshot();
   const latest=snapshot?snapshot.settings:readLocalSettings();
   if(!latest)return false;
   const merged=applySettingsPatch(latest,unsavedSettingsPatch);
   if(!validSettings(merged))return false;
   // Commit pending intent first. If the snapshot write fails, only the
   // unchanged previous snapshot can be retried.
   markRemoteDirty();
   if(snapshot)writeAccountSnapshot({...snapshot,settings:merged});
   else localStorage.setItem(settingsKey,JSON.stringify(merged));
   const verified=readLocalSettings();if(!verified||!validSettings(verified))return false;
   syncSettings(verified,true);unsavedSettingsPatch={};return true;
  });
  if(saved===true){
   localChangesSinceLoad++;
   void queueRemoteSync();
  }
  return saved===true;
 }catch{return false;}
}
async function reconcileSettingsFromStorage(){
 if(!accountSnapshotVisible())return false;
 try{
  const record=readLocalSettings();
  if(!record)return;
  const current=applySettingsPatch(record,unsavedSettingsPatch);
  if(!validSettings(current))return;
  syncSettings(current,true);draw();
 }catch{}
}

function restoreIndicatorSettings(){
 try{
  if(!accountSnapshotVisible()){
   status("chart-settings-status","Account-bound chart preferences remain hidden until the account owner is verified.");
   return;
  }
  const record=readLocalSettings();
  if(!record){syncSettings(defaultSettings(),true);return;}
  if(!record){syncSettings(defaultSettings(),true);status("chart-settings-status","Saved indicator settings invalid or unsupported; factory defaults retained.");return;}
  syncSettings(record,true);status("chart-settings-status","Saved browser indicator settings restored. Scanner strategy unchanged.");
 }catch{syncSettings(defaultSettings(),true);status("chart-settings-status","Saved indicator settings unavailable; factory defaults retained.");}
}
async function visibilityChanged(id){
 const expected={};
 for(const [key,value] of Object.entries(savedSettings.periods))expected["chart-period-"+key]=String(value);
 for(const [key,value] of Object.entries(savedSettings.colors))expected["chart-color-"+key]=value;
 const scalarIds={bandMultiplier:"chart-band-multiplier",supertrendMultiplier:"chart-supertrend-multiplier",rsiSmoothing:"chart-rsi-smoothing-type",psarStep:"chart-psar-step",psarMax:"chart-psar-max",lineWidth:"chart-line-width",lineStyle:"chart-line-style",lineOpacity:"chart-line-opacity",panelHeight:"chart-panel-height",panelOrder:"chart-panel-order"};
 for(const key of panelKeys)scalarIds["panelHeight"+key]="chart-panel-height-"+key;
 for(const [key,controlId] of Object.entries(scalarIds))expected[controlId]=String(savedSettings[key]);
 const drafts=[],draftPatch={periods:{},colors:{},panelHeights:{}};
 for(const controlId of draftSettingIds){
  const control=el(controlId),version=settingsDraftVersions.get(controlId)||0;
  if(control&&(version>0||control.value!==expected[controlId]))drafts.push({controlId,value:control.value,version});
 }
 // Include valid unapplied form values in the same atomic preference mutation
 // as the visibility toggle, so a concurrent control refresh cannot discard them.
 for(const key of Object.keys(periodDefaults)){
  const id="chart-period-"+key,input=el(id),value=Number(input?.value);
  if(input&&(settingsDraftVersions.has(id)||input.value!==expected[id])&&Number.isInteger(value)&&value>=1&&value<=1000)draftPatch.periods[key]=value;
 }
 for(const key of Object.keys(colorDefaults)){
  const id="chart-color-"+key,input=el(id);
  if(input&&(settingsDraftVersions.has(id)||input.value!==expected[id])&&/^#[0-9a-f]{6}$/i.test(input.value))draftPatch.colors[key]=input.value;
 }
 for(const [key,controlId] of Object.entries(scalarIds)){
  const input=el(controlId);if(!input||(!settingsDraftVersions.has(controlId)&&input.value===expected[controlId]))continue;
  const value=key==="panelOrder"?parsePanelOrder(input.value):(["rsiSmoothing","lineStyle"].includes(key)?input.value:Number(input.value));
  if(key!=="panelHeight"&&key.startsWith("panelHeight"))draftPatch.panelHeights[key.slice("panelHeight".length).toLowerCase()]=value;else draftPatch[key]=value;
 }
 const saved=await persistSettingsPatch({...draftPatch,visibility:{[id]:!!el(id)?.checked}});
 for(const draft of drafts)if((settingsDraftVersions.get(draft.controlId)||0)===draft.version){
  const control=el(draft.controlId);if(control)control.value=draft.value;
 }
 status("chart-settings-status",saved?(remoteSyncMessage||"Chart visibility saved in this browser."):"Chart visibility applied in memory; browser storage unavailable.");draw();
}
if(typeof globalThis.addEventListener==="function")globalThis.addEventListener("storage",async event=>{
 if(event.key===accountSnapshotKey||event.key===null){
  if(!accountSnapshotVisible())syncSettings(defaultSettings(),true);
 }
 if(event.key===settingsKey||event.key===accountSnapshotKey||event.key===null)await reconcileSettingsFromStorage();
 if(event.key===layoutKey||event.key===accountSnapshotKey||event.key===null)refreshLayouts();
});
async function applyIndicatorSettings({fullSnapshot=false}={}){
 const appliedDrafts=captureSettingsDrafts();
 const next={...periods};
 for(const key of Object.keys(periodDefaults)){const input=el("chart-period-"+key),raw=input?.value,v=input&&raw!==""?Number(raw):periods[key];if(!Number.isInteger(v)||v<1||v>1000){status("chart-settings-status","Invalid period: "+key+". Previous settings retained.");return false;}next[key]=v;}
 const multiplierInput=el("chart-band-multiplier"),m=multiplierInput&&multiplierInput.value!==""?Number(multiplierInput.value):bandMultiplier;
 if(!Number.isFinite(m)||m<.1||m>10||next["macd-fast"]>=next["macd-slow"]){status("chart-settings-status","Invalid multiplier or MACD periods. Previous settings retained.");return false;}
 const supertrendInput=el("chart-supertrend-multiplier");
 const trendMultiplier=supertrendInput&&supertrendInput.value!==""?Number(supertrendInput.value):supertrendMultiplier;
 if(!Number.isFinite(trendMultiplier)||trendMultiplier<.1||trendMultiplier>10){status("chart-settings-status","Invalid Supertrend multiplier. Previous settings retained.");return false;}
 const nextColors={...colors};
 for(const key of Object.keys(colorDefaults)){const input=el("chart-color-"+key);if(!input)continue;const v=input.value;if(!/^#[0-9a-f]{6}$/i.test(v)){status("chart-settings-status","Invalid color. Previous settings retained.");return false;}nextColors[key]=v;}
 const smoothing=el("chart-rsi-smoothing-type")?.value||rsiSmoothing;
 if(!["SMMA","SMA","EMA","WMA","VWMA"].includes(smoothing)||!hasSmoothingMethod(globalThis.NepseIndicators,smoothing)){status("chart-settings-status","Selected RSI smoothing is unavailable in the loaded indicator library; previous settings retained.");return false;}
 const stepInput=el("chart-psar-step"),maxInput=el("chart-psar-max"),step=stepInput&&stepInput.value!==""?Number(stepInput.value):psarStep,max=maxInput&&maxInput.value!==""?Number(maxInput.value):psarMax;
 if(!Number.isFinite(step)||!Number.isFinite(max)||step<0.001||max<step||max>1){status("chart-settings-status","Invalid PSAR acceleration. Previous settings retained.");return false;}
 if(el("chart-psar")?.checked&&typeof globalThis.NepseIndicators?.psar!=="function"){status("chart-settings-status","Parabolic SAR is unavailable in the loaded indicator library; previous settings retained.");return false;}
 const widthInput=el("chart-line-width"),opacityInput=el("chart-line-opacity"),heightInput=el("chart-panel-height"),styleInput=el("chart-line-style"),orderInput=el("chart-panel-order");
 const width=widthInput&&widthInput.value!==""?Number(widthInput.value):lineWidth,opacity=opacityInput&&opacityInput.value!==""?Number(opacityInput.value):lineOpacity,height=heightInput&&heightInput.value!==""?Number(heightInput.value):panelHeight,style=styleInput?.value||lineStyle,order=orderInput?parsePanelOrder(orderInput.value):panelOrder,nextPanelHeights={...panelHeights};
 for(const key of panelKeys){const input=el("chart-panel-height-"+key),v=input&&input.value!==""?Number(input.value):panelHeights[key];if(!Number.isInteger(v)||v<100||v>250){status("chart-settings-status","Invalid "+key.toUpperCase()+" panel height; use 100–250 px.");return false;}nextPanelHeights[key]=v;}
 if(!order||!Number.isFinite(width)||width<.5||width>5||!Number.isFinite(opacity)||opacity<.1||opacity>1||!Number.isInteger(height)||height<100||height>250||!["solid","dashed","dotted"].includes(style)){status("chart-settings-status","Invalid display style. Previous settings retained.");return false;}
 const changedPeriods={},changedColors={};
 for(const key of Object.keys(periodDefaults)){
  if(fullSnapshot||next[key]!==savedSettings.periods[key]||Object.prototype.hasOwnProperty.call(unsavedSettingsPatch.periods||{},key)||settingsDraftVersions.has("chart-period-"+key))changedPeriods[key]=next[key];
 }
 for(const key of Object.keys(colorDefaults)){
  if(fullSnapshot||nextColors[key].toLowerCase()!==savedSettings.colors[key].toLowerCase()||Object.prototype.hasOwnProperty.call(unsavedSettingsPatch.colors||{},key)||settingsDraftVersions.has("chart-color-"+key))changedColors[key]=nextColors[key];
 }
 const patch={periods:changedPeriods,colors:changedColors};
 if(fullSnapshot)patch.visibility=Object.fromEntries(visibilityIds.map(id=>[id,!!el(id)?.checked]));
 const scalar={bandMultiplier:m,supertrendMultiplier:trendMultiplier,rsiSmoothing:smoothing,psarStep:step,psarMax:max,lineWidth:width,lineStyle:style,lineOpacity:opacity,panelHeight:height,panelOrder:order};
 const changedPanelHeights={};for(const key of panelKeys)if(fullSnapshot||nextPanelHeights[key]!==savedSettings.panelHeights[key]||settingsDraftVersions.has("chart-panel-height-"+key))changedPanelHeights[key]=nextPanelHeights[key];if(Object.keys(changedPanelHeights).length)patch.panelHeights=changedPanelHeights;
 const scalarControlIds={bandMultiplier:"chart-band-multiplier",supertrendMultiplier:"chart-supertrend-multiplier",rsiSmoothing:"chart-rsi-smoothing-type",psarStep:"chart-psar-step",psarMax:"chart-psar-max",lineWidth:"chart-line-width",lineStyle:"chart-line-style",lineOpacity:"chart-line-opacity",panelHeight:"chart-panel-height",panelOrder:"chart-panel-order"};
 for(const [key,value] of Object.entries(scalar))if(fullSnapshot||value!==savedSettings[key]||Object.prototype.hasOwnProperty.call(unsavedSettingsPatch,key)||settingsDraftVersions.has(scalarControlIds[key]))patch[key]=value;
 periods=next;colors=nextColors;bandMultiplier=m;supertrendMultiplier=trendMultiplier;rsiSmoothing=smoothing;psarStep=step;psarMax=max;lineWidth=width;lineStyle=style;lineOpacity=opacity;panelHeight=height;panelOrder=[...order];panelHeights={...nextPanelHeights};
 const saved=await persistSettingsPatch(patch);
 if(saved){clearCapturedSettingsDrafts(appliedDrafts);syncSettings(savedSettings,true);}
 status("chart-settings-status",saved?(remoteSyncMessage||"Chart-only settings saved in this browser. Scanner strategy unchanged."):"Chart-only settings applied in memory; browser storage unavailable. Scanner strategy unchanged.");draw();return true;
}
async function resetIndicatorSettings(){
 const resetDraftIds=[...Object.keys(periodDefaults).map(key=>"chart-period-"+key),...Object.keys(colorDefaults).map(key=>"chart-color-"+key),"chart-band-multiplier","chart-supertrend-multiplier","chart-rsi-smoothing-type","chart-psar-step","chart-psar-max","chart-line-width","chart-line-style","chart-line-opacity","chart-panel-height","chart-panel-order",...panelKeys.map(k=>"chart-panel-height-"+k)];
 for(const id of resetDraftIds)markSettingsDraft(id);
 const appliedDrafts=captureSettingsDrafts();
 for(const [key,v] of Object.entries(periodDefaults)){const input=el("chart-period-"+key);if(input)input.value=v;}
 for(const [key,v] of Object.entries(colorDefaults)){const input=el("chart-color-"+key);if(input)input.value=v;}
 const defaults=defaultSettings();
 const controlValues={"band-multiplier":defaults.bandMultiplier,"supertrend-multiplier":defaults.supertrendMultiplier,"rsi-smoothing-type":"SMMA","psar-step":.02,"psar-max":.2,"line-width":1.7,"line-style":"solid","line-opacity":1,"panel-height":125,"panel-order":defaults.panelOrder.join(",")};
  for(const key of panelKeys)controlValues["panel-height-"+key]=defaults.panelHeights[key];
 for(const [id,value] of Object.entries(controlValues)){const input=el("chart-"+id);if(input)input.value=value;}
 for(const id of visibilityIds){const input=el(id);if(input)input.checked=visibilityDefaults[id];}
 periods={...defaults.periods};colors={...defaults.colors};bandMultiplier=defaults.bandMultiplier;supertrendMultiplier=defaults.supertrendMultiplier;rsiSmoothing="SMMA";psarStep=.02;psarMax=.2;lineWidth=1.7;lineStyle="solid";lineOpacity=1;panelHeight=125;panelOrder=defaultPanelOrder();panelHeights=defaultPanelHeights();
 const saved=await persistSettingsPatch(defaults);
 if(saved){clearCapturedSettingsDrafts(appliedDrafts);syncSettings(savedSettings,true);}
 status("chart-settings-status",saved?(remoteSyncMessage||"Factory defaults restored in this browser."):"Factory defaults restored in memory; browser storage unavailable.");draw();
}
// Saved layouts use stable IDs and an exclusive browser lock; unsafe concurrent writes are refused.
const layoutKey="nepse.chart.layouts.v1";
const layoutChecks=["price-markers","ema9","ema21","ema200","ema55","ema20","ema50","sma50","bands","rsi","macd","atr","rvol","obv","mfi","adx","supertrend","psar","swings","levels","profile","vwap"];
function validLayout(x){
 if(!x||x.version!==1||!["daily","weekly","monthly"].includes(x.frame)||!Number.isInteger(x.count)||x.count<20||x.count>200)return false;
 if(!x.periods||!Object.keys(periodDefaults).every(k=>Number.isInteger(x.periods[k])&&x.periods[k]>=1&&x.periods[k]<=1000)||x.periods["macd-fast"]>=x.periods["macd-slow"])return false;
 if(!x.colors||!Object.keys(colorDefaults).every(k=>typeof x.colors[k]==="string"&&/^#[0-9a-f]{6}$/i.test(x.colors[k])))return false;
 if(!x.checks||!layoutChecks.every(k=>typeof x.checks[k]==="boolean"))return false;
 const bounded=(v,a,b)=>Number.isFinite(v)&&v>=a&&v<=b;
 return validPanelOrder(x.panelOrder)&&validPanelHeights(x.panelHeights)&&["SMMA","SMA","EMA","WMA","VWMA"].includes(x.smoothing)&&bounded(x.multiplier,.1,10)&&bounded(x.supertrendMultiplier,.1,10)&&bounded(x.step,.001,1)&&bounded(x.max,x.step,1)&&bounded(x.width,.5,5)&&bounded(x.opacity,.1,1)&&Number.isInteger(x.height)&&bounded(x.height,100,250)&&["solid","dashed","dotted"].includes(x.style);
}
function normalizeLegacyLayout(layout){
 if(!layout||!layout.periods)return layout;
 const periods={supertrend:periodDefaults.supertrend,...layout.periods};
 const colors=layout.colors&&typeof layout.colors==="object"?{...colorDefaults,...layout.colors}:layout.colors;
 const checks=layout.checks&&typeof layout.checks==="object"?{vwap:false,...layout.checks}:layout.checks;
 return {supertrendMultiplier:defaultSettings().supertrendMultiplier,panelOrder:defaultPanelOrder(),panelHeights:defaultPanelHeights(),...layout,periods,colors,checks};
}
function newLayoutId(){return globalThis.crypto?.randomUUID?.()||("layout-"+Date.now().toString(36)+"-"+Math.random().toString(36).slice(2));}
function readLayouts(){
 const snapshot=readAccountSnapshot();
 if(snapshot)return snapshot.layouts;
 const raw=localStorage.getItem(layoutKey);if(!raw)return [];
 if(raw.length>100000)throw Error("Layout storage exceeds limit");
 const parsed=JSON.parse(raw);if(!Array.isArray(parsed)||parsed.length>20)throw Error("Invalid saved layouts");
 const entries=parsed.map(e=>{
  const layout=normalizeLegacyLayout(e?.layout);
  if(!e||!validStoredPreferenceIdentity(e.name,40)||!validLayout(layout))throw Error("Invalid saved layouts");
  const id=validPreferenceIdentity(e.id,128)?e.id:"legacy:"+e.name;
  return {...e,id,layout};
 });
 if(new Set(entries.map(e=>e.name)).size!==entries.length||new Set(entries.map(e=>e.id)).size!==entries.length)throw Error("Duplicate saved layout identity");
 return entries;
}
function refreshLayouts(){
 const list=el("chart-layout-list");if(!list)return;
 const selected=list.value;list.replaceChildren();
 if(!accountSnapshotVisible()){
  const option=document.createElement("option");option.value="";
  option.textContent="Account layouts are hidden until owner verification.";list.append(option);return;
 }
 const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="Select a saved layout";list.append(placeholder);
 let entries=[];try{entries=readLayouts();for(const e of entries){const option=document.createElement("option");option.value=e.id;option.textContent=e.name;list.append(option);}}
 catch(e){status("chart-layout-status","Cannot read layouts: "+e.message);}
 list.value=entries.some(e=>e.id===selected)?selected:"";
}
function pythonWhitespace(code){
 return code===0x20||(code>=0x09&&code<=0x0D)||(code>=0x1C&&code<=0x1F)||code===0x85||code===0xA0||code===0x1680||(code>=0x2000&&code<=0x200A)||code===0x2028||code===0x2029||code===0x202F||code===0x205F||code===0x3000;
}
function pythonStrip(value){
 const chars=[...value];let start=0,end=chars.length;
 while(start<end&&pythonWhitespace(chars[start].codePointAt(0)))start++;
 while(end>start&&pythonWhitespace(chars[end-1].codePointAt(0)))end--;
 return chars.slice(start,end).join("");
}
function validStoredPreferenceIdentity(value,max){
 return typeof value==="string"&&[...value].length>0&&[...value].length<=max&&value===pythonStrip(value)&&![...value].some(ch=>{const c=ch.charCodeAt(0);return (c<9)||(c>9&&c<32)||c===127;});
}
function validPreferenceIdentity(value,max){
 return validStoredPreferenceIdentity(value,max)&&![...value].some(ch=>ch.charCodeAt(0)<32||ch.charCodeAt(0)===127);
}
function escapedLayoutName(value){
 return [...String(value)].map(ch=>{
  const code=ch.charCodeAt(0);
  return code<32||code===127?"\\u"+code.toString(16).padStart(4,"0"):ch;
 }).join("");
}
function remoteLayoutsError(layouts){
 if(!Array.isArray(layouts)||layouts.length>20)return "The saved chart layout list is invalid.";
 const ids=new Set(),names=new Set();
 for(const entry of layouts){
  if(!entry)return "A saved chart layout is invalid.";
  if(typeof entry.name==="string"&&!validPreferenceIdentity(entry.name,40)){
   return "Saved layout \""+escapedLayoutName(entry.name)+"\" contains an unsupported control character or name. Rename or delete it before syncing.";
  }
  if(!validPreferenceIdentity(entry.id,128)||!validStoredPreferenceIdentity(entry.name,40)||!validLayout(normalizeLegacyLayout(entry.layout))){
   return "Saved layout \""+escapedLayoutName(entry.name??"")+"\" is invalid. Repair or delete it before syncing.";
  }
  if(ids.has(entry.id))return "Saved chart layouts contain duplicate IDs.";
  if(names.has(entry.name))return "Saved chart layouts contain duplicate names.";
  ids.add(entry.id);names.add(entry.name);
 }
 return null;
}
function remoteLayoutsValid(layouts){return remoteLayoutsError(layouts)===null;}
function preferenceSyncErrorMessage(error,fallback){
 const detail=String(error?.message||"");
 return /^(?:Saved layout|The saved chart layout|A saved chart layout)/.test(detail)?detail:fallback;
}
async function remoteRequest(method,payload){
 const options={method,credentials:"same-origin",cache:"no-store",headers:{},signal:AbortSignal.timeout(8000)};
 if(payload!==undefined){options.headers["Content-Type"]="application/json";options.body=JSON.stringify(payload);}
 return fetch("/v1/chart-preferences",options);
}
let remoteRevision=0,remoteReady=false,remoteConflict=false,remoteSyncMessage="",localChangesSinceLoad=0,remoteSyncQueue=Promise.resolve(),currentOwnerKey="",accountBoundAtStartup=false,migrationInFlight=false;
function accountSnapshotVisible(){
 let snapshot=null;
 try{snapshot=readAccountSnapshot();}catch{return false;}
 if(snapshot?.ownerKey&&currentOwnerKey&&snapshot.ownerKey!==currentOwnerKey){
  remoteConflict=true;
  remoteSyncMessage="Another tab changed the chart preference account. Account-bound settings remain hidden until you choose a version.";
  showRemoteConflict(remoteSyncMessage);
 }
 const bound=accountBoundAtStartup||!!snapshot?.ownerKey;
 if(bound&&(!remoteReady||remoteConflict)){
  syncSettings(defaultSettings(),true);
  return false;
 }
 return true;
}
function readSyncGeneration(){
 const stateRaw=localStorage.getItem(syncStateKey);
 if(stateRaw!==null){
  const state=JSON.parse(stateRaw);
  if(Number.isSafeInteger(state?.generation)&&state.generation>=0)return state.generation;
 }
 const raw=localStorage.getItem(syncGenerationKey);
 if(raw===null)return 0;
 const value=Number(raw);
 if(!Number.isSafeInteger(value)||value<0)throw Error("Invalid shared chart preference generation");
 return value;
}
function readRemoteDirty(){
 const raw=localStorage.getItem(syncStateKey);if(!raw)return null;
 const state=JSON.parse(raw);
 if(!state||state.dirty!==true||!Number.isInteger(state.baseRevision)||state.baseRevision<0)return null;
 const generation=Number.isSafeInteger(state.generation)&&state.generation>=0?state.generation:Number(localStorage.getItem(syncGenerationKey)||0);
 if(!Number.isSafeInteger(generation)||generation<0)throw Error("Invalid shared chart preference generation");
 return {...state,generation};
}
function markRemoteDirty({baseRevision:baseRevisionOverride,clearBlocked=false}={}){
 const previous=readRemoteDirty();
 const generation=readSyncGeneration()+1;
 if(!Number.isSafeInteger(generation))throw Error("Chart preference generation exhausted");
 const ownerKey=currentOwnerKey||readLocalOwner()||null;
 const baseRevision=Number.isInteger(baseRevisionOverride)
  ?baseRevisionOverride
  :previous&&previous.ownerKey===ownerKey?previous.baseRevision:remoteRevision;
 const blocked=!clearBlocked&&previous?.ownerKey===ownerKey&&previous.blocked===true;
 localStorage.setItem(syncStateKey,JSON.stringify({dirty:true,baseRevision,ownerKey,generation,blocked}));
 return generation;
}
function clearRemoteDirty(expectedGeneration){
 const current=readRemoteDirty();
 if(!current||(expectedGeneration!==undefined&&current.generation!==expectedGeneration))return false;
 localStorage.setItem(syncStateKey,JSON.stringify({...current,dirty:false,blocked:false}));
 return true;
}
async function syncRemotePreferences(){
 if(!remoteReady||!currentOwnerKey||migrationInFlight)return false;
 if(remoteConflict||!accountSnapshotVisible())return false;
 try{
  const locks=globalThis.navigator?.locks;
  if(!locks||typeof locks.request!=="function")throw Error("Safe account synchronization requires browser Web Locks.");
  const captured=await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
   if(!accountSnapshotVisible())throw Error("Account-bound chart preferences changed owner in another tab.");
   const dirty=readRemoteDirty();
   if(!dirty)return null;
   if(dirty.blocked)throw Error("A previous device-version save was refused. Choose Keep this device again to retry explicitly.");
   if(dirty.ownerKey!==currentOwnerKey||dirty.baseRevision!==remoteRevision)throw Error("Pending preference changes belong to a different account or base revision.");
   const settings=readLocalSettings();
   const layouts=readLayouts();
   const layoutsError=remoteLayoutsError(layouts);
   if(!settings||layoutsError)throw Error(layoutsError||"Local preference settings snapshot is invalid");
   return {generation:dirty.generation,snapshot:{schema_version:1,settings,layouts}};
  });
  if(!captured)return true;
  const response=await remoteRequest("PUT",{expected_revision:remoteRevision,snapshot:captured.snapshot});
  if(response.status===409){
   remoteConflict=true;
   remoteSyncMessage="A newer account revision exists on another device. Choose which version to keep.";
   showRemoteConflict(remoteSyncMessage);
   return false;
  }
  if(!response.ok)throw Error("Account preference save returned HTTP "+response.status);
  const saved=await response.json();
  if(!Number.isInteger(saved.revision)||saved.revision!==remoteRevision+1)throw Error("Account preference revision could not be verified");
  const ownerAtSave=currentOwnerKey;
  const newerLocalChanges=await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
   if(currentOwnerKey!==ownerAtSave)throw Error("Account ownership changed during synchronization.");
   const installed=readAccountRevision();
   if(installed?.invalid)throw Error("Stored account revision checkpoint is invalid; refusing to overwrite it.");
   if(installed?.ownerKey===ownerAtSave&&installed.revision>saved.revision)throw Error("A newer account snapshot was installed in another tab.");
   const installedSnapshot=readAccountSnapshot();
   if(installedSnapshot&&installedSnapshot.ownerKey!==ownerAtSave)
    throw Error("A different account snapshot was installed while this save was in flight.");
   const installedOwner=readLocalOwner();
   if(installedOwner&&installedOwner!==ownerAtSave)
    throw Error("A different account owner is installed; refusing to rewrite its revision.");
   if(installedSnapshot)writeAccountSnapshot({...installedSnapshot,revision:saved.revision});
   else writeAccountSnapshot({version:1,settings:readLocalSettings(),layouts:readLayouts(),ownerKey:ownerAtSave,revision:saved.revision});
   const current=readRemoteDirty();
   if(!current)return false;
   if(current.blocked)throw Error("A refused device snapshot is blocked from automatic retry.");
   if(current.ownerKey!==ownerAtSave)throw Error("Pending local changes changed account ownership during synchronization.");
   if(current.generation===captured.generation){clearRemoteDirty(captured.generation);return false;}
   localStorage.setItem(syncStateKey,JSON.stringify({...current,baseRevision:saved.revision,blocked:false}));
   return true;
  });
  remoteRevision=saved.revision;
  remoteSyncMessage=newerLocalChanges
   ?"Account version synchronized; newer local edits are rebased and queued for synchronization."
   :"Account preferences synchronized.";
  status("chart-settings-status",remoteSyncMessage);
  status("chart-layout-status",remoteSyncMessage);
  const panel=el("chart-sync-conflict");if(panel)panel.hidden=true;
  if(newerLocalChanges)void queueRemoteSync();
  else{
   const stored=readLocalSettings();
   if(stored)syncSettings(stored,true);
   refreshLayouts();draw();
  }
  return true;
 }catch(error){
  if(String(error?.message||"").includes("Invalid committed chart account snapshot"))remoteConflict=true;
  remoteSyncMessage=preferenceSyncErrorMessage(error,"Account sync unavailable; changes remain saved in this browser.");
  status("chart-settings-status",remoteSyncMessage);
  status("chart-layout-status",remoteSyncMessage);
  return false;
 }
}
function showRemoteConflict(message){
 const panel=el("chart-sync-conflict");if(panel)panel.hidden=false;
 status("chart-sync-conflict-status",message);
 status("chart-settings-status",message);
 status("chart-layout-status",message);
}
async function resolveRemoteConflict(choice){
 try{
  const generationAtStart=localChangesSinceLoad;
  const sharedGenerationAtStart=readSyncGeneration();
  const resolved=await queueRemoteSync(async()=>{
   const response=await remoteRequest("GET");
   if(!response.ok)throw Error("Could not load the latest account preferences.");
   const latest=await response.json();
   if(!Number.isInteger(latest.revision)||!normalizeSettings(latest.settings)||!remoteLayoutsValid(latest.layouts)||typeof latest.owner_key!=="string"||!/^[a-f0-9]{64}$/.test(latest.owner_key))throw Error("Latest account preferences are invalid.");
   const locks=globalThis.navigator?.locks;
   if(!locks||typeof locks.request!=="function")throw Error("Safe conflict resolution requires browser Web Locks.");
   if(choice==="account"){
    await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
     if(localChangesSinceLoad!==generationAtStart||readSyncGeneration()!==sharedGenerationAtStart)throw Error("This device changed in another tab while loading the account version. Choose again to avoid losing those edits.");
     const beforeSnapshot=localStorage.getItem(accountSnapshotKey);
     const beforeSyncState=localStorage.getItem(syncStateKey);
     const runtime={remoteRevision,remoteReady,remoteConflict,currentOwnerKey};
     try{
      // One localStorage value commits settings, layouts, owner and revision.
      writeAccountSnapshot({
       version:1,settings:latest.settings,layouts:latest.layouts,
       ownerKey:latest.owner_key,revision:latest.revision,
      });
      clearRemoteDirty(readSyncGeneration());
      settingsDraftVersions.clear();unsavedSettingsPatch={};
      remoteRevision=latest.revision;remoteReady=true;remoteConflict=false;currentOwnerKey=latest.owner_key;
     }catch(error){
      try{if(beforeSnapshot===null)localStorage.removeItem(accountSnapshotKey);else localStorage.setItem(accountSnapshotKey,beforeSnapshot);}catch{}
      try{if(beforeSyncState===null)localStorage.removeItem(syncStateKey);else localStorage.setItem(syncStateKey,beforeSyncState);}catch{}
      remoteRevision=runtime.remoteRevision;remoteReady=runtime.remoteReady;remoteConflict=runtime.remoteConflict;currentOwnerKey=runtime.currentOwnerKey;
      throw error;
     }
    });
    syncSettings(latest.settings,true);refreshLayouts();draw();
    remoteSyncMessage="Loaded the latest account preferences.";
    return true;
   }
   if(choice==="local"){
    await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
     const beforeSnapshot=localStorage.getItem(accountSnapshotKey);
     const beforeSyncState=localStorage.getItem(syncStateKey);
     const runtime={remoteRevision,remoteReady,remoteConflict,currentOwnerKey};
     try{
      const settings=readLocalSettings(),layouts=readLayouts();
      const layoutsError=remoteLayoutsError(layouts);
      if(layoutsError)throw Error(layoutsError);
      currentOwnerKey=latest.owner_key;remoteRevision=latest.revision;remoteReady=true;remoteConflict=false;
      markRemoteDirty({baseRevision:latest.revision,clearBlocked:true});
      writeAccountSnapshot({version:1,settings,layouts,ownerKey:latest.owner_key,revision:latest.revision});
      if(!readRemoteDirty())throw Error("The device snapshot could not be marked for an explicit account save.");
     }catch(error){
      try{if(beforeSnapshot===null)localStorage.removeItem(accountSnapshotKey);else localStorage.setItem(accountSnapshotKey,beforeSnapshot);}catch{}
      try{if(beforeSyncState===null)localStorage.removeItem(syncStateKey);else localStorage.setItem(syncStateKey,beforeSyncState);}catch{}
      remoteRevision=runtime.remoteRevision;remoteReady=runtime.remoteReady;remoteConflict=runtime.remoteConflict;currentOwnerKey=runtime.currentOwnerKey;
      throw error;
     }
    });
    const committed=await syncRemotePreferences();
    if(!committed){
     await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
      const current=readRemoteDirty();
      if(current)localStorage.setItem(syncStateKey,JSON.stringify({...current,blocked:true}));
     });
     remoteConflict=true;
     remoteSyncMessage="The server did not accept this device's snapshot. It remains local and will not be retried automatically; choose Keep this device again to retry explicitly.";
     showRemoteConflict(remoteSyncMessage);
     throw Error(remoteSyncMessage);
    }
    remoteSyncMessage="This device's preferences replaced the previous account version.";
    return true;
   }
   return false;
  });
  if(resolved!==true||remoteConflict)throw Error(remoteSyncMessage||"Preference conflict could not be resolved.");
  const panel=el("chart-sync-conflict");if(panel)panel.hidden=true;
  status("chart-sync-conflict-status","");
  status("chart-settings-status",remoteSyncMessage);
  status("chart-layout-status",remoteSyncMessage);
 }catch(error){
  showRemoteConflict(error.message||"Preference conflict could not be resolved.");
 }
}
function queueRemoteSync(task=syncRemotePreferences){
 remoteSyncQueue=remoteSyncQueue.then(task).catch(()=>false);
 return remoteSyncQueue;
}
async function initializeRemotePreferences(){
 const startingGeneration=localChangesSinceLoad;
 let startingSharedGeneration=0;
 try{
  startingSharedGeneration=readSyncGeneration();
  const response=await remoteRequest("GET");
  if(!response.ok){remoteSyncMessage="Account sync unavailable; browser-local preferences remain active.";status("chart-settings-status",remoteSyncMessage);status("chart-layout-status",remoteSyncMessage);return false;}
  let remote=await response.json();
  if(!Number.isInteger(remote.revision)||remote.revision<0||!normalizeSettings(remote.settings)||!remoteLayoutsValid(remote.layouts)||typeof remote.owner_key!=="string"||!/^[a-f0-9]{64}$/.test(remote.owner_key)){
   remoteConflict=true;remoteSyncMessage="The account returned an invalid preference snapshot. Account-bound browser values remain hidden.";
   showRemoteConflict(remoteSyncMessage);return false;
  }
  const storedOwner=readLocalOwner(),dirty=readRemoteDirty();
  const installedSnapshot=readAccountSnapshot();
  const localRaw=installedSnapshot?JSON.stringify(installedSnapshot.settings):localStorage.getItem(settingsKey);
  const layoutRaw=installedSnapshot?JSON.stringify(installedSnapshot.layouts):localStorage.getItem(layoutKey);
  const hasLocal=localRaw!==null||layoutRaw!==null;
  if(dirty){
   if(dirty.blocked){
    currentOwnerKey=remote.owner_key;remoteRevision=remote.revision;remoteReady=true;remoteConflict=true;
    remoteSyncMessage="A previous device-version save was refused. The browser snapshot is retained locally and will not be retried automatically. Choose Keep this device again to retry explicitly.";
    showRemoteConflict(remoteSyncMessage);return false;
   }
   if(dirty.ownerKey!==remote.owner_key||storedOwner&&storedOwner!==remote.owner_key||remote.revision!==dirty.baseRevision){
    remoteConflict=true;remoteSyncMessage="This browser has unsynchronized preferences from a different account or revision. Choose the account version or explicitly import this device's version.";showRemoteConflict(remoteSyncMessage);return false;
   }
   currentOwnerKey=remote.owner_key;remoteRevision=dirty.baseRevision;remoteReady=true;remoteConflict=false;
   const synced=await queueRemoteSync();
   return synced===true&&!remoteConflict;
  }
  const installedAtStart=readAccountRevision();
  if(installedAtStart?.invalid){
   remoteConflict=true;remoteReady=false;
   showRemoteConflict("The shared account revision checkpoint is invalid. No account snapshot was installed; reload after repairing browser storage.");
   return false;
  }
  if(installedAtStart?.ownerKey===remote.owner_key&&remote.revision<installedAtStart.revision){
   currentOwnerKey=remote.owner_key;remoteRevision=installedAtStart.revision;remoteReady=true;remoteConflict=false;
   const stored=readLocalSettings();
   if(stored)syncSettings(stored,true);
   refreshLayouts();draw();
   remoteSyncMessage="Ignored an older account response; a newer revision is already installed in this browser.";
   status("chart-settings-status",remoteSyncMessage);status("chart-layout-status",remoteSyncMessage);
   return true;
  }
  if(hasLocal&&(!storedOwner||storedOwner!==remote.owner_key)){
   remoteRevision=remote.revision;remoteReady=true;remoteConflict=true;
   remoteSyncMessage="Existing browser preferences are not linked to this account. Choose the account version or explicitly import this device's version.";
   showRemoteConflict(remoteSyncMessage);return false;
  }
  currentOwnerKey=remote.owner_key;
  if(remote.revision===0&&hasLocal&&storedOwner===remote.owner_key){
   const locks=globalThis.navigator?.locks;
   if(!locks||typeof locks.request!=="function")throw Error("Safe preference migration requires browser Web Locks.");
   const migrationSnapshot=await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
    if(readSyncGeneration()!==startingSharedGeneration||readRemoteDirty())return {changed:true};
    const localSettings=readLocalSettings()||defaultSettings();
    let localLayouts=[];try{localLayouts=readLayouts();}catch{localLayouts=[];}
    const layoutsError=remoteLayoutsError(localLayouts);
    if(layoutsError)throw Error(layoutsError);
    const beforeSnapshot=localStorage.getItem(accountSnapshotKey);
    const beforeSyncState=localStorage.getItem(syncStateKey);
    const generation=markRemoteDirty({baseRevision:remote.revision});
    try{
     writeAccountSnapshot({version:1,settings:localSettings,layouts:localLayouts,ownerKey:remote.owner_key,revision:remote.revision});
     return {generation,snapshot:{schema_version:1,settings:localSettings,layouts:localLayouts}};
    }catch(error){
     try{if(beforeSnapshot===null)localStorage.removeItem(accountSnapshotKey);else localStorage.setItem(accountSnapshotKey,beforeSnapshot);}catch{}
     try{if(beforeSyncState===null)localStorage.removeItem(syncStateKey);else localStorage.setItem(syncStateKey,beforeSyncState);}catch{}
     throw error;
    }
   });
   if(migrationSnapshot.changed){
    remoteRevision=remote.revision;remoteReady=true;remoteConflict=false;
    await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
     const current=readRemoteDirty();
     if(current&&current.baseRevision!==remote.revision)throw Error("Local migration raced with an account revision change.");
     if(current)localStorage.setItem(syncStateKey,JSON.stringify({...current,baseRevision:remote.revision}));
     else markRemoteDirty();
    });
    void queueRemoteSync();return true;
   }
   // The owner is verified, so local edits remain allowed during migration.
   // Remote sync is fenced until the first migration PUT settles.
   remoteRevision=remote.revision;remoteReady=true;remoteConflict=false;migrationInFlight=true;
   const migration=await remoteRequest("PUT",{expected_revision:remote.revision,snapshot:migrationSnapshot.snapshot});
   if(migration.status===409){
    migrationInFlight=false;remoteRevision=remote.revision;remoteReady=true;remoteConflict=true;
    remoteSyncMessage="Account preferences were created during migration. Choose which version to keep.";
    showRemoteConflict(remoteSyncMessage);return false;
   }
   if(!migration.ok)throw Error("Could not migrate browser-local chart preferences");
   remote=await migration.json();
   migrationInFlight=false;
   remoteRevision=remote.revision;remoteReady=true;remoteConflict=false;
   const newerLocalChanges=await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
    const current=readRemoteDirty();
    if(current&&current.generation===migrationSnapshot.generation){clearRemoteDirty(migrationSnapshot.generation);return false;}
    if(current){
     if(current.ownerKey!==currentOwnerKey)throw Error("Migration pending changes changed account ownership.");
     localStorage.setItem(syncStateKey,JSON.stringify({...current,baseRevision:remote.revision}));
     return true;
    }
    return false;
   });
   if(newerLocalChanges){void queueRemoteSync();return true;}
   startingSharedGeneration=migrationSnapshot.generation;
  }
  if(localChangesSinceLoad!==startingGeneration||readSyncGeneration()!==startingSharedGeneration){
   remoteRevision=remote.revision;remoteReady=true;remoteConflict=false;
   const locks=globalThis.navigator?.locks;
   if(!locks||typeof locks.request!=="function")throw Error("Safe account preference recovery requires browser Web Locks.");
   await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
    const current=readRemoteDirty();
    if(current){
     if(current.ownerKey!==currentOwnerKey)throw Error("Pending browser preferences belong to a different account.");
     if(current.baseRevision!==remote.revision)throw Error("Account preferences changed during local editing; resolve the revision conflict.");
     localStorage.setItem(syncStateKey,JSON.stringify({...current,baseRevision:remote.revision}));
    }else {
     const committed=readAccountSnapshot()||localStorage.getItem(settingsKey)!==null||localStorage.getItem(layoutKey)!==null;
     if(!committed)throw Error("No committed browser preference snapshot exists to recover.");
     markRemoteDirty({baseRevision:remote.revision});
    }
   });
   void queueRemoteSync();return true;
  }
  if(!Number.isInteger(remote.revision)||remote.revision<0||!normalizeSettings(remote.settings)||!remoteLayoutsValid(remote.layouts))throw Error("Invalid account preference response");
  const locks=globalThis.navigator?.locks;
  if(!locks||typeof locks.request!=="function")throw Error("Safe account preference loading requires browser Web Locks.");
  let staleInstalledRevision=null;
  const installResult=await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
   const currentRevision=readAccountRevision();
   if(currentRevision?.invalid)return "invalid";
   if(currentRevision?.ownerKey===remote.owner_key&&remote.revision<currentRevision.revision){
    staleInstalledRevision=currentRevision.revision;return "stale";
   }
   if(readSyncGeneration()!==startingSharedGeneration||readRemoteDirty()||localChangesSinceLoad!==startingGeneration)return "changed";
   const beforeSnapshot=localStorage.getItem(accountSnapshotKey);
   try{
    writeAccountSnapshot({
     version:1,settings:remote.settings,layouts:remote.layouts,
     ownerKey:currentOwnerKey,revision:remote.revision,
    });
    return "installed";
   }catch(error){
    try{if(beforeSnapshot===null)localStorage.removeItem(accountSnapshotKey);else localStorage.setItem(accountSnapshotKey,beforeSnapshot);}catch{}
    throw error;
   }
  });
  if(installResult==="stale"){
   remoteRevision=staleInstalledRevision;remoteReady=true;remoteConflict=false;
   const stored=readLocalSettings();
   if(stored)syncSettings(stored,true);
   refreshLayouts();draw();
   remoteSyncMessage="Ignored an older account response; a newer revision is already installed in this browser.";
   status("chart-settings-status",remoteSyncMessage);status("chart-layout-status",remoteSyncMessage);
   return true;
  }
  if(installResult==="invalid"){
   remoteConflict=true;remoteReady=false;
   showRemoteConflict("The shared account revision checkpoint is invalid. No account snapshot was installed.");
   return false;
  }
  if(installResult==="changed"){
   remoteRevision=remote.revision;remoteReady=true;remoteConflict=false;
   await locks.request(preferenceMutationLock,{mode:"exclusive"},async()=>{
    const current=readRemoteDirty();
    if(current){
     if(current.ownerKey!==currentOwnerKey)throw Error("Pending browser preferences belong to a different account.");
     if(current.baseRevision!==remote.revision)throw Error("Account preferences changed during local editing; resolve the revision conflict.");
     localStorage.setItem(syncStateKey,JSON.stringify({...current,baseRevision:remote.revision}));
    }else {
     const committed=readAccountSnapshot()||localStorage.getItem(settingsKey)!==null||localStorage.getItem(layoutKey)!==null;
     if(!committed)throw Error("No committed browser preference snapshot exists to recover.");
     markRemoteDirty({baseRevision:remote.revision});
    }
   });
   void queueRemoteSync();return true;
  }
  remoteRevision=remote.revision;remoteReady=true;remoteConflict=false;
  syncSettings(remote.settings,true);refreshLayouts();draw();
  remoteSyncMessage="Account preferences synchronized.";
  status("chart-settings-status","Account preferences synchronized across devices.");
  status("chart-layout-status","Saved layouts synchronized to your account; drawings are excluded.");
  return true;
 }catch(error){
  // Leave the generation-bound dirty marker intact after a transport failure.
  // The next explicit save or startup hydration retries the same committed snapshot.
  migrationInFlight=false;
  remoteSyncMessage=preferenceSyncErrorMessage(error,"Account sync unavailable; browser-local preferences remain active.");
  status("chart-settings-status",remoteSyncMessage);status("chart-layout-status",remoteSyncMessage);
  return false;
 }
}
function snapshotLayout(){return {version:1,frame:el("chart-frame").value,count:Number(el("chart-count").value),periods:{...periods},colors:{...colors},checks:Object.fromEntries(layoutChecks.map(k=>[k,!!el("chart-"+k)?.checked])),smoothing:rsiSmoothing,multiplier:bandMultiplier,supertrendMultiplier,step:psarStep,max:psarMax,width:lineWidth,opacity:lineOpacity,height:panelHeight,style:lineStyle,panelOrder:[...panelOrder],panelHeights:{...panelHeights}};}
async function restoreLayout(x){
 if(!validLayout(x))throw Error("Invalid layout");
 if(!hasSmoothingMethod(globalThis.NepseIndicators,x.smoothing))throw Error("This layout requires an RSI smoothing method unavailable in the loaded indicator library.");
 if(x.checks.psar&&typeof globalThis.NepseIndicators?.psar!=="function")throw Error("This layout requires Parabolic SAR unavailable in the loaded indicator library.");
 panelOrder=[...x.panelOrder];panelHeights={...x.panelHeights};
 for(const k of Object.keys(periodDefaults)){const input=el("chart-period-"+k);if(input)input.value=x.periods[k];}
 for(const k of Object.keys(colorDefaults)){const input=el("chart-color-"+k);if(input)input.value=x.colors[k];}
 const controls={"rsi-smoothing-type":x.smoothing,"band-multiplier":x.multiplier,"supertrend-multiplier":x.supertrendMultiplier,"psar-step":x.step,"psar-max":x.max,"line-width":x.width,"line-opacity":x.opacity,"panel-height":x.height,"line-style":x.style,"panel-order":x.panelOrder.join(",")};
 for(const key of panelKeys)controls["panel-height-"+key]=x.panelHeights[key];
 for(const [id,value] of Object.entries(controls)){const input=el("chart-"+id);if(input)input.value=value;}
 for(const k of layoutChecks){const input=el("chart-"+k);if(input)input.checked=x.checks[k];}
 const previousFrame=el("chart-frame").value;el("chart-frame").value=x.frame;el("chart-count").value=x.count;
 if(await applyIndicatorSettings({fullSnapshot:true})!==true)throw Error("Saved layout could not be applied; previous applied settings remain active.");
 if(previousFrame!==x.frame)el("chart-frame").dispatchEvent(new Event("change",{bubbles:true}));
}
async function withLayoutLock(task){
 const locks=globalThis.navigator?.locks;
 if(!locks||typeof locks.request!=="function")throw Error("Safe multi-tab layout editing requires browser Web Locks; use a supported current browser.");
 return locks.request(preferenceMutationLock,{mode:"exclusive"},task);
}
async function layoutAction(action){
 try{
  if(remoteConflict||!accountSnapshotVisible())throw Error("Resolve the chart preference account conflict before editing layouts.");
  if(action==="load"){
   const selected=el("chart-layout-list").value;
   const layout=await withLayoutLock(async()=>{
    const entry=readLayouts().find(item=>item.id===selected);
    if(!entry)throw Error("Saved layout changed in another tab or is no longer available. The list was refreshed; select it again.");
    return JSON.parse(JSON.stringify(entry.layout));
   });
   await restoreLayout(layout);
   status("chart-layout-status","Loaded browser-local layout.");
   return;
  }
  await withLayoutLock(async()=>{
   const entries=readLayouts(),list=el("chart-layout-list"),selected=list.value;
   if(action==="save"){
    const name=el("chart-layout-name").value.trim();if(!validPreferenceIdentity(name,40))throw Error("Use a name of 1–40 characters without control characters");
    if(entries.some(e=>e.name===name))throw Error("Name already exists; choose a new name or delete the old layout");
    if(entries.length>=20)throw Error("Maximum 20 layouts");
    const layout=snapshotLayout();if(!validLayout(layout))throw Error("Invalid applied settings");
    let id=newLayoutId();while(entries.some(e=>e.id===id))id=newLayoutId();
    const next=[...entries,{id,name,layout}];
    const snapshot=readAccountSnapshot();
    markRemoteDirty();
    if(snapshot)writeAccountSnapshot({...snapshot,layouts:next});
    else localStorage.setItem(layoutKey,JSON.stringify(next));
    if(!readLayouts().some(e=>e.id===id))throw Error("Layout save could not be verified; retry.");
    refreshLayouts();list.value=id;localChangesSinceLoad++;void queueRemoteSync();status("chart-layout-status","Saved layout on this browser; account sync queued.");
   }else if(action==="delete"){
    const entry=entries.find(e=>e.id===selected);
    if(!entry){refreshLayouts();throw Error("Saved layout changed in another tab or is no longer available. The list was refreshed; select it again.");}
    const next=entries.filter(e=>e.id!==entry.id);
    const snapshot=readAccountSnapshot();
    markRemoteDirty();
    if(snapshot)writeAccountSnapshot({...snapshot,layouts:next});
    else localStorage.setItem(layoutKey,JSON.stringify(next));
    if(readLayouts().some(e=>e.id===entry.id))throw Error("Layout deletion could not be verified; retry.");
    refreshLayouts();localChangesSinceLoad++;void queueRemoteSync();status("chart-layout-status","Deleted layout on this browser; account sync queued.");
   }
  });
 }catch(e){status("chart-layout-status",e.message);}
}
function renderIndicatorPanel(host,p,count){
 const make=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;};
 const heading=document.createElement("h4");heading.textContent=p.label;host.append(heading);
 const series=p.series.map(s=>({...s,values:s.values.slice(-count)}));
 const vals=series.flatMap(s=>s.values.filter(Number.isFinite));
 const note=document.createElement("p");note.textContent=series.map(s=>s.label+": "+(Number.isFinite(s.values.at(-1))?s.values.at(-1).toFixed(2):"Insufficient history")).join(" · ");host.append(note);
 if(!vals.length)return;
 const guides=p.guides||[],min=p.bounds?.[0]??Math.min(...vals,...guides),max=p.bounds?.[1]??Math.max(...vals,...guides),span=max-min||1;
 const height=Number.isInteger(p.height)?p.height:panelHeight,y=v=>(height-15)-(v-min)/span*(height-35),x=i=>10+920/count*(i+.5),dash=lineStyle==="dashed"?"6 4":lineStyle==="dotted"?"2 4":null;
 const graph=make("svg",{viewBox:"0 0 1000 "+height,width:"100%",height,preserveAspectRatio:"none",role:"img","aria-label":p.label+" over same visible observations as price"});
 for(const v of guides)graph.append(make("line",{x1:10,x2:930,y1:y(v),y2:y(v),stroke:"#64748b","stroke-dasharray":"4 4"}));
 for(const s of series){if(s.histogram){s.values.forEach((v,i)=>{if(!Number.isFinite(v))return;const zero=y(0),value=y(v);graph.append(make("rect",{x:x(i)-Math.max(1,920/count*.28),y:Math.min(zero,value),width:Math.max(1,920/count*.56),height:Math.max(1,Math.abs(zero-value)),fill:s.color,opacity:lineOpacity}));});continue;}let d="",started=false;s.values.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}d+=(started?" L":" M")+x(i)+" "+y(v);started=true;});if(d)graph.append(make("path",{d,fill:"none",stroke:s.color,"stroke-width":lineWidth,opacity:lineOpacity,...(dash?{"stroke-dasharray":dash}:{})}));}
 graph.append(make("text",{x:935,y:24,fill:"#98a8bc","font-size":12},max.toFixed(2)),make("text",{x:935,y:height-15,fill:"#98a8bc","font-size":12},min.toFixed(2)));
 host.append(graph);
}
function draw(){svg.replaceChildren();status("chart-readout","");const panelHost=el("chart-indicator-panels");if(panelHost)panelHost.replaceChildren();const frame=el("chart-frame").value,fullData=aggregate(frame),data=fullData.slice(-Number(el("chart-count").value)),close=fullData.map(r=>r.close);document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{rows:data.map(r=>({...r})),dailyRows:rows.map(r=>({...r})),frame,symbol}}));if(!data.length){status("chart-indicator-status","Load history to calculate indicators.");return;}let overlays=[];
if(I){
 const overlayDefs=[["chart-ema9","ema","ema9"],["chart-ema21","ema","ema21"],["chart-ema55","ema","ema55"],["chart-ema200","ema","ema200"],["chart-ema20","ema","ema20"],["chart-ema50","ema","ema50"],["chart-sma50","sma","sma50"]];
 for(const [id,method,key] of overlayDefs)if(el(id)?.checked)overlays.push({label:method.toUpperCase()+" "+periods[key],values:I[method](close,periods[key]),color:colors[key]});
 if(el("chart-vwap")?.checked)overlays.push({label:"Bar VWAP estimate",values:I.barVwap(fullData),color:colors.vwap});
 if(el("chart-bands")?.checked){const bb=I.bands(close,periods.bands,bandMultiplier);for(const [label,key,values] of [["BB upper","bands",bb.upper],["BB middle","bands",bb.middle],["BB lower","bands",bb.lower]])overlays.push({label,values,color:colors[key]});}
 if(el("chart-supertrend")?.checked){const st=I.supertrend(fullData,periods.supertrend,supertrendMultiplier);overlays.push({label:"Supertrend "+periods.supertrend+"/"+supertrendMultiplier,values:st.line,color:"#f59e0b"});}
 if(el("chart-psar")?.checked){const ps=I.psar(fullData,psarStep,psarMax);overlays.push({label:"Parabolic SAR",values:ps.line,color:"#f472b6",dots:true});}
}
const markerData=I&&el("chart-price-markers")?.checked?I.priceMarkers(rows,data):null,markerPrices=markerData?[markerData.session.high,markerData.session.low,markerData.previous?.close,markerData.visible.high,markerData.visible.low].filter(Number.isFinite):[],overlayValues=overlays.flatMap(o=>o.values.slice(-data.length).filter(Number.isFinite)),W=920,top=20,bottom=310,lo=Math.min(...data.map(r=>r.low),...overlayValues,...markerPrices),hi=Math.max(...data.map(r=>r.high),...overlayValues,...markerPrices),span=hi-lo||Math.max(1,hi*.01),y=p=>bottom-(p-lo)/span*(bottom-top),step=W/data.length,vmax=Math.max(1,...data.map(r=>r.volume));svg.setAttribute("data-price-scale-symbol",symbol);svg.setAttribute("data-price-scale-frame",frame);svg.setAttribute("data-price-scale-min",String(lo));svg.setAttribute("data-price-scale-max",String(hi));document.dispatchEvent(new CustomEvent("nepse-chart-price-scale",{detail:{symbol,frame,min:lo,max:hi}}));for(let i=0;i<=5;i++){const p=lo+span*i/5;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#293749"});node("text",{x:935,y:y(p)+4,fill:"#98a8bc","font-size":12},p.toFixed(2));}
data.forEach((r,i)=>{const x=10+step*(i+.5),c=r.close>=r.open?"#45d6a0":"#ef6874";node("line",{x1:x,x2:x,y1:y(r.high),y2:y(r.low),stroke:c});node("rect",{x:x-step*.32,y:Math.min(y(r.open),y(r.close)),width:Math.max(1,step*.64),height:Math.max(1,Math.abs(y(r.close)-y(r.open))),fill:c});node("rect",{x:x-step*.32,y:410-r.volume/vmax*75,width:Math.max(1,step*.64),height:r.volume/vmax*75,fill:c,opacity:.65});if(i%Math.max(1,Math.floor(data.length/5))===0)node("text",{x,y:430,fill:"#98a8bc","font-size":11},r.date);});
for(const o of overlays){const values=o.values.slice(-data.length);if(o.dots){values.forEach((v,i)=>{if(Number.isFinite(v))node("circle",{cx:10+step*(i+.5),cy:y(v),r:2.2,fill:o.color,opacity:lineOpacity,"pointer-events":"none"});});continue;}let d="",started=false;values.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}d+=(started?" L":" M")+(10+step*(i+.5))+" "+y(v);started=true;});if(d)node("path",{d,fill:"none",stroke:o.color,"stroke-width":lineWidth,opacity:lineOpacity,"stroke-dasharray":lineStyle==="dashed"?"6 4":lineStyle==="dotted"?"2 4":"none","pointer-events":"none"});}

if(frame==="daily"){for(const e of events){const i=data.findIndex(r=>r.date===e.date);if(i<0)continue;const x=10+step*(i+.5);if(["bos","choch"].includes(e.type)&&Number.isFinite(e.level)){node("text",{x,y:Math.max(12,y(e.level)-5),fill:"#f0d78e","font-size":10},e.type.toUpperCase());}if(["fvg","order_block"].includes(e.type)&&Number.isFinite(e.lower)&&Number.isFinite(e.upper)){const end=events.find(z=>z.zone_id===e.zone_id&&z.type==="zone_invalidated");const endIndex=end?data.findIndex(r=>r.date===end.date):-1;const x2=endIndex>=0?10+step*(endIndex+.5):930;node("rect",{x,y:y(e.upper),width:Math.max(0,x2-x),height:Math.max(1,y(e.lower)-y(e.upper)),fill:e.direction==="bullish"?"#45d6a0":"#ef6874",opacity:.14});}}}
const xAt=i=>10+step*(i+.5);
const line=(x1,y1,x2,y2,color="#b2a5ff",dash="none")=>node("line",{x1,y1,x2,y2,stroke:color,"stroke-width":1.2,"stroke-dasharray":dash,"pointer-events":"none"});
const label=(x,p,t,color="#b2a5ff",yOffset=0)=>{if(p>=lo&&p<=hi){const baseline=Math.max(12,Math.min(425,y(p)-3+yOffset));node("text",{x,y:baseline,fill:color,"font-size":11},t);}};

const markerSummary=el("chart-price-marker-summary"),levelSummary=el("chart-level-summary");
if(I&&el("chart-price-markers")?.checked){const m=markerData;if(m){if(markerSummary)markerSummary.textContent="Latest available session "+m.session.date+" · H "+m.session.high+" · L "+m.session.low+" · C "+m.session.close+" · Previous close "+(m.previous?m.previous.close:"unavailable")+" · Visible range H "+m.visible.high+" / L "+m.visible.low;const markerPlan=I.priceMarkerDisplay([[m.session.high,"Latest session high","#eab308","none"],[m.session.low,"Latest session low","#eab308","none"],[m.previous?.close,"Previous close","#94a3b8","6 4"],[m.visible.high,"Visible high","#60a5fa","2 3"],[m.visible.low,"Visible low","#60a5fa","2 3"]].map(([price,text,color,dash])=>({price,text,color,dash})),{min:lo,max:hi,height:bottom-top,threshold:12});for(const marker of markerPlan){line(marker.x1,y(marker.price),marker.x2,y(marker.price),marker.color,marker.dash);label(marker.labelX,marker.price,marker.text,marker.color,marker.labelOffsetY);}}}else if(markerSummary)markerSummary.textContent="Price markers disabled.";
if(I&&el("chart-levels")?.checked){const lv=I.structureLevels(fullData,3),parts=[];if(lv.support){line(10,y(lv.support.price),930,y(lv.support.price),"#45d6a0");label(15,lv.support.price,"Confirmed support · "+lv.support.confirmedDate,"#45d6a0");parts.push("Support "+lv.support.price+" confirmed "+lv.support.confirmedDate);}if(lv.resistance){line(10,y(lv.resistance.price),930,y(lv.resistance.price),"#ef6874");label(15,lv.resistance.price,"Confirmed resistance · "+lv.resistance.confirmedDate,"#ef6874");parts.push("Resistance "+lv.resistance.price+" confirmed "+lv.resistance.confirmedDate);}if(levelSummary)levelSummary.textContent=parts.length?parts.join(" · "):"No confirmed pivot levels available.";}else if(levelSummary)levelSummary.textContent="Confirmed support/resistance disabled.";
if(I&&el("chart-swings")?.checked){const offset=fullData.length-data.length;for(const p of I.swings(fullData,3)){if(p.confirmedIndex>=fullData.length||p.index<offset)continue;const i=p.index-offset,x=10+step*(i+.5);node("circle",{cx:x,cy:y(p.price),r:3.5,fill:p.type==="high"?"#ef6874":"#45d6a0","pointer-events":"none"});label(x,p.price,(p.type==="high"?"H":"L")+" confirmed "+p.confirmedDate,p.type==="high"?"#ef6874":"#45d6a0");}}
const ipda=Number(el("chart-ipda").value);
if(ipda&&reviewed&&frame==="daily"&&rows.length>=ipda){const w=rows.slice(-ipda),h=Math.max(...w.map(r=>r.high)),l=Math.min(...w.map(r=>r.low)),m=(h+l)/2;for(const [p,t] of [[h,"Range high"],[m,"Equilibrium"],[l,"Range low"]]){if(p>=lo&&p<=hi){line(10,y(p),930,y(p),"#f0d78e");label(15,p,t+" "+ipda,"#f0d78e");}}for(const [a,b,color] of [[m,h,"#ef6874"],[l,m,"#45d6a0"]]){const aa=Math.max(lo,a),bb=Math.min(hi,b);if(bb>aa)node("rect",{x:10,y:y(bb),width:920,height:y(aa)-y(bb),fill:color,opacity:.07,"pointer-events":"none"});}}
if(el("chart-profile").checked){const bins=Array(24).fill(0);for(const r of data){const a=Math.max(0,Math.min(23,Math.floor((r.low-lo)/span*24))),b=Math.max(a,Math.min(23,Math.floor((r.high-lo)/span*24)));for(let j=a;j<=b;j++)bins[j]+=r.volume/(b-a+1);}const max=Math.max(...bins),total=bins.reduce((a,b)=>a+b,0);if(max>0){const poc=bins.indexOf(max);let a=poc,b=poc,v=max;while(v<total*.7&&(a>0||b<23)){if(a>0&&(b===23||bins[a-1]>=bins[b+1]))v+=bins[--a];else v+=bins[++b];}bins.forEach((v,i)=>node("rect",{x:930-140*v/max,y:y(lo+span*(i+1)/24),width:140*v/max,height:290/24,fill:i>=a&&i<=b?"#648bd9":"#64748b",opacity:.36,"pointer-events":"none"}));for(const [p,t] of [[lo+span*(poc+.5)/24,"POC"],[lo+span*a/24,"VAL"],[lo+span*(b+1)/24,"VAH"]]){line(790,y(p),930,y(p),"#9dbbff");label(730,p,t,"#9dbbff");}}}
for(const d of drawings.filter(d=>d.frame===frame)){const a=data.findIndex(r=>r.date===d.a.date),b=data.findIndex(r=>r.date===d.b.date);if(a<0||b<0)continue;const x1=xAt(a),x2=xAt(b),y1=y(d.a.price),y2=y(d.b.price);if(d.tool==="horizontal")line(10,y1,930,y1);if(d.tool==="trend")line(x1,y1,x2,y2);if(d.tool==="rectangle")node("rect",{x:Math.min(x1,x2),y:Math.min(y1,y2),width:Math.abs(x2-x1),height:Math.abs(y2-y1),fill:"#b2a5ff",opacity:.18,stroke:"#b2a5ff"});if(d.tool==="channel"){line(x1,y1,x2,y2);line(x1,y1+Math.abs(y2-y1)*.25,x2,y2+Math.abs(y2-y1)*.25);}if(d.tool==="fib"){for(const f of [0,.236,.382,.5,.618,.786,1]){const p=d.b.price+(d.a.price-d.b.price)*f;line(Math.min(x1,x2),y(p),930,y(p));label(Math.min(x1,x2),p,(f*100).toFixed(1)+"% "+p.toFixed(2));}}}
const indicatorStatus=el("chart-indicator-status"),panelNames=[];
if(I&&panelHost){
 const renderers={
  rsi:()=>{const r=I.rsi(close,periods.rsi),m=smoothingMethod(rsiSmoothing),smooth=m==="vwma"?I.vwma(r,fullData.map(x=>x.volume),periods["rsi-smoothing"]):I[m](r,periods["rsi-smoothing"]);return {name:"RSI",label:"RSI "+periods.rsi+" + "+rsiSmoothing+" "+periods["rsi-smoothing"],series:[{label:"RSI",values:r,color:"#a78bfa"},{label:rsiSmoothing,values:smooth,color:"#eab308"}],bounds:[0,100],guides:[30,70]};},
  macd:()=>{const m=I.macd(close,periods["macd-fast"],periods["macd-slow"],periods["macd-signal"]);return {name:"MACD",label:"MACD "+periods["macd-fast"]+"/"+periods["macd-slow"]+"/"+periods["macd-signal"],series:[{label:"MACD",values:m.line,color:"#60a5fa"},{label:"Signal",values:m.signal,color:"#eab308"},{label:"Histogram",values:m.histogram,color:"#64748b",histogram:true}]};},
  atr:()=>({name:"ATR",label:"ATR "+periods.atr,series:[{label:"ATR",values:I.atr(fullData,periods.atr),color:"#fb923c"}]}),
  rvol:()=>({name:"RVOL",label:"Relative volume "+periods.rvol,series:[{label:"RVOL",values:I.rvol(fullData,periods.rvol),color:"#38bdf8"}]}),
  obv:()=>({name:"OBV",label:"On-balance volume",series:[{label:"OBV",values:I.obv(fullData),color:"#a78bfa"}]}),
  mfi:()=>({name:"MFI",label:"Money flow index 14",series:[{label:"MFI",values:I.mfi(fullData,14),color:"#34d399"}],bounds:[0,100],guides:[20,80]}),
  adx:()=>{const a=I.adx(fullData,14);return {name:"ADX",label:"ADX / directional index 14",series:[{label:"ADX",values:a.adx,color:"#eab308"},{label:"+DI",values:a.diPlus,color:"#45d6a0"},{label:"-DI",values:a.diMinus,color:"#ef6874"}],bounds:[0,100],guides:[20,40]};}
 };
 for(const key of panelOrder){if(!el("chart-"+key)?.checked)continue;const p=renderers[key]();renderIndicatorPanel(panelHost,{...p,height:panelHeights[key]},data.length);panelNames.push(p.name);}
}
if(indicatorStatus)indicatorStatus.textContent=I?"Observed data only · "+overlays.map(o=>o.label+" overlay").concat(panelNames).join(" · "):"Indicator library unavailable.";
svg.onclick=ev=>{const tool=el("chart-tool").value;if(tool==="none")return;const point=svg.createSVGPoint();point.x=ev.clientX;point.y=ev.clientY;const p=point.matrixTransform(svg.getScreenCTM().inverse());if(p.x<10||p.x>930||p.y<20||p.y>310)return;const i=Math.min(data.length-1,Math.floor((p.x-10)/step)),a={date:data[i].date,price:lo+(bottom-p.y)/(bottom-top)*span};if(tool==="horizontal"){drawings.push({tool,frame,a,b:a});draw();return;}if(!anchor){anchor=a;status("drawing-status","Select second point.");}else{drawings.push({tool,frame,a:anchor,b:a});anchor=null;status("drawing-status","Drawing added.");draw();}};
const cross=node("line",{x1:0,x2:0,y1:10,y2:410,stroke:"#98a8bc","stroke-dasharray":"4 4",visibility:"hidden"});svg.onpointermove=ev=>{const rect=svg.getBoundingClientRect(),px=(ev.clientX-rect.left)*1000/rect.width,i=Math.max(0,Math.min(data.length-1,Math.floor((px-10)/step))),r=data[i],x=10+step*(i+.5);cross.setAttribute("x1",x);cross.setAttribute("x2",x);cross.setAttribute("visibility","visible");status("chart-readout",r.date+"  O "+r.open+"  H "+r.high+"  L "+r.low+"  C "+r.close+"  V "+r.volume);};svg.onpointerleave=()=>cross.setAttribute("visibility","hidden");}
async function load(){
 const id=++generation;++structureGeneration;const s=el("chart-symbol").value.trim().toUpperCase(),cutoff=el("chart-cutoff").value;
 symbol=/^[A-Z0-9.-]{1,16}$/.test(s)?s:"";rows=[];events=[];reviewed=false;historyEnvelope=null;drawings=[];anchor=null;draw();status("structure-status","Structural evidence not loaded.");
 if(!/^[A-Z0-9.-]{1,16}$/.test(s)){status("chart-status","Enter a valid equity symbol.");return;}
 if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(cutoff)){status("chart-status","Choose an explicit decision cutoff date and time (Nepal time).");return;}
 status("chart-status","Loading generation-bound reviewed history…");
 try{
  const response=await fetch("/v1/research/historical/"+encodeURIComponent(s),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({available_as_of:cutoff+":00+05:45",years:3}),cache:"no-store",signal:AbortSignal.timeout(15000)});
  if(!response.ok){const error=Error(response.status===401?"Authentication required":response.status===403?"Access denied":"Reviewed history unavailable");error.httpStatus=response.status;throw error;}
  const d=await response.json();if(id!==generation)return;
  if(d.status!=="available"||!/^gh1-[0-9a-f]{64}$/.test(d.generation_id)||typeof d.release_id!=="string"||!d.release_id||!Array.isArray(d.bars))throw Error("Invalid generation-bound history envelope");
  const seen=new Set();const normalized=d.bars.map(r=>{const a={date:String(r.date)};for(const k of ["open","high","low","close","volume"])a[k]=r[k];if(!/^\d{4}-\d{2}-\d{2}$/.test(a.date)||a.date>cutoff.slice(0,10)||seen.has(a.date)||![ "open","high","low","close","volume"].every(k=>Number.isFinite(a[k]))||a.low<=0||a.volume<0||a.high<Math.max(a.open,a.close,a.low)||a.low>Math.min(a.open,a.close))throw Error("Invalid or duplicate reviewed OHLCV");seen.add(a.date);return a;}).sort((a,b)=>a.date.localeCompare(b.date));
  if(!normalized.length)throw Error("No reviewed history");rows=normalized;symbol=s;historyEnvelope=d;
  status("chart-status",s+" · "+rows.length+" raw reviewed candles · "+d.generation_id.slice(0,15)+"… · freshness "+String(d.freshness?.status||"UNKNOWN")+" · source "+String(d.source_availability?.latest_source_available_at||"UNKNOWN"));
  draw();
 }catch(e){if(id===generation){rows=[];historyEnvelope=null;draw();if(e?.httpStatus===404){try{const archive=await window.NepseGithubData.loadHistory(s,cutoff.slice(0,10));if(id!==generation)return;rows=archive.rows;historyEnvelope=null;symbol=s;reviewed=false;draw();status("chart-status",s+" · "+rows.length+" GitHub archive rows · latest "+archive.latest+" · HISTORICAL / UNVERIFIED; not live, not generation-bound, repeated carried-forward rows may exist.");status("structure-status","Structural overlays withheld: GitHub archive is not a reviewed generation-bound release.");}catch(fallbackError){rows=[];historyEnvelope=null;draw();status("chart-status",e.message+" · GitHub fallback: "+fallbackError.message);document.dispatchEvent(new CustomEvent("nepse-chart-data-error",{detail:{symbol:s,message:e.message}}));}}else{status("chart-status",e?.message||"Reviewed history unavailable");document.dispatchEvent(new CustomEvent("nepse-chart-data-error",{detail:{symbol:s,message:e?.message||"Reviewed history unavailable"}}));}}}
}
async function structure(){
 if(!symbol||!rows.length||!historyEnvelope)return;
 events=[];reviewed=false;draw();
 status("structure-status","UNKNOWN — generation-bound structural replay is not available; overlays withheld.");
}
function zoomBy(delta){
 const input=el("chart-count"),min=Number(input.min)||20,max=Number(input.max)||200,step=Number(input.step)||10;
 const current=Number(input.value),next=Math.max(min,Math.min(max,Math.round((current+delta)/step)*step));
 input.value=String(next);draw();status("chart-zoom-status","Showing "+next+" visible bars.");
}
function resetZoom(){
 const input=el("chart-count"),reset=80;
 input.value=String(Math.max(Number(input.min)||20,Math.min(Number(input.max)||200,reset)));
 draw();status("chart-zoom-status","Zoom reset to "+input.value+" visible bars.");
}
el("chart-ipda").addEventListener("change",()=>{status("drawing-status",reviewed?"IPDA uses reviewed daily bars only.":"Load reviewed structure before IPDA overlays.");draw();});el("chart-tool").addEventListener("change",()=>{anchor=null;status("drawing-status","Select chart points.");});el("chart-clear").addEventListener("click",()=>{drawings=[];anchor=null;draw();});el("chart-frame").addEventListener("change",()=>{anchor=null;});el("chart-load").addEventListener("click",load);el("chart-frame").addEventListener("change",draw);el("chart-count").addEventListener("input",()=>{status("chart-zoom-status","Showing "+el("chart-count").value+" visible bars.");draw();});el("chart-zoom-in").addEventListener("click",()=>zoomBy(-20));el("chart-zoom-out").addEventListener("click",()=>zoomBy(20));el("chart-zoom-reset").addEventListener("click",resetZoom);el("chart-structure").addEventListener("click",structure);el("chart-full").addEventListener("click",async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await el("chart-panel").requestFullscreen();}catch{status("chart-status","Full screen unavailable in this browser.");}});
try{accountBoundAtStartup=!!readLocalOwner();}catch{accountBoundAtStartup=true;remoteConflict=true;}
if(accountBoundAtStartup){
 syncSettings(defaultSettings(),true);
 const list=el("chart-layout-list");
 if(list){list.replaceChildren();const option=document.createElement("option");option.value="";option.textContent="Account layouts are hidden until owner verification.";list.append(option);}
}else{
 restoreIndicatorSettings();
 refreshLayouts();
}
void initializeRemotePreferences().finally(()=>{
 // Never restore an owner-bound snapshot after a failed or conflicting owner
 // check. Successful hydration already installed the verified snapshot.
 if(accountBoundAtStartup&&(!remoteReady||remoteConflict)){
  syncSettings(defaultSettings(),true);refreshLayouts();return;
 }
 if(!remoteReady||remoteConflict){
  try{restoreIndicatorSettings();refreshLayouts();}
  catch{status("chart-settings-status","Browser preferences could not be restored safely.");}
 }
});
const draftSettingIds=[...Object.keys(periodDefaults).map(key=>"chart-period-"+key),...Object.keys(colorDefaults).map(key=>"chart-color-"+key),"chart-band-multiplier","chart-supertrend-multiplier","chart-rsi-smoothing-type","chart-psar-step","chart-psar-max","chart-line-width","chart-line-style","chart-line-opacity","chart-panel-height","chart-panel-order",...panelKeys.map(k=>"chart-panel-height-"+k)];
for(const id of draftSettingIds){const control=el(id);control?.addEventListener("input",()=>markSettingsDraft(id));control?.addEventListener("change",()=>markSettingsDraft(id));}
for(const action of ["save","load","delete"])el("chart-layout-"+action)?.addEventListener("click",()=>layoutAction(action));
el("chart-sync-use-account")?.addEventListener("click",()=>{void resolveRemoteConflict("account");});
el("chart-sync-keep-local")?.addEventListener("click",()=>{void resolveRemoteConflict("local");});
el("chart-settings-apply").addEventListener("click",async()=>{await applyIndicatorSettings();});
el("chart-settings-reset").addEventListener("click",async()=>{await resetIndicatorSettings();});
for(const id of visibilityIds)el(id)?.addEventListener("change",async()=>{await visibilityChanged(id);});
})();
