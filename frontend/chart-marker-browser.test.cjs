"use strict";
const assert=require("node:assert/strict");
const http=require("node:http");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");
const root=path.join(__dirname,"public-build");
const mime={".html":"text/html",".js":"application/javascript",".css":"text/css",".mjs":"application/javascript",".svg":"image/svg+xml"};
const rows=Array.from({length:6400},(_,i)=>({date:new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10),open:100+(i%5),high:110+(i%17),low:90-(i%11),close:101+(i%7),volume:1000+(i%13)}));
const collisionRows=Array.from({length:6400},(_,i)=>({date:new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10),open:100,high:110,low:90,close:100,volume:1000}));
const nearRows=Array.from({length:6400},(_,i)=>({date:new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10),open:100,high:111.4,low:90,close:110.7,volume:1000}));
nearRows[6399]={...nearRows[6399],open:100,high:110,low:90,close:105};
rows[6398]={...rows[6398],open:250,high:260,low:240,close:250};
rows[6399]={...rows[6399],open:100,high:110,low:90,close:100};
function fixtureBucket(day,frame){if(frame==="monthly")return day.slice(0,7);const d=new Date(day+"T00:00:00Z"),shift=day<"2026-04-06"?d.getUTCDay():(d.getUTCDay()+6)%7;d.setUTCDate(d.getUTCDate()-shift);return d.toISOString().slice(0,10);}
function fixtureVisible(frame,count){if(frame==="daily")return rows.slice(-count);const grouped=new Map();for(const row of rows){const key=fixtureBucket(row.date,frame),old=grouped.get(key);if(old){old.high=Math.max(old.high,row.high);old.low=Math.min(old.low,row.low);old.close=row.close;old.volume+=row.volume;old.date=row.date;}else grouped.set(key,{...row});}return [...grouped.values()].slice(0,-1).slice(-count);}
const server=http.createServer((req,res)=>{
 const url=new URL(req.url,"http://127.0.0.1");
 if(url.pathname==="/v1/universe"){res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"});return res.end(JSON.stringify({manifest_structurally_validated:true,promotion_allowed:false,membership_authoritatively_verified:false,record_count:3,symbols:["NABIL","COLLISION","NEAR"]}));}
 if(url.pathname==="/terminal"){res.writeHead(307,{Location:"/terminal/"});return res.end();}
 if(url.pathname.startsWith("/v1/research/historical/")){const symbol=url.pathname.split("/").at(-1),payloadRows=symbol==="COLLISION"?collisionRows:symbol==="NEAR"?nearRows:rows;res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"});return res.end(JSON.stringify({status:"available",symbol,generation_id:"gh1-"+"a".repeat(64),release_id:"canonical-reviewed-rows-sha256:"+"b".repeat(64),bars:payloadRows,freshness:{status:"FRESH"},source_availability:{latest_source_available_at:payloadRows.at(-1).date+"T10:00:00+00:00"}}));}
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
  const page=await context.newPage(),errors=[];page.on("pageerror",e=>errors.push(e.message));
  await page.goto("http://127.0.0.1:"+server.address().port+"/terminal/");
  await page.waitForFunction(()=>document.querySelectorAll("#phase1-symbol-options option").length===3);
  await page.locator("#chart-symbol").fill("NABIL");await page.locator("#chart-cutoff").fill(rows.at(-1).date+"T23:59");await page.locator("#chart-load").click();
  await page.waitForFunction(()=>!document.querySelector("#chart-status")?.textContent.includes("Loading generation-bound reviewed history"));
  assert.match(await page.locator("#chart-status").textContent(),/NABIL · 6400 raw/, "chart status: "+await page.locator("#chart-status").textContent());
  const vwapToggle=page.locator("#chart-vwap");
  await vwapToggle.evaluate(el=>{const details=el.closest("details");if(details)details.open=true;});
  await vwapToggle.check();
  await page.waitForFunction(()=>Array.from(document.querySelectorAll("#price-chart path")).some(path=>path.getAttribute("stroke")==="#22d3ee"));
  await vwapToggle.uncheck();
  const zoom=page.locator("#chart-count");
  await page.locator("#chart-zoom-in").click();assert.equal(await zoom.inputValue(),"60");
  assert.match(await page.locator("#chart-zoom-status").textContent(),/60 visible bars/);
  await page.locator("#chart-zoom-out").click();assert.equal(await zoom.inputValue(),"80");
  await zoom.evaluate(el=>{el.value="20";el.dispatchEvent(new Event("input",{bubbles:true}));});
  await page.locator("#chart-zoom-in").click();assert.equal(await zoom.inputValue(),"20","zoom in clamps at minimum");
  await zoom.evaluate(el=>{el.value="200";el.dispatchEvent(new Event("input",{bubbles:true}));});
  await page.locator("#chart-zoom-out").click();assert.equal(await zoom.inputValue(),"200","zoom out clamps at maximum");
  await page.locator("#chart-zoom-reset").click();assert.equal(await zoom.inputValue(),"80","reset restores default");
  async function verify(target,frame,count){
   await target.locator("#chart-frame").selectOption(frame);
   await target.locator("#chart-count").evaluate((el,value)=>{el.value=String(value);el.dispatchEvent(new Event("input",{bubbles:true}));},count);
   const markers=await target.locator("#price-chart").evaluate(svg=>{
    const line=stroke=>Array.from(svg.querySelectorAll("line[stroke]")).filter(n=>n.getAttribute("stroke")===stroke).map(n=>({x1:Number(n.getAttribute("x1")),x2:Number(n.getAttribute("x2")),y:Number(n.getAttribute("y1")),y2:Number(n.getAttribute("y2")),dash:n.getAttribute("stroke-dasharray")}));
    const labels=Array.from(svg.querySelectorAll("text")).map(n=>({text:n.textContent,x:Number(n.getAttribute("x")),y:Number(n.getAttribute("y"))+3}));
    const axis=Array.from(svg.querySelectorAll("text")).filter(n=>Number(n.getAttribute("x"))===935).// Axis labels use a +4 SVG text-baseline offset; compare against the underlying grid coordinate.
    map(n=>({price:Number(n.textContent),y:Number(n.getAttribute("y"))-4}));
    return {session:line("#eab308"),visible:line("#60a5fa"),previous:line("#94a3b8"),labels,axis};
   });
   assert.equal(markers.session.length,2,JSON.stringify({frame,count,markers}));
   assert.equal(markers.visible.length,2,JSON.stringify({frame,count,markers}));
   assert.equal(markers.previous.length,1,JSON.stringify({frame,count,markers}));
   const priceY=price=>{const ticks=[...markers.axis].sort((a,b)=>a.price-b.price),lower=ticks.filter(x=>x.price<=price).at(-1),upper=ticks.find(x=>x.price>=price);assert.ok(lower&&upper,JSON.stringify({price,ticks}));return lower.price===upper.price?lower.y:lower.y+(price-lower.price)*(upper.y-lower.y)/(upper.price-lower.price);};
   const visibleRows=fixtureVisible(frame,count);assert.equal(visibleRows.length,count,JSON.stringify({frame,count,actual:visibleRows.length}));const visibleHigh=Math.max(...visibleRows.map(r=>r.high)),visibleLow=Math.min(...visibleRows.map(r=>r.low)),near=(a,b)=>Math.abs(priceY(a)-priceY(b))<=12;
   assert.equal(markers.session[0].x1,10);assert.equal(markers.session[0].x2,near(110,visibleHigh)?470:930);
   assert.equal(markers.session[1].x1,10);assert.equal(markers.session[1].x2,near(90,visibleLow)?470:930);
   for(const line of markers.session){assert.equal(line.dash,"none");assert.equal(line.y,line.y2);}
   assert.equal(markers.visible[0].x1,near(110,visibleHigh)?470:10);assert.equal(markers.visible[0].x2,930);
   assert.equal(markers.visible[1].x1,near(90,visibleLow)?470:10);assert.equal(markers.visible[1].x2,930);
   for(const line of markers.visible){assert.equal(line.dash,"2 3");assert.equal(line.y,line.y2);}
   assert.ok(Math.abs(markers.session[0].y-priceY(110))<.15);assert.ok(Math.abs(markers.session[1].y-priceY(90))<.15);
   assert.ok(Math.abs(markers.visible[0].y-priceY(visibleHigh))<.15);assert.ok(Math.abs(markers.visible[1].y-priceY(visibleLow))<.15);
   assert.equal(markers.previous[0].x1,10);assert.equal(markers.previous[0].x2,930);assert.equal(markers.previous[0].dash,"6 4");
   assert.ok(markers.previous[0].y>=20&&markers.previous[0].y<=310,JSON.stringify({frame,count,previous:markers.previous[0],axis:markers.axis}));
   assert.ok(Math.abs(markers.previous[0].y-priceY(250))<.15);
   const latest=markers.labels.find(x=>x.text==="Latest session high"),visible=markers.labels.find(x=>x.text==="Visible high");
   for(const markerLabel of markers.labels.filter(x=>/^(Latest session|Visible) (high|low)$/.test(x.text)))assert.ok(markerLabel.y>=12&&markerLabel.y<=425,JSON.stringify({frame,count,markerLabel}));
   assert.ok(latest&&visible);if(near(110,visibleHigh))assert.notEqual(latest.x,visible.x);else assert.equal(latest.x,visible.x);
   const latestLow=markers.labels.find(x=>x.text==="Latest session low"),visibleLowLabel=markers.labels.find(x=>x.text==="Visible low");
   assert.ok(latestLow&&visibleLowLabel);
   if(near(110,visibleHigh))assert.notEqual(latest.y,visible.y,"near-price high labels must occupy distinct global rows");
   if(near(90,visibleLow))assert.notEqual(latestLow.y,visibleLowLabel.y,"near-price low labels must occupy distinct global rows");
   const allMarkerLabels=markers.labels.filter(x=>/^(Latest session|Visible) (high|low)$|^Previous close$/.test(x.text)).map(x=>x.y).sort((a,b)=>a-b);
   assert.equal(allMarkerLabels.length,5);
   for(let i=1;i<allMarkerLabels.length;i++)assert.ok(allMarkerLabels[i]-allMarkerLabels[i-1]>=12.9,JSON.stringify({frame,count,allMarkerLabels}));
   assert.ok(allMarkerLabels.every(y=>y>=12&&y<=425),JSON.stringify({frame,count,allMarkerLabels}));
  }
  for(const frame of ["daily","weekly","monthly"])for(const count of [20,80,200])await verify(page,frame,count);
  // Monthly candles omit the latest bucket; the previous daily close expands
  // the rendered scale. A drawing click must persist the price under that same
  // expanded scale, not the candle-only min/max.
  await page.locator("#chart-frame").selectOption("monthly");
  await page.locator("#chart-count").evaluate(el=>{el.value="20";el.dispatchEvent(new Event("input",{bubbles:true}));});
  await page.locator(".chart-drawing-toolbar select[aria-label='Drawing tool']").selectOption("horizontal");
  await page.locator('#chart-drawing-stage svg[aria-label="Interactive chart drawing layer"]').scrollIntoViewIfNeeded();
  const drawingPoint=await page.locator("#price-chart").evaluate(svg=>{
    const min=Number(svg.getAttribute("data-price-scale-min")),max=Number(svg.getAttribute("data-price-scale-max"));
    const price=110;
    if(!Number.isFinite(min)||!Number.isFinite(max)||max<=min||price<min||price>max)throw new Error("110 is outside the expanded chart scale");
    const y=310-(price-min)/(max-min)*290;
    const overlay=document.querySelector('#chart-drawing-stage svg[aria-label="Interactive chart drawing layer"]');
    const screen=new DOMPoint(500,y).matrixTransform(overlay.getScreenCTM());
    return {price,y,clientX:Math.round(screen.x),clientY:Math.round(screen.y)};
  });
  await page.locator("#price-chart").evaluate(svg=>{
    const overlay=document.querySelector('#chart-drawing-stage svg[aria-label="Interactive chart drawing layer"]');
    overlay.addEventListener("click",event=>{
      const min=Number(svg.getAttribute("data-price-scale-min")),max=Number(svg.getAttribute("data-price-scale-max"));
      const matrix=overlay.getScreenCTM(),q=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
      window.__clickedPrice=min+(310-q.y)/290*(max-min);
      window.__clickedHalfPixelPrice=(max-min)/(290*Math.abs(matrix.d))/2;
    },{capture:true,once:true});
  });
  const chartTopBefore=await page.locator("#price-chart").evaluate(svg=>svg.getBoundingClientRect().top);
  await page.mouse.move(drawingPoint.clientX,drawingPoint.clientY);
  const chartTopAfter=await page.locator("#price-chart").evaluate(svg=>svg.getBoundingClientRect().top);
  assert.ok(Math.abs(chartTopAfter-chartTopBefore)<0.1,JSON.stringify({chartTopBefore,chartTopAfter}));
  // A real uncaptured mouse gesture released outside the SVG must relinquish
  // pointer ownership so the next valid chart click is accepted.
  const drawingOverlay=page.locator('#chart-drawing-stage svg[aria-label="Interactive chart drawing layer"]');
  const overlayBox=await drawingOverlay.boundingBox();
  const beforeOutsideRelease=await page.evaluate(()=>JSON.parse(localStorage.getItem("nepse-chart-drawings-v2:NABIL")||"[]").length);
  await page.mouse.move(overlayBox.x+5,overlayBox.y+5);
  await page.mouse.down();
  await page.mouse.move(5,5);
  await page.mouse.up();
  await page.mouse.click(drawingPoint.clientX,drawingPoint.clientY);
  await page.waitForFunction(count=>JSON.parse(localStorage.getItem("nepse-chart-drawings-v2:NABIL")||"[]").length===count+1,beforeOutsideRelease);
  const savedDrawing=await page.evaluate(()=>JSON.parse(localStorage.getItem("nepse-chart-drawings-v2:NABIL")||"[]").find(d=>d.tool==="horizontal"));
  const actualClick=await page.evaluate(()=>({price:window.__clickedPrice,halfPixelPrice:window.__clickedHalfPixelPrice}));
  assert.ok(Math.abs(savedDrawing.points[0].price-actualClick.price)<1e-4,
    JSON.stringify({saved:savedDrawing.points[0].price,actualClick}));
  assert.ok(Math.abs(actualClick.price-110)<=actualClick.halfPixelPrice+0.05,
    JSON.stringify({expected:110,actualClick,drawingPoint}));

  assert.deepEqual(errors,[]);
  await context.close();
  const mobile=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const pageMobile=await mobile.newPage();pageMobile.on("pageerror",e=>errors.push(e.message));
  await pageMobile.goto("http://127.0.0.1:"+server.address().port+"/terminal/");
  await pageMobile.waitForFunction(()=>document.querySelectorAll("#phase1-symbol-options option").length===3);
  await pageMobile.locator("#chart-symbol").fill("NABIL");await pageMobile.locator("#chart-cutoff").fill(rows.at(-1).date+"T23:59");await pageMobile.locator("#chart-load").click();
  await pageMobile.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("NABIL · 6400 raw"));
  await verify(pageMobile,"daily",80);
  assert.deepEqual(errors,[]);
  await pageMobile.locator("#chart-symbol").fill("COLLISION");await pageMobile.locator("#chart-load").click();
  await pageMobile.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("COLLISION · 6400 raw"));
  await pageMobile.locator("#chart-frame").selectOption("daily");
  await pageMobile.locator("#chart-count").evaluate(el=>{el.value="80";el.dispatchEvent(new Event("input",{bubbles:true}));});
  const collision=await pageMobile.locator("#price-chart").evaluate(svg=>{
   const line=stroke=>Array.from(svg.querySelectorAll("line[stroke]")).filter(n=>n.getAttribute("stroke")===stroke).map(n=>({x1:Number(n.getAttribute("x1")),x2:Number(n.getAttribute("x2")),y:Number(n.getAttribute("y1")),dash:n.getAttribute("stroke-dasharray")}));
   const labels=Array.from(svg.querySelectorAll("text")).map(n=>({text:n.textContent,y:Number(n.getAttribute("y"))+3}));
   const axis=Array.from(svg.querySelectorAll("text")).filter(n=>Number(n.getAttribute("x"))===935).map(n=>({price:Number(n.textContent),y:Number(n.getAttribute("y"))-4}));
   return {session:line("#eab308"),visible:line("#60a5fa"),labels,axis};
  });
  const collisionY=price=>{const ticks=[...collision.axis].sort((a,b)=>a.price-b.price),lower=ticks.filter(x=>x.price<=price).at(-1),upper=ticks.find(x=>x.price>=price);assert.ok(lower&&upper);return lower.price===upper.price?lower.y:lower.y+(price-lower.price)*(upper.y-lower.y)/(upper.price-lower.price);};
  for(const [price,sessionText,visibleText,index] of [[110,"Latest session high","Visible high",0],[90,"Latest session low","Visible low",1]]){
   const session=collision.session[index],visible=collision.visible[index],sessionLabel=collision.labels.find(x=>x.text===sessionText),visibleLabel=collision.labels.find(x=>x.text===visibleText),y=collisionY(price);
   assert.ok(Math.abs(session.y-y)<.15);assert.ok(Math.abs(visible.y-y)<.15,"coincident marker lines must retain exact price y");
   assert.notEqual(session.x1,visible.x1,"coincident marker lines must occupy separate horizontal lanes");assert.notEqual(session.x2,visible.x2,"coincident marker lines must occupy separate horizontal lanes");
   assert.ok(sessionLabel&&visibleLabel);
   assert.ok(sessionLabel.y>=12&&sessionLabel.y<=425,JSON.stringify({sessionLabel,y}));
   assert.ok(visibleLabel.y>=12&&visibleLabel.y<=425&&Math.abs(visibleLabel.y-sessionLabel.y)>=12.9,JSON.stringify({visibleLabel,sessionLabel,y}));
  }
  // Unequal but transitively connected marker prices must share lanes,
  // while all line coordinates stay anchored to their exact price values.
  await pageMobile.locator("#chart-symbol").fill("NEAR");await pageMobile.locator("#chart-load").click();
  await pageMobile.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("NEAR · 6400 raw"));
  await pageMobile.locator("#chart-frame").selectOption("daily");
  await pageMobile.locator("#chart-count").evaluate(el=>{el.value="80";el.dispatchEvent(new Event("input",{bubbles:true}));});
  const near=await pageMobile.locator("#price-chart").evaluate(svg=>{
   const line=stroke=>Array.from(svg.querySelectorAll("line[stroke]")).filter(n=>n.getAttribute("stroke")===stroke).map(n=>({x1:Number(n.getAttribute("x1")),x2:Number(n.getAttribute("x2")),y:Number(n.getAttribute("y1")),y2:Number(n.getAttribute("y2"))}));
   const labels=Array.from(svg.querySelectorAll("text")).map(n=>({text:n.textContent,y:Number(n.getAttribute("y"))+3})).filter(n=>["Latest session high","Previous close","Visible high"].includes(n.text));
   const axis=Array.from(svg.querySelectorAll("text")).filter(n=>Number(n.getAttribute("x"))===935).map(n=>({price:Number(n.textContent),y:Number(n.getAttribute("y"))-4}));
   return {session:line("#eab308"),previous:line("#94a3b8"),visible:line("#60a5fa"),labels,axis};
  });
  const nearY=price=>{const ticks=[...near.axis].sort((a,b)=>a.price-b.price),lower=ticks.filter(x=>x.price<=price).at(-1),upper=ticks.find(x=>x.price>=price);assert.ok(lower&&upper);return lower.price===upper.price?lower.y:lower.y+(price-lower.price)*(upper.y-lower.y)/(upper.price-lower.price);};
  const upperMarkers=[near.session[0],near.previous[0],near.visible[0]];
  assert.deepEqual(upperMarkers.map(x=>({x1:x.x1,x2:x.x2})),[{x1:10,x2:316.6666666666667},{x1:316.6666666666667,x2:623.3333333333334},{x1:623.3333333333334,x2:930}]);
  for(const [marker,price] of [[near.session[0],110],[near.previous[0],110.7],[near.visible[0],111.4]])assert.ok(Math.abs(marker.y-nearY(price))<.15&&marker.y===marker.y2,"near-price marker lines must retain exact price y");
  const nearLabels=near.labels.map(x=>x.y).sort((a,b)=>a-b);
  assert.equal(nearLabels.length,3);
  for(let i=1;i<nearLabels.length;i++)assert.ok(nearLabels[i]-nearLabels[i-1]>=12.9,"transitively connected marker labels must occupy separate rows");
  assert.ok(nearLabels.every(y=>y>=12&&y<=288),"near-price labels must remain inside the SVG viewport");
  assert.deepEqual(errors,[]);
  await mobile.close();
  console.log("Chromium price markers: near-price lane separation, exact price alignment, previous-close out-of-range scaling, daily/weekly/monthly and 20/80/200 visible bars passed.");
 }finally{
  try{if(browser)await browser.close();}
  finally{await new Promise(resolve=>server.close(resolve));}
 }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
