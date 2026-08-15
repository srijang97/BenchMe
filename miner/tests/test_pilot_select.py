"""Unit tests for pilot selection logic in pilot_select.py.

All fixtures are built in memory. Real dataset files are not read during tests.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pilot_select  # noqa: E402


def make_candidate(
    sha: str,
    status: str = "validated",
    f2p_count: int = 1,
    quarter: str = "2023Q3",
    failure_label: str = "assertion",
    parent: str = "parent_sha",
):
    f2p_list = [f"test_mod.py::test_fn_{i}" for i in range(f2p_count)]
    failure_labels = {node: failure_label for node in f2p_list}
    return {
        "sha": sha,
        "parent": parent,
        "status": status,
        "quarter": quarter,
        "f2p": f2p_list,
        "failure_labels": failure_labels,
        "source_files": ["src/module.py"],
    }


def build_in_memory_fixture():
    records = []
    # Bucket 1 (1 test): 25 candidates across quarters and labels
    for i in range(25):
        quarter = f"2023Q{(i % 4) + 1}"
        label = "assertion" if i % 2 == 0 else "exception:ValueError"
        records.append(
            make_candidate(
                sha=f"b1_sha_{i:03d}",
                status="validated",
                f2p_count=1,
                quarter=quarter,
                failure_label=label,
            )
        )

    # Bucket 2 (2-5 tests): 15 candidates
    for i in range(15):
        quarter = f"2024Q{(i % 4) + 1}"
        label = "type_error" if i % 2 == 0 else "expectation"
        records.append(
            make_candidate(
                sha=f"b2_sha_{i:03d}",
                status="validated",
                f2p_count=3,
                quarter=quarter,
                failure_label=label,
            )
        )

    # Bucket 3 (6+ tests): 10 candidates
    for i in range(10):
        quarter = f"2025Q{(i % 4) + 1}"
        label = "missing_api" if i % 2 == 0 else "exception:KeyError"
        records.append(
            make_candidate(
                sha=f"b3_sha_{i:03d}",
                status="validated",
                f2p_count=8,
                quarter=quarter,
                failure_label=label,
            )
        )

    # Add non-validated candidates with unique SHAs
    records.append(make_candidate(sha="nv_apparatus", status="apparatus", f2p_count=1))
    records.append(make_candidate(sha="nv_error", status="error", f2p_count=1))
    records.append(make_candidate(sha="nv_rejected", status="rejected:unstable", f2p_count=1))
    records.append(make_candidate(sha="nv_not_minable", status="not_minable:no_pytest", f2p_count=1))

    return records


def test_bucket_quotas_exactly_19_8_3_and_sum_30():
    fixture = build_in_memory_fixture()
    result = pilot_select.select_pilot_capsules(fixture)

    assert result["header"]["bucket_quotas"] == {
        "1_test": 19,
        "2-5_tests": 8,
        "6+_tests": 3,
        "total": 30,
    }

    capsules = result["capsules"]
    assert len(capsules) == 30

    b1 = [c for c in capsules if c["bucket"] == "1_test"]
    b2 = [c for c in capsules if c["bucket"] == "2-5_tests"]
    b3 = [c for c in capsules if c["bucket"] == "6+_tests"]

    assert len(b1) == 19
    assert len(b2) == 8
    assert len(b3) == 3


def test_repeated_calls_are_identical_and_order_independent():
    fixture = build_in_memory_fixture()
    res1 = pilot_select.select_pilot_capsules(fixture)
    res2 = pilot_select.select_pilot_capsules(fixture)

    assert res1["capsules"] == res2["capsules"]

    # Reversing fixture order of distinct candidates must yield identical selection
    reversed_fixture = list(reversed(fixture))
    res3 = pilot_select.select_pilot_capsules(reversed_fixture)
    assert res1["capsules"] == res3["capsules"]


def test_non_validated_capsules_never_selected():
    fixture = build_in_memory_fixture()
    result = pilot_select.select_pilot_capsules(fixture)
    selected_shas = {c["sha"] for c in result["capsules"]}

    assert "nv_apparatus" not in selected_shas
    assert "nv_error" not in selected_shas
    assert "nv_rejected" not in selected_shas
    assert "nv_not_minable" not in selected_shas


def test_last_write_wins_filtering():
    log_records = [
        make_candidate(sha="sha_became_apparatus", status="validated", f2p_count=1),
        make_candidate(sha="sha_became_apparatus", status="apparatus", f2p_count=1),
        make_candidate(sha="sha_became_validated", status="error", f2p_count=1),
        make_candidate(sha="sha_became_validated", status="validated", f2p_count=1),
    ]
    result = pilot_select.select_pilot_capsules(log_records)
    selected_shas = {c["sha"] for c in result["capsules"]}

    assert "sha_became_apparatus" not in selected_shas
    assert "sha_became_validated" in selected_shas


def test_json_round_trip():
    fixture = build_in_memory_fixture()
    result = pilot_select.select_pilot_capsules(fixture)

    dumped = json.dumps(result)
    loaded = json.loads(dumped)

    assert loaded == result


def test_dominant_failure_label_helpers():
    assert pilot_select.get_dominant_failure_label(None) == "unknown"
    assert pilot_select.get_dominant_failure_label({}) == "unknown"

    fl1 = {"t1": "assertion", "t2": "assertion", "t3": "expectation"}
    assert pilot_select.get_dominant_failure_label(fl1) == "assertion"

    # Alphabetical tie breaker
    fl2 = {"t1": "expectation", "t2": "assertion"}
    assert pilot_select.get_dominant_failure_label(fl2) == "assertion"

    # Count tie breaker
    fl3 = {"t1": "type_error", "t2": "assertion", "t3": "type_error"}
    assert pilot_select.get_dominant_failure_label(fl3) == "type_error"


def test_write_pilot_capsules(tmp_path):
    fixture = build_in_memory_fixture()
    out_file = tmp_path / "out" / "pilot_capsules.json"
    res = pilot_select.write_pilot_capsules(fixture, output_path=out_file)

    assert out_file.exists()
    with open(out_file, encoding="utf-8") as fh:
        data = json.load(fh)

    assert data == res
    assert len(data["capsules"]) == 30
