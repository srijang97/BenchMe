# OpenCode Census Reconciliation Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (\`- [ ]\`) syntax for tracking.

**Goal:** Make census restart preparation bounded instead of quadratic while preserving every existing integrity check and truthfully transitioning frozen evidence.

**Architecture:** Memoize the fully validated terminal record map only during one \`prepare_stage()\` call. Key the memoization by ledger size and nanosecond modification time, and restore the original method before execution. Because controller bytes change, import r8 into a fresh actual-byte-bound root without model calls before resuming untouched keys.

**Tech Stack:** Python 3.14, pytest, JSONL append-only ledgers, SHA-256 provenance, Docker/OpenCode guarded runner.

## Global Constraints

- Preserve \`C:\Users\Srijan\bm-runs\ocv1r3\` through \`ocv1r8\` unchanged.
- Never run \`ops/opencode/run_census_frozen_recovery.py\` again.
- Do not call OpenCode until the fresh-root parity gate passes.
- Keep prompts, model, tools, caps, jobs=4, schedule, source inputs, one attempt, and zero retries unchanged.
- Never regenerate or overwrite a consumed logical key.
- Preserve the audited timeout as terminal apparatus and never turn it into a candidate.
- Do not adjudicate or add correctness or meaningfulness labels.

---

### Task 1: Bound terminal-ledger reads during stage preparation

**Files:**
- Modify: \`miner/opencode_full_pilot.py:2352\`
- Test: \`miner/tests/test_opencode_full_pilot.py:330\`

**Interfaces:**
- Consumes: \`PilotController._record_map() -> dict[LogicalOutcomeKey, dict[str, Any]]\` and \`PilotController.ledger_path\`.
- Produces: unchanged \`PilotController.prepare_stage(stage: str, *, max_new: int | None = None) -> tuple[PreparedCase, ...]\` behavior with signature-invalidated, call-scoped memoization.

- [ ] **Step 1: Add the bounded-read regression**

Add a test that completes specifications, wraps \`_record_map\` with a counter,
prepares two downstream cases, and requires no more than three real ledger
reads:

\`\`\`python
def test_downstream_preparation_reads_terminal_ledger_a_bounded_number_of_times(
    tmp_path: Path,
    monkeypatch,
):
    controller = _controller(tmp_path)
    _complete_specs(controller)
    original_record_map = controller._record_map
    record_map_calls = 0

    def counted_record_map():
        nonlocal record_map_calls
        record_map_calls += 1
        return original_record_map()

    monkeypatch.setattr(controller, "_record_map", counted_record_map)
    prepared = controller.prepare_stage("downstream_remaining", max_new=2)

    assert len(prepared) == 2
    assert record_map_calls <= 3
\`\`\`

- [ ] **Step 2: Run the regression and verify RED**

Run:

\`\`\`powershell
python -m pytest miner/tests/test_opencode_full_pilot.py::test_downstream_preparation_reads_terminal_ledger_a_bounded_number_of_times -q
\`\`\`

Expected: FAIL because the current loop calls \`_record_map()\` repeatedly.

- [ ] **Step 3: Add cache invalidation coverage**

Add a focused test that monkeypatches \`_record_map\`, performs one lookup,
appends a valid terminal row through the existing materialization path, and
asserts the next lookup observes the new row rather than a stale mapping. Use
the existing unusable-spec fixture so no model runner is called.

- [ ] **Step 4: Verify the invalidation test fails for a deliberately stale cache**

Run both focused tests and require the invalidation test to reject a cache that
does not compare \`(st_size, st_mtime_ns)\`.

- [ ] **Step 5: Implement scoped signature-invalidated memoization**

At the start of \`prepare_stage\`, retain \`original_record_map\`, then install a
local wrapper with this behavior:

\`\`\`python
original_record_map = self._record_map
cached_signature: tuple[int, int] | None = None
cached_records: dict[LogicalOutcomeKey, dict[str, Any]] | None = None

def ledger_signature() -> tuple[int, int]:
    if not self.ledger_path.exists():
        return (0, 0)
    stat = self.ledger_path.stat()
    return (stat.st_size, stat.st_mtime_ns)

def cached_record_map() -> dict[LogicalOutcomeKey, dict[str, Any]]:
    nonlocal cached_signature, cached_records
    signature = ledger_signature()
    if cached_records is None or signature != cached_signature:
        cached_records = original_record_map()
        cached_signature = ledger_signature()
    return cached_records
\`\`\`

Assign \`self._record_map = cached_record_map\` only around the existing
preparation body and restore \`original_record_map\` in \`finally\`. Do not alter
\`prepare_case\`, append methods, runtime execution, or validators.

- [ ] **Step 6: Run RED tests and focused preparation tests GREEN**

Run:

\`\`\`powershell
python -m pytest miner/tests/test_opencode_full_pilot.py::test_downstream_preparation_reads_terminal_ledger_a_bounded_number_of_times miner/tests/test_opencode_full_pilot.py::test_downstream_preparation_is_barred_until_all_specs_and_fresh_handoff miner/tests/test_opencode_full_pilot.py::test_unusable_fresh_spec_creates_two_terminal_alternates_without_model_calls_or_historical_text -q
\`\`\`

Expected: all selected tests PASS.

- [ ] **Step 7: Commit the controller fix**

\`\`\`powershell
git add miner/opencode_full_pilot.py miner/tests/test_opencode_full_pilot.py
git commit -m "perf: bound census restart reconciliation"
\`\`\`

---

### Task 2: Verify integrity and measure preparation

**Files:**
- Verify: \`miner/opencode_full_pilot.py\`
- Verify: \`miner/tests/test_opencode_full_pilot.py\`

**Interfaces:**
- Consumes: the unchanged controller/import/public CLI contracts.
- Produces: fresh focused test and timing evidence proving the optimization without provider calls.

- [ ] **Step 1: Run focused controller and import regressions**

Run:

\`\`\`powershell
python -m pytest miner/tests/test_opencode_full_pilot.py -k "preparation or candidate_manifest or apparatus_amendment or timeout_outcome_import" -q
\`\`\`

Require zero failures. Do not run the broad suite.

- [ ] **Step 2: Run static checks**

\`\`\`powershell
python -m py_compile miner/opencode_full_pilot.py miner/opencode_census.py ops/opencode/run_census.py
git diff --check
\`\`\`

Require both commands to exit zero.

- [ ] **Step 3: Record focused verification and commit evidence notes**

Append the bounded read count, exact commands, and controller commit hash to
\`.superpowers/sdd/2026-08-26-opencode-go-census/progress.md\`, then commit that
ledger update separately. Record the actual-scale timing after the fresh root is
ready in Task 3.

---

### Task 3: Truthfully transition evidence and resume

**Files:**
- Use: \`ops/opencode/run_census.py\`
- Use: \`miner/opencode_full_pilot.py\` import contracts
- Update: \`.superpowers/sdd/2026-08-26-opencode-go-census/progress.md\`
- Update: automation \`benchme-opencode-census-supervisor\`

**Interfaces:**
- Consumes: r8's 1,116 immutable terminal rows and the new current-byte plan.
- Produces: \`C:\Users\Srijan\bm-runs\ocv1r9\` with exact imported parity and an ordinary resumed controller process.

- [ ] **Step 1: Build and compare the truthful plan**

Generate the current plan without a provider call. Require only the controller
input hash and derived complete plan hash to differ from r8; treatment, prompts,
model, tools, caps, jobs, schedule, sources, plugin, schema, and config hashes
must remain equal.

- [ ] **Step 2: Import r8 into a fresh root without model calls**

Create \`C:\Users\Srijan\bm-runs\ocv1r9\`. Use
\`import_clean_spec_outcomes\` for all 322 specifications, freeze a fresh
handoff, mechanically rematerialize eight unusable alternates, and use
\`import_downstream_outcomes\` for every attempted downstream key in canonical
order, including the one audited timeout. Every imported model row must set
\`model_run_repeated=false\`.

- [ ] **Step 3: Run exact parity and safety reconciliation**

Require the fresh root to contain exactly 1,116 terminal rows with family counts
322 spec, 264 alternate, and 530 semantic; 1,108 attempts; eight mechanical
rows; 757 candidates; exactly one preserved timeout apparatus; no duplicate or
missing imported key; exact candidate hashes; complete raw, guard, session,
workspace, patch, terminal, and provenance evidence; zero repeated model runs;
zero credential-value matches; and no BenchMe/OpenCode child container.

- [ ] **Step 4: Benchmark one actual-scale no-model preparation**

Instantiate the ordinary \`PilotController\` against r9 and call
\`prepare_stage("downstream_remaining", max_new=1)\` directly from a bounded
parent-controller probe. The public \`prepare\` CLI does not expose \`max_new\`, so
using it here would materialize every remaining case root and distort the
benchmark. Measure wall time, require exactly the first untouched logical key
to be prepared, and confirm that records, attempts, launches, and candidates
remain unchanged. This probe must not construct or invoke the provider runner.

- [ ] **Step 5: Resume one ordinary untouched chunk**

Run:

\`\`\`powershell
python ops/opencode/run_census.py run-stage --root "C:\Users\Srijan\bm-runs\ocv1r9" --repo "C:\Users\Srijan\Documents\BenchMe\screener\work\pydantic" --auth-file "C:\Users\Srijan\.local\share\opencode\auth.json" --stage downstream_remaining --max-new 64
\`\`\`

Record the real PID and terminal session. Reactivate the 15-minute supervisor
with the fresh plan hash, root, exact imported counts, optimization commit,
benchmark, and operator identity. Preserve all older roots and never merge or
adjudicate.

---

### Task 4: Preserve one audited parse failure and continue untouched keys

**Files:**
- Modify: `miner/opencode_full_pilot.py`
- Test: `miner/tests/test_opencode_full_pilot.py`
- Update: this plan, its design, and both progress ledgers

**Interfaces:**
- Consumes: immutable r9 at exactly 1,620 terminal rows, including one newly
  observed `parse_failure` apparatus row.
- Produces: a truthful fresh root with exact r9 parity and no repeated model
  run, followed by ordinary continuation of untouched keys only.

- [x] **Step 1: Freeze and diagnose the failed batch**

Require one attempt, zero retries, successful run return, absent export,
target-only workspace change, complete raw/guard/audit/patch/terminal evidence,
zero credential hits, no missing terminal row, and no child container.

- [x] **Step 2: Add RED continuation and import regressions**

Prove that the narrowly safe persisted parse failure currently blocks restart
and zero-model import while an unsafe process-return shape remains blocking.

- [x] **Step 3: Implement the smallest fail-closed amendment**

Keep the observing batch stopped. Permit later skip/import only after exact
terminal-shape checks plus offline run-event, guard-session, completed-tool,
write-allowlist, workspace, patch, credential, and provenance validation. Never
create a candidate for the apparatus row.

- [ ] **Step 4: Verify and commit**

Run the parse-failure regressions, neighboring timeout/import/restart tests,
`py_compile`, and `git diff --check`. Obtain one fresh read-only review, resolve
all Critical/Important findings, record exact evidence, and commit the bounded
amendment.

- [ ] **Step 5: Truthfully transition r9 into a fresh root**

Generate the actual-byte plan and require only controller and derived plan
hashes to differ. Import all 1,620 r9 terminal keys in canonical order without
a provider call, preserving the historical timeout and new parse failure as
apparatus with `model_run_repeated=false`. Require exact keys, attempts,
candidates, hashes, evidence, credentials, and child-container reconciliation.

- [ ] **Step 6: Resume and supervise untouched keys**

Launch ordinary `downstream_remaining --max-new 64` at frozen jobs=4 only after
fresh-root parity and freeze-packet gates pass. Restore the 15-minute heartbeat
and continue the original sequence to 1,852 rows and founder review. No
adjudication occurs before explicit founder approval.
