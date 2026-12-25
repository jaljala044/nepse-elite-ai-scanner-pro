const MANIFEST = 'https://raw.githubusercontent.com/jaljala044/nepse-elite-ai-scanner-pro/main/data/reference/nepse_active_equity_manifest_2026-11-26.csv';
const HISTORY = 'https://raw.githubusercontent.com/jaljala044/nepse-smc-data/main/03_stock_charts_ohlcv/';
export type GithubBar = { date:string; open:number; high:number; low:number; close:number; volume:number };
export async function loadGithubUniverse(): Promise<{symbols:string[]; observedOn:string}> {
  const response = await fetch(MANIFEST, { headers:{Accept:'text/csv'} });
  if (!response.ok) throw new Error('GitHub candidate manifest unavailable');
  const lines = (await response.text()).trim().split(/\r?\n/);
  if (lines.length !== 282) throw new Error('Candidate manifest row count mismatch');
  const symbols = lines.slice(1).map(line => line.split(',')[0]);
  if (new Set(symbols).size !== 281 || symbols.some(s => !/^[A-Z0-9._-]{1,20}$/.test(s))) throw new Error('Candidate manifest failed validation');
  return {symbols: symbols.sort(), observedOn:'2026-11-26'};
}
export async function loadGithubHistory(symbol:string): Promise<{rows:GithubBar[]; latest:string}> {
  if (!/^[A-Z0-9.-]{1,16}$/.test(symbol)) throw new Error('Invalid symbol');
  const response = await fetch(HISTORY + encodeURIComponent(symbol) + '_OHLCV.csv');
  if (!response.ok) throw new Error('No GitHub history archive for ' + symbol);
  const lines = (await response.text()).trim().split(/\r?\n/);
  if (lines[0] !== 'Date,Open,High,Low,Close,Volume') throw new Error('Unexpected history schema');
  const rows:GithubBar[] = [];
  for (const line of lines.slice(1)) {
    const p=line.split(',');
    if(p.length!==6 || !/^\d{4}-\d{2}-\d{2}$/.test(p[0])) continue;
    const [open,high,low,close,volume]=p.slice(1).map(Number);
    if (![open,high,low,close,volume].every(Number.isFinite) || low<=0 || volume<0 || high<Math.max(open,close,low) || low>Math.min(open,close)) continue;
    rows.push({date:p[0],open,high,low,close,volume});
  }
  if(!rows.length) throw new Error('No valid archived rows for '+symbol);
  return {rows,latest:rows[rows.length-1].date};
}
