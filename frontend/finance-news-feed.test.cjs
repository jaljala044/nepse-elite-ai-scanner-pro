"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "finance-news-feed.js"), "utf8");
const endpoint = "https://kchakhabar.com/api/v1/today/finance.json?limit=24";
const storyUrl = "https://kchakhabar.com/story/2026/12/24/sample-finance-story?utm_source=kchakhabar_api&utm_medium=api&utm_campaign=today_v1";

function node(tag) {
  const listeners = {};
  return {
    tag, textContent: "", className: "", href: "", target: "", rel: "",
    disabled: false, attributes: {}, children: [],
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    async fire(type) {
      const results = [];
      for (const fn of listeners[type] || []) results.push(await fn());
      return results;
    },
    setAttribute(name, value) { this.attributes[name] = value; },
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = [...children]; }
  };
}

function fixture() {
  const button = node("button");
  const status = node("status");
  const host = node("div");
  const credit = node("a");
  const elements = {
    "finance-news-refresh": button,
    "finance-news-status": status,
    "finance-news-items": host,
    "finance-news-credit": credit
  };
  const store = new Map();
  const localStorage = {
    getItem(key) { return store.has(key) ? store.get(key) : null; },
    setItem(key, value) { store.set(key, String(value)); }
  };
  const document = {
    getElementById(id) { return elements[id] || null; },
    createElement(tag) { return node(tag); }
  };
  return {button, status, host, credit, store, document, window:{localStorage}};
}

const responsePayload = {
  channel: "finance",
  generated_at: "2026-12-24T10:00:00.000Z",
  story_count: 2,
  stories: [
    {
      id: "story-1",
      slug: "sample-finance-story",
      url: storyUrl,
      topic_en: "<img src=x onerror=alert(1)> NABIL finance update",
      topic_ne: null,
      summary_en: "A finance headline summary.",
      summary_ne: null,
      source_count: 3,
      first_reported: "2026-12-24T08:00:00.000Z",
      updated_at: "2026-12-24T09:00:00.000Z",
      sources: []
    },
    {
      id: "bad-host",
      url: "https://evil.example/story/not-trusted",
      topic_en: "Untrusted host",
      summary_en: "Must be withheld.",
      source_count: 1,
      first_reported: null,
      updated_at: "2026-12-24T09:00:00.000Z"
    }
  ]
};

async function createHarness(payload, fetchImpl) {
  const f = fixture();
  const calls = [];
  const fetcher = fetchImpl || (async (url, options) => {
    calls.push({url, options});
    return {ok:true, status:200, json:async()=>payload};
  });
  vm.runInNewContext(source, {
    document:f.document,
    window:f.window,
    URL,
    Date,
    Intl,
    AbortController,
    fetch:fetcher,
    setTimeout,
    clearTimeout
  });
  return {...f, calls};
}

async function main() {
  const app = await createHarness(responsePayload);
  assert.equal(app.calls.length, 0, "finance channel must not be fetched automatically on page load");
  assert.equal(app.button.disabled, false);
  await app.button.fire("click");
  assert.equal(app.calls.length, 1);
  assert.equal(app.calls[0].url, endpoint);
  assert.equal(app.calls[0].options.method, "GET");
  assert.equal(app.calls[0].options.mode, "cors");
  assert.equal(app.calls[0].options.credentials, "omit");
  assert.equal(app.calls[0].options.cache, "default");
  assert.equal(app.button.disabled, false);
  assert.equal(app.button.attributes["aria-busy"], "false");
  assert.match(app.status.textContent, /1 finance stories/);
  assert.match(app.status.textContent, /1 malformed item\(s\) were withheld/);
  assert.equal(app.host.children.length, 1, "non-canonical story hosts must be omitted");
  const card = app.host.children[0];
  const headline = card.children.find(child => child.tag === "h3").children[0];
  assert.equal(headline.textContent, responsePayload.stories[0].topic_en,
    "untrusted headline markup must be rendered as literal text");
  assert.equal(headline.href, storyUrl, "canonical API UTM link must be preserved verbatim");
  assert.equal(headline.target, "_blank");
  assert.equal(headline.rel, "noopener noreferrer");
  assert.ok(card.children.some(child => child.textContent === "A finance headline summary."));
  assert.equal(app.credit.href, "https://kchakhabar.com/");
  assert.equal(app.store.size, 1, "only the request timestamp may be stored");
  assert.ok([...app.store.values()][0], "request timestamp must be stored for rate limiting");

  await app.button.fire("click");
  assert.equal(app.calls.length, 1, "refreshes inside one minute must not call upstream again");
  assert.match(app.status.textContent, /rate-limited/);

  const invalid = await createHarness({
    channel:"international",
    generated_at:"2026-12-24T10:00:00.000Z",
    story_count:0,
    stories:[]
  });
  await invalid.button.fire("click");
  assert.match(invalid.status.textContent, /did not match the documented v1 contract/);
  assert.equal(invalid.host.children.length, 1);
  assert.match(invalid.host.children[0].textContent, /could not be validated/);

  const failed = await createHarness(null, async () => {
    throw new TypeError("Network unavailable");
  });
  await failed.button.fire("click");
  assert.match(failed.status.textContent, /Finance news unavailable/);
  assert.match(failed.host.children[0].textContent, /could not be validated/);

  console.log("Finance-channel news feed tests passed: manual fetch, schema/host validation, attribution, safe text rendering, UTM preservation, rate limiting and fail-closed errors.");
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
