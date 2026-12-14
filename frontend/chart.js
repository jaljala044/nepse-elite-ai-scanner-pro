"use strict";
(() => {
const el=id=>document.getElementById(id), svg=el("price-chart");
const ns="http://www.w3.org/2000/svg";
let reviewed=false, drawings=[], anchor=null, scenarioPlan=null; let rows=[],events=[],symbol="",generation=0,structureGeneration=0;
function status(id,msg){el(id).textContent=msg;}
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
let periods={...periodDefaults}, colors={...colorDefaults}, bandMultiplier=2, rsiSmoothing="SMMA", psarStep=0.02, psarMax=0.2, lineWidth=1.7, lineStyle="solid", lineOpacity=1, panelHeight=125;
function applyIndicatorSettings(){
 const next={};for(const key of Object.keys(periodDefaults)){const v=Number(el("chart-period-"+key).value);if(!Number.isInteger(v)||v<1||v>1000){status("chart-settings-status","Invalid period: "+key+". Previous settings retained.");return;}next[key]=v;}
 const m=Number(el("chart-band-multiplier").value);if(!Number.isFinite(m)||m<0.1||m>10||next["macd-fast"]>=next["macd-slow"]){status("chart-settings-status","Invalid multiplier or MACD periods. Previous settings retained.");return;}
 const nextColors={};for(const key of Object.keys(colorDefaults)){const v=el("chart-color-"+key).value;if(!/^#[0-9a-f]{6}$/i.test(v)){status("chart-settings-status","Invalid color. Previous settings retained.");return;}nextColors[key]=v;}
 const smoothing=el("chart-rsi-smoothing-type").value;if(!["SMMA","SMA","EMA","WMA","VWMA"].includes(smoothing)){status("chart-settings-status","Invalid RSI smoothing. Previous settings retained.");return false;}if(!hasSmoothingMethod(globalThis.NepseIndicators,smoothing)){status("chart-settings-status","Selected RSI smoothing is unavailable in the loaded indicator library. Reload to synchronize chart assets; previous settings retained.");return false;}if(el("chart-psar")?.checked&&typeof globalThis.NepseIndicators?.psar!=="function"){status("chart-settings-status","Parabolic SAR is unavailable in the loaded indicator library. Reload to synchronize chart assets; previous settings retained.");return false;}
 const step=Number(el("chart-psar-step").value), max=Number(el("chart-psar-max").value);if(!Number.isFinite(step)||!Number.isFinite(max)||step<0.001||max<step||max>1){status("chart-settings-status","Invalid PSAR acceleration. Previous settings retained.");return;}
 const width=Number(el("chart-line-width").value), opacity=Number(el("chart-line-opacity").value), height=Number(el("chart-panel-height").value), style=el("chart-line-style").value;
 if(!Number.isFinite(width)||width<0.5||width>5||!Number.isFinite(opacity)||opacity<0.1||opacity>1||!Number.isInteger(height)||height<100||height>250||!["solid","dashed","dotted"].includes(style)){status("chart-settings-status","Invalid display style. Previous settings retained.");return false;}
 lineWidth=width;lineOpacity=opacity;panelHeight=height;lineStyle=style;psarStep=step;psarMax=max;periods=next;colors=nextColors;bandMultiplier=m;rsiSmoothing=smoothing;status("chart-settings-status","Chart-only settings applied. Scanner strategy unchanged.");draw();return true;
}
function resetIndicatorSettings(){for(const [key,v] of Object.entries(periodDefaults))el("chart-period-"+key).value=v;for(const [key,v] of Object.entries(colorDefaults))el("chart-color-"+key).value=v;el("chart-band-multiplier").value=2;el("chart-rsi-smoothing-type").value="SMMA";el("chart-psar-step").value=0.02;el("chart-psar-max").value=0.2;el("chart-line-width").value=1.7;el("chart-line-opacity").value=1;el("chart-panel-height").value=125;el("chart-line-style").value="solid";applyIndicatorSettings();}
// Named, explicitly saved browser-local layouts. No credentials, symbols, positions or drawings stored.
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
 let migrated=false;
 const entries=parsed.map(e=>{
  if(!e||typeof e.name!=="string"||!e.name.trim()||e.name.length>40||!validLayout(e.layout))throw Error("Invalid saved layouts");
  if(typeof e.id==="string"&&e.id.trim()&&e.id.length<=128)return e;
  migrated=true;return {...e,id:newLayoutId()};
 });
 if(new Set(entries.map(e=>e.name)).size!==entries.length||new Set(entries.map(e=>e.id)).size!==entries.length)throw Error("Duplicate saved layout identity");
 if(migrated)localStorage.setItem(layoutKey,JSON.stringify(entries));
 return entries;
}
function refreshLayouts(){
 const list=el("chart-layout-list"),selected=list.value;list.replaceChildren();
 const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="Select a saved layout";list.append(placeholder);
 let entries=[];
 try{entries=readLayouts();for(const e of entries){const option=document.createElement("option");option.value=e.id;option.textContent=e.name;list.append(option);}}
 catch(e){status("chart-layout-status","Cannot read layouts: "+e.message);}
 list.value=entries.some(e=>e.id===selected)?selected:"";
}
function snapshotLayout(){return {version:1,frame:el("chart-frame").value,count:Number(el("chart-count").value),periods:{...periods},colors:{...colors},checks:Object.fromEntries(layoutChecks.map(k=>[k,el("chart-"+k).checked])),smoothing:rsiSmoothing,multiplier:bandMultiplier,step:psarStep,max:psarMax,width:lineWidth,opacity:lineOpacity,height:panelHeight,style:lineStyle};}
function restoreLayout(x){if(!validLayout(x))throw Error("Invalid layout");if(!hasSmoothingMethod(globalThis.NepseIndicators,x.smoothing))throw Error("This layout requires an RSI smoothing method unavailable in the loaded indicator library; reload and try again.");if(x.checks.psar&&typeof globalThis.NepseIndicators?.psar!=="function")throw Error("This layout requires Parabolic SAR unavailable in the loaded indicator library; reload and try again.");
 for(const k of Object.keys(periodDefaults))el("chart-period-"+k).value=x.periods[k];
 for(const k of Object.keys(colorDefaults))el("chart-color-"+k).value=x.colors[k];
 for(const [id,v] of Object.entries({"rsi-smoothing-type":x.smoothing,"band-multiplier":x.multiplier,"psar-step":x.step,"psar-max":x.max,"line-width":x.width,"line-opacity":x.opacity,"panel-height":x.height,"line-style":x.style}))el("chart-"+id).value=v;
 for(const k of layoutChecks)el("chart-"+k).checked=x.checks[k];
 if(el("chart-frame").value!==x.frame){anchor=null;resetScenario();}
 const previousFrame=el("chart-frame").value;el("chart-frame").value=x.frame;el("chart-count").value=x.count;if(applyIndicatorSettings()!==true)throw Error("Saved layout could not be applied; previous applied settings remain active.");if(previousFrame!==x.frame)el("chart-frame").dispatchEvent(new Event("change",{bubbles:true}));
}
function layoutAction(action){try{
 const entries=readLayouts(),list=el("chart-layout-list"),selected=list.value;
 if(action==="save"){
  const name=el("chart-layout-name").value.trim();if(!name||name.length>40)throw Error("Use a name of 1–40 characters");
  if(entries.some(e=>e.name===name))throw Error("Name already exists; choose a new name or delete the old layout");
  if(entries.length>=20)throw Error("Maximum 20 layouts");
  const layout=snapshotLayout();if(!validLayout(layout))throw Error("Invalid applied settings");
  const id=newLayoutId();entries.push({id,name,layout});localStorage.setItem(layoutKey,JSON.stringify(entries));refreshLayouts();list.value=id;
  status("chart-layout-status","Saved applied settings on this browser only.");
 }else{
  const entry=entries.find(e=>e.id===selected);
  if(!entry){refreshLayouts();throw Error("Saved layout changed in another tab or is no longer available. The list was refreshed; select it again.");}
  if(action==="load"){restoreLayout(entry.layout);status("chart-layout-status","Loaded browser-local layout.");}
  else if(action==="delete"){localStorage.setItem(layoutKey,JSON.stringify(entries.filter(e=>e.id!==entry.id)));refreshLayouts();status("chart-layout-status","Deleted layout.");}
 }
 }catch(e){status("chart-layout-status",e.message);}
}
function draw(){const I=globalThis.NepseIndicators,featureWarnings=[];svg.onclick=svg.onpointermove=svg.onpointerleave=null;svg.replaceChildren();status("chart-readout","");const frame=el("chart-frame").value, history=aggregate(frame), data=history.slice(-Number(el("chart-count").value));
const overlays=[];
const close=history.map(r=>r.close);
const panels=[];
const markers=typeof I?.priceMarkers==="function"?I.priceMarkers(rows,data):null;
if(I&&typeof I.priceMarkers!=="function")featureWarnings.push("Price markers unavailable in this cached indicator library; reload to synchronize chart assets.");
const markerHost=el("chart-price-marker-summary");
if(markerHost)markerHost.textContent=markers?"Latest observed daily session "+markers.session.date+": H "+markers.session.high.toFixed(2)+" / L "+markers.session.low.toFixed(2)+" / Close "+markers.session.close.toFixed(2)+" · Previous observed close "+(markers.previous?markers.previous.close.toFixed(2)+" ("+markers.previous.date+")":"Unavailable")+" · Visible "+frame+" range H "+markers.visible.high.toFixed(2)+" / L "+markers.visible.low.toFixed(2)+" · Last plotted close "+markers.visible.lastClose.toFixed(2)+" ("+markers.visible.lastDate+") · Not a live quote":(I&&typeof I.priceMarkers!=="function"?"Price markers unavailable in this cached indicator library; reload to synchronize chart assets.":"Load observed history to inspect price markers.");
const panelHost=el("chart-indicator-panels");
if(panelHost)panelHost.replaceChildren();
const indicatorStatus=el("chart-indicator-status");
const structureHost=el("chart-level-summary");
const levels=I&&typeof I.structureLevels==="function"&&history.length&&el("chart-levels")?.checked?I.structureLevels(history):null;
if(I&&el("chart-levels")?.checked&&typeof I.structureLevels!=="function")featureWarnings.push("Support/resistance levels unavailable in this cached indicator library.");
if(structureHost)structureHost.textContent=levels?["support","resistance"].map(k=>k+": "+(levels[k]?levels[k].price.toFixed(2)+" (confirmed "+levels[k].confirmedDate+")":"Unavailable")).join(" · ")+" · Inferred chart levels":"Enable confirmed levels to inspect structure.";
const visiblePlan=frame==="daily"&&scenarioPlan?.symbol===symbol&&scenarioPlan?.date===rows.at(-1)?.date?scenarioPlan.geometry:null;

if(indicatorStatus)indicatorStatus.textContent=data.length?(I?"Observed bars only; not certified.":"Indicator library unavailable."):"Load history to calculate indicators.";
if(I&&data.length){for(const [id,fn,n,color] of [["chart-ema9","ema",9,"#eab308"],["chart-ema21","ema",21,"#fb923c"],["chart-ema200","ema",200,"#f472b6"],["chart-ema55","ema",55,"#60a5fa"],["chart-ema20","ema",20,"#45d6a0"],["chart-ema50","ema",50,"#f0d78e"],["chart-sma50","sma",50,"#c084fc"]]){if(el(id)?.checked){const key=id.slice(6),p=periods[key];overlays.push({label:fn.toUpperCase()+" "+p,values:I[fn](close,p).slice(-data.length),color:colors[key]});}}}
if(I&&data.length){
 if(el("chart-bands")?.checked){const b=I.bands(close,periods.bands,bandMultiplier);for(const k of ["upper","middle","lower"])overlays.push({label:"BB "+periods.bands+" / "+bandMultiplier+" "+k,values:b[k].slice(-data.length),color:colors.bands});}
 if(el("chart-supertrend")?.checked){const st=I.supertrend(history);overlays.push({label:"Supertrend 10 / 3",values:st.line.slice(-data.length),color:"#2dd4bf"});}
 if(el("chart-psar")?.checked){if(typeof I.psar==="function"){const p=I.psar(history,psarStep,psarMax);overlays.push({label:"Parabolic SAR "+psarStep+" / "+psarMax,values:p.line.slice(-data.length),color:"#fbbf24",dots:true});}else featureWarnings.push("Parabolic SAR unavailable in this cached indicator library; reload to synchronize chart assets.");}
 if(el("chart-rsi")?.checked){const rsi=I.rsi(close,periods.rsi),n=periods["rsi-smoothing"],method=smoothingMethod(rsiSmoothing),smooth=method&&I[method],series=[{label:"RSI",values:rsi,color:"#a78bfa"}];if(typeof smooth==="function"){const smoothed=rsiSmoothing==="VWMA"?smooth(rsi,history.map(r=>r.volume),n):smooth(rsi,n);series.push({label:rsiSmoothing,values:smoothed,color:"#eab308"});}else featureWarnings.push("RSI "+rsiSmoothing+" smoothing unavailable in this cached indicator library; reload to synchronize chart assets.");panels.push({label:"RSI "+periods.rsi+" / "+rsiSmoothing+" "+n,series,bounds:[0,100],guides:[30,70]});}
 if(el("chart-macd")?.checked){const m=I.macd(close,periods["macd-fast"],periods["macd-slow"],periods["macd-signal"]);panels.push({label:"MACD "+["macd-fast","macd-slow","macd-signal"].map(k=>periods[k]).join(" / "),series:[{label:"MACD",values:m.line,color:"#60a5fa"},{label:"Signal",values:m.signal,color:"#eab308"},{label:"Histogram",values:m.histogram,color:"#94a3b8",histogram:true}],guides:[0]});}
 if(el("chart-atr")?.checked)panels.push({label:"ATR "+periods.atr,series:[{label:"ATR",values:I.atr(history,periods.atr),color:"#f0d78e"}]});
 if(el("chart-rvol")?.checked)panels.push({label:"Relative volume "+periods.rvol,series:[{label:"RVOL",values:I.rvol(history,periods.rvol),color:"#45d6a0"}],guides:[1]});
 if(el("chart-obv")?.checked)panels.push({label:"On-balance volume",series:[{label:"OBV",values:I.obv(history),color:"#60a5fa"}]});
 if(el("chart-mfi")?.checked)panels.push({label:"Money flow index 14",series:[{label:"MFI",values:I.mfi(history,14),color:"#a78bfa"}],bounds:[0,100],guides:[20,80]});
 if(el("chart-adx")?.checked){const d=I.adx(history);panels.push({label:"ADX 14 / directional movement",series:[{label:"ADX",values:d.adx,color:"#f0d78e"},{label:"+DI",values:d.diPlus,color:"#45d6a0"},{label:"-DI",values:d.diMinus,color:"#ef6874"}],bounds:[0,100],guides:[25]});}
 if(panelHost)for(const p of panels)renderIndicatorPanel(panelHost,p,data.length);
}
if(indicatorStatus){const summary=overlays.map(o=>o.label+": "+(Number.isFinite(o.values.at(-1))?o.values.at(-1).toFixed(2):"Insufficient history"));indicatorStatus.textContent=[...summary,...featureWarnings,"Research only"].join(" · ");}document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{rows:data.map(r=>({...r})),frame}}));if(!data.length)return;const markerPrices=markers&&frame==="daily"&&el("chart-price-markers")?.checked&&markers.previous?[markers.previous.close]:[];const W=920, top=20, bottom=310, lo=Math.min(...data.map(r=>r.low),...overlays.flatMap(o=>o.values.filter(Number.isFinite)),...(visiblePlan?[visiblePlan.stop]:[]),...markerPrices),hi=Math.max(...data.map(r=>r.high),...overlays.flatMap(o=>o.values.filter(Number.isFinite)),...(visiblePlan?[visiblePlan.target]:[]),...markerPrices),span=hi-lo||Math.max(1,hi*.01),y=p=>bottom-(p-lo)/span*(bottom-top),step=W/data.length,vmax=Math.max(1,...data.map(r=>r.volume));for(let i=0;i<=5;i++){const p=lo+span*i/5;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#293749"});node("text",{x:935,y:y(p)+4,fill:"#98a8bc","font-size":12},p.toFixed(2));}
data.forEach((r,i)=>{const x=10+step*(i+.5),c=r.close>=r.open?"#45d6a0":"#ef6874";node("line",{x1:x,x2:x,y1:y(r.high),y2:y(r.low),stroke:c});node("rect",{x:x-step*.32,y:Math.min(y(r.open),y(r.close)),width:Math.max(1,step*.64),height:Math.max(1,Math.abs(y(r.close)-y(r.open))),fill:c});node("rect",{x:x-step*.32,y:410-r.volume/vmax*75,width:Math.max(1,step*.64),height:r.volume/vmax*75,fill:c,opacity:.65});if(i%Math.max(1,Math.floor(data.length/5))===0)node("text",{x,y:430,fill:"#98a8bc","font-size":11},r.date);});
for(const o of overlays){let d="",started=false;o.values.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}if(o.dots){node("circle",{cx:10+step*(i+.5),cy:y(v),r:lineWidth+0.8,fill:o.color,opacity:lineOpacity,"pointer-events":"none","data-indicator":o.label});return;}d+=(started?" L":" M")+(10+step*(i+.5))+" "+y(v);started=true;});if(d)node("path",{d,fill:"none",stroke:o.color,"stroke-width":lineWidth,"stroke-dasharray":lineStyle==="dashed"?"6 4":lineStyle==="dotted"?"1 4":"none",opacity:lineOpacity,"pointer-events":"none","data-indicator":o.label});}
if(I&&el("chart-swings")?.checked){const offset=history.length-data.length;for(const pivot of I.swings(history,3)){const i=pivot.index-offset;if(i<0||i>=data.length)continue;const x=10+step*(i+.5);node("circle",{cx:x,cy:y(pivot.price),r:3,fill:pivot.type==="high"?"#f0d78e":"#45d6a0","data-pivot":pivot.type,"data-confirmed-date":pivot.confirmedDate});node("text",{x,y:y(pivot.price)+(pivot.type==="high"?-6:14),fill:"#cbd5e1","font-size":10},pivot.type==="high"?"SH":"SL");}}
if(frame==="daily"){for(const e of events){const i=data.findIndex(r=>r.date===e.date);if(i<0)continue;const x=10+step*(i+.5);if(["bos","choch"].includes(e.type)&&Number.isFinite(e.level)){node("text",{x,y:Math.max(12,y(e.level)-5),fill:"#f0d78e","font-size":10},e.type.toUpperCase());}if(["fvg","order_block"].includes(e.type)&&Number.isFinite(e.lower)&&Number.isFinite(e.upper)){const end=events.find(z=>z.zone_id===e.zone_id&&z.type==="zone_invalidated");const endIndex=end?data.findIndex(r=>r.date===end.date):-1;const x2=endIndex>=0?10+step*(endIndex+.5):930;node("rect",{x,y:y(e.upper),width:Math.max(0,x2-x),height:Math.max(1,y(e.lower)-y(e.upper)),fill:e.direction==="bullish"?"#45d6a0":"#ef6874",opacity:.14});}}}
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
   const x=xAt(i),yy=y(p),right=x>800;
   node("circle",{cx:x,cy:yy,r:3.5,fill:color,"data-price-marker":kind,"pointer-events":"none"});
   node("text",{x:x+(right?-6:6),y:Math.max(12,Math.min(326,yy+(kind==="Visible high"?-7:14))),"text-anchor":right?"end":"start",fill:color,"font-size":11,"pointer-events":"none"},kind+" "+p.toFixed(2));
 }
 if(frame==="daily"&&markers.previous){const p=markers.previous.close;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#94a3b8","stroke-dasharray":"5 4","data-price-marker":"previous-observed-close","pointer-events":"none"});node("text",{x:15,y:Math.max(12,y(p)-5),fill:"#94a3b8","font-size":11,"pointer-events":"none"},"Prev observed close "+p.toFixed(2));}
 const p=v.lastClose;node("line",{x1:xAt(data.length-1),x2:930,y1:y(p),y2:y(p),stroke:"#60a5fa","data-price-marker":"last-plotted-close","pointer-events":"none"});node("text",{x:925,y:Math.max(12,y(p)-5),"text-anchor":"end",fill:"#60a5fa","font-size":11,"pointer-events":"none"},"Last close "+p.toFixed(2));
}
const cross=node("line",{x1:0,x2:0,y1:10,y2:410,stroke:"#98a8bc","stroke-dasharray":"4 4",visibility:"hidden"});svg.onpointermove=ev=>{const rect=svg.getBoundingClientRect(),px=(ev.clientX-rect.left)*1000/rect.width,i=Math.max(0,Math.min(data.length-1,Math.floor((px-10)/step))),r=data[i],x=10+step*(i+.5);cross.setAttribute("x1",x);cross.setAttribute("x2",x);cross.setAttribute("visibility","visible");status("chart-readout",r.date+"  O "+r.open+"  H "+r.high+"  L "+r.low+"  C "+r.close+"  V "+r.volume);};svg.onpointerleave=()=>cross.setAttribute("visibility","hidden");}
function resetScenario(){scenarioPlan=null;for(const id of ["chart-plan-entry","chart-plan-stop","chart-plan-target"])if(el(id))el(id).value="";if(el("chart-plan-status"))status("chart-plan-status","No hypothetical plan. Enter levels after loading daily history.");}
function clearHistory(){resetScenario();++generation;++structureGeneration;rows=[];events=[];symbol="";reviewed=false;drawings=[];anchor=null;draw();status("chart-status","Historical observations not loaded.");status("structure-status","Structural evidence not loaded.");}
document.addEventListener("nepse:symbol-open",event=>{if(event.detail?.symbol!==symbol)clearHistory();});
async function load(){clearHistory();const id=generation;const s=el("chart-symbol").value.trim().toUpperCase();if(!/^[A-Z0-9]{1,20}$/.test(s)){status("chart-status","Enter a valid equity symbol.");return;}status("chart-status","Loading historical observations…");try{const response=await fetch("/v1/data/"+encodeURIComponent(s),{cache:"no-store",signal:AbortSignal.timeout(10000)});if(!response.ok)throw Error("History unavailable");const d=await response.json();if(id!==generation)return;if(!Array.isArray(d.rows))throw Error("Invalid history");const seen=new Set();const normalized=d.rows.map(r=>{const a={date:String(r.date)};for(const k of ["open","high","low","close","volume"])a[k]=r[k];if(!/^\d{4}-\d{2}-\d{2}$/.test(a.date)||seen.has(a.date)||!["open","high","low","close","volume"].every(k=>Number.isFinite(a[k]))||a.low<=0||a.volume<0||a.high<Math.max(a.open,a.close,a.low)||a.low>Math.min(a.open,a.close))throw Error("Invalid or duplicate OHLCV");seen.add(a.date);return a;}).sort((a,b)=>a.date.localeCompare(b.date));if(!normalized.length)throw Error("No historical data");rows=normalized.filter(r=>r.date>="2015-01-01");if(!rows.length)throw Error("No primary history (2015 onward); older archive is not charted.");symbol=s;status("chart-status",s+" · "+rows.length+" raw observed candles · primary history 2015 onward · "+(normalized.length-rows.length)+" older rows withheld · not independently certified");draw();}catch(e){if(id===generation)status("chart-status",e.message);}}
async function structure(){if(!symbol||!rows.length)return;const id=generation,request=++structureGeneration;events=[];reviewed=false;draw();status("structure-status","Checking reviewed evidence…");try{const res=await fetch("/v1/scan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbols:[symbol],as_of:rows.at(-1).date}),signal:AbortSignal.timeout(15000)});if(!res.ok)throw Error("Structure unavailable");const d=await res.json();if(id!==generation||request!==structureGeneration)return;const r=d.results?.[0];if(r?.eligibility?.eligible!==true||r?.market_structure?.status!=="screened"){status("structure-status","UNKNOWN — reviewed evidence unavailable; overlays withheld.");return;}reviewed=true;events=(r.market_structure.events||[]).filter(e=>Array.isArray(e.evidence)&&e.evidence.length>0);status("structure-status",events.length+" reviewed structural events; daily overlays only.");draw();}catch(e){if(id===generation&&request===structureGeneration)status("structure-status","UNKNOWN — "+e.message);}}
for(const action of ["save","load","delete"])el("chart-layout-"+action).addEventListener("click",()=>layoutAction(action));
refreshLayouts();
el("chart-settings-apply").addEventListener("click",applyIndicatorSettings);
el("chart-settings-reset").addEventListener("click",resetIndicatorSettings);
el("chart-levels")?.addEventListener("change",draw);
el("chart-price-markers")?.addEventListener("change",draw);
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
for(const id of ["chart-ema9","chart-ema21","chart-ema200","chart-psar","chart-ema55","chart-ema20","chart-ema50","chart-sma50","chart-bands","chart-rsi","chart-macd","chart-atr","chart-rvol","chart-obv","chart-mfi","chart-swings","chart-adx","chart-supertrend"])el(id)?.addEventListener("change",draw);
el("chart-ipda").addEventListener("change",()=>{status("drawing-status",reviewed?"IPDA uses reviewed daily bars only.":"Load reviewed structure before IPDA overlays.");draw();});el("chart-profile").addEventListener("change",draw);el("chart-tool").addEventListener("change",()=>{anchor=null;status("drawing-status","Select chart points.");});el("chart-clear").addEventListener("click",()=>{drawings=[];anchor=null;draw();});el("chart-frame").addEventListener("change",()=>{anchor=null;resetScenario();});el("chart-load").addEventListener("click",load);el("chart-frame").addEventListener("change",draw);el("chart-count").addEventListener("input",draw);el("chart-structure").addEventListener("click",structure);el("chart-full").addEventListener("click",async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await el("chart-panel").requestFullscreen();}catch{status("chart-status","Full screen unavailable in this browser.");}});
})();