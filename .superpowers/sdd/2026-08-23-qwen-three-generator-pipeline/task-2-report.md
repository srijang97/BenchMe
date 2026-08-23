# Task 2 Report: Typed Immutable Pipeline Records and Single-Attempt Specification Recipe

Worktree: `C:\Users\Srijan\Documents\BenchMe\.worktrees\qwen-dsh-prototype`

Branch: `codex/qwen-dsh-prototype`

Base: `e2af120`

## RED evidence

### Pipeline-record gate

Command:

```text
python -m pytest miner/tests/test_pipeline_records.py -q
```

Output:

```text
ERROR collecting miner/tests/test_pipeline_records.py
ModuleNotFoundError: No module named 'pipeline_records'
1 error in 0.10s
```

This was the intended pre-implementation failure because the production
module did not yet exist.

### Single-attempt recipe gate

Command:

```text
python -m pytest miner/tests/test_inference.py::test_single_attempt_nonthinking_recipe_changes_only_retry_limit_from_v2 -q
```

Output:

```text
F                                                                        [100%]
1 failed in 0.09s
FileNotFoundError: .../miner/recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json
```

This was the intended failing contract test before adding the v3 recipe.

## GREEN evidence

Commands:

```text
python -m pytest miner/tests/test_pipeline_records.py miner/tests/test_inference.py -q
python -m py_compile miner/pipeline_records.py
git diff --check
```

Output:

```text
..................................                                       [100%]
34 passed in 0.13s
```

`py_compile` and `git diff --check` exited 0. Git emitted only its normal
working-copy LF/CRLF normalization warnings; no whitespace errors were
reported.

Recipe hashes verified by `inference.load_recipe`:

- v2: `09140fe22a70161f95d17a32d732c9024e0796ab3a9832cbc18ba59d6c3933ed`
- v3: `75d7faf34d814551a5005ed89ee742e82d9650f453901b26af5049ab4786d94c`

## Changed files

- `miner/pipeline_records.py`
- `miner/tests/test_pipeline_records.py`
- `miner/recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json`
- `miner/tests/test_inference.py`
- `docs/miner/qwen-inference-records.md`
- This report: `.superpowers/sdd/2026-08-23-qwen-three-generator-pipeline/task-2-report.md`

No other paths were edited. `miner/generate.py` was not touched.

## Design notes

- `LogicalOutcomeKey` is a frozen typed dataclass. It reuses
  `experiment.validate_experiment_id`, validates the 40-character lowercase
  capsule commit SHA and safe family path component, and rejects boolean or
  negative sample indices.
- `OutcomeStore.create()` derives the path from the logical key under
  `<experiment_id>/outcomes/<family>/<capsule_sha>/<sample_index>.json`, uses
  canonical JSON bytes, exclusive binary creation, flush, and `os.fsync`.
  Duplicate logical keys therefore fail without changing the first record.
- `OutcomeStore.append_event()` writes one canonical JSONL event to
  `events.jsonl`, under a cross-process advisory lock, with flush and fsync
  before returning. Null telemetry remains JSON `null`.
- Raw response/transcript bodies are rejected at this record boundary; only
  lowercase SHA-256 references are accepted. Credential-bearing endpoint URLs
  are rejected so they cannot enter evidence.
- `classify_outcome()` returns exactly the independent
  `apparatus_status`, `structural_status`, `substantive_status`, and
  `hidden_status` fields. No composite status is introduced.
- The v3 recipe is recursively identical to v2 except
  `retry.max_attempts: 3 -> 1`; the canonical hashes consequently differ.

## Self-review

- Scope: only the five owned implementation/test/document paths and this
  required report were changed. Existing worktree edits and commits were
  preserved.
- TDD: the record test collection failed before `pipeline_records.py` existed;
  the recipe contract failed before the v3 recipe existed; the focused union
  then passed with 34 tests.
- Safety: existing experiment-root validation is used for the derived outcome
  directory, path components are not caller-supplied, record creation is
  exclusive, and historical records are not moved or rewritten.
- Authorization: no live model, SSH, Lambda, Docker, full-suite run, AGENTS
  log edit, push, PR, merge, or `generate.py` change was performed.

## Concerns

No unresolved concerns within the Task 2 scope. Integration with
`generate.py` is intentionally deferred to the later pipeline task, and the
full repository suite was intentionally not run per the task brief.
