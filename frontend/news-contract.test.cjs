"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const js = fs.readFileSync(path.join(root, "news.js"), "utf8");
const build = fs.readFileSync(path.join(root, "build.mjs"), "utf8");
assert.match(html, /href="#news"/, "news navigation must be present");
assert.match(html, /id="news-items"/, "market-wide headline list must exist");
assert.match(html, /id="news-publisher"/, "publisher filter must exist");
assert.match(html, /id="sd-button-news"/, "company news tab must exist");
assert.match(html, /id="sd-news-items"/, "company news list must exist");
assert.match(html, /src="news.js"/, "news module must be loaded");
assert.match(js, /fetch\("\/v1\/news\?"/, "news UI must use the backend headline API");
assert.match(js, /textContent/, "untrusted publisher content must use textContent");
assert.match(js, /nepse-chart-data/, "company headlines must follow the loaded chart symbol");
for (const category of ["Book closure", "Dividend / bonus", "AGM / SGM", "Rights shares", "Financial reports"]) {
  assert.ok(js.includes(category), "missing requested company-event category " + category);
}

assert.doesNotMatch(js, /innerHTML\s*=/, "untrusted content must never be inserted as HTML");
for (const publisher of ["Artha Kendra","Mero Lagani","ShareSansar","Nepali Paisa","Insurance Khabar","Bajarko Chirfar","Nepse Bajar"]) {
  assert.ok(html.includes(publisher) || js.includes(publisher), "missing publisher " + publisher);
}
assert.match(build, /"news\.js"/, "static build must include news.js");
console.log("Multi-publisher News UI contract checks passed.");
