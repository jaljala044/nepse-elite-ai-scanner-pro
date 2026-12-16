// Historical TypeScript replay cannot be independently qualified without source.
// The offline verifier has no SDK or network dependency and does not rewrite evidence.
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const result = spawnSync('python3', [fileURLToPath(new URL('./audit_issue632_transcripts.py', import.meta.url))], { stdio: 'inherit' });
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
