const assert = require("node:assert/strict");
const fs = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");

function portfolioWindow(confirm = () => true) {
  return Object.assign(new EventTarget(), {
    confirm,
    NepsePortfolioFormat: { money: value => value },
    NepsePortfolioAllocation: { allocation: () => [] }
  });
}

test("private web controls use the existing owner-scoped CRUD routes", async () => {
  const nodes = new Map();
  function element(tag = "div") {
    return {
      tagName: tag.toUpperCase(), elements: [], value: "", handlers: {},
      append() {}, replaceChildren() {},
      insertRow() { return element(); },
      createTHead() { return element(); },
      createTBody() { return element(); },
      addEventListener(name, handler) { this.handlers[name] = handler; }
    };
  }
  function byId(id) {
    if (!nodes.has(id)) nodes.set(id, element(id === "portfolio-create" || id === "portfolio-edit" ? "form" : "div"));
    return nodes.get(id);
  }
  const calls = [];
  let portfolio;
  let authorized = true;
  let confirmRemoval = false;
  let failPatch = false;
  let gatePost = true;
  let pending;
  const fetch = async (path, options) => {
    const payload = options.body ? JSON.parse(options.body) : undefined;
    calls.push({ path, method: options.method, payload, options });
    let status = 200;
    let result;
    if (!authorized) status = 401;
    else if (failPatch && options.method === "PATCH") {
      status = 500;
      result = { detail: "simulated failure" };
    } else if (options.method === "POST") {
      if (gatePost) {
        gatePost = false;
        await new Promise(resolve => { pending = resolve; });
      }
      portfolio = { id: "portfolio-1", name: payload.name };
      result = portfolio;
      status = 201;
    } else if (options.method === "PATCH") {
      portfolio = { ...portfolio, name: payload.name };
      result = portfolio;
    } else if (options.method === "DELETE") {
      portfolio = undefined;
      status = 204;
    } else if (path === "/v1/portfolios") result = { portfolios: portfolio ? [portfolio] : [] };
    else result = path.endsWith("portfolio-1") ? portfolio : {};
    return { status, ok: status < 400, json: async () => {
      assert.notEqual(status, 204);
      return result;
    }};
  };
  const window = portfolioWindow(() => confirmRemoval);
  vm.runInNewContext(fs.readFileSync(require.resolve("./portfolio.js"), "utf8"), {
    document: { getElementById: byId, createElement: element }, window, fetch, AbortSignal
  });
  await new Promise(setImmediate);
  assert.equal(byId("portfolio-create").hidden, false);
  assert.equal(byId("portfolio-edit").hidden, true);
  const event = { preventDefault() {} };
  byId("portfolio-create-name").value = " Research ";
  const first = byId("portfolio-create").handlers.submit(event);
  await byId("portfolio-create").handlers.submit(event);
  assert.equal(calls.filter(call => call.method === "POST").length, 1);
  pending();
  await first;
  assert.equal(byId("portfolio-edit").hidden, false);
  assert.equal(byId("portfolio-edit-name").value, "Research");

  byId("portfolio-edit-name").value = "Retirement";
  await byId("portfolio-edit").handlers.submit(event);
  assert.equal(byId("portfolio-name").textContent, "Retirement");
  await byId("portfolio-delete").handlers.click();
  assert.equal(calls.some(call => call.method === "DELETE"), false);
  confirmRemoval = true;
  await byId("portfolio-delete").handlers.click();
  assert.equal(byId("portfolio-edit").hidden, true);

  const writes = calls.filter(call => call.method !== "GET");
  assert.deepEqual(writes.map(({ method, path, payload }) => [method, path, payload]), [
    ["POST", "/v1/portfolios", { name: "Research" }],
    ["PATCH", "/v1/portfolios/portfolio-1", { name: "Retirement" }],
    ["DELETE", "/v1/portfolios/portfolio-1", undefined]
  ]);
  assert.ok(writes.every(call => call.options.credentials === "same-origin" && call.options.cache === "no-store"));
  authorized = false;
  await byId("portfolio-refresh").handlers.click();
  assert.equal(byId("portfolio-create").hidden, true);
  assert.match(byId("portfolio-status").textContent, /Private session unavailable/);

  authorized = true;
  await byId("portfolio-refresh").handlers.click();
  assert.equal(byId("portfolio-create").hidden, false);
  byId("portfolio-create-name").value = "Second";
  await byId("portfolio-create").handlers.submit(event);
  assert.equal(byId("portfolio-edit").hidden, false);

  failPatch = true;
  byId("portfolio-edit-name").value = "Broken";
  await byId("portfolio-edit").handlers.submit(event);
  assert.match(byId("portfolio-status").textContent, /HTTP 500/);
  assert.equal(byId("portfolio-refresh").disabled, false);
  failPatch = false;
  byId("portfolio-edit-name").value = "Fixed";
  await byId("portfolio-edit").handlers.submit(event);
  assert.equal(byId("portfolio-name").textContent, "Fixed");
  assert.equal(calls.filter(call => call.method === "PATCH").length, 3);
});

function portfolioDocument() {
  const nodes = new Map();
  function element(tag = "div") {
    return {
      tagName: tag.toUpperCase(), elements: [], value: "", handlers: {},
      hidden: false, disabled: false,
      children: [],
      append(...children) { this.children.push(...children); },
      replaceChildren(...children) { this.children = children; },
      insertRow() { return element(); },
      createTHead() { return element(); },
      createTBody() { return element(); },
      addEventListener(name, handler) { this.handlers[name] = handler; }
    };
  }
  function byId(id) {
    if (!nodes.has(id)) nodes.set(id, element(
      ["portfolio-create", "portfolio-edit", "portfolio-transaction", "portfolio-preference"].includes(id) ? "form" : "div"));
    return nodes.get(id);
  }
  return { getElementById: byId, createElement: element };
}

test("transaction and preference forms use owner-scoped mutation routes", async () => {
  const document = portfolioDocument();
  const byId = document.getElementById;
  const writes = [];
  let loseTransactionReply = true;
  const portfolio = { id: "portfolio-1", name: "Core" };
  const fetch = async (path, options) => {
    const payload = options.body ? JSON.parse(options.body) : undefined;
    if (options.method !== "GET") writes.push({ path, method: options.method, payload });
    let result = {};
    if (path === "/v1/portfolios") result = { portfolios: [portfolio] };
    else if (path === "/v1/portfolios/portfolio-1") result = portfolio;
    else if (path === "/v1/portfolios/portfolio-1/positions") result = { positions: [], valuation_note: "n/a" };
    else if (path.endsWith("/transactions") && options.method === "POST") {
      if (loseTransactionReply) {
        loseTransactionReply = false;
        throw new Error("Transaction reply lost");
      }
      result = { id: "tx-1" };
    }
    else if (path.endsWith("/transactions")) result = { transactions: [] };
    else if (path.endsWith("/preferences")) result = { preferences: [] };
    return { status: options.method === "POST" ? 201 : 200, ok: true, json: async () => result };
  };
  const window = portfolioWindow();
  vm.runInNewContext(fs.readFileSync(require.resolve("./portfolio.js"), "utf8"), {
    document, window, fetch, AbortSignal
  });
  await new Promise(setImmediate);
  await new Promise(setImmediate);
  assert.equal(byId("portfolio-entry").hidden, false);
  const event = { preventDefault() {} };

  byId("portfolio-tx-symbol").value = " nabil ";
  byId("portfolio-tx-side").value = "BUY";
  byId("portfolio-tx-quantity").value = "10";
  byId("portfolio-tx-price").value = "123.45";
  byId("portfolio-tx-date").value = "2026-11-30";
  byId("portfolio-tx-fees").value = "5";
  await byId("portfolio-transaction").handlers.submit(event);
  assert.equal(writes.length, 1);
  assert.equal(byId("portfolio-tx-symbol").value, " nabil ");
  await byId("portfolio-transaction").handlers.submit(event);
  assert.equal(writes.length, 2);
  assert.deepEqual(writes[0], writes[1]);
  assert.equal(writes[0].method, "POST");
  assert.equal(writes[0].path, "/v1/portfolios/portfolio-1/transactions");
  assert.equal(writes[0].payload.symbol, "NABIL");
  assert.equal(writes[0].payload.side, "BUY");
  assert.equal(writes[0].payload.quantity, "10");
  assert.equal(writes[0].payload.price, "123.45");
  assert.equal(writes[0].payload.trade_date, "2026-11-30");
  assert.equal(writes[0].payload.fees, "5");
  assert.ok(writes[0].payload.idempotency_key.length > 0);
  assert.equal(byId("portfolio-tx-symbol").value, "");

  byId("portfolio-pref-symbol").value = "nabil";
  byId("portfolio-pref-horizon").value = "long_term";
  byId("portfolio-pref-risk").value = "balanced";
  await byId("portfolio-preference").handlers.submit(event);
  assert.equal(writes.length, 3);
  assert.equal(writes[2].method, "PUT");
  assert.equal(writes[2].path, "/v1/portfolios/portfolio-1/preferences/NABIL");
  assert.deepEqual(writes[2].payload, { horizon: "long_term", risk_preference: "balanced" });

  byId("portfolio-tx-quantity").value = "0";
  byId("portfolio-tx-price").value = "10";
  byId("portfolio-tx-date").value = "2026-11-30";
  await byId("portfolio-transaction").handlers.submit(event);
  assert.equal(writes.length, 3);
});

test("pagehide clears the previous portfolio and pageshow revalidates a cached page", async () => {
  const document = portfolioDocument();
  const byId = document.getElementById;
  const window = portfolioWindow();
  const oldPortfolio = { id: "old", name: "Old private portfolio" };
  const newPortfolio = { id: "new", name: "New private portfolio" };
  let portfolio = oldPortfolio;
  let listCalls = 0;
  let releaseStaleResponse;
  let staleBodyReads = 0;
  const response = data => ({ status: 200, ok: true, json: async () => data });
  const fetch = async path => {
    if (path === "/v1/portfolios") {
      listCalls++;
      return response({ portfolios: [portfolio] });
    }
    if (path === "/v1/portfolios/old" && listCalls === 3) {
      return new Promise(resolve => {
        releaseStaleResponse = () => resolve({
          status: 200,
          ok: true,
          json: async () => {
            staleBodyReads++;
            return oldPortfolio;
          }
        });
      });
    }
    const detail = path === "/v1/portfolios/" + portfolio.id ? portfolio : {};
    return response(detail);
  };
  vm.runInNewContext(fs.readFileSync(require.resolve("./portfolio.js"), "utf8"), {
    document, window, fetch, AbortSignal
  });
  await new Promise(setImmediate);
  assert.equal(byId("portfolio-name").textContent, oldPortfolio.name);
  assert.equal(byId("portfolio-edit").hidden, false);
  assert.equal(byId("portfolio-select").children.length, 1);

  window.dispatchEvent(new Event("pagehide"));
  assert.equal(byId("portfolio-select").children.length, 0);
  assert.equal(byId("portfolio-name").textContent, "No portfolio selected");
  assert.equal(byId("portfolio-edit").hidden, true);
  assert.equal(byId("portfolio-entry").hidden, true);
  assert.match(byId("portfolio-status").textContent, /Private session unavailable/);

  window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: false }));
  assert.equal(listCalls, 1);
  window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
  await new Promise(setImmediate);
  assert.equal(listCalls, 2);
  assert.equal(byId("portfolio-name").textContent, oldPortfolio.name);

  const pendingRefresh = byId("portfolio-refresh").handlers.click();
  await new Promise(setImmediate);
  assert.equal(typeof releaseStaleResponse, "function");
  window.dispatchEvent(new Event("pagehide"));
  portfolio = newPortfolio;
  window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
  await new Promise(setImmediate);
  assert.equal(listCalls, 4);
  assert.equal(byId("portfolio-name").textContent, newPortfolio.name);

  releaseStaleResponse();
  await pendingRefresh;
  assert.equal(staleBodyReads, 0);
  assert.equal(byId("portfolio-name").textContent, newPortfolio.name);
});
