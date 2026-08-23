# Task 1 Report

## Status

IMPLEMENTED — local, offline-only Task 1 harness fix. No Docker service, model, endpoint, SSH, Lambda, full-suite, push, PR, or merge action was performed.

## Commits

- Base before takeover: `2edc33e`.
- Implementation and focused tests: `c9ec911` (`Fix Task 1 standard DSH finalization harness`).
- Report update: committed separately after this file change.

## RED evidence

- `python -m pytest miner/tests/test_dsh_full_pilot.py -q` — 7 passed, 1 failed on raw `finish_semantic_edit` claim input before finalization accepted persisted claims.
- `node --test ops/dsh/tests/full-pilot-contract.test.mjs` — 2 passed, 2 failed: Windows `/c` path handling and semantic gold-bound finalization.
- Additional RED after adding the hidden-file regression — 3 passed, 1 failed: a model-created root `.env` bypassed the excluded manifest path set.

## GREEN evidence

- `python -m pytest miner/tests/test_dsh_full_pilot.py -q` — 8 passed.
- `node --test ops/dsh/tests/full-pilot-contract.test.mjs` — 4 tests passed, 0 failed; executable fixtures invoked the real batch/case launchers through Git Bash and covered valid, no-change/gold, canonical-buggy, missing, duplicate, invalid, wrong-before, and hidden-path semantic outcomes.
- `python -m py_compile miner/dsh_pipeline.py miner/deepseek_harness.py` — passed.
- `node --check ops/dsh/benchme-budget-core.mjs; node --check ops/dsh/benchme-budget-plugin.mjs; node --check ops/dsh/tests/full-pilot-contract.test.mjs` — passed.
- Git Bash `-n` checks for `ops/dsh/run_case_standard.sh` and `ops/dsh/run_batch_standard.sh` — passed.
- `git diff --check` — passed.

## Files changed

- `miner/dsh_pipeline.py`
- `miner/tests/test_dsh_full_pilot.py`
- `ops/dsh/run_batch_standard.sh`
- `ops/dsh/run_case_standard.sh`
- `ops/dsh/tests/full-pilot-contract.test.mjs`

## Decisions

- Persisted semantic sessions now require exactly one validated `finish_semantic_edit` claim; missing, duplicate, malformed, invalid-confidence, and malformed-event cases fail closed while terminal evidence is still written.
- Semantic case finalization binds the before tree to canonical gold, rejects after trees equal to gold or canonical buggy, verifies the reference patch hash, and retains the authoritative before/after patch and raw-session evidence.
- Before/after union enforcement now parses both GNU and Git Bash `sha256sum` formats and includes hidden regular files, preventing an unauthorized `.env` write from bypassing the allowlist.
- Node validates Git Bash `/c/...` paths through native Windows paths but preserves the original POSIX paths for Bash execution.

## Concerns

- Executable launcher tests use temporary fake `docker`, `timeout`, and `chown` commands; they do not establish live container/model acceptance, by design.
- The full test suite and any live pilot remain intentionally unrun.

## Follow-up: canonical live-evidence compatibility

Status: IMPLEMENTED locally; canonical DSH evidence is now the only accepted semantic finish-event shape.

- Base: `61a100f`.
- RED: `python -m pytest miner/tests/test_dsh_full_pilot.py -q` — 6 passed, 2 failed on canonical `tool/call` parsing and persisted-claim finalization; `node --test ops/dsh/tests/full-pilot-contract.test.mjs` — 3 passed, 1 failed on canonical semantic session evidence.
- GREEN: Python 8 passed; Node 4 passed, 0 failed; `python -m py_compile miner/dsh_pipeline.py miner/deepseek_harness.py`, Node syntax checks, Git Bash `-n`, and `git diff --check` passed.
- The parser now counts only `type: "tool/call"` with `data.name: "finish_semantic_edit"`, decodes the JSON-string `data.arguments`, and ignores legacy `tool_call` and assistant/message rendering records.
- Apparatus finalization now persists effective `exit_code: 2` when validation changes nominal status 0 to apparatus 2, matching the launcher return code and batch result validator.
- Direct read-only validation of preserved evidence found one session with one canonical finish claim and two sessions with no canonical finish claim; missing claims remain fail-closed rather than inferred from rendered assistant content.
