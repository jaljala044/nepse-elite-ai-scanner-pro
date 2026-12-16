import {mkdir,copyFile,rm,writeFile} from "node:fs/promises";
const root=new URL("./",import.meta.url);
const out=new URL("public-build/",root);
await rm(out,{recursive:true,force:true});
await mkdir(new URL("vendor/",out),{recursive:true});
await mkdir(new URL("icons/",out),{recursive:true});
for(const name of ["index.html", "styles.css", "phase1-shell.css", "phase1-shell.js", "app.js", "indicators.js", "chart.js", "lightweight.js", "actual-profile.js", "scanner.js", "broker-strategy.js", "reliability.js", "unified-coverage.js", "broker-context.js", "portfolio-format.js", "portfolio-allocation.js", "portfolio.js", "v31-research.js", "agent6-market.js", "release-status.js", "historical-certification.js", "financial-dashboard.js", "live.js", "stock-details.js", "news.js", "manifest.webmanifest", "sw.js"]){
 await copyFile(new URL(name,root),new URL(name,out));
}
for(const name of ["icon-192.png","icon-512.png","icon-maskable-512.png"]){
 await copyFile(new URL("icons/"+name,root),new URL("icons/"+name,out));
}
for(const name of ["dist/lightweight-charts.standalone.production.mjs","LICENSE"]){
 await copyFile(new URL("node_modules/lightweight-charts/"+name,root),new URL("vendor/"+name.split("/").at(-1),out));
}
try { await copyFile(new URL("node_modules/lightweight-charts/NOTICE",root),new URL("vendor/NOTICE",out)); } catch(e) { if(e.code!=="ENOENT")throw e; await writeFile(new URL("vendor/NOTICE",out),"Lightweight Charts™ by TradingView — https://www.tradingview.com/\nLicensed under Apache-2.0; see LICENSE.\nThe npm distribution did not include a separate NOTICE file.\n"); }
