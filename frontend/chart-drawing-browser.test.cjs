"use strict";
const assert=require("node:assert/strict");
const http=require("node:http");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");
const script=fs.readFileSync(path.join(__dirname,"public-build","chart-drawing-tools.js"));
const html='<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><div id="chart-panel"><svg id="price-chart" viewBox="0 0 1000 440" style="display:block;width:100%;height:auto"></svg></div><script src="/drawing.js"></script>';
const server=http.createServer((req,res)=>{if(req.url==="/drawing.js"){res.setHeader("Content-Type","application/javascript");res.end(script);}else{res.setHeader("Content-Type","text/html");res.end(html);}});
const rows=Array.from({length:10},(_,i)=>({date:"2026-06-"+String(i+1).padStart(2,"0"),high:120,low:80,close:100}));
async function load(page,symbol="AAA",frame="daily",data=rows){
  await page.evaluate(({rows,symbol,frame})=>document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{rows,symbol,frame}})),{rows:data,symbol,frame});
}
const layer=page=>page.locator('svg[aria-label="Interactive chart drawing layer"]');
const count=page=>layer(page).locator("g[data-id]").count();
async function coords(page,x,y){
  const overlay=layer(page);
  await overlay.scrollIntoViewIfNeeded();
  const point=await overlay.evaluate((svg,{x,y})=>{
    const matrix=svg.getScreenCTM();
    if(!matrix) throw new Error("Drawing layer has no screen transform");
    const screen=new DOMPoint(x,y).matrixTransform(matrix);
    const target=document.elementFromPoint(screen.x,screen.y);
    return {x:screen.x,y:screen.y,hit:svg.contains(target),
      target:target?.outerHTML.slice(0,220),bounds:svg.getBoundingClientRect().toJSON()};
  },{x,y});
  assert.ok(point.hit,`Drawing point (${x}, ${y}) misses overlay: ${JSON.stringify(point)}`);
  return {x:point.x,y:point.y};
}
async function click(page,x,y){const p=await coords(page,x,y);await page.mouse.click(p.x,p.y);}
async function tool(page,value){
  await page.bringToFront();
  await page.getByLabel("Drawing tool",{exact:true}).selectOption(value);
}
async function saved(page,symbol,n){
  try {
    await page.waitForFunction(({symbol,n}) =>
      JSON.parse(localStorage.getItem("nepse-chart-drawings-v2:"+symbol)||"[]").length===n,
    {symbol,n},{polling:50});
  } catch (cause) {
    const status=await page.getByRole("status").textContent({timeout:1000});
    const rendered=await count(page);
    const events=await page.evaluate(()=>window.drawingFixtureEvents ?? []);
    throw new Error(`Expected ${n} saved drawings for ${symbol}; rendered ${rendered}; status: ${status}; events: ${JSON.stringify(events)}`,{cause});
  }
}
async function read(page,symbol){return page.evaluate(symbol=>JSON.parse(localStorage.getItem("nepse-chart-drawings-v2:"+symbol)||"[]"),symbol);}
async function main(){
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 const url="http://127.0.0.1:"+server.address().port;
 const browser=await chromium.launch({headless:true});
 try{
  const context=await browser.newContext({viewport:{width:1200,height:900}});
  const a=await context.newPage(),b=await context.newPage(),errors=[];
  for(const p of [a,b]){
    p.on("pageerror",e=>errors.push(e.message));
    await p.addInitScript(()=>{
      window.drawingFixtureEvents=[];
      const log=event=>{
        window.drawingFixtureEvents.push(event);
        if(window.drawingFixtureEvents.length>8) window.drawingFixtureEvents.shift();
      };
      for(const type of ["pointerdown","pointerup","click"]) document.addEventListener(type,event=>{
        const overlay=event.target instanceof Element &&
          event.target.closest('svg[aria-label="Interactive chart drawing layer"]');
        if(!overlay) return;
        const matrix=overlay.getScreenCTM();
        const point=matrix && new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
        log({type,isPrimary:event.isPrimary,tag:event.target.localName,x:point?.x,y:point?.y});
      },true);
      window.addEventListener("error",event=>log({error:event.message}));
    });
  }
  await a.goto(url);await b.goto(url);await load(a);await load(b);
  await tool(a,"trend");
  // Exercise Chromium's native click path and reject a click from another pointer.
  await click(a,150,120);
  assert.match(await a.getByRole("status").textContent(),/Select point 1 of 2/);
  assert.equal(await count(a),0);
  const second=await coords(a,350,180);
  const unrelated=await coords(a,550,240);
  await layer(a).evaluate((svg,{p,unrelated})=>{
    svg.dispatchEvent(new PointerEvent("pointerdown",{bubbles:true,clientX:p.x,clientY:p.y,pointerId:71,pointerType:"mouse",isPrimary:true,button:0}));
    svg.dispatchEvent(new PointerEvent("click",{bubbles:true,clientX:unrelated.x,clientY:unrelated.y,pointerId:72,pointerType:"touch",isPrimary:false,button:0}));
    svg.dispatchEvent(new PointerEvent("click",{bubbles:true,clientX:p.x,clientY:p.y,pointerId:71,pointerType:"mouse",isPrimary:false,button:0}));
  },{p:second,unrelated});
  await saved(a,"AAA",1);
  assert.equal((await read(a,"AAA"))[0].points.length,2);
  assert.ok(Math.abs((await read(a,"AAA"))[0].points[1].price-(80+(310-180)/290*40))<.1,"only initiating pointer may place the endpoint");
  assert.equal(await count(a),1);
  await tool(b,"horizontal");await click(b,500,200);
  await b.getByRole("status").filter({hasText:"Save blocked"}).waitFor();
  assert.equal((await read(a,"AAA")).length,1);
  await b.reload();await load(b);assert.equal(await count(b),1);
  await tool(b,"horizontal");await click(b,650,220);await saved(b,"AAA",2);
  await load(b,"BBB");assert.equal(await count(b),0);
  await tool(b,"trend");await click(b,150,120);await load(b,"CCC");await click(b,350,180);assert.equal(await count(b),0);
  await click(b,550,160);await saved(b,"CCC",1);
  await load(b,"BBB");assert.equal(await count(b),0);
  await tool(b,"brush");const start=await coords(b,250,150),end=await coords(b,450,210);
  await b.mouse.move(start.x,start.y);await b.mouse.down();await b.mouse.move(end.x,end.y,{steps:5});
  await b.locator("body").press("Escape");await b.mouse.up();assert.equal(await count(b),0);
  await b.mouse.move(start.x,start.y);await b.mouse.down();await b.mouse.move(end.x,end.y,{steps:5});await b.mouse.up();
  await saved(b,"BBB",1);assert.equal(await count(b),1);
  const brush=(await read(b,"BBB"))[0];assert.deepEqual(brush.points,[brush.path[0],brush.path.at(-1)]);
  // Completed aggregate buckets; the final incomplete bucket is excluded.
  const aggregateRows=dates=>dates.map(date=>({date,high:120,low:80,close:100}));
  const dailySaved=await read(b,"AAA");
  const trend=dailySaved.find(d=>d.tool==="trend");
  assert.ok(trend);
  for(const [frame,data] of [
    ["weekly",aggregateRows(["2026-05-29","2026-06-05","2026-06-12"])],
    ["monthly",aggregateRows(["2026-04-30","2026-05-31","2026-06-30"])]
  ]){
    await load(b,"AAA",frame,data);
    assert.equal(await count(b),2);
    const line=layer(b).locator('g[data-id="'+trend.id+'"] line').first();
    assert.ok(await line.count());
    for(const [i,p] of trend.points.entries()){
      const bucketForDate=value=>{if(frame==="monthly")return value.slice(0,7);const d=new Date(value+"T00:00:00Z"),shift=value<"2026-04-06"?d.getUTCDay():(d.getUTCDay()+6)%7;d.setUTCDate(d.getUTCDate()-shift);return d.toISOString().slice(0,10);};
      const bucket=bucketForDate(p.date),exact=data.findIndex(row=>bucketForDate(row.date)===bucket);
      const nearest=exact>=0?exact:data.reduce((best,r,j)=>Math.abs(Date.parse(r.date)-Date.parse(p.date))<Math.abs(Date.parse(data[best].date)-Date.parse(p.date))?j:best,0);
      assert.ok(Math.abs(Number(await line.getAttribute("x"+(i+1)))-(10+(nearest+.5)*920/data.length))<.01);
      assert.ok(Math.abs(Number(await line.getAttribute("y"+(i+1)))-(310-(p.price-80)/40*290))<.01);
    }
    assert.deepEqual(await read(b,"AAA"),dailySaved);
  }
  await b.reload();await load(b,"AAA");assert.equal(await count(b),2);
  assert.deepEqual(errors,[]);await context.close();
  const mobile=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const m=await mobile.newPage();m.on("pageerror",e=>errors.push(e.message));await m.goto(url);await load(m,"MOBILE");await tool(m,"horizontal");
  const point=await coords(m,400,150);await m.touchscreen.tap(point.x,point.y);await saved(m,"MOBILE",1);assert.equal(await count(m),1);
  await m.reload();await load(m,"MOBILE");assert.equal(await count(m),1);assert.deepEqual(errors,[]);await mobile.close();
  console.log("Chromium chart fixture: creation, stale-tab conflict, reload, symbol isolation, pending-anchor cancellation, brush Escape, brush endpoints, timeframe visibility, touch and persistence passed.");
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>server.close());
