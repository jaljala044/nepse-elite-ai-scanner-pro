# C208 build hardening evidence

Scope is the governance delta over Agent 9 integration commit `3dc44a1f07f29b0bb41e60096097daf748dce9a2`. The original #587 draft and the integration branch are preserved. The Mac worktree was unavailable in the execution environment, so unpublished edits were left on the Mac. The hosted candidate uses committed governance code and reproducible registry evidence.

- Replicated the 123 verified Action references from the #587 review. The newly added governance workflow also uses immutable commits.
- The frontend npm lock reproduced the recorded SHA-256 `ce8cdd0e43c3490f063e6e8f7908b58cb649fd6d6cf5db843b1ea41be7055aad` byte-for-byte.
- The dedicated Playwright npm lock SHA-256 is `bae56f272a2741ebf55532fdf668908805168718f5d6efa05d93b74db9b61e3b`. It preserves `@playwright/test`, `playwright`, and `playwright-core` at 1.65.1. Registry HTTPS metadata matched package tarball URLs and SHA-512 values for all five locked entries across the two npm projects. Both actual `npm ci` installations passed.
- All 33 PyPI versions already in `backend/requirements-lock.txt` were retained in `backend/requirements-docker-lock.txt`. All 683 SHA-256 values are present in official version metadata. The Docker lock SHA-256 is `feea2dc5ebd9996dcc4cfe6d54a5b2f8f6539955002b5ab32dd56e926999eb66`. The original lock's CI-only shared-validation Git dependency remains pinned outside the Docker install. CPython 3.12 Linux x86-64 wheel-only install and `pip check` passed.
- Docker tags were pinned to official Docker Hub OCI index digests returned for those same two tags. The registry digest header matched the SHA-256 computed over each manifest body. Architecture-specific manifests remain selectable within each pinned index. These values were resolved from the registry and could not be compared with the unpublished local Docker pins.

| Existing tag | OCI index SHA-256 |
| --- | --- |
| `python:3.12-slim` | `5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` |
| `node:22-bookworm-slim` | `be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb` |

The static gate passed 20 tests and reported zero findings. Two isolated frontend builds produced the same 30 relative paths and content digests. The sorted JSON manifest SHA-256 is `9659ee858c00abe7bdd1548a7d61e2a1de50c6822fe9f0da83145ff2459fa863`. The checker covers npm in the audited workflows, Dockerfiles and package scripts, and hash-locked Python transactions for the three Dockerfiles. Existing non-container Python workflows have their own installation requirements.

The executor has no Docker engine. Hosted CI builds each Dockerfile twice without cache and compares application and installed package file manifests, excluding generated Python bytecode. It records image IDs and layer lists separately. The check does not promise bit-identical OCI archives or certify deployment.

Provider references include [npm](https://registry.npmjs.org/), [PyPI](https://pypi.org/), [Python official image](https://hub.docker.com/_/python), [Node official image](https://hub.docker.com/_/node) and [the existing Action pin review](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/587#issuecomment-7444205088).

Production HOLD. Production AI and BUY disabled. `admitted_records=0`. Additional expenditure $0. Independent review is still required.
