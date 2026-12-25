import {mkdir,copyFile,rm,writeFile} from "node:fs/promises";
const root=new URL("./",import.meta.url);
const out=new URL("public-build/",root);
await rm(out,{recursive:true,force:true});
await mkdir(new URL("vendor/",out),{recursive:true});
for(const name of ["index.html","styles.css","phase1-shell.css","phase1-shell.js","stock-detail-tabs.js","github-data.js","app.js","indicators.js","stock-overview.js","chart.js","chart-drawing-tools.js","lightweight.js","actual-profile.js","scanner.js","broker-strategy.js","reliability.js","unified-coverage.js","market-wide-scanner.js","broker-context.js","broker-layouts.js","portfolio-format.js","portfolio-allocation.js","portfolio-break-even.js","portfolio.js","news.js","finance-news-feed.js","pwa.js","service-worker.js","manifest.webmanifest","app-icon.svg","app-icon-192.png","app-icon-512.png"]){
 await copyFile(new URL(name,root),new URL(name,out));
}
for(const name of ["dist/lightweight-charts.standalone.production.mjs","LICENSE"]){
 await copyFile(new URL("node_modules/lightweight-charts/"+name,root),new URL("vendor/"+name.split("/").at(-1),out));
}
try { await copyFile(new URL("node_modules/lightweight-charts/NOTICE",root),new URL("vendor/NOTICE",out)); } catch(e) { if(e.code!=="ENOENT")throw e; await writeFile(new URL("vendor/NOTICE",out),"Lightweight Charts™ by TradingView — https://www.tradingview.com/\nLicensed under Apache-2.0; see LICENSE.\nThe npm distribution did not include a separate NOTICE file.\n"); }
