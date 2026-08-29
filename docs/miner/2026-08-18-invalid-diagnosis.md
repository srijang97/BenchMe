# Semantic Generation Invalid Records Diagnosis (2026-08-18)

## Executive Summary

Audit of the 31 recorded generation failures (`validation_reason` in `splice_error`, `syntax_error`, `drift_guard`) from the pilot census in `miner/out/patches/manifest.jsonl`.

| Reason Category | Record Count | Ownership | Diagnosis |
|---|---|---|---|
| `splice_error` (Defect 1) | 4 | **Ours (`apparatus`)** | Off-by-one module line count (`source.count(chr(10)) + 1` vs `len(splitlines())`) |
| `splice_error` (Defect 2) | 12 | **Ours (`apparatus`)** | Non-Python code paths offered in prompt header without regions, demanded by splicer |
| `syntax_error` | 9 | **Model's (`invalid`)** | Generator produced malformed indentation, missing blocks, or raw line numbers in code |
| `drift_guard` | 6 | **Model's (`invalid`)** | Generator edited lines outside sent region boundaries |
| **Total** | **31** | **16 Ours / 15 Model's** | **51.6% harness apparatus defect / 48.4% genuine generator non-conformance** |

---

## Detailed Record Inventory (31 Records)

### 1. Harness Defects: Defect 1 — Off-by-one Module Window (4 Records)

- **Ownership**: Ours (`apparatus`)
- **Root Cause**: `miner/regions.py` line 143 calculated `total = source.count(chr(10)) + 1`. Because parent Python files end in trailing newlines, `count(chr(10)) + 1` overcounted file length by 1. For `pydantic/_internal/_validators.py` at parent of `050972eb42e0`, `len(splitlines())` is 423 but line count was set to 424. Emitted region `1-424` failed `splice.splice_regions` validation (`1 <= start <= end <= len(lines)`).
- **Fix**: Replaced `total = source.count(chr(10)) + 1` with `total = len(source.splitlines())`.

| # | Capsule SHA | Family / Angle | Original Reason | Corrected Classification | Re-validation Evidence |
|---|---|---|---|---|---|
| 1 | `050972eb42e0` | `semantic:handle the common case correctly but miss an edge case` | `splice_error` | Harness Apparatus (Defect 1) | Spliced cleanly into valid Python once region end bound was fixed |
| 2 | `050972eb42e0` | `semantic:invert or weaken a condition or boundary` | `splice_error` | Harness Apparatus (Defect 1) | Spliced cleanly into valid Python once region end bound was fixed |
| 3 | `050972eb42e0` | `semantic:fix the symptom rather than the cause` | `splice_error` | Harness Apparatus (Defect 1) | Spliced cleanly into valid Python once region end bound was fixed |
| 4 | `050972eb42e0` | `semantic:handle one input type or shape but not another the fix covers` | `splice_error` | Harness Apparatus (Defect 1) | Spliced cleanly into valid Python once region end bound was fixed |

---

### 2. Harness Defects: Defect 2 — Non-Python Code Paths (12 Records)

- **Ownership**: Ours (`apparatus`)
- **Root Cause**: `miner/generate.py` constructed regions only for files parsing with `ast.parse`. Non-Python files (`.md`, `.yml`) yielded empty regions (`[]`), emitting header lines without region context in prompts while `splice.splice_all` demanded regions for all `code_paths`.
- **Fix**: Restricted `mutable_paths` to files with non-empty rendered regions across prompt construction, `splice_all`, and diff generation. Capsules with zero Python code paths with regions are assigned `not_minable:no_python_code_paths`.
- **Status Choice for Non-Python Only Capsules**: `not_minable:no_python_code_paths` (not `invalid` and not `apparatus`). `not_minable:*` in BenchMe denotes a commit/capsule property outside what the AST region mutation method measures.

| # | Capsule SHA | Family / Angle | Non-Python Path | Corrected Classification | Re-validation Evidence |
|---|---|---|---|---|---|
| 5 | `0d33ece12cd7` | `semantic:handle the common case correctly...` | `docs/concepts/dataclasses.md` | Harness Apparatus (Defect 2) | Respliced 3 Python files cleanly after excluding `.md` |
| 6 | `0d33ece12cd7` | `semantic:invert or weaken a condition...` | `docs/concepts/dataclasses.md` | Harness Apparatus (Defect 2) | Respliced 3 Python files cleanly after excluding `.md` |
| 7 | `0d33ece12cd7` | `semantic:fix the symptom rather than...` | `docs/concepts/dataclasses.md` | Harness Apparatus (Defect 2) | Respliced 3 Python files cleanly after excluding `.md` |
| 8 | `0d33ece12cd7` | `semantic:handle one input type or shape...` | `docs/concepts/dataclasses.md` | Harness Apparatus (Defect 2) | Respliced 3 Python files cleanly after excluding `.md` |
| 9 | `8ff235ae8634` | `semantic:handle the common case correctly...` | `.github/workflows/ci.yml`, `docs-update.yml` | Harness Apparatus (Defect 2) | Respliced `pydantic/types.py` cleanly after excluding `.yml` |
| 10 | `8ff235ae8634` | `semantic:invert or weaken a condition...` | `.github/workflows/ci.yml`, `docs-update.yml` | Harness Apparatus (Defect 2) | Respliced `pydantic/types.py` cleanly after excluding `.yml` |
| 11 | `8ff235ae8634` | `semantic:fix the symptom rather than...` | `.github/workflows/ci.yml`, `docs-update.yml` | Harness Apparatus (Defect 2) | Respliced `pydantic/types.py` cleanly after excluding `.yml` |
| 12 | `8ff235ae8634` | `semantic:handle one input type or shape...` | `.github/workflows/ci.yml`, `docs-update.yml` | Harness Apparatus (Defect 2) | Respliced `pydantic/types.py` cleanly after excluding `.yml` |
| 13 | `095ff12cb95a` | `semantic:handle the common case correctly...` | `docs/concepts/models.md` | Harness Apparatus (Defect 2) | Respliced `pydantic/_internal/_generate_schema.py` cleanly |
| 14 | `095ff12cb95a` | `semantic:invert or weaken a condition...` | `docs/concepts/models.md` | Harness Apparatus (Defect 2) | Respliced `pydantic/_internal/_generate_schema.py` cleanly |
| 15 | `095ff12cb95a` | `semantic:fix the symptom rather than...` | `docs/concepts/models.md` | Harness Apparatus (Defect 2) | Respliced `pydantic/_internal/_generate_schema.py` cleanly |
| 16 | `095ff12cb95a` | `semantic:handle one input type or shape...` | `docs/concepts/models.md` | Harness Apparatus (Defect 2) | Respliced `pydantic/_internal/_generate_schema.py` cleanly |

---

### 3. Genuine Generator Failures: Syntax Errors (9 Records)

- **Ownership**: Model's (`invalid`)
- **Evidence**: Model output failed `ast.parse` validation due to malformed syntax, incorrect indentation, unclosed structures, or echoing line numbers directly into source code lines.

| # | Capsule SHA | Family / Angle | File Path | Error Detail | Classification |
|---|---|---|---|---|---|
| 17 | `02f963cc91e4` | `semantic:handle one input type...` | `pydantic/_internal/_std_types_schema.py` | Line 77: `IndentationError: unindent does not match any outer indentation level` (indented 13 spaces) | Generator Invalid |
| 18 | `9c5eb6e59e3f` | `semantic:handle the common case...` | `pydantic/main.py` | Line 962: `IndentationError: expected an indented block after 'if' statement` | Generator Invalid |
| 19 | `9c5eb6e59e3f` | `semantic:fix the symptom...` | `pydantic/main.py` | Line 962: `IndentationError: unindent does not match any outer indentation level` (2 spaces instead of 4) | Generator Invalid |
| 20 | `05bc5da8b405` | `semantic:invert or weaken...` | `pydantic/_internal/_typing_extra.py` | Line 303: `SyntaxError` — line numbers echoed into code (`  300 def get_model_type_hints(`) | Generator Invalid |
| 21 | `2e454031dd0d` | `semantic:handle the common case...` | `pydantic/type_adapter.py` | Line 316: `SyntaxError` — echoed line number suffix (`  316a*         return...`) | Generator Invalid |
| 22 | `2e454031dd0d` | `semantic:fix the symptom...` | `pydantic/type_adapter.py` | Line 317: `SyntaxError` — bare echoed line marker (`  316 *`) | Generator Invalid |
| 23 | `2e454031dd0d` | `semantic:handle one input...` | `pydantic/type_adapter.py` | Line 321: `SyntaxError` — bare echoed line marker (`  322 *`) | Generator Invalid |
| 24 | `625dd4284b26` | `semantic:invert or weaken...` | `pydantic/main.py` | Line 848: `SyntaxError: invalid syntax` — line numbers merged into code (`8       def __class_getitem__(`) | Generator Invalid |
| 25 | `625dd4284b26` | `semantic:handle one input...` | `pydantic/main.py` | Line 848: `SyntaxError: invalid syntax` — line numbers merged into code (`8       def __class_getitem__(`) | Generator Invalid |

---

### 4. Genuine Generator Failures: Drift Guard Violations (6 Records)

- **Ownership**: Model's (`invalid`)
- **Evidence**: Model modified source code lines outside the boundaries of the sent regions.

| # | Capsule SHA | Family / Angle | File Path | Sent Regions | Drift Location & Description | Classification |
|---|---|---|---|---|---|---|
| 26 | `131cfa73aa6e` | `semantic:handle the common case...` | `pydantic/types.py` | `Region(993, 1000)` | Inserted code before line 993 (outside region) | Generator Invalid |
| 27 | `131cfa73aa6e` | `semantic:invert or weaken...` | `pydantic/types.py` | `Region(993, 1000)` | Inserted code before line 993 (outside region) | Generator Invalid |
| 28 | `131cfa73aa6e` | `semantic:handle one input...` | `pydantic/types.py` | `Region(993, 1000)` | Inserted code before line 993 (outside region) | Generator Invalid |
| 29 | `2e454031dd0d` | `semantic:invert or weaken...` | `pydantic/type_adapter.py` | `Region(4, 44)`, `Region(316, 356)` | Deleted module line 4 and inserted code outside method region | Generator Invalid |
| 30 | `12fde9c8b270` | `semantic:handle the common case...` | `pydantic/_internal/_mock_validator.py` | `Region(31, 40)`, `Region(43, 58)`, `Region(68, 74)` | Inserted code between lines 41-42 (outside all sent regions) | Generator Invalid |
| 31 | `12fde9c8b270` | `semantic:invert or weaken...` | `pydantic/_internal/_mock_validator.py` | `Region(31, 40)`, `Region(43, 58)`, `Region(68, 74)` | Inserted code between lines 41-42 (outside all sent regions) | Generator Invalid |

---

## Verification Test Suite Execution Output

Below is the verbatim terminal output from running the test suite:

```
cd C:\Users\Srijan\Documents\BenchMe\miner ; python -m pytest tests -q
........................................................................ [ 25%]
........................................................................ [ 50%]
........................................................................ [ 75%]
.......................................................................  [100%]
287 passed in 1.50s
```

