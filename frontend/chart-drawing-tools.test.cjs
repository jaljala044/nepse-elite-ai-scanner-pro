"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = __dirname;
const drawing = fs.readFileSync(path.join(root, "chart-drawing-tools.js"), "utf8");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const build = fs.readFileSync(path.join(root, "build.mjs"), "utf8");
const chart = fs.readFileSync(path.join(root, "chart.js"), "utf8");
const requiredTools = [
  "trend","ray","extended","horizontal","h-ray","vertical","info-line","angle",
  "channel","disjoint-channel","reg-channel","flat-channel","fib","fib-ext","fib-fan","fib-arc","fib-circle","fib-channel","fib-speed","fib-wedge","fib-time",
  "rectangle","rotated-rectangle","ellipse","triangle","polygon","polyline","brush",
  "price-range","date-range","date-price","forecast-range","bar-pattern","long","short",
  "text","anchored-text","price-label","arrow","callout","flag","icon","pin","image",
  "sr-zone","sd-zone","order-block","breaker-block","mitigation-block","fvg","ifvg","liquidity","pd-array","inducement","swing","structure",
  "elliott","elliott-abc","abcd","xabcd","three-drives","cypher","hs"
];
for (const tool of requiredTools) assert.ok(drawing.includes('"'+tool+'"'), "missing drawing tool: "+tool);
for (const behavior of [
  'localStorage.setItem(session.key,next)', 'localStorage.getItem(storageKey)', 'pointermove',
  'pointerup', 'data-handle', 'function styleSelected', 'function history', 'if(S.locked||!S.selected)return;cancelGesture();commit();',
  'function reorder', 'function beginDrag', 'nepse-chart-data',
  'extendLeft', 'extendRight', 'STORE+S.symbol', 'panel.insertBefore(toolbar,wrap)',
  'flat-channel', 'S.lastStored', 'drawings changed in another tab', 'nextSymbol',
  'ev.detail.symbol', 'suppressClick', 'pointercancel', 'points.length!==required()',
  'p.date<S.rows[0].date', 'translateAnchor', 'function bucketForDate(date,frame)', 'bucketForDate(p.date,S.frame)', 'baseX+4*px', 'baseX-4*px'
]) assert.ok(drawing.includes(behavior), "missing drawing behavior: "+behavior);
assert.ok(!drawing.includes('d.frame===S.frame'), "drawings must remain visible across timeframes");
assert.ok(html.includes('src="chart-drawing-tools.js"'), "drawing module must load in the app");
assert.ok(build.includes('"chart-drawing-tools.js"'), "drawing module must be included in production build");
assert.ok(chart.includes("frame,symbol"), "chart data event must publish the loaded symbol identity");
console.log("Chart drawing toolkit contract: "+requiredTools.length+" tools and persistence/editing contracts passed.");


/* Exercise the actual rendering/translation expressions from the drawing module.
 * These are narrow geometry checks, not browser interaction acceptance. */
const vm = require("node:vm");
const fan = drawing.match(/case "fib-fan":case "fib-speed":case "fib-wedge":\{([^}]+\}\);)break;\}/);
assert.ok(fan, "Fibonacci guide renderer must be present");
function fanLines(x1,y1,x2,y2) {
  const lines = [];
  vm.runInNewContext(fan[1], {x1,y1,x2,y2,line:(...args)=>lines.push(args)});
  return lines;
}
assert.deepEqual(fanLines(10,20,30,60).at(-1), [10,20,30,60]);
assert.notDeepEqual(fanLines(10,20,30,60), fanLines(10,20,40,80));
const translation = drawing.slice(drawing.indexOf("  function translateAnchor("),drawing.indexOf("  function xy("));
const translate = vm.runInNewContext(translation+"\ntranslateAnchor");
const daily = ["2026-06-05","2026-06-08","2026-06-09","2026-06-10"].map(date=>({date}));
const nearest = rows=>date=>rows.reduce((best,row,i)=>Math.abs(Date.parse(row.date)-Date.parse(date))<Math.abs(Date.parse(rows[best].date)-Date.parse(date))?i:best,0);
const anchor={date:"2026-06-05",price:100};
const vertical=translate(anchor,0,5,daily,"daily",nearest(daily));
assert.equal(vertical.date,anchor.date);
assert.equal(vertical.price,105);
assert.equal(translate(anchor,1,0,daily,"daily",nearest(daily)).date,"2026-06-08");
assert.equal(translate({date:"2026-06-08",price:100},1,0,daily,"daily",nearest(daily)).date,"2026-06-09");
const weekly=["2026-06-05","2026-06-12","2026-06-19"].map(date=>({date}));
assert.equal(translate({date:"2026-06-10",price:100},1,0,weekly,"weekly",nearest(weekly)).date,"2026-06-17");
const monthly=["2026-04-30","2026-05-31","2026-06-30"].map(date=>({date}));
assert.equal(translate({date:"2026-05-29",price:100},1,0,monthly,"monthly",nearest(monthly)).date,"2026-06-28");
assert.ok(drawing.includes("i===S.drag.handle?move(v):v"));

assert.ok(drawing.includes('navigator.locks.request(session.key,{mode:"exclusive"}'));
assert.ok(drawing.includes('readStored(session.key,session.symbol)!==session.expected'));
assert.ok(drawing.includes('session.queue=session.queue.then'));
assert.ok(drawing.includes('if(storageSession===session)'));
assert.ok(drawing.includes('Safe cross-tab storage unavailable'));


/* Execute the actual persistence functions under a deterministic shared-lock
 * scheduler. This tests conflicting writes, not the browser's lock implementation. */
async function testPersistenceBehavior() {
  const source = drawing.slice(drawing.indexOf("  function readStored("),drawing.indexOf("  function loadSaved("));
  assert.ok(source.includes("function save()"));
  const store = new Map(), queues = new Map();
  const localStorage = {getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)};
  const locks = {request(k,options,fn){
    assert.equal(options.mode,"exclusive");
    const task=(queues.get(k)||Promise.resolve()).then(fn);
    queues.set(k,task.catch(()=>{}));
    return task;
  }};
  function tab(symbol, api=locks){
    const key="nepse-chart-drawings-v2:"+symbol;
    const ctx={storageSessions:new Map(),localStorage,navigator:{locks:api},status:{textContent:""},S:{symbol,lastStored:"[]"},snap:()=>ctx.next,next:"[]"};
    vm.createContext(ctx);
    vm.runInContext(source+"\nthis.storageSession={key:"+JSON.stringify(key)+",symbol:"+JSON.stringify(symbol)+",expected:readStored("+JSON.stringify(key)+","+JSON.stringify(symbol)+"),queue:Promise.resolve(),pending:0,latest:\"[]\"};this.saveDrawing=save;",ctx);
    return ctx;
  }
  const a=tab("AAA"),b=tab("AAA");
  a.next='[{"id":"a"}]';b.next='[{"id":"b"}]';
  a.saveDrawing();b.saveDrawing();
  await Promise.all([a.storageSession.queue,b.storageSession.queue]);
  assert.equal(store.get("nepse-chart-drawings-v2:AAA"),a.next);
  assert.match(b.status.textContent,/Save blocked/);
  a.next='[{"id":"a2"}]';a.saveDrawing();
  a.next='[{"id":"a3"}]';a.saveDrawing();
  await a.storageSession.queue;
  assert.equal(store.get("nepse-chart-drawings-v2:AAA"),a.next);
  const c=tab("BBB");c.next='[{"id":"c"}]';c.saveDrawing();
  await c.storageSession.queue;
  assert.equal(store.get("nepse-chart-drawings-v2:BBB"),c.next);
  assert.equal(store.get("nepse-chart-drawings-v2:AAA"),a.next);
  const unsupported=tab("CCC",null);unsupported.next='[{"id":"u"}]';unsupported.saveDrawing();
  assert.equal(store.has("nepse-chart-drawings-v2:CCC"),false);
  assert.match(unsupported.status.textContent,/memory only/);
  console.log("Drawing persistence behavior: conflict, sequential edits, symbol isolation and unsupported browser passed.");
}
testPersistenceBehavior().catch(error=>{console.error(error);process.exitCode=1;});


/* Execute the actual gesture callbacks in isolation, without claiming DOM acceptance. */
function testGestureCancellation() {
  const callbacks=new Map(),documentCallbacks=new Map(), original=[{date:"2026-06-05",price:100}], originalPath=[...original,{date:"2026-06-08",price:105}];
  const d={id:"a",points:[{date:"2026-06-09",price:200}],path:[]};
  const svgTarget={},ctx={S:{drawings:[d],drag:{id:"a",original,path:originalPath},pending:[{}],undo:["prior"],redo:["future"]},brush:[{},{}],svg:{addEventListener:(name,fn)=>callbacks.set(name,fn),contains:target=>target===svgTarget},document:{addEventListener:(name,fn)=>documentCallbacks.set(name,fn)},render:()=>ctx.renders++,renders:0,saves:0,adds:0,save:()=>ctx.saves++,add:()=>ctx.adds++,select:{value:"brush"},snap:()=>JSON.stringify(ctx.S.drawings)};
  vm.createContext(ctx);
  const start=drawing.indexOf("  let suppressClick=false;");
  const end=drawing.indexOf('svg.addEventListener("pointerleave"',start);
  assert.ok(start>=0&&end>start);
  vm.runInContext(drawing.slice(start,end),ctx);
  callbacks.get("pointercancel")();
  assert.deepEqual(d.points,original);
  assert.deepEqual(d.path,originalPath);
  assert.equal(ctx.S.drag,null);
  assert.equal(ctx.brush,null);
  assert.equal(ctx.S.pending.length,0);
  assert.equal(vm.runInContext("suppressClick",ctx),true);
  assert.deepEqual(ctx.S.undo,["prior"]);
  assert.deepEqual(ctx.S.redo,["future"]);
  assert.equal(ctx.renders,1);
  callbacks.get("pointerup")();
  assert.equal(ctx.saves,0);
  ctx.S.drag=null;ctx.brush=null;
  callbacks.get("pointerdown")({isPrimary:true,button:0,pointerId:77});
  assert.equal(vm.runInContext("clickPointer",ctx),77);
  documentCallbacks.get("pointerup")({pointerId:77,target:{outside:true}});
  assert.equal(vm.runInContext("clickPointer",ctx),null,"document-level pointerup must release an uncaptured gesture ended outside the SVG");
  assert.equal(ctx.adds,0);
  ctx.brush=[{},{}];ctx.select.value="fib-ext";
  callbacks.get("pointerup")();
  assert.equal(ctx.adds,0);
  assert.equal(ctx.brush,null);
  ctx.brush=[{},{}];ctx.select.value="brush";
  callbacks.get("pointerup")();
  assert.equal(ctx.adds,1);
  callbacks.get("pointerup")();
  assert.equal(ctx.adds,1);
  assert.ok(drawing.includes('select.addEventListener("change",()=>{cancelGesture();'));
  assert.ok(drawing.includes('if(nextSymbol!==S.loaded){cancelGesture();'));
  console.log("Drawing gesture cancellation and completion regressions passed.");
}
testGestureCancellation();

async function testPendingReload(){
  const source=drawing.slice(drawing.indexOf("  function key()"),drawing.indexOf("  function translateAnchor("));
  const store=new Map(), waiting=[];
  const ctx={STORE:"test:",S:{symbol:"AAA",drawings:[]},status:{},render(){},snap:()=>JSON.stringify(ctx.S.drawings),localStorage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)},navigator:{locks:{request(k,opts,fn){return new Promise(resolve=>waiting.push(()=>{fn();resolve();}));}}}};
  vm.createContext(ctx);
  vm.runInContext(source,ctx);
  ctx.loadSaved();
  ctx.S.drawings=[{id:"a",points:[{date:"2026-06-05",price:100}]}];
  ctx.save();
  const session=vm.runInContext("storageSession",ctx);
  ctx.S.symbol="BBB";ctx.loadSaved();
  ctx.S.symbol="AAA";ctx.loadSaved();
  assert.equal(vm.runInContext("storageSession",ctx),session);
  assert.equal(ctx.S.drawings[0].id,"a");
  await Promise.resolve();waiting.shift()();await session.queue;
  assert.equal(session.pending,0);
  assert.equal(store.get("test:AAA"),ctx.snap());
  ctx.S.drawings.push({id:"b",points:[{date:"2026-06-08",price:105}]});
  ctx.save();await Promise.resolve();waiting.shift()();await session.queue;
  assert.equal(JSON.parse(store.get("test:AAA")).length,2);
}
testPendingReload().catch(error=>{console.error(error);process.exitCode=1;});
assert.ok(drawing.includes('d.points=[{...d.path[0]},{...d.path[d.path.length-1]}]'));
