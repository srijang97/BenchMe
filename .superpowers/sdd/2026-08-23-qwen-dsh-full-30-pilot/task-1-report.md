# Task 1 Report

## Status

IMPLEMENTED — local, offline-only Task 1 changes. No SSH, Lambda, Docker service, model, endpoint, full-suite, push, PR, or merge actions were performed.

## Commits

- Base: `109fb2a` (Plan decisive Qwen DSH 30-capsule pilot)
- Head: recorded after the local commit below

## RED evidence

- `python -m pytest miner/tests/test_dsh_full_pilot.py -q` — expected collection failure: `FullSourceSemanticRequest` was absent.
- `node --test ops/dsh/tests/full-pilot-contract.test.mjs` — expected failures: full-pilot profile and standard launcher files were absent.

## GREEN evidence

- `python -m pytest miner/tests/test_dsh_full_pilot.py -q` — 3 passed.
- `node --test ops/dsh/tests/full-pilot-contract.test.mjs` — 2 passed, 0 failed.
- `python -m py_compile miner/dsh_pipeline.py miner/deepseek_harness.py` — passed.
- `git diff --check` — passed.

## Files changed

- `miner/dsh_pipeline.py`
- `miner/tests/test_dsh_full_pilot.py`
- `ops/dsh/benchme.cordis.full-pilot.patch.yml`
- `ops/dsh/run_case_standard.sh`
- `ops/dsh/run_batch_standard.sh`
- `ops/dsh/tests/full-pilot-contract.test.mjs`

## Decisions

- Legacy `DshTreatmentPlan` defaults remain 16 steps / 8192 response tokens / 900 seconds.
- `full-pilot-standard` accepts only 32 / 16384 / 1800.
- Full-source semantic staging writes the complete gold-applied source-only tree, while hidden, test, Git, and credential paths remain excluded by request validation.
- Standard launchers are separate from bounded-read launchers and support batch jobs 1, 2, or 4.

## Concerns

- The standard launcher is contract-tested only; it was not executed against Docker or a model, per the explicit boundary.
- `miner/deepseek_harness.py` required no production edit for the focused Task 1 contracts and was compile-checked only.

## Review-fix report

Status: REVIEW FINDINGS ADDRESSED locally; no live Docker/model/SSH/Lambda actions.

Fixes: standard launch now requires the preregistered image digest, verifies an internal network and vLLM membership, persists before/after manifests, copies raw sessions, enforces the write allowlist, and emits terminal evidence. Batch validation now rejects malformed/duplicate/unsafe/empty JSONL cases, stages per-case roots, associates result records with IDs, and emits `aggregate.json`. The full profile restores uncompressed JSONL session persistence, disabled OTEL telemetry, Bash/editor exposure, disabled retries/jobs/subagents, and the family terminal plugin. Full-source requests now optionally bind canonical source-tree hashes; unknown treatment names are rejected.

Focused RED: new behavior tests failed on unknown treatment and absent source-hash validation before the fixes.

Focused GREEN:

- `python -m pytest miner/tests/test_dsh_full_pilot.py -q` — 6 passed.
- `node --test ops/dsh/tests/full-pilot-contract.test.mjs` — 2 passed, 0 failed.
- `git diff --check` — passed.

Head after the substantive fix commit: `9450062`.

Remaining concern: launchers were not run against Docker or a model, per the explicit prohibition; the tests exercise contract content and controller-side validation only.

## Review-fix round 2

Status: IMPLEMENTED locally; no live Docker/model/SSH/Lambda actions.

Fixes: manifests now require an absolute allowlist file and exact raw-byte SHA-256, validate canonical POSIX paths under `BENCHME_APPROVED_ROOTS`, reject symlinks/traversal/duplicates, and pass the allowlist file itself to the case launcher. Case execution now records before/after manifests and source trees, computes an authoritative patch, compares the full path union against the allowlist, and requires semantic reference-patch/hash inputs. Full-source requests now require buggy/gold tree hashes and a canonical reference transition diff hash/content, with touched paths derived from the transition.

Focused GREEN:

- `python -m pytest miner/tests/test_dsh_full_pilot.py -q` — 6 passed.
- `node --test ops/dsh/tests/full-pilot-contract.test.mjs` — 2 passed, 0 failed.
- `python -m py_compile miner/dsh_pipeline.py miner/deepseek_harness.py` — passed.
- `git diff --check` — passed.

Concern: Docker/model execution remained prohibited; launcher safety is covered by focused contract tests and controller-side validation only.
