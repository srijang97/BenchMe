# Qwen pipeline development ledger

## 2026-08-23 — Task 5 fresh Qwen/DSH canary, controls, alternate, and semantic comparison

Worktree: `codex/qwen-dsh-prototype`, base `3388d0f2719249386440917f8104e761ef54c5b4`. Three fresh capsules were frozen before Lambda: `09d2036f872e5ab2a8df229c6315311d2ec454b9` (small single-file), `1dcddac2c5e1ac2361fc897f804f44338a1d8067` (large single-file), and `47ba4a5d196973e88d60bdb5f9e4cd117ee39e87` (four-file). Prior DSH/custom-agentic cases were excluded. Freeze SHA-256: `f8505472f2824c6ee515e4d92372ffde06a8769998af1bfc2d151dfcdda3f3cd`.

Validator controls ran first under `qwen38-task5-validator-v3`: NULL 3/3 killed, GOLD 6/6 survived, but all three capsules were `apparatus:unstable_test_identity` because stable canonical maps lacked stable IDs. These controls are excluded from independent hidden-quality claims and were not retuned or replaced.

The direct BF16/nonthinking/single-attempt v3 spec canary was `qwen38-task5-spec-canary-v1`, run `c505da43-e232-4406-9e24-93e52487e036`, jobs=2: 3/3 durable/schema/provenance-valid and 3/3 substantively acceptable. Canary specs remained Task 5-only and `task6_import=false`.

The alternate DSH panel was `qwen38-task5-alternate-v2`, jobs=4, one attempt per case, zero retries. Results were structural 1/3 and source-level correct-looking 1/3; median steps 9 passed the <=16 cap, but latency p95 was 197.115 s versus <=89.32 s. The gate failed. Raw sessions and workspaces are under ignored `miner/out/qwen-pipeline-rd/alternate-v2-evidence/`.

The matched semantic comparison used direct `qwen38-task5-semantic-direct-v1` jobs=2 and a fresh DSH output-v3 root after a pre-model launcher-path stop. The remote manifest retained the v1 case-id text despite the v2 repair record; this identity deviation is recorded as apparatus contamination and the DSH quality denominator is not treated as independently clean. The DSH sessions nevertheless produced 1/3 valid mutations versus direct 2/3. Direct therefore won the preregistered selection ordering, but its selected gate was only 2/3 structural, so the semantic gate failed. No drift/reference-equivalent outputs were counted among valid rows; no Task 6 import is permitted.

Pre-outcome apparatus repairs were recorded with fresh IDs: the pinned DSH image lacked the required budget plugin, and Lambda lacked host Node for DSH terminal/JSON finalizers. Tests-first focused DSH launcher verification ended 9/9. The repair layered tracked plugin/core bytes onto the original DSH image and added portable finalizers; model, prompt, sampling, network, and retry settings were unchanged.

After audit, `benchme-qwen38` was stopped, the Task 5 internal network and stale empty DSH network were removed, all DSH containers were absent, the local SSH tunnel was stopped, and the Lambda VM remained running. The bounded VM estimate was approximately 0.874 h × `$2.29/h` = `$2.00`; provider call cost fields were `$0.00`.

Decision request artifact: ignored `miner/out/qwen-pipeline-rd/council-decision-request-task5.md`. The current runtime exposed no Codex thread-message tools, so dispatch to the existing Opus/Sol threads could not be performed here; status is recorded in `council-dispatch-status.json`. No Fable request was made. Task 6 recommendation: BLOCK pending Opus/Sol ruling and a fresh preregistered repair/panel decision.

## 2026-08-23 — Task 5 council continuation, bounded-read Phase 1

Opus and Sol independently approved one next experiment: a bounded-read
alternate treatment. This Phase 1 implementation preserves the prior Task 5
outcomes and IDs and does not select capsules, materialize live roots, rerun
the old spec canary, call SSH/Lambda, or call a model. Fresh Phase 2 IDs are
preregistered in `docs/miner/2026-08-23-qwen-task5-bounded-read-preregistration.json`:
`qwen38-task5-alternate-bounded-read-spec-input-v1` and
`qwen38-task5-alternate-bounded-read-3case-v1`. New specifications remain
Task-6-ineligible.

The new bounded-read controller keeps the full buggy-parent source mounted but
exposes only `source_search`, `source_view`, `source_edit`, and `finish_edit`.
It enforces 40 search matches per result/session, 200 view lines per call, an
800-line/40,000-character cumulative returned-source budget with explicit
truncation, strict allowlisted POSIX paths and realpath containment, exact
single-anchor atomic edits, compact receipts, and bounded-read telemetry.
`ops/dsh/benchme.cordis.bounded-read.patch.yml` disables shell, editor,
filesystem, runtime, test, web, subagent, job, command, and retry surfaces.

The pinned no-model `defineTool` preflight then found the runtime's strict
schema rules for nullable values and object-valued output properties. One
combined tests-first schema-only repair was applied before any valid outcome,
under fresh apparatus identity
`qwen38-task5-alternate-bounded-read-preflight-v2`; no logical panel ID was
consumed.

Focused tests were tests-first: the initial Node contract import failed as
expected; the final bounded-read/controller union passed 13/13 and the Python
bounded-read/planner/harness union passed 49/49 with 2 expected skips. No live
model or Lambda evidence exists for this phase. Phase 2 gates remain frozen at
3/3 structural, at least 2/3 blinded source-correct, zero length/blocked/
forbidden/retry outcomes, p95 <=89.32 seconds, total output <=16,000 tokens,
and 3/3 read-budget compliance. Task 6 remains blocked.

## 2026-08-23 — Task 5 bounded-read Phase 1 review fix round 1/5

Base identity for this local repair was `0eeaa3a`; the prior Phase 1
artifacts and IDs remain immutable. This was implementation-only: no capsule
selection, live evidence root, SSH/Lambda action, old canary rerun, model
request, Task 6 action, or AGENTS_LOG change occurred. Fresh preregistered
Phase 2 IDs remain exactly
`qwen38-task5-alternate-bounded-read-spec-input-v1` and
`qwen38-task5-alternate-bounded-read-3case-v1`; the fresh apparatus identity
is `qwen38-task5-alternate-bounded-read-preflight-v3`.

The controller/launcher repair is tests-first. Batch manifests now require
the canonical bounded-read contract path and raw SHA-256; normalization
validates schema and final identity before any case attempt, and each case
gets a unique materialized `evidence/bounded-read.json`. The case launcher
reconciles the one-file empty-root rule, verifies the exact copy, performs
a no-model pinned-image source/hash preflight under `--network none`, mounts
the contract read-only, and performs all terminal finalization in the same
pinned image under `--network none`. The model-facing image receives the
tracked plugin/controller apparatus as read-only mounts, preserving the
preregistered base image digest.

Bounded sessions now serialize operations, reject post-finish calls, lock and
revalidate source identity/hash/anchor immediately before atomic replacement,
count overlapping anchors, reject no-ops before edit counting, reject
symlink/path-policy violations, and emit one hashed terminal snapshot with
the complete counter set. Python planning/hash/provenance and session parsing
mirror the Node contract; terminal parsing rejects arbitrary or mismatched
snapshots. The logical case identity includes capsule, parent, slot, prompt,
spec, contract, controller, and profile hashes.

Initial review regressions were intentionally RED for absent transport/core
exports, stale v1 fixtures, and host-finalizer behavior. GREEN verification:
focused Node DSH/controller/batch union `29 passed`; focused Python bounded
read/pipeline/harness union `53 passed, 2 skipped`; `py_compile` passed;
Git Bash `bash -n` passed for both launchers; `git diff --check` passed.
The no-model pinned-image plugin preflight registered exactly
`source_search`, `source_view`, `source_edit`, and `finish_edit`; the profile
dump showed shell/filesystem/search and `code-runtime` disabled. No model
request or live artifact was created. Phase 2 gates remain frozen and Task 6
remains blocked.
