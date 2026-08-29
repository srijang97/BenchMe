# `import_block_kind` repair and sublabel re-derivation - design

**Date**: 2026-08-14 - **Author**: codex agent 1 (claude-opus-5 via Codex) - **Status**: approved design, not yet implemented
**Corpus repo**: `pydantic` - **Depends on**: `docs/superpowers/specs/2026-08-12-miner-adjudication-and-sweep-design.md` section 4.2, `docs/council/ROUND_02_SYNTHESIS.md`

Fixes the sub-label that misreports 29 of 30 `rejected:base_import_blocked` cases as
`other`, and re-derives the 30 sublabels on evidence rather than on a corrected guess.
That breakdown is the denominator for deciding whether the near-miss probe of the
adjudication spec section 5.4 is worth building.

---

## 1. Scope

**In scope**

1. Replace `adjudicate.import_block_kind`'s message parse with one driven by measured pytest output.
2. Widen what the record persists so the root cause survives for future audits.
3. Re-derive the 30 sublabels by re-running the before side in quarter containers.
4. Extend the sublabel taxonomy where the measurement showed the current three are insufficient.

**Not in scope**

- The near-miss probe itself (section 5.4 of the adjudication spec). This work produces its denominator.
- Any change to the `rejected:base_import_blocked` verdict. The class is decided before
  this function is called; only its sub-label changes.
- Retrying the 27 infrastructure `error` records. Separate item.
- Any change to `screener/metrics.py` or `screener/tierb.py`.

---

## 2. What was measured, and what it overturned

Three probes ran before any code was designed. This is the step whose absence caused the defect.

### 2.1 pytest emits three shapes, not one

Measured by building a synthetic project provoking ten distinct collection failures and
reading the reporter plugin's own JSONL.

| shape | structure | root cause located |
|---|---|---|
| `ImportError` / `ModuleNotFoundError` | multi-line, pytest wrapper header | last line, prefixed `E   ` |
| every other exception at module level | single line, `ExcName: message` | offset 0 |
| `SyntaxError` | multi-line raw traceback, no wrapper, no `Hint:` | last line, prefixed `E   ` |

The wrapper is emitted by `_pytest.python.importtestmodule`, verified in that function's source:

```
ImportError while importing test module '<path>'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
...
E   ImportError: cannot import name 'MissingName' from 'existing_pkg' (...)
```

**Why the current parser fails.** It computes `msg.split(":", 1)[0].rsplit(".", 1)[-1]`.
On the wrapper shape the first colon belongs to `Hint:`, so the head token is `Hint` -
neither a Warning suffix nor a known name, so it falls to `other`. Traced directly against
the real stored strings; reproduced exactly.

**A second, worse failure on stored data.** The 27 records that persisted a message stored
only `extract_first_collect_error`'s output - the nodeid, a colon, and the FIRST LINE:

```
tests/test_types.py: ImportError while importing test module '/work/5d5b8af26ba9/tests/test_types.py'.
```

Running the current parser over all 27 yields the head token `py` (from `test_types.py`)
**27 times out of 27**. Not even `Hint`. The stored form is doubly unparseable.

### 2.2 `ModuleNotFoundError` is mislabelled by construction

Line 1 of the wrapper always says `ImportError`, whatever the subclass. Any first-line
parse calls a `ModuleNotFoundError` an `ImportError`. These mean different things here -
a missing symbol from an existing module is intrinsic to the commit; a missing MODULE is
more often an environment fact - so they must not be collapsed.

### 2.3 The warning class is module-qualified

Measured: `test_g_warningerror.MyExperimentalWarning: ...`, not the bare class name. The
existing `rsplit(".", 1)` handles this, but by accident. The replacement must do it deliberately.

### 2.4 The finding that changed the plan: `--tb=no` does NOT destroy the evidence

An audit concluded the root cause was unrecoverable because the miner runs `--tb=no`. That
is true of pytest's terminal output and **false of the plugin's capture**, which is what
`adjudicate` actually reads. Measured by running one failing import three times, varying
only `--tb`:

| run | plugin JSONL message | contains `cannot import name` | in pytest stdout |
|---|---|---|---|
| `--tb=no` | 560 chars, 8 lines | **yes** | no |
| `--tb=short` | 560 chars, 8 lines | yes | yes |
| `--tb=long` | 560 chars, 8 lines | yes | yes |

Byte-for-byte identical across all three. Confirmed causally in pytest's source:
`importtestmodule` builds the message with a hardcoded `getrepr(style="short")` and never
consults the display flag.

**Consequence**: no pytest flag change is needed. The re-run is cheap and the loss was ours -
`extract_first_collect_error` truncated to `splitlines()[0]` before storing.

**This supersedes the audit's stated conclusion** that 29 of 30 required a container re-run
*with traceback output restored*. The re-run is still required - the full message was never
written to disk - but the reason is truncation at storage, not suppression at source.

---

## 3. The replacement parser

### 3.1 Contract

`import_block_kind(records, cleared) -> str`. Unchanged signature, unchanged call site,
unchanged purity. Sub-label only: the `rejected:base_import_blocked` verdict is already
decided when this runs, and no return value may change a verdict.

### 3.2 Algorithm, derived from the measurement

1. Select `records` where `when == "collect"` and `nodeid in cleared`.
2. For each, extract the **root-cause line**: the LAST line matching `^E\s+` if any such
   line exists; otherwise the FIRST line. This is the single rule that handles all three
   measured shapes, because the wrapper and SyntaxError shapes both terminate in `E   `
   and the single-line shape has no `E   ` line at all.
3. From that line, take the exception token: text before the first `:`, then `rsplit(".", 1)[-1]`
   to strip module qualification, stripped of the `E` prefix and whitespace.
4. Classify on the token. First match wins:
   - endswith `Warning` -> `warning_as_error`
   - `ModuleNotFoundError` -> `missing_module`
   - `ImportError`, `AttributeError`, `NameError` -> `missing_symbol`
   - `SyntaxError` -> `syntax_error`
   - any other recognised token -> `exception:<Token>`
   - nothing parseable -> `unparsed`

### 3.3 Taxonomy changes, and why each is forced by evidence

| label | status | justification |
|---|---|---|
| `missing_symbol` | kept | the class the near-miss probe can act on |
| `warning_as_error` | kept | measured on `aa7705f7` |
| `missing_module` | **new** | line 1 cannot distinguish it; collapsing it into `missing_symbol` would inflate the probe's denominator with cases the probe cannot fix |
| `syntax_error` | **new** | structurally distinct shape, measured |
| `exception:<Name>` | **new** | `c94049b44368` blocked on `PydanticSchemaGenerationError` - a real cause with no honest home in the old three |
| `other` | **retired** | it conflated "we parsed it and it is none of the above" with "our parser failed" - the exact `other:unparsed` defect that cost half the first batch |
| `unparsed` | **new** | names OUR failure as ours, per standing rule 6 |

Retiring `other` is the point of the taxonomy change. `exception:<Name>` follows
`outcomes.label`'s existing convention, so the two label vocabularies stay consistent.

### 3.4 What must not happen

`unparsed` must never be defaulted toward a qualifying outcome, and no sub-label may be
inferred from the nodeid or the filename. A sub-label we cannot derive is reported as
underivable. Standing rule: never default a missing or unparseable value to a qualifying outcome.

---

## 4. Persist the evidence

The re-run is needed only because the message was truncated before storage. Fixing the
parser without fixing that leaves the next audit equally blind.

- `runner._measure` gains `before_collect_messages`: a mapping of nodeid to the FULL
  untruncated plugin message, for before-side collect errors only.
- `extract_first_collect_error` is left alone. It feeds a human-readable reason string and
  its truncation is correct there. This adds a channel rather than changing one.
- Bounded: before-side collect errors only, which is single-digit per candidate in every
  observed case. Full-suite pass-2 messages are not persisted.

---

## 5. Re-derivation run

30 candidates across 9 quarters: 2023Q3 (8), 2023Q4 (6), 2024Q1 (3), 2024Q2 (2), 2024Q3 (3),
2024Q4 (1), 2025Q1 (4), 2025Q3 (2), 2025Q4 (1).

**Only `benchme-miner/pydantic:2023q3` still exists locally.** Eight quarter images must be
rebuilt. That is the dominant cost, not the pytest runs.

Staged, with a checkpoint between each:

- **Stage A - 2023Q3, 8 candidates.** Image already exists. Validates the whole path cheaply.
- **Stage B - 2025Q1 + 2025Q3, 6 candidates.** Includes `8e98bc0a6637`, the one candidate whose
  stored `first_collect_error` already names its cause (`NameError: name 'DeferBuildClass' is
  not defined`). It is the **known-answer control**: it must come back `missing_symbol`.
- **Stage C - remaining 16 across 6 quarters.**

Only the before side is needed. The `rejected:base_import_blocked` verdict already
established that the after side cleared; re-running it would re-litigate a settled verdict.

Records are append-only and last-write-wins. Corrections create a new version; nothing is
rewritten in place.

---

## 6. Predictions, committed before the run

Written here BEFORE Stage A executes. A divergence is a finding to diagnose, not a number to adjust.

| # | prediction | basis |
|---|---|---|
| P1 | `8e98bc0a6637` returns `missing_symbol` | its stored message already names a `NameError` |
| P2 | `c94049b44368` returns `exception:PydanticSchemaGenerationError` | stored message names it; not a Warning, not an import |
| P3 | `other` falls to 0 of 30 | the label is retired |
| P4 | `unparsed` is 0 of 30 | every record should carry a plugin message with a parseable root-cause line |
| P5 | `missing_symbol` + `missing_module` together exceed 15 of 30 | 25 of 27 stored messages carry the ImportError wrapper |
| P6 | at least 1 of 30 returns `missing_module` | pydantic-core skew and optional deps appear across 13 quarters |
| P7 | `syntax_error` is 0 of 30 | a syntax error in a merged pydantic commit is implausible |
| P8 | no candidate changes STATUS | this work touches sub-labels only |

P8 is the safety property. If any candidate's status moves, the change has exceeded its
scope and must be stopped and diagnosed.

---

## 7. Testing

- **One unit test per measured shape**, using the VERBATIM captured messages as fixtures -
  all ten shapes, not the two the old spec imagined.
- The three regression fixtures that specifically encode this defect: the wrapper shape must
  not yield `Hint`; the stored-truncated shape must not yield `py`; a `ModuleNotFoundError`
  must not yield `missing_symbol`.
- A test that `unparsed` is returned for an empty or absent message, and that no input
  produces a status change.
- `adjudicate.py`'s existing import-guard test must stay green: the module may not import
  `subprocess`, `quarters`, `record` or `tierb`.
- All 164 existing tests stay green. No assertion may be weakened to accommodate a new label.

---

## 8. Success criteria

1. The ten measured shapes each classify correctly, by unit test.
2. 30 of 30 sublabels re-derived from a real plugin message; `unparsed` reported honestly if any fail.
3. Every prediction in section 6 either holds or has a written diagnosis.
4. No candidate's status changes (P8).
5. The 164 existing tests stay green.
6. `missing_symbol` has a defensible count - the near-miss probe's denominator, stated with
   its numerator and denominator inline.

---

## 9. Open questions this design does not settle

- **Whether the near-miss probe is worth building.** That is what this produces the input for.
- **Whether `missing_module` candidates are `not_minable` rather than `rejected:*`.** If a
  block is caused by an absent module rather than by the commit, the verdict itself may be
  wrong. Deliberately out of scope: it changes a verdict, and P8 forbids that here. Flag it
  if the count is non-trivial.
- **The import-placement inconsistency** of adjudication spec section 4.2 - same task, different
  verdict depending on where the author typed `import`. Still resolved only by the probe.
