"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");
const root=path.join(__dirname,"public-build");
const key="nepse-chart-indicator-settings-v1";
const endpoint="/v1/account/chart-preferences";
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const context=await browser.newContext();
  const page=await context.newPage();
  let account="a", denied=false, writes=0, hold=null, started=false;
  const snapshots={a:{account_scope:"a".repeat(64),revision:null,settings:null,layouts:[]},b:{account_scope:"b".repeat(64),revision:null,settings:null,layouts:[]}};
  await page.addInitScript(()=>{window.confirm=()=>true;});
  await context.route("http://127.0.0.1:8765/**",async route=>{
   const url=new URL(route.request().url()), method=route.request().method();
   if(url.pathname===endpoint){
    const send=(status,data)=>route.fulfill({status,contentType:"application/json",headers:{"Cache-Control":"private, no-store"},body:JSON.stringify(data)});
    if(denied)return send(401,{detail:"Authentication required"});
    const current=snapshots[account];
    if(method==="GET"){
     const value=structuredClone(current);
     if(hold){started=true;await hold;}
     return send(200,value);
    }
    writes++;
    const body=route.request().postDataJSON();
    if(body.account_scope!==current.account_scope||body.revision!==current.revision)return send(409,{detail:"Conflict"});
    const next=method==="DELETE"?{...current,revision:null,settings:null,layouts:[]}:{...current,revision:"1".repeat(32),settings:body.settings,layouts:body.layouts};
    snapshots[account]=next;
    return send(200,next);
   }
   if(url.pathname.startsWith("/v1/")||url.pathname==="/health")return route.fulfill({status:404,body:"{}"});
   const file=path.resolve(root,url.pathname==="/"?"index.html":url.pathname.slice(1));
   if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile())return route.fulfill({status:404});
   return route.fulfill({path:file});
  });
  await page.goto("http://127.0.0.1:8765/");
  const click=id=>page.locator("#"+id).evaluate(e=>e.click());
  const waitStatus=pattern=>page.waitForFunction(p=>new RegExp(p).test(document.getElementById("chart-sync-status").textContent),pattern);
  const rsi=()=>page.locator("#chart-period-rsi").inputValue();
  assert.equal(await page.evaluate(()=>Boolean(window.isSecureContext&&navigator.locks)),true,"Web Locks require a secure context");
  await click("chart-settings-reset");
  await page.waitForFunction(k=>JSON.parse(localStorage.getItem(k)||"null")?.periods.rsi===14,key);
  await click("chart-sync-pull");await waitStatus("No account snapshot");
  await page.locator("#chart-period-rsi").evaluate(e=>{e.value="33";e.dispatchEvent(new Event("input"));});
  await click("chart-settings-apply");
  await click("chart-sync-push");await waitStatus("Account snapshot saved");
  assert.equal(snapshots.a.settings.periods.rsi,33);
  assert.equal(await page.evaluate(k=>JSON.parse(localStorage.getItem(k)).periods.rsi,key),14);
  await click("chart-sync-clear");assert.equal(await rsi(),"14");
  await click("chart-sync-pull");await waitStatus("retrieved in memory");assert.equal(await rsi(),"33");
  account="b";const before=writes;
  await click("chart-sync-push");await waitStatus("Account changed");
  assert.equal(writes,before);assert.equal(await rsi(),"14");
  assert.equal(snapshots.b.settings,null);
  account="a";let release;
  hold=new Promise(resolve=>{release=resolve;});
  await click("chart-sync-pull");
  for(let i=0;i<100&&!started;i++)await new Promise(resolve=>setTimeout(resolve,20));
  assert.equal(started,true);
  await page.evaluate(()=>window.dispatchEvent(new Event("nepse-account-changed")));
  const completed=page.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().method()==="GET");
  release();hold=null;await completed;
  await page.waitForFunction(()=>document.getElementById("chart-sync-status").textContent.includes("cleared"));
  assert.equal(await rsi(),"14");
  await page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,0)));
  denied=true;await click("chart-sync-pull");await waitStatus("Synchronization unavailable");
  assert.equal(await rsi(),"14");
  await context.close();
  console.log("CH07 Chromium account snapshot isolation regression passed");
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
