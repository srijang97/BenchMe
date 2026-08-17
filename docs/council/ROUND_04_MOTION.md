# Council round 4 - how do we generate mutants and alternates?

You are one seat on a five-model council advising a solo technical founder. A chair
synthesises all five. **Disagreement is useful; do not hedge toward the middle. If you think
another seat's likely position is wrong, say so and why.**

You have answered rounds 3A and 3B in this same thread. Stay consistent with what you said
before, or say explicitly that you are revising it and why.

---

## 1. Where the project is

**BenchMe** builds an execution-verified regression suite for AI coding agents. A **capsule**
is one task mined from a real commit: rewind the repo to the commit's parent, apply only the
commit's new tests (they fail), apply the real fix (they pass). The failing-then-passing tests
are the capsule's **oracle**.

402 validated capsules from `pydantic`. **63% have exactly one oracle test.**

**The patch runner now exists and works.** It applies any patch to a capsule and reports what
the oracle says. Verdicts: `killed` (oracle rejected it), `killed:regression` (oracle passed,
other tests broke), `survived` (passed everything), `unstable`, `invalid`, `apparatus`, `error`.

**A 30-capsule pilot ran clean: 60 of 60 control patches behaved exactly as required.** An
empty diff was killed 30 of 30; the real fix survived 30 of 30. Zero apparatus. Measured cost:
**8.8s** for a killed patch (oracle only), **24.4s** for a survivor (oracle + full suite).

So the harness is proven. What remains undecided is **what patches to feed it.**

## 2. What earlier rounds settled - do not relitigate

- Mutation survival is a **reported diagnostic, never an automatic gate**. No capsule is ever
  deleted because a mutant survived.
- **No model decides pass/fail.** A model may write a patch; only execution decides the outcome.
- A surviving LLM patch is a **"surviving patch variant"**, not a "wrong patch", absent adjudication.
- Operator and LLM variants are **reported separately, never pooled**.
- **The generator must never see the TEST PATCH** (round 3A, Fable, adopted as a hard constraint):
  otherwise survival measures the generator's aim at the oracle rather than the oracle's blindness.
- The experiment set was **committed to git before any results existed**.

Note the exact scope of that fifth rule. It forbids showing the generator **the tests**. It says
nothing about the **code fix**. The chair initially over-read it as "withhold the fix too", which
created an artificial problem; Q2 below asks you to rule on what the generator should actually see.

## 3. Measured facts about our corpus

All measured on the 30 pilot capsules, not estimated.

**Mutable sites in the lines the real fix ADDS** (AST-visitable nodes, diff-scoped):

```
median 6 per capsule | p25 4 | p75 11 | max 112
1 capsule of 30 has ZERO mutable sites at diff scope
pooled across 30 capsules: 439 sites
by category: constant 161, call 118, condition 58, comparison 51, return 28, boolean 17, arithmetic 6
```

**The shape of the real fixes:**

| shape | count of 30 |
|---|---|
| single tiny hunk (<=2 lines changed) | 7 |
| single larger hunk | 9 |
| multi-hunk, one file | 7 |
| **multi-file** | **7** |

```
added lines: median 4 | p75 11 | max 144
hunks:       median 1 | p75 4  | max 25
files:       median 1 | max 4
9 of 30 fixes ADD a new function or class - there is no line to change, the fix is new code
```

**Commit subjects are thin.** Median 58 characters. Examples, verbatim:

```
Improve enum error message (#7506)
Fix `Predicate` issue in `v2.9.0` (#10321)
Fix check for stdlib dataclasses (#11822)
Do not warn about shadowed fields if they are not redefined in a child class (#9111)
```

The last is nearly a specification. The second says only that a bug exists near `Predicate`.

**External evidence** (PROBE, arXiv 2604.01518v2, ASE 2026, on 500 SWE-bench Verified tasks):
operator variants found a surviving variant in **50/500 tasks (10%)**; LLM variants in
**380/500 (76%)**; union 385/500 (77%). Operator-only uniquely affected **5 tasks in 500**.
PROBE's budget: up to 320 operator-generation *attempts* per task across 32 operators, plus
**10 LLM variant queries per task**. No published work establishes a minimum mutant budget.

---

## 4. The questions

Be decisive and concrete. Give numbers. **Under 900 words total.**

### Q1. Operator sampling and cap - approve, amend or reject

The chair proposes: mutate only the lines the real fix adds; cap at **12 mutants per capsule**;
when a capsule has more sites than the cap, **sample across categories** (round-robin,
guaranteeing at least one from each category present, then fill proportionally) rather than
taking sites in file order. Deterministic ordering so re-runs are identical.

Rationale for sampling by category: our most COMMON site type is `constant` (161 of 439), but
PROBE found survivors concentrate in predicate/boolean logic (52% of its operator survivors,
with condition-forcing the single highest-yield operator). Taking sites in file order would
over-sample the category least likely to reveal anything.

**Approve, amend or reject. If you amend, give the number and the sampling rule.** Also: what
should happen to the capsule with ZERO mutable sites - is that a finding, or just a skip?

### Q2. What context does the LLM get? This is the main question.

Enumerate honestly - these are the available ingredients, and any combination is possible:

1. the commit **subject line** (median 58 chars, often uninformative)
2. the **real code fix** (the reference diff)
3. the **parent state** of the changed file(s) - the buggy code
4. the **enclosing functions/classes** of the changed regions
5. the **whole file(s)**, or the wider module
6. a **generated task specification** - a written statement of what the fix should achieve,
   produced by a separate model pass BEFORE mutant generation
7. the **test patch / oracle** - FORBIDDEN by the round 3A constraint

**What is the optimal context for generating a SEMANTIC MUTANT (a plausibly-wrong patch)?**
**What is the optimal context for generating an ALTERNATE (a genuinely correct, differently-
written patch)?** They may differ, and if they do, say so explicitly.

Address directly: **without the real fix, how would a model know what to break**, given
subjects are thin and 9 of 30 fixes add new code rather than changing a line? And if it DOES
get the real fix, does that make the mutant unrealistically well-targeted compared to a real
agent's mistake - and does that matter for what we are measuring?

### Q3. The generated task specification - worth it?

Option 6 above is a real possibility and it is **already an open project decision**: statement
provenance (how a capsule tells an agent what to do) is undecided and currently blocks stage 3.

We could generate a task spec per capsule first, then feed it to the mutant/alternate generator
**in addition to, or instead of, the code fix**. Costs: an extra model pass per capsule, a new
artifact to validate, and a new tuning surface.

**Is this worth the complexity now, or is it scope creep?** If worth it, does the spec
REPLACE the fix in the prompt or ACCOMPANY it? Note that a spec generated FROM the fix inherits
the fix's implementation shape, which is a known leakage concern in the literature.

### Q4. How many of each, for the first experiment?

Give numbers for the 30-capsule pilot: operator mutants per capsule, LLM semantic mutants per
capsule, alternates per capsule. Measured cost is 8.8s killed / 24.4s survived, so 500 patches
is roughly 2.5 hours of machine time. Say what you would run FIRST if only one family could run.

### Q5. Treat this as a tuned experiment - what are the variables?

The chair's framing: mutants should be hard enough that a weak oracle admits them, but
genuinely wrong enough that a survivor means something. The kill rate is the tuning signal.

**What are the tunable variables, and which confound the result?** Candidates: mutants per
capsule, context given to the generator, model choice and temperature, operator category mix,
how many LLM samples per prompt, whether the generator may iterate.

Specifically: **what would make a capsule look weak when it is not, or strong when it is not?**
And what should we hold FIXED in round one so the numbers stay interpretable?

### Q6. Adjudicating a survivor - the unresolved one

A surviving LLM mutant may be **accidentally correct**, in which case the oracle was right to
pass it and counting it as a weakness is a false finding. No published method resolves this
automatically; every route is filtering, differential execution, or human review.

The chair proposes: require the generator to state **why its patch is wrong** and **what input
would expose it**, then check that claim by execution. If it cannot name a distinguishing
input, the survivor is recorded **unadjudicated** rather than as a weak oracle.

**Is that sufficient? What is the minimum defensible adjudication procedure, and what may our
headline number claim once it has run?**

---

## 5. Output format

1. **VERDICT** - one line per question Q1-Q6, leading with the choice.
2. **THE CASE** - your reasoning, short. Address Q2 and Q5 most fully.
3. **WHERE I EXPECT THE OTHER SEATS TO BE WRONG** - name the position and why.
4. **STRONGEST OBJECTION TO MY OWN VERDICT** - the real one, not a token caveat.
5. **CONFIDENCE** - high / medium / low, and what drives it.
