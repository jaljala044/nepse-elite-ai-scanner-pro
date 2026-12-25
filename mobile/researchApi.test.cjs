const test = require('node:test');
const assert = require('node:assert/strict');
const { apiOrigin, parseResearch } = require('./researchApi.ts');

const readiness = {
  mode:'research_only', missing_evidence_policy:'UNKNOWN',
  production_recommendations_enabled:false, ai_recommendations_enabled:false, ranking_enabled:false,
  candidate_equities:281, canonical_reviewed_rows:0, universe_available:true,
  modules:{market_structure:'research_only',ipda:'implemented_not_production_certified'}
};
const market = {
  status:'insufficient_evidence', market_health_score:null, decision_session:null,
  note:'No verified market-health score is published.',
  missing_components:['trend','breadth','turnover']
};
const symbols = {
  symbols:['NABIL','API'], count:2, universe_status:'secondary_candidate_manifest_validated'
};

test('HTTPS API origin requires a dedicated origin without credentials or path', () => {
  assert.equal(apiOrigin('https://example.org'), 'https://example.org');
  for (const value of [
    'http://example.org','https://a:b@example.org','https://example.org/path',
    'https://example.org/?x=y','https://example.org/#fragment'
  ]) assert.throws(() => apiOrigin(value));
});

test('preserve readiness, withhold market scores, and expose module status only', () => {
  const result = parseResearch(readiness, market, symbols);
  assert.equal(result.marketStatus, 'Insufficient evidence');
  assert.equal(result.marketNote, market.note);
  assert.equal(result.marketScore, undefined);
  assert.equal(result.reviewed, 0);
  assert.deepEqual(result.symbols, ['API','NABIL']);
  assert.deepEqual(result.missingComponents, ['trend','breadth','turnover']);
  assert.equal(result.modules.market_structure, 'research_only');
  assert.equal(result.modules.ipda, 'implemented_not_production_certified');
});

test('reject live recommendation contracts and malformed symbol inventories', () => {
  assert.throws(() => parseResearch({...readiness, ranking_enabled:true}, market, symbols));
  assert.equal(parseResearch(readiness, market, {
    symbols:['API','API'], count:2, universe_status:'secondary_candidate_manifest_validated'
  }).symbols, null);
  assert.equal(parseResearch(readiness, market, {
    symbols:['API'], count:2, universe_status:'secondary_candidate_manifest_validated'
  }).symbols, null);
  assert.equal(parseResearch(readiness, market, {
    symbols:['API'], count:1, universe_status:'unavailable'
  }).symbols, null);
});

test('invalid candidate/review counts remain unknown, not coerced', () => {
  const result = parseResearch({...readiness,candidate_equities:'281',canonical_reviewed_rows:-1}, market, symbols);
  assert.equal(result.candidates, null);
  assert.equal(result.reviewed, null);
});

test('missing module metadata does not create module readiness', () => {
  const result = parseResearch({...readiness,modules:null}, market, symbols);
  assert.deepEqual(result.modules, {});
});
