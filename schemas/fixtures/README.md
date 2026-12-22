# Synthetic schema fixture provenance

These JSON files are synthetic contract fixtures, not captures from NEPSE or any market-data provider. Their `source_id` is therefore `synthetic_fixture`; it must not be interpreted as a provider identity or evidence of data-use rights.

For each fixture, `source_payload_sha256` is SHA-256 over the canonical UTF-8 JSON serialization of the fixture's top-level fields excluding `source_provenance`. Canonical serialization uses lexicographically sorted object keys, no insignificant whitespace, and JSON number/null/string encodings. This gives each fixture a reproducible 64-character digest without inventing a provider payload hash.

When fixture fields change, regenerate the digest using the same rule. Do not weaken the JSON Schema's 64-hex-character constraint or reuse these synthetic hashes as production provenance.
