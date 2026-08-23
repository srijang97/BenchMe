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

## 2026-08-23 — Task 5 bounded-read Phase 2 prerequisite stop

Phase 2 live execution began from `4824b123aaa8cd6d0c83c7592733f7f47488098f`
after the Council APPROVE. The mechanically frozen fresh order was:

| slot | capsule | parent | files | source bytes |
|---|---|---|---:|---:|
| small single-file | `0061aabcfd6a521d9801282af88e5b2f146b2780` | `cb8d3002ab6febd3f2d579acf46006cbb4f6fcfe` | 1 | 16,363 |
| large single-file | `2f4723f64b8e034fcc9c35eb756c8b4c724e3408` | `2e38ec444b4db0a3da5498fe6c39c4e58d7af142` | 1 | 108,701 |
| multi-file | `0d33ece12cd7c03af997c2ecde6dd7718d1bd044` | `477e67c06c468d3f88f003ad2af76c5c93ab1b1a` | 3 | 142,710 |

The frozen source SHA-256 was
`2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e`; the
pre-live freeze SHA-256 was
`644aea636cd779c0a04f58138dd361ec49981108ed61ac7cc6028fbb337af3df`.
Exact fresh IDs were `qwen38-task5-alternate-bounded-read-spec-input-v1` and
`qwen38-task5-alternate-bounded-read-3case-v1`; the alternate ID was not
consumed and its root was never created. No prior Task 5/DSH/custom-agentic
identity was reused.

Private Lambda readiness passed for
`Qwen/Qwen3.8-27B@1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16,
nonthinking, vLLM `0.27.1`, image digest
`sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`,
and DSH image
`benchme-dsh:qwen-dsh-task3-fix1-20260823@sha256:f4a91f67e02ddac14fe7f9e0fd11d9e655470ebafcf1f404476e4cbe294134e3`.
The Lambda model container was
`75e946126fa651a0e055e98e1c216028f588e962b3a17cedbe0c79a531f642cc`.

The one fresh spec-input stage did not reach its 3/3 durable gate. Empty
apparatus runs `9f42ff9f-963f-4ea6-9cc1-ed389a908d4b` and
`3eb12bf6-3105-45f4-bb4a-38fbf009bec0` stopped before provider requests. Run
`51cb2249-fd09-43bc-a314-3f2348b83e12` used jobs=2 and the remote vLLM log
independently records exactly two HTTP-200 chat-completion POSTs. One
structured row for the small capsule was durable at the spec-row path under
that run, with `terminal_status=completed`, `structural_status=valid`,
`unclear=false`, `leaked=false`, 2,728 prompt tokens, 71 completion tokens,
2,799 total tokens, and 10,839.8425 ms elapsed. Its raw target was not
created and its run `calls.jsonl` remained empty when persistence failed; the
second jobs=2 response was not durably persisted. The older root-level row is
an immutable `apparatus_stop/connection_reset` record with no raw bytes. No
spec was selectively regenerated, and no DSH alternate call was made.

The apparatus defect was a Windows path-length failure: the raw target was
262 characters, so `mkdir` succeeded but ordinary `open()` failed. The
tests-first regression was RED, then the smallest Windows extended-path fix
was applied to `miner/experiment.py`, with focused regression coverage in
`miner/tests/test_experiment.py`. Final focused verification was `3 passed,
42 deselected` for the raw-store tests, `6 passed, 39 deselected` for the
experiment subset, and `py_compile` passed. Because valid provider responses
had already been consumed, the fix was not applied retroactively and no
response was retried.

The prerequisite gate is **FAIL**: complete durable/schema/provenance-valid
handoffs are `0/3`; substantive and all alternate gates are not adjudicated.
This is an apparatus/structural failure, not a model-quality conclusion.
The exact read-only Council packet is preserved at ignored
`miner/out/qwen-pipeline-rd/phase2/council-decision-request-bounded-read-phase2.md`.
The current tool surface had no Opus/Sol thread-message dispatcher, so it was
prepared but not sent. Task 5 bounded-read alternate development stops here;
Task 6 remains blocked pending a fresh Council authorization and identity.

Lambda ran for 1,302.692519 seconds, approximately `$0.828657` at
`$2.29/GPU-hour`; provider call-cost fields were `$0.00`. The model was
stopped by the pinned stop script, the local forwarder and internal network
were removed, the SSH tunnel was stopped, and the Lambda VM remains running.

## 2026-08-23 — Task 5 bounded-read Phase 2 apparatus fix round 1

Base commit: `c9430e9`. This was a tests-first, implementation-only repair
after review found that the prior Windows long-path fix prefixed only the
final raw file open. No SSH, Lambda, model, council, alternate panel, or
Task 6 action occurred.

`miner/experiment.py` now canonicalizes relative paths with `abspath`, keeps
existing `\\?\\` paths unchanged, maps long local paths to
`\\?\\C:\\...`, and maps long UNC paths to `\\?\\UNC\\server\\share\\...`.
Parent creation uses the same extended path. Before mkdir, after mkdir, and
before raw open/read, the controller lstat-validates every existing component
and the target. It rejects POSIX symlinks plus Windows
`FILE_ATTRIBUTE_REPARSE_POINT` entries, covering junctions and other reparse
points. Exclusive `xb`, flush, deduplication, and collision behavior remain
unchanged.

Tests were first made RED for the actual >260-character parent root, UNC
canonicalization, and reparse-attribute rejection. Final verification:
`python -m pytest -q miner/tests/test_experiment.py` -> `47 passed, 2
skipped`; the skips are only permission-dependent real Windows symlink
creation tests, while the direct mocked reparse-attribute test passes.
`python -m py_compile miner/experiment.py` and `git diff --check` passed.
No live evidence or prior outcome was changed or retried.

## 2026-08-23 — Task 5 bounded-read Phase 2 v2/v3 continuation stop

Continuation began clean from `9cca8a1`. The requested v2 IDs were
`qwen38-task5-alternate-bounded-read-spec-input-v2` and
`qwen38-task5-alternate-bounded-read-3case-v2`. The v2 pre-live freeze
mechanically selected the remaining small/large/multi strata but stopped
before provider startup when the selected multi-file enclosing region was
2,023 lines, above the fixed 200-line bounded coordinate cap. Only a partial
v2 prompt scaffold was created; model calls were zero, and it was preserved
and retired rather than resumed.

Under the authorized pre-provider apparatus rule, the focused repair split
oversized controller-derived regions into <=200-line coordinates and added
fresh v3 IDs to the Python/Node bounded-read identity allowlists. Focused RED
then GREEN identity tests passed. The fresh v3 IDs were
`qwen38-task5-alternate-bounded-read-spec-input-v3` and
`qwen38-task5-alternate-bounded-read-3case-v3`.

The v3 freeze was `miner/out/qwen-pipeline-rd/phase2/freeze-v3.json`, SHA-256
`a4bf0cd5999f525a4636523b0ba1f65ccbfb420881c3808835b5fd2b91d9b1ba`, with
source SHA-256
`2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e`, nine
prior identities excluded, and zero model calls before freeze. Fresh cases:

| slot | capsule | parent | files / source bytes |
|---|---|---|---:|
| small | `1c698d7a6e3159070884bb8ba1a14ef7476e8194` | `8311d1ac6d23e82e96045c933f4d67ef2b2b5693` | 1 / 26,450 |
| large | `52599452379995ce14f369ed7debe6410cc78c67` | `c48850877745c3a9b2f5a717f0758d312a212975` | 1 / 105,293 |
| multi | `0ca1cf2649fc2f0d7fa795a65d9c84aef62ef462` | `419398d1dd9f3c0babdcfde1d52c249266f59ef0` | 3 / 130,707 |

The one v3 prerequisite run was `a8325562-8c82-47a0-a0df-4b06e223cbea`,
jobs=2, exactly three HTTP-200 provider requests, one attempt each, and zero
retries. Durable raw evidence and attempt rows were `3/3`; raw hashes matched;
all rows were terminal completed, structurally valid, nonempty, and
`unclear=false`. Request IDs in frozen order were
`181a4767-6c45-4284-8246-d1fd5ab563fd`,
`5bc6bb15-c88f-4b66-9402-8acbd7c974e4`, and
`76ea4241-f7ec-4d25-b9f9-bac4be25496d`.

Token/latency metrics were small `481/83/564` tokens and 10,876.2538 ms,
large `1,247/81/1,328` and 10,776.8501 ms, and multi `38,904/155/39,059`
and 7,253.7949 ms. The multi-file structured spec leaked the symbols
`alias`, `default`, `init`, `name`, `param`, and `sig`; its handoff was
therefore unusable. The callable spec gate was `2/3`, so the prerequisite gate
failed. All three responses remain immutable; no replacement or alternate DSH
request was made, and no DSH session/diff/terminal telemetry exists.

The pinned Qwen container was
`254f81e3877305ac780bce106754a1566f49d502ffedb91c01056f45380c8101`, using
Qwen revision `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16/nonthinking,
vLLM digest `sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`,
and DSH digest `sha256:f4a91f67e02ddac14fe7f9e0fd11d9e655470ebafcf1f404476e4cbe294134e3`.
Model wall time was 320.374753 seconds, approximately `$0.203794` at
`$2.29/GPU-hour`; provider call-cost fields were `$0.00`. The model was
stopped, local Qwen/DSH containers and the v3 internal network were removed,
the SSH tunnel was stopped, and the Lambda VM remains running. Council packet:
ignored `miner/out/qwen-pipeline-rd/phase2/council-decision-request-bounded-read-v2-v3-stop.md`.
Task 6 remains blocked.

## 2026-08-23 — Task 5 bounded-read v4 context/lint continuation (local only)

Base `98ff036` remains the immutable v3 boundary. This implementation-only
continuation preserved all v3 records/classification and performed no offline
relabel, SSH/Lambda action, old-canary rerun, provider call, Task 6 action, or
live root creation. The fresh IDs preregistered for a later Phase 2 are
`qwen38-task5-alternate-bounded-read-spec-input-v4` and
`qwen38-task5-alternate-bounded-read-3case-v4`.

`miner/qwen_spec_context.py` now builds a deterministic source-only
specification prompt. It accepts only the subject, canonical unified=3 source
hunks, and buggy-parent source; uses module +/-10 windows, <=200-line
function/class regions, and hunk +/-40 windows for oversized definitions; and
requires every changed path before secondary context. It enforces <=4 regions
per path, <=8 total, <=600 source lines, <=24,000 UTF-8 bytes, and <=8,192
exact pinned-Qwen tokenizer tokens after full prompt rendering. Required-path
or tokenizer overflow is a pre-provider `context_overflow` with zero call;
secondary omissions carry an explicit deterministic marker.

`prompts.spec_leaks` remains the historical v1 function. New v4 records use
`spec-leak-lint-v2` and persist its explicit algorithm hash; definitions/classes
use exact Python identifier tokens, while assignment/local targets require
code styling or distinctive underscore/dunder/capital identifiers. Generic
prose words from the v3 leak context do not trigger v4 lint unless they are
exact code-styled evidence. The tokenizer identity is pinned to the existing
Qwen revision/vLLM apparatus with identity SHA-256
`7452d434d3e17ffb653c385435c8378f20122174c5fbb001f87d5f15678ff62d`.

The freeze helper mechanically applies the existing small-single minimum,
large-single maximum, and multi-file maximum `(file_count, source_bytes, SHA)`
policy only after context preflight, excludes all prior valid/v1/v3 capsule
identities, and binds prompt/context/lint/tokenizer/cap hashes in the freeze
record. Final v4 capsule selection remains deferred until the authorized live
phase; no v4 logical case/root exists yet. RED was the expected missing-module
collection failure; GREEN was `8 passed` for the focused context/lint/freeze
tests, followed by `12 passed, 79 deselected` for the selected context,
generation, and bounded-read identity union. Full suite and live calls were not
run.

## 2026-08-23 — Task 5 v4 spec-context review fix round 2 (local only)

Starting from `e6625d3`, this tests-first wave kept all v4/v1-v3 evidence
immutable and made no model, SSH, Lambda, full-suite, Task 6, or live-root
operation. The active v4 IDs remain unchanged.

The active bounded-read contract now separates `spec_prompt_sha256` for the
direct Qwen specification prompt from `dsh_task_prompt_sha256` for the later
bounded-read task. Historical schema-2 contracts retain their old generic
`prompt_sha256` path; active v4 uses exact schema 3 and an exact
`v4_spec_context` object. Both prompt identities are independently carried
through handoff, contract, plan, case identity, and terminal snapshot.

Canonical source replay now enforces unified=3 context except at exact file
boundaries, validates old/new hunk counts and parent context, copies unchanged
gaps between distant hunks, and rejects overlap, order, tamper, and child
reproduction failures. Freeze loading is schema-2-only for active v4, checks
fresh-selection exclusion/provenance, all caps and hashes, and recomputes the
current Python/Node/profile/recipe/tokenizer/image apparatus against the v4
preregistration before provider construction. Python and Node validate the
same v4 handoff/source/raw-hash bindings; terminal parsing binds both prompt
hashes.

RED: the new round-2 Python tests initially failed on distant replay, the old
v4 identity schema, and stale/apparatus-free freeze records; Node initially
rejected the wished-for active v4 identity schema. GREEN: focused Python
verification `126 passed, 1 skipped`; focused Node verification `32 passed`.
Compile, Node syntax, prereg JSON, and diff checks passed. The shared budget
plugin hash was updated in its two owning historical preregistrations after
the terminal schema addition; no prior outcome was altered.

## 2026-08-23 — Task 5 v4 spec-context review fix round 1 (local only)

Starting from `a14096b`, this tests-first review wave preserved all v1-v3
records and added no live roots, SSH/Lambda activity, provider calls, Task 6
handoffs, or offline relabeling. The active IDs remain
`qwen38-task5-alternate-bounded-read-spec-input-v4` and
`qwen38-task5-alternate-bounded-read-3case-v4`.

The v4 path now requires a durable, hash-verified persisted freeze before
provider construction. Controller-bound Git parent/child blobs are loaded by
exact object identity, per-file hashes are recomputed, canonical unified=3
source hunks are replayed against the parent, and the child bytes must be
reproduced exactly. Freeze cases persist source/diff/context/prompt/tokenizer/
lint/provenance identities and exact rendered prompt/context. The generator
prepares and verifies these inputs before `_start_qwen_run`; it cannot fall
back to the arbitrary-text legacy builder for v4.

Exact tokenizer calls now use the pinned Qwen recipe messages and
`apply_chat_template(tokenize=true, add_generation_prompt=true,
enable_thinking=false)`, accepting only a sequence of integer IDs and
persisting its hash/count. Lint-v2 uses complete parent/child AST symbol
tables, including multiline local targets and import aliases, and remains
post-output/controller-only; historical lint-v1 is unchanged. DSH schema 3
v4 contracts reject generic/non-durable handoffs in both Python and Node.

Tests-first RED: `python -m pytest -q
miner/tests/test_qwen_spec_context_review.py` failed during collection because
the new strict v4 APIs were absent. GREEN focused verification: `134 passed,
1 skipped` across the new review, context, generation, DSH contract, and DSH
pipeline tests; Node focused DSH/batch/budget tests: `30 passed`. Pycompile and
diff checks are required before the local commit. No raw evidence or prior
outcome was changed.

## 2026-08-23 — Task 5 v4 live-panel preflight stop (no model call)

Starting from `96f5731`, the exact v4 experiment roots and logical keys were
absent under both `miner/out/qwen-pipeline-rd` and `miner/out/inference`.
Mechanical frozen-30 selection, excluding all twelve prior valid capsule
identities and v1-v3 experiment identities, resolved to:

| slot | capsule | parent | source bytes | files |
|---|---|---|---:|---:|
| small_single | `2e454031dd0d777d2565188555cc9140989f3343` | `372d4e2f51f348bcb6b4f00966872e8efe9e4d13` | 27,312 | `pydantic/type_adapter.py` |
| large_single | `00b4b4fe9548cdf9195f5909d922b1de8f59850f` | `fc0cb917c9462466661ed5402179ce4687abbb8d` | 105,165 | `pydantic/json_schema.py` |
| multi | `050972eb42e0d42fa5a7cf0da8cd480506e2af3e` | `eb4110e4b1eff77cb3ea7ed487baa045d4b05890` | 133,136 | 2 |

The preregistered exact local/cached tokenizer required for strict v4
`apply_chat_template` token IDs was unavailable (`transformers` and pinned
tokenizer files absent). Only the generic `tokenizers` package and historical
count artifact were present; no remote tokenizer/model call was permitted.
The pre-provider apparatus stop therefore occurred before context freeze,
Lambda startup, spec generation, DSH, or any outcome. Immutable evidence is
`miner/out/qwen-pipeline-rd/preflight-v4-tokenizer-blocked.json` with SHA-256
`59d2a6d4569bf8cac9e656ea96eefc49027dee94575012ee79ceb4da051cb188`.

## Codex Agent 9 — 2026-08-23 — v6 revision-attestation terminal stop

Starting from 28e7baa, the conservative Council continuation preserved v5
and created the exact fresh v6 IDs
qwen38-task5-alternate-bounded-read-spec-input-v6 and
qwen38-task5-alternate-bounded-read-3case-v6. The committed repairs are
72b0da4 (direct immutable snapshot/image attestation), 727cb35 (HF
../../blobs mount geometry), and 358ca75 (attestor shell guard). The v6
freeze kept the same frozen order, capsules, parents/children, source paths,
source hashes, rendered contexts, spec prompts, and token IDs as v5. The
final non-overwriting freeze is
miner/out/qwen-pipeline-rd/qwen38-task5-v6-revision-attestation-r3/freeze-record.json,
internal freeze SHA af5031f4f94c12a18d6b7aac63e37deee0c803538fa592fa716db6a9b4b60d74.
The three cases were:

| slot | capsule | parent | source paths | spec prompt | token IDs |
|---|---|---|---|---|---:|
| small_single | 2e454031dd0d777d2565188555cc9140989f3343 | 372d4e2f51f348bcb6b4f00966872e8efe9e4d13 | pydantic/type_adapter.py | ec7c23054150d3c6ee5f4ba93da19d380b641389bc464432ad55d2cb5e5b5a4e | 1478 |
| large_single | 00b4b4fe9548cdf9195f5909d922b1de8f59850f | fc0cb917c9462466661ed5402179ce4687abbb8d | pydantic/json_schema.py | d2424f1c336542c70b73bc3e0c44bc5b95c2d15915aba3d22d854f88a137fd61 | 749 |
| multi | 050972eb42e0d42fa5a7cf0da8cd480506e2af3e | eb4110e4b1eff77cb3ea7ed487baa045d4b05890 | pydantic/_internal/_generate_schema.py, pydantic/_internal/_validators.py | 9b3ca7e249336ed533d9537e07cc7d9e2ca12ed0be8eeb9c40d1fc41b9d81bf9 | 2234 |

The no-model pinned-image preflight passed once with vLLM 0.27.1, image
digest sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9,
and source commit 6e448d0ea9bf3d88d898b65449ca6dc2aec170ac; raw evidence is
/opt/benchme/qwen-evidence/preflight-20260823T135451Z.txt.

The first private launch stopped before server readiness because the direct
snapshot's relative ../../blobs links were mounted at the wrong container
destination. That raw launch failure is preserved under the ignored v6
evidence root and was corrected test-first without changing the model,
recipe, sampling, capsules, or treatment. The corrected launch reached a
healthy server and loaded the exact snapshot. The independent attestor then
failed closed before accepting runtime identity: Docker's actual
Config.Entrypoint=["vllm","serve"] and Path="vllm" did not match the
validator's incorrectly hard-coded absolute /usr/local/bin/vllm form. Raw
inspect, image, /version, /v1/models, model-realpath, manifest, and Docker-log
evidence is preserved under
miner/out/qwen-pipeline-rd/qwen38-task5-v6-revision-attestation-r3/remote-evidence/
and the corresponding remote /opt/benchme/qwen-evidence/ paths. The local
terminal packet is
miner/out/qwen-pipeline-rd/qwen38-task5-v6-revision-attestation-r3/terminal-packet.json
with SHA-256
4218a9fecea77735c86903e2831dc00bba3ca996ce428fb66f7bb7686a0e1317.

Terminal denominators: provider constructions 0, chat-completions requests
0, specification calls 0, DSH sessions 0, output tokens 0, retries 0, and
model-quality/substantive/latency/cost denominators not applicable. The
valid-quality and alternate structural gates were therefore not evaluated.
The final v6 alternate panel is stopped permanently at the approved
attestation gate; no v7, spec rerun, DSH run, semantic/validator treatment,
Task 6 import, or quality claim is authorized. Qwen/DSH containers and
related networks were removed, remote port 8000 and local tunnel port 18000
were closed, and the Lambda VM remains running.

## 2026-08-23 — Task 5 v4 attested tokenizer sidecar and live spec apparatus stop

Starting from `5c9e7c5`, the exact pinned Lambda image was inspected read-only:
`benchme/vllm-gh200@sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`,
Qwen revision `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, Python `3.12.13`,
transformers `5.15.1`, tokenizers `0.22.2`, and vLLM `0.27.1`. The fixed
offline sidecar contract was added test-first in
`miner/qwen_tokenizer_sidecar.py` and
`ops/qwen/qwen_tokenizer_sidecar_runner.py`. It accepts canonical messages and
frozen options only, mounts the exact snapshot and blob targets read-only under
`--network none`, requires `return_dict=false` for sequence-of-int output, and
attests the image, runtime, artifact manifest
`3ae59b9fed1447ef8a98a82f49c18d32485c92057f0aea38611a94d4d1745905`, and
chat-template hash
`c3cf9e34abf4f9e36c2d72165aa9c132d3e2a725b6c2586aaa3a8af9d7a81041`.
Focused sidecar contracts were `13 passed`; the real offline canary returned
30 IDs and passed the complete attestation.

The first controller-only v4 context freeze selected the same mechanical fresh
strata after reading the exact local pydantic source store, but exposed a
pre-provider hash defect: parser-normalized hunk function headers were not the
strict Git-bound diff text. The focused regression was RED then the smallest
fix preserved the bundle's authoritative diff; the invalid v1 preflight packet
remains immutable. Fresh v2 preflight evidence then passed independently:
freeze SHA `f4fa6c87dccd5e427f57d2475cec56c45236bf2a3ebd0730afee09a8270851f8`,
context packet SHA `688e5bd3dcb7f11cce9d1810094202045e45500855537a3bdea33589eff7a92e`,
and freeze-record SHA `7fb97ccc1a672e3daeba42d30cd8c650b85597a2093a918d244f507f2e622306`.
The fresh cases were `2e454031dd0d777d2565188555cc9140989f3343` (small,
27,418 bytes, one file), `00b4b4fe9548cdf9195f5909d922b1de8f59850f` (large,
105,237 bytes, one file), and `050972eb42e0d42fa5a7cf0da8cd480506e2af3e`
(multi, 133,426 bytes, two files), in that order. Both active v4 roots were
absent before freeze; six sidecar responses were persisted.
After the final runner/runtime attestation tightening, the v2 freeze was
retired without mutation and rebound as fresh pre-provider v3 evidence with
freeze SHA `1cd7cc0c796171ca1916652fa1cae16ae1933aa5db4c07535a3512901b7027c6`,
freeze-record SHA `8da820ebcf98e4e264049679972bfeadccdcd923903430d00927211b07397aab`,
and wrapper SHA `e86cea6520b971fd48536ce224f7f2ec053ac3852012de81a72df68d746660c0`.

The pinned Qwen server then passed the private loopback health gate. Exactly
three spec attempts were made under
`qwen38-task5-alternate-bounded-read-spec-input-v4`, jobs=2, with one attempt
and zero retries each. All three stopped as apparatus with HTTP 404 because
the launch environment omitted `/v1` from `BENCHME_QWEN_BASE_URL`; no model
spec result or quality outcome was received. Elapsed times were 236.9421 ms,
334.7017 ms, and 425.2935 ms; substantive and quality denominators are
unmeasured. The raw packet is
`miner/out/qwen-pipeline-rd/qwen38-task5-v4-tokenizer-sidecar-preflight-v2/live-spec-apparatus-stop.json`
with SHA `0bc596e55dbbb240cd6f96015276f702d90db1d6c1094a1a36e4e7a5ce348dee`.
The focused endpoint regression was `3 passed`. The consumed v4 ID is not
resumed or retried, DSH never started, and no alternate/semantic treatment
claim is made. The Qwen container and tunnel were stopped and removed; the
Lambda VM remains running. A fresh versioned identity would require explicit
preregistration before any further provider call.

## 2026-08-23 — Task 5 v5 endpoint apparatus stop before provider construction

Starting from `02d30c1`, the active pair was rebound to the exact fresh IDs
`qwen38-task5-alternate-bounded-read-spec-input-v5` and
`qwen38-task5-alternate-bounded-read-3case-v5`. The v4 pair remains an
immutable HTTP-404 apparatus failure with zero model output/tokens and was
excluded from v5 selection. The same frozen capsules were used in the frozen
order small/large/multi:
`2e454031dd0d777d2565188555cc9140989f3343`,
`00b4b4fe9548cdf9195f5909d922b1de8f59850f`, and
`050972eb42e0d42fa5a7cf0da8cd480506e2af3e`.

The attested offline sidecar was rerun against the exact cached snapshot and
pinned image; the v5 schema-2 freeze is
`miner/out/qwen-pipeline-rd/qwen38-task5-v5-tokenizer-sidecar-preflight-v2/freeze-record.json`
with SHA `1e18143664aeb133801b30b335ba01186df98567735228683d7ae494ab7694e0`.
The direct sidecar canary returned `1,478` IDs, response SHA
`fb5dae54f6149e6828905c4f3f95200ffae36ca35af5753a537b06ff2452d3e7`, and
`model_load_attempted=false`.

Tests-first endpoint controls were RED before implementation and GREEN after:
focused URL/model-preflight tests `9 passed`, context/freeze/dispatch tests
`32 passed`, active-v5 provider-order tests `2 passed`, and the focused Node
bounded-read/batch contract union passed `22/24` before the exact active-v5
schema assertion was corrected, then the review contract passed `3/3` and
the batch subset passed `22/22`. Pycompile and Node syntax checks passed.

The pinned private server started once with image digest
`sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`.
`GET http://127.0.0.1:18000/v1/models` returned the exact alias and repository
root but no revision field. The strict pre-provider gate therefore stopped
the v5 attempt: provider constructions `0`, chat requests `0`, spec calls
`0`, DSH sessions `0`, output tokens `0`, model-quality denominator `0`.
Raw response SHA is
`3fe000c7d27efd1a1f9582ab31190989589cae977eed31a2e15a2c9f2f0afbc0` and the
stop packet is under the v5 sidecar evidence root. Server evidence
`/opt/benchme/qwen-evidence/server-20260823T130812Z.txt` has SHA
`783e6a75ad6d66fff1ea62c659082a2fa071dd77cf132434847f8fe9ef673986`.
The container and tunnel were stopped, the exited container was removed, and
the VM remains running. Per the continuation rule this is terminal: no v6
endpoint loop, no DSH alternate, no Task 6, and no quality claim.
