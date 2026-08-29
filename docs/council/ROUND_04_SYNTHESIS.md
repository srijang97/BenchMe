# Council round 4 - mutant and alternate generation - synthesis

**Motion**: `docs/council/ROUND_04_MOTION.md`
**Seats**: GPT-5.6 Sol (xhigh), Claude Fable 5 (high), Gemini 3.6 Flash (max), DeepSeek V4
Flash (high), Muse Spark 1.2 (medium). **Chair**: codex agent 1.

---

## The headline: 5-0 that the mutant generator MUST see the real fix

Every seat, independently, and each named the same two reasons: subjects are too thin to
specify the task (median 58 chars), and **9 of 30 fixes ADD new code, so there is no line to
flip**. DeepSeek: fix-blind mutation "degenerates into a dartboard". Muse: "kill rate then
measures guess luck not oracle quality".

**The chair's over-read is corrected on the record.** Round 3A forbade showing the generator
the TEST PATCH. The chair extended that to the code fix, inventing a hard problem nobody asked
for. Fable, who authored the original constraint, states its scope precisely: *"the generator
must never see the tests, because aiming at the oracle makes survival tautological. Aiming at
the fix does not."*

### The bias runs the safe way, and three seats said so unprompted

A fix-targeted mutant is *easier* for an oracle to catch than a random one, so:

- **low survival is weak evidence of strength; high survival is strong evidence of weakness**
  (DeepSeek's formulation, echoed by Fable and Muse).

That asymmetry is what our headline must say. Off-target mutants would be killed trivially and
make a weak oracle look strong - the dangerous false negative.

---

## The genuine split: what the ALTERNATE generator sees. 4-1.

| seat | alternate sees the real fix? |
|---|---|
| Sol | **no** - spec replaces it |
| Fable | **no** - "show the generator the reference fix and you get paraphrases" |
| DeepSeek | **no** - it would "reproduce its implementation shape" |
| Muse | **no** - "if the LLM sees fix it paraphrases it" |
| Gemini | **yes** - as a behavioural target |

**Ruling: 4-1, alternates do NOT see the fix.** Gemini's position is coherent - the fix defines
the behaviour to reproduce - but the majority identified the fatal flaw: an alternate that
paraphrases the reference implementation cannot test whether the oracle accepts *differently
written* correct code. It would pass by construction and the control would measure nothing.

This forces Q3. If alternates cannot see the fix, they need something else to state intent -
hence the generated spec.

---

## Q3 - the generated task spec: 4-1 for, but narrowly scoped

Gemini alone rejected it as scope creep. The other four adopted it **for alternates only**,
and all four insisted the spec **REPLACES** the fix rather than accompanying it.

Two seats flagged the leakage that makes this delicate: a spec generated FROM the fix inherits
the fix's implementation shape. Fable's remedy is mechanical and adopted: **a lint that rejects
any spec naming symbols the fix introduces.** DeepSeek goes further - generate the spec from
parent state and subject, never from the fix.

**Chair's ruling**: generate from parent + subject + fix (the fix is needed to know what
changed), then lint for introduced symbols and reject on failure. DeepSeek's stricter rule is
safer but risks specs that do not describe the actual change; the lint is the testable middle.

Not scope creep, because this **is** the statement-provenance work that already blocks stage 3.
Sol: "it resolves an existing stage-3 blocker rather than creating a mutation-only artifact."

---

## Q1 - operator cap: the chair's 12 is rejected 3-2

| seat | cap | fill rule |
|---|---|---|
| Sol | 8 | one per category, then cycle condition -> boolean -> comparison -> return -> call -> arithmetic -> constant |
| Fable | 8 census / 12 pilot | **priority** fill, not proportional |
| DeepSeek | 8 | round-robin, >=1 per category |
| Gemini | 12 | round-robin then proportional |
| Muse | 12 | priority fill |

**Ruling: 8 for the census, 12 permitted in the pilot.** Fable's split resolves it exactly and
honours round 3B decision #2 (5-8 per capsule), which 12 would have quietly reopened. Muse's
argument for 12 is honest - at median 6 sites, the cap binds on fewer than a quarter of
capsules and the cost difference is noise - so the pilot may use 12 and we learn whether the
extra four buy anything.

**Proportional fill is rejected 3-2 in favour of PRIORITY fill**, and the reason is the measured
mismatch: `constant` is 37% of our sites (161 of 439) but PROBE found 52% of operator survivors
are predicate/boolean logic. Proportional fill reproduces the prevalence bias; priority fill
corrects it. Order adopted: **condition > comparison > boolean > return > call > arithmetic >
constant**.

**The zero-site capsule is a FINDING, 5-0**, not a skip. Label it (`no_mutable_sites:diff_scope`
or `no_operator_surface`), **exclude it from the survival denominator** so it is never counted
clean, and route it to the semantic panel first. DeepSeek: it is "the structurally-blind class,
the one place operator panels cannot see".

---

## Q4 - the pilot budget

| seat | operator | semantic | alternates |
|---|---|---|---|
| Sol | 8 | 3 | 1 on 10 capsules |
| Fable | 8 | 5 | 1 on ~10, human-verified |
| Gemini | 12 | 3 | 2 |
| DeepSeek | 8 | 5 | 10 total |
| Muse | 12 | 4 | 2 + 1 hand-authored on 10 |

**Adopted: 12 operator (pilot), 4 semantic, 2 LLM alternates per capsule, plus ~10 hand-authored
or history-mined alternates.** Roughly 540 patches, about 2-2.5 hours at measured cost.

**5-0: run operator mutants FIRST** if only one family runs. Not because they are the most
informative - PROBE says they uniquely affect 5 tasks in 500 - but because they are free,
deterministic, and continue the runner shakedown.

---

## Q5 - the confound every seat put first, and the chair had missed

**`killed:regression` is NOT oracle strength.** Fable states it most sharply:

> "a capsule whose mutants die only by regression is a weak oracle wearing the suite's armor.
> With 63% single-test oracles, this distinction is nearly the whole question."

The runner already separates the two verdicts. What this adds is a **reporting rule**: they must
never be pooled, and a capsule killed only by regression is flagged as a weak-oracle candidate.

Also 5-0: **`invalid`, `unstable` and `apparatus` are excluded from the kill-rate denominator.**
Counting a patch that would not apply as a kill pads the number.

### The two directions of lying, named by four seats independently

**Looks WEAK when it is not**: equivalent mutants (behaviourally identical, a known 10-40%
fraction in the literature); accidentally-correct semantic patches; multiple samples from one
prompt counted as independent probes.

**Looks STRONG when it is not**: shallow or off-target mutants; `invalid` miscounted as killed;
diff-scope blind spots (the oracle may assert across a module while we mutate four added lines);
generator search effort - many samples plus iteration is adversarial optimisation *even with the
tests withheld*.

### Frozen for round one, 5-0

model, temperature (0.2-0.4), prompt template, context recipe per family, samples per prompt
(**one**), operator panel version, category order, site ordering, **and no generator iteration**.

### The warning about the chair's own framing

The chair proposed "kill rate is the tuning signal". Three seats warned this is how the metric
becomes the tuner. Fable: *"tuning the panel against the corpus until kill rates look right fits
the probe to the corpus - mutation-as-gate through the tuning loop."*

**Adopted: tune on <=10 calibration capsules, freeze panel v1, read the remaining 20 cold.**
Sol's version: otherwise label all 30 exploratory.

---

## Q6 - adjudication: the chair's proposal is necessary but insufficient, 5-0

No seat accepted self-reported wrongness as sufficient. Fable: *"the generator that wrote the
patch is not evidence about the patch."*

**The adopted ladder:**

1. the generator states why its patch is wrong and names a distinguishing input;
2. that input is **executed** against the reference fix and the variant; divergence is required;
3. **DeepSeek's addition, adopted**: an *independently constructed probe* - a second model pass,
   blind to the first patch, tasked with finding an exposing input. Execution decides.
4. human review of a sample of divergent survivors, because PatchDiff's 46.8%
   legitimate-alternative rate means divergence from the reference is not wrongness;
5. anything unresolved is **`unadjudicated_survivor`**, reported separately, never headlined.

**Permitted claim**, Fable's wording, adopted verbatim: *"N of 30 capsules admitted at least one
execution-adjudicated divergent patch under panel v1."* Never a wrong-patch rate. Never beside
STING/PROBE's 77%.

---

## Decisions carried into the build

| # | decision | vote |
|---|---|---|
| 1 | The semantic-mutant generator SEES the real fix | 5-0 |
| 2 | The generator never sees the test patch or oracle | carried from 3A |
| 3 | The ALTERNATE generator does NOT see the fix | 4-1 |
| 4 | A generated behavioural spec replaces the fix for alternates, lint-checked for introduced symbols | 4-1 |
| 5 | Operator cap 8 census / 12 pilot, diff-scoped | 3-2 |
| 6 | PRIORITY fill: condition > comparison > boolean > return > call > arithmetic > constant | 3-2 |
| 7 | Zero mutable sites is a finding, excluded from the denominator, routed to semantic first | 5-0 |
| 8 | Pilot: 12 operator, 4 semantic, 2 alternates per capsule, ~10 authored alternates | chair, from a spread |
| 9 | Operator family runs first | 5-0 |
| 10 | `killed:regression` never pooled with `killed`; regression-only kills flag a weak oracle | 5-0 |
| 11 | `invalid`/`unstable`/`apparatus` excluded from the kill-rate denominator | 5-0 |
| 12 | Freeze panel v1: model, temp, prompt, context, one sample per prompt, no iteration | 5-0 |
| 13 | Tune on <=10 calibration capsules, then read the remaining 20 cold | 3 seats |
| 14 | Adjudication ladder ending in `unadjudicated_survivor`; independent blind probe required | 5-0 |

## Confidence

Fable **high** on the context split, medium on trigger numbers. DeepSeek **high** on the context
split, "it follows from what each metric measures". Sol frames the estimand explicitly: **oracle
sensitivity under an adversarial reference-aware panel**, not the natural frequency of real-agent
mistakes - and the headline must preserve that scope.

**Chair's note.** Two rounds running, the chair has over-read a constraint and had it corrected
by the seats. Round 3B: conceding the founder's argument without testing it. Round 4:
extending the test-blind rule to the fix. DeepSeek names the risk directly - *"the chair
over-read that rule once already; don't institutionalise the over-read."* Both corrections came
from putting the question to the council rather than resolving it alone.
