"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
assert.deepEqual(fs.readFileSync(__dirname+"/chart.js"),fs.readFileSync(__dirname+"/public-build/chart.js"),"chart source/build must remain byte-identical");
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
let responseRows = [], responseStatus = 200, payloadOverride = null;
const requests = [];
const document = {
    getElementById: el, createElementNS: () => ({setAttribute(){}}),
    listeners: {},
    addEventListener(type, fn) { this.listeners[type] = fn; },
    dispatchEvent(e) { events.push(e); this.listeners[e.type]?.(e); },
};
el("chart-symbol").value = "AAA";
el("chart-frame").value = "daily";
el("chart-count").value = "100";
const context = {
    document, AbortSignal, URL, URLSearchParams,
    CustomEvent: class { constructor(type, init) { this.type=type; this.detail=init.detail; }},
    fetch: async (url, options) => {
        requests.push({url, options});
        const cutoff = new URL(url, "http://localhost").searchParams.get("decision_cutoff");
        const body = payloadOverride || {
            symbol: "AAA", status: "RESEARCH_ONLY", data_class: "research_candidate",
            certified: false, admitted_records: 0, production_promotion_allowed: false,
            pit_bounded: true, decision_cutoff: cutoff,
            rows: responseRows.map(row => ({
                ...row,
                available_at: row.available_at ?? cutoff
            }))
        };
        return {ok: responseStatus >= 200 && responseStatus < 300, status: responseStatus,
            json: async () => body};
    },
};
vm.runInNewContext(fs.readFileSync(__dirname+"/chart.js","utf8"),context);
const bar = (date, extra={}) => ({
    date, open:"10", high:"12", low:"9", close:"11", volume:"100",
    price_basis:"raw", adjusted:false, data_class:"research_candidate",
    eligibility_status:"RESEARCH_ONLY", restriction_flags:[], ...extra
});
(async()=>{
    responseRows = ["2010-12-30","2012-05-10","2014-12-31","2015-01-01","2015-01-02","2015-02-01"].map(date=>bar(date));
    await el("chart-load").listeners.click();
    assert.deepEqual(Array.from(events.at(-1).detail.rows,r=>r.date),
        ["2015-01-01","2015-01-02","2015-02-01"]);
    assert.match(el("chart-status").textContent,/3 older rows withheld/);
    assert.match(requests.at(-1).url,/\/v1\/research\/historical\/AAA\?decision_cutoff=/);
    assert.equal(requests.at(-1).options.credentials,"same-origin");
    assert.equal(requests.at(-1).options.cache,"no-store");
    assert.equal(requests.at(-1).options.headers,undefined);
    assert.equal(new URL(requests.at(-1).url,"http://localhost").searchParams.get("decision_cutoff")!==null,true);
    assert.equal(typeof el("price-chart").onclick,"function");
    el("chart-frame").value = "monthly";
    el("chart-frame").listeners.change();
    assert.deepEqual(Array.from(events.at(-1).detail.rows,r=>r.date),["2015-01-02"]);
    assert.equal(events.at(-1).detail.rows[0].volume,200);
    document.dispatchEvent({type:"nepse:symbol-open",detail:{symbol:"BBB"}});
    assert.equal(events.at(-1).detail.rows.length,0);
    assert.equal(el("price-chart").onclick,null);
    assert.equal(el("price-chart").onpointermove,null);
    el("chart-symbol").value="AAA";
    el("chart-frame").value = "daily";
    responseRows = [bar("2010-12-30"),bar("2014-12-31")];
    await el("chart-load").listeners.click();
    assert.equal(events.at(-1).detail.rows.length,0);
    assert.match(el("chart-status").textContent,/No primary history/);
    responseRows = [bar("2025-01-01",{restriction_flags:["quarantined"]})];
    await el("chart-load").listeners.click();
    assert.match(el("chart-status").textContent,/No unrestricted point-in-time research observations/);
    responseRows = [bar("2025-02-30")];
    await el("chart-load").listeners.click();
    assert.match(el("chart-status").textContent,/No unrestricted point-in-time research observations/);
    responseRows = [bar("2025-01-01",{close:true})];
    await el("chart-load").listeners.click();
    assert.match(el("chart-status").textContent,/Invalid OHLCV number/);
    responseRows = [bar("2025-01-01",{available_at:"2999-01-01T00:00:00Z"})];
    await el("chart-load").listeners.click();
    assert.match(el("chart-status").textContent,/No unrestricted point-in-time research observations/);
    responseStatus=401;
    await el("chart-load").listeners.click();
    assert.match(el("chart-status").textContent,/AUTHENTICATION REQUIRED/);
    responseStatus=403;
    await el("chart-load").listeners.click();
    assert.match(el("chart-status").textContent,/ACCESS DENIED/);
    console.log("chart primary scope + authenticated PIT contract: passed");
})().catch(e=>{console.error(e);process.exitCode=1;});
