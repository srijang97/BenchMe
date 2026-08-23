"""Focused tests for immutable three-generator pipeline records."""

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inference import canonical_json_bytes  # noqa: E402
from pipeline_records import (  # noqa: E402
    LogicalOutcomeKey,
    OutcomeStore,
    classify_outcome,
)


CAPSULE_SHA = "0123456789abcdef0123456789abcdef01234567"
EXPERIMENT_ID = "qwen-three-generator-task2"


def _outcome(**changes):
    value = {
        "experiment_id": EXPERIMENT_ID,
        "capsule_sha": CAPSULE_SHA,
        "family": "spec",
        "sample_index": 0,
        "apparatus_status": "clean",
        "structural_status": "valid",
        "substantive_status": None,
        "hidden_status": None,
        "queue_ms": None,
        "request_id": None,
        "seed": None,
        "raw_response_sha256": "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210",
        "transcript_sha256": None,
        "server_endpoint": "https://model.example.test/v1",
    }
    value.update(changes)
    return value


def test_logical_outcome_key_is_typed_immutable_and_validates_identity():
    key = LogicalOutcomeKey(EXPERIMENT_ID, CAPSULE_SHA, "spec", 0)

    assert key.experiment_id == EXPERIMENT_ID
    assert key.capsule_sha == CAPSULE_SHA
    assert key.family == "spec"
    assert key.sample_index == 0

    with pytest.raises((AttributeError, TypeError)):
        key.family = "alternate"


def test_create_writes_canonical_record_once_and_preserves_explicit_nulls(tmp_path):
    store = OutcomeStore(tmp_path / "inference")
    outcome = _outcome()

    path = store.create(outcome)

    assert path.is_file()
    assert path.parent.is_relative_to(tmp_path / "inference")
    assert path.read_bytes() == canonical_json_bytes(outcome) + b"\n"
    decoded = json.loads(path.read_text(encoding="utf-8"))
    assert decoded["queue_ms"] is None
    assert decoded["request_id"] is None
    assert decoded["seed"] is None
    assert decoded["transcript_sha256"] is None


def test_create_canonical_bytes_are_stable_for_mapping_order(tmp_path):
    first = _outcome()
    second = {key: first[key] for key in reversed(tuple(first))}

    first_path = OutcomeStore(tmp_path / "first").create(first)
    second_path = OutcomeStore(tmp_path / "second").create(second)

    assert first_path.read_bytes() == second_path.read_bytes()


def test_create_refuses_duplicate_logical_key_without_changing_first_bytes(tmp_path):
    store = OutcomeStore(tmp_path / "inference")
    first_path = store.create(_outcome(structural_status="valid"))
    before = first_path.read_bytes()

    with pytest.raises(FileExistsError):
        store.create(_outcome(structural_status="invalid"))

    assert first_path.read_bytes() == before


@pytest.mark.parametrize(
    "changes",
    [
        {"experiment_id": "../escape"},
        {"experiment_id": "CON"},
        {"family": "../escape"},
        {"family": "nested/family"},
        {"capsule_sha": "../escape"},
        {"sample_index": -1},
        {"sample_index": True},
    ],
)
def test_create_rejects_unsafe_logical_key_path_components(tmp_path, changes):
    with pytest.raises((TypeError, ValueError)):
        OutcomeStore(tmp_path / "inference").create(_outcome(**changes))


def test_create_rejects_raw_content_and_credential_bearing_endpoint(tmp_path):
    store = OutcomeStore(tmp_path / "inference")

    with pytest.raises(ValueError, match="raw"):
        store.create(_outcome(raw_response="response bytes"))

    with pytest.raises(ValueError, match="credential"):
        store.create(_outcome(server_endpoint="https://user:password@model.example.test/v1"))


def test_append_event_flushes_a_canonical_line_with_null_telemetry(tmp_path):
    store = OutcomeStore(tmp_path / "inference")
    event = {
        "event": "attempt",
        "experiment_id": EXPERIMENT_ID,
        "capsule_sha": CAPSULE_SHA,
        "family": "spec",
        "sample_index": 0,
        "attempt": 1,
        "queue_ms": None,
        "server_request_id": None,
    }

    returned_path = store.append_event(event)

    assert returned_path == store.events_path
    raw = store.events_path.read_bytes()
    assert raw == canonical_json_bytes(event) + b"\n"
    assert json.loads(raw.decode("utf-8"))["queue_ms"] is None


def test_classification_keeps_four_status_dimensions_independent():
    result = classify_outcome(
        apparatus_status="apparatus",
        structural_status="valid",
        substantive_status=None,
        hidden_status="not_run",
    )

    assert result == {
        "apparatus_status": "apparatus",
        "structural_status": "valid",
        "substantive_status": None,
        "hidden_status": "not_run",
    }
    assert "status" not in result
