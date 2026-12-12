import { readFileSync } from "node:fs";

for (const asset of ["index.html", "historical-certification.js", "sw.js"]) {
  const built = `public-build/${asset}`;
  if (!readFileSync(asset).equals(readFileSync(built))) {
    console.error(`${built} differs from ${asset}. Rebuild and commit the asset.`);
    process.exitCode = 1;
  }
}
