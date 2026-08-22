# Qwen Three-Generator Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and validate one immutable, observable BenchMe pipeline for Qwen specifications, DSH alternates, DSH virtual-region semantic mutants, and a frozen 30-capsule Step 5 pilot.

**Architecture:** Keep short behavioral specifications on the existing direct JSON-schema Qwen path. Generalize the proven optimized DeepSeek Harness runtime into typed alternate and semantic treatments, but confine semantic editing to virtual changed regions that are spliced and drift-checked by the existing controller. A stage coordinator freezes every upstream artifact before downstream generation, and the external patch runner uses a prospective stable pytest-identity contract before scoring any candidate.

**Tech Stack:** Python 3.14, pytest, Node.js 24 `node:test`, Docker ARM64, `@deepseek-ai/dsh@0.1.1-rc.2`, vLLM 0.27.1, Qwen/Qwen3.8-27B BF16, Lambda GH200.

## Global Constraints

- Work only in `C:\Users\Srijan\Documents\BenchMe\.worktrees\qwen-dsh-prototype` on `codex/qwen-dsh-prototype`.
- Do not push, open a PR, merge, terminate the Lambda VM, or expose a public model endpoint.
- Preserve every prior experiment ID and artifact. Never overwrite, resume, selectively retry, repair, or regenerate a completed model outcome.
- Apparatus repair gets a focused failing test and a fresh versioned experiment ID. Model-quality failure is evidence, not permission to retry.
- Keep `Qwen/Qwen3.8-27B` revision `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, vLLM 0.27.1, DSH `0.1.1-rc.2`, nonthinking mode, and the official nonthinking sampler fixed.
- Direct specification requests use exactly one model attempt. DSH uses zero retries, one parallel tool call, an 8,192-token response cap, a hard 16-model-step cap, and a 900-second case timeout.
- Keep task-test patches, test oracle IDs, hidden execution feedback, credentials, Git history, and public network outside every generator workspace and prompt.
- Alternates never receive the reference fix. Semantic mutants receive the reference fix but never receive a generated alternate specification.
- Every live stage is preregistered and serially barriered. Persist each terminal outcome before allowing another family to start.
- Use TDD: observe focused tests fail for the intended missing behavior before production edits. Run focused tests only during iteration; no unrelated full repository suite or repeated review waves.
- Stop DSH/model containers, private Docker networks, and SSH tunnels whenever no authorized live stage is active. Leave the Lambda VM running.
- Store unavailable telemetry as explicit null. Never infer provider queue time, request IDs, seed, or cost fields that the runtime cannot observe.
- Stage 5 counts are 30 specifications, 120 independent semantics (four fixed angles per capsule), and two alternates per frozen callable specification; expected legacy alternate shape is 18 capsules / 36 sessions.

---

### Task 1: Authoritative DSH Diff and Stable Validator Identity

**Files:**
- Modify: `miner/deepseek_harness.py`
- Modify: `miner/patchrun.py`
- Modify: `miner/reporter_plugin.py`
- Modify: `miner/tests/test_deepseek_harness.py`
- Modify: `miner/tests/test_patchrun.py`
- Create: `miner/pytest_identity.py`
- Create: `miner/tests/test_pytest_identity.py`
- Create: `miner/tests/test_reporter_plugin.py`

**Interfaces:**
- `WorkspaceSnapshot` contains `manifest: Mapping[str, str]` and immutable `file_bytes: Mapping[str, bytes]` for tracked regular files.
- `stage_parent_workspace(...) -> WorkspaceSnapshot` replaces the hash-only return value.
- `audit_workspace_diff(before: WorkspaceSnapshot, workspace, allowed_write_paths) -> WorkspaceAudit` computes an authoritative multi-file unified diff against preserved bytes.
- `stable_test_identity(path, class_chain, function_name, callspec_indices) -> str` builds a canonical ID from collection structure rather than dynamic parameter reprs.
- The reporter emits raw `nodeid` plus `stable_id` for every outcome; raw IDs remain selectors.
- `stable_status_map(outcomes) -> StableStatusMap` preserves multiplicity and raises `UnstableTestIdentity` on missing mappings, collisions, or cardinality changes.
- Existing `decide()` verdict arms remain unchanged; instability is classified before `decide()`.

- [ ] **Step 1: Write failing DSH preimage tests**

Add tests proving a one-line target edit yields a one-line authoritative diff, a two-file allowlisted edit yields both hunks in sorted path order, and a forbidden edit remains rejected. The expected diff must be a hand-written literal; do not derive it with `audit_workspace_diff` helpers.

- [ ] **Step 2: Verify DSH RED**

Run:

```text
python -m pytest miner/tests/test_deepseek_harness.py -q
```

Expected: fail because the existing snapshot has no pre-edit bytes and reports a changed file as a whole-file addition.

- [ ] **Step 3: Implement immutable workspace snapshots and authoritative audit**

Capture regular-file bytes during staging. Diff every changed allowlisted regular file against those bytes. Sort paths, reject symlinks/new forbidden files, compile every changed `.py` file, concatenate one authoritative diff, and hash that exact UTF-8 text. `nonempty` means at least one authoritative hunk, not merely a changed hash.

- [ ] **Step 4: Write failing validator-v2 tests**

Add literal fixtures proving dynamic raw parameter reprs—object addresses,
Windows/POSIX temp roots, UUIDs, and unordered containers—receive the same
stable identity when path/class/function/callspec indices are unchanged. Add
fixtures for two collected items colliding on one stable key, missing stable
IDs, GOLD-vs-GOLD maps with equal stable identities/statuses, and maps with
unequal cardinality or status.

Tests must prove collision/cardinality ambiguity raises instead of merging outcomes.

- [ ] **Step 5: Verify validator RED**

Run:

```text
python -m pytest miner/tests/test_pytest_identity.py miner/tests/test_patchrun.py -q
```

Expected: fail because no canonical identity module or pre-candidate stability gate exists.

- [ ] **Step 6: Implement the prospective canonical identity contract**

Capture stable identity during pytest collection from repository-relative
path, class/function identity, and `callspec.indices`. Do not parse or scrub
runtime parameter reprs. Preserve each raw selector beside its stable ID.
Refuse missing IDs, collisions, or count changes. Add a patch-runner helper
that compares two GOLD stable maps before any candidate and returns either a
stable baseline or `apparatus:unstable_test_identity`.

- [ ] **Step 7: Verify Task 1 GREEN**

Run:

```text
python -m pytest miner/tests/test_deepseek_harness.py miner/tests/test_pytest_identity.py miner/tests/test_reporter_plugin.py miner/tests/test_patchrun.py -q
python -m py_compile miner/deepseek_harness.py miner/pytest_identity.py miner/reporter_plugin.py miner/patchrun.py
git diff --check
```

- [ ] **Step 8: Commit locally**

Commit Task 1 code and tests. Do not run a live model or patch candidate.

---

### Task 2: Typed Immutable Pipeline Records and Single-Attempt Specification Recipe

**Files:**
- Create: `miner/pipeline_records.py`
- Create: `miner/tests/test_pipeline_records.py`
- Create: `miner/recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json`
- Modify: `miner/tests/test_inference.py`
- Modify: `docs/miner/qwen-inference-records.md`

**Interfaces:**
- `LogicalOutcomeKey(experiment_id, capsule_sha, family, sample_index)` is the unique logical identity.
- `OutcomeStore(root: Path).create(outcome: Mapping[str, Any]) -> Path` writes one canonical JSON record with exclusive creation and fsync.
- `OutcomeStore.append_event(event)` appends attempt/session events under a lock and flushes them before returning.
- `classify_outcome(...)` emits independent `apparatus_status`, `structural_status`, `substantive_status`, and `hidden_status` fields; no composite status replaces them.
- New recipe equals `qwen3.8-27b-bf16-nonthinking-v2.json` except `retry.max_attempts == 1` and therefore has a new canonical hash.

- [ ] **Step 1: Write failing write-once record tests**

Test exclusive creation, duplicate logical-key refusal, canonical hash stability, explicit null telemetry, fsync/flush-visible append behavior, and safe experiment/path validation. A second write to the same key must leave the first bytes unchanged.

- [ ] **Step 2: Verify record RED**

Run:

```text
python -m pytest miner/tests/test_pipeline_records.py -q
```

Expected: fail because `pipeline_records.py` does not exist.

- [ ] **Step 3: Implement the minimal record store**

Reuse `inference.canonical_json_bytes` and existing experiment-ID validation. Keep raw responses/transcripts hash-addressed and records free of endpoint credentials. Do not move or rewrite historical records.

- [ ] **Step 4: Write the single-attempt recipe and failing recipe contract test**

Copy every value from the v2 nonthinking recipe and change only `retry.max_attempts` to `1`. The test loads both recipes, compares recursively, and asserts the only value difference is that field and the canonical hashes differ.

- [ ] **Step 5: Verify Task 2 GREEN**

Run:

```text
python -m pytest miner/tests/test_pipeline_records.py miner/tests/test_inference.py -q
python -m py_compile miner/pipeline_records.py
git diff --check
```

- [ ] **Step 6: Document and commit locally**

Document the four status dimensions, exclusive logical records, single-attempt rule, and null policy. Commit Task 2 only.

---

### Task 3: Family-General DSH Planner, Virtual Regions, and Remote Operator

**Files:**
- Modify: `miner/deepseek_harness.py`
- Create: `miner/dsh_pipeline.py`
- Create: `miner/tests/test_dsh_pipeline.py`
- Modify: `ops/dsh/benchme-budget-core.mjs`
- Modify: `ops/dsh/benchme-budget-plugin.mjs`
- Modify: `ops/dsh/tests/benchme-budget-core.test.mjs`
- Modify: `ops/dsh/run_case.sh`
- Create: `ops/dsh/run_batch.sh`
- Create: `ops/dsh/tests/run-batch-contract.test.mjs`
- Modify: `docs/miner/qwen-dsh-runbook.md`

**Interfaces:**
- `AlternateRequest` contains capsule/parent/subject, accepted spec text/hash/provenance, source paths, and allowed write paths. It has no reference-diff, test, or oracle field.
- `SemanticRequest` contains capsule/parent/subject, one frozen angle, reference source diff, source-coordinate region maps, and virtual-file hashes. It has no test, oracle, alternate-spec, or repository-workspace field.
- `DshTreatmentPlan` contains family, immutable key, prompt/profile/plugin/image/source hashes, allowed evidence and write paths, 16-step/8,192-token/900-second limits, and required terminal artifacts.
- `stage_alternate_workspace(request, destination) -> WorkspaceSnapshot` stages the source-only parent tree with no `.git`, tests, credentials, or hidden files.
- `stage_semantic_workspace(request, destination) -> VirtualRegionMap` writes only deterministic virtual region files.
- `finalize_semantic(...)` maps virtual edits back through existing splice logic, then applies syntax, drift, no-change, and reference-equivalence rejection.
- `finish_semantic_edit` is a family-specific terminal tool requiring exactly `why_wrong`, `distinguishing_input`, and `confidence`; alternates retain the existing argument-free `finish_edit`.
- `run_batch.sh JOBS MANIFEST OUTPUT_ROOT` accepts only jobs 1, 2, or 4, uses unique workspace/session/evidence roots, never retries, and exits nonzero if any case lacks a terminal record.

- [ ] **Step 1: Write failing typed-boundary tests**

Prove `AlternateRequest` cannot accept reference/test/oracle fields, `SemanticRequest` cannot accept a spec/repository/test field, and canonical plans include all required hashes and limits.

- [ ] **Step 2: Write failing staging and finalization tests**

Use real frozen fixtures to prove:

- alternate staging omits `.git` and test paths while preserving required source paths;
- semantic virtual files round-trip unchanged;
- one disjoint-region edit maps to the correct original coordinates;
- drift, syntax error, empty edit, reference-equivalent edit, extra file, malformed claim, and forbidden path fail closed; and
- a valid `finish_semantic_edit` event contains nonempty `why_wrong`, concrete `distinguishing_input`, and `confidence` in the frozen enum.

- [ ] **Step 3: Verify Python RED**

Run:

```text
python -m pytest miner/tests/test_dsh_pipeline.py miner/tests/test_deepseek_harness.py -q
```

Expected: fail because the family-general adapter and virtual-region interfaces do not exist.

- [ ] **Step 4: Write failing batch-launcher behavior tests**

Test the real launcher against fake commands/workspaces: reject jobs 0/3/8, preserve input order in the aggregate, isolate every output root, never rerun a failed case, and return fail-closed aggregate status.

- [ ] **Step 5: Verify launcher RED**

Run:

```text
node --test ops/dsh/tests/run-batch-contract.test.mjs
```

- [ ] **Step 6: Implement family-general planning, staging, audit, and launcher**

Reuse the pinned DSH profile, `finish_edit`, pre-step limiter, and private run-case script. Keep all controller writes on the controller process. Preserve raw DSH sessions before parsing. Record profile/plugin/image identities and unavailable provider metrics as null.

- [ ] **Step 7: Verify Task 3 GREEN**

Run:

```text
python -m pytest miner/tests/test_dsh_pipeline.py miner/tests/test_deepseek_harness.py -q
node --test ops/dsh/tests/benchme-budget-core.test.mjs ops/dsh/tests/run-batch-contract.test.mjs
python -m py_compile miner/deepseek_harness.py miner/dsh_pipeline.py
bash -n ops/dsh/run_case.sh ops/dsh/run_batch.sh
git diff --check
```

- [ ] **Step 8: Perform no-model image/config preflight and commit**

Build a fresh versioned DSH image, run Node tests inside it, dump the composed profile, and verify one `finish_edit`, `maxSteps: 16`, nonthinking mode, no test/runtime tool, and no public network. Record digests without making a model request. Update the runbook and commit locally.

---

### Task 4: Stage Coordinator and Frozen Specification Handoff

**Files:**
- Create: `miner/qwen_pipeline.py`
- Create: `miner/tests/test_qwen_pipeline.py`
- Modify: `miner/generate.py`
- Modify: `miner/tests/test_generate.py`
- Create: `docs/miner/2026-08-23-qwen-pipeline-preregistration.json`

**Interfaces:**
- `PipelineConfig` freezes capsule source, family treatments, counts, jobs, prompts/schemas/controllers, validator, and runtime hashes.
- `freeze_spec_source(records, destination) -> FrozenSpecSource` validates 30 terminal rows, exactly one attempt per imported row, zero consumed retries, eligibility, leakage, provenance, and callable-row shape; it writes once.
- `plan_pipeline(config) -> PipelinePlan` is pure and lists every logical key in stage order.
- `run_pipeline(plan, transports)` runs stage barriers and refuses a downstream stage when any upstream terminal record or frozen source is absent.
- CLI subcommands are `plan`, `freeze-specs`, `run-stage`, `audit`, and `report`. `plan` and `--dry-run` make zero calls and write nothing.

- [ ] **Step 1: Write failing pure-plan and dry-run tests**

Assert exact 30/120/callable-alternate keys, deterministic order, no duplicate keys, and zero provider/store/SSH calls in dry-run.

- [ ] **Step 2: Write failing frozen-spec import tests**

Use a copy of the historical 30-row record shape. Prove import refuses missing rows, retries, mismatched model/recipe/prompt/schema/capsule hashes, malformed provenance, duplicate identities, leaked/unclear rows as callable, and output overwrite. Prove valid ineligible rows remain visible and do not disappear from denominators.

- [ ] **Step 3: Verify Task 4 RED**

Run:

```text
python -m pytest miner/tests/test_qwen_pipeline.py miner/tests/test_generate.py -q
```

Expected: fail because the coordinator/freeze interfaces are absent and spec writes are not yet exclusive.

- [ ] **Step 4: Implement the coordinator and exclusive specification persistence**

Keep existing prompt builders and direct Qwen client. Replace only silent spec overwrite with exclusive logical persistence for new pipeline runs; historical import remains read-only. Stop and persist the first session-limit/apparatus result without draining new submissions beyond the already bounded window.

- [ ] **Step 5: Freeze the Step 5 preregistration**

The JSON contains exact IDs, 30-capsule source hash/order, frozen angles, expected counts, profile/recipe/controller/validator hashes, gates, and immutable-outcome rules. Live experiment IDs remain absent until their directories are checked new and empty.

- [ ] **Step 6: Verify Task 4 GREEN and commit**

Run:

```text
python -m pytest miner/tests/test_qwen_pipeline.py miner/tests/test_generate.py miner/tests/test_generation_jobs.py miner/tests/test_pipeline_records.py -q
python -m py_compile miner/qwen_pipeline.py miner/generate.py
git diff --check
```

Commit locally. No live generation in Task 4.

---

### Task 5: Fresh Alternate Gate and Semantic Treatment Selection

**Files:**
- Create ignored immutable evidence under: `miner/out/qwen-pipeline-rd/`
- Modify: `docs/miner/qwen-pipeline-development-ledger.md`
- Modify: `docs/AGENTS_LOG.md`

**Interfaces:**
- Fresh alternate panel: three capsules not in the prior DSH case study, including one multi-file case; two independent sessions per capsule may be used only after the first per-capsule gate is preregistered.
- Fresh semantic matched panel: three capsules, one direct structured and one DSH virtual-region outcome for the same fixed angle/capsule.
- No pilot candidate is run before validator-v2 NULL/GOLD controls are stable.

- [ ] **Step 1: Freeze panels and treatment hashes before Lambda startup**

Select cases mechanically by preregistered size/file-count strata without inspecting candidate outputs. Write IDs, source hashes, prompts/profiles, order, gates, and adjudication rubric. Confirm every experiment/output root is new.

- [ ] **Step 2: Run one synthetic tripwire for each new DSH workspace shape**

Run one alternate and one semantic synthetic task exactly once. Require terminal transcript, no forbidden paths, authoritative diff, valid claim for semantic, ≤16 requests, no retries, and complete available telemetry. Pre-outcome apparatus repair uses one focused regression and a fresh ID; valid wrong output is preserved.

- [ ] **Step 3: Run the fresh alternate gate at jobs 4**

Require 3/3 structural outcomes and at least 2/3 source-level correct outcomes, zero forbidden writes, zero truncation/retries, median ≤16 steps, and p95 ≤89.32 seconds. Preserve all raw sessions and diffs before adjudication.

- [ ] **Step 4: Run the matched semantic comparison**

Run three direct single-attempt outcomes and three DSH virtual-region outcomes in the frozen order. Adjudicate blind to transport where practical. Select by: plausible-wrong-with-executable-witness count, structural count, then latency/tokens. Require the selected treatment to be 3/3 structural and at least 2/3 useful with zero drift/reference-equivalent outputs.

- [ ] **Step 5: Council gate only on valid quality failure**

If alternate or both semantic treatments miss substantive gates, stop further live tuning and send one bounded decision request to the existing Opus/Sol Council seats with code, prompts, raw artifacts, metrics, and chronology. Use Fable only if those seats identify an unresolved architecture-level conflict. Ordinary apparatus bugs stay in the tests-first repair loop.

- [ ] **Step 6: Stop services, audit, record, and commit summaries**

Stop containers/networks/tunnels, leave the VM running, independently recompute hashes/counts/latency/tokens/retries/cost, append the development ledger and codex agent 9 entry, and commit only tracked summaries—not raw reasoning transcripts.

---

### Task 6: Unified Frozen 30-Capsule Step 5 Pilot

**Files:**
- Create ignored immutable evidence under: `miner/out/qwen-three-generator-pilot/`
- Modify: `docs/miner/qwen-pipeline-development-ledger.md`
- Create: `docs/miner/2026-08-23-qwen-three-generator-pilot.md`
- Modify: `docs/AGENTS_LOG.md`

**Interfaces:**
- Specification count: 30 immutable imported outcomes if every import gate passes; otherwise one fresh 30-row stage under one new ID.
- Semantic count: 120 independent outcomes using the selected treatment and four frozen angles.
- Alternate count: two independent outcomes per preregistered callable specification; expected 18 capsules / 36 outcomes.
- DSH jobs: 4. Direct specification jobs: 4 only if a synthetic no-outcome canary passes; otherwise the preregistered fresh stage uses jobs 2 under its own ID.

- [ ] **Step 1: Materialize and hash the final pilot plan**

Resolve the selected semantic treatment and frozen spec source into a canonical plan. Verify no logical key or output path exists and all NULL/GOLD validator controls are stable before candidate generation.

- [ ] **Step 2: Freeze specifications**

Import the historical exact 30 rows only if all import gates pass. Otherwise execute one fresh 30-row single-attempt stage without selective retry. Freeze eligible/callable rows and their exact source hash before alternates.

- [ ] **Step 3: Generate alternates**

Run two independent DSH sessions for each callable row at jobs 4. Persist each terminal record/session/workspace audit before scheduling beyond the bounded window. Never expose the fix or validator result.

- [ ] **Step 4: Generate semantic mutants**

Run the four fixed angles per capsule at jobs 4 when DSH is selected, or the separately frozen direct concurrency when direct is selected. Persist every outcome. Never expose tests or execution feedback.

- [ ] **Step 5: Execute external validation**

Run NULL/GOLD stability controls first. Then run hidden task tests for every structural candidate. Run parent-regression validation for alternates and for semantic survivors, using validator-v2 raw and canonical maps. Candidate outcomes are never regenerated after validation.

- [ ] **Step 6: Audit and compute the report**

Independently recompute logical counts, unique IDs, hashes, forbidden paths, structural/substantive/hidden statuses, p50/p95 latency, token totals, steps/tools/retries, throughput, warm and billed cost, and service-stop confirmation. Report per-attempt and capsule-clustered denominators separately.

- [ ] **Step 7: Verify tracked code and records**

Run the focused union only:

```text
python -m pytest miner/tests/test_inference.py miner/tests/test_generation_jobs.py miner/tests/test_generate.py miner/tests/test_deepseek_harness.py miner/tests/test_dsh_pipeline.py miner/tests/test_pipeline_records.py miner/tests/test_qwen_pipeline.py miner/tests/test_pytest_identity.py miner/tests/test_reporter_plugin.py miner/tests/test_patchrun.py miner/tests/test_qwen.py miner/tests/test_qwen_ops.py -q
node --test ops/dsh/tests/benchme-budget-core.test.mjs ops/dsh/tests/run-batch-contract.test.mjs
python -m py_compile miner/inference.py miner/generate.py miner/deepseek_harness.py miner/dsh_pipeline.py miner/pipeline_records.py miner/qwen_pipeline.py miner/pytest_identity.py miner/reporter_plugin.py miner/patchrun.py
git diff --check
```

- [ ] **Step 8: Final focused review, service shutdown, and local commit**

Use one Luna xhigh read-only whole-branch review. If it finds concrete Critical/Important apparatus defects, use one bounded Luna fix wave with focused tests and one scoped re-review. Do not run repeated review waves. Stop all model/DSH containers, networks, and tunnels; leave Lambda running. Commit the final tracked report/log updates locally. Do not push or merge.

---

## Completion Gate

Step 5 is complete when:

- all planned logical outcomes are terminal or explicitly classified under immutable IDs;
- no forbidden-access outcome occurred;
- validator-v2 and per-capsule NULL/GOLD stability evidence precede candidate verdicts;
- apparatus, structural, substantive, and hidden-verifier results have separate denominators;
- the report includes all requested provenance, concurrency, latency, token, retry, throughput, and cost fields;
- focused verification is fresh and passing;
- one final focused review is resolved;
- DSH/model containers, networks, and tunnels are stopped while the Lambda VM remains running; and
- the branch is locally committed, clean, unpushed, and unmerged.

Missing a numerical quality target is a valid Step 5 result and must be reported honestly. It is not permission to tune against consumed outcomes.
