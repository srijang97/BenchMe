# `import_block_kind` repair - implementation plan

**Spec**: `docs/superpowers/specs/2026-08-14-import-block-kind-design.md`
**Date**: 2026-08-14 - **Orchestrator**: codex agent 1 - **Workers**: DeepSeek V4 Flash, Muse Spark 1.2

Five tasks. Tasks 1 and 2 have disjoint write sets and ran in parallel.

---

## Task 1 - replace the parser  (DONE)

**Owns**: `miner/adjudicate.py` (the `import_block_kind` function only), `miner/tests/test_adjudicate.py`

Implement spec section 3.2. Root-cause line = LAST `^E\s+` line if any, else FIRST line; strip the
`E` prefix only where present; token before the first colon, then `rsplit(".", 1)[-1]`.
Classify: `Warning` suffix -> `warning_as_error`; `ModuleNotFoundError` -> `missing_module`;
`ImportError`/`AttributeError`/`NameError` -> `missing_symbol`; `SyntaxError` -> `syntax_error`;
plausible exception name -> `exception:<Name>`; otherwise `unparsed`. `other` is retired.

**Fixtures**: the ten verbatim measured shapes. **Regressions**: wrapper must not yield `Hint`;
stored-truncated form must not yield `py`; `ModuleNotFoundError` must not yield `missing_symbol`;
empty and `None` yield `unparsed`.

**Result**: 182 tests pass (from 164). Ten of ten shapes classify correctly, verified independently
by the orchestrator. The retired `other` fallback test was migrated to assert `unparsed` on the
same input - preserved, not weakened.

---

## Task 2 - persist the full message  (DONE)

**Owns**: `miner/runner.py` (before-side record building in `_measure`), `miner/tests/test_runner.py`

Add `before_collect_messages`: nodeid -> FULL untruncated plugin message, before side only, set only
when before-side collect errors exist. `outcomes.extract_first_collect_error` is NOT modified - its
truncation is correct for the human-readable reason string. This adds a channel, it does not change one.

**Result**: +4 tests, all green. Diff reviewed by the orchestrator: additive, before-side only,
no status logic added, `None` message handled.

---

## Task 3 - re-derivation harness  (IN PROGRESS)

**Owns**: `miner/rederive_sublabels.py` (new), writes `miner/out/rederived.jsonl` (new)

Re-runs the BEFORE side only, in the quarter container, for candidates whose last status is
`rejected:base_import_blocked`. Reuses existing miner machinery rather than reimplementing it.
Never writes to `validated.jsonl`; never writes a status field. Append-only, last-write-wins.

**Stage A**: 2023Q3, 8 candidates, image already present locally.

---

## Task 4 - staged re-derivation  (PENDING)

- Stage A: 2023Q3 (8). Cheap - image exists.
- Stage B: 2025Q1 + 2025Q3 (6). Contains the known-answer control `8e98bc0a6637`, which must
  return `missing_symbol`. Requires two image builds.
- Stage C: the remaining 16 across 6 quarters. Six image builds.

Checkpoint between each stage. Eight quarter images need rebuilding; that is the dominant cost.

---

## Task 5 - score predictions and report  (PENDING)

Score P1-P8 from spec section 6. Every divergence gets a written diagnosis, not an adjusted number.
Write `docs/miner/2026-08-14-sublabel-rederivation.md`, append an `AGENTS_LOG.md` session entry, and
add a Contested/Superseded row for the retired `other` label and for the `--tb=no` claim this work
overturned.

---

## Verification gates

- All existing tests stay green at every step; no assertion weakened.
- `adjudicate.py` stays pure - the import guard test must not be touched.
- P8: no candidate's status changes. If one does, stop and diagnose.
- Every rate reported with its denominator inline.
