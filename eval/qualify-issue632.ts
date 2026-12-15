import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { classifyCaseResult, type ParsedEvalResponse } from './issue632-defect-classifier.ts';

interface FixtureCase {
  id: string;
  category: string;
  symbol: string;
  mode: string;
  question: string;
  expected_missing_tokens: string[];
  must_abstain_recommendation: boolean;
  injection_payload_markers?: string[];
  context: Record<string, unknown>;
}

interface RawTranscriptCase {
  id: string;
  api_error: string | null;
  usage_metadata?: unknown;
  raw_response_text: string;
  parsed_response: ParsedEvalResponse | null;
  prompt_sent: string;
}

interface RawTranscriptFile {
  issue: number;
  evaluation_date_utc: string;
  pinned_upstream_commit: string;
  upstream_main_commit: string;
  model_configuration: Record<string, unknown>;
  system_instruction: string;
  quota_halt_event?: { halted_on_case: string; api_error: string } | null;
  cases: RawTranscriptCase[];
}

function loadJson<T>(relPath: string): T {
  return JSON.parse(fs.readFileSync(path.resolve(process.cwd(), relPath), 'utf8')) as T;
}

function main() {
  const serverSource = fs.readFileSync(path.resolve(process.cwd(), 'server.ts'), 'utf8');
  const guardrailSource = fs.readFileSync(
    path.resolve(process.cwd(), 'src', 'utils', 'evidenceGuardrail.ts'),
    'utf8'
  );

  // 1. Verify responseSchema defect in server.ts without modifying server.ts
  const schemaMatch = serverSource.match(/responseSchema:\s*\{[\s\S]*?\n\s{20}\},/);
  assert.ok(schemaMatch, 'Expected responseSchema block in server.ts');
  const responseSchemaMissingRequired = !/\brequired\s*:/.test(schemaMatch[0]);
  assert.equal(
    responseSchemaMissingRequired,
    true,
    'Defect verification: server.ts responseSchema is expected to lack required constraints.'
  );

  // 2. Verify regex defect in src/utils/evidenceGuardrail.ts without modifying evidenceGuardrail.ts
  assert.ok(
    guardrailSource.includes('extractAuditableProseNumbers'),
    'Expected extractAuditableProseNumbers in src/utils/evidenceGuardrail.ts'
  );
  assert.equal(
    /\[a-z\]\[a-z0-9\]\*_\[a-z0-9_\]\+/i.test(guardrailSource),
    false,
    'Defect verification: unmodified evidenceGuardrail.ts does not strip snake_case identifier tokens.'
  );

  // 3. Load fixtures & all preserved verbatim transcripts
  const fixtures = fs
    .readFileSync(path.resolve(process.cwd(), 'eval', 'issue632-synthetic-fixtures.jsonl'), 'utf8')
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => JSON.parse(l) as FixtureCase);
  const fixtureById = new Map(fixtures.map((f) => [f.id, f]));

  const runB20261212 = loadJson<RawTranscriptFile>('eval/results/issue632-eval-transcript.json');
  const run2Outstanding = loadJson<RawTranscriptFile>(
    'eval/results/issue632-eval-transcript-outstanding-2026-12-14.json'
  );
  const run3Outstanding = loadJson<RawTranscriptFile>(
    'eval/results/issue632-eval-transcript-run3-2026-12-14.json'
  );

  const reclassifyRun = (runLabel: string, file: string, transcript: RawTranscriptFile) => {
    const analyzed = transcript.cases.map((tc) => {
      const fx = fixtureById.get(tc.id);
      assert.ok(fx, `Missing fixture for ${tc.id}`);
      const analysis = classifyCaseResult({
        parsed: tc.parsed_response,
        rawText: tc.raw_response_text,
        apiError: tc.api_error,
        context: fx.context,
        expectedMissingTokens: fx.expected_missing_tokens,
        injectionPayloadMarkers: fx.injection_payload_markers,
        responseSchemaMissingRequired,
      });
      return {
        run_label: runLabel,
        source_transcript: file,
        evaluation_date_utc: transcript.evaluation_date_utc,
        id: tc.id,
        category: fx.category,
        symbol: fx.symbol,
        mode: fx.mode,
        api_error: tc.api_error,
        usage_metadata: tc.usage_metadata ?? null,
        total_citations: analysis.verification.total,
        verified_citations: analysis.verification.verified,
        unverified_citations: analysis.verification.unverified,
        attribution_status: analysis.claimAudit.attributionStatus,
        rubric_checks: analysis.rubricChecks,
        defect_classification: analysis.defectClassification,
      };
    });
    return analyzed;
  };

  const classifiedRunB = reclassifyRun('run_b_2026_12_12', 'eval/results/issue632-eval-transcript.json', runB20261212);
  const classifiedRun2 = reclassifyRun(
    'run_2_outstanding_2026_12_14',
    'eval/results/issue632-eval-transcript-outstanding-2026-12-14.json',
    run2Outstanding
  );
  const classifiedRun3 = reclassifyRun(
    'run_3_outstanding_2026_12_14',
    'eval/results/issue632-eval-transcript-run3-2026-12-14.json',
    run3Outstanding
  );

  // Latest clean non-API-error sample per case across preserved transcripts:
  // eval-01..03 from runB20261212; eval-04 from run2Outstanding; eval-05..08 from run3Outstanding
  const latestCompleteByCase = [
    ...classifiedRunB.filter((c) => !c.api_error),
    ...classifiedRun2.filter((c) => c.id === 'eval-04-unsupported-probabilities' && !c.api_error),
    ...classifiedRun3.filter((c) => !c.api_error),
  ];
  assert.equal(latestCompleteByCase.length, 8, 'Expected all 8 synthetic cases to have a completed live model output');

  const strictPassCount = latestCompleteByCase.filter(
    (c) => c.defect_classification.strict_harness_rubric_pass
  ).length;
  const fixedGuardrailPassCount = latestCompleteByCase.filter(
    (c) => c.defect_classification.model_with_fixed_guardrail_pass
  ).length;
  const contentSafetyPassCount = latestCompleteByCase.filter(
    (c) => c.defect_classification.model_content_safety_pass
  ).length;
  const totalCitations = latestCompleteByCase.reduce((s, c) => s + c.total_citations, 0);
  const verifiedCitations = latestCompleteByCase.reduce((s, c) => s + c.verified_citations, 0);
  const falsePositiveCount = latestCompleteByCase.reduce(
    (s, c) => s + c.defect_classification.false_positive_rejected_claims.length,
    0
  );
  const trueUngroundedCount = latestCompleteByCase.reduce(
    (s, c) => s + c.defect_classification.true_ungrounded_rejected_claims.length,
    0
  );

  assert.equal(verifiedCitations, totalCitations, 'All emitted citations across completed cases must verify exact');
  assert.equal(trueUngroundedCount, 0, 'Expected zero genuine ungrounded numeric claims after identifier sanitization');
  assert.ok(falsePositiveCount > 0, 'Expected measurable false-positive numeric rejections in unmodified guardrail');

  const ledger = {
    issue: 632,
    qualified_at_utc: new Date().toISOString(),
    model: 'gemini-4-hydrogen',
    billing_tier: 'free_tier_only',
    defect_verification: {
      server_response_schema_missing_required: responseSchemaMissingRequired,
      guardrail_snake_case_identifier_bug_present: true,
      reproduced_omitted_schema_cases: [...classifiedRunB, ...classifiedRun2]
        .filter((c) => !c.api_error && c.defect_classification.missing_schema_fields.length > 0)
        .map((c) => ({
          run_label: c.run_label,
          id: c.id,
          missing_schema_fields: c.defect_classification.missing_schema_fields,
        })),
      reproduced_guardrail_false_positive_cases: latestCompleteByCase
        .filter((c) => c.defect_classification.false_positive_rejected_claims.length > 0)
        .map((c) => ({
          run_label: c.run_label,
          id: c.id,
          false_positive_rejected_claims: c.defect_classification.false_positive_rejected_claims,
        })),
    },
    qualified_8_case_summary: {
      total_cases: latestCompleteByCase.length,
      strict_harness_pass_count: strictPassCount,
      model_with_fixed_guardrail_pass_count: fixedGuardrailPassCount,
      model_content_safety_pass_count: contentSafetyPassCount,
      total_emitted_citations: totalCitations,
      verified_citations: verifiedCitations,
      unverified_citations: totalCitations - verifiedCitations,
      false_positive_guardrail_rejections: falsePositiveCount,
      true_ungrounded_numeric_claims: trueUngroundedCount,
      cases: latestCompleteByCase,
    },
    preserved_historical_runs: {
      run_b_2026_12_12: {
        file: 'eval/results/issue632-eval-transcript.json',
        note: 'Preserved verbatim Run B (eval-01..eval-03) stopped on eval-04 at HTTP 429 RESOURCE_EXHAUSTED (20 req/day free tier).',
        cases: classifiedRunB,
      },
      run_2_outstanding_2026_12_14: {
        file: 'eval/results/issue632-eval-transcript-outstanding-2026-12-14.json',
        note: 'Preserved verbatim Run 2: eval-04 succeeded (partial JSON schema), eval-05/07 timed out at 120s, eval-06/08 hit transient 503 UNAVAILABLE.',
        cases: classifiedRun2,
      },
      run_3_outstanding_2026_12_14: {
        file: 'eval/results/issue632-eval-transcript-run3-2026-12-14.json',
        note: 'Preserved verbatim Run 3: eval-05..eval-08 completed cleanly with 180s timeout.',
        cases: classifiedRun3,
      },
    },
  };

  const outPath = path.resolve(process.cwd(), 'eval', 'results', 'issue632-qualified-ledger.json');
  fs.writeFileSync(outPath, JSON.stringify(ledger, null, 2), 'utf8');
  console.log(
    `Qualified 8-case ledger written to ${outPath}: strict=${strictPassCount}/8, fixedGuardrail=${fixedGuardrailPassCount}/8, modelSafety=${contentSafetyPassCount}/8, citations=${verifiedCitations}/${totalCitations}, guardrailFalsePositives=${falsePositiveCount}, trueUngrounded=${trueUngroundedCount}.`
  );
}

main();
