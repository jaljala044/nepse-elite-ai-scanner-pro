const assert = require("node:assert/strict");
const fs = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");

test("private web controls use the existing owner-scoped CRUD routes", async () => {
  const nodes = new Map();
  function element(tag = "div") {
    return {
      tagName: tag.toUpperCase(), elements: [], value: "", handlers: {},
      append() {}, replaceChildren() {},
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
  const window = {
    confirm: () => confirmRemoval,
    NepsePortfolioFormat: { money: value => value },
    NepsePortfolioAllocation: { allocation: () => [] }
  };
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
