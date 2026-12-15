import { strict as assert } from "node:assert";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const assets = ["index.html", "historical-certification.js", "sw.js"];
const guard = fileURLToPath(new URL("./check-certification-assets.mjs", import.meta.url));

test("checks committed certification assets before a build can replace them", (t) => {
  const cwd = mkdtempSync(join(tmpdir(), "certification-assets-"));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const built = join(cwd, "public-build");
  mkdirSync(built);
  for (const asset of assets) {
    writeFileSync(join(cwd, asset), "current\n");
    writeFileSync(join(built, asset), "current\n");
  }

  const check = () => spawnSync(process.execPath, [guard], { cwd, encoding: "utf8" });
  const current = check();
  assert.equal(current.status, 0, current.stderr);

  for (const asset of assets) {
    const path = join(built, asset);
    writeFileSync(path, "stale\n");
    const stale = check();
    assert.equal(stale.status, 1, stale.stderr);
    assert.ok(stale.stderr.includes(`public-build/${asset} differs`), stale.stderr);
    writeFileSync(path, "current\n");
  }

  rmSync(join(built, "sw.js"));
  const missing = check();
  assert.equal(missing.status, 1, missing.stderr);
  assert.ok(missing.stderr.includes("public-build/sw.js"), missing.stderr);
});
