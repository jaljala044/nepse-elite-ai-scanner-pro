"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "broker-layouts.js"), "utf8");
const ids = [
  "broker-symbol", "broker-start", "broker-end", "broker-filter",
  "broker-context-mode", "broker-context-symbol", "broker-ledger-date", "broker-ledger-window"
];
const fields = Object.fromEntries(ids.map(id => [id, {value:""}]));
fields["broker-symbol"].value = "NABIL";
fields["broker-start"].value = "2026-01-01";
fields["broker-end"].value = "2026-12-01";
fields["broker-filter"].value = "buy";
fields["broker-context-mode"].value = "ledger";
fields["broker-context-symbol"].value = "NABIL";
fields["broker-ledger-date"].value = "2026-12-18";
fields["broker-ledger-window"].value = "monthly";
fields["broker-layout-name"] = {value:"Swing broker view"};
fields["broker-layout-list"] = {value:"", options:[], replaceChildren(fragment){this.options=fragment.children;}};
fields["broker-layout-status"] = {textContent:""};
for (const id of ["broker-layout-save","broker-layout-load","broker-layout-delete"]) fields[id] = {listeners:{},addEventListener(type,fn){this.listeners[type]=fn;},fire(type="click"){this.listeners[type]({currentTarget:this});}};
const store = new Map();
const localStorage = {getItem:key=>store.get(key)??null,setItem:(key,value)=>store.set(key,value)};
function element(tag){return {tag,textContent:"",value:"",children:[],append(...items){this.children.push(...items);}};}
const document = {
  getElementById:id=>fields[id]||null,
  createElement:element,
  createDocumentFragment:()=>({children:[],append(item){this.children.push(item);}})
};
class FakeEvent {constructor(type,options){this.type=type;this.bubbles=options?.bubbles||false;}}
for(const id of ids)fields[id].dispatchEvent=event=>{fields[id].lastChange=event.type;};
vm.runInNewContext(source,{document,localStorage,Event:FakeEvent,Date});

fields["broker-layout-save"].fire();
assert.match(fields["broker-layout-status"].textContent,/saved in this browser/i);
const raw=JSON.parse(store.get("nepse.broker.research-layouts.v1"));
assert.equal(raw.length,1);
assert.equal(raw[0].values["broker-symbol"],"NABIL");
assert.equal(Object.hasOwn(raw[0].values,"broker-context-token"),false);
assert.equal(Object.hasOwn(raw[0].values,"broker-context-file"),false);

fields["broker-layout-name"].value="swing BROKER view";
fields["broker-layout-save"].fire();
assert.match(fields["broker-layout-status"].textContent,/already exists/i);
assert.equal(JSON.parse(store.get("nepse.broker.research-layouts.v1")).length,1);

fields["broker-layout-name"].value="Invalid mode";
fields["broker-context-mode"].value="execute";
fields["broker-layout-save"].fire();
assert.match(fields["broker-layout-status"].textContent,/unsupported broker-context-mode/i);
assert.equal(JSON.parse(store.get("nepse.broker.research-layouts.v1")).length,1);
fields["broker-context-mode"].value="ledger";
fields["broker-layout-name"].value="Invalid date";
fields["broker-start"].value="01/01/2026";
fields["broker-layout-save"].fire();
assert.match(fields["broker-layout-status"].textContent,/invalid date/i);
assert.equal(JSON.parse(store.get("nepse.broker.research-layouts.v1")).length,1);
fields["broker-start"].value="2026-01-01";

fields["broker-start"].value="2026-02-30";
fields["broker-layout-name"].value="Impossible date";
fields["broker-layout-save"].fire();
assert.match(fields["broker-layout-status"].textContent,/invalid date/i);
fields["broker-start"].value="2026-01-01";

const key="nepse.broker.research-layouts.v1";
store.set(key,JSON.stringify([{...raw[0],values:{...raw[0].values,"broker-context-token":"must-not-persist"}}]));
fields["broker-layout-name"].value="Unexpected credential";
fields["broker-layout-save"].fire();
assert.match(fields["broker-layout-status"].textContent,/unexpected keys/i);
assert.equal(JSON.parse(store.get(key))[0].values["broker-context-token"],"must-not-persist");
store.set(key,JSON.stringify([{...raw[0],credential:"must-not-persist"}]));
fields["broker-layout-name"].value="Unexpected row field";
fields["broker-layout-save"].fire();
assert.match(fields["broker-layout-status"].textContent,/Saved broker layouts are invalid/i);
store.set(key,JSON.stringify(raw));

fields["broker-symbol"].value="ADBL";
fields["broker-context-symbol"].value="ADBL";
fields["broker-layout-list"].value=raw[0].id;
fields["broker-layout-load"].fire();
assert.equal(fields["broker-symbol"].value,"NABIL");
assert.equal(fields["broker-context-symbol"].value,"NABIL");
assert.equal(fields["broker-context-mode"].lastChange,"change");
assert.match(fields["broker-layout-status"].textContent,/Loaded broker layout/i);

fields["broker-layout-delete"].fire();
assert.equal(JSON.parse(store.get("nepse.broker.research-layouts.v1")).length,0);
assert.match(fields["broker-layout-status"].textContent,/deleted from this browser/i);
console.log("Broker research layout persistence tests passed.");