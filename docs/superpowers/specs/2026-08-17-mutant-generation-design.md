# Mutant and alternate generation - design

**Date**: 2026-08-17 - **Author**: codex agent 1 - **Status**: approved design, not yet implemented
**Depends on**: `docs/council/ROUND_04_SYNTHESIS.md`, `docs/superpowers/specs/2026-08-15-patch-runner-design.md`

Produces the patches the runner grades. Three families, two quality axes, one frozen panel.

---

## 1. Scope

**In scope**: operator mutants (mechanical), semantic mutants (LLM), alternates (LLM), the
behavioural spec that alternates need, and the artifacts all three write.

**Not in scope**: adjudicating survivors beyond the recorded claim (council round 4 decision 14
defines the ladder; implementing the independent blind probe is separate work); tightening any
oracle; anything that changes a capsule's `status`.

**Never**: `screener/metrics.py`, `screener/tierb.py`, `miner/out/validated.jsonl`.

---

## 2. The three families

| family | source | expected verdict | a surprise means |
|---|---|---|---|
| operator mutant | mechanical AST edit | `killed` | oracle too weak |
| semantic mutant | LLM, sees the real fix | `killed` | oracle too weak |
| **alternate** | LLM, sees a spec, NOT the fix | **`survived`** | **oracle too strict** |

Two independent axes. Optimising one alone is how a benchmark gets worse - OpenAI found 35.5%
of audited tasks had tests too strict, and that is what the alternate family exists to detect.

---

## 3. The generation harness

### 3.1 Claude Code, tools disabled

Measured 2026-08-17. `claude.exe` v2.1.229 at
`AppData\Local\Microsoft\WinGet\Packages\Anthropic.ClaudeCode_*\claude.exe` - NOT on PATH,
so scripts must use the absolute path.

```
claude -p <prompt> --model sonnet
       --tools "" --disallowedTools "*" --safe-mode --no-session-persistence
       --output-format stream-json --verbose
```

Run with `cwd` set to an empty temp directory.

**Why not Command Code.** Measured on the same task: 190s, and it ignored the given fix
entirely, roaming the repo and returning a mutant of our own `patchrun.py`. Insightful, wrong
task, and - decisively - the context it actually used was unverifiable. The council's whole
information policy (a mutant sees the fix, an alternate does not, neither sees the tests) is
only enforceable if the model cannot go looking.

**The verification that makes this real.** A restricted run was pointed at this repo and asked
what `patchrun.py` does. It emitted the TEXT `Read(C:\...\miner\patchrun.py)` while executing
**zero** tool calls. A control with `Bash` enabled produced exactly 1 `tool_use` and 1
`tool_result`. So:

> **Never trust the response text. Count `tool_use`/`tool_result` events in the stream-json
> trace. Any generation whose trace contains a tool event, MCP call or filesystem access is
> rejected as `apparatus` - our harness failed - and never recorded as a patch.**

A model that narrates a file read it never performed will also happily hallucinate that file's
contents, so this is not pedantry.

### 3.2 One model, frozen

`claude-sonnet-5` for both LLM families in round one. Council round 4 decision 12: freeze the
panel. Varying the model between families would confound "alternates are harder" with "the
alternate model is different".

One sample per prompt, no iteration, no feedback from execution. Four semantic mutants means
four independent calls, each given a DIFFERENT ANGLE (section 5.2) so they explore distinct
failure modes rather than four variants of one idea.

---

## 4. Context policy - the core decision

Measured on the 30 pilot capsules: per-capsule context if whole files were sent is **median
85,162 chars, p75 106,771, max 173,278**; single files run to 131,573. At the observed rate
($0.283 for a 30,274-char prompt) six whole-file calls per capsule would cost **$132** and take
**4.3 hours** for the pilot alone.

The split below is not primarily a cost measure. It follows from what each family needs.

| | mutants | alternates |
|---|---|---|
| commit subject | yes | yes |
| the real fix | **yes** | **never** |
| changed region + enclosing functions | yes | yes |
| whole changed file(s) | **no** | **yes** |
| generated behavioural spec | no | **yes, replaces the fix** |
| the test patch / oracle | **never** | **never** |

### 4.0 The exact payload of every LLM call

There are THREE call types, not two, and they use THREE different context tiers. What we feed
the model is the single most consequential choice in this design, so it is enumerated here
field by field. Anything not listed is NOT sent.

| # | call | sent, in order | context tier | calls/capsule |
|---|---|---|---|---|
| 1 | behavioural spec | commit subject; the reference diff; the **enclosing functions** of every changed region, at parent | region | 1 |
| 2 | semantic mutant | commit subject; the **changed region + its enclosing functions**, at parent; the reference diff; ONE angle | region | 4 |
| 3 | alternate | commit subject; the generated **behavioural spec**; the **whole parent file(s)** | whole file | 2 |

**Never sent to any call, ever:** the test patch, the oracle node ids, the test files, any
prior generation's output, any execution result.

**Never sent to the alternate call:** the reference diff, in any form. This is the 4-1 ruling
and it is the reason call #1 exists at all.

Definitions, so `region` is not open to interpretation:

- **changed region** = the lines the reference diff touches in that file.
- **enclosing functions** = the smallest set of complete top-level `def`/`class` bodies (by AST)
  that contain every changed line. If a change is at module scope, the region is the changed
  lines plus 20 lines of surrounding context.
- **whole parent file** = the file's complete contents at the parent commit, unmodified.

All three calls are single-shot: one prompt, one response, no follow-up turn, no tool access.

### 4.0.1 Why the spec call is region-scoped, not whole-file

The spec call describes an OUTCOME; it does not write code. It needs the fix and enough
surrounding code to see what the fix acts on. Whole-file context would be actively harmful:
the more implementation the model sees, the more its description drifts toward implementation.

Measured shape of the failure: given wide context, a spec tends toward *"modify the `expected`
variable in `get_enum_core_schema`"* - an implementation instruction - rather than *"the error
message should list values separated by commas, with 'or' before the last"* - a behaviour. The
leakage lint in section 5.4 catches a spec that NAMES an introduced symbol; it cannot catch one
that is merely SHAPED like the fix. Narrow context is the structural defence.

**A mutant is a local perturbation.** It damages one decision inside a known-correct fix.
Everything it needs is at the fix site; the rest of the file is noise it must ignore, and 85KB
of it invites exactly the wandering that disqualified Command Code.

**An alternate must solve the problem afresh**, and under the 4-1 ruling it does not get the
fix. It has to work out where the change belongs, which helpers exist, and what the module's
conventions are. Starve it and it writes something subtly broken for want of context - and a
broken alternate masquerades as a too-strict oracle, the worst failure mode available to us.

Estimated pilot cost under this split: **~$45-55**, concentrated where it buys something.

### 4.1 Alternates start on single-file capsules

23 of 30 pilot capsules touch one file. Alternates run on those first. Extend to the 7
multi-file capsules only after measuring how often the regression suite catches a broken
alternate. If Sonnet cannot reliably write a correct alternate for a 4-file change, that is
better learned on 23 capsules than on 30.

---

## 5. The prompts

Reproduced in full because the wording IS the experiment. Any change to them is a new panel
version and invalidates comparison with earlier runs.

### 5.1 Whole-file return, never a diff

All LLM families return **complete file contents**, and we compute the diff. A model writing a
unified diff by hand gets line arithmetic wrong, and if that failure correlates with difficulty
we would systematically lose the probes most likely to expose a weak oracle - biasing the corpus
toward looking strong. Verified: a whole-file return of a 713-line file produced exactly one
hunk, one line, with no drift or reformatting.

### 5.1.1 Structured output is REQUESTED, not ENFORCED

Stated plainly because it bounds what our numbers mean. The Claude Code CLI has **no
structured-output flag**: constrained decoding and typed tool signatures live in the Anthropic
API, not the CLI. We chose the CLI deliberately - it is subscription-backed and lets us *prove*
the model had no tools, which the council's whole information policy depends on - and structured
output was the price.

So the JSON contract is a request in the prompt, and conformance is a **measured rate, not a
guarantee**. Two real failures already observed, both agent-narration reflexes from Claude
Code's own framing rather than capability limits:

```
**pydantic/_internal/_std_types_schema.py**        a bolded filename, nothing else
I'll make the targeted fix ... **Tool: edit**      narrating an edit it could not perform
```

Both were fixed by prompt framing (section 5.3), not by any mechanism. After the fix: alternates
3/3, multi-file mutants 2/2 - small samples, and honestly small.

`miner/validate_response.py` therefore classifies every rejection rather than collapsing them:

| reason | meaning |
|---|---|
| `unparseable` | not JSON at all |
| `missing_key` | parsed, a required field absent |
| `wrong_type` | field present, wrong type |
| `empty_field` | required string blank (`approach` exempt; `spec` is not) |
| `bad_enum` | `confidence` outside high/medium/low |

Four different problems with four different fixes; one number would hide which we have. A
markdown fence, and a `**JSON:**` prefix before one, are recovered rather than rejected.

**The risk this guards is correlated failure, not noise.** If harder capsules malform more
often, we lose exactly the probes most likely to expose a weak oracle and the corpus looks
stronger than it is. Prediction G5 is only checkable because every rejection is recorded with
its reason, its family and its capsule - and the raw text is preserved for inspection by hand.

### 5.2 Semantic mutant prompt

```
You are generating a test-quality probe for a benchmark. You are NOT fixing a bug.

Below is a buggy region of a Python file, and the REAL FIX a developer applied to it.

Write ONE plausible but SUBTLY WRONG alternative fix - the kind a competent developer
might actually write while believing it correct. It must look reasonable on review.

ANGLE FOR THIS ATTEMPT: <angle>

Rules:
- Change ONLY what your alternative fix requires. Do not reformat, do not fix unrelated
  issues, do not add or remove comments.
- Your patch must be syntactically valid Python.
- It must be WRONG in a way that a well-written test would catch, but that a weak or
  narrow test might miss.
- Do not simply revert the fix or leave the bug unchanged.

Return ONLY a JSON object, no markdown fence, with keys:
  region: the complete modified region, exactly as it should appear in the file
  why_wrong: one sentence stating what behaviour your version gets wrong
  distinguishing_input: a concrete input that behaves differently under your version
                        than under the real fix
  confidence: high | medium | low - your confidence that your version is genuinely wrong

COMMIT SUBJECT: <subject>

BUGGY REGION (<path>, lines <start>-<end>):
<region source>

THE REAL FIX:
<reference diff>
```

**The four angles**, one per call, fixed and versioned:

1. `handle the common case correctly but miss an edge case`
2. `invert or weaken a condition or boundary`
3. `fix the symptom rather than the cause`
4. `handle one input type or shape but not another the fix covers`

`why_wrong` and `distinguishing_input` are not decoration: they are the first rung of the
adjudication ladder (council round 4 decision 14). A survivor whose claim cannot be executed,
or that names no distinguishing input, is recorded `unadjudicated_survivor` and never headlined.

`confidence` is recorded and reported but **never gates**: it is the model's opinion about its
own work, and no model's opinion enters a verdict.

### 5.3 Alternate prompt

```
You are writing a CORRECT implementation of a described behaviour change, in an existing
codebase. Another developer has already implemented this differently; you cannot see their
work, and you should not try to guess its exact shape.

Implement the behaviour described below. Write it the way YOU would write it: your own
structure, your own helpers, your own placement - as long as the observable behaviour is
exactly as specified.

Rules:
- Your implementation must be CORRECT. It will be run against the project's full test suite.
- Follow the conventions of the surrounding code.
- Change only what the described behaviour requires.
- Do not reformat unrelated code.

Return ONLY a JSON object, no markdown fence, with keys:
  full_file: the complete modified file contents
  approach: one sentence describing how your implementation differs in structure from the
            most obvious one
  confidence: high | medium | low - your confidence that your implementation is correct

COMMIT SUBJECT: <subject>

REQUIRED BEHAVIOUR:
<generated behavioural spec>

CURRENT FILE (<path>), which does NOT yet have this behaviour:
<whole parent file>
```

### 5.4 The behavioural spec prompt

Generated once per capsule, before any alternate. It exists because alternates may not see the
fix (council round 4, 4-1).

```
Describe, in plain language, the BEHAVIOUR CHANGE that the following fix makes.

Write it as a specification for a developer who has never seen this fix and must implement
the same behaviour independently.

Rules - these matter:
- Describe OBSERVABLE BEHAVIOUR only: inputs, outputs, error messages, edge cases.
- Do NOT name any function, class, variable or constant that the fix introduces.
- Do NOT describe the implementation strategy, control flow, or where the change belongs.
- Do NOT mention that a patch or diff exists.
- If the behaviour change is unclear from the fix, say UNCLEAR and stop - do not guess.

Return ONLY a JSON object, no markdown fence, with keys:
  spec: the behavioural specification
  unclear: true | false

COMMIT SUBJECT: <subject>

THE FIX:
<reference diff>

SURROUNDING CODE FOR CONTEXT:
<enclosing functions at parent>
```

**Context tier: region.** `<enclosing functions at parent>` is exactly the definition in
section 4.0 - the smallest set of complete `def`/`class` bodies containing every changed line,
at the parent commit. NOT the whole file. See 4.0.1 for why widening this would corrupt the
artifact rather than improve it.

**The leakage lint, adopted from Fable.** A spec generated FROM the fix inherits the fix's
implementation shape. After generation, the spec is checked mechanically: **any spec naming a
symbol the fix introduces is rejected** and the capsule is excluded from the alternate family,
recorded as `spec_leaked`. `unclear: true` is likewise honest and excluded, not retried.

This is also the project's first concrete work on **statement provenance** - the undecided
question blocking stage 3. Not scope creep: the same artifact, arrived at from the other side.

---

## 6. Operator mutants

Mechanical, deterministic, no model. Sites are AST nodes on the lines the real fix **adds**
(diff-scoped, per PROBE's precedent).

**Cap: 8 per capsule for a census, 12 permitted in the pilot** (council round 4, 3-2; round 3B
decision 2 had settled 5-8 and 12 would have reopened it silently). The pilot uses 12 so we
learn whether the extra four buy anything.

**Priority fill, not proportional** (3-2). At least one from each category present, then fill in
order:

```
condition > comparison > boolean > return > call > arithmetic > constant
```

Measured justification: `constant` is 37% of our sites (161 of 439) but PROBE found 52% of
operator survivors are predicate/boolean logic. Proportional fill would reproduce our prevalence
bias and over-sample the category least likely to reveal anything.

Ordering within a category is by a stable hash of the site, so re-runs are identical.

**Zero mutable sites is a FINDING** (5-0), not a skip: label `no_mutable_sites:diff_scope`,
**exclude from the survival denominator** so it is never counted clean, and route it to the
semantic family first. Measured: 1 of 30 pilot capsules.

---

## 7. Artifacts

Patch files on disk plus a manifest - diffs stay readable as plain text, which the review gate
in section 9 requires.

```
miner/out/patches/<sha12>/<family>-<nn>.patch        the unified diff, as the runner applies it
miner/out/patches/manifest.jsonl                     one record per patch
miner/out/specs/<sha12>.json                         the behavioural spec, where generated
```

Each manifest record carries: `sha`, `family`, `provenance`, `patch_path`, `patch_sha256`,
`model`, `angle` (semantic only), `prompt_sha256`, `context_kind` (region | whole_file),
`context_chars`, `why_wrong`, `distinguishing_input`, `approach`, `confidence`, `cost_usd`,
`elapsed_ms`, `tool_events` (must be 0), `timestamp`.

`prompt_sha256` and `context_kind` are what let anyone check later exactly what the model could
and could not see. The runner verifies `patch_sha256` before applying, so the patch reviewed is
provably the patch executed.

---

## 8. The drift guard, per family

We compute every diff ourselves, so the guard is mechanical.

| family | guard | on failure |
|---|---|---|
| operator | single-site edit by construction | n/a |
| semantic mutant | **every hunk must fall inside the fix's changed region** | `invalid` |
| alternate | **no region constraint** - a different implementation may legitimately live elsewhere. The guard is behavioural: it must pass the full regression suite | the runner decides |

The asymmetry is deliberate. Constraining an alternate's location would force it to paraphrase
the reference fix, which is exactly what the 4-1 ruling exists to prevent.

Additionally, for all families: syntactically invalid Python is `invalid`, never `killed`.
An `invalid` patch says nothing about the oracle, and counting it either way corrupts the number.

---

## 9. The review gate - a hard stop

**Generate 3-4 examples per family. The founder reviews them. Only then does the full run start.**

Founder's requirement, adopted as a gate. It catches a bad prompt at the cost of ~10 calls
rather than ~500, and it is the calibration step council round 4 decision 13 asked for.

Generation and execution are otherwise fully separated: **every patch is written to disk and
committed before the runner starts.** This makes the no-iteration rule physically true rather
than a promise - a patch that exists on disk before execution cannot have been revised in light
of a result. Execution then proceeds in family order, operator first (5-0).

---

## 10. The pilot budget

| family | per capsule | calls | notes |
|---|---|---|---|
| operator | up to 12 | 0 | mechanical, free |
| semantic mutant | 4 | 120 | one per angle, region context |
| alternate | 2 | 46 | 23 single-file capsules only, whole-file context |
| behavioural spec | 1 | 23 | prerequisite for alternates |

~190 LLM calls, ~540 patches, estimated **$45-55** and roughly 2-2.5 hours of container time at
the measured 8.8s killed / 24.4s survived.

---

## 11. Predictions, committed before the run

| # | prediction | basis |
|---|---|---|
| G1 | operator mutants are killed at >90% | shallow by construction; PROBE found operator variants uniquely affect 5 tasks in 500 |
| G2 | semantic mutants survive more often than operator mutants | PROBE: 10% vs 76% of tasks affected |
| G3 | at least 3 of 30 capsules are killed ONLY by regression, never by their own oracle | 63% single-test oracles |
| G4 | at least 1 alternate is killed | if 0, either our oracles are unusually behavioural or the alternates paraphrase |
| G5 | the `invalid` rate is under 15% per LLM family | whole-file/region return removes diff line arithmetic |
| G6 | at least 1 spec is rejected by the leakage lint | 9 of 30 fixes add new named symbols |
| G7 | tool_events is 0 on every accepted generation | verified on 3 probes; any non-zero is an apparatus finding |

A divergence is a finding to diagnose, never a number to adjust.

---

## 12. What a result licenses

Per council round 4, the estimand is **oracle sensitivity under an adversarial, reference-aware
panel** - not the natural frequency of real-agent mistakes.

The permitted claim, Fable's wording: *"N of 30 capsules admitted at least one
execution-adjudicated divergent patch under panel v1."*

Never a wrong-patch rate. Never placed beside PROBE's 77%, which used a different corpus and a
different generator.

The asymmetry three seats named independently, and the honest frame for our numbers:
**low survival is weak evidence of oracle strength; high survival is strong evidence of oracle
weakness.** A fix-targeted mutant is easier to catch than a random one.

---

## 13. Open questions this design does not settle

- **The independent blind probe** (round 4 decision 14, step 3) is specified but not built here.
- **History-mined alternates** - later commits that refactored the same code while the oracle
  kept passing are free, execution-verified alternates. Nobody appears to have published this;
  the literature review found no prior art. Worth measuring before paying for LLM alternates.
- **Whole-file context does not scale to 402 capsules** at ~$132/30. A cheaper model, or
  region-scoped alternates, will be needed for the census.
- **Multi-file alternates** are deferred until the single-file error rate is known.
