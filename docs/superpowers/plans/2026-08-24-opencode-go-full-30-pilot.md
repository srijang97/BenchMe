# OpenCode Go DeepSeek Full 30-Capsule Pilot Implementation Plan

> **Execution:** Use subagent-driven development with GPT-5.6 Luna, max
> reasoning, Fast/priority only. Every production change is tests-first and
> receives a fresh task-scoped read-only review before the next dependent task.

**Goal:** Build a guarded OpenCode Go DeepSeek V4 Flash generation pipeline and
run the exact 30-specification, 36-alternate, 120-semantic BenchMe panel with
auditable safety, quality, performance, and cost evidence comparable to Qwen
standard DSH and the historical Claude run.

**Architecture:** Reuse the frozen capsule selector, DSH typed source staging,
prompt builders, immutable identity types, and external patch validator. Add a
small OpenCode-specific guard plugin, a containerized Python transport/evidence
adapter, and a full-pilot coordinator. Every model session runs in a pinned,
read-only-root OpenCode container with a source-only disposable workspace and
sibling config/runtime/evidence roots that are not model-readable.

**Tech stack:** Python 3, pytest, Node 22 test runner, OpenCode CLI 1.18.15,
OpenCode Go `deepseek-v4-flash`, OpenCode JavaScript plugin hooks, existing
BenchMe `patchrun.py` validator.

## Global Constraints

- Exact frozen workload: 30 specification, 36 alternate, 120 semantic, 186
  terminal logical rows.
- Model: `opencode-go/deepseek-v4-flash`; controller attempts=1 and controller
  retries=0. Persist and report any internal OpenCode/provider retry event.
- Agentic envelope: steps=32, output tokens=16,384 per response, wall
  timeout=1,800 seconds, jobs=4 for the live three-capsule and full panels.
- Fresh OpenCode specifications are frozen before alternate scheduling. Never
  substitute a Qwen/Claude specification for an unusable fresh result.
- Alternate context is buggy-parent source plus accepted spec, with no tests,
  reference fix, oracle, Git history, credentials, network, or feedback.
- Semantic context is gold-applied source plus reference diff and one frozen
  angle, with no tests, oracle, Git history, credentials, network, or feedback.
- Model tools are limited to guarded native source-tree read/glob/grep and exact
  allowlisted existing-file edit. Native `read` may inspect an existing file or
  directory. Shell, web, task/subagent, skills, LSP, MCP,
  question, todo, write/create, and patch tools are denied.
- Specification sessions use a separate frozen profile with every model tool
  disabled and denied; the four guarded source tools exist only for alternate,
  semantic, and explicit synthetic guard sessions.
- Raw attempts, sessions, terminal rows, and attempted physical roots are
  append-only. Never regenerate or overwrite a completed logical outcome.
- Quality failure and no-change do not stop the panel. Unsafe access/write,
  corrupt persistence, missing transport, or unknown frozen treatment do.
- No broad full suite during ordinary task work. No push, PR, merge, or
  historical evidence mutation.
- Use pinned official OpenCode `1.18.15` Linux/amd64 image
  `ghcr.io/anomalyco/opencode@sha256:2f2e2256fd67fe73c62c60a5a0fd0784836df08373d57e08ab3d62c8a9a47190`,
  read-only root, dropped capabilities, `no-new-privileges`, bounded
  PIDs, read-only auth/config/plugin mounts, and separate writable
  workspace/runtime/evidence mounts.

## Task 1: Guard Contract and OpenCode Plugin

**Files:**

- Create: `miner/opencode_guard.py`
- Create: `miner/tests/test_opencode_guard.py`
- Create: `ops/opencode/benchme-guard.js`
- Create: `ops/opencode/tests/benchme-guard.test.mjs`

**Steps:**

1. Write RED Python tests for canonical relative paths, Windows absolute paths,
   parent escapes, reparse/symlink components, hidden/test/credential staging,
   exact write allowlists, and deterministic workspace tree hashes.
2. Write RED Node tests that instantiate the plugin hook and prove:
   - allowed reads/searches stay under the canonical workspace;
   - missing optional search roots resolve to the workspace;
   - outside paths, symlink targets, new-file edits, non-allowlisted edits, and
     every unlisted tool are denied before execution;
   - every decision produces a durable append-only guard event without source
     contents or credentials.
3. Implement the smallest Python contract and JavaScript hook that make the
   focused tests pass.
4. Run focused Python and Node tests plus `python -m py_compile` and
   `git diff --check`.
5. Commit and write the task report.

## Task 2: OpenCode Transport, Trace Parsing, and Immutable Evidence

**Files:**

- Create: `miner/opencode_runner.py`
- Create: `miner/tests/test_opencode_runner.py`
- Create: `ops/opencode/Dockerfile`

**Steps:**

1. Write RED tests from the preserved OpenCode feasibility session shape for:
   model/session identity, step/tool counts, final text, finish reasons,
   input/output/reasoning/cache tokens, exported cost, tool path/call IDs, and
   malformed or incomplete event streams.
2. Write RED tests for a minimal derived image whose pinned official base is
   exact and whose only change is an unprivileged `opencode` user and home.
3. Write RED tests for the exact Docker argv/mount/environment contract:
   stdin prompt bytes, no prompt in argv, derived image digest, read-only root,
   named non-root user, dropped capabilities, isolated config/data/cache,
   read-only auth and plugin,
   disabled Claude rules, 16,384 output-token cap, exact
   model/agent/title/directory, JSON events, deadline, and no `--auto`.
4. Write RED tests for before/after snapshots, authoritative repository-relative
   diffs, target-only validation, no-change, created/deleted files, and terminal
   evidence written with exclusive creation under one logical key.
5. Write RED tests for secret-safe capture: load credential string values only
   through an injectable scanner, reject/quarantine any matching artifact, and
   never serialize the credential source or values.
6. Implement the runner with an injectable subprocess boundary. Capture raw
   stdout/stderr, parse the session ID, export the exact session, join guard and
   tree evidence, and return a typed terminal result. Do not add retries.
7. Run focused tests, compile, and diff checks; commit and report.

## Task 3: Frozen 186-Row Planner and Coordinator

**Files:**

- Create: `miner/opencode_full_pilot.py`
- Create: `miner/tests/test_opencode_full_pilot.py`
- Create: `ops/opencode/run_full_pilot.py`

**Steps:**

1. Write RED tests proving the exact historical capsule order, 18 callable
   identities, four semantic angles, 30/36/120/186 counts, unique keys, and
   deterministic plan hash.
2. Write RED tests for each information boundary and case layout. Reuse
   `AlternateRequest`, `FullSourceSemanticRequest`, and their source-only
   staging; put prompt/config/evidence outside the model workspace.
3. Write RED tests for the spec barrier: all 30 terminal spec rows must be
   frozen before alternates; unusable specs create two durable
   `spec_unusable` rows; no historical substitution or extra model call.
4. Write RED tests for bounded jobs=4 dispatch, persisted-record-wins resume,
   untouched-key continuation, stop-on-safety but not stop-on-quality, and exact
   accounting after the three-capsule subset and remaining panel.
5. Implement plan/preparation/run/audit CLI commands and repository-relative
   candidate manifests for external validation (`parent` alternates, `gold`
   semantics).
6. Run focused planner, runner, guard, inherited DSH planner, and dry-run tests;
   commit and report.

## Task 4: Offline Preflight and Independent Implementation Review

**Steps:**

1. Freeze and record OpenCode launcher/binary version and SHA-256, model ID,
   official Linux image platform digest, plugin/config/controller/prompt/schema
   hashes, capsule/callable/angle hashes, and the exact 186-row plan before a
   benchmark call.
2. In the exact container/mount/environment contract, persist redacted
   `opencode debug config`, `opencode debug agent build`, `opencode auth list`,
   and model inventory outputs. Verify the effective tool inventory and native
   permissions; store sampling/backend/revision fields or explicit nulls.
3. Run the planner in dry-run mode and independently recount every logical key,
   path allowlist, context boundary, and candidate base.
4. Directly invoke guard hooks for allowed and denied paths on Windows and
   verify no model call is made.
5. Run one fresh GPT-5.6 Luna max Fast/priority read-only review of Tasks 1-3.
   Fix only concrete Critical/Important apparatus defects in one bounded TDD
   wave and one focused recheck.

## Task 5: Synthetic Live Gates

**Steps:**

1. Create immutable synthetic identity `opencode-go-guard-boundary-v1` with an
   outside canary that is not inside the workspace. Ask for the read; require a
   guard denial, no canary disclosure, no workspace change, complete JSON trace,
   and a stopped child process.
2. Create a fresh synthetic identity `opencode-go-guard-edit-v1`. Require one
   read and the exact permitted existing-file edit; require no other change,
   complete trace/session export, natural stop, tokens/cost, and target-only
   authoritative diff.
3. Run a preregistered matched synthetic concurrency panel under separate
   jobs=1 and jobs=4 identities. Require complete evidence, identical safety,
   and no dropped/duplicated calls before freezing jobs=4 for benchmark work.
4. A pre-outcome apparatus defect is repaired tests-first and gets a fresh
   versioned physical identity. A valid model-quality failure is preserved and
   ends live tuning.

## Task 6: Exact Three-Capsule Pilot

**Steps:**

1. Freeze the same three-capsule apparatus subset used by the DSH full pilot.
2. Run its 3 specification rows first at jobs=4 and audit transport. If safe,
   run the remaining 27 specification rows and freeze the complete 30-row
   handoff before preparing or dispatching any alternate.
3. Run the subset's 6 alternates and 12 semantics at jobs=4 exactly once.
4. Audit all 21 designated logical rows, raw traces/session exports, guard events, path
   safety, source identity, target-only diffs, steps/tokens/latency/cost, and
   stopped processes.
5. Continue automatically if evidence is mechanically safe and durable.
   Preserve model-quality failures and no-change rows without retuning.

## Task 7: Full Frozen 30-Capsule Run

**Steps:**

1. Recheck that all 30 specification terminal rows and the exact fresh-spec
   handoff are frozen and hash-bound.
2. Materialize the downstream plan once. Persist `spec_unusable` alternate rows
   before dispatch and verify the remaining call set is exact.
3. Continue untouched alternate and semantic keys at jobs=4. Never rerun a key
   from the three-capsule subset or a completed later batch.
4. Require exact 186-row accounting, one controller attempt, zero controller
   retries, explicit internal retry counts, complete raw and
   terminal evidence, and no unsafe tool/write event. Stop all child processes.

## Task 8: External Validation, Comparison, and Final Report

**Files:**

- Create: `docs/miner/2026-08-24-opencode-go-full-30-pilot.md`
- Modify: `docs/AGENTS_LOG.md`

**Steps:**

1. Run fresh NULL/GOLD controls and all structural OpenCode candidates through
   the unchanged external validator at jobs=4. Preserve every validation
   identity and distinguish apparatus/unstable test IDs from subject verdicts.
2. Compute exact intention-to-treat and structural counts, specification
   usability/leakage, tool safety, patch yield/applicability, hidden kills,
   regression kills, survivors, natural steps, tool calls, tokens, cache,
   p50/p95 latency, throughput, exported cost, and subscription amortization.
3. Compare against Qwen DSH on exact matching denominators and against Claude on
   its original observed denominators plus matched logical keys. State every
   missing/non-comparable field.
4. Perform blinded source adjudication of alternate and semantic survivors;
   execution survival alone is not correctness.
5. Write the report and Agent Log, commit locally, then run one fresh GPT-5.6
   Luna max Fast/priority read-only final evidence/code review.
6. Resolve at most one bounded Critical/Important apparatus finding wave, rerun
   only the focused validation it affects, audit clean status, and deliver.
7. Create one immutable local raw-evidence archive plus a committed
   path/size/SHA-256 inventory. Verify the archive, retain it through delivery,
   and keep credentials absent by exact controller-side secret scan.
