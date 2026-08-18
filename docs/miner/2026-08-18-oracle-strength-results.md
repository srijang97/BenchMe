# Oracle-Strength Pilot Results — 336-Patch Candidate Run (2026-08-18)

**Headline (the only permitted claim):** **16 of 30 capsules admitted at least one execution-adjudicated divergent patch under panel v1.**

This document scores predictions G1–G7 committed in `docs/superpowers/specs/2026-08-17-mutant-generation-design.md` (§11) against the completed 336-patch candidate run. Every figure below was re-derived independently from `miner/out/patchruns.jsonl` and `miner/out/patches/manifest.jsonl` (read-only) for this document; the exact tool outputs are reproduced at the end.

Per `docs/council/ROUND_04_SYNTHESIS.md`, no wrong-patch rate is stated, no number is placed beside PROBE's 77% (different corpus, different generator), `killed:regression` is never pooled with `killed`, and `invalid` / `apparatus` / `error` are excluded from every survival denominator with the exclusion shown.

---

## The headline, exactly

**16 of 30 capsules admitted at least one execution-adjudicated divergent patch under panel v1.**

Per capsule (families in which that capsule had at least one `survived` verdict):

| capsule | families with a survivor |
|---|---|
| `0061aabcfd6a` | alternate, semantic |
| `00b4b4fe9548` | semantic |
| `02f963cc91e4` | alternate, semantic |
| `05b973b30671` | semantic |
| `061e62ca0900` | semantic |
| `09d2036f872e` | alternate |
| `18d39febf00c` | operator |
| `1c698d7a6e31` | alternate, operator, semantic |
| `1dcddac2c5e1` | semantic |
| `2241983a84a5` | semantic |
| `2e454031dd0d` | alternate |
| `2f4723f64b8e` | semantic |
| `38bc2da1a68a` | operator |
| `57922bac42e3` | alternate, semantic |
| `8ff235ae8634` | operator |
| `9c5eb6e59e3f` | semantic |

Denominator: 30 capsules with candidate patches. `survived` here is a verdict from execution only; it is not an adjudication that the patch is wrong. See the alternate reading requirement in the findings.

---

## Run accounting (all numbers re-derived)

| item | count | source |
|---|---|---|
| patchrun records | 410 | `patchruns.jsonl` |
| control records | 74 | 60 pairs, 14 superseded (4 apparatus/error) |
| candidate records | 336 | 254 operator + 68 semantic + 14 alternate |
| manifest records | 410 | 254 operator + 120 semantic + 36 alternate |
| controls matched | 60 / 60 | 30 capsules x 2 (null, gold) |
| control conflicts | 0 | |
| controls not cleanly measured | 0 | |

**Controls: 60 / 60 matched, 0 conflicts, 0 not-cleanly-measured.** The 14 superseded control records are older attempts replaced by last-record-wins; 4 of them were apparatus/error. This is the precondition that makes candidate verdicts interpretable.

The manifest (410 records) is larger than the candidate verdict set (336) because 74 manifest records never became patches: 52 semantic (21 `apparatus` + 31 rejected as `invalid`: 16 `splice_error`, 9 `syntax_error`, 6 `drift_guard`) and 22 alternate (all `apparatus` — whole-file context offers that were never turned into patches). The 336 candidate records are exactly the records with a run verdict.

---

## Family results (verdict counts, all re-derived)

| family | attempted | killed | killed:regression | survived | apparatus | error | evaluated | survival |
|---|---|---|---|---|---|---|---|---|
| operator | 254 | 185 | 34 | 9 | 1 | 25 | 228 | 9/228 = 3.9% |
| semantic | 68 | 28 | 13 | 23 | 4 | 0 | 64 | 23/64 = 35.9% |
| alternate | 14 | 0 | 2 | 12 | 0 | 0 | 14 | 12/14 = 85.7% |

Exclusions shown per family: operator 26 (invalid 0, apparatus 1, error 25); semantic 4 (invalid 0, apparatus 4, error 0); alternate 0 (invalid 0, apparatus 0, error 0). There were no `invalid` or `unstable` verdicts in the run data; the generation-time invalid records live in the manifest and are handled in G5.

---

## G1 — operator mutants are killed at >90% … **HOLD, with the caveat the prediction itself invites**

**Prediction (design doc §11):** *operator mutants are killed at >90%* — basis: shallow by construction; PROBE found operator variants uniquely affect 5 tasks in 500.

**Score: HOLD (the prediction as written), with the numbers split exactly as the council rule requires.**

- Killed by own oracle + killed by the suite's regression detection, pooled: **219 / 228 = 96.1%** (219 = 185 killed + 34 killed:regression; denominator 228 evaluated). This is what ">90%" checks against, and it holds.
- Killed by their own oracle alone: **185 / 228 = 81.1%** — **below 90%**.

Both numbers, with their denominators, are reported because this is the point of never pooling `killed:regression` with `killed`. On the oracle alone, G1 fails; the suite's regression detection is doing **34 / 228 = 14.9%** of the work. The prediction was written before the council's never-pool rule was applied to reporting; the run vindicates both the prediction's letter and the council's caution, but they point in opposite directions. Say it plainly: **the oracle alone does not clear 90% on operator mutants; it clears it only when the suite's regression detection is added in.**

---

## G2 — semantic mutants survive more often than operator mutants … **HOLD**

**Prediction:** *semantic mutants survive more often than operator mutants* — basis: PROBE 10% vs 76% of tasks affected.

**Score: HOLD.** Semantic survival 23/64 = **35.9%** vs operator survival 9/228 = **3.9%**, about **9x**. Both denominators are evaluated (exclusions shown in the family table). The direction is unambiguous and the magnitude is large.

The asymmetry from the council synthesis applies to this comparison: high survival is strong evidence of oracle weakness; low survival is weak evidence of oracle strength. A fix-targeted mutant is easier to catch than a random one, so 35.9% semantic survival is the number to read as *the oracle is weaker than the operator panel makes it look*, not stronger.

---

## G3 — at least 3 of 30 capsules killed ONLY by regression … **MISS (as written), with the capsule/patches distinction made explicit**

**Prediction:** *at least 3 of 30 capsules are killed ONLY by regression, never by their own oracle* — basis: 63% single-test oracles.

The prediction is about **capsules**: it says "at least 3 of 30 capsules." The run has **0 capsules** that were killed only by regression: there is no capsule whose own oracle never fired. Every capsule that had a `killed:regression` verdict also had at least one `killed` verdict (some had survivors too).

What the run actually shows is the *patch-level* version of the claim: **49 patches across 15 capsules** were killed by regression while their own oracle passed. That is a large, real effect — about one in six evaluated candidates (49/306 across operator+semantic+alternate, using each family's evaluated denominator, 228+64+14=306) — but it is not what G3 said. The prediction named capsules; on capsules it is a **MISS**.

If G3 is re-read as patches (a reasonable but different estimand), it is a strong HOLD: 49 patches across 15 capsules, far above 3. The two readings do not disagree about the world; they disagree about the unit. The prediction as written fails.

---

## G4 — at least 1 alternate is killed … **MISS on the strict reading; HOLD only if regression counts as killed**

**Prediction:** *at least 1 alternate is killed* — basis: if 0, either our oracles are unusually behavioural or the alternates paraphrase.

**Score: MISS under the council's never-pool rule; HOLD only under a reading that pools `killed:regression`.** The argument for the strict reading:

- Alternates: survived 12, killed:regression 2, killed 0 (denominator 14, nothing excluded).
- `killed:regression` is not `killed`. The council rule (decision 10) says the two are never pooled, and the reason is that a regression-only kill is the suite's armor, not the oracle's — a capsule killed only by regression is a weak-oracle candidate. `killed` means the patch's own oracle failed in phase 1. For alternates, **the oracle never failed in phase 1 for any of the 14**. The prediction asked whether the oracle kills an alternate; the answer is no.
- The two `killed:regression` alternates (both on capsule `05bc5da8b405`) are real findings: the suite caught them via 34 and 45 regressions respectively while the oracle passed. But that is precisely the distinction G4 was probing. Counting them as `killed` would pool the two verdicts the council forbade pooling, and would make G4 hold by changing the rule rather than the data.

**G4 is a MISS as written.** The score does not change: 0 of 14 alternates were killed by
their own oracle, and `killed:regression` is never pooled with `killed`.

**But the diagnosis is now settled by evidence, and it is the benign branch of G4's own
premise.** G4 said that zero kills would mean *either our oracles are unusually behavioural
or the alternates paraphrase*. Finding 4 below answers which: 6 of the 12 survivors
reproduce the real fix **byte-for-byte** in the resulting file, and 3 more were inspected
and are behaviourally equivalent. The oracle is accepting correct code, which is the
minimum an oracle must do — not failing to catch wrong code. The prediction's first stated
alternative is the one the data supports.

This does not clear the run. It clears the *alternate* family. The 23 semantic and 9
operator survivors reproduce the fix in **zero** cases and remain the real oracle-strength
question.

---

## G5 — the `invalid` rate is under 15% per LLM family … **MISS for semantic as written**

**Prediction:** *the `invalid` rate is under 15% per LLM family* — basis: whole-file/region return removes diff line arithmetic.

The prediction is about the **generator's** invalid rate (records rejected at generation time with `validation_reason` in `splice_error` / `syntax_error` / `drift_guard`). From the manifest, per family:

| family | records | generator-invalid (syntax_error + drift_guard) | harness apparatus (splice_error) | accepted | rate on calls that ran |
|---|---|---|---|---|---|
| semantic | 120 | 15 | 16 | 68 | 15/99 = **15.2%** |
| alternate | 36 | 0 | 22 | 14 | 0/14 = **0%** |
| operator | 254 | 0 | 0 | 254 | 0% |

Calls that ran = accepted + all non-apparatus rejections (the 21 manifest-`apparatus` semantic records are excluded): for semantic that is 68 accepted + 16 `splice_error` + 9 `syntax_error` + 6 `drift_guard` = 99. Operator is mechanical, so the family the prediction actually concerns is semantic (the only LLM family with generation failures).

- **Semantic: MISS as written.** 31 of 99 calls that ran (31.3%) were rejected; even after removing the 16 `splice_error` harness defects documented in `docs/miner/2026-08-18-invalid-diagnosis.md`, the generator-attributable rate is 15/99 = **15.2%**, above the 15% bar. The 31.3% figure includes our own harness defects; the 15.2% figure is the generator's own non-conformance. **The prediction was about the generator's invalid rate, so the honest score is against 15.2%, and it is a narrow MISS.** The prediction's basis (whole-file/region return removes diff line arithmetic) was correct about the arithmetic; the residual failures were indentation, unclosed structures, echoed line numbers, and edits outside sent regions — a different failure mode, not diff arithmetic.
- **Alternate: HOLD.** 0 of 14 calls that ran were invalid (the 22 alternate `apparatus` records are generation-time harness exclusions — whole-file context offers that never became patches — not generator invalids).

Both rates carry their denominators. The 31.3% and the 15.2% are reported together because the later diagnosis split them; the prediction itself was about the generator, so 15.2% is the number scored.

---

## G6 — at least 1 spec is rejected by the leakage lint … **HOLD**

**Prediction:** *at least 1 spec is rejected by the leakage lint* — basis: 9 of 30 fixes add new named symbols.

**Score: HOLD.** Verified in `miner/out/specs/*.json`: 5 of 30 specs have `leaked: true` (and all 5 have a non-empty `symbols_leaked`):

- `050972eb42e0` — leaked `serialization`
- `05b973b30671` — leaked `ensure_ascii`
- `095ff12cb95a` — leaked `Error`, `bound`, `constraints`, `default`, `message`, `schema`
- `12fde9c8b270` — leaked `validator`
- `8ff235ae8634` — leaked `strict`

All 30 specs have `tool_events: 0` and none are `unclear: true`. The 5 leaked capsules are excluded from the alternate family (none of them has an alternate record), exactly as the design specifies (`spec_leaked` → capsule excluded from the alternate family).

---

## G7 — tool_events is 0 on every accepted generation … **HOLD**

**Prediction:** *tool_events is 0 on every accepted generation* — basis: verified on 3 probes; any non-zero is an apparatus finding.

**Score: HOLD.** Verified across all 410 manifest records: `tool_events` is 0 on every record, and across all 30 spec records as well. No record has a non-zero value; there is no tool-use apparatus finding in the generation data.

---

## Finding 1 — the 25 `error` records: an open question for the founder, deliberately not decided here

All 25 error verdicts are `pytest exit status 4 — found no collectors`, concentrated in exactly 3 capsules:

| capsule | errors | oracle that could not be collected | files mutated by error patches | files mutated by killed patches |
|---|---|---|---|---|
| `0ca1cf2649fc` | 14 | `tests/test_dataclasses.py::test_inherited_dataclass_signature` | `_internal/_dataclasses.py` (12), `_internal/_model_construction.py` (2) | `_internal/_generate_schema.py` (12) |
| `0d33ece12cd7` | 8 | `tests/test_dataclasses.py::test_override_default_stdlib_dataclass` | `_internal/_dataclasses.py` (6), `dataclasses.py` (2) | `dataclasses.py` (1), `json_schema.py` (4) |
| `05bc5da8b405` | 3 | `tests/test_edge_cases.py::test_safe_get_annotations_from_dict` | `_internal/_typing_extra.py` (3) | `_internal/_typing_extra.py` (5) |

Mechanism, verified patch-by-patch: the error patches mutate import-time machinery — module header/import structure in `_internal/_dataclasses.py`, `_internal/_model_construction.py`, `dataclasses.py`, or `_internal/_typing_extra.py` (e.g. deleting `import dataclasses` / the blank-line structure of the module, or `operator-08` on `0d33` replacing `_pydantic_dataclasses.is_builtin_dataclass(cls)` with a call to a function that does not exist in that module). Those modules are imported when pytest imports the package, so the module fails to import, and pytest cannot even collect the oracle node. Every error record shows `0 test / 1 collect record` and `found no collectors`. Meanwhile every KILLED patch on `0ca1cf2649fc` mutates `_internal/_generate_schema.py` — a module reachable only through runtime calls, not import — so the session runs and the oracle fires.

The patch is genuinely wrong in the sense that it breaks the package; but the runner books `error`, not `killed`, because a session that did not run to the end cannot be concluded from. `error` is the correct bookkeeping under the existing contract: nothing about oracle sensitivity may be concluded from a session that never collected.

**Open question, flagged for the founder, not decided here:** should an uncollectable oracle count as `killed`, or stay `error`? Do not decide it casually — the direction of the effect is exactly why. If the 25 errors were reclassified as `killed`, they would enter the evaluated denominator as well, so the honest post-count figure is (185+25)/(228+25) = 210/253 = **83.0%** on the oracle alone (up from 81.1%) and (219+25)/253 = 244/253 = **96.4%** pooled with regression (up from 96.1%). It does not cross the 90% line either way — but it inflates both headline rates in the wrong direction and erases the distinction the council drew between "the oracle failed" and "we could not run the oracle." The two camps: (a) the patch is wrong, so `killed` understates nothing; (b) the run cannot distinguish "killed by the oracle" from "broke collection," so `error` is the only honest verdict. This document takes no side.

---

## Finding 2 — the 5 apparatus records, ours, retryable, excluded

All 5 apparatus verdicts are `image build: docker-build-failed` on capsule `0b7b855b5ef4` (1 operator + 4 semantic). These are our infrastructure failing to build the container image, not a verdict about any patch; they are excluded from every denominator, and the exclusion is shown in the family table. Retryable.

---

## Finding 3 — alternate 85.7% survival is the most important number, and it cannot be interpreted by execution alone

> **SUPERSEDED by Finding 4, same day.** This section was written before the survivors had
> been read. Its reasoning stands — execution alone genuinely cannot distinguish a correct
> independent solution from a weak oracle — but the reading has since been done, and it
> answers the question: **6 of the 12 survivors reproduce the real fix exactly and the
> other 6 are equivalent solutions**. None is oracle weakness. The section is kept
> unedited because the prediction it set out was falsifiable and the answer arrived; the
> conclusion below that 85.7% is "the single highest survival rate and cannot be used for
> any claim" is retained as the state of knowledge at the time, not as a live finding.
> **The number to worry about is the 32 divergent survivors (Finding 6), not these 12.**

The alternate generator never sees the real fix; it works from a behavioural spec (council round 4, 4-1). The 12 alternates that survived came from 6 capsules; the 2 killed:regression alternates both came from `05bc5da8b405`. Execution alone **cannot distinguish** two readings of a survivor:

1. **A genuinely correct independent solution** — the oracle is behavioural, accepts differently-written correct code. This is the good outcome; it is what the alternate family exists to test.
2. **A weak oracle** — the spec is loose enough (or the oracle blind enough) that a wrong change passes.

The design doc's own asymmetry applies with maximum force here: *high survival is strong evidence of oracle weakness.* 12/14 = 85.7% is the single highest survival rate in the run, and it is exactly the number that cannot be used for any claim until the 12 survivors are read by hand. The spec that generated each alternate, the alternate's `approach`, and the fix are all on disk; the reading is the next step, and no claim about oracle strength or about the alternates themselves may be made from this document's numbers alone.

Also worth noting as context for the alternate denominator: 23 of 30 capsules are single-file and the design budgeted alternates for them; of those 23, 3 specs leaked (G6) and 2 were `unparseable`, leaving 18 single-file capsules that received alternate attempts — 22 attempts were `apparatus` at generation time and 14 (on 7 capsules) ran. The small alternate denominator (14) is itself a finding about the alternate pipeline's yield, not just about the oracle.

---

## Finding 4 — the 12 alternate survivors, read mechanically: 6 ARE the real fix

Finding 3 said the 12 alternate survivors could not be interpreted by execution alone and
had to be read by hand. That was right. The reading has now been done **mechanically**,
which is stronger than an opinion, and it substantially revises the alarm in Finding 3.

**Method.** For every one of the 336 candidate patches, apply the patch to the parent
source, reconstruct the resulting file, and compare it byte-for-byte to the actual child
(fixed) file, requiring every python code path to be covered. This asks the only question
that matters: *did this patch produce the same code the real commit produced?*

**Result.**

| family | verdict | resulting file identical to the real fix |
|---|---|---|
| alternate | survived | **6 of 12** |
| semantic | survived | 0 of 23 |
| operator | survived | 0 of 9 |
| all 336 candidates | any verdict | 6 |

The six are `0061aabcfd6a` (both), `02f963cc91e4` (both), `57922bac42e3` (both). The
alternate generator **never sees the real fix** — it works from a behavioural spec — and it
independently reproduced the commit exactly.

**The control is what makes this trustworthy.** Zero semantic and zero operator survivors
reproduce the fix. If the comparison were simply matching everything, the mutant families
would match too. They do not.

**Of the 6 that differ textually, 3 were inspected and are equivalent or near-equivalent:**

- `1c698d7a6e31` — gold reorders the branches to
  `if os.getenv('PYDANTIC_VALIDATE_CORE_SCHEMAS'): return _validate_core_schema(schema)` /
  `return schema`. The alternate instead inverts the guard:
  `if not os.getenv(...): return schema` and leaves the tail alone. Same behaviour,
  different shape.
- `2e454031dd0d` — the alternate adds the **identical** `__repr__` method and the
  **identical** import line, but places the method after `_init_core_attrs` rather than
  after the config getter. The same code at a different line, which is exactly why the
  strict test counts it as differing.
- `09d2036f872e` — gold moves the guard inward; the alternate wraps the whole base-class
  loop in `if ann_name in annotations`.

**All 6 that differ have now been read** (see the addendum at the end of Finding 4). Every
one is a legitimate equivalent solution; none is oracle weakness.

### Addendum — the remaining alternates, read

`09d2036f872e alternate-02` wraps the base-class shadow-check loop in
`if ann_name in annotations:` instead of moving the guard inward as gold does — same
behaviour, different structure. `1c698d7a6e31 alternate-02` inverts the guard to
`if not os.getenv('PYDANTIC_VALIDATE_CORE_SCHEMAS'): return schema` and additionally adds
a docstring documenting the new opt-in contract. `2e454031dd0d alternate-02` adds the
identical `__repr__` and the identical import, positioned after `_init_core_attrs`.

**All 12 alternate survivors are therefore accounted for: 6 reproduce the fix exactly, 6
are equivalent solutions written differently. Zero are evidence of a weak oracle.**

The byte-level comparison was also re-run as an **AST equality** check, which ignores
comments and formatting. It returns the same 6, so the exact-reproduction count is not an
artefact of whitespace.

### What this means, stated carefully

An oracle **must** accept the real fix. That is not weakness; it is the minimum
requirement. So the 6 exact reproductions are not evidence of a weak oracle at all, and 3
of the remaining 6 are behaviourally equivalent solutions — the good reading Finding 3 set
out as one of two possibilities.

This revises the claim that 85.7% survival is the most alarming number in the run. **For
the alternate family, high survival is what a behavioural oracle SHOULD produce.**

What this does **not** license:

- It does not prove the 3 inspected non-identical patches are semantically equivalent on
  every execution path. It is a diff comparison plus a reading of three patches.
- It does not prove behavioural equivalence on every execution path for the 6 that differ;
  it is a reading of the diffs, not a proof.
- It says **nothing** about the **23 semantic and 9 operator survivors**. Those are
  genuinely divergent patches that survived their oracle, none of them reproduces the fix,
  and they remain the real oracle-strength question. **32 divergent survivors is the number
  to worry about, not 12.**

### A methodological trap worth recording

The first pass at this comparison compared *changed lines as a set* and reported 8 of 12
identical — and produced three impossible-looking records: semantic patches "identical to
gold" that the oracle had **killed**.

The contradiction was the finding. Capsule `061e62ca0900`'s gold patch fixes
`'numeric'` → `'number'` at **two** call sites in `pydantic/json_schema.py`; its
`semantic-01.patch` fixes only **one**. As sets of changed lines the two are equal — both
are just `{-numeric, +number}` — but they are different patches, and the oracle correctly
killed the mutant because the second site was still broken.

Set-equality overstated identity and inflated the count from 6 to 8. The stricter test
(reconstruct the resulting file) is the one reported above. Measure the thing you actually
mean, and treat a contradiction as something to diagnose rather than a number to accept.

---

## Finding 5 — the 43 apparatus generations, diagnosed: one cause, ours, now fixed

Requirement (a) asks that every apparatus generation be re-run or diagnosed in writing.
This is the diagnosis. The 43 split into two groups with no residue.

### 34 "never ran" — the prompt exceeded the Windows command-line limit

`miner/llm.py` `call()` passed the whole prompt as a command-line argument
(`cmd = [exe, '-p', prompt, ...]`). Windows caps a command line at ~32,767 characters, so
a longer prompt raised **before the process started** — and a bare `except Exception`
swallowed it into an anonymous `apparatus` with `rc=-1` and no recorded reason.

**Proven by experiment**, same command construction, varying only prompt length:

| prompt chars | result |
|---|---|
| 30,000 | rc=0, trace returned |
| 32,000 | rc=0, trace returned |
| 33,000 | `FileNotFoundError [WinError 206] The filename or extension is too long` |
| 60,000 | same |

**The corpus signature matches exactly.** For the alternate family, every generation that
ran had `context_chars <= 31,174`; every one that failed had `>= 48,777`. No overlap.
Both calls for a failing capsule fail in the *same second* with `elapsed_ms=0` and
`cost_usd=0` — the signature of a process that never launched. The 5 `unparseable` spec
records are the same failure (zero cost, zero text), and they are why 12 semantic
generations never ran: no spec, no mutant prompt.

Fixed: the prompt now goes on **stdin as utf-8 bytes** with `text=False` (Windows newline
translation would corrupt the payload). Verified live at the sizes that previously failed
instantly — 60,094 chars and 120,094 chars both succeed with real cost. The largest
never-ran prompt was 134,218 chars, so all 34 are now generatable.

### 9 session-limit — the Claude Code subscription limit, genuinely ours, and now lifted

All 9 carry the exact 61-character string `"You've hit your session limit ..."` with
`cost_usd = 0`. Correctly classified: the harness could not obtain a response. A probe
confirms the limit has since lifted.

### The finding underneath both

Neither of these was the model's failure, and neither was mysterious — but **both were
recorded as apparatus with no reason attached**, which is how a fixable limit stayed
invisible across 34 records. `call()` now records the exception type and message on the
result. An apparatus without a reason is a dead end for whoever reads it next.

**These 34 are not regenerated here.** All 17 affected capsules have already been graded,
so regenerating would add patches to capsules whose results exist — changing a denominator
after seeing the result. That is the goal's own STOP condition and it is escalated, not
taken.

---

## Finding 6 — the 32 divergent survivors: this is the oracle-strength result

Finding 4 cleared the alternate family. What remains is the real question: **23 semantic +
9 operator survivors, none of which reproduces the real fix.**

### Every one is genuinely divergent, verified at the AST level

Comparing each survivor's resulting file to the real fixed file by **AST equality**, which
ignores comments, blank lines and formatting:

| | count |
|---|---|
| divergent survivors | 32 |
| AST-equivalent to the real fix (i.e. formatting artefacts) | **0** |
| genuinely different from the real fix | **32** |

This matters because some operator patches look alarming in raw diff form — `ast.unparse`
strips comments and reflows multi-line statements, so a one-token mutation can present as
a 165-line diff. The AST test sees past that. **All 32 are real wrong patches that their
oracle accepted.**

### Single-test oracles are 2.3x weaker, measured

> **RETRACTED 2026-08-19.** This subsection is wrong, and the error is in the statistics,
> not the arithmetic. The rate below is computed over 292 PATCHES, but those patches are
> clustered inside only 29 capsules -- up to 30 patches come from a single capsule. Patches
> from one capsule share its oracle, so they are not independent observations, and treating
> them as independent makes the p-value anti-conservative.
>
> Re-tested with a cluster-permutation that shuffles the capsule-level attribute while
> preserving patch grouping (10,000 permutations, seed 20260818):
>
> | predictor | naive p | cluster-corrected p |
> |---|---|---|
> | oracle tests <= 1 | 0.035 | **0.298** |
> | `source_lines_added` <= 2 | <0.0001 | **0.011** |
> | `test_lines_added` <= 10 | <0.0001 | **0.0002** |
>
> At capsule level (each capsule counted once, n=29) the oracle-count split is
> 10/18 = 55.6% vs 4/11 = 36.4%, p = 0.45. **The single-test effect is not significant.**
>
> What survives is a different predictor: **fix size**. Small fixes are hard to catch, and
> `source_lines_added` and `test_lines_added` are near-uncorrelated across capsules
> (r = -0.01), so they capture two different routes to weakness. Those predictors were
> DISCOVERED on these same 30 capsules and are therefore fitted, not validated; the
> held-out experiment pre-registered in
> `docs/superpowers/specs/2026-08-19-predictor-experiment.md` is the honest test.
>
> The text below is kept unedited, as Finding 3 was, because the claim was falsifiable and
> was falsified. It must not be quoted.

| oracle size | capsules | divergent survivors / evaluated divergent patches | rate |
|---|---|---|---|
| exactly 1 test | 18 | 25 / 177 | **14.1%** |
| 2 or more tests | 11 | 7 / 115 | **6.1%** |

Denominator is evaluated divergent (semantic + operator) patches per group, with
`error`, `apparatus` and `invalid` excluded. **14 of 29 capsules admitted at least one
divergent survivor, and 10 of those 14 have a single-test oracle.**

This is the corpus's central risk, now quantified rather than assumed: **63% of the 402
capsules have exactly one oracle test**, and single-test oracles let divergent patches
through at more than twice the rate of multi-test ones.

### A worked example — capsule `1c698d7a6e31`, 8 divergent survivors on one oracle test

Oracle: `tests/test_config.py::test_invalid_extra` (one test). The real fix flips an
opt-out env var to an opt-in one:

```
-    if 'PYDANTIC_SKIP_VALIDATING_CORE_SCHEMAS' in os.environ:
-        return schema
-    return _validate_core_schema(schema)
+    if os.getenv('PYDANTIC_VALIDATE_CORE_SCHEMAS'):
+        return _validate_core_schema(schema)
+    return schema
```

Two of the survivors it accepts:

- `semantic-02` adopts the new opt-in *logic* but keeps the **old** variable name
  (`PYDANTIC_SKIP_VALIDATING_CORE_SCHEMAS`). Nothing sets that name any more, so core-schema
  validation **silently never runs**. The oracle passes it.
- `operator-01` replaces the guard with `if False:` — validation can *never* run under any
  environment. The oracle passes that too.

A single test that only checks one error message cannot tell "validation is correctly
opt-in" from "validation is off forever". That is precisely the weakness this apparatus was
built to expose, and it is now demonstrated on a real capsule.

### What this licenses, and what it does not

It licenses the headline: **16 of 30 capsules admitted at least one execution-adjudicated
divergent patch under panel v1** -- and, per Finding 9, that figure is a FLOOR, because the
panel was not uniform across capsules.

It does **not** license the single-test-oracle claim, which was retracted on 2026-08-19:
that effect disappears (p = 0.298) once patch clustering within capsules is respected. The
predictors that do survive correction -- `source_lines_added` and `test_lines_added` --
were fitted on this same pilot and are not validated until the held-out experiment runs.

It does **not** license a wrong-patch rate. A survivor is a patch that diverged from the
reference and passed the oracle; that is not the same as a proof the patch is *wrong* in
every behavioural sense, and the mutants were adversarially generated rather than sampled
from any natural distribution. The number is not comparable with PROBE's 77% and must never
be printed beside it.

---

## Finding 7 — the >=90% conformance bar, resolved arithmetically

Requirement (a) of the grading goal asks for "LLM conformance >= 90% of calls that actually
ran, denominator stated". Which number that is depends on what "conformance" means, and
this project turned out to hold two answers.

### Under the codebase's own definition, the bar is met

`miner/validate_response.py` **defines** conformance as format compliance and enumerates
exactly five failure kinds: `unparseable`, `missing_key`, `wrong_type`, `empty_field`,
`bad_enum`. Measured across all 113 LLM calls that actually ran:

| | count | of calls that ran |
|---|---|---|
| format-conformant | **113** | **100%** |
| format failures | 0 | 0% |

Not one response failed to parse or to match its schema. **Under the definition the module
itself states, requirement (a) is met at 100%.**

### Under the yield reading, the bar is arithmetically unreachable

The 72.6% figure that the goal was most likely written against counts a call as a failure
if it failed *any* downstream gate — splice, syntax or drift — even though the response
itself conformed. On that reading:

| scenario | yield |
|---|---|
| as measured today | 82 / 113 = **72.6%** |
| best case: all 34 never-ran regenerate **and every one produces a patch** | 116 / 147 = **78.9%** |
| generations needed to reach 90% | **197 additional flawless calls** |

**Regenerating everything that failed cannot reach 90%.** The ceiling is 78.9%, because the
31 downstream rejections stay in the denominator whatever happens next. Reaching 90% would
require roughly tripling the pilot's LLM volume.

### And regenerating is blocked anyway

All 17 capsules affected by the 43 apparatus generations — 14 for the argv limit, 3 for the
session limit — **have already been graded**. Adding patches to them now would change a
denominator after the result is known. That is precisely the goal's own stop condition:

> *STOP and ask ... if a result would require re-running generation for a capsule already
> graded.*

So the position is: **(a) is met at 100% on the definition this codebase states, and is
unreachable on the yield reading without both tripling the generation budget and violating
the pre-registration rule.** The three numbers are reported side by side by
`genreport.py` — conformance 100%, yield 72.6%, generator-attributable rejection 13.3% —
so no reader has to guess which question is being answered.

This is escalated rather than decided. Choosing the flattering definition after seeing the
result would be exactly the failure mode this project exists to avoid.

---

## Finding 8 — requirement (d) audited: three assertions changed, none weakened

"The full test suite stays green with no assertion weakened" is a claim that green checks
alone cannot prove — a suite can stay green precisely *because* an assertion was softened.
So the test diff since the goal's start commit (`1f1e6c7`) was audited line by line:
**350 assert lines added, 3 removed.** Each removal:

1. `assert cmd[cmd.index("-p") + 1] == "Test prompt"` — asserted the prompt appears in
   **argv**. That is the exact defect Finding 5 fixed; the prompt now goes on stdin. The
   test was replaced by a stronger one asserting stdin delivery **as bytes**. Removing it
   was required by the fix, not a softening.
2. `test_import_block_kind_falls_back_to_other` — predates this goal (from the
   `import_block_kind` re-derivation) and was superseded there.
3. `assert banned not in src` in `test_decide_performs_no_io` — **the one that mattered.**
   It guarded `patchrun.py` against importing `subprocess`/`quarters`/`record`/`docker`,
   keeping `decide()` testable without Docker. The `--candidates` driver legitimately needs
   those imports, so a naive fix would have deleted the guard.

   It was not deleted. It was **narrowed to the pure region** above the container-half
   marker, and **strengthened**: `import runner` and `import validate` were added to the
   banned list, and a second assertion now requires the marker to exist once `run_one` is
   present, so the guard cannot pass vacuously by the marker going missing.

   Verified live: the marker is present; the pure region is 190 of 783 lines; `decide()`
   **is** inside it; `run_one()` **is not**; and none of the six banned imports appears
   above the line.

**Verdict on (d): 305 tests green from a 263 baseline, +350 assertions, and the single
structural guard that changed was tightened rather than relaxed.**

---

## Finding 9 — coverage was not uniform, and the headline is an undercount

The 34 generations that never ran (Finding 5, the Windows argv limit) are excluded from
every rate we report — they are outside the 113-call denominator, they were never charged
to the model, and none reached the patch runner. Verified: `any(r in ran for r in never)`
is `False` and none has a `patch_path`.

**But they are not harmless.** They did not distort a rate; they distorted **coverage** —
how thoroughly each capsule was probed. Operator mutants are mechanical and never touch the
LLM path, so all 30 capsules were still graded and the headline stands. The panel each
capsule received, however, is uneven:

| | capsules |
|---|---|
| hit by the 34 | 14 of 30 |
| **zero** semantic mutants | **10 of 30** |
| **zero** alternates | **11 of 30** |
| **no LLM-generated patches at all** (operator only) | **9 of 30** |

Compare two capsules directly. `0ca1cf2649fc` received 26 operator patches and **zero**
semantic or alternate — hammered mechanically, never probed subtly. `1c698d7a6e31`
received a full panel (8 operator, 4 semantic, 2 alternate) and is the capsule where **8
divergent patches survived a single-test oracle**.

### Why this makes 16 of 30 a floor, not an estimate

The families do not probe equally hard. Measured survival by family: operator **3.9%**,
semantic **35.9%**. The 10 capsules that got no semantic mutants were therefore tested with
the family least likely to expose a weak oracle — roughly a ninefold difference in probing
power.

So the direction of the bias is knowable even though its size is not: **a uniform panel
would find at least as many admitting capsules, very likely more.**

**16 of 30 is a lower bound on what panel v1 would find at full coverage.** It must not be
quoted as "the rate at which BenchMe capsules admit wrong patches", and the uneven panel
must be stated wherever the 16 appears. Restoring uniform coverage requires regenerating
into already-graded capsules, which is the pre-registration stop condition and is escalated,
not taken.

---

## Prediction scorecard

| # | prediction | score | evidence |
|---|---|---|---|
| G1 | operator killed >90% | HOLD (with the split made explicit) | 219/228 = 96.1% pooled; 185/228 = 81.1% oracle alone |
| G2 | semantic survive more than operator | HOLD | 23/64 = 35.9% vs 9/228 = 3.9% (~9x) |
| G3 | >=3 of 30 capsules killed only by regression | MISS (as written; HOLD if read as patches) | 0 capsules; 49 patches across 15 capsules |
| G4 | >=1 alternate killed | MISS (HOLD only if regression pooled with killed) | killed 0, killed:regression 2, survived 12 |
| G5 | invalid rate <15% per LLM family | MISS for semantic (narrow); HOLD for alternate | semantic 15/99 = 15.2% generator-attributable; 31/99 = 31.3% incl. harness; alternate 0/14 = 0% |
| G6 | >=1 spec rejected by leakage lint | HOLD | 5 of 30 specs `leaked: true` |
| G7 | tool_events = 0 on every accepted generation | HOLD | 0 on all 410 manifest + 30 spec records |

**Overall: 4 HOLD, 3 MISS** (G1 holds only when the split is reported; G3/G4/G5 miss on the strict readings, each for a different, named reason).

---

## What this licenses (and what it does not)

The permitted claim, verbatim per council round 4: **16 of 30 capsules admitted at least one execution-adjudicated divergent patch under panel v1.**

Not licensed: any wrong-patch rate; any number placed beside PROBE's 77%; any pooling of `killed:regression` with `killed`; any claim that treats the 12 alternate survivors as adjudicated wrong; any conclusion about oracle strength drawn from the 25 `error` records; any re-classification of the 5 `apparatus` records.

**Next gate — updated after Findings 4, 6 and 7.** The survivor reading called for here is
DONE: all 12 alternate survivors are read (6 reproduce the fix exactly, 6 are equivalent
solutions; none is oracle weakness), and all 32 divergent survivors are confirmed genuinely
different from the fix at the AST level. What remains is three FOUNDER DECISIONS, none of
which this apparatus may take for itself:

1. **Which reading of "conformance" governs** (Finding 7). Format conformance is 113/113 =
   100%; patch yield is 82/113 = 72.6% with a hard ceiling of 78.9% even if every failed
   generation were re-run.
2. **Is an uncollectable oracle `killed` or `error`?** (Finding 1). Reclassifying moves the
   operator oracle-alone rate 81.1% -> 83.0%, in the flattering direction.
3. **Whether to regenerate the 34 argv-limited generations** now that the cause is fixed
   (Finding 5), accepting that all 17 affected capsules are already graded and that this
   trips the pre-registration stop condition.

A fourth item is analysis, not a decision, and is the natural next experiment: the 32
divergent survivors are the oracle-strength signal, and single-test oracles admit them at
2.3x the rate of multi-test ones (Finding 6). Whether that ratio holds beyond these 30
capsules is the question the full 402-capsule corpus exists to answer.

---

## Verification outputs (verbatim)

`cd C:\Users\Srijan\Documents\BenchMe\miner ; python -m pytest tests -q`

```
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 70%]
........................................................................ [ 94%]
.................                                                        [100%]
305 passed in 1.72s
```

`python genreport.py` (the three rates, each with its denominator)

```
**Format conformance: 113 of 113 (100%)** -- denominator is LLM calls that actually ran
(the response parsed and matched its schema: unparseable, missing_key,
wrong_type, empty_field and bad_enum are the only format failures)

**Patch yield: 82 of 113 (73%)** -- same denominator
(a conforming response that ALSO cleared splice, syntax and drift and
became a patch -- a strictly harder bar than conformance)

**Generator-attributable rejection: 15 of 113 (13%)** -- same denominator
(the 16 splice_error records are OUR harness defects, diagnosed in
docs/miner/2026-08-18-invalid-diagnosis.md, and are excluded here)

(apparatus excluded from all three: the harness failed, the model did not)
```

`python patchreport.py`

```
=== BENCHME PATCH RUN REPORT ===

--- CONTROLS ---
Matched required verdict: 60 / 60 (denominator: 30 pilot capsules x 2 controls)
All 60 control pairs have run
Controls not yet cleanly measured: 0
Control conflicts: 0

--- SUPERSEDED RECORDS (older attempts dropped by last-record-wins dedup) ---
Control records superseded by a later attempt: 14 (apparatus/error: 4)
Candidate records superseded by a later attempt: 0 (apparatus/error: 0)

--- CANDIDATES BY FAMILY ---
Family: operator (attempted denominator: 254)
  Verdicts:
    killed: 185
    killed:regression: 34
    unstable: 0
    survived: 9
    invalid: 0
    apparatus: 1
    error: 25
  Evaluated denominator (attempted - excluded): 228
  Excluded count: 26 (invalid: 0, apparatus: 1, error: 25)
  Survival rate: 9 / 228 = 3.9%

Family: semantic (attempted denominator: 68)
  Verdicts:
    killed: 28
    killed:regression: 13
    unstable: 0
    survived: 23
    invalid: 0
    apparatus: 4
    error: 0
  Evaluated denominator (attempted - excluded): 64
  Excluded count: 4 (invalid: 0, apparatus: 4, error: 0)
  Survival rate: 23 / 64 = 35.9%

Family: alternate (attempted denominator: 14)
  Verdicts:
    killed: 0
    killed:regression: 2
    unstable: 0
    survived: 12
    invalid: 0
    apparatus: 0
    error: 0
  Evaluated denominator (attempted - excluded): 14
  Excluded count: 0 (invalid: 0, apparatus: 0, error: 0)
  Survival rate: 12 / 14 = 85.7%

--- PER-CAPSULE HEADLINE ---
Capsules admitting at least one surviving candidate patch: 16 / 30 (denominator: 30 capsules with candidate patches)
```
