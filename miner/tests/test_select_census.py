"""Unit tests for miner/select_census.py -- the census selection.

Selects every validated capsule not in the pilot (30) or held-out (50) sets.
Every fixture below is built in memory; the real corpus, pilot file, held-out
file, and network are never touched, and Docker is never required.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import predictors  # noqa: E402
import select_census  # noqa: E402


def make_record(
    sha,
    quarter="2023Q3",
    sla=5,
    tla=20,
    n_files=2,
    f2p_count=3,
    p2p_count=5,
    parent="parent_sha",
    status="validated",
):
    """A plausible record dict for testing."""
    return {
        "sha": sha,
        "parent": parent,
        "quarter": quarter,
        "status": status,
        "f2p": [f"tests/test_mod.py::test_fn_{i}" for i in range(f2p_count)] if f2p_count > 0 else [],
        "files": [f"pydantic/src{i}.py" for i in range(n_files)],
        "source_files": [f"pydantic/src{i}.py" for i in range(n_files)],
        "source_lines_added": sla,
        "test_lines_added": tla,
        "n_files": n_files,
        "p2p_count": p2p_count,
    }


def build_census_fixture():
    """Build a mock fixture with pilot, holdout, valid, invalid, and empty f2p capsules."""
    records = []
    # 5 pilot capsules
    pilot_shas = set()
    for i in range(5):
        sha = f"pilot_sha_{i:02d}"
        pilot_shas.add(sha)
        records.append(make_record(sha=sha, quarter="2023Q3"))

    # 5 holdout capsules
    holdout_shas = set()
    for i in range(5):
        sha = f"holdout_sha_{i:02d}"
        holdout_shas.add(sha)
        records.append(make_record(sha=sha, quarter="2023Q4"))

    # 10 census candidate capsules (validated + non-empty f2p) across 2 quarters
    census_shas = set()
    for i in range(6):
        sha = f"census_q1_sha_{i:02d}"
        census_shas.add(sha)
        records.append(make_record(sha=sha, quarter="2023Q3"))
    for i in range(4):
        sha = f"census_q2_sha_{i:02d}"
        census_shas.add(sha)
        records.append(make_record(sha=sha, quarter="2024Q1"))

    # Non-eligible records: status != validated, or f2p empty
    records.append(make_record(sha="invalid_status_sha", status="rejected"))
    records.append(make_record(sha="empty_f2p_sha", f2p_count=0))

    expected_pool = {
        "validated_count": 20,  # 5 pilot + 5 holdout + 10 census candidates
        "pilot_count": 5,
        "holdout_count": 5,
        "pool_size": 10,
    }
    return records, pilot_shas, holdout_shas, census_shas, expected_pool


def records_input_validated(records):
    return {
        r["sha"]
        for r in records
        if r.get("status") == "validated" and r.get("f2p")
    }


def test_zero_overlap_with_pilot_and_holdout():
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    res = select_census.select_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        expected_pool=expected_pool,
    )
    selected_shas = {c["sha"] for c in res["capsules"]}
    assert selected_shas.isdisjoint(pilot), "Selected set must have zero overlap with pilot set"
    assert selected_shas.isdisjoint(holdout), "Selected set must have zero overlap with holdout set"


def test_count_equals_pool_minus_both_excluded():
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    res = select_census.select_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        expected_pool=expected_pool,
    )
    assert len(res["capsules"]) == expected_pool["pool_size"]
    assert len(res["capsules"]) == len(records_input_validated(records) - pilot - holdout)
    assert {c["sha"] for c in res["capsules"]} == expected_census


def test_every_selected_sha_is_validated_with_nonempty_f2p():
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    res = select_census.select_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        expected_pool=expected_pool,
    )
    rec_by_sha = {r["sha"]: r for r in records}
    for cap in res["capsules"]:
        sha = cap["sha"]
        assert sha in rec_by_sha
        rec = rec_by_sha[sha]
        assert rec.get("status") == "validated"
        assert len(rec.get("f2p", [])) > 0


def test_output_shape_matches_heldout_keys_exactly():
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    res = select_census.select_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        expected_pool=expected_pool,
    )
    required_capsule_keys = {
        "sha",
        "parent",
        "quarter",
        "f2p",
        "source_files",
        "band",
        "source_lines_added",
        "test_lines_added",
        "n_oracle_tests",
        "n_files",
        "p2p_count",
    }
    for cap in res["capsules"]:
        assert set(cap.keys()) == required_capsule_keys

    required_header_keys = {
        "selection_rule",
        "script",
        "retraction_note",
        "validated_count",
        "pilot_count",
        "holdout_count",
        "pool_size",
        "census_count",
        "quarters_count",
        "generated_at",
    }
    assert required_header_keys.issubset(set(res["header"].keys()))


def test_dry_run_default_writes_nothing(tmp_path):
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    out_path = tmp_path / "docs" / "miner" / "2026-08-20-census-capsules.json"
    res = select_census.write_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        output_path=out_path,
        apply=False,
        expected_pool=expected_pool,
    )
    assert res["written"] is False
    assert not out_path.exists()


def test_apply_refuses_overwrite_without_force(tmp_path):
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    out_path = tmp_path / "docs" / "miner" / "2026-08-20-census-capsules.json"
    select_census.write_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        output_path=out_path,
        apply=True,
        expected_pool=expected_pool,
    )
    assert out_path.exists()

    with pytest.raises(SystemExit) as exc_info:
        select_census.write_census(
            records_input=records,
            pilot_input=pilot,
            holdout_input=holdout,
            output_path=out_path,
            apply=True,
            force=False,
            expected_pool=expected_pool,
        )
    assert "force" in str(exc_info.value)


def test_force_allows_overwrite(tmp_path):
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    out_path = tmp_path / "docs" / "miner" / "2026-08-20-census-capsules.json"
    select_census.write_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        output_path=out_path,
        apply=True,
        expected_pool=expected_pool,
    )
    res = select_census.write_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        output_path=out_path,
        apply=True,
        force=True,
        expected_pool=expected_pool,
    )
    assert res["written"] is True
    assert out_path.exists()


def test_pool_contract_fails_loudly():
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    wrong_pool = dict(expected_pool, pool_size=999)
    with pytest.raises(SystemExit) as exc_info:
        select_census.select_census(
            records_input=records,
            pilot_input=pilot,
            holdout_input=holdout,
            expected_pool=wrong_pool,
        )
    assert "moved" in str(exc_info.value) or "expected" in str(exc_info.value)


def test_retraction_note_in_header():
    records, pilot, holdout, expected_census, expected_pool = build_census_fixture()
    res = select_census.select_census(
        records_input=records,
        pilot_input=pilot,
        holdout_input=holdout,
        expected_pool=expected_pool,
    )
    header = res["header"]
    assert "retraction_note" in header
    assert "RETRACTED" in header["retraction_note"]
    assert "Fisher p = 1.0000" in header["retraction_note"]

