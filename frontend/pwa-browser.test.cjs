"use strict";
const assert=require("node:assert/strict");
const http=require("node:http");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");

const root=path.join(__dirname,"public-build");
const mime={
  ".html":"text/html",
  ".js":"application/javascript",
  ".css":"text/css",
  ".svg":"image/svg+xml",
  ".png":"image/png",
  ".webmanifest":"application/manifest+json",
  ".mjs":"application/javascript",
  ".txt":"text/plain"
};
const apiCalls=[];
const server=http.createServer((req,res)=>{
  const url=new URL(req.url,"http://127.0.0.1");
  if(url.pathname==="/terminal"){res.writeHead(307,{Location:"/terminal/"});return res.end();}
  if(url.pathname==="/health") return send(res,200,{status:"ok",mode:"research_only"});
  if(url.pathname==="/v1/research/readiness") return send(res,200,{mode:"research_only",missing_evidence_policy:"UNKNOWN",candidate_equities:0,canonical_reviewed_rows:0,production_recommendations_enabled:false,ai_recommendations_enabled:false,ranking_enabled:false,modules:{}});
  if(url.pathname==="/v1/market-health") return send(res,200,{status:"insufficient_evidence",market_health_score:null,decision_session:null,missing_components:["trend"]});
  if(url.pathname==="/v1/symbols") return send(res,200,{symbols:[],count:0,universe_status:"secondary_candidate_manifest_validated"});
  if(url.pathname==="/v1/news") return send(res,200,{status:"unavailable",publishers:[],items:[],count:0});
  if(url.pathname.startsWith("/v1/")){apiCalls.push(url.pathname);return send(res,404,{detail:"Not found"});}
  const relative=url.pathname==="/terminal/"?"index.html":decodeURIComponent(url.pathname.replace(/^\/terminal\//,""));
  const file=path.resolve(root,relative);
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);return res.end("Not found");}
  res.writeHead(200,{"Content-Type":mime[path.extname(file)]||"application/octet-stream","Cache-Control":"no-cache"});
  fs.createReadStream(file).pipe(res);
});
function send(res,status,payload){res.writeHead(status,{"Content-Type":"application/json","Cache-Control":"no-store"});res.end(JSON.stringify(payload));}

async function main(){
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  let browser=null;
  try{
    browser=await chromium.launch({headless:true});
    const context=await browser.newContext({viewport:{width:1280,height:900},serviceWorkers:"allow"});
    const page=await context.newPage();
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.goto("http://127.0.0.1:"+server.address().port+"/terminal/");
    await page.waitForFunction(()=>document.querySelector("#pwa-status")?.textContent.includes("ONLINE"));
    const manifest=await page.locator('link[rel="manifest"]').getAttribute("href");
    assert.equal(manifest,"./manifest.webmanifest");
    assert.equal(await page.locator("#pwa-install").isHidden(),true);
    await page.evaluate(async()=>{await navigator.serviceWorker.ready;});
    await page.reload();
    await page.waitForFunction(()=>Boolean(navigator.serviceWorker.controller));
    const cacheState=await page.evaluate(async()=>{
      const keys=await caches.keys();
      const urls=[];
      for(const key of keys){const cache=await caches.open(key);for(const request of await cache.keys())urls.push(request.url);}
      return {keys,urls};
    });
    assert.ok(cacheState.keys.includes("nepse-terminal-shell-v1"));
    assert.ok(cacheState.urls.some(url=>url.endsWith("/terminal/index.html")));
    assert.ok(cacheState.urls.every(url=>!new URL(url).pathname.startsWith("/v1/")));
    assert.ok(cacheState.urls.every(url=>!new URL(url).search));
    assert.ok(apiCalls.length>0,"the online app should make separate live API requests");

    await context.setOffline(true);
    await page.reload({waitUntil:"domcontentloaded"});
    await page.waitForFunction(()=>document.querySelector("#pwa-status")?.textContent.includes("OFFLINE"));
    assert.equal(await page.locator("h1").first().textContent(),"Research dashboard");
    assert.match(await page.locator("#pwa-status").textContent(),/live data is unavailable/);
    assert.match(await page.locator("#connection").textContent(),/failed|offline/i);
    assert.deepEqual(errors,[]);
    await context.setOffline(false);
    await context.close();
    console.log("Chromium PWA: manifest, service-worker control, static-only cache, and offline app-shell reload passed.");
  }finally{
    try{if(browser)await browser.close();}
    finally{await new Promise(resolve=>server.close(resolve));}
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
