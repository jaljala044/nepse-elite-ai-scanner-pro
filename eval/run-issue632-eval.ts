// Live execution is deliberately disabled until source and non-billed credentials
// are independently qualified. Historical runner retained at PR commit 168e3791.
// No SDK import, credential read, API request, or output write occurs.
console.error('BLOCKED: Issue #632 live evaluation requires verified AI Studio source and non-billed project evidence. Use python3 eval/audit_issue632_transcripts.py for offline inspection.');
process.exitCode = 1;
