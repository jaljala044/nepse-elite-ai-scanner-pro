# Owner-runtime IDPAT preflight

This read-only command uses the same deployment-pinned registry and artifact loader as the IDPAT readiness endpoint. Run it inside the authorized deployment environment, from the backend directory of the exact candidate commit. Do not set the registry hash from an unapproved search result, upload or synthetic fixture. Use the independently approved deployment configuration already provisioned by the owner.

```sh
git rev-parse HEAD
cd backend
python -m app.idpat_preflight --decision-date YYYY-MM-DD \
    --decision-time YYYY-MM-DDTHH:MM:SS+05:45
```

Use the actual completed decision cutoff in Kathmandu time. The command reads
`NEPSE_TRUSTED_ARTIFACT_ROOT`, `NEPSE_TRUSTED_ARTIFACT_REGISTRY`, and
`NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256` from the existing process environment.
Do not share secret environment values. No new artifact is created or admitted.

Exit 0: all seven gates passed for **market-wide research review only**.
Exit 2: invalid cutoff, missing or invalid configuration, or one or more blocked
gates. Share the sanitized JSON and exact candidate commit with the acceptance
owner. Repair the reported input using approved source evidence and rerun.

The preflight reports rejected modules (for example a hash mismatch, stale
artifact, missing evidence IDs or an unverified source) without returning
payloads, private paths or source/evidence IDs. Unknown parser errors use a
generic rejection code. The underlying limits are 1 MiB registry and 16 MiB
per payload. Storage-level stalls require operator intervention; run the
preflight under normal deployment supervision.

The separate effective-dated security-master manifest is not an IDPAT registry.
The preflight does not validate the 281-security identity manifest, certify the
legitimacy of its source records, verify symbol/horizon provenance, replace
independent acceptance, admit data, or authorize a production switch.
