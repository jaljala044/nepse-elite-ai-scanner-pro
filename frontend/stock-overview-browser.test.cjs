"use strict";
const assert=require("node:assert/strict");
const http=require("node:http");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");
const root=path.join(__dirname,"public-build");
const mime={".html":"text/html",".js":"application/javascript",".css":"text/css",".mjs":"application/javascript",".svg":"image/svg+xml"};
const day=n=>new Date(Date.UTC(2025,0,1+n)).toISOString().slice(0,10);
const full=Array.from({length:400},(_,i)=>({date:day(i),open:100+i/10,high:110+i/10,low:90+i/10,close:105+i/10,volume:1000}));
const short=full.slice(-100);
const parts=new Intl.DateTimeFormat("en-US",{timeZone:"Asia/Kathmandu",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()),today=Object.fromEntries(parts.map(part=>[part.type,part.value])),nepalDate=today.year+"-"+today.month+"-"+today.day,futureDate=new Date(Date.parse(nepalDate+"T00:00:00Z")+86400000).toISOString().slice(0,10),futureRows=full.map(r=>({...r}));futureRows[futureRows.length-1]={...futureRows.at(-1),date:futureDate};
const sparse=[full[0],full.at(-1)];
let mode="full";
const server=http.createServer((req,res)=>{
 const url=new URL(req.url,"http://127.0.0.1");
 if(url.pathname==="/terminal"){res.writeHead(307,{Location:"/terminal/"});return res.end();}
 if(req.method==="POST"&&url.pathname.startsWith("/v1/research/historical/")){
  const symbol=decodeURIComponent(url.pathname.split("/").at(-1));
  if(symbol==="NABIL"){const payloadRows=mode==="full"?full:mode==="short"?short:mode==="sparse"?sparse:futureRows;res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"});return res.end(JSON.stringify({status:"available",symbol,generation_id:"gh1-"+"a".repeat(64),release_id:"canonical-reviewed-rows-sha256:"+"b".repeat(64),bars:payloadRows,freshness:{status:"FRESH"},source_availability:{latest_source_available_at:payloadRows.at(-1).date+"T10:00:00+00:00"}}));}
  res.writeHead(404,{"Content-Type":"application/json"});return res.end(JSON.stringify({detail:"Symbol not found"}));
 }
 if(url.pathname.startsWith("/v1/")){res.writeHead(404,{"Content-Type":"application/json"});return res.end(JSON.stringify({detail:"Not found"}));}
 const relative=url.pathname==="/terminal/"?"index.html":decodeURIComponent(url.pathname.replace(/^\/terminal\//,""));
 const file=path.resolve(root,relative);
 if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);return res.end("Not found");}
 res.writeHead(200,{"Content-Type":mime[path.extname(file)]||"application/octet-stream"});fs.createReadStream(file).pipe(res);
});
async function main(){
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 let browser=null;
 try{
  browser=await chromium.launch({headless:true});
  const context=await browser.newContext({viewport:{width:1280,height:900}});
  const page=await context.newPage(),errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.goto("http://127.0.0.1:"+server.address().port+"/terminal/");
  assert.equal(await page.locator(".stock-range-track").getAttribute("aria-label"),"52-week range position unavailable");
  await page.locator("#chart-symbol").fill("NABIL");
  await page.locator("#chart-cutoff").fill(nepalDate+"T23:59");
  await page.locator("#chart-load").click();
  await page.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("NABIL · 400 raw"));
  assert.equal(await page.locator("#stock-overview-date").textContent(),day(399));
  assert.equal(await page.locator("#stock-overview-open").textContent(),"139.90");
  assert.equal(await page.locator("#stock-overview-high").textContent(),"149.90");
  assert.equal(await page.locator("#stock-overview-low").textContent(),"129.90");
  assert.equal(await page.locator("#stock-overview-close").textContent(),"144.90");
  assert.equal(await page.locator("#stock-range-values").textContent(),"93.60 – 149.90");
  assert.equal(await page.locator("#stock-range-low").textContent(),"Low 93.60");
  assert.equal(await page.locator("#stock-range-high").textContent(),"High 149.90");
  const position=await page.locator("#stock-range-marker").evaluate(n=>parseFloat(n.style.left));
  assert.ok(Math.abs(position-((144.9-93.6)/(149.9-93.6))*100)<.01);
  const accessibleRangeLabel=await page.locator(".stock-range-track").getAttribute("aria-label");
  assert.match(accessibleRangeLabel,/latest close 144\.90, [0-9.]+ percent of observed range from 93\.60 to 149\.90/);
  const desktopLayout=await page.locator(".stock-overview").evaluate(n=>({width:n.getBoundingClientRect().width,scroll:n.scrollWidth,columns:getComputedStyle(n.querySelector(".stock-overview-ohlc")).gridTemplateColumns.split(" ").length}));
  assert.ok(desktopLayout.width<=1280&&desktopLayout.scroll<=desktopLayout.width+1,JSON.stringify(desktopLayout));
  assert.equal(desktopLayout.columns,6);
  mode="short";
  await page.locator("#chart-load").click();
  await page.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("NABIL · 100 raw"));
  assert.equal(await page.locator("#stock-overview-open").textContent(),"139.90");
  assert.equal(await page.locator("#stock-range-values").textContent(),"Insufficient history");
  assert.match(await page.locator("#stock-range-note").textContent(),/full 364-day window/);
  assert.equal(await page.locator("#stock-range-marker").isHidden(),true);
  assert.match(await page.locator(".stock-range-track").getAttribute("aria-label"),/52-week range position unavailable because history is shorter than 364 calendar days/);
  mode="sparse";await page.locator("#chart-load").click();
  await page.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("NABIL · 2 raw"));
  assert.equal(await page.locator("#stock-range-values").textContent(),"Insufficient history","two sparse observations cannot establish a 364-day market range");
  assert.match(await page.locator("#stock-range-note").textContent(),/full 364-day window.*200 in-window sessions/);
  assert.equal(await page.locator("#stock-range-marker").isHidden(),true);
  assert.match(await page.locator(".stock-range-track").getAttribute("aria-label"),/52-week range position unavailable because history is shorter than 364 calendar days/);
  mode="future";await page.locator("#chart-load").click();
  await page.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("History includes sessions after the decision cutoff"));
  assert.equal(await page.locator("#stock-overview-open").textContent(),"—");
  assert.equal(await page.locator("#stock-range-values").textContent(),"Unavailable");
  await page.locator("#chart-symbol").fill("UNKNOWN");
  const failedResponse=page.waitForResponse(response=>response.url().includes("/v1/research/historical/UNKNOWN")&&response.status()===404);
  await page.locator("#chart-load").click();
  await failedResponse;
  await page.waitForFunction(()=>document.querySelector("#stock-overview-status")?.textContent.includes("UNKNOWN — History unavailable"));
  assert.equal(await page.locator("#stock-overview-open").textContent(),"—");
  assert.equal(await page.locator("#stock-range-values").textContent(),"Unavailable");
  assert.match(await page.locator(".stock-range-track").getAttribute("aria-label"),/52-week range position unavailable/);
  await page.setViewportSize({width:390,height:844});
  await page.locator("#chart-symbol").fill("NABIL");await page.locator("#chart-cutoff").fill(nepalDate);mode="full";await page.locator("#chart-load").click();
  await page.waitForFunction(()=>document.querySelector("#stock-overview-status")?.textContent.includes("NABIL"));
  const layout=await page.locator(".stock-overview").evaluate(n=>({width:n.getBoundingClientRect().width,scroll:n.scrollWidth,columns:getComputedStyle(n.querySelector(".stock-overview-ohlc")).gridTemplateColumns.split(" ").length}));
  assert.ok(layout.width<=390&&layout.scroll<=layout.width+1,JSON.stringify(layout));
  assert.equal(layout.columns,3);
  assert.deepEqual(errors,[]);
  await context.close();
  console.log("Chromium stock overview: full 364-day range, exact OHLC, insufficient-history withholding, stale-symbol clearing, and mobile layout passed.");
 }finally{
  try{if(browser)await browser.close();}
  finally{await new Promise(resolve=>server.close(resolve));}
 }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
