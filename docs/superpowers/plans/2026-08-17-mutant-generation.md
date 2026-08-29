# Mutant and alternate generation - implementation plan

**Spec**: `docs/superpowers/specs/2026-08-17-mutant-generation-design.md`
**Date**: 2026-08-17 - **Orchestrator**: codex agent 1

Six tasks. Tasks 1 and 2 are independent and parallelisable. Task 5 is a HARD STOP requiring
founder review before Task 6 spends the full budget.

---

## Task 1 - region extraction

**Owns**: `miner/regions.py` (new), `miner/tests/test_regions.py` (new)

Pure, no I/O beyond git reads. The definitions in spec 4.0 are the contract:

- `changed_lines(repo, parent, sha, path)` -> the line numbers the reference diff touches
- `enclosing_regions(source, lines)` -> smallest set of complete top-level `def`/`class` bodies
  (by AST) containing every changed line; module-scope changes fall back to the changed lines
  plus 20 lines of context
- `render_region(source, regions)` -> the region text with line numbers, for the prompt

**Tests**: a change inside one function yields that function only; a change spanning two
functions yields both; a module-scope change yields the 20-line window; a change inside a
nested function yields the enclosing TOP-LEVEL def, not the inner one; a file that will not
parse is reported, never silently skipped.

This module is shared: operator mutants (Task 2) and both LLM prompt builders (Task 3) use it.

---

## Task 2 - operator mutants

**Owns**: `miner/mutate_operator.py` (new), `miner/tests/test_mutate_operator.py` (new)

Mechanical, deterministic, no model. Sites are AST nodes on the lines the fix ADDS.

Categories and their edits: `condition` (force True/False, negate), `comparison` (boundary
and operator flips), `boolean` (and<->or), `return` (return None / inverted), `call` (drop an
argument, swap to an adjacent compatible call), `arithmetic` (+/- and */ swaps), `constant`
(numeric off-by-one, string alteration, True<->False).

**Selection**: at least one from each category present, then PRIORITY fill in the order
`condition > comparison > boolean > return > call > arithmetic > constant`. Cap 12 (pilot),
8 (census) - a parameter, not a literal. Ordering within a category by stable hash of
`(path, lineno, col_offset, category)`.

**Tests**: quotas respected; two runs produce identical patches; priority order honoured when
the cap binds; a capsule with zero sites returns `no_mutable_sites:diff_scope` and NOT an empty
success; every emitted patch parses as valid Python.

---

## Task 3 - the Claude Code client

**Owns**: `miner/llm.py` (new), `miner/tests/test_llm.py` (new)

One function: `call(prompt, model='sonnet', timeout=300) -> LLMResult`.

```
EXE = C:\Users\Srijan\AppData\Local\Microsoft\WinGet\Packages\
      Anthropic.ClaudeCode_Microsoft.Winget.Source_8wekyb3d8bbwe\claude.exe
args = -p <prompt> --model sonnet --tools "" --disallowedTools "*" --safe-mode
       --no-session-persistence --output-format stream-json --verbose
cwd  = a fresh empty temp directory, per call
```

`claude` is NOT on PATH; the absolute path is required. Invoke via `subprocess` with a list
argv - never a shell string, or Windows quoting will corrupt the prompt.

**The trace gate, non-negotiable.** Parse the stream-json events and count `tool_use` and
`tool_result`. **Any non-zero count, MCP event or filesystem event REJECTS the generation as
`apparatus`** - our harness failed - and it is never recorded as a patch. Verified: a
restricted run emitted the TEXT `Read(<path>)` while executing zero tool calls, and a control
with Bash enabled produced exactly 1/1. Never trust the response text.

`LLMResult` carries: `text`, `tool_events`, `cost_usd`, `elapsed_ms`, `num_turns`, `rc`.

**JSON extraction**: strip a markdown fence if present, then `json.loads`. A response that will
not parse is `invalid` for that patch, recorded with the raw text preserved for inspection.

**Tests**: use recorded fixture traces, not live calls. A trace with a tool event rejects; a
clean trace passes; a fenced response parses; an unparseable response is `invalid` and keeps
its raw text.

---

## Task 4 - prompt builders and the generation driver

**Owns**: `miner/generate.py` (new), `miner/tests/test_generate.py` (new)

Three builders, transcribing spec 5.2, 5.3 and 5.4 VERBATIM. The wording is the experiment;
do not paraphrase it.

Payloads are exactly spec 4.0 - nothing else is sent:

| call | context |
|---|---|
| `build_spec_prompt` | subject; reference diff; enclosing functions at parent |
| `build_mutant_prompt` | subject; region + enclosing functions at parent; reference diff; ONE angle |
| `build_alternate_prompt` | subject; the generated spec; whole parent file(s) |

**The alternate builder must never receive the reference diff.** Assert it: the function does
not take that parameter at all, so the mistake is unrepresentable rather than merely forbidden.

**The leakage lint**: after a spec is generated, reject it if it names any symbol the fix
introduces (identifiers on added lines that are new `def`/`class` names or new assignments).
Record `spec_leaked` and exclude that capsule from the alternate family. `unclear: true` is
likewise excluded, never retried.

**The drift guard**, per family (spec 8): a semantic mutant whose computed diff has any hunk
outside the fix's changed region is `invalid`. An alternate has NO region constraint.
Syntactically invalid Python is `invalid` for both, never `killed`.

CLI: `python generate.py --pilot [--family operator|semantic|alternate|spec] [--limit N] [--dry-run]`

Writes `miner/out/patches/<sha12>/<family>-<nn>.patch`, `miner/out/patches/manifest.jsonl`,
and `miner/out/specs/<sha12>.json`. Manifest fields per spec 7, including `prompt_sha256`,
`context_kind`, `context_chars` and `tool_events`.

---

## Task 5 - THE REVIEW GATE (hard stop)

Generate **3-4 examples per family** on capsules chosen to span the range: a tiny single-hunk
fix, a larger single-file fix, one that adds a new function, and one multi-file fix.

Present to the founder, for each example:
- the capsule, its subject, and the real fix
- the EXACT prompt sent (full text, not a summary)
- the raw response
- the computed diff
- for mutants: `why_wrong`, `distinguishing_input`, `confidence`
- for alternates: the generated spec, the `approach`, and whether the lint passed

**STOP. No further generation until the founder approves the prompts.** This gate exists to
catch a bad prompt at the cost of ~10 calls rather than ~190, and it is the calibration step
council round 4 decision 13 required.

---

## Task 6 - full generation, then execution

Only after Task 5 is approved.

1. Generate every patch for all 30 capsules. ~190 LLM calls, est. $45-55.
2. **Commit the manifest and all patch files to git BEFORE the runner starts.** This makes the
   no-iteration rule physically true: a patch on disk before execution cannot have been revised
   in light of a result.
3. Execute in family order - operator first (5-0), then semantic, then alternates.
4. Report per spec 11 and 12: every prediction G1-G7 scored, `killed` and `killed:regression`
   NEVER pooled, `invalid`/`unstable`/`apparatus` excluded from the kill-rate denominator, every
   rate stated with its denominator inline.

Write `docs/miner/2026-08-17-generation-pilot.md` and append an `AGENTS_LOG.md` entry.

---

## Standing constraints

- **Four statuses, never blurred.** `apparatus` is ours; `invalid` is the generator's; neither
  is a verdict about a capsule.
- **`survived` is the qualifying outcome** for mutants and must never be reached by a missing
  value, an unparsed response, or a patch that failed to apply.
- **No generator iteration.** One prompt, one response, no retry informed by any result.
- **The model never sees the tests.** Enforced by construction: no builder takes them.
- Forbidden files: `screener/metrics.py`, `screener/tierb.py`, `miner/out/validated.jsonl`.
- All 207 existing tests stay green; no assertion weakened.

## Verification gates

| gate | check |
|---|---|
| after Task 1 | region extraction correct on all five shapes, unit-tested |
| after Task 2 | operator selection deterministic; quotas and priority order honoured |
| after Task 3 | a trace containing a tool event is rejected, proven on a fixture |
| after Task 4 | the alternate builder cannot receive the fix; dry run lists the right calls |
| **Task 5** | **founder approves the prompts - hard stop** |
| before Task 6 exec | manifest and patches committed to git |
| end | 207+ tests green; G1-G7 scored; no capsule status changed |
