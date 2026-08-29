# Council round 3 - oracle strengthening architecture - synthesis

**Motion**: `docs/council/ROUND_03_MOTION.md`
**Raw responses**: `docs/council/round03/fable.raw.md`, `docs/council/round03/sol.raw.md`
**Seats**: Claude Fable 5 (high), GPT-5.6 Sol (xhigh). **Chair**: codex agent 1 (Opus 5).

A two-seat round, not the seven-seat format of rounds 1-2. Treat it as two strong independent
reviews rather than a vote: with n=2, agreement is not consensus and a 1-1 split is not a tie
to be broken by counting.

---

## Unanimous, and adopt without qualification

**1. Build the patch runner first. Both seats, unprompted, made it deliverable #1.**
Fable: "the only genuinely new capability". Sol: "a patch-neutral capsule runner". Every
control is blocked on it and none can start without it. Sol adds a requirement Fable did not:
it must emit **immutable patch/run metadata**, and optionally run the full developer suite,
not only the capsule's own oracle.

**2. A model may write code; only execution may decide the verdict.** Both resolved Q2 the
same way - operator and LLM mutants, run both, **report separately, never pool**.

**3. Scope the first pass to the 30-40 experiment capsules, not all 402.** Both. Fable:
"the experiment is the thing at risk". Sol: select the experiment set BEFORE mutation results
exist, so the selection cannot be contaminated by them.

**4. Never put our number and STING's 77% on a shared axis.** Both, emphatically. Ours
measures oracle insensitivity to OUR declared mutant family on OUR corpus. Sol's formulation
is the one to adopt verbatim: report as **"X% under BenchMe mutant panel vN"**, with mutant
counts and confidence intervals, and cite 77% only as external motivation with
non-comparability stated explicitly.

**5. Alternate implementations are required per-intervention, not per-corpus.** Both
independently reached the same rule, which dissolves the cost problem: **no test is ever
strengthened, and no capsule excluded or down-weighted on mutation evidence, unless at least
one independently authored correct alternative passes the strengthened oracle.** Hand-authoring
then scales with actions taken, not with 402 capsules.

---

## Where they disagree, and the chair's ruling

### The one real split: what runs first on the runner

**Fable**: stub probe first, as the runner's shakedown. Its expected outcome is known per
candidate, it operates only on REJECTED candidates, so a runner bug there "costs nothing".

**Sol**: mutation first, on accepted capsules. The stub probe "measures whether 27 rejected
candidates can be rescued - not whether the 402 accepted capsules are trustworthy."

**Ruling: both, and the disagreement is smaller than it looks.** They are optimising different
things - Fable for harness trustworthiness, Sol for answering the question that matters. Sol
himself proposes running the stub probe "in parallel with validation of the runner".

Adopt: **stub probe as the runner's calibration run, mutation as the first real measurement,
and do not report any mutation number until the stub probe has reproduced its known answers.**
Fable's argument is about not trusting a number from an unvalidated instrument, which is this
project's own standing discipline. Sol's is about not mistaking calibration for progress. Both
hold simultaneously.

### Q5, the degenerate-label problem - the sharpest contribution of the round

Round 2 recorded the unresolved reservation that *labels only protect the corpus if someone
acts on them*. Both seats attacked it and neither accepted a passive label.

**Fable**: a zero-kill capsule gets `oracle:weak` and is **excluded from the default sampling
frame**; inclusion requires an explicit recorded override. "The action is baked into the
tooling's default path, so it happens even if the solo founder never runs the audit. The
founder's discipline is no longer the mechanism."

**Sol**: a persistent `oracle_probe:zero_kill` status, capsule stays **eligible**, but every
experiment report must show flagged results **separately with a sensitivity analysis excluding
them**, and the next manual audit starts with them. The flag clears only on a kill or a
documented review.

**Ruling: adopt Sol's.** Fable named the decisive objection against his own proposal and it is
correct: excluding by default **is mutation acting as a gate** on the only thing that matters -
what gets measured - which violates round 1's prohibition in substance if not in letter. Worse,
it biases the experiment set toward strict oracles, which per OpenAI's audit is the narrow-test
failure mode, so the "protected" experiment would understate agent capability.

Sol's version gets the same non-optional enforcement without the gate: a mandatory separate
column and a mandatory sensitivity analysis are impossible to ignore and change no capsule's
eligibility. This is the round-2 reservation answered properly - **the consequence lives in the
report format, not in the sampling frame.**

### A distinction Sol drew that Fable did not, and it changes our vocabulary

Sol: execution alone establishes only that *tests passed*. It does **not** establish that a
surviving LLM-generated patch is WRONG. Absent a mechanically guaranteed semantic violation or
human adjudication, the honest term is **"surviving patch variant", not "wrong patch"**.

**Adopted.** Operator mutants have a mechanical wrongness argument - we damaged a known-correct
fix by a declared rule. LLM-generated mutants do not: the model may have written something
accidentally correct, in which case survival is the oracle behaving properly. Calling those
"wrong patches" would smuggle an unadjudicated judgement into a headline number. This is the
round's most important terminological correction.

### Stratification key: unresolved, and deliberately left so

Fable: **oracle size** primary (the 63% single-test mass is the obvious weakness axis), failure
label secondary; quarter and subsystem "not first-order".
Sol: **failure label** primary, oracle size in buckets (`1`, `2-5`, `6+`), plus subsystem and
quarter diversity without attempting a full cross-product.

**Ruling: stratify on both, since 30-40 capsules can carry a two-key stratification, and record
subsystem and quarter without stratifying on them.** Neither seat has evidence for their
ordering - both said so. Fable made his key falsifiable: if survivors concentrate in MULTI-test
oracles rather than single-test ones, his assumption is wrong. Preserve that as a prediction to
score.

---

## Two ideas neither the motion nor the chair anticipated

**Fable - mine the repo's own future history for free alternate implementations.** Later
upstream commits that touched the same code while the capsule's oracle kept passing are real,
execution-adjudicated alternate implementations that nature already wrote. Check mechanically
before hand-authoring anything. If this yields alternates for even 1 in 10 capsules it
materially changes the cost of the opposing control. Fable named its own failure condition:
below ~1 in 10, the "cheap substitute" collapses and hand-authoring must be budgeted honestly.

**Fable - the mutant generator must never see the test patch.** Otherwise survival measures the
generator's adversarial optimisation against the oracle rather than the oracle's blindness.
This is a real methodological trap and it is cheap to avoid. **Adopted as a hard constraint.**

**Both - store every survivor as a diff artifact for human triage.** Equivalent mutants (code
that is changed but behaviourally identical) inflate survival counts, and only execution plus
human eyes can discount them. Without this the headline number is uninterpretable.

---

## Decisions carried into the build

| # | decision | basis |
|---|---|---|
| 1 | Patch runner is deliverable #1; emits immutable patch/run metadata | both |
| 2 | Stub probe calibrates the runner; no mutation number is reported before it reproduces its known answers | Fable, chair-reconciled |
| 3 | Mutation is the first real measurement, on accepted capsules | Sol |
| 4 | Operator and LLM mutants both run, reported separately, never pooled | both |
| 5 | The mutant generator never sees the test patch | Fable |
| 6 | LLM survivors are "surviving patch variants", never "wrong patches", absent adjudication | Sol |
| 7 | First pass covers the 30-40 experiment capsules, selected BEFORE mutation results exist | both |
| 8 | Stratify on failure label AND oracle size; record subsystem and quarter | chair, from a genuine split |
| 9 | Zero-kill capsules get `oracle_probe:zero_kill`: stay eligible, reported separately, mandatory sensitivity analysis, first in line for manual audit | Sol over Fable |
| 10 | Report as "X% under BenchMe mutant panel vN" with mutant counts and CIs; never share an axis with STING's 77% | both |
| 11 | Alternate implementation required per-INTERVENTION, not per-corpus | both |
| 12 | Mine future history for free alternates before hand-authoring | Fable |
| 13 | Every survivor stored as a diff artifact for triage; equivalent mutants must be discountable | both |
| 14 | Mutant panels are VERSIONED and frozen so scores stay interpretable over time | Sol |

## Confidence, recorded rather than smoothed

Fable: **medium-high** - high on the patch-runner-first claim ("a hard dependency, not a
judgment call"), medium on the degenerate-label rule, which he calls "a design preference, not
a derivation".

Sol: **high** on separating generation/execution/adjudication and on never comparing to 77%;
**medium** on limiting the first pass to 30-40, "because its adequacy depends on how
heterogeneous oracle weakness proves to be".

Both located their residual uncertainty in the same place, and the chair agrees it is the real
one: **zero controls have ever run here, so every prior in this round is borrowed from other
corpora.** The first pilot results should be treated as capable of overturning this synthesis.

## Predictions to score after the first run

Recorded now, before any mutation runs, per the project's standing practice.

| # | prediction | source |
|---|---|---|
| C1 | Survivors concentrate in SINGLE-test oracles rather than multi-test | Fable's stratification assumption; he named its falsification |
| C2 | Future-history mining yields alternates for at least 1 in 10 capsules | Fable; below this the cheap substitute collapses |
| C3 | Operator mutants and semantic variants find substantially OVERLAPPING weaknesses | Sol's stated mind-changer is low overlap |
| C4 | Zero-kill capsules are under 25% of the experiment frame | Fable: above this, any exclusion rule is a de facto corpus gate |
