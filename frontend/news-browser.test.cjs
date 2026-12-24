"use strict";
const assert=require("node:assert/strict");
const http=require("node:http");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");

const root=path.join(__dirname,"public-build");
const mime={".html":"text/html",".js":"application/javascript",".css":"text/css",".mjs":"application/javascript",".svg":"image/svg+xml"};
const calls=[];
const financeCalls=[];
const financePayload={
  channel:"finance",
  generated_at:"2026-12-24T15:05:00.000Z",
  story_count:1,
  stories:[{
    id:"finance-story-1",
    slug:"nabil-finance-update",
    url:"https://kchakhabar.com/story/2026/12/24/nabil-finance-update?utm_source=kchakhabar_api&utm_medium=api&utm_campaign=today_v1",
    topic_en:"NABIL finance update — browser fixture",
    topic_ne:null,
    summary_en:"A safe, synthetic finance-channel summary.",
    summary_ne:null,
    source_count:2,
    first_reported:"2026-12-24T14:00:00.000Z",
    updated_at:"2026-12-24T14:30:00.000Z",
    sources:[]
  }]
};
const item={
  id:"artha_kendra:fixture-1",publisher_id:"artha_kendra",publisher:"Artha Kendra",
  title:"<img src=x onerror=alert(1)> NABIL declares dividend",
  source_url:"https://arthakendra.com/news/fixture-1",
  publisher_listing_url:"https://arthakendra.com/category/nepse",
  published_label:"15 Dec 2026",published_date:"2026-12-15",
  retrieved_at:"2026-12-16T18:00:00Z",category:"Dividend / bonus",symbol:"NABIL"
};
const server=http.createServer((req,res)=>{
  const url=new URL(req.url,"http://127.0.0.1");
  if(url.pathname==="/terminal"){res.writeHead(307,{Location:"/terminal/"});return res.end();}
  if(url.pathname==="/v1/universe"){
    const payload={manifest_structurally_validated:true,promotion_allowed:false,membership_authoritatively_verified:false,record_count:1,symbols:["NABIL"]};
    res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"});
    return res.end(JSON.stringify(payload));
  }
  if(url.pathname==="/v1/news"){
    const query=Object.fromEntries(url.searchParams.entries());calls.push(query);
    const rows=query.symbol&&query.symbol!=="NABIL"?[]:[item];
    const payload={
      status:"partial",publisher_count:7,available_publishers:1,count:rows.length,
      retrieved_at:"2026-12-16T18:00:00Z",cache_ttl_seconds:180,
      freshness:"publisher_listing_checked_at_retrieval",
      publishers:[
        {publisher_id:"artha_kendra",publisher:"Artha Kendra",status:"available"},
        ...["Mero Lagani","ShareSansar","Nepali Paisa","Insurance Khabar","Bajarko Chirfar","Nepse Bajar"].map((publisher,index)=>({
          publisher_id:"deferred-"+index,publisher,status:"deferred"
        }))
      ],
      items:rows
    };
    res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"});
    return res.end(JSON.stringify(payload));
  }
  if(url.pathname.startsWith("/v1/")){res.writeHead(404,{"Content-Type":"application/json"});return res.end(JSON.stringify({detail:"Not found"}));}
  const relative=url.pathname==="/terminal/"?"index.html":decodeURIComponent(url.pathname.replace(/^\/terminal\//,""));
  const file=path.resolve(root,relative);
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);return res.end("Not found");}
  res.writeHead(200,{"Content-Type":mime[path.extname(file)]||"application/octet-stream"});
  fs.createReadStream(file).pipe(res);
});

async function main(){
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  let browser=null;
  try{
    browser=await chromium.launch({headless:true});
    const context=await browser.newContext({viewport:{width:1280,height:900}});
    const page=await context.newPage(),errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.route("https://kchakhabar.com/api/v1/today/finance.json?limit=24",async route=>{
      financeCalls.push(route.request().url());
      await route.fulfill({
        status:200,
        contentType:"application/json",
        headers:{"Access-Control-Allow-Origin":"*"},
        body:JSON.stringify(financePayload)
      });
    });
    await page.goto("http://127.0.0.1:"+server.address().port+"/terminal/");
    assert.equal(financeCalls.length,0,"K cha khabar finance channel must not load automatically");
    await page.waitForFunction(()=>document.querySelector("#news-items article"));
    assert.equal(await page.locator("#news-items article").count(),1);
    const marketCard=page.locator("#news-items article").first();
    const title=marketCard.locator("h3 a");
    assert.match(await title.textContent(),/<img src=x onerror=alert\(1\)> NABIL declares dividend/);
    assert.equal(await marketCard.locator("img").count(),0);
    assert.equal(await title.getAttribute("href"),item.source_url);
    assert.equal(await title.getAttribute("rel"),"noopener noreferrer");
    assert.match(await page.locator("#news-status").textContent(),/1 headlines/);
    assert.match(await page.locator("#news-status").textContent(),/next bounded refresh/);

    await page.locator("#finance-news-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#finance-news-items article"));
    assert.equal(financeCalls.length,1,"finance feed is called only after explicit user action");
    const financeCard=page.locator("#finance-news-items article").first();
    assert.equal(await financeCard.locator("h3 a").textContent(),financePayload.stories[0].topic_en);
    assert.equal(await financeCard.locator("h3 a").getAttribute("href"),financePayload.stories[0].url);
    assert.match(await financeCard.textContent(),/safe, synthetic finance-channel summary/);
    assert.match(await page.locator("#finance-news-status").textContent(),/via K cha khabar/);
    await page.locator("#finance-news-refresh").click();
    await page.waitForFunction(()=>document.querySelector("#finance-news-status").textContent.includes("rate-limited"));
    assert.equal(financeCalls.length,1,"finance refresh must respect the one-minute guard");

    const callsBeforeGlobalSelection=calls.length;
    await page.locator("#phase1-symbol-search").fill("NABIL");
    await page.locator(".phase1-search button[type=submit]").click();
    await page.waitForFunction(()=>document.querySelector("#sd-news-status").textContent.includes("NABIL"));
    assert.equal(await page.locator("#chart-symbol").inputValue(),"NABIL");
    assert.equal(await page.locator("#news-symbol").inputValue(),"NABIL");
    assert.match(await page.locator("#stock-detail-selection-status").textContent(),/NABIL/);
    assert.equal(calls.length,callsBeforeGlobalSelection,"global symbol selection must not silently issue a company-news query");
    assert.match(await page.locator("#sd-news-status").textContent(),/load when Company News is opened/);

    await page.locator("#news-symbol").fill("NABIL");
    await page.locator("#news-publisher").selectOption("artha_kendra");
    await page.locator("#news-category").selectOption("Dividend / bonus");
    await page.locator("#news-from").fill("2026-12-01");
    await page.locator("#news-to").fill("2026-12-16");
    await page.locator("#news-apply").click();
    await page.waitForFunction(()=>document.querySelector("#news-status").textContent.includes("1 headlines"));
    const filtered=calls.at(-1);
    assert.equal(filtered.symbol,"NABIL");
    assert.equal(filtered.publisher,"artha_kendra");
    assert.equal(filtered.category,"Dividend / bonus");
    assert.equal(filtered.date_from,"2026-12-01");
    assert.equal(filtered.date_to,"2026-12-16");

    await page.locator("#chart-symbol").fill("NABIL");
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{symbol:"NABIL"}})));
    await page.locator("#sd-button-news").click();
    await page.waitForFunction(()=>document.querySelector("#sd-news-status").textContent.includes("1 headlines"));
    assert.equal(await page.locator("#sd-news-items article").count(),1);
    const companyQuery=calls.at(-1);
    assert.equal(companyQuery.symbol,"NABIL");
    assert.equal(await page.locator("#sd-news-items h3 a").getAttribute("href"),item.source_url);

    const callsBeforeRedraw=calls.length;
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{symbol:"NABIL",frame:"weekly"}})));
    assert.equal(calls.length,callsBeforeRedraw,"same-symbol chart redraw must not trigger or clear company news");
    assert.equal(await page.locator("#sd-news-items article").count(),1);
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{symbol:"CFCL"}})));
    assert.match(await page.locator("#sd-news-status").textContent(),/CFCL/);
    assert.equal(await page.locator("#sd-news-items article").count(),0);
    await page.locator("#sd-button-news").click();
    await page.waitForFunction(()=>document.querySelector("#sd-news-items .news-empty"));
    assert.match(await page.locator("#sd-news-items").textContent(),/remaining approved publishers are deferred to the next bounded refresh/);
    assert.equal(calls.at(-1).symbol,"CFCL");

    await page.evaluate(()=>document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{symbol:""}})));
    assert.match(await page.locator("#sd-news-status").textContent(),/Select a valid chart symbol/);
    assert.equal(await page.locator("#sd-news-items article").count(),0);
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{symbol:"NABIL"}})));
    assert.match(await page.locator("#sd-news-status").textContent(),/NABIL/);
    assert.deepEqual(errors,[]);
    await context.close();
    console.log("Chromium CH09 news: market filters, safe headline rendering, publisher links and chart-bound company headlines passed.");
  }finally{
    try{if(browser)await browser.close();}
    finally{await new Promise(resolve=>server.close(resolve));}
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
