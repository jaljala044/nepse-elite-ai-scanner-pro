// Public read-only research GET contracts. Never send credentials or infer signals.
export type ResearchSnapshot = {
  candidates: number | null;
  reviewed: number | null;
  symbols: string[] | null;
  marketStatus: string;
  marketNote: string;
  missingComponents: string[];
  modules: Record<string, string>;
};
export function apiOrigin(raw: string): string {
  const url = new URL(raw);
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
    throw new Error('A dedicated HTTPS API origin is required');
  }
  return url.origin;
}
function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid research response');
  return value as Record<string, unknown>;
}
function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}
function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string').slice(0, 20) : [];
}
export function parseResearch(readiness: unknown, market: unknown, symbols: unknown): ResearchSnapshot {
  const r = record(readiness), m = record(market), s = record(symbols);
  if (r.mode !== 'research_only' || r.missing_evidence_policy !== 'UNKNOWN' ||
      r.production_recommendations_enabled !== false || r.ai_recommendations_enabled !== false ||
      r.ranking_enabled !== false) throw new Error('Unsupported readiness contract');

  const list = s.symbols;
  const validSymbols = Array.isArray(list) &&
    list.every(item => typeof item === 'string' && /^[A-Z0-9]{1,24}$/.test(item)) &&
    new Set(list).size === list.length && s.count === list.length;
  const modulesRaw = record(r.modules || {});
  const modules: Record<string, string> = {};
  for (const [key, value] of Object.entries(modulesRaw)) {
    if (typeof value === 'string') modules[key] = value;
  }

  return {
    candidates: count(r.candidate_equities),
    reviewed: count(r.canonical_reviewed_rows),
    symbols: validSymbols && s.universe_status === 'secondary_candidate_manifest_validated' ? [...list].sort() : null,
    marketStatus: m.status === 'insufficient_evidence' ? 'Insufficient evidence' : 'Unverified',
    marketNote: typeof m.note === 'string' ? m.note : 'No verified market-health explanation was supplied.',
    missingComponents: stringList(m.missing_components),
    modules,
  };
}
export async function loadResearch(raw: string, signal: AbortSignal): Promise<ResearchSnapshot> {
  const origin = apiOrigin(raw);
  async function get(path: string): Promise<unknown> {
    const response = await fetch(origin + path, {
      method: 'GET',
      signal,
      credentials: 'omit',
      redirect: 'error',
      cache: 'no-store',
      headers: { Accept: 'application/json' }
    });
    if (!response.ok) throw new Error('Research API unavailable');
    return response.json();
  }
  const [readiness, market, symbols] = await Promise.all([
    get('/v1/research/readiness'),
    get('/v1/market-health'),
    get('/v1/symbols')
  ]);
  return parseResearch(readiness, market, symbols);
}
