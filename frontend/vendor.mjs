import {mkdir, copyFile, writeFile} from "node:fs/promises";

const root = new URL("./node_modules/lightweight-charts/", import.meta.url);
const out = new URL("./vendor/", import.meta.url);
await mkdir(out, {recursive: true});

// Required artefacts: the renderer bundle and the Apache-2.0 license text.
for (const name of ["dist/lightweight-charts.standalone.production.mjs", "LICENSE"]) {
  await copyFile(new URL(name, root), new URL(name.split("/").at(-1), out));
}

// lightweight-charts 5.0.0 publishes no separate NOTICE file. The terminal
// shows this file as attribution, so emit a truthful pointer instead of
// inventing a license notice (the Apache-2.0 LICENSE above is authoritative).
try {
  await copyFile(new URL("NOTICE", root), new URL("NOTICE", out));
} catch (error) {
  if (error.code !== "ENOENT") throw error;
  await writeFile(new URL("NOTICE", out),
    "Lightweight Charts™ by TradingView — https://www.tradingview.com/\n" +
    "Licensed under Apache-2.0; see LICENSE.\n" +
    "The npm distribution did not include a separate NOTICE file.\n");
}
