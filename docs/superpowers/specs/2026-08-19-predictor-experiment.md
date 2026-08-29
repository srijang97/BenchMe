# Predictor experiment: can oracle weakness be predicted before running anything?

**Status: PRE-REGISTERED. Committed before any held-out capsule was generated or graded.**
If this file's git history shows it landing after `holdout` results exist, the experiment
is void.

---

## 1. Why

The 30-capsule pilot answered "do our oracles admit wrong patches?" — 16 of 30 did. It
raised a harder question it cannot answer: **can we tell which capsules are weak without
spending container time on them?** If a static property of the commit predicts weakness, we
can score all 402 capsules for the cost of reading a JSON file.

## 2. What was retracted, and why this design exists

The pilot reported that a single-test oracle predicts weakness: 25/177 = 14.1% vs
7/115 = 6.1%, Fisher p = 0.035. **That was wrong.** Those 292 patches sit inside only 29
capsules — up to 30 patches from one capsule. Patches from a capsule share its oracle, so
they are not independent observations, and pooling them inflates the effective sample size.

Re-tested with a cluster permutation that shuffles the capsule-level attribute while
keeping each capsule's patches together (10,000 permutations, seed 20260818):

| predictor | naive p | cluster-corrected p | verdict |
|---|---|---|---|
| oracle tests <= 1 | 0.035 | **0.298** | retracted |
| `source_lines_added` <= 2 | <0.0001 | **0.011** | survives |
| `test_lines_added` <= 10 | <0.0001 | **0.0002** | survives |

Two consequences bind this document. All inference here is **cluster-aware**. And the
surviving predictors were *discovered on the same 30 capsules used to test them*, so they
are fitted, not validated — which is what the held-out arm exists to fix.

## 3. The frozen rule

```
PREDICTED_WEAK   if  source_lines_added <= 2  OR  test_lines_added <= 10
PREDICTED_STRONG otherwise
```

Implemented in `miner/predictors.py`. **Frozen. It must not be re-tuned, re-fitted or
extended after held-out results are seen.** Re-tuning after the fact converts a falsifiable
prediction into a description of whatever happened.

- The two terms are ORed because they are near-uncorrelated across capsules (r = -0.01) and
  so catch different routes to weakness.
- `n_files` (cluster-corrected p = 0.063) is **excluded**; it did not clear significance.
- `n_oracle_tests` is **excluded**, per the retraction above. It is carried on the vector
  for reporting only.
- **Fail-closed**: a missing, `None` or non-numeric input yields `PREDICTED_WEAK`, never
  `PREDICTED_STRONG`. `PREDICTED_STRONG` is the reassuring outcome and must be earned. A
  `missing_inputs` flag distinguishes "weak because small" from "weak because unknown".

## 4. Sampling

- **Pool**: the 372 validated capsules NOT in the 30-capsule pilot. Composition: 122
  `PREDICTED_WEAK`, 250 `PREDICTED_STRONG`.
- **Draw**: 25 `PREDICTED_WEAK` + 25 `PREDICTED_STRONG`, deterministic under a pinned seed,
  **stratified by quarter** — this controls image-build cost and prevents a single-quarter
  confound, since quarter correlates with both repo age and test culture.
- The selection is written to `docs/miner/2026-08-19-holdout-capsules.json` and **committed
  before generation begins**.
- No pilot capsule is re-generated or re-graded, so the pre-registration stop condition on
  the grading goal is not tripped.

## 5. Hypotheses

**Primary, confirmatory — capsule level.** Each capsule counts once: did it admit at least
one divergent survivor? Test: Fisher exact on the 2x2 of band x admitted.

> H1: the admitting rate is **higher** in `PREDICTED_WEAK` than in `PREDICTED_STRONG`.

**Secondary, exploratory — patch level.** Divergent-patch survival by band, with p-values
from the cluster permutation test **only**. Never a naive patch-level p-value. Declared
exploratory in advance so it cannot be promoted to the headline after the fact.

## 6. Numeric predictions

Fitted values on the pilot, which the held-out arm must reproduce to count as validated:
capsule-level admitting **69.2% weak vs 31.2% strong**; patch-level divergent survival
**26.0% vs 3.6%**.

| # | prediction | scored against |
|---|---|---|
| P1 | `PREDICTED_WEAK` admits at a higher rate than `PREDICTED_STRONG` | capsule level, direction only |
| P2 | The gap is >= 20 percentage points | capsule level |
| P3 | Fisher exact p < 0.05 | capsule level, n = 25 + 25 |
| P4 | Patch-level survival is higher in `PREDICTED_WEAK`, cluster-permutation p < 0.05 | patch level, exploratory |
| P5 | Held-out rates fall within 20 points of the fitted pilot rates (69.2% / 31.2%) | capsule level; a large drop means the pilot overfitted |

Every miss gets a **written diagnosis of the mechanism**, not an excuse. A miss on P5 with
P1–P3 holding means the effect is real but weaker than fitted — which is the expected
outcome of honest out-of-sample testing, and must be reported as such rather than buried.

**Power**: 25 per arm gives ~79% power to detect 60% vs 20% at alpha = 0.05. If the true
gap is smaller, this experiment is **underpowered by design** and a null result is
**not** evidence of no effect. Recorded here in advance so that cannot be argued after the
fact. The sample must not be expanded after seeing results.

## 7. Execution

Reuses existing machinery unchanged: `generate.py` (with the stdin fix, so the Windows
argv limit that silently killed 34 pilot generations cannot recur) and
`patchrun.py --candidates --resume`.

**Uniform panel required.** The pilot's coverage was uneven — 9 of 30 capsules received
operator mutants only — which is why its headline is a floor rather than an estimate. Here,
a capsule that cannot receive all three families is **recorded as non-uniform and excluded
from the primary analysis**, never silently thinned.

**Alternates are excluded from the survival metric.** The pilot showed 6 of 12 alternate
survivors reproduce the real fix byte-for-byte, so alternate survival measures generator
quality, not oracle weakness. They are still generated and graded, as a control on whether
the oracle accepts correct-but-different code.

## 8. Reporting rules (unchanged from the pilot)

- Every rate names its denominator.
- `killed:regression` is **never** pooled with `killed`.
- `invalid`, `apparatus` and `error` are excluded from every survival denominator, and the
  excluded count is printed alongside.
- A failure of the apparatus is never recorded as a verdict about a capsule.
- No wrong-patch rate is claimed, and no number is placed beside PROBE's 77%.

## 9. Out of scope

The three decisions escalated from the grading goal — which reading of "conformance"
governs, whether an uncollectable oracle is `killed` or `error`, and whether to regenerate
the pilot's 34 argv-limited generations — are untouched here. This experiment does not
depend on any of them.
