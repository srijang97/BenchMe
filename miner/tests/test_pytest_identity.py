from __future__ import annotations

import pytest

from miner.pytest_identity import (
    StableStatusMap,
    UnstableTestIdentity,
    stable_status_map,
    stable_test_identity,
)


def _outcome(nodeid, stable_id, status):
    return {"nodeid": nodeid, "stable_id": stable_id, "status": status}


def test_stable_identity_uses_structure_and_sorted_callspec_indices():
    first = stable_test_identity(
        r"tests\test_values.py",
        ("Outer", "Inner"),
        "test_value",
        {"z_case": 2, "a_case": 0},
    )
    second = stable_test_identity(
        "tests/test_values.py",
        ("Outer", "Inner"),
        "test_value",
        {"a_case": 0, "z_case": 2},
    )

    assert first == "tests/test_values.py::Outer::Inner::test_value[a_case=0,z_case=2]"
    assert second == first


def test_dynamic_parameter_repr_does_not_change_stable_identity():
    raw_nodeids = (
        "tests/test_values.py::test_value[<Thing object at 0x000001AA>]",
        "tests/test_values.py::test_value[C:\\Temp\\pytest-of-Srijan\\abc]",
        "tests/test_values.py::test_value[/tmp/pytest-of-srijan/uuid-1234]",
        "tests/test_values.py::test_value[{'b', 'a'}]",
    )

    stable_ids = [
        stable_test_identity("tests/test_values.py", (), "test_value", {"case": 0})
        for _raw_nodeid in raw_nodeids
    ]

    assert stable_ids == ["tests/test_values.py::test_value[case=0]"] * 4
    assert all(raw not in stable_ids[0] for raw in raw_nodeids)


def test_stable_status_map_preserves_collected_items_and_statuses():
    mapped = stable_status_map(
        [
            _outcome("tests/test_x.py::test_a[0]", "x::a[case=0]", "passed"),
            _outcome("tests/test_x.py::test_a[1]", "x::a[case=1]", "failed"),
        ]
    )

    assert isinstance(mapped, StableStatusMap)
    assert len(mapped.entries) == 2
    assert mapped.statuses == {"x::a[case=0]": "passed", "x::a[case=1]": "failed"}
    assert mapped.raw_nodeids == {
        "x::a[case=0]": ("tests/test_x.py::test_a[0]",),
        "x::a[case=1]": ("tests/test_x.py::test_a[1]",),
    }


def test_stable_status_map_rejects_missing_stable_id():
    with pytest.raises(UnstableTestIdentity, match="missing stable_id"):
        stable_status_map([_outcome("tests/test_x.py::test_a", None, "passed")])


def test_stable_status_map_rejects_two_raw_items_colliding_on_one_stable_id():
    with pytest.raises(UnstableTestIdentity, match="collision"):
        stable_status_map(
            [
                _outcome("tests/test_x.py::test_a[0]", "x::a[case=0]", "passed"),
                _outcome("tests/test_x.py::test_a[1]", "x::a[case=0]", "passed"),
            ]
        )


def test_stable_status_map_rejects_cardinality_change():
    with pytest.raises(UnstableTestIdentity, match="cardinality"):
        stable_status_map(
            [_outcome("tests/test_x.py::test_a", "x::a", "passed")],
            expected_count=2,
        )
