# Council round 3B - mutation-testing scope - synthesis

**Motion**: `docs/council/ROUND_03B_MOTION.md`
**Seats**: GPT-5.6 Sol (xhigh), Claude Fable 5 (high), Gemini 3.6 Flash (max),
DeepSeek V4 Flash (high), Muse Spark 1.2 Contributor (medium). **Chair**: codex agent 1.
**Format**: five persistent Codex threads inside the BenchMe project, one per seat, each
reading the repo directly. These threads persist for future rounds.

---

## The vote

**5-0: run operator-based mutation over ALL 402 capsules.** No seat defended the 30-40
limit for operator mutants. Fable voted (d) staged-collapsing-to-(a) with an apparatus-health
trigger; the other four voted (a) outright.

**5-0: restrict LLM semantic mutants to the 30-40 experiment set.** Unanimous, with counts
between 90 and 300 model calls.

**5-0: round 3A was wrong on operator scope**, and every seat diagnosed the SAME error:
3A priced *semantic* mutants and generalised that price to *operator* mutants, which are free
text manipulation. Muse: "they priced semantic." DeepSeek: "they treat 'expensive' as one
quantity. It is two."

**Fable revised its own round-3A position on the record**, unprompted: "Round 3A was wrong on
operator scope, and I said it... I generalised semantic-mutant costs to free text-manipulation
mutants. My own 3A answer held only *medium* confidence on the 30-40 limit and named
'heterogeneity of oracle weakness' as my mind-changer; the founder's argument supplies it.
I revise."

Sol likewise moved to all-402 with "high" confidence on "rejecting round 3A's uniform-cost
reasoning".

---

## The founder was right, but three seats say the reasoning was aimed at the wrong target

This is the most useful thing the round produced, and it sharpens rather than confirms the
argument that prompted it.

Every seat granted the arithmetic. Muse: "At p=0.30, n=35, N=402 with FPC, SE~7.4pp, 95% CI
~+/-14.5pp. I do not dispute it." Gemini called it "mathematically bulletproof and historically
validated in this repository."

**But Fable, DeepSeek and Muse independently identified that the confidence interval answers a
question we do not need to ask.**

- Fable: "the primary product of mutation testing here is not a rate - it is a per-capsule
  `zero_kill` flag. A sample of 35 leaves 367 capsules with *no flag at all*, and no sample
  size fixes that, because the diagnostic is per-item."
- DeepSeek: "the experiment does not need a corpus-wide rate - it needs to know which of *its
  own* 30-40 capsules are weak. Per-capsule strength is measured exactly once per capsule, on
  every capsule."
- Muse: "A precise corpus mean with no per-capsule signal is a precise answer to a question we
  don't ask. For that decision, n=35 is not 'too wide' - it is the wrong estimand."

**The conclusion is strengthened, not weakened.** The census is justified because mutation
produces a per-capsule diagnostic, so sampling leaves most of the corpus simply unlabelled -
an argument that does not depend on precision at all. The CI argument is a correct secondary
reason. The founder's SECOND argument - that we are in development and want surface area to
shake out defects - was rated the stronger of the two by Muse and endorsed by all five.

---

## Where the seats disagree, and the chair's rulings

### Mutants per capsule - a real and unforced disagreement

The motion assumed ~20 mutants per capsule (~8,000 runs). **Three seats independently rejected
that number as too high**, and none was asked to.

- Sol: **5 per capsule**. "Control cost through mutants per capsule, not capsules examined.
  Five operators across 402 provides more structural surface than twenty across 100 while
  requiring roughly one quarter of the runs."
- Muse: **5-8 per capsule**, ~2,400 runs, "1-3 hours wall time and $0. Not 20 each."
- DeepSeek accepted ~20 and the full 8,000.

**Ruling: adopt 5-8 per capsule for the first pass.** Sol's formulation is correct and it
resolves the cost objection almost entirely: breadth across capsules is worth more than depth
per capsule when the diagnostic is per-item. Depth can be added later to capsules that survive
everything; breadth cannot be retrofitted cheaply once attention moves on.

### Sequencing - the pilot before the census

Fable and Muse both want a small pilot FIRST, and Muse's self-objection is the sharpest
argument in the round:

> "If the patch runner has a systematic bug, 402 runs waste day-scale compute and contaminate
> the diagnostic before the 30-40 pilot proves the runner flips fail->pass reliably. A
> 20-capsule pilot would have caught the same class of harness bug at 1/20th cost."

**Ruling: pilot, then census, as one continuous pass.** Run the 30-40 first as a runner
shakedown, check apparatus health, then continue into the remaining ~365 without a separate
decision. Fable's trigger is adopted verbatim because it measures the right thing:
**expansion is gated on APPARATUS health, not on survival rates** - apparatus-class failures
below 10% of the pilot batch and median per-capsule wall time at or under 3 minutes. Gating on
survival would let the result decide the method.

### Q5 ranking - genuinely split, and it does not matter much

| seat | 1st | 2nd | 3rd | 4th |
|---|---|---|---|---|
| Sol | operator 30-40 | operator 402 | alternates ~10 | semantic 30-40 |
| Fable | operator 30-40 | operator 402 | alternates ~10 | semantic 30-40 |
| Gemini | operator 30-40 | operator 402 | alternates ~10 | semantic 30-40 |
| Muse | operator 402 | operator 30-40 | semantic 30-40 | alternates ~10 |
| DeepSeek | operator 402 | alternates ~10 | operator 30-40 | semantic 30-40 |

Three seats put operator-30-40 first and operator-402 second, which under the ruling above is
the same continuous pass. **4 of 5 rank LLM semantic mutants LAST or second-last.** Adopted:
semantic mutants are the lowest-priority control despite being the most realistic, because
they cost money and their marginal value is unproven.

**Fable and DeepSeek both rank hand-authored alternates ABOVE semantic mutants.** Fable's
reason is the one to record: alternates guard the OPPOSITE failure (the 35.5% too-strict
hazard) and must exist *before* any mutation-driven tightening happens, not after.

### Stopping rules - wide spread, no consensus

Expansion/alarm thresholds ranged from >5% survival (DeepSeek) to >20% (Muse, Fable). Sol
proposed a 180-capsule fallback if forced to sample. **No ruling: the census makes the
expansion trigger moot, and every seat flagged its own numbers as unmeasured priors.** What
survives is a shared alarm condition: **if operator survival exceeds ~20%, stop adding mutants
and fix the oracles or the pipeline first.**

---

## The risk every seat named, in different words

**A full-corpus weakness table, existing before the experiment set is chosen, is contamination
pressure.**

- Fable: "a full census makes the tempting post-hoc selection ('pick the strong ones')
  maximally available and invisible. Mitigation - freeze the experiment selection in writing
  before the census finishes - is a procedure, and this project knows procedures get softened
  (the 21/21-with-a-miss-in-Notes incident)."
- DeepSeek: "if the founder subconsciously prefers capsules the operator pass clears when
  choosing the 30-40, the experiment is conditioned on strength and overstates capability -
  mutation as a gate through the back door."

**Ruling: the experiment set is selected and committed to a file BEFORE the census completes,
and that commit is what any later claim cites.** This is the one procedural gate of this round
and it exists because two seats independently predicted we would fail it.

A second shared warning: **a low operator-survival rate must not be read as 'our oracles are
sound'.** Operator mutants are easy to kill. Muse and DeepSeek both flagged the false-
reassurance risk explicitly, and Sol added that five shallow mutants may be "so shallow that
broad coverage creates false reassurance".

---

## Decisions carried into the build

| # | decision | vote |
|---|---|---|
| 1 | Operator mutation covers ALL 402 capsules | 5-0 |
| 2 | 5-8 operator mutants per capsule, not 20 | Sol + Muse, chair-adopted |
| 3 | Run 30-40 first as a runner shakedown, then continue into the rest as one pass | Fable + Muse |
| 4 | Expansion is gated on APPARATUS health (<10%, median <=3 min/capsule), never on survival rate | Fable |
| 5 | LLM semantic mutants only on the 30-40, ~90-300 model calls | 5-0 |
| 6 | Hand-authored alternates rank ABOVE semantic mutants; they guard the opposite failure and must precede any tightening | Fable + DeepSeek |
| 7 | The experiment set is committed to a file BEFORE the census completes | Fable + DeepSeek, chair-elevated to a gate |
| 8 | Alarm: operator survival >20% halts further mutants; fix oracles/pipeline first | Muse + Fable |
| 9 | Report as "survival under operator panel v1"; never as oracle correctness or a STING comparison | Sol, consistent with 3A |
| 10 | A low survival rate is NOT evidence oracles are sound | Muse, DeepSeek, Sol |

## Confidence

Sol **high** on all-402 coverage and rejecting 3A's uniform-cost reasoning, **medium** on the
five-mutant cap. Fable **high** on operator-census-by-default, **medium** on trigger numbers,
"order-of-magnitude engineering judgments, not derived quantities". DeepSeek **high**, noting
the cost asymmetry "is not contested by any document in the repo". Muse **medium**, and its
reason is the most operationally useful: it has not measured pytest duration for the 115-test
capsule or contention across parallel quarters on this host.

**Chair's note.** The founder overturned a two-seat recommendation that the chair had accepted
without argument. A five-seat council then sided with the founder 5-0, and one of the original
two seats revised its own position on the record. The chair's error was not the conclusion but
the process: conceding immediately rather than putting the counter-argument to the seats. The
correction that matters for future rounds is that **the chair must argue the case, not fold to
it** - a concession is as unexamined as a defence.
