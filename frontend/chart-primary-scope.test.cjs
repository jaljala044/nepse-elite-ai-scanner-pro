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
        insertAdjacentElement() {},
    });
    return elements.get(id);
}
const events = [];
let responseRows = [], lastRequest = null;
const document = {
    getElementById: el,
    createElement: () => ({append(){},setAttribute(){},addEventListener(){}}),
    createElementNS: () => ({setAttribute(){}}),
    dispatchEvent(e) { events.push(e); },
};
el("chart-symbol").value = "AAA";
el("chart-frame").value = "daily";
el("chart-count").value = "100";
const history = {
    async fetchDaily(symbol, opts) {
        lastRequest = {symbol, ...opts};
        const rows = responseRows.filter(r => r.date >= "2015-01-01");
        return {status:rows.length?"RESEARCH_ONLY":"UNAVAILABLE",symbol,
            generation_id:opts.generation_id,release_id:opts.release_id,rows,
            restrictions:["pit_lifecycle_snapshot_only"],missing_session_count:0,
            withheld_by_reason:{},admitted_records:0,certified:false,
            production_promotion_allowed:false,reasons:rows.length?[]:["no_generation_rows"]};
    }
};
const context = {
    document, window:{Agent6History:history}, AbortSignal, AbortController,
    setTimeout, clearTimeout,
    CustomEvent: class { constructor(type, init) { this.type=type; this.detail=init.detail; }},
};
vm.runInNewContext(fs.readFileSync(__dirname+"/chart.js","utf8"),context);
el("chart-history-cutoff").value = "2026-12-05";
el("chart-history-generation").value = "gen-fixture";
el("chart-history-release").value = "rel-fixture";
const bar = date => ({date,open:10,high:12,low:9,close:11,volume:100,
    data_class:"research_candidate",eligibility_status:"RESEARCH_ONLY",
    price_basis:"raw",adjusted:false});
(async()=>{
    responseRows = ["2010-12-30","2012-05-10","2014-12-31","2015-01-01","2015-01-02","2015-02-01"].map(bar);
    await el("chart-load").listeners.click();
    assert.deepEqual(Array.from(events.at(-1).detail.rows,r=>r.date),
        ["2015-01-01","2015-01-02","2015-02-01"]);
    assert.equal(lastRequest.decision_cutoff,"2026-12-05");
    assert.equal(lastRequest.generation_id,"gen-fixture");
    assert.equal(lastRequest.release_id,"rel-fixture");
    assert.match(el("chart-status").textContent,/RESEARCH ONLY/);
    el("chart-frame").value = "monthly";
    el("chart-frame").listeners.change();
    assert.deepEqual(Array.from(events.at(-1).detail.rows,r=>r.date),["2015-01-02"]);
    assert.equal(events.at(-1).detail.rows[0].volume,200);
    el("chart-frame").value = "daily";
    responseRows = [bar("2010-12-30"),bar("2014-12-31")];
    await el("chart-load").listeners.click();
    assert.equal(events.at(-1).detail.rows.length,0);
    assert.match(el("chart-status").textContent,/no_generation_rows/);
    console.log("chart generation-bound PIT scope: passed");
})().catch(e=>{console.error(e);process.exitCode=1;});
