# Wheel Caching, Pre-Docker Filtering & 4-Quarter Validation Pilot Plan

**Date**: 2026-08-12
**Target Branch**: `feat/miner-adjudication`
**Goal**: Unblock post-2025-11-10 quarters by pre-filtering `no_pytest_tests` pre-Docker, caching `pydantic-core` wheels for in-container skew resolution, executing a 4-quarter validation pilot (2025Q4-2026Q3), and generating a detailed HTML report.

---

## Task 1: Stage 1 Pre-Docker `no_pytest_tests` Filtering

**Files:**
- Modify `miner/candidates.py`
- Modify `miner/tests/test_candidates.py`
- Modify `miner/tests/test_runner.py`

**Requirements:**
- Update `candidates.not_minable_reason` to accept candidate file lists (or candidate dict). If candidate has `test_files` (or `files`) and every file matching `metrics.is_test_file` is in `NON_PYTEST_TEST_DIRS` (e.g. `tests/typechecking/`, `tests/mypy/`), return `"no_pytest_tests"`.
- Update `enumerate_candidates` to apply `not_minable_reason` including `no_pytest_tests`.
- Ensure all pre-filtered candidates carry `anchored = None` and `anchor = None`.
- Tests: Add unit tests verifying `no_pytest_tests` pre-filtering in `test_candidates.py` and `test_runner.py`.

---

## Task 2: `pydantic-core` Wheel Caching and In-Container Skew Resolution

**Files:**
- Modify `miner/quarters.py`
- Modify `miner/runner.py`
- Modify `miner/tests/test_runner.py`

**Requirements:**
- In `quarters.py`: Find all unique `pydantic-core` pins across candidates for the requested quarter in `CANDIDATES`. Pre-download matching wheels into `/opt/miner/wheels` during `build_quarter_image` (e.g., `uv pip download --dest /opt/miner/wheels pydantic-core==...`).
- In `runner.py`: Inside `_measure` or `validate_one`, check candidate's pinned `pydantic-core` version. If candidate's pin differs from `pydantic_core.__version__`, run `uv pip install --system --no-index --find-links /opt/miner/wheels pydantic-core==<candidate_pin>`.
- Tests: Unit tests in `test_runner.py` verifying wheel download command formation and in-container pin alignment logic.

---

## Task 3: 4-Quarter Validation Pilot Execution & Verification

**Files:**
- Output files: `miner/out/candidates.jsonl`, `miner/out/validated.jsonl`

**Requirements:**
- Re-enumerate candidates: `python miner/mine.py enumerate` to stamp updated `not_minable` reasons.
- Execute validation pilot across 4 post-migration quarters:
  - `python miner/mine.py validate --quarter 2025Q4 --limit 10 --force`
  - `python miner/mine.py validate --quarter 2026Q1 --limit 10 --force`
  - `python miner/mine.py validate --quarter 2026Q2 --limit 10 --force`
  - `python miner/mine.py validate --quarter 2026Q3 --limit 10 --force`
- Run `python miner/compare_rerun.py` to confirm apparatus rate < 10% across the 40 pilot candidates.

---

## Task 4: Detailed HTML Report Generation

**Files:**
- Create `docs/miner/2026-08-12-pilot-outcomes-report.html`

**Requirements:**
- Standalone HTML report styled cleanly with modern CSS.
- Include executive summary, 4-quarter apparatus rate breakdown (before vs after), candidate status distribution tables, version-skew resolution evidence, determinism metrics, and readiness assessment for Task 7 full sweep.
