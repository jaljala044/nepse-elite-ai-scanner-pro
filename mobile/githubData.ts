const MANIFEST = 'https://raw.githubusercontent.com/jaljala044/nepse-elite-ai-scanner-pro/main/data/reference/nepse_active_equity_manifest_2026-11-26.csv';
const HISTORY = 'https://raw.githubusercontent.com/jaljala044/nepse-smc-data/main/03_stock_charts_ohlcv/';
const MANIFEST_HEADER = 'symbol,security_id,security_name,sector,instrument_type,status,observed_on,source,source_url,source_snapshot_sha256';

export type GithubBar = {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

export async function loadGithubUniverse(): Promise<{ symbols: string[]; observedOn: string }> {
  const response = await fetch(MANIFEST, { headers: { Accept: 'text/csv' } });
  if (!response.ok) throw new Error('GitHub candidate manifest unavailable');

  const lines = (await response.text()).trim().split(/\r?\n/);
  if (lines[0] !== MANIFEST_HEADER || lines.length !== 282) {
    throw new Error('Candidate manifest schema or row count mismatch');
  }

  const symbols: string[] = [];
  for (const line of lines.slice(1)) {
    const columns = line.split(',');
    const symbol = columns[0];
    if (
      columns.length !== 10 ||
      typeof symbol !== 'string' ||
      !/^[A-Z0-9._-]{1,20}$/.test(symbol) ||
      columns[4] !== 'Equity' ||
      columns[5] !== 'Active' ||
      columns[6] !== '2026-11-26' ||
      columns[7] !== 'NepseAlpha'
    ) {
      throw new Error('Candidate manifest row failed validation');
    }
    symbols.push(symbol);
  }

  if (symbols.length !== 281 || new Set(symbols).size !== 281) {
    throw new Error('Candidate manifest contains missing or duplicate symbols');
  }

  return { symbols: symbols.sort(), observedOn: '2026-11-26' };
}

function validCutoff(cutoff: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(cutoff)) return false;
  const parts = cutoff.split('-');
  if (parts.length !== 3) return false;
  const year = Number(parts[0]);
  const month = Number(parts[1]);
  const day = Number(parts[2]);
  if (![year, month, day].every(Number.isInteger) || month < 1 || month > 12 || day < 1 || day > 31) return false;
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day;
}

export async function loadGithubHistory(
  symbol: string,
  cutoff: string,
): Promise<{ rows: GithubBar[]; latest: string }> {
  if (!/^[A-Z0-9.-]{1,16}$/.test(symbol)) throw new Error('Invalid symbol');
  if (!validCutoff(cutoff)) throw new Error('A valid decision cutoff (YYYY-MM-DD) is required');

  const response = await fetch(HISTORY + encodeURIComponent(symbol) + '_OHLCV.csv');
  if (!response.ok) throw new Error('No GitHub history archive for ' + symbol);

  const lines = (await response.text()).trim().split(/\r?\n/);
  if (lines[0] !== 'Date,Open,High,Low,Close,Volume') {
    throw new Error('Unexpected history schema');
  }

  const rows: GithubBar[] = [];
  for (const line of lines.slice(1)) {
    const columns = line.split(',');
    const date = columns[0];
    if (
      columns.length !== 6 ||
      typeof date !== 'string' ||
      !/^\d{4}-\d{2}-\d{2}$/.test(date)
    ) {
      continue;
    }

    const open = Number(columns[1]);
    const high = Number(columns[2]);
    const low = Number(columns[3]);
    const close = Number(columns[4]);
    const volume = Number(columns[5]);

    if (
      ![open, high, low, close, volume].every(Number.isFinite) ||
      low <= 0 ||
      volume < 0 ||
      high < Math.max(open, close, low) ||
      low > Math.min(open, close)
    ) {
      continue;
    }

    if (date > cutoff) continue;
    rows.push({ date, open, high, low, close, volume });
  }

  if (!rows.length) throw new Error('No valid archived rows at or before cutoff for ' + symbol);
  rows.sort((a, b) => a.date.localeCompare(b.date));
  const latestRow = rows[rows.length - 1];
  if (!latestRow) throw new Error('No valid archived rows for ' + symbol);

  return { rows, latest: latestRow.date };
}
