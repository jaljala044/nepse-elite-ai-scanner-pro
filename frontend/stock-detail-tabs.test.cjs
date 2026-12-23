"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync(path.join(__dirname, "stock-detail-tabs.js"), "utf8");
const keys = ["overview", "chart", "ai", "financials", "broker", "floorsheet"];
function node(tag) {
  const listeners = {};
  return {
    tag, textContent: "", children: [], dataset: {}, attributes: {}, tabIndex: -1,
    classList: {add(value){this[value]=true;}, remove(value){delete this[value];}},
    addEventListener(type, fn){(listeners[type] ||= []).push(fn);},
    fire(type, event={}){for(const fn of listeners[type] || [])fn(event);},
    append(...children){this.children.push(...children);},
    replaceChildren(...children){this.children=[...children];},
    setAttribute(name,value){this.attributes[name]=value;},
    focus(){this.focused=true;}
  };
}
const root=node("tablist"), panel=node("tabpanel"), status=node("status");
root.querySelectorAll=()=>root.children;
const tabs=keys.map(key=>{const tab=node("button");tab.dataset.stockTab=key;root.children.push(tab);return tab;});
const documentListeners={};
const document={
  getElementById(id){
    if(id==="stock-detail-tabs")return root;
    if(id==="stock-detail-tab-panel")return panel;
    if(id==="stock-detail-selection-status")return status;
    if(id==="stock-overview-date")return {textContent:"2026-12-22"};
    if(id==="profile-status")return {textContent:"Partial source coverage"};
    return null;
  },
  createElement:node,
  addEventListener(type,fn){(documentListeners[type] ||= []).push(fn);}
};
vm.runInNewContext(source,{document});
function panelText(){const read=node=>String(node.textContent||"")+" "+(node.children||[]).map(read).join(" ");return panel.children.map(read).join(" ");}
assert.equal(tabs.length,6);
assert.equal(tabs[0].attributes["aria-selected"],"true");
assert.equal(panel.dataset.activeView,"overview");
documentListeners["nepse:symbol-open"][0]({detail:{symbol:"NABIL"}});
assert.match(status.textContent,/NABIL/);
assert.match(panelText(),/NABIL/);
tabs[3].fire("click");
assert.equal(panel.dataset.activeView,"financials");
assert.equal(tabs[3].attributes["aria-selected"],"true");
assert.match(panelText(),/UNKNOWN/);
assert.match(panelText(),/financial-report feed/);
tabs[2].fire("click");
assert.match(panelText(),/recommendations are disabled/);
tabs[4].fire("click");
assert.equal(panel.dataset.activeView,"broker");
assert.match(panelText(),/Reviewed broker evidence is unavailable/);
tabs[5].fire("click");
assert.equal(panel.dataset.activeView,"floorsheet");
assert.match(panelText(),/not proof of zero market trades/);
assert.match(panelText(),/Partial source coverage/);
let prevented=false;
tabs[0].fire("keydown",{key:"ArrowRight",preventDefault(){prevented=true;}});
assert.equal(prevented,true);
assert.equal(panel.dataset.activeView,"chart");
assert.equal(tabs[1].focused,true);
tabs[1].fire("keydown",{key:"End",preventDefault(){}});
assert.equal(panel.dataset.activeView,"floorsheet");
documentListeners["nepse:symbol-open"][0]({detail:{symbol:"<invalid>"}});
assert.doesNotMatch(panelText(),/NABIL/);
console.log("Six equity-detail tabs and keyboard-navigation tests passed.");
