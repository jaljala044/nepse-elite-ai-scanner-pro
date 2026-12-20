// The original classifier depends on unavailable AI Studio guardrail sources.
// Historical implementation: 168e37915cb71a7c524984860235642ff366c0d3.
// Do not substitute a heuristic for semantic grounding or classify unknown as PASS.
export type VerificationState = 'PASS' | 'FAIL' | 'UNKNOWN';
export interface ParsedEvalResponse {
  summary?: string;
  key_observations?: string[];
  citations?: { field: string; value: string; source: string }[];
  unsupported_or_withheld?: string[];
  compliance_disclaimer?: string;
}
export function classifyCaseResult(): never {
  throw new Error('BLOCKED_MISSING_SOURCE: original guardrail replay is unavailable; use the offline transcript integrity audit.');
}
