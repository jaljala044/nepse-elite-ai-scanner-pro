# Owner-approved agent assignment policy — 2026-12-07

Read this policy and MASTER_AGENT_REGISTER.md before assigning new work. Current namespace v2 only: Agent 1 ChatGPT Free (runtime/regression); Agent 2 ChatGPT Free (PIT certification/authentication); Agent 3 Devin (legacy 3, floorsheet/turnover); Agent 4 Devin (legacy 6, manifests/market intelligence); Agent 5 Devin (legacy 8, canonical generation); Agent 6 Devin (legacy 9, application integration); Agent 7 Devin (legacy 11, independent QA); Agent 8 Devin (new, historical gap audit D01–D50); Agent 9 ChatGPT Work Plus (central coordination); Agent 10 Freebuff (legacy 12, security).

## Free-first routing (owner instruction)
1. Assess each new task and subtask for execution by Agent 1 or Agent 2 in ordinary free ChatGPT chat, including code authoring, GitHub connector operations when available, tests and evidence analysis within actual capabilities.
2. Assign executable work to Agents 1 and 2 first, according to expertise, capacity and dependencies. Split mixed-capability tasks so free agents complete all feasible portions.
3. Assign new work to Devin Agents 3–8 or Freebuff Agent 10 only when neither free ChatGPT agent can execute that portion with available tools/access. Record the concrete capability blocker, why alternatives fail, exact scope, evidence, and handover requirements. Do not escalate merely for convenience or because a checkpoint is incomplete. Independent QA must remain independent; a free agent cannot qualify its own changes.
4. Agent 9 maintains the central register and coordinates handoffs, preserving existing active assignments unless explicitly redirected. Do not interrupt current critical work unnecessarily. No duplicate implementation.
5. No additional expenditure without explicit owner authorization. Preserve original task IDs, historical aliases, files, commits and evidence; use additive dated records only. Production HOLD, AI/BUY disabled, real admitted records remain zero under existing release policy; no unauthorized merges.

Source of truth: PR #603, docs/project-management/v2/MASTER_AGENT_REGISTER.md and subsequent dated updates. Historical identities are immutable; never interpret legacy agent numbers as v2 numbers. This is a durable repository instruction, not a guarantee of ChatGPT cross-chat memory.
