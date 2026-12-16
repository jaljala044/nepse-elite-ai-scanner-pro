"use strict";
const assert=require("node:assert/strict");
const http=require("node:http");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");
const root=path.join(__dirname,"public-build");
const mime={".html":"text/html",".js":"application/javascript",".css":"text/css",".mjs":"application/javascript",".svg":"image/svg+xml"};
const rows=Array.from({length:400},(_,i)=>({date:new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10),open:100,high:110,low:90,close:100,volume:1000}));
rows[398]={...rows[398],open:250,high:260,low:240,close:250};
const server=http.createServer((req,res)=>{
 const url=new URL(req.url,"http://127.0.0.1");
 if(url.pathname==="/terminal"){res.writeHead(307,{Location:"/terminal/"});return res.end();}
 if(url.pathname==="/v1/data/NABIL"){res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"});return res.end(JSON.stringify({symbol:"NABIL",rows}));}
 if(url.pathname.startsWith("/v1/")){res.writeHead(404,{"Content-Type":"application/json"});return res.end(JSON.stringify({detail:"Not found"}));}
 const relative=url.pathname==="/terminal/"?"index.html":decodeURIComponent(url.pathname.replace(/^\/terminal\//,""));
 const file=path.resolve(root,relative);
 if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);return res.end("Not found");}
 res.writeHead(200,{"Content-Type":mime[path.extname(file)]||"application/octet-stream"});fs.createReadStream(file).pipe(res);
});
async function main(){
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 const browser=await chromium.launch({headless:true});
 try{
  const context=await browser.newContext({viewport:{width:1280,height:900}});
  const page=await context.newPage(),errors=[];page.on("pageerror",e=>errors.push(e.message));
  await page.goto("http://127.0.0.1:"+server.address().port+"/terminal/");
  await page.locator("#chart-symbol").fill("NABIL");await page.locator("#chart-load").click();
  await page.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("NABIL · 400 raw"));
  async function verify(target,frame,count){
   await target.locator("#chart-frame").selectOption(frame);
   await target.locator("#chart-count").evaluate((el,value)=>{el.value=String(value);el.dispatchEvent(new Event("input",{bubbles:true}));},count);
   const markers=await target.locator("#price-chart").evaluate(svg=>{
    const line=stroke=>Array.from(svg.querySelectorAll("line[stroke]")).filter(n=>n.getAttribute("stroke")===stroke).map(n=>({x1:Number(n.getAttribute("x1")),x2:Number(n.getAttribute("x2")),y:Number(n.getAttribute("y1")),y2:Number(n.getAttribute("y2")),dash:n.getAttribute("stroke-dasharray")}));
    const labels=Array.from(svg.querySelectorAll("text")).map(n=>({text:n.textContent,x:Number(n.getAttribute("x")),y:Number(n.getAttribute("y"))}));
    const axis=Array.from(svg.querySelectorAll("text")).filter(n=>Number(n.getAttribute("x"))===935).map(n=>({price:Number(n.textContent),y:Number(n.getAttribute("y"))}));
    return {session:line("#eab308"),visible:line("#60a5fa"),previous:line("#94a3b8"),labels,axis};
   });
   assert.equal(markers.session.length,2,JSON.stringify({frame,count,markers}));
   assert.equal(markers.visible.length,2,JSON.stringify({frame,count,markers}));
   assert.equal(markers.previous.length,1,JSON.stringify({frame,count,markers}));
   const priceY=price=>{const ticks=[...markers.axis].sort((a,b)=>a.price-b.price),lower=ticks.filter(x=>x.price<=price).at(-1),upper=ticks.find(x=>x.price>=price);assert.ok(lower&&upper,JSON.stringify({price,ticks}));return lower.price===upper.price?lower.y:lower.y+(price-lower.price)*(upper.y-lower.y)/(upper.price-lower.price);};
   assert.equal(markers.session[0].x1,10);assert.equal(markers.session[0].x2,frame==="daily"?930:470);
   assert.equal(markers.session[1].x1,10);assert.equal(markers.session[1].x2,470);
   for(const line of markers.session){assert.equal(line.dash,"none");assert.equal(line.y,line.y2);}
   assert.equal(markers.visible[0].x1,frame==="daily"?10:470);assert.equal(markers.visible[0].x2,930);
   assert.equal(markers.visible[1].x1,470);assert.equal(markers.visible[1].x2,930);
   for(const line of markers.visible){assert.equal(line.dash,"2 3");assert.equal(line.y,line.y2);}
   assert.ok(Math.abs(markers.session[0].y-priceY(110))<.15);assert.ok(Math.abs(markers.session[1].y-priceY(90))<.15);
   assert.ok(Math.abs(markers.visible[0].y-priceY(frame==="daily"?260:110))<.15);assert.ok(Math.abs(markers.visible[1].y-priceY(90))<.15);
   assert.equal(markers.previous[0].x1,10);assert.equal(markers.previous[0].x2,930);assert.equal(markers.previous[0].dash,"6 4");
   assert.ok(markers.previous[0].y>=20&&markers.previous[0].y<=310,JSON.stringify({frame,count,previous:markers.previous[0],axis:markers.axis}));
   assert.ok(Math.abs(markers.previous[0].y-priceY(250))<.15);
   const latest=markers.labels.find(x=>x.text==="Latest session high"),visible=markers.labels.find(x=>x.text==="Visible high");
   assert.ok(latest&&visible);if(frame==="daily")assert.notEqual(latest.y,visible.y);else{assert.notEqual(latest.x,visible.x);assert.equal(latest.y,visible.y);}
   assert.ok(markers.labels.some(x=>x.text==="Latest session low"));
   assert.ok(markers.labels.some(x=>x.text==="Visible low"));
  }
  for(const frame of ["daily","weekly","monthly"])for(const count of [20,80,200])await verify(page,frame,count);
  assert.deepEqual(errors,[]);
  await context.close();
  const mobile=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const pageMobile=await mobile.newPage();pageMobile.on("pageerror",e=>errors.push(e.message));
  await pageMobile.goto("http://127.0.0.1:"+server.address().port+"/terminal/");
  await pageMobile.locator("#chart-symbol").fill("NABIL");await pageMobile.locator("#chart-load").click();
  await pageMobile.waitForFunction(()=>document.querySelector("#chart-status")?.textContent.includes("NABIL · 400 raw"));
  await verify(pageMobile,"daily",80);
  assert.deepEqual(errors,[]);
  await mobile.close();
  console.log("Chromium price markers: coincident high/low line separation, label separation, exact price alignment, previous-close dash, daily/weekly/monthly and 20/80/200 visible bars passed.");
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>server.close());
