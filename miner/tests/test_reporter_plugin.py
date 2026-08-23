from __future__ import annotations

import json
import builtins
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from miner import reporter_plugin
from miner.pytest_identity import stable_test_identity


class _Outer:
    class Inner:
        pass


def test_collection_captures_stable_id_without_dynamic_nodeid_repr(tmp_path):
    raw_nodeid = (
        "tests/test_values.py::Outer::test_value[<Thing object at 0x1234>-"
        r"C:\Temp\pytest-of-Srijan\abc]"
    )
    item = SimpleNamespace(
        nodeid=raw_nodeid,
        fspath=Path(tmp_path) / "tests" / "test_values.py",
        originalname="test_value",
        name="test_value[<Thing object at 0x1234>-C:\\Temp]",
        cls=_Outer.Inner,
        callspec=SimpleNamespace(indices={"case": 0}),
    )
    config = SimpleNamespace(rootpath=tmp_path)

    reporter_plugin._STABLE_BY_NODEID.clear()
    reporter_plugin.pytest_collection_modifyitems(config, config, [item])

    expected = stable_test_identity(
        "tests/test_values.py", ("_Outer", "Inner"), "test_value", {"case": 0}
    )
    assert reporter_plugin._STABLE_BY_NODEID[raw_nodeid] == expected
    assert "0x1234" not in expected
    assert "pytest-of-Srijan" not in expected


def test_reporter_emits_raw_selector_and_stable_id_for_each_outcome(tmp_path, monkeypatch):
    report_path = tmp_path / "report.jsonl"
    raw_nodeid = "tests/test_values.py::test_value[dynamic]"
    stable_id = "tests/test_values.py::test_value[case=0]"
    monkeypatch.setattr(reporter_plugin, "_OUT", str(report_path))
    reporter_plugin._STABLE_BY_NODEID.clear()
    reporter_plugin._STABLE_BY_NODEID[raw_nodeid] = stable_id

    reporter_plugin.pytest_runtest_logreport(
        SimpleNamespace(
            nodeid=raw_nodeid,
            when="call",
            outcome="failed",
            longrepr=None,
        )
    )

    record = json.loads(report_path.read_text(encoding="utf-8"))
    assert record["nodeid"] == raw_nodeid
    assert record["stable_id"] == stable_id
    assert record["outcome"] == "failed"


def test_reporter_marks_unmapped_collection_outcome_as_missing_stable_id(tmp_path, monkeypatch):
    report_path = tmp_path / "report.jsonl"
    monkeypatch.setattr(reporter_plugin, "_OUT", str(report_path))
    reporter_plugin._STABLE_BY_NODEID.clear()

    reporter_plugin.pytest_collectreport(
        SimpleNamespace(
            nodeid="tests/test_values.py",
            outcome="failed",
            longrepr=None,
        )
    )

    record = json.loads(report_path.read_text(encoding="utf-8"))
    assert record["nodeid"] == "tests/test_values.py"
    assert record["stable_id"] is None


def test_importerror_fallback_matches_canonical_identity_validation(monkeypatch):
    original_import = builtins.__import__

    def import_without_identity(name, *args, **kwargs):
        if name == "miner.pytest_identity":
            raise ImportError("standalone reporter test")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_identity)
    spec = importlib.util.spec_from_file_location(
        "benchme_reporter_standalone_test",
        Path(reporter_plugin.__file__),
    )
    standalone = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(standalone)

    valid = ("tests/test_values.py", ("Outer",), "test_value", {"case": 0})
    assert standalone.stable_test_identity(*valid) == stable_test_identity(*valid)
    invalid_inputs = [
        ("", (), "test_value", {}),
        ("/tmp/test_values.py", (), "test_value", {}),
        ("tests/test_values.py", ("",), "test_value", {}),
        ("tests/test_values.py", (), "", {}),
        ("tests/test_values.py", (), "test_value", {"case": "zero"}),
    ]
    for invalid in invalid_inputs:
        with pytest.raises(ValueError):
            stable_test_identity(*invalid)
        with pytest.raises(ValueError):
            standalone.stable_test_identity(*invalid)
