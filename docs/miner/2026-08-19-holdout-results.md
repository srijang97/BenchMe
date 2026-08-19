# Held-out predictor experiment: the rule did not generalise (2026-08-19)

**Verdict: the frozen predictor rule has no predictive power on capsules it has never
seen.** Not weakly — the primary test returns Fisher p = 1.0000, and the secondary
patch-level effect points the wrong way.

Pre-registration: `docs/superpowers/specs/2026-08-19-predictor-experiment.md`, committed
before any held-out capsule was generated. Capsule set locked in
`docs/miner/2026-08-19-holdout-capsules.json`. Neither was altered after results were seen.

---

## The numbers

**PRIMARY, confirmatory — capsule level.** Each capsule counts once: did it admit at least
one divergent (operator or semantic) survivor?

| band | admitted | rate |
|---|---|---|
| `PREDICTED_WEAK` | 11 / 18 | **61.1%** |
| `PREDICTED_STRONG` | 14 / 24 | **58.3%** |

Fisher exact **p = 1.0000**, odds ratio 1.12. Denominator: capsules with a uniform panel
and at least one evaluated divergent patch. 8 capsules excluded (section 4).

**SECONDARY, exploratory — patch level.** Cluster-permutation only; a naive patch-level
p-value caused the 2026-08-19 retraction.

| band | survived | rate |
|---|---|---|
| `PREDICTED_WEAK` | 21 / 167 | 12.6% |
| `PREDICTED_STRONG` | 56 / 316 | 17.7% |

Cluster-permutation **p = 0.378** (seed 20260819, 10,000 iterations, 42 clusters, 483
points). Excluded from the denominators: 5 weak, 8 strong (invalid/apparatus/error).

Fitted pilot values this was meant to reproduce: weak **69.2%**, strong **31.2%**.

---

## Predictions P1–P5

| # | prediction | score |
|---|---|---|
| P1 | weak admits at a higher rate than strong | **HOLD, vacuously** |
| P2 | the gap is >= 20 points | **MISS** — 2.8 points |
| P3 | Fisher p < 0.05 | **MISS** — p = 1.0000 |
| P4 | patch-level weak higher, cluster p < 0.05 | **MISS on both** |
| P5 | held-out rates within 20 points of fitted | **SPLIT** |

### P1 — holds on direction, means nothing

Weak is higher, by **2.8 percentage points**. The prediction was written as
"direction only", so it technically holds. It should not be quoted as support: a 2.8-point
gap on 18 vs 24 capsules is indistinguishable from noise, and P3 confirms it.

### P2 — MISS. Mechanism: there was never a 20-point effect to find

The pilot's 38-point gap was fitted on the same 30 capsules that produced it. Out of
sample the gap collapses to 2.8. This is what overfitting looks like when it is tested
honestly rather than described.

### P3 — MISS. Mechanism: the two bands are the same population

p = 1.0000 is not "not quite significant", it is the maximum possible value: the observed
split is exactly what independence predicts. The rule partitions capsules into two groups
that behave identically.

### P4 — MISS on both counts, and the direction is REVERSED

Patch-level survival is **higher** in the band predicted to be *strong* (17.7% vs 12.6%).
The pre-registration named this analysis exploratory in advance, so it cannot be promoted
now — but a reversed direction rules out "real effect, too small to detect". There is no
effect of the predicted sign at either level of analysis.

### P5 — SPLIT, and this is the diagnostic finding

| band | fitted | held-out | difference |
|---|---|---|---|
| weak | 69.2% | 61.1% | 8.1 points — **within tolerance** |
| strong | 31.2% | 58.3% | 27.1 points — **outside tolerance** |

**The weak band reproduced. The strong band did not exist.**

This is sharper than a plain null. If the rule had merely been over-fitted, both bands
would have drifted toward the middle. Instead the weak band landed within 8 points of its
fitted value while the strong band nearly doubled.

The mechanism: **the pilot's strong band was a small-sample accident.** It rested on 5
admitting capsules out of 16. Five events is enough to produce a 31% rate by chance when
the population rate is near 60%. The rule was never separating capsules — it was reporting
the base rate for one band and a fluctuation for the other.

The lesson for thresholds fitted on 30 capsules: a band defined by a handful of events
carries almost no information, and the apparent contrast between bands can be manufactured
entirely by the smaller one.

---

## 3. Reconciling 834 records against 544 patches

The manifest holds **834 candidate records** but only **544 unique `patch_path` values**.
Both numbers are correct; they count different things.

When a capsule was regenerated after a session limit, the new records reused the same patch
filenames (`operator-01.patch` and so on). The manifest is append-only, so both the old and
new records persist while the file on disk is overwritten.

Verified, so nothing is being waved through:

- 274 paths appear more than once, contributing 290 duplicate records
- **all 274 have identical sha256 across their records** — regeneration reproduced
  byte-identical patches
- **0 on-disk files disagree with their latest record**

So 544 is the true count of distinct patches, all 544 were graded, and no work is missing.
The goal statement's target of "834 graded patches" was unreachable by construction.

This is the **fifth** record-versus-entity confusion on this project. The pattern is always
the same: an append-only file is counted by rows when the question is about entities. When
counting anything from a `.jsonl` here, deduplicate on the entity key first and say which
key you used.

---

## 4. The 8 excluded capsules

The pre-registration (section 7) excludes any capsule that did not receive every divergent
family, because a thinner panel probes less hard and would bias the comparison.

**7 of the 8 have zero operator mutants**, and the cause is the same in every case:
`mutate_operator` returned `NO_SITES`. Verified individually:

| capsule | file | added lines | operator mutants |
|---|---|---|---|
| `59c617259da9` | `main.py` | 1 | NO_SITES |
| `7daa2cd3fd24` | `_generate_schema.py` | 1 | NO_SITES |
| `8364920acb27` | `_generate_schema.py` | 0 | NO_SITES |
| `b25095f1b843` | `functional_serializers.py` | 8 | NO_SITES |
| `bcd10f7e93ea` | `_fields.py` | 4 | NO_SITES |
| `d398a5f601ee` | `fields.py` | 4 | NO_SITES |
| `d7931c064db5` | `fields.py` | 2 | NO_SITES |

**`NO_SITES` is not a defect.** The operator mutator works on the lines the fix ADDS, and
it needs a mutable AST construct — a comparison, a boolean, a constant, a call, a return.
A fix that adds only a type annotation, an import, a docstring, or a decorator offers
nothing to mutate. `8364920acb27` adds zero lines at all.

This is a genuine property of those commits, and it must be recorded as such — not as
`invalid` (the generator did not fail) and not as `apparatus` (our tooling did not fail).

**`372d4e2f51f3` is different** and is the one real gap: it HAS 32 operator records and 32
operator patches, but its 13 semantic records produced **no** patches. That is a semantic
generation failure on a capsule that was otherwise fully mutable, and it is the only one of
the eight that represents lost work rather than an unmutatable commit.

**Consequence for the census:** roughly 14% of capsules here could not receive a full
panel. At 402 capsules that is ~56 capsules whose panels are structurally thin. They must
be identified and reported as a named exclusion class, never silently dropped, or the
census headline will be a floor in the same way the pilot's was.

---

## 5. What DID replicate — and it matters more than the failed rule

Across two independent samples, with different capsules and different generation runs:

| family | pilot survival | held-out survival |
|---|---|---|
| operator | 3.9% [228 evaluated] | 10.3% [350 evaluated] |
| semantic | 35.9% [64] | 31.0% [168] |
| alternate | 85.7% [14] | 84.6% [13] |

Generator rejection rate: **15.2%** pilot → **14.2%** held-out (204 LLM calls that ran).

Two things are strikingly stable: the **family ordering** (operator < semantic < alternate,
by a wide margin each time) and the **alternate rate** (85.7% vs 84.6% — within 1.1 points
on independent samples).

**What this licenses.** The apparatus measures *family-level behaviour* reliably. The claim
"semantic mutants survive roughly 3x as often as mechanical ones" now rests on two
independent samples rather than one, and the alternate control reproduces almost exactly.

**What it does not license.** Nothing at the capsule level. The same apparatus that
delivers a stable family ordering delivers no capsule-level signal whatsoever from this
predictor. Stability of an aggregate is not evidence that its components are predictable.

The operator rate moving 3.9% → 10.3% is the one figure that did NOT hold tightly, and it
deserves attention in the census: it may reflect the held-out capsules being drawn from a
different part of the corpus, or the pilot's operator patches having been affected by the
child-vs-parent diff defect fixed mid-pilot.

---

## 6. Recommendation for labelling in the full census

**Do not use the predictor to sort, filter, or label capsules.** It has no measured
predictive power out of sample.

The arithmetic was already unfavourable even at the fitted rates. On the full 402-capsule
corpus the rule bands 136 weak / 266 strong; running only the weak band would have found
~94 admitting capsules and **missed ~83** — 47% of them. A screening rule that misses
nearly half the cases cannot justify skipping the rest. With the effect now measured at
zero, it sorts nothing at all.

**What to do instead:**

1. **Run every capsule.** There is no measured basis for triage. Cost is ~\$323 generation
   and ~27h serial / ~7h at 4-way concurrency — cheap relative to the value of a complete
   census.
2. **Label by measured outcome, never by prediction.** Each capsule gets its observed
   verdict distribution. That is a fact about the capsule; the band was a guess.
3. **Report the thin-panel class explicitly.** ~14% of capsules cannot receive a full
   panel because the fix adds no mutable construct. Name them; do not drop them.
4. **Keep the family split in every report.** It is the one thing that replicated, and it
   is what makes the numbers interpretable.

---

## 7. What this experiment cost, and what it bought

One generation run (\$40.22, 50 capsules) and one grading run (544 patches). It bought a
definitive answer to a question that would otherwise have shaped the entire census design:
**capsule-level weakness is not predictable from commit size.**

Had the pilot's 69/31 split been taken at face value, we would have shipped a labelling
scheme with zero predictive power and possibly used it to skip capsules — silently missing
half the weak oracles in the corpus.

The pre-registration is what made the negative result usable rather than arguable. The
predictions were written down before the data existed, the rule was frozen, the capsule set
was locked and committed, and none of it was touched after the numbers came in.
