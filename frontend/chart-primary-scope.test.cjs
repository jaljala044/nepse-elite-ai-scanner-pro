"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const elements = new Map();
function el(id) {
    if (!elements.has(id)) elements.set(id, {
        value: "", textContent: "", checked: false, listeners: {},
        addEventListener(type, fn) { this.listeners[type] = fn; },
        replaceChildren() {}, append() {}, setAttribute() {},
    });
    return elements.get(id);
}
const events = [];
let responseRows = [];
const document = {
    getElementById: el, createElement: () => ({value:"",textContent:""}), createElementNS: () => ({setAttribute(){}}),
    listeners: {},
    addEventListener(type, fn) { this.listeners[type] = fn; },
    dispatchEvent(e) { events.push(e); this.listeners[e.type]?.(e); },
};
el("chart-symbol").value = "AAA";
el("chart-frame").value = "daily";
el("chart-count").value = "100";
el("chart-psar").checked = true; // Exercise fallback against a stale indicator library.
el("chart-price-markers").checked = true; // Optional markers must degrade without blocking history.
const context = {
    document, AbortSignal,
    CustomEvent: class { constructor(type, init) { this.type=type; this.detail=init.detail; }},
    NepseIndicators: {}, // Older cached API lacks priceMarkers and PSAR.
    fetch: async () => ({ok:true,json:async()=>({rows:responseRows})}),
};
vm.runInNewContext(fs.readFileSync(__dirname+"/chart.js","utf8"),context);
const bar = date => ({date,open:10,high:12,low:9,close:11,volume:100});
(async()=>{
    responseRows = ["2010-12-30","2012-05-10","2014-12-31","2015-01-01","2015-01-02","2015-02-01"].map(bar);
    await el("chart-load").listeners.click();
    assert.deepEqual(Array.from(events.at(-1).detail.rows,r=>r.date),
        ["2015-01-01","2015-01-02","2015-02-01"]);
    assert.match(el("chart-status").textContent,/3 older rows withheld/);
    assert.match(el("chart-price-marker-summary").textContent,/Price markers unavailable/);
    assert.match(el("chart-indicator-status").textContent,/Parabolic SAR unavailable/);
    assert.equal(typeof el("price-chart").onclick,"function");
    el("chart-frame").value = "monthly";
    el("chart-frame").listeners.change();
    assert.deepEqual(Array.from(events.at(-1).detail.rows,r=>r.date),["2015-01-02"]);
    assert.equal(events.at(-1).detail.rows[0].volume,200);
    document.dispatchEvent({type:"nepse:symbol-open",detail:{symbol:"BBB"}});
    assert.equal(events.at(-1).detail.rows.length,0);
    assert.equal(el("price-chart").onclick,null);
    assert.equal(el("price-chart").onpointermove,null);
    el("chart-frame").value = "daily";
    responseRows = [bar("2010-12-30"),bar("2014-12-31")];
    await el("chart-load").listeners.click();
    assert.equal(events.at(-1).detail.rows.length,0);
    assert.match(el("chart-status").textContent,/No primary history/);
    console.log("chart primary scope: passed");
})().catch(e=>{console.error(e);process.exitCode=1;});
