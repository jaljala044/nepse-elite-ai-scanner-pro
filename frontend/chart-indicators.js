"use strict";
(() => {
  const el = id => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";
  const SETTINGS_KEY = "nepse.chart.indicators.v1";
  const LAYOUTS_KEY = "nepse.chart.layouts.v1";
  const DEFAULTS = {
    version: 1,
    visibility: {
      volume: true, rsi: true, rsiSmma: true,
      ema9: false, ema21: false, ema55: false, ema200: false,
      bands: false, psar: false, supertrend: false,
      macd: false, adx: false, mfi: false
    },
    periods: {
      ema9: 9, ema21: 21, ema55: 55, ema200: 200,
      rsi: 14, rsiSmma: 14, bands: 20,
      macdFast: 12, macdSlow: 26, macdSignal: 9,
      atr: 14, adx: 14, mfi: 14, rvol: 20
    },
    colors: {
      ema9: "#e6c76a", ema21: "#6ea8fe", ema55: "#b2a5ff",
      ema200: "#ef8f64", bands: "#6ea8fe",
      rsi: "#45d6c5", rsiSmma: "#f0d78e",
      psar: "#d0a8ff", supertrend: "#45d6a0"
    },
    bandMultiplier: 2
  };
  const visibilityIds = {
    volume: "chart-volume", rsi: "chart-ind-rsi", rsiSmma: "chart-ind-rsi-smma",
    ema9: "chart-ind-ema9", ema21: "chart-ind-ema21",
    ema55: "chart-ind-ema55", ema200: "chart-ind-ema200",
    bands: "chart-ind-bands", psar: "chart-ind-psar",
    supertrend: "chart-ind-supertrend", macd: "chart-ind-macd",
    adx: "chart-ind-adx", mfi: "chart-ind-mfi"
  };
  const periodIds = {
    ema9: "chart-ind-period-ema9", ema21: "chart-ind-period-ema21",
    ema55: "chart-ind-period-ema55", ema200: "chart-ind-period-ema200",
    rsi: "chart-ind-period-rsi", rsiSmma: "chart-ind-period-rsi-smma",
    bands: "chart-ind-period-bands", macdFast: "chart-ind-period-macd-fast",
    macdSlow: "chart-ind-period-macd-slow", macdSignal: "chart-ind-period-macd-signal",
    atr: "chart-ind-period-atr", adx: "chart-ind-period-adx",
    mfi: "chart-ind-period-mfi", rvol: "chart-ind-period-rvol"
  };
  const colorIds = {
    ema9: "chart-ind-color-ema9", ema21: "chart-ind-color-ema21",
    ema55: "chart-ind-color-ema55", ema200: "chart-ind-color-ema200",
    bands: "chart-ind-color-bands", rsi: "chart-ind-color-rsi",
    rsiSmma: "chart-ind-color-rsi-smma"
  };
  const clone = value => JSON.parse(JSON.stringify(value));
  const validPeriod = value => Number.isInteger(value) && value >= 2 && value <= 500;
  const validColor = value => typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value);
  function readStoredSettings() {
    try {
      const raw = localStorage.getItem(SETTINGS_KEY);
      if (!raw) return clone(DEFAULTS);
      const parsed = JSON.parse(raw);
      if (!parsed || parsed.version !== 1 || !parsed.visibility || !parsed.periods || !parsed.colors) return clone(DEFAULTS);
      const next = clone(DEFAULTS);
      for (const key of Object.keys(next.visibility)) if (typeof parsed.visibility[key] === "boolean") next.visibility[key] = parsed.visibility[key];
      for (const key of Object.keys(next.periods)) if (validPeriod(parsed.periods[key])) next.periods[key] = parsed.periods[key];
      for (const key of Object.keys(next.colors)) if (validColor(parsed.colors[key])) next.colors[key] = parsed.colors[key];
      if (Number.isFinite(parsed.bandMultiplier) && parsed.bandMultiplier >= .5 && parsed.bandMultiplier <= 5) next.bandMultiplier = parsed.bandMultiplier;
      return next;
    } catch (_) {
      return clone(DEFAULTS);
    }
  }
  let settings = readStoredSettings();
  let lastDetail = null;
  let overlay = null;
  let renderGeneration = 0;

  function status(message) {
    const target = el("chart-indicator-status");
    if (target) target.textContent = message;
  }
  function saveSettings() {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
      return true;
    } catch (_) {
      status("Browser storage unavailable. Indicator changes are active for this session only.");
      return false;
    }
  }
  function syncControls() {
    for (const [key,id] of Object.entries(visibilityIds)) {
      const control = el(id);
      if (control) control.checked = settings.visibility[key];
    }
    for (const [key,id] of Object.entries(periodIds)) {
      const control = el(id);
      if (control) control.value = String(settings.periods[key]);
    }
    for (const [key,id] of Object.entries(colorIds)) {
      const control = el(id);
      if (control) control.value = settings.colors[key];
    }
    const multiplier = el("chart-ind-bands-multiplier");
    if (multiplier) multiplier.value = String(settings.bandMultiplier);
  }
  function collectControls() {
    const next = clone(settings);
    for (const [key,id] of Object.entries(visibilityIds)) {
      const control = el(id);
      if (control) next.visibility[key] = !!control.checked;
    }
    for (const [key,id] of Object.entries(periodIds)) {
      const control = el(id);
      if (!control) continue;
      const value = Number(control.value);
      if (!validPeriod(value)) {
        status("Invalid " + key + " period. Use a whole number from 2 to 500.");
        control.focus();
        return null;
      }
      next.periods[key] = value;
    }
    for (const [key,id] of Object.entries(colorIds)) {
      const control = el(id);
      if (!control) continue;
      if (!validColor(control.value)) {
        status("Invalid " + key + " color. Choose a six-digit hexadecimal color.");
        control.focus();
        return null;
      }
      next.colors[key] = control.value;
    }
    const multiplier = Number(el("chart-ind-bands-multiplier")?.value ?? next.bandMultiplier);
    if (!Number.isFinite(multiplier) || multiplier < .5 || multiplier > 5) {
      status("Bollinger multiplier must be between 0.5 and 5.");
      return null;
    }
    next.bandMultiplier = multiplier;
    if (next.periods.macdFast >= next.periods.macdSlow) {
      status("MACD fast period must be smaller than its slow period.");
      return null;
    }
    return next;
  }
  function applySettings() {
    const next = collectControls();
    if (!next) return;
    settings = next;
    saveSettings();
    status("Indicator settings applied. Research calculations only; no trade signals.");
    document.dispatchEvent(new CustomEvent("nepse-chart-redraw"));
    if (lastDetail) render(lastDetail);
  }
  function readLayouts() {
    try {
      const value = JSON.parse(localStorage.getItem(LAYOUTS_KEY) || "[]");
      return Array.isArray(value) ? value.filter(x => x && typeof x.id === "string" && typeof x.name === "string" && x.settings && x.settings.version === 1).slice(0,20) : [];
    } catch (_) {
      return [];
    }
  }
  function writeLayouts(items) {
    try { localStorage.setItem(LAYOUTS_KEY, JSON.stringify(items.slice(0,20))); return true; }
    catch (_) { status("Browser storage unavailable. Layout was not saved."); return false; }
  }
  function refreshLayoutList(selected) {
    const select = el("chart-layout-select");
    if (!select) return;
    select.replaceChildren();
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = "Choose saved layout";
    select.append(placeholder);
    for (const layout of readLayouts()) {
      const option = document.createElement("option");
      option.value = layout.id;
      option.textContent = layout.name;
      select.append(option);
    }
    if (selected) select.value = selected;
  }
  function layoutAction(action) {
    const layouts = readLayouts();
    const select = el("chart-layout-select");
    const id = select?.value || "";
    if (action === "save") {
      const name = (el("chart-layout-name")?.value || "").trim().slice(0,40);
      if (!name) { status("Enter a name for the saved layout."); return; }
      const next = layouts.filter(x => x.name.toLowerCase() !== name.toLowerCase());
      const item = {id: "layout-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2,8), name, settings: clone(settings), savedAt: new Date().toISOString()};
      next.unshift(item);
      if (writeLayouts(next)) { refreshLayoutList(item.id); status("Layout saved locally on this device."); }
      return;
    }
    const chosen = layouts.find(x => x.id === id);
    if (!chosen) { status("Select a saved layout first."); return; }
    if (action === "load") {
      settings = clone(chosen.settings);
      syncControls();
      saveSettings();
      document.dispatchEvent(new CustomEvent("nepse-chart-redraw"));
      if (lastDetail) render(lastDetail);
      status("Saved layout loaded.");
    } else if (action === "delete") {
      const next = layouts.filter(x => x.id !== id);
      if (writeLayouts(next)) { refreshLayoutList(); status("Saved layout deleted."); }
    }
  }
  function svgNode(parent, tag, attrs, text) {
    const node = document.createElementNS(NS, tag);
    for (const [key,value] of Object.entries(attrs || {})) node.setAttribute(key, String(value));
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }
  function ensureOverlay() {
    const chart = el("price-chart");
    if (!chart) return null;
    const stage = el("chart-drawing-stage") || chart.parentElement;
    if (!stage) return null;
    if (!overlay || overlay.parentElement !== stage) {
      overlay = document.createElementNS(NS, "svg");
      overlay.id = "chart-indicator-overlay";
      overlay.setAttribute("viewBox", "0 0 1000 440");
      overlay.setAttribute("preserveAspectRatio", "none");
      overlay.setAttribute("aria-hidden", "true");
      overlay.style.position = "absolute";
      overlay.style.inset = "0";
      overlay.style.width = "100%";
      overlay.style.height = "100%";
      overlay.style.pointerEvents = "none";
      overlay.style.zIndex = "2";
      stage.append(overlay);
    }
    return overlay;
  }
  function lastValue(values) {
    if (!Array.isArray(values)) return null;
    for (let i=values.length-1;i>=0;i--) if (Number.isFinite(values[i])) return values[i];
    return null;
  }
  function makePath(values, visibleRows, historyIndex, xAt, yAt) {
    let d = "", active = false;
    visibleRows.forEach((row,i) => {
      const index = historyIndex.get(row.date);
      const value = index === undefined ? null : values[index];
      if (!Number.isFinite(value)) { active = false; return; }
      const x = xAt(i), y = yAt(value);
      d += (active ? " L " : " M ") + x.toFixed(2) + " " + y.toFixed(2);
      active = true;
    });
    return d;
  }
  function drawPriceOverlay(detail, history, visible) {
    const target = ensureOverlay();
    if (!target) return;
    target.replaceChildren();
    if (!visible.length) return;
    const low = Math.min(...visible.map(r=>r.low)), high = Math.max(...visible.map(r=>r.high));
    const span = high-low || Math.max(1,high*.01), y = p => 310-(p-low)/span*290;
    const step = 920/visible.length, xAt = i => 10+step*(i+.5);
    const index = new Map(history.map((r,i)=>[r.date,i]));
    const path = (values,color,width=1.7,dash=null) => {
      const d=makePath(values,visible,index,xAt,y);
      if (d) svgNode(target,"path",{d,fill:"none",stroke:color,"stroke-width":width,"stroke-linejoin":"round","stroke-linecap":"round","pointer-events":"none",...(dash?{"stroke-dasharray":dash}:{})});
    };
    const close = history.map(r=>r.close);
    for (const key of ["ema9","ema21","ema55","ema200"]) if (settings.visibility[key]) {
      path(NepseIndicators.ema(close,settings.periods[key]),settings.colors[key],key==="ema200"?2.2:1.6);
    }
    if (settings.visibility.bands) {
      const b=NepseIndicators.bands(close,settings.periods.bands,settings.bandMultiplier);
      path(b.upper,settings.colors.bands,1.2,"5 4");
      path(b.middle,settings.colors.bands,1.0,"2 4");
      path(b.lower,settings.colors.bands,1.2,"5 4");
    }
    if (settings.visibility.supertrend) {
      const s=NepseIndicators.supertrend(history,10,3);
      path(s.line,settings.colors.supertrend,2);
    }
    if (settings.visibility.psar) {
      const s=NepseIndicators.psar(history);
      visible.forEach((row,i)=>{const j=index.get(row.date),v=j===undefined?null:s.line[j];if(Number.isFinite(v)&&v>=low&&v<=high)svgNode(target,"circle",{cx:xAt(i),cy:y(v),r:2.5,fill:settings.colors.psar});});
    }
    const markers=NepseIndicators.priceMarkers(detail.dailyRows || history,visible);
    if (markers) {
      const addMarker=(price,label,color,dash) => {
        if (!Number.isFinite(price)||price<low||price>high) return;
        svgNode(target,"line",{x1:10,x2:930,y1:y(price),y2:y(price),stroke:color,"stroke-width":1.2,"stroke-dasharray":dash});
        svgNode(target,"text",{x:16,y:y(price)-4,fill:color,"font-size":11},label+" "+price.toFixed(2));
      };
      addMarker(markers.previous?.close,"Previous close","#f0d78e","5 4");
      addMarker(markers.visible?.lastClose,"Last close","#45d6c5","2 3");
      const hi=markers.visible?.high,lo=markers.visible?.low;
      if (Number.isFinite(hi)) svgNode(target,"text",{x:780,y:Math.max(14,y(hi)-5),fill:"#f0d78e","font-size":11},"Visible high "+hi.toFixed(2));
      if (Number.isFinite(lo)) svgNode(target,"text",{x:780,y:Math.min(305,y(lo)+13),fill:"#f0d78e","font-size":11},"Visible low "+lo.toFixed(2));
    }
    const levels=NepseIndicators.structureLevels(history,3);
    for (const [name,item,color] of [["Support",levels.support,"#45d6a0"],["Resistance",levels.resistance,"#ef6874"]]) {
      if (item && Number.isFinite(item.price) && item.price>=low && item.price<=high) {
        svgNode(target,"line",{x1:10,x2:930,y1:y(item.price),y2:y(item.price),stroke:color,"stroke-width":1,"stroke-dasharray":"3 5"});
        svgNode(target,"text",{x:780,y:y(item.price)-4,fill:color,"font-size":10},name+" "+item.price.toFixed(2));
      }
    }
  }
  function drawSubchart(svg, visible, history, series, settingsForSeries) {
    if (!svg) return;
    svg.replaceChildren();
    if (!visible.length) return;
    const top=12,bottom=148,width=920,step=width/visible.length;
    const xAt=i=>40+step*(i+.5);
    const values=[];
    for (const item of series) {
      const index=new Map(history.map((r,i)=>[r.date,i]));
      visible.forEach(row=>{const j=index.get(row.date),v=j===undefined?null:item.values[j];if(Number.isFinite(v))values.push(v);});
    }
    if (!values.length) {
      svgNode(svg,"text",{x:40,y:82,fill:"#98a8bc","font-size":14},settingsForSeries.emptyText || "Insufficient observed history.");
      return;
    }
    const min=settingsForSeries.minValue ?? Math.min(...values),max=settingsForSeries.maxValue ?? Math.max(...values),span=max-min||1;
    const yAt=v=>bottom-(v-min)/span*(bottom-top);
    for (const mark of settingsForSeries.guides || []) {
      const yy=yAt(mark.value);
      svgNode(svg,"line",{x1:40,x2:970,y1:yy,y2:yy,stroke:"#526176","stroke-dasharray":"4 5","stroke-width":1});
      svgNode(svg,"text",{x:4,y:yy+4,fill:"#98a8bc","font-size":11},mark.label);
    }
    const index=new Map(history.map((r,i)=>[r.date,i]));
    for (const item of series) {
      const d=makePath(item.values,visible,index,xAt,yAt);
      if (d) svgNode(svg,"path",{d,fill:"none",stroke:item.color,"stroke-width":1.8,"stroke-linecap":"round","stroke-linejoin":"round"});
    }
  }
  function renderSummary(dailyRows) {
    const latest=dailyRows.at(-1),previous=dailyRows.at(-2),windowRows=dailyRows.slice(-252);
    if (!latest) return;
    const high=Math.max(...windowRows.map(r=>r.high)),low=Math.min(...windowRows.map(r=>r.low));
    const set=(id,value)=>{const node=el(id);if(node)node.textContent=value;};
    const f=value=>Number.isFinite(value)?value.toFixed(2):"UNKNOWN";
    set("chart-summary-date",latest.date);
    set("chart-summary-ohlc","O "+f(latest.open)+" · H "+f(latest.high)+" · L "+f(latest.low)+" · C "+f(latest.close));
    set("chart-summary-range",f(low)+" – "+f(high));
    set("chart-summary-prev-close",previous?f(previous.close):"UNKNOWN");
    set("chart-summary-last-close",f(latest.close));
    set("chart-summary-coverage",windowRows.length<252?"Partial observed history: "+windowRows.length+"/252 sessions":"Observed 252-session range");
  }
  function renderReadouts(history) {
    const close=history.map(r=>r.close),latest=values=>lastValue(values);
    const readout=(label,value)=>label+": "+(Number.isFinite(value)?value.toFixed(2):"INSUFFICIENT HISTORY");
    const rows=[
      readout("RSI "+settings.periods.rsi,latest(NepseIndicators.rsi(close,settings.periods.rsi))),
      readout("RSI SMMA "+settings.periods.rsiSmma,latest(NepseIndicators.smma(NepseIndicators.rsi(close,settings.periods.rsi),settings.periods.rsiSmma))),
      readout("EMA "+settings.periods.ema9,latest(NepseIndicators.ema(close,settings.periods.ema9))),
      readout("EMA "+settings.periods.ema21,latest(NepseIndicators.ema(close,settings.periods.ema21))),
      readout("EMA "+settings.periods.ema55,latest(NepseIndicators.ema(close,settings.periods.ema55))),
      readout("EMA "+settings.periods.ema200,latest(NepseIndicators.ema(close,settings.periods.ema200))),
      readout("ATR "+settings.periods.atr,latest(NepseIndicators.atr(history,settings.periods.atr))),
      readout("ADX "+settings.periods.adx,latest(NepseIndicators.adx(history,settings.periods.adx).adx)),
      readout("MFI "+settings.periods.mfi,latest(NepseIndicators.mfi(history,settings.periods.mfi))),
      readout("RVOL "+settings.periods.rvol,latest(NepseIndicators.rvol(history,settings.periods.rvol))),
      readout("OBV",latest(NepseIndicators.obv(history)))
    ];
    const target=el("chart-indicator-readouts");
    if(target) target.textContent=rows.join(" · ");
  }
  function render(detail) {
    const history=detail.historyRows || detail.rows || [];
    const visible=detail.rows || [];
    const daily=detail.dailyRows || history;
    if (!history.length || !visible.length) {
      const target=ensureOverlay();if(target)target.replaceChildren();
      const rsi=el("rsi-chart"),macd=el("macd-chart");if(rsi)rsi.replaceChildren();if(macd)macd.replaceChildren();
      status("Load a symbol with valid observed OHLCV history.");
      return;
    }
    renderSummary(daily);
    renderReadouts(history);
    drawPriceOverlay(detail,history,visible);
    const rsiSvg=el("rsi-chart"),macdSvg=el("macd-chart");
    if(rsiSvg)rsiSvg.hidden=!settings.visibility.rsi;
    if(macdSvg)macdSvg.hidden=!settings.visibility.macd;
    if(settings.visibility.rsi) {
      const rsi=NepseIndicators.rsi(history.map(r=>r.close),settings.periods.rsi);
      const smoothed=NepseIndicators.smma(rsi,settings.periods.rsiSmma);
      const series=[{values:rsi,color:settings.colors.rsi}];
      if(settings.visibility.rsiSmma)series.push({values:smoothed,color:settings.colors.rsiSmma});
      drawSubchart(rsiSvg,visible,history,series,{minValue:0,maxValue:100,guides:[{value:70,label:"70"},{value:50,label:"50"},{value:30,label:"30"}],emptyText:"RSI requires more completed observed bars."});
    } else if(rsiSvg) rsiSvg.replaceChildren();
    if(settings.visibility.macd) {
      const m=NepseIndicators.macd(history.map(r=>r.close),settings.periods.macdFast,settings.periods.macdSlow,settings.periods.macdSignal);
      drawSubchart(macdSvg,visible,history,[{values:m.line,color:"#6ea8fe"},{values:m.signal,color:"#f0d78e"}],{emptyText:"MACD requires more completed observed bars."});
    } else if(macdSvg) macdSvg.replaceChildren();
    const rsiReady=lastValue(NepseIndicators.rsi(history.map(r=>r.close),settings.periods.rsi))!==null;
    const smmaReady=lastValue(NepseIndicators.smma(NepseIndicators.rsi(history.map(r=>r.close),settings.periods.rsi),settings.periods.rsiSmma))!==null;
    status("Observed "+history.length+" "+detail.frame+" bars. "+(rsiReady?"RSI ready":"RSI warming up")+(settings.visibility.rsiSmma?"; "+(smmaReady?"SMMA ready":"SMMA warming up"):"")+" · indicators are descriptive, not recommendations.");
  }
  function schedule(detail) {
    lastDetail=detail;
    const token=++renderGeneration;
    const run=()=>{if(token===renderGeneration)try{render(detail);}catch(error){status("Indicator rendering unavailable: "+error.message);}};
    if(typeof requestAnimationFrame==="function")requestAnimationFrame(run);else run();
  }
  function initialize() {
    syncControls();
    refreshLayoutList();
    el("chart-ind-apply")?.addEventListener("click",applySettings);
    el("chart-ind-reset")?.addEventListener("click",()=>{settings=clone(DEFAULTS);syncControls();saveSettings();document.dispatchEvent(new CustomEvent("nepse-chart-redraw"));if(lastDetail)render(lastDetail);status("Default indicator settings restored.");});
    el("chart-layout-save")?.addEventListener("click",()=>layoutAction("save"));
    el("chart-layout-load")?.addEventListener("click",()=>layoutAction("load"));
    el("chart-layout-delete")?.addEventListener("click",()=>layoutAction("delete"));
    document.addEventListener("nepse-chart-data",event=>schedule(event.detail||{}));
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",initialize,{once:true});else initialize();
})();
