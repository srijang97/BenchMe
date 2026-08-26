# OpenCode Go DeepSeek Census — Streamlined Research Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use
> `superpowers:executing-plans` for the remaining work. Do not dispatch a fresh
> worker/reviewer for every task. An optional independent review may use GPT-5.6
> Luna MAX at standard speed, but agent availability is not a live-run gate.

**Goal:** Run a scientifically defensible OpenCode Go DeepSeek V4 Flash arm on
the exact matched 322-capsule schedule, validate its frozen outputs, and compare
it with Claude and the completed OpenCode 30-capsule pilot.

**Architecture:** Reuse the already proven OpenCode container, guard, runner,
and jobs=4 treatment. Keep the completed identity schedule, census planner, and
quota-safe controller. Replace repeated production-style review waves with one
pre-live verification, one compact live smoke, automatic guarded execution,
and one deterministic final reconciliation.

**Tech Stack:** Python 3, pytest, Node 22, OpenCode CLI 1.18.15, OpenCode Go
`deepseek-v4-flash`, Docker Desktop, and the existing `miner/patchrun.py`.

## Global Constraints

- Exact workload: 322 specification + 264 alternate + 1,266 semantic = 1,852
  terminal logical rows.
- Frozen treatment: `opencode-go/deepseek-v4-flash`, steps=32, output
  cap=16,384, wall deadline=1,800 seconds, jobs=4, zero repair turns.
- One accepted provider outcome per logical key. Preserve physical quota
  denials separately; never overwrite or selectively retry a consumed key.
- Do not change prompts, tools, context, model, or limits after the first live
  census outcome.
- Continue through wrong patches, no-change, unusable specifications, and other
  model-quality failures. Stop only for unsafe access/write, credentials,
  corrupt/missing evidence, unknown treatment identity, or quota pause.
- Specifications are tool-free. Alternates are fix-blind/test-blind on the
  buggy parent. Semantics are test-blind on the gold-applied source.
- Do not adjudicate survivors in this run. After external validation, freeze
  the survivor population, deliver the complete generation/validation report,
  and wait for explicit founder review and approval. Any later adjudication is
  a separate guarded OpenCode DeepSeek run with its own frozen packet.
- Do not modify the Claude/main worktree or merge this branch into it.
- No broad repository suite, repeated independent reviews, per-batch manual
  approval, second archive-copy gate, or production-release hardening.

## Completed Foundation — Do Not Repeat

- Frozen matched identity schedule: complete and committed.
- Plan-size-agnostic controller: complete and committed.
- Exact 1,852-row planner/CLI: complete at `7184443`.
- Quota-safe rolling dispatch and append-only launch evidence: complete at
  `1defeb5`; final focused gate was 177 passed/1 skipped.
- Census preflight/report implementation: written; current combined focused
  gate is 96 passed with py_compile and whitespace checks clean.
- The completed 30-capsule pilot already demonstrated the unchanged guard,
  exact-edit boundary, jobs=4 safety, external validation, and trace capture.

---

### Task 5: Close Existing Preflight and Reporting Work

**Files:**

- `miner/opencode_census_preflight.py`
- `miner/tests/test_opencode_census_preflight.py`
- `miner/opencode_census_report.py`
- `miner/tests/test_opencode_census_report.py`
- `ops/opencode/run_census_preflight.py`

- [x] **Step 1: Accept the recorded verification and inspect changed paths**

The current tree already produced 96 passing focused tests with py_compile and
whitespace checks clean after the last fix. Do not rerun that same gate here;
Task 6 performs the one combined pre-live verification. Confirm the five listed
paths are the complete Task 5 change set.

- [x] **Step 2: Commit without another review wave**

Do not add more reporter features or schema hardening. A deterministic test
failure may be fixed narrowly; reviewer preferences are not a gate.

Commit: `feat: add OpenCode census preflight and reporting`

### Task 6: Single Pre-Live Treatment Freeze

- [x] **Step 1: Run one combined safety/identity verification**

```powershell
python -m pytest `
  miner/tests/test_opencode_census_schedule.py `
  miner/tests/test_opencode_census.py `
  miner/tests/test_opencode_runner.py `
  miner/tests/test_opencode_full_pilot.py `
  miner/tests/test_opencode_census_preflight.py `
  miner/tests/test_opencode_census_report.py -q
node --test ops/opencode/tests/benchme-guard.test.mjs
python -m py_compile `
  miner/opencode_census_schedule.py `
  miner/opencode_census.py `
  miner/opencode_runner.py `
  miner/opencode_full_pilot.py `
  miner/opencode_census_preflight.py `
  miner/opencode_census_report.py
git diff --check
```

- [x] **Step 2: Build the redacted freeze packet once**

Use the frozen plan, schedule, census, current image, and the existing external
OpenCode auth file. The packet must contain hashes and auth mechanism metadata,
never credential values.

```powershell
$repoRoot = (Resolve-Path '.').Path
$packet = Join-Path $repoRoot 'miner/out/opencode-go/opencode-go-census-v1/treatment-freeze.json'
python ops/opencode/run_census_preflight.py `
  --repo $repoRoot `
  --output $packet `
  --auth-file $env:BENCHME_OPENCODE_AUTH_FILE `
  --auth-mechanism external_file
```

- [x] **Step 3: Perform one bounded pre-live audit**

Review only: exact 1,852 identities, frozen settings/hashes, information
boundaries, credential exclusion, target-only writes, one-outcome semantics,
and quota-safe continuation. Ignore code style, generalized robustness, report
convenience, and production concerns. The parent controller can perform this
audit; a separate Luna reviewer is optional when usage is available and cannot
block the run. At most one tests-first fix wave is allowed before any live
census row. No re-review loop.

### Task 7: Minimal Current-Branch Live Smoke

- [x] **Step 1: Run one fresh synthetic exact-edit case**

Use the existing `run-edit` operator under a fresh physical root. Require one
exact existing-file edit, complete raw/session/guard/tree evidence, no other
source change, no credential match, and stopped children. Do not repeat the
historical boundary or jobs=1/jobs=4 comparison: the guard and concurrency
envelope were already established by the 30-capsule pilot.

- [x] **Step 2: Run four final specification rows at jobs=4**

Run the three frozen `spec_tripwire` rows, then one `spec_remaining` row with
`--max-new 1`, without a review between the two commands. These are final census
outcomes. Check only unique identities, raw plus terminal persistence, no model
tools, no credential match, and clean child shutdown.

- [x] **Step 3: Continue automatically after a clean mechanical checkpoint**

Do not request a reviewer, judge specification quality, or stop for usage
telemetry variance. Pause only for the Global Constraints above.

### Task 8: Complete Specifications and Freeze the Handoff

- [ ] Run all untouched specification keys at jobs=4 until 322 terminal rows or
  quota pause. Internal chunks may bound dispatch, but they do not create manual
  review gates.
- [ ] On quota pause, preserve redacted launch evidence and resume only untouched
  keys under fresh physical identities after usage returns.
- [ ] Reconcile exactly 322 unique specification rows and freeze one hash-bound
  handoff. Materialize every scheduled `spec_unusable` alternate row without a
  replacement model call.

### Task 9: Complete Alternates and Semantics

- [ ] Run the frozen 6-alternate/12-semantic scheduled checkpoint once at
  jobs=4. Audit only source base, target-only writes, complete traces, unique
  terminal identities, credentials, and stopped children.
- [ ] If mechanically clean, continue all untouched downstream keys
  automatically at jobs=4. Do not stop for model quality and do not manually
  review each internal chunk.
- [ ] Stop at exactly 1,852 unique terminal rows: 322 spec, 264 alternate, and
  1,266 semantic. Stop all OpenCode/Docker children.

### Task 10: External Validation and Scientific Report

- [ ] Freeze candidate manifests. Alternates use parent bases; semantics use
  gold-applied bases.
- [ ] Run the unchanged external validator and its existing NULL/GOLD controls
  at jobs=4. Never restart OpenCode or regenerate a patch.
- [ ] Report exact ITT and applicable-patch denominators separately for patch
  yield, hidden kills, regression kills, survivors, apparatus, and invalid or
  unstable outcomes.
- [ ] Compare exact matched identities with Claude and the OpenCode 30 pilot;
  state harness and denominator differences explicitly.
- [ ] Report tool attempts, denied operations, target-only writes, credential
  scan, steps, tokens, latency, throughput, quota pauses, and provider-exported
  cost. Freeze the survivor population before applying adjudication labels.
- [ ] Create one verified local evidence archive and one SHA-256 inventory. A
  second copy is optional housekeeping, not a completion gate.

### Task 11: Final Reconciliation, GitHub Handoff, and Founder Review

- [ ] Run one deterministic audit of exact counts, duplicate/missing keys,
  candidate hashes, validation joins, safety stops, credentials, and report
  denominators. Correct report/apparatus defects against frozen artifacts only;
  never rerun a model outcome.
- [ ] Freeze the exact survivor inventory without correctness or meaningfulness
  labels. Document the later adjudication adaptation, but do not build an
  adjudication packet or invoke an adjudicator in this run.
- [ ] Commit the report and inventory, secret-scan the branch, and push
  `codex/opencode-go-census-v1` as a provenance branch. Do not merge it into
  `main` and do not require another model-review gate.
- [ ] Document two later small main-based extraction PRs: provider-neutral
  evidence/schedule contracts, then guarded OpenCode runner/coordinator.
- [ ] Delete the supervisor automation and deliver the generation, validation,
  comparison, safety, usage, and frozen-survivor report for founder review.

### Task 12: Deferred Guarded OpenCode DeepSeek Survivor Adjudication

This task is outside the current run and requires fresh explicit founder
approval after reviewing Task 11's report.

- [ ] After external validation fixes the exact survivor population, build a
  separate hash-bound adjudication packet. Reuse the `stage5-v1` package,
  schema, rubric, source-only context, and information boundaries from
  `BenchMe-main` at `d673e85397e0b7a0fa0c40fe7890c7c3b90bafef` without
  modifying that worktree.
- [ ] Run stateless, blinded primary and reviewer assignments through
  `opencode-go/deepseek-v4-flash` in the guarded OpenCode harness. Use fresh
  sessions, no network, no task tests or hidden execution logs, no generator
  identity, zero outcome-conditioned retries, and a maximum of three touches
  per survivor. Use the third touch only for frozen audit samples or a
  primary/reviewer disagreement.
- [ ] Treat model probes as proposals only. Execute qualifying probes
  mechanically against the reference and candidate before licensing a label;
  malformed, quota-consumed, timeout, or leakage records fail closed under the
  frozen schema.
- [ ] Report this honestly as a same-model/same-provider adjudication arm. It
  reuses the Claude/Codex methodology but is not statistically identical to
  their Luna-plus-DeepSeek two-model panel; compare agreement and label rates
  separately and preserve all raw role records append-only.

## Revised Effort Estimate

- Remaining development/freeze work: 2–4 hours after agent usage returns.
- Minimal live smoke plus specification checkpoint: 1–2 hours.
- Full generation at jobs=4: approximately 18–36 hours of provider runtime,
  excluding quota-reset waits.
- Validation, comparison, reconciliation, and report: 6–10 hours.
- Uninterrupted calendar estimate to the founder review gate: about 1.5–3
  days; quota pauses add the reset
  delay but no repeated engineering/review cycle.
