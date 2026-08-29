# The patch runner and the strength pilot - design

**Date**: 2026-08-15 - **Author**: codex agent 1 - **Status**: approved design, not yet implemented
**Corpus repo**: `pydantic` - **Depends on**: `docs/council/ROUND_03B_SYNTHESIS.md`,
`docs/research/2026-08-15-mutation-testing-literature-review.md`

Builds the capability the project does not have: **apply an arbitrary patch to a validated
capsule and find out what its oracle says.** Then runs a 30-capsule pilot to measure what that
costs, using only patches whose correct answer is already known.

This is the blocker for every oracle-strength control. All five council seats named it
deliverable #1 independently.

---

## 1. Scope

**In scope**

1. `miner/patchrun.py` - a batched, container-backed runner: capsule + patch -> verdict.
2. A pure verdict function, unit-testable without Docker.
3. Two **control patches** per capsule (NULL and GOLD) whose answers are known in advance.
4. A committed, stratified 30-capsule pilot selection.
5. Measured cost per capsule and per patch, which the literature could not supply.

**Not in scope, deliberately**

- **Generating mutants of any kind.** Operator and semantic generation are undecided; this
  spec must not pre-empt that decision. The runner takes patches, it does not invent them.
- Any change to a capsule's `status`. This work reads `validated.jsonl` and never writes it.
- Test augmentation, oracle strengthening, or alternate-implementation authoring.
- Any change to `screener/metrics.py` or `screener/tierb.py`.

---

## 2. Why the design looks like this

### 2.1 Measured costs, from our own logs

1,117 pytest runs recorded under `miner/out/logs/` were parsed for wall time:

| run kind | tests | median | p75 | p95 | max |
|---|---|---|---|---|---|
| full suite | ~4,900 | **15.1s** | 21.4s | 27.1s | 34.4s |
| targeted | ~59 | **0.6s** | 1.0s | 2.6s | 11.4s |

A full suite costs about **25x** a targeted run. This single ratio determines the two-phase
design in section 3. These are pytest times only and exclude container start, checkout, patch
application and image build - the pilot exists partly to measure that overhead, which is
currently unknown and was the limiting factor on every council seat's confidence.

### 2.2 What the literature settled, and what it did not

From `docs/research/2026-08-15-mutation-testing-literature-review.md`:

- **Diff-scoped mutation is established practice.** PROBE derives its mutation region from the
  reference patch. Relevant later; it is why the runner records which files a patch touches.
- **No published minimum mutant budget exists.** Any number we choose is an engineering
  choice and must be recorded as ours, not as following practice.
- **Invalid and duplicate variants must be excluded from the denominator.** Encoded in section 4.
- **A survival rate does not license a claim about real wrong patches.** Encoded in section 7.

### 2.3 The determinism check has never fired negatively

`rejected:unstable` is 0 across all 402 capsules. The handoff records this as *unproven, not
proven*. A surviving patch is precisely the shape that would expose a flaky oracle, and it is
also the result we would least like to be a false positive - so survivors are confirmed by a
second run before they are believed (section 3.2).

---

## 3. Architecture

### 3.1 Reuse, do not reimplement

`miner/rederive_sublabels.py` already runs the before-side sequence in a quarter container and
is the working precedent. `patchrun.py` follows it, reusing:

```
quarters.build_quarter_image / start_container / install_reporter / stop_container / exec_in
runner._checkout   _align_core_pin   _apply   _pytest   ContainerLost
outcomes.parse_report / collapse
```

No verdict logic moves into `runner.py`, and `patchrun.py` performs no adjudication that
belongs to `adjudicate.py`. Its verdicts are about a PATCH, not about a commit; the two
vocabularies are separate and must not be merged.

### 3.2 The two-phase run

Per patch, inside a container already holding the quarter's image:

```
checkout parent -> align core pin -> apply the capsule's TEST patch
                -> apply the CANDIDATE patch
                -> PHASE 1: run the capsule's oracle node ids only        (~0.6s)
                     oracle FAILS  -> killed                     (done, one run)
                     oracle PASSES -> PHASE 2
                -> PHASE 2: re-run oracle AND the full suite              (~15s)
                     oracle fails this time -> unstable
                     oracle passes, regressions present -> killed:regression
                     oracle passes, no regressions -> survived
```

**Why two phases.** A survivor must pass *everything*, which is how the literature defines it;
but most patches die at the oracle and should not pay for a full suite. Phase 2 runs on the
minority. At a 20% phase-1 pass rate the blended cost is ~3.6s per patch against 15.7s for
always-both - a 4x saving with no loss of rigour.

**Why phase 2 re-runs the oracle rather than trusting phase 1.** It is the determinism check,
and it is nearly free because phase 2 runs anyway. Every reported survivor has therefore been
observed to pass its oracle twice, in two separate pytest sessions.

### 3.3 Batching

Patches are grouped **by quarter**. One image build and one container per quarter, many patches
inside, container torn down in a `finally`. Image builds dominate wall time: the sublabel
re-derivation spent most of ~20 minutes on nine builds, not on pytest.

### 3.4 Isolation between patches

Each patch gets a **fresh workdir** inside the shared container, removed after use. No patch
may observe another's filesystem state. A stale workdir reused across patches is exactly the
defect class that produced a stale-report bug in `runner._pytest`, which is why that function
unlinks its report before `cd`.

---

## 4. The verdict table

Ordering is the design. First match wins.

| # | condition | verdict | whose failure |
|---|---|---|---|
| 1 | patch does not apply, or the checkout/test-patch step fails | `invalid` | the GENERATOR |
| 2 | container lost, image missing, pytest session unusable | `apparatus` | ours, terminal |
| 3 | a bug in this runner | `error` | ours, NON-terminal |
| 4 | phase 1: any oracle node fails or errors | `killed` | the patch |
| 5 | phase 2: an oracle node no longer passes | `unstable` | the test |
| 6 | phase 2: oracle passes, previously-passing tests now fail | `killed:regression` | the patch |
| 7 | phase 2: oracle passes, no regressions | **`survived`** | **the ORACLE** |

### 4.1 `killed:regression` is killed, and is recorded distinctly

The capsule caught the wrong patch, so it is killed. But it was caught by the regression set
rather than by the oracle, which is a different fact about capsule quality and is reported as
its own row. Collapsing the two would hide that an oracle is weak while its surrounding suite
is strong.

### 4.2 `invalid` is the generator's failure, not the oracle's

A patch that will not apply says nothing about the oracle. Counting it as killed would flatter
our numbers; counting it as survived would corrupt them. It is excluded from the denominator
and reported separately - the literature review is explicit that invalid and duplicate variants
must not enter a mutation score.

### 4.3 Denominators, named at every use

```
attempted = patches submitted
evaluated = attempted - invalid - apparatus - error
survival  = survived / evaluated
```

No rate may be printed without its denominator inline. This codebase has already carried two
conflicting meanings of "adjudicated".

### 4.4 Purity

`decide(measurements) -> Verdict` is pure: no Docker, no filesystem, no subprocess. Every arm
is unit-testable with plain dicts. `adjudicate.py` exists because `_measure` grew to 370 lines
and every bug in it was an ordering bug uncatchable by unit test. The same mistake will not be
repeated here.

---

## 5. Control patches - the runner's own known-answer test

Before any generated patch is ever run, every capsule is exercised with two patches whose
correct verdict is known in advance and requires no mutation decision:

| control | patch | required verdict | what a deviation means |
|---|---|---|---|
| **NULL** | empty diff | `killed` | the oracle passes without the fix: the capsule is broken, or the runner applied something it should not have |
| **GOLD** | the commit's real code patch | `survived` | the oracle rejects the genuine upstream fix: the runner is broken |

This is the runner calibration the council required, available without deciding anything about
mutation. It is also a **corpus health check**: a capsule failing either control is a finding
about that capsule, recorded and reported, never silently dropped.

NULL is the more informative of the two. A capsule whose oracle passes with NO fix applied is
not a capsule at all, and we have never tested for this.

Cost: 2 patches x 30 capsules, ~15 minutes including overhead.

---

## 6. The pilot

### 6.1 Selection, committed before results exist

**30 capsules, written to `miner/out/pilot_capsules.json` and committed to git BEFORE the
runner is executed against them.** Round 3B made this a hard gate: two seats independently
predicted that a corpus-wide weakness table existing before the experiment set is chosen would
pull the selection toward strong capsules, invisibly.

Stratified proportionally on **oracle size**, the suspected weakness axis and the main cost
driver:

| bucket | corpus | pilot |
|---|---|---|
| 1 oracle test | 252 (62.7%) | 19 |
| 2-5 | 112 (27.9%) | 8 |
| 6+ | 38 (9.5%) | 3 |

Within each bucket, spread across quarters and dominant failure label, then take
deterministically in sorted-sha order. The selection function is unit-tested and reproducible
from the corpus alone, so the chair cannot have hand-picked it.

### 6.2 What the pilot must produce

1. **Cost**: median and p95 wall time per patch, split by phase 1 and phase 2, plus per-capsule
   overhead outside pytest and per-quarter image build time. This is the number no paper could
   supply and every council seat's confidence was limited by.
2. **Control outcomes**: NULL and GOLD verdicts for all 30, with every deviation diagnosed.
3. **A projected full-corpus budget**, with its assumptions stated.
4. **Apparatus rate.** Council decision 13 halts mining above 10% of a batch; the same tripwire
   applies here.

### 6.3 Predictions, committed before the run

| # | prediction | basis |
|---|---|---|
| P1 | NULL is `killed` for 30 of 30 | each capsule's oracle was measured failing at the base state |
| P2 | GOLD is `survived` for 30 of 30 | each was measured passing after the real fix, and reproduced in pass 2 |
| P3 | apparatus is below 10% | the same container path already ran clean on 30 capsules across 9 quarters |
| P4 | median phase-1 wall time is under 5s including overhead | pytest median is 0.6s; the remainder is checkout and patch application |
| P5 | at least one capsule deviates on a control | 402 capsules have never been tested this way, and no first contact with real data in this project has been clean |

P5 is deliberately pessimistic. If it fails and all 30 are clean, that is a genuinely good
result and should be recorded as one. A divergence on any row is a finding to diagnose, never a
number to adjust.

---

## 7. What a result from this runner licenses

Recorded now, before any number exists, because the constraint is easy to honour in advance and
hard to honour afterwards.

A `survived` verdict licenses exactly:

> Under this patch, this oracle did not distinguish the modified implementation from the
> reference implementation.

It does **not** license: that the patch is semantically wrong (it may be an equivalent or a
valid alternative); that a proportion of real agent mistakes would pass; or any direct
comparison with a published figure computed on a different corpus by a different generator.

Per the literature review, the eventual headline metric is **the fraction of capsules admitting
at least one adjudicated-wrong survivor**, not a raw survival rate. Adjudication is out of
scope here; the runner's job is to produce survivors and preserve them as artifacts.

---

## 8. Testing

- **One unit test per verdict arm** in section 4, using plain dicts, no Docker.
- **Ordering tests** for the pairs that can invert: `invalid` must beat `killed`; phase-1
  `killed` must beat everything in phase 2; `unstable` must beat `survived`.
- **Selection tests**: the pilot selection is deterministic, hits the stated bucket counts, and
  returns the same 30 capsules on repeated calls.
- **A guard test** that `patchrun.decide` imports nothing from `subprocess`, `quarters`,
  `record` or `docker`, mirroring the existing guard on `adjudicate.py`.
- The pilot is the integration test. The container path cannot be unit-tested end to end, and
  pretending otherwise is how the previous phase's container-facing defects got through.
- **All 182 existing tests stay green.** No assertion may be weakened.

---

## 9. Success criteria

1. `patchrun.py` runs a patch against a capsule and returns a verdict from section 4.
2. NULL and GOLD controls execute on all 30 pilot capsules; every deviation is diagnosed in
   writing.
3. Cost per patch and per capsule is measured, with phase 1 and phase 2 separated.
4. A full-corpus budget is projected from measurement rather than from the literature.
5. The pilot selection was committed before the run - verifiable from git history.
6. Every prediction in 6.3 either holds or has a written diagnosis.
7. 182 existing tests still pass; new tests cover every verdict arm.

---

## 10. Open questions this design does not settle

- **How mutants are generated**, operator or semantic. Explicitly deferred; the runner is built
  to be indifferent to it.
- **How a survivor is adjudicated as genuinely wrong.** The literature found no automatic
  procedure - every published route is filtering, differential execution, or human review.
- **Whether the full-corpus census uses operator mutants at all**, given PROBE found operator
  variants uniquely affected 5 tasks in 500. Round 3B voted 5-0 for an operator census on a
  cost premise that has since been complicated; the pilot's cost numbers are an input to
  revisiting it.
- **Alternate-implementation coverage**, which the literature says must accompany any oracle
  tightening rather than follow it.
