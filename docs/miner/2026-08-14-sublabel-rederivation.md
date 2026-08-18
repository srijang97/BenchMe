# Sub-label re-derivation - `import_block_kind` repaired and 30 candidates re-measured

**Date**: 2026-08-14 - **Agent**: codex agent 1 - **Spec**: `docs/superpowers/specs/2026-08-14-import-block-kind-design.md`

## Headline

| | before | after |
|---|---|---|
| `other` | 29 of 30 | **0 of 30** |
| `missing_symbol` | 1 of 30 | **27 of 30** |
| `missing_module` | - | **2 of 30** |
| `exception:PydanticSchemaGenerationError` | - | **1 of 30** |
| `unparsed` | - | 0 of 30 |

All 30 labels come from a fresh container run reading the pytest reporter plugin's full
message. Zero apparatus, zero errors, zero unparsed. Denominator on every line above is the
30 candidates whose last recorded status is `rejected:base_import_blocked`.

## The near-miss probe now has its denominator

**27 of 30** `rejected:base_import_blocked` candidates are `missing_symbol` - the class where
the probe of the adjudication spec section 5.4 is mechanical: declare the missing name,
implement nothing, re-run. If the tests still pass, the oracle only checked that a name
exists and the capsule is worthless; if they fail, the oracle tests real behaviour and the
capsule can be promoted on evidence.

Stated against the other denominators this project uses, because 27 of 30 sounds larger than
it is: **27 of 691** enumerated candidates, **27 of 506** adjudicated. Against a corpus of 402
validated capsules, a successful probe would promote at most 27 - a ~6.7% increase - but its
value is not the count. It is the **first oracle-strength control this project has ever run**.

The symbols are real and specific: `StringConstraints`, `JsonValue`, `Discriminator`,
`FailFast`, `SocketPath`, `UnsupportedFieldAttributeWarning`, `ValidateAs`. Each is a name the
commit adds and the base state lacks, which is exactly the shape the stub probe needs.

## Predictions: 8 of 8 held

Committed in the spec before Stage A ran.

| # | prediction | outcome |
|---|---|---|
| P1 | `8e98bc0a6637` returns `missing_symbol` | HELD - `NameError: name 'DeferBuildClass' is not defined` |
| P2 | `c94049b44368` returns `exception:PydanticSchemaGenerationError` | HELD - exactly |
| P3 | `other` falls to 0 of 30 | HELD |
| P4 | `unparsed` is 0 of 30 | HELD |
| P5 | `missing_symbol` + `missing_module` exceed 15 of 30 | HELD - 29 of 30 |
| P6 | at least 1 `missing_module` | HELD - 2 of 30 |
| P7 | `syntax_error` is 0 of 30 | HELD |
| P8 | no candidate changes STATUS | HELD - `validated.jsonl` byte-identical (2,506,387) before and after |

P1 is the known-answer control: the one candidate whose stored message already named its cause,
used to prove the harness reproduces a known answer rather than inventing one.

A caution against reading 8 of 8 as validation of the method: these predictions were made
**after** the measurement of pytest's output shapes, so P3, P4 and P7 were close to
mechanical. P2 and P6 were the ones that could have failed.

## What the measurement overturned

### The bug

`import_block_kind` parsed `msg.split(":", 1)[0].rsplit(".", 1)[-1]`. On pytest's real
multi-line import-error message the first colon belongs to `Hint:`, yielding the token `Hint`
- neither a Warning suffix nor a known name, so it fell to `other`. 29 of 30 cases.

pytest emits **three** shapes, not one. Measured on ten synthetic collection failures:

- `ImportError`/`ModuleNotFoundError`: multi-line wrapper, root cause on the last line, `E   ` prefixed
- every other module-level exception: single line, `ExcName: message`
- `SyntaxError`: multi-line raw traceback, no wrapper, no `Hint:`

One rule handles all three: take the LAST `^E` line if any exists, else the FIRST line.

### The stored data was worse than the parser

The 27 records that persisted a message stored only `extract_first_collect_error`'s output -
nodeid, colon, first line. Running the OLD parser over those 27 yields the token `py` (from
`test_types.py`) **27 times out of 27**. Not even `Hint`. Running the NEW parser over them
yields `unparsed` 30 of 30, which is the honest answer and the reason a re-run was required.

### `--tb=no` did not destroy the evidence

An audit concluded the root cause was unrecoverable because the miner runs `--tb=no`. That is
true of pytest's terminal output and **false of the plugin's capture**, which is what
`adjudicate` reads. Measured by running one failing import three times, varying only `--tb`:
the plugin's JSONL message was **byte-identical at 560 chars / 8 lines** in all three, root
cause included, while pytest's stdout dropped it under `--tb=no`.

Confirmed causally in pytest's source: `_pytest.python.importtestmodule` builds the message
with a hardcoded `getrepr(style="short")` and never consults the display flag.

**So the loss was ours, at the storage step, not pytest's at the display step.** `runner.py`
now persists `before_collect_messages` - the full untruncated message per before-side collect
error - so the next audit does not need containers at all.

## Two things worth carrying forward

**`missing_module` at 2 of 30 may be misfiled.** `bd2b5249a284` blocked on
`No module named 'pydantic._internal._mock_val_ser'` and `e2c2e811e3ca` on
`No module named 'pydantic.experimental.arguments_schema'`. If a block is caused by an absent
module rather than by the commit, `rejected:base_import_blocked` may be the wrong verdict and
`not_minable:*` the right one. Deliberately out of scope here - P8 forbids status changes in
this work - but it is now visible, which it was not while all 29 read `other`.

**The `warning_as_error` class has zero members.** The adjudication spec named it as one of two
verified shapes, citing `aa7705f7`. Across all 30 it appears 0 times. `aa7705f7` validated in
the v2 sweep rather than being rejected, so it is not in this population - the class is
unpopulated here, not disproven.

## Method

Only the before side was re-run: parent checkout, core-pin alignment, the commit's test patch
and nothing else. The code patch was never applied and the after side was never run, because
the `rejected:base_import_blocked` verdict already established that the after side cleared.
Re-running it would re-litigate a settled verdict.

Results are in `miner/out/rederived.jsonl`, a new append-only file. `validated.jsonl` was
never written to. Nine quarter images were built (eight new); all reported anchored.
