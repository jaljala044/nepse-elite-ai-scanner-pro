const test = require('node:test');
const assert = require('node:assert/strict');
const { loadGithubHistory } = require('./githubData.ts');

const csv = [
  'Date,Open,High,Low,Close,Volume',
  '2026-12-31,10,12,9,11,100',
  '2026-12-29,8,10,7,9,80',
  '2026-12-30,9,11,8,10,90'
].join('\\n');

test('GitHub archive history requires a real YYYY-MM-DD decision cutoff', async () => {
  const originalFetch = global.fetch;
  let calls = 0;
  global.fetch = async () => { calls += 1; return { ok: true, text: async () => csv }; };
  try {
    await assert.rejects(loadGithubHistory('NABIL', '2026-02-30'), /valid decision cutoff/);
    await assert.rejects(loadGithubHistory('NABIL', '20261230'), /valid decision cutoff/);
    assert.equal(calls, 0);
  } finally {
    global.fetch = originalFetch;
  }
});

test('GitHub archive history excludes post-cutoff rows and reports latest eligible date', async () => {
  const originalFetch = global.fetch;
  global.fetch = async () => ({ ok: true, text: async () => csv });
  try {
    const result = await loadGithubHistory('NABIL', '2026-12-30');
    assert.deepEqual(result.rows.map(row => row.date), ['2026-12-29', '2026-12-30']);
    assert.equal(result.latest, '2026-12-30');
    assert.ok(result.rows.every(row => row.date <= '2026-12-30'));
  } finally {
    global.fetch = originalFetch;
  }
});
