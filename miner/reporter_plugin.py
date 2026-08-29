"""Installed INTO the quarter container and loaded by pytest as `-p
benchme_reporter`. Never imported by the miner itself -- `miner/outcomes.py`
reads the JSONL this writes.

Why a plugin rather than parsing pytest's output:

  * `report.nodeid` is pytest's own node id, verbatim. Reconstructing one from
    JUnit XML means turning `classname="tests.test_x"` back into a path, and
    the XML carries no `file` attribute to check that guess against.
    Parametrised ids also legitimately contain " - " and nested brackets
    (measured: `test_param[1-x - y]`, `test_param[2-p[q]]`), which every
    text-scraping approach has to re-solve.
  * `report.when` gives the execution phase directly. An AttributeError raised
    inside a test body is `when="call"`; a broken fixture is `when="setup"`.
    That distinction is the whole admission gate and it is not recoverable
    from a short-summary line.
  * `longrepr.reprcrash.message` is never truncated to terminal width, so the
    COLUMNS/CI workaround stops being load-bearing.
  * These hooks fire regardless of the terminal reporter, so a plugin like
    pytest-pretty replacing the summary block can no longer blind the miner.

Appends, never truncates: the caller passes a fresh path per run.

The last thing written is a `sessionfinish` record, and `outcomes.parse_report`
REQUIRES it. Without a terminator a report that stopped mid-session at a clean
line boundary parses as a smaller-but-valid set of outcomes, the candidate's
oracle test is simply missing from `before`, and the run books
`rejected:unchanged` -- our crash wearing the shape of a verdict about the
commit. The terminator makes "the session ran to the end" a checkable fact
rather than an assumption.

Its PRESENCE is not sufficient, which is why it carries `exitstatus`. pytest
calls `pytest_sessionfinish` from `wrap_session`'s `finally` whenever
`pytest_sessionstart` ran -- including on ExitCode.INTERRUPTED (2) and
ExitCode.INTERNAL_ERROR (3) -- so a session that dies mid-run writes some
records AND the terminator. `runner._pytest` gates on the recorded status
(`outcomes.OK_EXIT_STATUSES`) and books apparatus for anything else.
"""
import json
import os
from collections.abc import Mapping
from pathlib import Path


def _standalone_stable_test_identity(path, class_chain, function_name,
                                     callspec_indices):
    if not isinstance(path, str) or not path:
        raise ValueError("test path must be a non-empty string")
    normalized = path.replace("\\", "/")
    if normalized.startswith("/") or any(
            part == ".." for part in normalized.split("/")):
        raise ValueError("test path must be repository-relative")
    parts = [part for part in normalized.split("/")
             if part not in ("", ".")]
    if not parts:
        raise ValueError("test path must be a non-empty relative path")
    if not isinstance(function_name, str) or not function_name:
        raise ValueError("test function name must be a non-empty string")
    if not isinstance(class_chain, (tuple, list)):
        raise ValueError("class chain must be a tuple or list")
    classes = []
    for name in class_chain:
        if not isinstance(name, str) or not name:
            raise ValueError("class names must be non-empty strings")
        classes.append(name)
    if callspec_indices is None:
        callspec_indices = {}
    if not isinstance(callspec_indices, Mapping):
        raise ValueError("callspec indices must be a mapping")

    identity = "::".join(["/".join(parts), *classes, function_name])
    if callspec_indices:
        rendered = []
        for name, index in sorted(callspec_indices.items(),
                                  key=lambda pair: str(pair[0])):
            if not isinstance(name, str) or not name:
                raise ValueError(
                    "callspec parameter names must be non-empty strings")
            if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                raise ValueError(
                    "callspec indices must be non-negative integers")
            rendered.append(f"{name}={index}")
        identity += "[" + ",".join(rendered) + "]"
    return identity


try:
    from miner.pytest_identity import stable_test_identity
except ImportError:  # pragma: no cover - the installed container plugin is standalone
    stable_test_identity = _standalone_stable_test_identity

_OUT = os.environ.get("BENCHME_REPORT", "/tmp/benchme-report.jsonl")
_STABLE_BY_NODEID = {}


def _class_chain(item):
    cls = getattr(item, "cls", None)
    if cls is None:
        return ()
    return tuple(cls.__qualname__.split("."))


def _item_path(item, config):
    root = Path(str(config.rootpath)).resolve()
    path = Path(str(item.fspath)).resolve()
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        # Keep the collection failure visible to stable_status_map rather than
        # deriving an identity from a dynamic node-id parameter representation.
        return ""


def _stable_id_for_item(item, config):
    callspec = getattr(item, "callspec", None)
    indices = getattr(callspec, "indices", {}) if callspec is not None else {}
    function_name = getattr(item, "originalname", None)
    if not function_name:
        function_name = str(getattr(item, "name", "")).split("[", 1)[0]
    return stable_test_identity(
        _item_path(item, config),
        _class_chain(item),
        function_name,
        indices,
    )


def pytest_sessionstart(session):
    _STABLE_BY_NODEID.clear()


def pytest_collection_modifyitems(session, config, items):
    for item in items:
        try:
            stable_id = _stable_id_for_item(item, config)
        except (TypeError, ValueError, AttributeError):
            stable_id = None
        _STABLE_BY_NODEID[item.nodeid] = stable_id


def _message(report):
    crash = getattr(report.longrepr, "reprcrash", None)
    if crash is not None:
        return crash.message
    return str(report.longrepr) if report.longrepr is not None else None


def _emit(record):
    with open(_OUT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def pytest_runtest_logreport(report):
    # A passing setup/teardown is noise: three records per green test would
    # triple a 6,400-test full-suite report for nothing.
    if report.outcome == "passed" and report.when != "call":
        return
    _emit({"kind": "test", "nodeid": report.nodeid,
           "stable_id": _STABLE_BY_NODEID.get(report.nodeid),
           "when": report.when, "outcome": report.outcome,
           "message": _message(report)})


def pytest_collectreport(report):
    if report.outcome == "failed":
        _emit({"kind": "collect", "nodeid": report.nodeid,
               "stable_id": _STABLE_BY_NODEID.get(report.nodeid),
               "when": "collect", "outcome": "failed",
               "message": _message(report)})


def pytest_sessionfinish(session, exitstatus):
    # The terminator. Its ABSENCE is one signal and its `exitstatus` is the
    # other -- see the module docstring and outcomes.parse_report. int()
    # because pytest passes an ExitCode enum on modern versions and a bare int
    # on older ones, and json.dumps of an IntEnum is version-dependent noise we
    # do not want in the report.
    _emit({"kind": "sessionfinish", "exitstatus": int(exitstatus)})
