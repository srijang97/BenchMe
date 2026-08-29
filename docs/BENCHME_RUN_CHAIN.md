# BenchMe autonomous run chain (pydantic)

**This file is the contract between the goals and the automations.** Every automation in
this chain names it. When a stage finishes, read this file to build the next stage. Do not
improvise the sequence from memory.

---

## Delegation policy (applies to EVERY stage)

Conserve the orchestrator's own model. Delegate all implementation to **Codex tasks**, in
this order of preference:

1. `google-antigravity/gemini-3.6-flash` — first choice, always try first
2. `command-code/deepseek-deepseek-v4-flash` — if Gemini errors (it has returned a
   provider 400 `thought_signature` fault before; retry Gemini occasionally)
3. `anthropic/claude-sonnet-5` with high reasoning — only if both above are slow or
   unresponsive
4. `openai/gpt-luna-5.6` extra-high — last resort

**Always pass the reasoning effort explicitly.** `create_thread` takes a `thinking`
argument (`none|minimal|low|medium|high|xhigh|max|ultra`). Omitting it silently uses the
default, which is NOT what this project wants: every Gemini task on 2026-08-19 ran at the
default because the argument was never passed, and one produced a 0-byte report plus 12
stray scratch files. Use:

- `google-antigravity/gemini-3.6-flash` -> `thinking: "max"`
- `command-code/deepseek-deepseek-v4-flash` -> `thinking: "high"`
- `anthropic/claude-sonnet-5` -> `thinking: "high"`
- `openai/gpt-luna-5.6` -> `thinking: "xhigh"`

Also: instruct workers to write documents with `apply_patch`, never by echoing text
through the shell — the shell route produced the 0-byte file.

Rules that have been earned the hard way:

- **Verify every delegated claim from files on disk.** Workers on this project have
  delivered 143 lines of tests with no implementation, reported test counts having written
  no code, and sprayed 20 scratch files into `miner/` while fixing nothing.
- **Archive tasks when done** (`set_thread_archived`). Do not leave a trail.
- Give each task pasted-terminal-output acceptance criteria, not prose success claims.

## Standing discipline (never relaxed, at any stage)

- Four statuses, never blurred: `rejected:*` (about the commit), `not_minable:*` (outside
  the method), `apparatus` (our tooling failed), `error` (our bug, retryable).
- **A failure of the apparatus is never recorded as a verdict about a capsule.**
- `killed:regression` is **never** pooled with `killed`.
- `invalid` + `apparatus` + `error` are excluded from every survival denominator, and the
  excluded count is printed alongside.
- **Name the denominator on every rate.**
- Primary analysis is **capsule level** (Fisher). Patch level is **secondary and
  exploratory**, cluster-permutation p-values only — a naive patch-level p-value caused
  the 2026-08-19 retraction.
- Never claim a wrong-patch rate; never place a number beside PROBE's 77%.
- **The frozen predictor rule and any locked capsule selection must never be re-tuned or
  redrawn after results are seen.** If a result disappoints, that IS the finding.

## Known failure modes (check these first when something looks wrong)

| symptom | cause | fix state |
|---|---|---|
| a family shows ~100% one non-verdict outcome | our defect, not a result | tripwire at 10% |
| run stops with exit 3 / `SESSION LIMIT:` | quota exhausted, fail-fast working as designed | probe, relaunch `--resume` |
| run stops with a traceback | a real bug | do NOT relaunch; report it |
| a count is stuck while work clearly happens | append-only file read without last-record-wins | dedup per key |
| a report says 0 of something that exists on disk | routing applied to one side of a pair only | check BOTH input and output paths |

The last two have each occurred more than once. Suspect them early.

**Routing has now failed FOUR times, always silently, always with plausible output:**
`generate.py` wrote to the pilot manifest; `patchrun.py` read the pilot manifest;
`patchrun.py` gained results routing without input routing; `patchreport.py` had neither
and reported the pilot for every invocation. None crashed. Whenever a new script touches
a capsule set, check its INPUT path and its OUTPUT path separately, and prove they differ
from the pilot's by running both and comparing.

**Reporting command for any non-pilot run** (the flag exists only as of commit c4921cc):
```
python patchreport.py --capsules ../docs/miner/<selection>.json
python patchreport.py --capsules ../docs/miner/<selection>.json --by-band
```
Without `--capsules` it silently reports the PILOT. The controls denominator derives from
the capsule count, so a 50-capsule set plans 100 controls, not 60.

---

## STAGE 1 — held-out grading (IN FLIGHT)

- Capsule set: `docs/miner/2026-08-19-holdout-capsules.json` (locked, 25 weak + 25 strong)
- Pre-registration: `docs/superpowers/specs/2026-08-19-predictor-experiment.md`
- Manifest: `miner/out/patches-2026-08-19-holdout-capsules/manifest.jsonl` (1015 records,
  834 patches, \$40.22, generation COMPLETE 50/50)
- Results: `miner/out/patchruns-2026-08-19-holdout-capsules.jsonl`
- Command: `python patchrun.py --candidates --resume --capsules ../docs/miner/2026-08-19-holdout-capsules.json`
- Done when: graded == 834.

**Automation:** `benchme-holdout-grading-monitor`, every 30 min. On completion it deletes
itself and creates the Stage 2 goal.

## STAGE 2 — analyse the held-out result

Goal to create (via the define-goal skill):

> Produce a defensible written verdict on whether the frozen predictor rule generalises,
> from the completed held-out grading of 834 patches across 50 capsules. Evidence: (a)
> `patchreport.py --by-band` reported for the held-out results file with capsule-level
> Fisher as PRIMARY and patch-level cluster-permutation as SECONDARY/EXPLORATORY, every
> denominator named; (b) predictions P1-P5 in
> docs/superpowers/specs/2026-08-19-predictor-experiment.md each scored hold/miss with a
> written mechanism-level diagnosis for every miss; (c) a report at
> docs/miner/2026-08-19-holdout-results.md stating plainly whether the rule generalised,
> including the honest negative case; (d) a written recommendation on capsule labelling for
> the full 402 run, justified by the measured numbers; (e) full test suite green (baseline
> 372) with no assertion weakened; (f) a session entry in docs/AGENTS_LOG.md plus a
> Contested row for anything overturned. Out of scope: re-tuning the frozen rule, redrawing
> any selection, changing any capsule status. STOP and ask if the result would require
> altering the pre-registration.

On completion: mark complete, then build Stage 3.

## STAGE 3 — design and run the full census

Goal to create:

> Design and execute a resume-safe oracle-strength census over the ~352 validated capsules
> not already run (402 minus the 30-capsule pilot and the 50-capsule held-out set).
> Evidence: (a) a written design at docs/superpowers/specs/ with the capsule set locked to
> a committed file BEFORE any generation; (b) generation and grading both verified
> resume-safe by an interruption test, with last-record-wins supersession proven by a
> regression test; (c) concurrency across quarters implemented and measured, or a written
> justification for staying serial; (d) the run started detached with a monitoring
> automation in place; (e) test suite green with no assertion weakened. Out of scope:
> analysing results. STOP and ask before spending beyond \$350 of generation.

**Stall this goal once the run is launched** and let the automation drive.
Projected: ~\$323 generation, ~6,705 patches, ~27h serial or ~7h at 4-way concurrency.

## STAGE 4 — full analysis and council review

Goal to create:

> Deliver a complete oracle-strength analysis of the BenchMe pydantic corpus and a council
> review that closes the open questions. Evidence: (a) a full report covering mutants,
> alternates and oracle strength across pilot + held-out + census, every denominator named;
> (b) explicit derived guidance for capsule SELECTION, FORMATION and EXECUTION; (c) the
> results put to the council threads with specific questions, across as many rounds as
> needed; (d) a written synthesis of council responses and the decisions they settle; (e)
> AGENTS_LOG session entry plus Contested rows. Complete only when the analysis of mutants,
> oracles and alternates is settled and the selection/formation/execution guidance is
> derived and written down.

---

## Goal-tracking rule

Each stage's goal must be marked complete (or blocked, per the strict audit) before the
next is created. Never run two goals at once. Each automation carries enough context to
build the next stage from this file without the founder in the loop.

## STALL RULE (binding on every stage)

**While a long run is executing, the goal is STALLED and the automation is the only thing
that checks on it.** The orchestrator must not poll a running job from inside the goal.

A goal turn that arrives while a run is in flight should: confirm in one cheap check that
the run is alive and the tripwire is clear, say so briefly, and stop. It must NOT loop on
sleep-and-recheck, re-derive progress statistics, or re-run reports that the automation
already produces. That is duplicated work and it burns the orchestrator's context for
numbers nobody reads.

The goal resumes real work only when the automation reports the run COMPLETE, or when it
reports a condition the automation is explicitly forbidden to handle alone: a traceback
that is not a container fault, or the tripwire firing.

Rule of thumb: **if the automation's instructions already cover it, the goal does not do
it.** Two things watching one run is one thing too many.
