# OpenCode Go DeepSeek Census Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use
> superpowers:subagent-driven-development to implement this plan task-by-task.
> Use only GPT-5.6 Luna, MAX reasoning, Fast/priority service. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and run an append-only, quota-resumable OpenCode Go DeepSeek V4
Flash treatment over the exact matched 322-capsule Claude census schedule,
ending with external validation and a pre-adjudication comparison report.

**Architecture:** Preserve the approved OpenCode runner and guard unchanged
where possible. Add an identity-only schedule freezer, make the existing pilot
controller depend on plan-provided counts and tripwire identities instead of
30/186 literals, then add a census-specific planner/operator around that shared
controller. Quota denials are physical launch evidence but never terminal model
outcomes; survivor patches are frozen for later shared-method adjudication.

**Tech Stack:** Python 3, pytest, Node 22, OpenCode CLI 1.18.15, OpenCode Go
`deepseek-v4-flash`, Docker Desktop, existing `miner/patchrun.py`, Git/GitHub.

## Global Constraints

- Primary census workload: 322 spec + 264 alternate + 1,266 semantic = 1,852
  terminal logical rows.
- Derive membership only from the locked census and frozen Claude manifest
  hashes named in the design. Never use Claude patch/result quality fields.
- Model `opencode-go/deepseek-v4-flash`; steps=32; output cap=16,384; wall
  deadline=1,800 seconds; jobs=4; zero repair turns.
- One accepted provider outcome per logical key. Preserve every physical launch
  identity, including pre-outcome quota denials.
- Never overwrite, selectively retry, regenerate a completed key, replace an
  unusable fresh specification, or change prompts/settings after live outcomes.
- Continue through model-quality failure and no-change. Stop on unsafe access
  or write, corrupt/missing evidence, unknown treatment identity, or credentials.
- No survivor adjudication in this run. Freeze survivors for a later method-
  matched Claude/Codex adjudication phase.
- Do not modify, rebase, merge, or write into the Claude/main worktree.
- Keep bulky raw evidence ignored; commit hashes, inventories, reports, and
  reusable code only.
- Do not run a broad full suite. Use focused tests and explicit baseline notes.

---

### Task 1: Freeze the Matched Census Schedule

**Files:**

- Create: `miner/opencode_census_schedule.py`
- Create: `miner/tests/test_opencode_census_schedule.py`
- Create: `ops/opencode/build_census_schedule.py`
- Create: `docs/miner/2026-08-26-opencode-go-census-schedule.json`

**Interfaces:**

- Consumes: locked census JSON and frozen Claude generation manifest JSONL.
- Produces:
  `derive_schedule(capsules_path: Path, claude_manifest_path: Path) -> CensusSchedule`
  and canonical `CensusSchedule.to_json_bytes() -> bytes`.

- [ ] **Step 1: Write RED identity tests**

```python
def test_schedule_is_identity_only_and_exact():
    schedule = derive_schedule(CENSUS, CLAUDE_MANIFEST)
    assert schedule.counts == {
        "spec": 322, "alternate": 264, "semantic": 1266, "total": 1852
    }
    assert len(set(schedule.logical_keys)) == 1852
    assert "patch_path" not in schedule.to_json_bytes().decode()
    assert "cost_usd" not in schedule.to_json_bytes().decode()
```

- [ ] **Step 2: Run the RED tests**

Run:
`python -m pytest miner/tests/test_opencode_census_schedule.py -q`

Expected: FAIL because the module does not exist.

- [ ] **Step 3: Implement canonical derivation**

Validate source hashes, census order, family names, angle membership, duplicate
identities, and capsule membership. Assign alternate sample indices by stable
per-capsule manifest order and semantic sample indices by the existing frozen
angle order. Serialize only identities and provenance hashes.

- [ ] **Step 4: Generate and independently recount the committed artifact**

Run the builder with an explicit read-only Claude manifest path. Re-read the
artifact in a separate Python process and assert 322/264/1,266/1,852 plus its
self-hash.

- [ ] **Step 5: Verify and commit**

Run focused tests, `python -m py_compile` for new Python files, and
`git diff --check`.

Commit: `feat: freeze matched OpenCode census schedule`

### Task 2: Make the Proven Controller Plan-Size Agnostic

**Files:**

- Modify: `miner/opencode_full_pilot.py`
- Modify: `miner/tests/test_opencode_full_pilot.py`

**Interfaces:**

- Consumes: existing `FullPilotPlan.counts`, `spec_keys`,
  `tripwire_capsule_shas`, and downstream logical keys.
- Produces: the same public 30-pilot behavior plus dynamic barriers and exact
  accounting for any frozen plan. Historical 30-pilot artifacts keep their
  original plan hash and are never resumed under this amended controller; a
  newly built plan truthfully carries the amended controller-source hash.

- [ ] **Step 1: Add RED regression tests for a non-30 synthetic plan**

```python
def test_controller_barriers_use_plan_counts_not_30_or_186(tmp_path):
    plan = synthetic_plan(spec=4, alternate=2, semantic=8, tripwire=1)
    controller = controller_for(plan, tmp_path)
    complete_all_with_fake_runner(controller)
    assert controller.audit() == {
        "spec": 4, "alternate": 2, "semantic": 8, "total": 14
    }
```

- [ ] **Step 2: Confirm RED failures identify only hard-coded barriers**

Run the new test plus the complete existing OpenCode full-pilot test file.

- [ ] **Step 3: Replace literals with plan-derived values**

Use `len(plan.spec_keys)`, `plan.counts[family]`, `plan.counts["total"]`, and
the explicit tripwire SHA sets. Preserve `build_full_pilot_plan()` behavior,
counts, ordering, stage semantics, and historical frozen artifacts. Do not pin
or spoof the old controller hash: a fresh rebuild must change because the plan
binds the current planner source.

- [ ] **Step 4: Verify backward compatibility**

Run:
`python -m pytest miner/tests/test_opencode_full_pilot.py -q`

Expected: all existing and new tests pass; a fresh 30-pilot rebuild records the
new controller-bound hash, while committed historical 30-pilot plans and
terminal evidence remain byte-for-byte untouched and are rejected rather than
silently resumed under the amended identity.

- [ ] **Step 5: Commit**

Commit: `refactor: generalize OpenCode stage barriers`

### Task 3: Add the 1,852-Row Census Planner and CLI

**Files:**

- Create: `miner/opencode_census.py`
- Create: `miner/tests/test_opencode_census.py`
- Create: `ops/opencode/run_census.py`
- Modify: `miner/opencode_full_pilot.py` only for shared public helpers proven
  necessary by RED tests.

**Interfaces:**

- Consumes: `CensusSchedule`, existing `FullPilotPlan`, `PilotController`,
  `OpenCodeAttempt`, source loader, prompts, guard, and runner.
- Produces:
  `build_census_plan(schedule_path: Path, ...) -> FullPilotPlan` and CLI commands
  `plan`, `prepare`, `run-stage`, `freeze-handoff`, and `audit`.

- [ ] **Step 1: Write RED exact-plan tests**

Assert canonical order, exact key counts, unique keys, deterministic plan hash,
candidate bases, prompt profiles, source-only staging, and a three-capsule
downstream tripwire selected before outcomes.

- [ ] **Step 2: Write RED resume and unusable-spec tests**

Prove persisted-record-wins, untouched-key continuation, one terminal row per
logical key, and scheduled `spec_unusable` alternate rows without model calls.

- [ ] **Step 3: Implement the minimal census planner**

Reuse the existing controller; do not duplicate the 2,200-line pilot module.
Bind experiment ID, schedule hash, capsule hash, runner/config/plugin hashes,
model limits, and jobs into the plan.

- [ ] **Step 4: Add a pure dry-run CLI**

The dry run must make no Docker, model, auth, network, or evidence mutation and
must print exact counts, hashes, barriers, and continuation policy.

- [ ] **Step 5: Verify and commit**

Run census, schedule, full-pilot, runner, and guard focused tests; compile and
diff checks.

Commit: `feat: add guarded OpenCode census planner`

### Task 4: Add Quota-Pause Evidence and Rolling Dispatch

**Files:**

- Modify: `miner/opencode_runner.py`
- Modify: `miner/opencode_full_pilot.py`
- Modify: `miner/opencode_census.py`
- Modify: `miner/tests/test_opencode_runner.py`
- Modify: `miner/tests/test_opencode_full_pilot.py`
- Modify: `miner/tests/test_opencode_census.py`

**Interfaces:**

- Produces `QuotaPause(EvidenceError)` with redacted provider evidence and
  `run_stage(stage: str, *, max_new: int | None = None)`.
- Maintains append-only `launch-attempts.jsonl` separately from terminal rows.

- [ ] **Step 1: Write RED quota-classification tests**

Use fixed stderr/event fixtures for 429, weekly/monthly quota, usage limit, and
ordinary transport failure. Require fail-closed classification only when no
valid assistant outcome/session patch exists.

- [ ] **Step 2: Write RED rolling-dispatch tests**

Prove at most jobs=4 calls are in flight, no new key is submitted after the
first quota pause, already-running valid outcomes remain terminal, the denied
key remains untouched, and resume uses a fresh physical root without changing
the logical plan.

- [ ] **Step 3: Implement the smallest dispatcher change**

Submit only enough futures to fill the concurrency window. Refill after a
completed safe outcome. On `QuotaPause`, stop refill, drain already-running
futures, append the launch evidence, and return a nonzero quota-pause status.

- [ ] **Step 4: Add chunk caps**

Support `--max-new 32` for the first checkpoint and `--max-new 128` later.
Chunking must not alter order, prompts, plan hash, or logical identity.

- [ ] **Step 5: Verify and commit**

Run all modified focused tests and preserved 30-pilot regressions.

Commit: `feat: pause OpenCode census safely on quota`

### Task 5: Census Preflight, Metrics, and Evidence Inventory

**Files:**

- Create: `miner/opencode_census_preflight.py`
- Create: `miner/tests/test_opencode_census_preflight.py`
- Create: `miner/opencode_census_report.py`
- Create: `miner/tests/test_opencode_census_report.py`
- Create: `ops/opencode/run_census_preflight.py`
- Create: `.superpowers/sdd/2026-08-26-opencode-go-census/progress.md`

**Interfaces:**

- Preflight consumes the frozen plan and exact runtime contract; it produces a
  redacted immutable treatment freeze packet.
- Reporter consumes terminal/attempt/guard/session/candidate/validation rows;
  it produces deterministic pre-adjudication metrics and archive inventory.

- [ ] **Step 1: Write RED preflight tests**

Require exact image/config/plugin/controller/schedule/census hashes, model,
limits, tools, jobs, auth metadata without values, and no unresolved field.

- [ ] **Step 2: Write RED report tests**

Require ITT and structural denominators, quota pauses, spec usability/leakage,
patch yield, tool decisions, disallowed attempts, tokens, latency, cost,
validation statuses, and matched Claude keys. Reject any adjudication field or
claim such as `correct_alternate` or `meaningful_mutant`.

- [ ] **Step 3: Implement preflight and report contracts**

Keep metrics pure and deterministic. Store unavailable provider revision,
sampling, seed, or request IDs as explicit nulls.

- [ ] **Step 4: Initialize the durable progress ledger**

Record branch, commits, baseline 156 passed/3 skipped and Node 8 passed/2
skipped, the unrelated inherited Qwen v5/v6 baseline failures, current stage,
attempted roots, exact counts, quota state, and next valid gate.

- [ ] **Step 5: Verify and commit**

Commit: `feat: add OpenCode census preflight and reporting`

### Task 6: Independent Implementation Review and Freeze

- [ ] **Step 1: Run all OpenCode/census focused tests and static checks**

Include schedule, census, controller, runner, guard, preflight, report, Node
guard tests, `py_compile`, and `git diff --check`.

- [ ] **Step 2: Dispatch one fresh Luna Max Fast read-only review**

Review exact design/plan coverage, schedule derivation, information boundaries,
quota semantics, backward compatibility, and forbidden adjudication.

- [ ] **Step 3: Resolve only concrete Critical/Important findings**

Use one bounded tests-first fix wave and one focused re-review. Do not tune
model prompts or treatment values.

- [ ] **Step 4: Commit the treatment freeze**

Commit the freeze packet and progress ledger. Secret-scan the branch before
any push.

### Task 7: Synthetic Gates and First 32 Census Outcomes

- [ ] **Step 1: Run fresh boundary and exact-edit synthetic identities**

Require complete raw/session/guard/tree evidence, denied outside access, exact
allowed edit, no credential match, and stopped children.

- [ ] **Step 2: Run the three designated census specification tripwire rows**

These are final logical outcomes, not disposable retries.

- [ ] **Step 3: Continue to exactly 32 terminal specification rows**

Run jobs=4 with `max_new` bounded so the checkpoint stops at 32 total terminal
spec outcomes.

- [ ] **Step 4: Audit mechanics and usage**

Quality cannot fail this gate. Stop only for unsafe access/write, corrupt
evidence, unknown identity, credentials, or quota pause.

### Task 8: Complete Specifications and Freeze the Handoff

- [ ] **Step 1: Run untouched specification keys in 128-outcome chunks**

Persist every outcome and stop automatically on quota. Resume only untouched
keys after reset/top-up.

- [ ] **Step 2: Reconcile exact 322-row specification accounting**

Report accepted, unusable, leakage-lint, tokens, latency, cost, and physical
quota attempts separately.

- [ ] **Step 3: Freeze one hash-bound 322-row fresh-spec handoff**

Materialize scheduled `spec_unusable` alternate rows before any alternate
provider call.

### Task 9: Complete Matched Alternates and Semantics

- [ ] **Step 1: Run the deterministic downstream tripwire**

Audit safety/evidence only, then continue regardless of model quality.

- [ ] **Step 2: Run untouched keys in canonical 128-outcome chunks**

Keep jobs=4, one accepted outcome per key, zero repair turns, and append-only
physical roots. Reconcile cost after each chunk.

- [ ] **Step 3: Stop at exact 1,852 terminal rows**

Require 322 spec, 264 alternate, and 1,266 semantic keys, with no duplicate or
missing logical identity. Stop all OpenCode/Docker children.

### Task 10: External Validation Without Survivor Adjudication

**Files:**

- Create: `docs/miner/2026-08-26-opencode-go-census.md`
- Create: `docs/miner/2026-08-26-opencode-go-census-evidence-inventory.json`
- Modify: `docs/AGENTS_LOG.md`

- [ ] **Step 1: Freeze candidate manifests and controls**

Alternates use parent bases; semantics use gold-applied bases. Preserve NULL,
GOLD, candidate, and apparatus identities append-only.

- [ ] **Step 2: Run the unchanged validator at jobs=4**

Validate frozen patches only. Never restart OpenCode or regenerate a patch.

- [ ] **Step 3: Compute pre-adjudication comparisons**

Compare ITT yield, applicability, hidden/regression kills, survivors, safety,
steps, tokens, latency, throughput, cost, and exact matched keys against Claude
and the separate OpenCode 30 pilot. State all denominator and harness
differences.

- [ ] **Step 4: Freeze survivors for later shared-method review**

Record canonical patch hash, family, angle, source base, and validation
provenance only. Do not classify correctness or mutant meaningfulness.

- [ ] **Step 5: Package and verify evidence**

Create a local immutable archive, a second durable copy, path/size/SHA-256
inventory, excluded-path audit, and credential scan.

- [ ] **Step 6: Commit report and inventory**

Commit: `docs: report guarded OpenCode census`

### Task 11: Final Review and GitHub Handoff

- [ ] **Step 1: Dispatch one fresh Luna Max Fast final read-only review**

Reconcile all counts, hashes, safety traces, validation rows, cost, report
language, absence of adjudication, archive metadata, and clean status.

- [ ] **Step 2: Resolve at most one bounded Critical/Important defect wave**

Never rerun model outcomes. Revalidate only frozen artifacts affected by a
concrete apparatus/report defect.

- [ ] **Step 3: Push the experiment branch after a final secret scan**

Push `codex/opencode-go-census-v1` as provenance. Do not open a giant stacked
merge PR into `main`.

- [ ] **Step 4: Prepare future integration notes**

Specify two small main-based PRs: provider-neutral evidence/schedule contracts,
then guarded OpenCode runner/coordinator. Preserve historical Qwen branches and
worktrees until those extractions and the later shared adjudication finish.

- [ ] **Step 5: Delete the supervisor automation and deliver results**

Report experiment outcomes, limitations, quota usage, comparison, archive and
branch locations, deferred adjudication status, and next PR/adjudication gates.
