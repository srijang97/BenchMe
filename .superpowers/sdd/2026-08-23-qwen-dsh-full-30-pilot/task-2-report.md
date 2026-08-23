# Task 2 Report

## Status

IMPLEMENTED — local, offline-only runtime attestation replay and full-pilot
plan/prepare driver. No SSH, Lambda, Docker service, model, endpoint, DSH
launcher, full-suite, push, PR, or merge action was performed.

## Commits

- Approved Task1 base preserved: f651fdc (Fix canonical DSH evidence finalization).
- Implementation: 390c73e (Implement Qwen full-pilot attestation driver).
- Report commit: recorded in the following local report-only commit.

## RED evidence

- python -m pytest miner/tests/test_qwen_full_pilot.py -q — collection failed
  because the new driver module did not yet exist.
- After the importable module shell, the same command — 5 failed, exposing the
  missing replay, plan, CLI, and prepare interfaces; the preserved real inspect
  also correctly exposed the old absolute-only attestor contract.
- After adding the per-key outcome identity assertions,
  python -m pytest miner/tests/test_qwen_full_pilot.py -q — 1 failed, 4
  passed before the identity metadata was implemented.

## GREEN evidence

- python -m pytest miner/tests/test_qwen_full_pilot.py miner/tests/test_qwen_runtime_attestation.py miner/tests/test_dsh_full_pilot.py -q
  — 19 passed, 2 skipped.
- python -m py_compile miner/qwen_runtime_attestation.py miner/qwen_full_pilot.py miner/tests/test_qwen_full_pilot.py
  — passed.
- python -m miner.qwen_full_pilot plan --dry-run — exit 0; parsed output
  reported dry_run=true, experiment
  qwen38-full30-standard-dsh-v1, counts 30/36/120/186, jobs 4/4/4,
  attempts=1, retries=0, 186 logical keys, 186 outcome identities, and plan
  SHA-256 ed48ad2a438d35193ead3cc612ffb04f0b814a7dff5e1e1adfa37ca8cba7d6a6.
- Exact dry-run treatment hashes: spec
  18fed9c0af80d2a9240d902b58839fb200980537f0eefad87717ee08ce4be924,
  alternate
  6fc7261e93b7121efdf468f68a4ef021b6bcb4c3babe5388ba396e449d309b0c,
  semantic
  3d37a4d7d426ea6da907978c46cb5c303049f3547566d4ab7a143334c68d6fb7.
- Offline preserved-evidence replay — schema
  qwen-runtime-attestation-v1, pinned image digest accepted, resolved
  executable /usr/local/bin/vllm, model and blob mounts both RW=false, and
  served root /opt/benchme/qwen-snapshot.
- git diff --check — passed.

## Files changed

- miner/qwen_runtime_attestation.py
- miner/qwen_full_pilot.py
- miner/tests/test_qwen_full_pilot.py
- docs/miner/qwen-dsh-runbook.md
- this report

## Decisions

- Runtime replay accepts the preserved bare vllm/serve form only with an exact
  /usr/local/bin PATH component and reports the exact resolved executable; the
  exact absolute executable form remains accepted.
- HostConfig bind definitions require exact source/target pairs and
  ReadOnly=true. Runtime mounts require exact source/destination pairs,
  RW=false, and allow the preserved empty Mode only with the exact host
  mounts. Binds=null is accepted for the real Docker inspect.
- The pure plan composes the frozen capsule source, existing Qwen recipe/prompt/
  schema identities, Task1 DSH treatment/profile/plugin, standard launch image,
  semantic angles, and immutable logical keys. It does not construct a
  provider/store or create output roots.
- The three primary tripwire capsules are the first three frozen source-array
  rows; the second is the available multi-file semantic reference. The plan
  also records the first three callable IDs separately for the later alternate
  tripwire.
- Prepare is destination-checked and local-only. It uses existing DSH request,
  prompt, workspace, and validation helpers to write source-only alternate
  workspaces, gold-applied source-only semantic workspaces, prompts, allowlists,
  patches, manifests, the plan, and tripwire declaration.

## Concerns

- The driver is intentionally prepare-only in Task2: terminal rows, raw
  sessions, authoritative diffs, and live evidence are reserved for the later
  operator execution tasks; no model-quality result is inferred here.
- The 18 callable scheduling identities come from the preserved frozen
  callable-source projection. A live run must still freeze and verify the fresh
  Qwen 30-row handoff before dispatching alternates, with no reuse or repair of
  consumed outcomes.
- The focused suite intentionally skipped two symlink-dependent tests on this
  Windows host. The full suite remains intentionally unrun.
