const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

(async () => {
  const fs = require("node:fs");
  const server = require("node:http").createServer((request, response) => {
    const name = new URL(request.url, "http://localhost").pathname.split("/").pop() || "index.html";
    const file = path.join(__dirname, "public-build", name);
    if (!fs.existsSync(file)) { response.writeHead(404).end(); return; }
    const types = { ".html":"text/html", ".css":"text/css", ".js":"text/javascript" };
    response.setHeader("Content-Type", types[path.extname(file)] || "text/plain");
    fs.createReadStream(file).pipe(response);
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const base = "http://127.0.0.1:" + server.address().port;
  let browser;
  try {
    browser = await chromium.launch({ executablePath: process.env.NEPSE_TEST_CHROMIUM || undefined });
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    let mode = "success";
    let request;
    let release;
    let scanCalls = 0;
    let invalidOverview = false;
    await page.route("**/v1/**", async route => {
      const path = new URL(route.request().url()).pathname;
      const fulfill = json => route.fulfill({ json });
      if (path === "/v1/research/readiness") return fulfill({mode:"research_only", candidate_equities:invalidOverview ? -1 : 281, canonical_reviewed_rows:12});
      if (path === "/v1/symbols") return fulfill({symbols:invalidOverview ? ["NABIL", null] : ["NABIL","HDL"]});
      if (path !== "/v1/scan") return route.fulfill({status:503, body:"Unavailable in test"});
      scanCalls++;
      request = route.request().postDataJSON();
      if (mode === "malformed") return route.fulfill({status:200,contentType:"application/json",body:"{"});
      if (mode === "error") return route.fulfill({status:503, body:"Unavailable in test"});
      if (mode === "empty") return fulfill({mode:"research_only", results:[]});
      if (mode === "hold") await new Promise(resolve => { release = resolve; });
      return fulfill({mode:"research_only", results:[
        {symbol:"NABIL",result_bucket:"research_only",data_status:"Reviewed",eligibility:{eligible:true},market_structure:{bias:"neutral"}},
        {symbol:"HDL",result_bucket:"unknown_results",status:"unknown_result",eligibility:{eligible:false,reasons:["no evidence"]}}
      ]});
    });
    await page.goto(base);
    await page.getByText("Research API connected.").waitFor();
    assert.equal(await page.locator("#equities").textContent(),"281");
    for (const [name, hash] of [["Pro Chart","chart"], ["Broker intelligence","broker-context"], ["Portfolio","portfolio"], ["Scanner","scanner"]]) {
      await page.getByRole("navigation").getByRole("link",{name,exact:true}).click();
      assert.equal(new URL(page.url()).hash, "#" + hash);
      assert.ok(await page.locator("#" + hash).isVisible());
    }
    await page.getByRole("link",{name:"Open scanner"}).click();
    assert.match(page.url(),/#scanner$/);
    await page.locator("#scan-symbols").fill(" nabil, HDL, NABIL ");
    await page.locator("#scan-symbols").press("Enter");
    await page.getByText("2 of 2 symbols").waitFor();
    assert.deepEqual(request,{symbols:["NABIL","HDL"],as_of:null});
    await page.locator("#scan-filter").selectOption("unknown_results");
    await page.getByText("1 of 2 symbols").waitFor();
    await page.getByRole("button",{name:"Inspect HDL evidence"}).click();
    await page.getByText("no evidence",{exact:true}).waitFor();
    assert.equal(await page.locator(":focus").textContent(),"HDL evidence");
    await page.locator("#scan-filter").selectOption("out_of_scope");
    await page.getByText("No results in this category.").waitFor();
    mode = "hold";
    await page.locator("#scan-run").click();
    const requestDeadline = Date.now() + 5000;
    while (!release && Date.now() < requestDeadline) await page.waitForTimeout(10);
    assert.ok(release, "delayed scan request did not arrive");
    assert.equal(await page.locator("#scan-results").getAttribute("aria-busy"),"true");
    assert.ok(await page.locator("#scan-run").isDisabled());
    const callsBeforeRepeat = scanCalls;
    await page.locator("#scan-symbols").press("Enter");
    assert.equal(scanCalls,callsBeforeRepeat);
    await page.locator("#scan-symbols").fill("HDL");
    release();
    await page.getByText("Inputs changed. Run scan again.").waitFor();
    assert.equal(await page.locator(".scan-table").count(),0);
    mode = "error";
    await page.locator("#scan-run").click();
    await page.getByText("Scan unavailable. HTTP 503").waitFor();
    assert.equal(await page.locator(".scan-table").count(),0);
    mode = "malformed";
    await page.locator("#scan-run").click();
    await page.getByText("Scan unavailable. Unexpected scanner response").waitFor();
    assert.equal(await page.locator("#scan-results").getAttribute("aria-busy"),"false");
    mode = "empty";
    await page.locator("#scan-run").click();
    await page.getByText("No symbols were returned for this scan.").waitFor();
    for (const width of [1440, 768, 390]) {
      await page.setViewportSize({width,height:900});
      await page.goto(base);
      await page.getByText("Research API connected.").waitFor();
      assert.ok(await page.locator("#overview").evaluate(element => element.scrollWidth <= element.clientWidth));
      assert.ok(await page.locator("#scan-run").isVisible());
    }
    invalidOverview = true;
    await page.locator("#refresh").click();
    await page.getByText("Readiness API connected; symbol service unavailable.").waitFor();
    assert.equal(await page.locator("#equities").textContent(),"—");
    assert.equal(await page.locator("#symbol-count").textContent(),"Unknown");
    if (process.env.NEPSE_AXE_PATH) {
      await page.addScriptTag({path:process.env.NEPSE_AXE_PATH});
      const checks = await page.evaluate(async () => {
        const result = await window.axe.run({include:[["#overview"],["#scanner"]]}, {
          runOnly:{type:"tag",values:["wcag2a","wcag2aa","wcag21a","wcag21aa"]}
        });
        return result.violations.map(({id, nodes}) => ({id, targets:nodes.map(node => node.target)}));
      });
      assert.deepEqual(checks,[]);
    }
    assert.deepEqual(errors,[]);
    console.log("Chromium passed: desktop and mobile overview, keyboard submit, request contract, filtering, detail focus, stale response, empty response, API failure.");
  } finally {
    await browser?.close();
    server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
