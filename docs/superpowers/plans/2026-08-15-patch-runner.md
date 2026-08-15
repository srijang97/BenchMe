# The patch runner and strength pilot - implementation plan

**Spec**: `docs/superpowers/specs/2026-08-15-patch-runner-design.md`
**Date**: 2026-08-15 - **Orchestrator**: codex agent 1 (reviews, does not write code)
**Workers**: Codex tasks on DeepSeek V4 Flash, Muse Spark 1.2, Gemini 3.6 Flash

Five tasks. Tasks 1 and 2 have disjoint write sets and run in parallel. Task 3 depends on
both. Tasks 4 and 5 are sequential gates.

---

## Task 1 - the pure verdict function

**Owns**: `miner/patchrun.py` (the `decide` function, the NamedTuples, the module docstring)
**Owns**: `miner/tests/test_patchrun.py` (new file)
**Model**: DeepSeek V4 Flash - **Parallel with**: Task 2

No Docker, no I/O, no subprocess. Implements spec section 4's verdict table as a pure
function so every arm is unit-testable with plain dicts.

`PatchMeasurements` carries: `applied` (bool), `apply_error`, `phase1_oracle` (nodeid ->
status), `phase2_oracle` (None when phase 2 was skipped), `phase2_before` and `phase2_after`
(full-suite status maps, GOLD baseline versus candidate), `oracle_ids` (the capsule's f2p node
ids), and `infra_error` (None when fine).

`PatchVerdict` carries: `verdict`, `reason`, `fields`.

**Arm order is the contract** (spec section 4). First match wins:

1. `infra_error` set -> `apparatus`
2. `applied` false -> `invalid` (the GENERATOR's failure, never the oracle's)
3. `oracle_ids` empty, or an oracle id absent from `phase1_oracle` -> `error` (miner bug)
4. any oracle node in phase 1 not PASSED -> `killed`
5. phase 2 not run while phase 1 passed -> `error`
6. any oracle node in `phase2_oracle` not PASSED -> `unstable`
7. tests PASSED in `phase2_before` and failed in `phase2_after` -> `killed:regression`
8. otherwise -> `survived`

**Tests**: one per arm; ordering tests proving `invalid` beats `killed`, phase-1 `killed` beats
every phase-2 arm, and `unstable` beats `survived`. A guard test asserting the module imports
none of `subprocess`, `quarters`, `record`, `docker` - mirror the existing guard in
`miner/tests/test_adjudicate.py`.

---

## Task 2 - pilot selection

**Owns**: `miner/pilot_select.py` (new), `miner/tests/test_pilot_select.py` (new)
**Model**: Muse Spark 1.2 - **Parallel with**: Task 1

Reads `miner/out/validated.jsonl` (append-only, last record per sha wins), selects exactly 30
capsules whose last status is `validated`, writes `miner/out/pilot_capsules.json`.

Strata by oracle size, proportional to the corpus: **1 test -> 19, 2-5 -> 8, 6+ -> 3**.
Within each bucket, spread across quarter and dominant failure label, then take in sorted-sha
order. **Fully deterministic**: same corpus in, same 30 out, no RNG, no timestamp dependence.

Output carries, per capsule: sha, parent, quarter, oracle node ids, oracle size bucket,
dominant failure label, source_files, plus a header with the selection rule and the corpus
counts it was computed from.

**Tests**: bucket counts are exactly 19/8/3; the function is idempotent across repeated calls;
only `validated` capsules are eligible; the output round-trips as JSON.

---

## Task 3 - the container driver

**Owns**: `miner/patchrun.py` (everything except `decide`, which Task 1 owns)
**Model**: Gemini 3.6 Flash - **Depends on**: Tasks 1 and 2

The I/O half. Reuses, never reimplements:
`quarters.build_quarter_image / start_container / install_reporter / stop_container / exec_in`,
`runner._checkout / _align_core_pin / _apply / _pytest / ContainerLost`, `outcomes.parse_report`.

CLI: `python patchrun.py --pilot [--limit N] [--dry-run]`

Per quarter: build or reuse the image, start ONE container, install the reporter, run every
patch for that quarter's capsules inside it, tear down in a `finally`.

Per patch: fresh workdir -> `_checkout` parent -> `_align_core_pin` -> `_apply` the capsule's
TEST patch -> `_apply` the CANDIDATE patch -> phase 1 (oracle ids only) -> phase 2 only if
phase 1 passed -> `decide(...)` -> append to `miner/out/patchruns.jsonl` -> remove the workdir.

**Phase 2 needs a GOLD baseline** to identify regressions: the full-suite result under the real
fix. Compute it ONCE per capsule and cache it for that capsule's patches. Do not recompute per
patch.

**Timing is a deliverable**: record per patch `apply_ms`, `phase1_ms`, `phase2_ms`, `total_ms`;
per capsule the setup overhead outside pytest; per quarter the image build time.

**Windows/Docker traps** - these cost a full misdiagnosis before: pass BYTES to `docker exec -i`,
never text, or CRLF translation corrupts patches; containers run `--network none` as uid 1000;
`/work` is writable, `/opt` is not.

Never writes `validated.jsonl`. Never writes a capsule `status`.

---

## Task 4 - the control patches

**Owns**: control-patch construction inside `miner/patchrun.py`
**Depends on**: Task 3

Two patches per capsule, both with known answers, neither requiring any mutation decision:

- **NULL**: an empty diff. Required verdict `killed`. Provenance `control:null`.
- **GOLD**: the commit's real code patch, built the way `runner._measure` builds it. Required
  verdict `survived`. Provenance `control:gold`.

GOLD doubles as the phase-2 regression baseline from Task 3 - compute it once, use it twice.

A capsule deviating on either control is a **finding about that capsule**, recorded and
reported, never silently dropped and never auto-corrected.

---

## Task 5 - run the pilot and report

**Orchestrator-run**, staged with checkpoints. Gated on the selection being committed first.

1. Commit `miner/out/pilot_capsules.json` to git BEFORE any execution (spec 6.1 hard gate).
2. Stage A: 5 capsules from one quarter. Verify controls, measure cost, checkpoint.
3. Stage B: the remaining 25 across their quarters.
4. Write `docs/miner/2026-08-15-patch-runner-pilot.md`: control outcomes, measured cost per
   phase, per-capsule overhead, per-quarter build time, projected full-corpus budget, apparatus
   rate against the 10% tripwire, and every prediction P1-P5 scored with divergences diagnosed.
5. Append an `AGENTS_LOG.md` session entry.

---

## Standing constraints for every task

- **Four statuses, never blurred**: `rejected:*` is about the commit, `not_minable:*` is outside
  the method, `apparatus` is our tooling failing, `error` is a bug and is NON-terminal.
  A failure of the apparatus must never be recorded as a verdict about the subject.
- **Never default a missing or unparseable value to a qualifying outcome.** `survived` is the
  qualifying outcome here and must never be reached by fallthrough.
- **Do not generate mutants.** Not in any task. The runner takes patches; it does not invent them.
- **Forbidden files**: `screener/metrics.py`, `screener/tierb.py`, `miner/out/validated.jsonl`.
- **Do not edit another task's files.** Write sets are disjoint by construction.
- All 182 existing tests stay green. No assertion weakened to accommodate a new return shape.
- Name the denominator on every rate.

## Verification gates

| gate | check |
|---|---|
| after Task 1 | every verdict arm unit-tested; purity guard green |
| after Task 2 | selection deterministic, buckets exactly 19/8/3 |
| after Task 3 | dry-run lists the right patches without touching Docker |
| before Task 5 | `pilot_capsules.json` committed to git |
| after Stage A | apparatus below 10%; controls behave; cost measured |
| end | 182+ tests green; predictions scored; no capsule status changed |
