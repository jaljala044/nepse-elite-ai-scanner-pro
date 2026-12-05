"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
let body, calls=[];
const window={};
const context={window,AbortSignal,fetch:async(url,options)=>{
 calls.push({url,options});
 return {ok:true,status:200,json:async()=>body};
}};
vm.runInNewContext(fs.readFileSync(__dirname+"/agent6-history.js","utf8"),context);
const api=window.Agent6History;
const bar=(overrides={})=>({date:"2025-01-01",open:"10",high:"12",low:"9",close:"11",volume:"100",
 data_class:"research_candidate",eligibility_status:"RESEARCH_ONLY",price_basis:"raw",adjusted:false,
 provenance:{sha256:"fixture"},...overrides});
(async()=>{
 const missing=await api.fetchDaily("NABIL",{});
 assert.equal(missing.status,"UNAVAILABLE");
 assert.deepEqual(Array.from(missing.reasons),["missing_or_invalid_decision_cutoff"]);
 assert.equal(calls.length,0);
 body={symbol:"NABIL",generation_id:"gen-1",release_id:"rel-1",certified:false,
  production_promotion_allowed:false,restrictions:["lifecycle_restricted"],
  missing_sessions_in_range:["2025-01-02"],missing_session_count:1,
  withheld_by_reason:{restricted:2},rows:[bar(),bar({date:"2025-01-03",adjusted:true})]};
 const controller=new AbortController();
 const result=await api.fetchDaily("NABIL",{decision_cutoff:"2025-01-04",
  generation_id:"gen-1",release_id:"rel-1",signal:controller.signal});
 assert.equal(result.status,"RESEARCH_ONLY");
 assert.equal(result.generation_id,"gen-1");
 assert.equal(result.release_id,"rel-1");
 assert.equal(result.rows.length,1);
 assert.equal(result.rows[0].price_basis,"raw");
 assert.equal(result.missing_session_count,1);
 assert.deepEqual(Array.from(result.missing_sessions_in_observed_span),["2025-01-02"]);
 assert.equal(result.withheld_by_reason.restricted,2);
 assert.equal(result.admitted_records,0);
 assert.equal(result.certified,false);
 assert.equal(result.production_promotion_allowed,false);
 assert.match(calls[0].url,/decision_cutoff=2025-01-04/);
 assert.match(calls[0].url,/generation_id=gen-1/);
 assert.match(calls[0].url,/release_id=rel-1/);
 assert.equal(calls[0].options.signal,controller.signal);
 console.log("Agent6 history client: PIT identity, raw-only filtering and fail-closed checks passed");
})().catch(e=>{console.error(e);process.exitCode=1;});
