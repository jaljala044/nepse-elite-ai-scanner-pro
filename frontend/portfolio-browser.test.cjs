"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const { chromium } = require("playwright");
const root = path.join(__dirname, "public-build");
const accountScope = "a".repeat(64);
async function pendingEntry(page, scope=accountScope) {
  return page.evaluate(account => {
    const value=JSON.parse(sessionStorage.getItem("nepse.portfolio.pending-transaction.v1")||"null");
    return value?.entries?.[account] || null;
  },scope);
}
async function legacyPending(page) {
  return page.evaluate(()=>{
    const value=JSON.parse(sessionStorage.getItem("nepse.portfolio.pending-transaction.v1")||"null");
    return value?.legacy || (value?.key && value?.portfolio_id ? value : null);
  });
}
async function pendingStorageEmpty(page) {
  return page.evaluate(()=>{
    const value=JSON.parse(sessionStorage.getItem("nepse.portfolio.pending-transaction.v1")||"null");
    return !value || (value.version===2 && !value.legacy && Object.keys(value.entries||{}).length===0);
  });
}
const state = { accountScope, portfolios: [], archivedIds: [], transactions: [], preferences: [], alertRules: [], calls: [], requests: [], authDenied: false, authStatus: 401, holdNextTransactionResponse: false, pendingTransactionResponse: null, hideTransactionId: "", wrongReadbackFor: "", wrongTransactionPayloadFor: "", wrongPreferenceReadback: "", failPreferenceReadback: false, forceIdempotencyConflict: false, forceValidationReject: false, nextId: 1 };
const mime = { ".html":"text/html", ".js":"application/javascript", ".css":"text/css", ".mjs":"application/javascript", ".svg":"image/svg+xml" };
function send(res, status, value) {
  res.writeHead(status, { "Content-Type":"application/json", "Cache-Control":"private, no-store" });
  res.end(value === null ? "" : JSON.stringify(value));
}
function positionRows(id) {
  const rows = state.transactions.filter(t => t.portfolio_id === id);
  const symbols = [...new Set(rows.map(t => t.symbol))];
  return symbols.map(symbol => {
    const trades = rows.filter(t => t.symbol === symbol);
    let quantity = 0, cost = 0, realized = 0;
    for (const t of trades) {
      const q = Number(t.quantity), p = Number(t.price), fees = Number(t.fees);
      if (t.side === "BUY") { quantity += q; cost += q * p + fees; }
      else if (quantity > 0) { const avg = cost / quantity; realized += q * p - fees - avg * q; quantity -= q; cost = avg * quantity; }
    }
    return { symbol, quantity:String(quantity), average_cost:String(quantity ? cost/quantity : 0),
      cost_basis:String(cost), realized_pnl:String(realized), market_value:null,
      unrealized_pnl:null, valuation_status:"price_not_supplied",
      corporate_action_status:"not_adjusted_unless_verified_event_is_applied" };
  }).filter(p => Number(p.quantity) > 0);
}
const server = http.createServer((req,res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  const method = req.method;
  state.requests.push({method,path:url.pathname,search:url.search,queryKeys:[...url.searchParams.keys()]});
  // Starlette StaticFiles redirects the mount root to a trailing slash so
  // relative assets remain beneath /terminal rather than the site root.
  if (url.pathname === "/terminal") {
    res.writeHead(307, { "Location": "/terminal/" });
    return res.end();
  }
  if (url.pathname.startsWith("/v1/portfolios") && state.authDenied) return send(res,state.authStatus,{detail:"Authentication required"});
  if (url.pathname === "/health") return send(res,200,{status:"ok",mode:"research_only"});
  if (url.pathname === "/v1/research/readiness") return send(res,200,{mode:"research_only",candidate_equities:2,canonical_reviewed_rows:0,modules:{}});
  if (url.pathname === "/v1/market-health") return send(res,200,{status:"insufficient_evidence",market_health_score:null,regime:"unknown",decision_session:null,missing_components:["trend"]});
  if (url.pathname === "/v1/symbols") return send(res,200,{symbols:["CFCL","NABIL"]});
  if (url.pathname === "/v1/portfolios" && method === "GET") return send(res,200,{account_scope:state.accountScope,portfolios:state.portfolios});
  const recoveryMatch = url.pathname.match(/^\/v1\/portfolios\/transactions\/idempotency\/([^/]+)(\/ledger)?$/);
  const queryRecovery = url.pathname === "/v1/portfolios/transactions/idempotency"
    || url.pathname === "/v1/portfolios/transactions/idempotency-ledger";
  const bodyRecovery = url.pathname === "/v1/portfolios/transactions/reconcile"
    || url.pathname === "/v1/portfolios/transactions/reconcile-ledger";
  if (bodyRecovery && method === "POST") {
    let body="";req.on("data",c=>body+=c);req.on("end",()=>{
      const data=JSON.parse(body),found=state.transactions.find(item=>item.idempotency_key===data.idempotency_key);
      if (!found) return send(res,404,{detail:"Transaction not found"});
      if (url.pathname.endsWith("reconcile-ledger")) return send(res,200,{
        transaction:found,portfolio_id:found.portfolio_id,
        archived:state.archivedIds.includes(found.portfolio_id),
        transactions:state.transactions.filter(item=>item.portfolio_id===found.portfolio_id)
      });
      return send(res,200,found);
    });return;
  }
  if ((recoveryMatch || queryRecovery) && method === "GET") {
    const key = recoveryMatch ? decodeURIComponent(recoveryMatch[1]) : url.searchParams.get("idempotency_key");
    const isLedger = recoveryMatch?.[2] === "/ledger"
      || url.pathname === "/v1/portfolios/transactions/idempotency-ledger";
    const found = state.transactions.find(item => item.idempotency_key === key);
    if (!found) return send(res,404,{detail:"Transaction not found"});
    if (isLedger) return send(res,200,{
      transaction:found, portfolio_id:found.portfolio_id,
      archived:state.archivedIds.includes(found.portfolio_id),
      transactions:state.transactions.filter(item=>item.portfolio_id===found.portfolio_id)
    });
    return send(res,200,found);
  }
  if (url.pathname === "/v1/portfolios" && method === "POST") {
    let body="";req.on("data",c=>body+=c);req.on("end",()=>{const data=JSON.parse(body);state.calls.push({method,path:url.pathname,data});const p={id:"p"+state.nextId++,name:data.name};state.portfolios.push(p);send(res,201,p);});return;
  }
  const parts=url.pathname.split("/").filter(Boolean);
  if (parts[0] === "v1" && parts[1] === "portfolios" && parts[2]) {
    const id=parts[2], p=state.portfolios.find(x=>x.id===id);
    if (!p) return send(res,404,{detail:"Portfolio not found"});
    if (parts.length===3 && method==="GET") return send(res,200,p);
    if (parts.length===3 && method==="PATCH") {
      let body="";req.on("data",c=>body+=c);req.on("end",()=>{const data=JSON.parse(body);state.calls.push({method,path:url.pathname,data});p.name=data.name;send(res,200,p);});return;
    }
    if (parts.length===3 && method==="DELETE") {
      state.calls.push({method,path:url.pathname});
      state.portfolios=state.portfolios.filter(x=>x.id!==id);
      if (!state.archivedIds.includes(id)) state.archivedIds.push(id);
      return send(res,204,null);
    }
    if (parts[3]==="positions" && method==="GET") return send(res,200,{portfolio_id:id,positions:positionRows(id),valuation_note:"Market value and unrealized P&L remain UNKNOWN until eligible timestamped prices are connected."});
    if (parts[3]==="transactions" && method==="GET") return send(res,200,{portfolio_id:state.wrongReadbackFor===id?"wrong-portfolio":id,transactions:state.transactions.filter(x=>x.portfolio_id===id && x.id!==state.hideTransactionId).map(x=>state.wrongTransactionPayloadFor===id?{...x,price:"999"}:x)});
    if (parts[3]==="transactions" && method==="POST") {
      let body="";req.on("data",c=>body+=c);req.on("end",()=>{const data=JSON.parse(body);state.calls.push({method,path:url.pathname,data});if(state.forceValidationReject)return send(res,422,{detail:"sell quantity exceeds available shares"});if(state.forceIdempotencyConflict)return send(res,422,{detail:"idempotency_key already used for a different transaction"});const tx={...data,id:"tx"+(state.transactions.length+1),portfolio_id:id,created_at:"2026-12-16T10:00:00Z"};state.transactions.push(tx);if(state.holdNextTransactionResponse){state.holdNextTransactionResponse=false;state.pendingTransactionResponse=()=>{res.destroy();state.pendingTransactionResponse=null;};return;}send(res,201,tx);});return;
    }
    if (parts[3]==="alerts" && parts.length===4 && method==="GET") {
      return send(res,200,{portfolio_id:id,rules:state.alertRules.filter(x=>x.portfolio_id===id),
        evaluation_status:"disabled_until_verified_market_feed",notification_delivery_enabled:false});
    }
    if (parts[3]==="alerts" && parts.length===4 && method==="POST") {
      let body="";req.on("data",chunk=>body+=chunk);req.on("end",()=>{
        const data=JSON.parse(body);state.calls.push({method,path:url.pathname,data});
        const rule={...data,id:"rule"+(state.alertRules.length+1),portfolio_id:id,
          created_at:"2026-12-19T00:00:00Z",updated_at:"2026-12-19T00:00:00Z"};
        state.alertRules.push(rule);
        send(res,201,{...rule,evaluation_status:"disabled_until_verified_market_feed",notification_delivery_enabled:false});
      });return;
    }
    if (parts[3]==="alerts" && parts.length===5 && method==="PATCH") {
      let body="";req.on("data",chunk=>body+=chunk);req.on("end",()=>{
        const data=JSON.parse(body);state.calls.push({method,path:url.pathname,data});
        const rule=state.alertRules.find(x=>x.id===parts[4]&&x.portfolio_id===id);
        if(!rule)return send(res,404,{detail:"Alert rule not found"});
        rule.enabled=data.enabled;send(res,200,rule);
      });return;
    }
    if (parts[3]==="alerts" && parts.length===5 && method==="DELETE") {
      state.calls.push({method,path:url.pathname});
      state.alertRules=state.alertRules.filter(x=>!(x.id===parts[4]&&x.portfolio_id===id));
      return send(res,204,null);
    }
    if (parts[3]==="preferences" && parts.length===4 && method==="GET") {
      if (state.failPreferenceReadback) return send(res,503,{detail:"preferences temporarily unavailable"});
      return send(res,200,{portfolio_id:id,preferences:state.preferences.filter(x=>x.portfolio_id===id).map(x=>state.wrongPreferenceReadback===id?{...x,horizon:"short_term",risk_preference:"capital_protection"}:x)});
    }
    if (parts[3]==="preferences" && parts.length===5 && method==="PUT") {
      let body="";req.on("data",c=>body+=c);req.on("end",()=>{const data=JSON.parse(body);state.calls.push({method,path:url.pathname,data});const item={symbol:parts[4],...data,portfolio_id:id,updated_at:"2026-12-16T10:00:00Z"};state.preferences=state.preferences.filter(x=>!(x.portfolio_id===id&&x.symbol===item.symbol)).concat(item);send(res,200,item);});return;
    }
  }
  if (url.pathname.startsWith("/terminal/") || url.pathname === "/terminal") {
    const relative=url.pathname==="/terminal"||url.pathname==="/terminal/"?"index.html":decodeURIComponent(url.pathname.slice("/terminal/".length));
    const file=path.resolve(root,relative);
    if (!file.startsWith(root+path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {res.writeHead(404);return res.end("Not found");}
    res.writeHead(200,{"Content-Type":mime[path.extname(file)]||"application/octet-stream"});return fs.createReadStream(file).pipe(res);
  }
  res.writeHead(404);res.end("Not found");
});
async function main() {
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const browser=await chromium.launch({headless:true});
  try {
    const context=await browser.newContext({viewport:{width:1280,height:900}});
    const page=await context.newPage(), errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.addInitScript(()=>{
      window.confirm=()=>true;
      const originalSetItem=Storage.prototype.setItem;
      Storage.prototype.setItem=function(key,value){
        if(key==="nepse.portfolio.pending-transaction.v1"&&window.__failPendingTransactionStorage)
          throw new DOMException("Storage disabled for regression","QuotaExceededError");
        return originalSetItem.call(this,key,value);
      };
    });
    const base="http://127.0.0.1:"+server.address().port;
    await page.goto(base+"/terminal");
    await page.locator("#portfolio-status").waitFor();
    await page.locator("#portfolio-create-name").fill("Long-term holdings");
    await page.locator("#portfolio-create-form button[type=submit]").click();
    try {
      await page.waitForFunction(()=>document.querySelector("#portfolio-name").textContent==="Long-term holdings",{timeout:8000});
    } catch (cause) {
      const ui=await page.evaluate(()=>({
        portfolio:document.querySelector("#portfolio-name")?.textContent,
        status:document.querySelector("#portfolio-status")?.textContent,
        formStatus:document.querySelector("#portfolio-form-status")?.textContent,
        managementHidden:document.querySelector("#portfolio-management")?.hidden
      }));
      throw new Error("Portfolio create workflow did not render: "+JSON.stringify({ui,calls:state.calls,requests:state.requests,errors}),{cause});
    }
    assert.equal(state.calls.filter(x=>x.method==="POST"&&x.path==="/v1/portfolios").length,1);

    await page.locator("#portfolio-rename-name").fill("Core portfolio");
    await page.locator("#portfolio-rename-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-name").textContent==="Core portfolio");
    assert.ok(state.calls.some(x=>x.method==="PATCH"&&x.data.name==="Core portfolio"));

    await page.locator("#portfolio-tx-symbol").fill("cfcl");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("2500");
    await page.locator("#portfolio-tx-price").fill("593");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-transactions").textContent.includes("CFCL"));
    const tx=state.calls.find(x=>x.method==="POST"&&x.path.endsWith("/transactions"));
    assert.equal(tx.data.quantity,"2500");assert.equal(tx.data.price,"593");
    assert.equal(tx.data.symbol,"CFCL");assert.ok(tx.data.idempotency_key);
    assert.match(await page.locator("#portfolio-positions").textContent(),/CFCL/);
    assert.match(await page.locator("#portfolio-positions").textContent(),/UNKNOWN/);
    const concentrationText = await page.locator("#portfolio-concentration").textContent();
    assert.ok(concentrationText.includes("Largest holding: CFCL (100.00%)"));
    assert.ok(concentrationText.includes("HHI): 10,000 / 10,000"));
    assert.ok(concentrationText.includes("Effective number of equally sized holdings: 1.00"));
    assert.doesNotMatch(concentrationText,/market value|risk score/i);

    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.locator("#portfolio-alert-form").isVisible(), true,
      "alert form should remain visible on mobile");
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth),false,
      "alert workflow must not create horizontal overflow on mobile");
    await page.setViewportSize({width:1280,height:900});
    const touchState = () => page.locator('#portfolio-alert-direction option[value="touch"]')
      .evaluate(el => ({ hidden: el.hidden, disabled: el.disabled }));
    await page.locator("#portfolio-alert-type").selectOption("indicator_cross");
    assert.deepEqual(await touchState(), { hidden: true, disabled: true },
      "Touch must be unavailable for indicator-cross rules");
    await page.locator("#portfolio-alert-type").selectOption("level_touch");
    assert.deepEqual(await touchState(), { hidden: false, disabled: false },
      "Touch must remain available for level-touch rules");
    await page.locator("#portfolio-alert-type").selectOption("price_above");
    await page.locator("#portfolio-alert-symbol").fill("CFCL");
    await page.locator("#portfolio-alert-type").selectOption("price_above");
    await page.locator("#portfolio-alert-threshold").fill("600");
    await page.locator("#portfolio-alert-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-alert-rules").textContent.includes("CFCL"));
    const alertCreate=state.calls.find(x=>x.method==="POST"&&x.path.endsWith("/alerts"));
    const {idempotency_key:alertCreateKey,...alertCreatePayload}=alertCreate.data;
    assert.deepEqual(alertCreatePayload,{symbol:"CFCL",rule_type:"price_above",config:{threshold:"600"},enabled:false});
    assert.match(alertCreateKey,/^[0-9a-f]{64}$/,"alert create must carry a stable retry identity");
    assert.match(await page.locator("#portfolio-alert-rules").textContent(),/Evaluation disabled; notifications disabled/);
    await page.locator("#portfolio-alert-rules input[type=checkbox]").check();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Alert rule preference saved"));
    assert.ok(state.calls.some(x=>x.method==="PATCH"&&x.path.endsWith("/alerts/rule1")&&x.data.enabled===true));
    await page.locator("#portfolio-alert-rules button").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-alert-rules").textContent.includes("No alert rules configured"));
    assert.ok(state.calls.some(x=>x.method==="DELETE"&&x.path.endsWith("/alerts/rule1")));
    await page.locator("#portfolio-breakeven-symbol").selectOption("CFCL");
    await page.waitForFunction(()=>document.querySelector("#portfolio-breakeven-result").textContent.includes("NPR 593.00"));
    await page.locator("#portfolio-sell-fee-bps").fill("1");
    await page.locator("#portfolio-sell-tax-bps").fill("5");
    await page.waitForFunction(()=>document.querySelector("#portfolio-breakeven-result").textContent.includes("NPR 630.86"));
    await page.locator("#portfolio-sell-fee-bps").fill("100");
    await page.waitForFunction(()=>document.querySelector("#portfolio-breakeven-result").textContent.includes("Scenario unavailable"));
    await page.locator("#portfolio-sell-fee-bps").fill("0");
    await page.locator("#portfolio-sell-tax-bps").fill("0");


    // If the browser cannot durably retain the retry identity, fail closed
    // before sending a transaction POST.
    const postsBeforeStorageFailure = state.calls.filter(x=>x.method==="POST"&&x.path.endsWith("/transactions")).length;
    await page.evaluate(()=>{window.__failPendingTransactionStorage=true;});
    await page.locator("#portfolio-tx-symbol").fill("NLICP");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("1");
    await page.locator("#portfolio-tx-price").fill("100");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("transaction was not sent"));
    assert.equal(state.calls.filter(x=>x.method==="POST"&&x.path.endsWith("/transactions")).length,postsBeforeStorageFailure);
    assert.equal(state.transactions.filter(x=>x.symbol==="NLICP").length,0);
    await page.locator("#portfolio-transaction-form button[type=reset]").click();
    assert.equal(await page.locator("#portfolio-tx-symbol").inputValue(),"");
    await page.locator("#portfolio-tx-symbol").fill("NLICP");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("1");
    await page.locator("#portfolio-tx-price").fill("100");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    await page.evaluate(()=>{window.__failPendingTransactionStorage=false;});
    state.forceValidationReject = true;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("sell quantity exceeds available shares"));
    assert.equal(await pendingStorageEmpty(page),true,
      "a definitively rejected first attempt must not strand a new retry identity");
    assert.equal(await page.locator("#portfolio-tx-symbol").inputValue(),"NLICP",
      "a rejected first attempt must preserve editable transaction details");
    state.forceValidationReject = false;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-transactions").textContent.includes("NLICP"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NLICP").length,1);

    // Simulate a committed POST whose response is lost, then reload.
    await page.locator("#portfolio-tx-symbol").fill("NABIL");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("10");
    await page.locator("#portfolio-tx-price").fill("500");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    // Commit the write on the mock server, then deliberately drop its
    // acknowledgement in the browser so the client must recover by key.
    await page.evaluate(() => {
      const nativeFetch = window.fetch.bind(window);
      window.__loseNextPortfolioResponse = true;
      window.fetch = async (...args) => {
        const response = await nativeFetch(...args);
        if (window.__loseNextPortfolioResponse && args[1]?.method === "POST"
            && String(args[0]).includes("/transactions")) {
          window.__loseNextPortfolioResponse = false;
          throw new TypeError("Failed to fetch");
        }
        return response;
      };
    });
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>!document.querySelector("#portfolio-transaction-form button[type=submit]").disabled
      && document.querySelector("#portfolio-form-status").textContent.includes("Could not record transaction"));
    const committedBeforeReload = state.transactions.filter(x=>x.symbol==="NABIL").length;
    assert.equal(committedBeforeReload,1);
    const pendingEnvelope = await pendingEntry(page);
    assert.ok(pendingEnvelope && pendingEnvelope.key && pendingEnvelope.portfolio_id);
    assert.equal(Object.keys(pendingEnvelope).sort().join(","),"account_scope,key,portfolio_id");
    // The server committed but the browser received no acknowledgement.
    const retainedAfterLostResponse = await pendingEntry(page);
    assert.equal(retainedAfterLostResponse.key,pendingEnvelope.key);
    assert.equal(retainedAfterLostResponse.portfolio_id,pendingEnvelope.portfolio_id);
    // A changed payload with the same key is a definite idempotency conflict,
    // but the earlier committed transaction must still be recoverable.
    await page.locator("#portfolio-tx-quantity").fill("11");
    state.forceIdempotencyConflict = true;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("belongs to a committed transaction"));
    const retainedAfterConflict = await pendingEntry(page);
    assert.equal(retainedAfterConflict.key,pendingEnvelope.key);
    state.forceIdempotencyConflict = false;
    state.forceValidationReject = true;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("sell quantity exceeds available shares"));
    assert.equal((await pendingEntry(page)).key,pendingEnvelope.key);
    state.forceValidationReject = false;
    // A fresh key that collides with an existing owner key must not be
    // retired on 422; keep it for body-based reconciliation.
    const collisionPortfolio = await page.evaluate(async () => {
      const response = await fetch("/v1/portfolios", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({name:"Idempotency collision recovery"})
      });
      return response.json();
    });
    const collisionPage = await context.newPage();
    await collisionPage.goto(base+"/terminal/");
    await collisionPage.waitForFunction(id=>Array.from(document.querySelector("#portfolio-select").options).some(o=>o.value===id),collisionPortfolio.id);
    await collisionPage.locator("#portfolio-select").selectOption(collisionPortfolio.id);
    await collisionPage.locator("#portfolio-tx-symbol").fill("NICA");
    await collisionPage.locator("#portfolio-tx-side").selectOption("BUY");
    await collisionPage.locator("#portfolio-tx-quantity").fill("2");
    await collisionPage.locator("#portfolio-tx-price").fill("100");
    await collisionPage.locator("#portfolio-tx-date").fill("2026-12-15");
    const beforeCollisionTransactions=state.transactions.length;
    const collisionRequestStart=state.requests.length;
    state.forceIdempotencyConflict=true;
    await collisionPage.locator("#portfolio-transaction-form button[type=submit]").click();
    await collisionPage.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("already belongs to a committed transaction"));
    const collisionPending=await pendingEntry(collisionPage);
    assert.ok(collisionPending&&collisionPending.key&&collisionPending.portfolio_id===collisionPortfolio.id);
    assert.equal(state.transactions.length,beforeCollisionTransactions);
    assert.equal(state.requests.slice(collisionRequestStart).some(x=>x.queryKeys.includes("idempotency_key")),false);
    state.forceIdempotencyConflict=false;
    const collisionArchiveStatus=await page.evaluate(async id=>{
      const response=await fetch("/v1/portfolios/"+encodeURIComponent(id),{method:"DELETE"});
      return response.status;
    },collisionPortfolio.id);
    assert.equal(collisionArchiveStatus,204);
    await collisionPage.close();
    await page.locator("#portfolio-alert-symbol").fill("CFCL");
    await page.locator("#portfolio-alert-type").selectOption("price_below");
    await page.locator("#portfolio-alert-threshold").fill("500");
    await page.locator("#portfolio-alert-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-alert-rules").textContent.includes("CFCL"));
    assert.match(await page.locator("#portfolio-alert-rules").textContent(),/CFCL/);
    state.authDenied = true;
    state.authStatus = 401;
    // Authentication loss is a forced privacy boundary: clear entered private
    // fields while retaining the retry identity for the next authenticated session.
    await page.locator("#portfolio-rename-name").fill("Private draft must be cleared");
    await page.locator("#portfolio-rename-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-status").textContent.includes("Private session unavailable"));
    assert.equal(await page.locator("#portfolio-tx-symbol").inputValue(),"");
    assert.equal(await page.locator("#portfolio-tx-quantity").inputValue(),"");
    assert.equal((await page.locator("#portfolio-alert-rules").textContent()).trim(),"",
      "alert rules must be cleared when authentication is lost");
    const retainedAfterMutation401 = await pendingEntry(page);
    assert.equal(retainedAfterMutation401.key,pendingEnvelope.key);
    await page.reload();
    await page.waitForFunction(()=>document.querySelector("#portfolio-status").textContent.includes("Private session unavailable"));
    const retainedAfter401 = await pendingEntry(page);
    assert.equal(retainedAfter401.key,pendingEnvelope.key);
    state.authDenied = false;
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Recovered and verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NABIL").length,1);
    assert.equal(await pendingStorageEmpty(page),true);

    // A 201 acknowledgement is not success until the exact transaction is visible in ledger readback.
    await page.locator("#portfolio-tx-symbol").fill("NICA");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("3");
    await page.locator("#portfolio-tx-price").fill("200");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    state.hideTransactionId = "tx" + (state.transactions.length + 1);
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("exact ledger readback is not verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NICA").length,1);
    assert.ok(await pendingEntry(page));
    assert.doesNotMatch(await page.locator("#portfolio-form-status").textContent(),/Transaction recorded and verified/);
    state.hideTransactionId = "";
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Recovered and verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NICA").length,1);

    // A recovered unchanged draft must be cleared before a fresh key can be
    // generated; otherwise the same BUY could be appended a second time.
    await page.locator("#portfolio-tx-symbol").fill("RECOV");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("4");
    await page.locator("#portfolio-tx-price").fill("250");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    await page.evaluate(()=>{
      if (!window.__portfolioLossHookInstalled) {
        const nativeFetch = window.fetch.bind(window);
        window.fetch = async (...args) => {
          const response = await nativeFetch(...args);
          if (window.__loseNextPortfolioResponse && args[1]?.method === "POST"
              && String(args[0]).includes("/transactions")) {
            window.__loseNextPortfolioResponse = false;
            throw new TypeError("Failed to fetch");
          }
          return response;
        };
        window.__portfolioLossHookInstalled = true;
      }
      window.__loseNextPortfolioResponse = true;
    });
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Could not record transaction"));
    assert.equal(state.transactions.filter(x=>x.symbol==="RECOV").length,1);
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Recovered and verified"));
    assert.equal(await page.locator("#portfolio-tx-symbol").inputValue(),"");
    assert.equal(await page.locator("#portfolio-tx-quantity").inputValue(),"");
    assert.equal(state.transactions.filter(x=>x.symbol==="RECOV").length,1);

    // A verified ledger write must release its retry identity even when an
    // unrelated preferences read fails during subsequent view hydration.
    await page.locator("#portfolio-tx-symbol").fill("NOHYDRATE");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("2");
    await page.locator("#portfolio-tx-price").fill("300");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    await page.evaluate(()=>{
      if (!window.__portfolioLossHookInstalled) {
        const nativeFetch = window.fetch.bind(window);
        window.fetch = async (...args) => {
          const response = await nativeFetch(...args);
          if (window.__loseNextPortfolioResponse && args[1]?.method === "POST"
              && String(args[0]).includes("/transactions")) {
            window.__loseNextPortfolioResponse = false;
            throw new TypeError("Failed to fetch");
          }
          return response;
        };
        window.__portfolioLossHookInstalled = true;
      }
      window.__loseNextPortfolioResponse = true;
    });
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Could not record transaction"));
    state.failPreferenceReadback = true;
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Portfolio view hydration is unavailable"));
    assert.equal(await page.evaluate(()=>sessionStorage.getItem("nepse.portfolio.pending-transaction.v1")),null);
    assert.equal(state.transactions.filter(x=>x.symbol==="NOHYDRATE").length,1);
    state.failPreferenceReadback = false;
    await page.locator("#portfolio-refresh").click();

    // A response carrying the wrong portfolio identity must not satisfy readback.
    await page.locator("#portfolio-tx-symbol").fill("NLIC");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("2");
    await page.locator("#portfolio-tx-price").fill("700");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    state.wrongReadbackFor = "p1";
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("exact ledger readback is not verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NLIC").length,1);
    state.wrongReadbackFor = "";
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Recovered and verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NLIC").length,1);

    // A matching transaction ID is insufficient if the ledger fields differ.
    await page.locator("#portfolio-tx-symbol").fill("NIBL");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("2");
    await page.locator("#portfolio-tx-price").fill("700");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    state.wrongTransactionPayloadFor = "p1";
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("exact ledger readback is not verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NIBL").length,1);
    state.wrongTransactionPayloadFor = "";
    // Recovery must preserve a newer editable draft, even on the same portfolio.
    await page.locator("#portfolio-tx-symbol").fill("NEW DRAFT");
    await page.locator("#portfolio-tx-quantity").fill("17");
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Recovered and verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NIBL").length,1);
    assert.equal(await page.locator("#portfolio-tx-symbol").inputValue(),"NEW DRAFT");
    assert.equal(await page.locator("#portfolio-tx-quantity").inputValue(),"17");
    assert.equal(await page.evaluate(()=>sessionStorage.getItem("nepse.portfolio.pending-transaction.v1")),null);
    await page.locator("#portfolio-transaction-form button[type=reset]").click();

    // Drafts remain bound to the portfolio selected when editing began.
    const secondPortfolio = await page.evaluate(async () => {
      const response = await fetch("/v1/portfolios", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({name:"Second portfolio"})
      });
      return response.json();
    });
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(id=>Array.from(document.querySelector("#portfolio-select").options).some(option=>option.value===id),secondPortfolio.id);
    await page.locator("#portfolio-select").selectOption(secondPortfolio.id);
    await page.locator("#portfolio-tx-symbol").fill("NICA");
    await page.locator("#portfolio-select").selectOption("p1");
    const beforeWrongTarget = state.transactions.length;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("selection changed"));
    assert.equal(state.transactions.length,beforeWrongTarget);
    await page.locator("#portfolio-transaction-form button[type=reset]").click();

    await page.locator("#portfolio-select").selectOption(secondPortfolio.id);
    await page.locator("#portfolio-pref-symbol").fill("NICA");
    await page.locator("#portfolio-select").selectOption("p1");
    await page.locator("#portfolio-preference-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("selection changed"));
    assert.equal(state.preferences.length,0);
    await page.locator("#portfolio-preference-form button[type=reset]").click();
    await page.locator("#portfolio-select").selectOption("p1");

    await page.locator("#portfolio-pref-symbol").fill("CFCL");
    await page.locator("#portfolio-pref-horizon").selectOption("one_to_three_months");
    await page.locator("#portfolio-pref-risk").selectOption("aggressive_growth");
    state.wrongPreferenceReadback = "p1";
    await page.locator("#portfolio-preference-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("exact portfolio readback is not yet verified"));
    assert.doesNotMatch(await page.locator("#portfolio-form-status").textContent(),/preferences saved and verified/i);
    state.wrongPreferenceReadback = "";
    await page.locator("#portfolio-preference-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("preferences saved and verified"));
    assert.ok(state.calls.some(x=>x.method==="PUT"&&x.path.endsWith("/preferences/CFCL")));

    const beforeInvalid=state.transactions.length;
    await page.locator("#portfolio-tx-quantity").fill("0");
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Check the symbol"));
    assert.equal(state.transactions.length,beforeInvalid);

    // A mutation denial must clear previously rendered private data too;
    // protecting only GET refreshes leaves stale holdings visible after expiry.
    state.authDenied=true;
    state.authStatus=403;
    await page.locator("#portfolio-rename-name").fill("Must not remain visible");
    await page.locator("#portfolio-rename-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-status").textContent.includes("Private session unavailable"));
    assert.equal(await page.locator("#portfolio-name").textContent(),"No portfolio selected");
    assert.equal(await page.locator("#portfolio-positions").textContent(),"");
    assert.equal(await page.locator("#portfolio-transactions").textContent(),"");
    assert.equal(await page.locator("#portfolio-management").isHidden(),true);
    assert.equal(await page.locator("#portfolio-transaction-form").isHidden(),true);
    assert.equal(await page.locator("#portfolio-rename-name").inputValue(),"");
    assert.equal(await page.locator("#portfolio-tx-symbol").inputValue(),"");

    state.authDenied=false;
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-name").textContent==="Core portfolio");

    // A normal 401 on the next read must clear the view through the same path.
    state.authDenied=true;
    state.authStatus=401;
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-status").textContent.includes("Private session unavailable"));
    assert.equal(await page.locator("#portfolio-positions").textContent(),"");
    state.authDenied=false;
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-name").textContent==="Core portfolio");

    // If sessionStorage cannot persist the opaque retry identity, fail
    // closed before sending any transaction POST.
    await page.evaluate(() => {
      const original = Storage.prototype.setItem;
      window.__nativeStorageSetItem = original;
      Storage.prototype.setItem = function(key, value) {
        if (key === "nepse.portfolio.pending-transaction.v1") {
          throw new DOMException("storage blocked for regression", "QuotaExceededError");
        }
        return original.call(this, key, value);
      };
    });
    await page.locator("#portfolio-tx-symbol").fill("NICA");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("1");
    await page.locator("#portfolio-tx-price").fill("100");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    const transactionPostsBeforeStorageFailure = state.calls.filter(x =>
      x.method === "POST" && /\/transactions$/.test(x.path)
    ).length;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(() => document.querySelector("#portfolio-form-status").textContent.includes("transaction was not sent"));
    assert.equal(state.calls.filter(x =>
      x.method === "POST" && /\/transactions$/.test(x.path)
    ).length, transactionPostsBeforeStorageFailure);
    await page.evaluate(() => { Storage.prototype.setItem = window.__nativeStorageSetItem; delete window.__nativeStorageSetItem; });

    // Corrupt pending metadata must not be treated as if no transaction were
    // pending; block new writes until the recovery state is explicitly cleared.
    await page.evaluate(() => sessionStorage.setItem("nepse.portfolio.pending-transaction.v1", "{"));
    await page.reload();
    await page.waitForFunction(() => document.querySelector("#portfolio-form-status").textContent.includes("pending transaction key is unreadable"));
    await page.locator("#portfolio-tx-symbol").fill("NICA");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("1");
    await page.locator("#portfolio-tx-price").fill("100");
    const transactionPostsBeforeMalformedKey = state.calls.filter(x =>
      x.method === "POST" && /\/transactions$/.test(x.path)
    ).length;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(() => document.querySelector("#portfolio-form-status").textContent.includes("pending transaction key is unreadable"));
    assert.equal(state.calls.filter(x =>
      x.method === "POST" && /\/transactions$/.test(x.path)
    ).length, transactionPostsBeforeMalformedKey);
    await page.evaluate(() => sessionStorage.removeItem("nepse.portfolio.pending-transaction.v1"));
    await page.reload();
    await page.waitForFunction(() => document.querySelector("#portfolio-name").textContent === "Core portfolio");

    // An unknown idempotency key is a definite 404, even when the API
    // supplies a JSON detail instead of an "HTTP 404" message.
    const notCommittedContext = await browser.newContext({viewport:{width:1280,height:900}});
    const notCommittedPage = await notCommittedContext.newPage();
    await notCommittedPage.addInitScript(() => {
      sessionStorage.setItem("nepse.portfolio.pending-transaction.v1",
        JSON.stringify({version:2,entries:{["a".repeat(64)]:{key:"never-committed-key",portfolio_id:"p1",account_scope:"a".repeat(64)}}}));
    });
    await notCommittedPage.goto(base+"/terminal");
    await notCommittedPage.waitForFunction(() =>
      document.querySelector("#portfolio-form-status").textContent.includes("No committed transaction was found"));
    const retainedMissingKey = await pendingEntry(notCommittedPage);
    assert.equal(retainedMissingKey.key,"never-committed-key");
    assert.equal(state.transactions.some(x=>x.idempotency_key==="never-committed-key"),false);
    // Re-enter the exact original intent; the POST must reuse the retained key.
    await notCommittedPage.locator("#portfolio-tx-symbol").fill("NLIC");
    await notCommittedPage.locator("#portfolio-tx-side").selectOption("BUY");
    await notCommittedPage.locator("#portfolio-tx-quantity").fill("3");
    await notCommittedPage.locator("#portfolio-tx-price").fill("250");
    await notCommittedPage.locator("#portfolio-tx-fees").fill("0");
    await notCommittedPage.locator("#portfolio-tx-date").fill("2026-12-15");
    await notCommittedPage.locator("#portfolio-transaction-form button[type=submit]").click();
    await notCommittedPage.waitForFunction(() =>
      document.querySelector("#portfolio-form-status").textContent.includes("recorded and verified"));
    const retried = state.calls.find(x => x.method==="POST" && x.path.endsWith("/transactions")
      && x.data.idempotency_key==="never-committed-key");
    assert.ok(retried,"safe retry must reuse the original pending idempotency key");
    assert.equal(state.transactions.filter(x=>x.idempotency_key==="never-committed-key").length,1);
    assert.equal(await pendingStorageEmpty(notCommittedPage),true);
    await notCommittedContext.close();

    // A 404 for an unknown key must not retire it when the account list still
    // contains the target. A failed ledger/detail readback is not proof that
    // the target portfolio was archived or removed.
    const writesBeforeActiveUnavailable = state.calls.filter(x => x.method==="POST" && x.path.endsWith("/transactions")).length;
    state.wrongReadbackFor = "p1";
    const activeButUnavailableContext = await browser.newContext({viewport:{width:1280,height:900}});
    const activeButUnavailablePage = await activeButUnavailableContext.newPage();
    await activeButUnavailablePage.addInitScript(() => {
      sessionStorage.setItem("nepse.portfolio.pending-transaction.v1",
        JSON.stringify({version:2,entries:{["a".repeat(64)]:{key:"active-target-unknown-key",portfolio_id:"p1",account_scope:"a".repeat(64)}}}));
    });
    await activeButUnavailablePage.goto(base+"/terminal");
    await activeButUnavailablePage.waitForFunction(() =>
      document.querySelector("#portfolio-form-status").textContent.includes("target portfolio is still active"));
    assert.equal((await pendingEntry(activeButUnavailablePage)).key,"active-target-unknown-key");
    assert.equal(state.transactions.some(x=>x.idempotency_key==="active-target-unknown-key"),false);
    assert.equal(state.calls.filter(x => x.method==="POST" && x.path.endsWith("/transactions")).length,writesBeforeActiveUnavailable,
      "failed readback must not permit or submit a replacement transaction");
    await activeButUnavailableContext.close();
    state.wrongReadbackFor = "";

    // Archive the temporary second portfolio first; the final archive
    // assertion below verifies that the account is genuinely empty.
    await page.locator("#portfolio-select").selectOption(secondPortfolio.id);
    await page.locator("#portfolio-archive").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-name").textContent==="Core portfolio");
    await page.locator("#portfolio-archive").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-name").textContent==="No portfolio selected");
    assert.ok(state.calls.some(x=>x.method==="DELETE"&&x.path==="/v1/portfolios/p1"));

    // Cross-tab archive race: commit succeeds, response is lost, then another
    // tab archives the portfolio before this page reloads and reconciles.
    const archiveRacePortfolio = await page.evaluate(async () => {
      const response = await fetch("/v1/portfolios", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({name:"Archive race recovery"})
      });
      return response.json();
    });
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-select").options.length===1);
    await page.locator("#portfolio-select").selectOption(archiveRacePortfolio.id);
    await page.locator("#portfolio-tx-symbol").fill("ARCRACE");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("2");
    await page.locator("#portfolio-tx-price").fill("123");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    // Commit on the server but drop the browser acknowledgement, leaving
    // an uncertain write for the cross-tab archive race.
    await page.evaluate(() => {
      const nativeFetch = window.fetch.bind(window);
      window.__loseNextPortfolioResponse = true;
      window.fetch = async (...args) => {
        const response = await nativeFetch(...args);
        if (window.__loseNextPortfolioResponse && args[1]?.method === "POST"
            && String(args[0]).includes("/transactions")) {
          window.__loseNextPortfolioResponse = false;
          throw new TypeError("Failed to fetch");
        }
        return response;
      };
    });
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>!document.querySelector("#portfolio-transaction-form button[type=submit]").disabled
      && document.querySelector("#portfolio-form-status").textContent.includes("Could not record transaction"));
    const archiveRaceKey = (await pendingEntry(page)).key;
    const archiveRequestsBeforeGuard = state.calls.filter(x=>x.method==="DELETE").length;
    await page.locator("#portfolio-archive").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("awaiting reconciliation"));
    assert.equal(state.calls.filter(x=>x.method==="DELETE").length,archiveRequestsBeforeGuard,
      "same-tab archive must be blocked while a transaction identity is pending");
    const archiveResult = await page.evaluate(async id => {
      const response = await fetch("/v1/portfolios/"+encodeURIComponent(id),{method:"DELETE"});
      return response.status;
    },archiveRacePortfolio.id);
    assert.equal(archiveResult,204);
    const archiveRecoveryRequestStart = state.requests.length;
    await page.reload();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("archived portfolio ledger"));
    assert.equal(state.transactions.filter(x=>x.idempotency_key===archiveRaceKey).length,1);
    const archiveRecoveryRequests = state.requests.slice(archiveRecoveryRequestStart);
    assert.ok(archiveRecoveryRequests.some(x=>x.method==="POST"&&x.path==="/v1/portfolios/transactions/reconcile-ledger"),
      "this archive recovery must use the owner-scoped body-based ledger endpoint");
    assert.equal(archiveRecoveryRequests.some(x=>x.queryKeys.includes("idempotency_key")),false,
      "opaque retry keys must not be placed in request URLs");
    assert.equal(await page.evaluate(()=>sessionStorage.getItem("nepse.portfolio.pending-transaction.v1")),null);
    assert.deepEqual(state.portfolios,[]);
    assert.deepEqual(errors,[]);
    // Keep the primary browser context alive for the following archive-before-commit
    // and malformed-metadata recovery scenarios; it is closed by browser.close().

    // A key with no committed row can be safely retired after its target
    // is archived: the active lookup and owner-only archived ledger both
    // return 404, and the refreshed account list proves the target is absent.
    const archivedBeforeCommit = await page.evaluate(async () => {
      const response = await fetch("/v1/portfolios", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({name:"Archived before commit"})
      });
      return response.json();
    });
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-select").options.length===1);
    await page.locator("#portfolio-select").selectOption(archivedBeforeCommit.id);
    await page.evaluate(id => sessionStorage.setItem(
      "nepse.portfolio.pending-transaction.v1",
      JSON.stringify({version:2,entries:{["a".repeat(64)]:{key:"never-committed-archived-key",portfolio_id:id,account_scope:"a".repeat(64)}}})
    ), archivedBeforeCommit.id);
    const archivedBeforeCommitStatus = await page.evaluate(async id => {
      const response = await fetch("/v1/portfolios/"+encodeURIComponent(id),{method:"DELETE"});
      return response.status;
    }, archivedBeforeCommit.id);
    assert.equal(archivedBeforeCommitStatus,204);
    await page.reload();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("retry identity was safely retired"));
    assert.equal(await page.evaluate(()=>sessionStorage.getItem("nepse.portfolio.pending-transaction.v1")),null);
    const replacementPortfolio = await page.evaluate(async () => {
      const response = await fetch("/v1/portfolios", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({name:"Replacement after terminal recovery"})
      });
      return response.json();
    });
    await page.locator("#portfolio-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-select").options.length===1);
    await page.locator("#portfolio-select").selectOption(replacementPortfolio.id);
    await page.locator("#portfolio-tx-symbol").fill("NICA");
    await page.locator("#portfolio-tx-side").selectOption("BUY");
    await page.locator("#portfolio-tx-quantity").fill("1");
    await page.locator("#portfolio-tx-price").fill("100");
    await page.locator("#portfolio-tx-fees").fill("0");
    await page.locator("#portfolio-tx-date").fill("2026-12-15");
    const nicaCountBeforeRecoveryFixture = state.transactions.filter(x=>x.symbol==="NICA").length;
    await page.locator("#portfolio-transaction-form button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("recorded and verified"));
    assert.equal(state.transactions.filter(x=>x.symbol==="NICA").length,nicaCountBeforeRecoveryFixture+1);

    // Malformed pending metadata is not silently treated as an empty retry state.
    const malformedPortfolio = {id:"p"+state.nextId++,name:"Malformed recovery fixture"};
    state.portfolios.push(malformedPortfolio);
    const malformedContext=await browser.newContext({viewport:{width:1280,height:900}});
    const malformedPage=await malformedContext.newPage();
    await malformedPage.addInitScript(()=>{
      sessionStorage.setItem("nepse.portfolio.pending-transaction.v1","{malformed");
    });
    await malformedPage.goto(base+"/terminal");
    await malformedPage.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("pending transaction key is unreadable"));
    const beforeMalformedRetry=state.calls.filter(x=>x.method==="POST"&&x.path.endsWith("/transactions")).length;
    await malformedPage.locator("#portfolio-tx-symbol").fill("NLIC");
    await malformedPage.locator("#portfolio-tx-side").selectOption("BUY");
    await malformedPage.locator("#portfolio-tx-quantity").fill("1");
    await malformedPage.locator("#portfolio-tx-price").fill("100");
    await malformedPage.locator("#portfolio-tx-fees").fill("0");
    await malformedPage.locator("#portfolio-tx-date").fill("2026-12-15");
    await malformedPage.locator("#portfolio-transaction-form button[type=submit]").click();
    await malformedPage.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("No transaction will be submitted"));
    assert.equal(state.calls.filter(x=>x.method==="POST"&&x.path.endsWith("/transactions")).length,beforeMalformedRetry);
    await malformedContext.close();

    // A valid legacy v1 key is reconciled under the same authenticated owner.
    state.accountScope=accountScope;
    const legacyPortfolio={id:"p-legacy",name:"Legacy v1 recovery"};
    state.portfolios=[legacyPortfolio];
    state.transactions.push({id:"tx-legacy",portfolio_id:legacyPortfolio.id,
      idempotency_key:"legacy-committed-key",symbol:"NABIL",side:"BUY",quantity:"1",
      price:"100",fees:"0",trade_date:"2026-12-15",created_at:"2026-12-16T10:00:00Z"});
    const legacyContext=await browser.newContext({viewport:{width:1280,height:900}});
    const legacyPage=await legacyContext.newPage();
    await legacyPage.addInitScript(()=>{
      sessionStorage.setItem("nepse.portfolio.pending-transaction.v1",
        JSON.stringify({key:"legacy-committed-key",portfolio_id:"p-legacy"}));
    });
    await legacyPage.goto(base+"/terminal");
    await legacyPage.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("Recovered and verified"));
    assert.equal(await pendingStorageEmpty(legacyPage),true);
    assert.equal(state.transactions.filter(x=>x.idempotency_key==="legacy-committed-key").length,1);
    await legacyContext.close();

    // A legacy key from another account is retained without blocking scoped
    // writes or being overwritten by the new account's pending identity.
    state.accountScope="b".repeat(64);
    state.portfolios=[{id:"p-other",name:"Other account"}];
    const otherAccountContext=await browser.newContext({viewport:{width:1280,height:900}});
    const otherAccountPage=await otherAccountContext.newPage();
    await otherAccountPage.addInitScript(()=>{
      sessionStorage.setItem("nepse.portfolio.pending-transaction.v1",
        JSON.stringify({key:"legacy-other-account-key",portfolio_id:"p-old-account"}));
    });
    await otherAccountPage.goto(base+"/terminal");
    await otherAccountPage.waitForFunction(()=>document.querySelector("#portfolio-form-status").textContent.includes("preserved for its original account"));
    assert.equal((await legacyPending(otherAccountPage)).key,"legacy-other-account-key");
    await otherAccountPage.locator("#portfolio-select").selectOption("p-other");
    await otherAccountPage.locator("#portfolio-tx-symbol").fill("NICA");
    await otherAccountPage.locator("#portfolio-tx-side").selectOption("BUY");
    await otherAccountPage.locator("#portfolio-tx-quantity").fill("1");
    await otherAccountPage.locator("#portfolio-tx-price").fill("100");
    await otherAccountPage.locator("#portfolio-tx-fees").fill("0");
    await otherAccountPage.locator("#portfolio-tx-date").fill("2026-12-15");
    const otherAccountWriteStart = state.calls.length;
    await otherAccountPage.locator("#portfolio-transaction-form button[type=submit]").click();
    await otherAccountPage.waitForFunction(()=>document.querySelector("#portfolio-transactions").textContent.includes("NICA"));
    assert.equal((await legacyPending(otherAccountPage)).key,"legacy-other-account-key");
    assert.equal(await pendingEntry(otherAccountPage,"b".repeat(64)),null);
    const otherAccountWrite=state.calls.slice(otherAccountWriteStart).find(x=>x.method==="POST"&&x.path==="/v1/portfolios/p-other/transactions"&&x.data.symbol==="NICA");
    assert.ok(otherAccountWrite);
    assert.notEqual(otherAccountWrite.data.idempotency_key,"legacy-other-account-key",
      "a legacy key from another account must never be reused for this account's new transaction");
    assert.equal(state.transactions.filter(x=>x.symbol==="NICA"&&x.portfolio_id==="p-other").length,1);
    await otherAccountContext.close();
    state.accountScope=accountScope;
    state.portfolios=[];

    const mobile=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    const m=await mobile.newPage();m.on("pageerror",e=>errors.push(e.message));
    await m.goto(base+"/terminal");
    await m.locator("#portfolio-create-form").waitFor();
    const overflow=await m.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth);
    assert.equal(overflow,false,"portfolio screen must not introduce horizontal page overflow on mobile");
    assert.deepEqual(errors,[]);
    await mobile.close();
    console.log("Portfolio browser workflows passed: create, rename, BUY ledger entry, holding preferences, validation, UNKNOWN valuation, auth failure clearing, archive and mobile layout.");
  } finally { await browser.close(); }
}
main().catch(error=>{console.error(error);process.exitCode=1;}).finally(()=>server.close());
