# Handoff — claude-code agent 2 → next agent (Codex)

**Date**: 2026-08-14 · **Written for**: whoever picks this up next, on any surface
**Read after**: `docs/AGENTS_LOG.md` (which is the index; this is the brain dump)

This is two documents in one. Part I is what the project *is* and where it
actually stands. Part II is *how I worked* — the methodology, and the specific
incidents that produced each rule. Part II is the part that is hard to
reconstruct from the repo, so it is the longer half.

---

# PART I — THE PROJECT

## 1. What BenchMe is, in one paragraph

BenchMe is **verification/CI for AI coding agents** — not a benchmark company.
The product is a private, execution-verified regression suite that runs inside a
customer's CI and gates changes to their agent stack the way unit tests gate
changes to code. The scored unit is never "a model"; it is the whole
configuration: `f(task, repo state, model, harness, prompt, context, tools,
permissions, budget, environment, verifier, trial)`.

A **capsule** is one evaluation task: a repo pinned to a base commit, a task
statement, a hidden verifier, controls, an environment reference, an information
policy.

## 2. Where the project actually is

Three things exist and work:

| stage | what it does | state |
|---|---|---|
| **screener** | picks the corpus repo by measurement | done, merged. Chose `pydantic` from 18 candidates |
| **miner stages 0–2** | turns git history into validated fail-to-pass candidates | done, merged |
| **adjudication + v2 sweep** | trustworthy verdicts, then the full sweep | done on `main` |

**The corpus as it stands: 402 validated capsules** across 13 quarters
(2023Q3–2026Q3), from 691 candidate pairs. **All 402 are `anchored=True`** —
each measured against its own quarter's frozen lockfile.

Numbers you will be asked about, with their denominators, because this codebase
has already carried two conflicting meanings of "adjudicated":

```
not_minable  = 92   never entered a container (foreign project, dependency
                    boundary, no pytest tests)
attempted    = 599  entered a container
adjudicated  = 506  attempted − apparatus(49) − error(44)
validated    = 402  →  79.4% of adjudicated
```

**Do not quote 79.4% next to the published 2.2% honest-yield figure.** Different
denominators. On the comparable one — all commits in range — it is **14.18% vs
2.2%**, and that 6.4× gap is defensible because pydantic was *selected by
measurement* as the highest-yield repo of 18.

## 3. What has never been done, and it is the biggest risk

**No oracle-strength control has ever run.** Not mutation testing, not an
alternate implementation, not a near-miss probe. We have 402 capsules and **zero
evidence that any oracle rejects a wrong patch**, while our own research file
records that **77% of SWE-bench Verified instances accept at least one wrong
patch**.

Compounding it: 63% of capsules have a single-test oracle, and one has 115
fail-to-pass tests, which is not a scoped task.

**The constraint has flipped.** It was "can we mine enough capsules" — 402
against a target of ~30 settles that. It is now **"which 30–40, and are they
sound?"** Plan accordingly; that is a different problem.

## 4. Immediate work queue

1. **Fix `import_block_kind`** in `miner/adjudicate.py`. It labels 29 of 30
   cases `other`. It assumes messages look like `"ExcName: message"`; pytest
   actually emits `"ImportError while importing test module '<path>'"`, so the
   parse yields `'Hint'`. This is *my* defect, transcribed faithfully from my
   plan. Its output is the denominator for deciding whether item 3 is worth
   building.
2. **Retry the 27 infrastructure `error` records** (clone failures, Docker API
   timeouts, container loss). `error` is deliberately non-terminal for exactly
   this. ~4.5% of the range is currently unmeasured.
3. **Build the stub-import near-miss probe.** Specified in
   `docs/superpowers/specs/2026-08-12-miner-adjudication-and-sweep-design.md`
   §5.4. Highest-value work in the project right now.
4. **Decide a capsule-size policy** before selecting the experiment set.
5. **Move `select_pdm_rerun_queue`** out of `miner/compare_rerun.py`, where it
   sits *after* `if __name__ == "__main__": main()` with a bottom-of-file import.
6. `docs/superpowers/plans/2026-08-12-wheel-cache-and-pilot.md` is untracked —
   commit it or delete it; it breaks the spec→plan→code trail.

## 5. Still undecided, and blocking stage 3

**Statement provenance** — how a capsule's task statement is produced, and from
what. The miner spec assumed council round 2 would settle it; round 2 got spent
on the label-versus-gate question because the evidence forced it. Nothing can be
built in stage 3 until this is decided. It is the natural subject of council
round 3.

## 6. The map — read in this order

1. `docs/AGENTS_LOG.md` — session register, the **Contested/Superseded** table,
   and the standing rules. Read the Contested table before acting on any earlier
   conclusion; several are my own retractions.
2. `docs/PROJECT_KNOWLEDGE_BASE.md` — controlling doctrine.
3. `docs/council/01_task_mining_facts.md` — sourced figures on how SOTA
   benchmarks mine tasks. Read before any oracle decision.
4. `docs/council/ROUND_02_SYNTHESIS.md` — 14 numbered decisions that govern the
   miner.
5. `docs/miner/2025Q3-rerun.md` — the known-answer regression, including which
   of my predictions were wrong.
6. `miner/adjudicate.py` — the verdict table. If you read one code file, this.

## 7. Architecture in five sentences

`miner/candidates.py` enumerates commits touching both tests and source, and
stamps `not_minable` reasons before anything reaches Docker.
`miner/quarters.py` builds one container image per repo-quarter from that
quarter's frozen lockfile, via an environment-profile abstraction
(`uv_locked`, `pdm_locked`) that **fails closed** rather than resolving fresh.
`miner/runner.py` orchestrates two passes per candidate — pass 1 on the touched
test files, pass 2 on the full suite for survivors — and does all the I/O.
`miner/reporter_plugin.py` is a pytest plugin written *into* the container; it
reports node ids verbatim, the execution phase and untruncated messages, and is
never imported by the miner.
`miner/adjudicate.py` is pure: `Measurements` in, `Verdict` out, no I/O, so
every decision arm is unit-testable without Docker.

---

# PART II — HOW I WORK

This is the part worth reading twice. Most of these rules exist because I broke
them and it cost something. I have named the incidents, because a rule without
its incident gets rationalised away.

## 8. The one idea everything else hangs off

> **A failure of the apparatus must never be recorded as a verdict about the
> subject.**

This is standing rule 6 in `AGENTS_LOG.md` and it was learned twice at cost.
The screener eliminated **6 of 7** repos on its own defects. The miner then
rejected **7 of its first 10** candidates on ours. Both times the tool emitted a
confident, specific, checkable-sounding justification that pointed at the
subject.

Operationally this becomes a status vocabulary that must never blur:

| status | means | terminal? |
|---|---|---|
| `rejected:<reason>` | a verdict about the commit | yes |
| `not_minable:<why>` | the commit is outside what this method measures | yes |
| `apparatus` | our tooling failed | yes |
| `error` | a miner bug or transient infrastructure | **no** — retried after a fix |

If you find yourself writing a status, ask *whose failure is this?* before you
ask *what do I call it?*

## 9. Measure, don't assume — including about your own tools

Before designing the reporter I ran pytest and looked at what it actually emits:
that `AttributeError` inside a test body is a `<failure>` while a broken fixture
is an `<error>`; that `--tb=no` does **not** strip `reprcrash`; that JUnit XML
carries no `file` attribute so node ids can't be reconstructed safely; that one
collection error aborts an entire session. Every one of those changed the design.

**And then I violated this rule and it cost a defect.** `import_block_kind`
assumes pytest's collection errors look like `"ExcName: message"`. I never
checked. They look like `"ImportError while importing test module '<path>'"`.
29 of 30 sublabels are wrong. I had the measurement habit and skipped it for the
one function that felt obvious.

## 10. The asymmetry that decides close calls

- **False rejection** shrinks the corpus. Costs one candidate out of thousands.
- **False admission** corrupts every downstream number.

So: never default a missing, absent or unparseable value to a *qualifying*
outcome. When genuinely ambiguous, prefer rejection.

**But over-correcting is also a defect.** I hardened collection-error handling
so aggressively that it discarded a candidate which had **869 tests collected
and 773 passing**, because 2 of its 4 touched files failed to import. The
reviewer had warned *in the same review* that over-correcting into `apparatus`
is a defect too, because `apparatus` is terminal. Both directions are real; the
asymmetry is a tiebreaker, not a licence.

## 11. Ordering is where the bugs live

`_measure` reached 370 lines, 19 status assignments, 13 early returns. **Every
single fix round in that phase was an ordering bug** — an arm firing before one
that should have won. None was catchable by unit test, because the function
needed Docker.

The fix is structural: extract the decision into a **pure function** taking a
data record and returning a verdict. It dropped to 172 lines and 5 status
assignments, and every arm became testable with plain dicts. `adjudicate.py`
carries a guard test that reads its own source and fails if it ever imports
`subprocess`, `quarters`, `record` or `tierb`.

When you refactor working code: **extract first with behaviour pinned by tests,
then change semantics.** Two commits, never one. If the extraction's reviewer
sees a verdict change, that is a defect, not an improvement arriving early.

## 12. Commit predictions before you run

Otherwise they are a story you tell afterwards. In one phase my predictions were
partly wrong and I only noticed after the fact — which made the whole exercise
worthless as evidence.

The team then did this correctly and scored 21/21. **But** one sublabel
prediction missed and was recorded as a HIT with the miss in a Notes column.
That is the failure mode to watch: the mechanism catches something and the
finding gets softened. **A divergence is a finding to diagnose, not a number to
adjust.**

## 13. Name your denominator, always

This codebase carried two meanings of "adjudicated" simultaneously and neither
was wrong on its own. Every rate you print must name what it divides by, inline.

Related: I once nearly condemned the whole repo-quarter environment design on a
raw statistic — only 29% of candidates had a parent pinned to the image's
`pydantic-core`. Cross-referencing pins against *outcomes* disproved it entirely:
capsules validated at every pin level. **A distribution is not an outcome.**
Always cross-reference before concluding.

## 14. The workflow

For anything non-trivial, in order:

1. **`superpowers:brainstorming`** — questions one at a time, 2–3 approaches with
   a recommendation, design presented in sections with approval after each.
   Ends by writing a spec to `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`.
2. **`superpowers:writing-plans`** — a task-by-task plan with real code in every
   step, no placeholders, saved to `docs/superpowers/plans/`.
3. **`superpowers:subagent-driven-development`** — a fresh subagent per task,
   spec-compliance *and* quality review after each, ledger in
   `.superpowers/sdd/<plan>/progress.md`, then a whole-branch review at the end.
4. **`superpowers:finishing-a-development-branch`** — verify tests, present the
   integration options, let the human choose.

**The reviews are not ceremony.** The final whole-branch review of the classifier
work found **three Critical defects** the per-task reviews had missed — including
a crashed pytest session still writing the "session finished" marker, so a
truncated report parsed as complete.

**Subagents caught two errors in my own instructions.** My `cd … || exit 3` fix
would have skipped the cleanup on exactly the failing branch; an earlier
`[ -e "$p" ] && echo "$p"` would have taken its exit status from the last loop
iteration. Write instructions that can be argued with, and take the argument.

## 15. The council

For high-value contested decisions, run a **multi-model council**: seven seats
across five labs at maximum reasoning effort, dispatched by
`scripts/ask-model.sh`, with a written motion, raw responses preserved
per-model, and a chaired synthesis.

What makes it worth the cost:

- Ask each seat for its **strongest objection to its own position** and **what
  would change its mind**. The objections are where the value is.
- **Preserve dissent.** In round 2 one seat dissented 1–6 on sampling alternate
  implementations, and folding its reasoning in produced a better rule than the
  majority's (stratify the sample by label rather than draw at random).
- **Record confidence.** Two seats held at *medium* while five held *high*, and
  their shared reservation — that zero observations in 21 is consistent with a
  true rate near 14% — turned out to be the single most important caveat in the
  round.
- The chair's job is synthesis and adjudication, not vote-counting.

Round 2 overturned round 1 on evidence gathered by building round 1's decision.
That is the mechanism working, not a failure.

## 16. Write down what you got wrong

`AGENTS_LOG.md` has a **Contested / Superseded** table. Several rows are my own
retractions, including one where I "corrected" an earlier claim and the
correction was worse than the original error, because it dressed a misdiagnosis
as evidence.

Corrections create a **new version**. Never rewrite a task, capsule or result in
place. The mined records are append-only and last-write-wins for exactly this
reason.

## 17. Traps specific to this repo

- **Windows/Docker**: pass bytes to `docker exec -i`, never text — Python's
  TextIOWrapper turns `\n` into `\r\n` and `git apply` then rejects a patch that
  looks like a genuine conflict. This cost a full misdiagnosis once.
- **Containers run `--network none` and as uid 1000.** Nothing installs at
  runtime; `/work` is writable, `/opt` is not.
- The pydantic clone has **pydantic-core's history grafted into it**. 105 of
  1,568 candidates are a different project.
- `screener/metrics.py` and `screener/tierb.py` are shared with merged code.
  Don't modify them; the miner stopped *calling* `tierb.parse_outcomes` rather
  than changing it.
- **Banned claims** — never cite without re-verification: market-size and ARR
  figures from aggregators, the "30–60% per-repo variance" figure (sourced from a
  vendor selling repo evals), EU-law compliance requirements, routing/subagent
  savings, any "no competitor does X".
- **Single-run results are case studies, not rankings.** Published noise floor is
  2.2–6.0 pp. Anything below your MDE (~12.5 pp at 30 tasks × k=5) is
  `indistinguishable`.

## 18. Working with this founder

- He wants to be involved at every sub-step and to see raw outputs continuously.
  Long unattended runs should be staged with checkpoints.
- He pushes back when something looks wrong, and he has been right — twice about
  tooling I claimed was unavailable when the real cause was my own stale PATH.
  **Check properly before telling him something can't be done.**
- He is comfortable delegating to subagents and merging via PR.
- Explanations should be in plain language with the mechanism shown, not just
  the conclusion. He asks "why" repeatedly and the answers need to hold up.

## 19. If you read nothing else

1. Ask *whose failure is this* before naming a status.
2. Measure the tool's actual behaviour before designing around it. I broke this
   once this session and it cost 29 wrong labels.
3. Extract ordering-sensitive logic into pure functions.
4. Commit predictions before runs; treat divergence as a finding.
5. Name every denominator.
6. Preserve dissent and record retractions.
7. 402 capsules with no strength evidence is a bigger risk than 0 capsules was.
