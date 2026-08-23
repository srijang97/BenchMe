"""Hermetic tests for the Qwen experiment evidence store."""

import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import experiment  # noqa: E402


SHA256 = "0123456789abcdef" * 4
RUN_ID = "00000000-0000-4000-8000-000000000001"


def _metadata():
    return {
        "started_at": "2026-08-20T12:00:00+00:00",
        "git": {"commit": "0706fd88cf3b12426e567fa6d9ab6359f92fb5b9", "dirty": False},
        "recipe": {"name": "qwen-test", "hash": SHA256},
        "model": {
            "repository": "Qwen/Qwen3.8-27B",
            "revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
            "served_model_alias": "benchme-qwen3.8-27b-bf16",
        },
        "server": {
            "api": "openai-compatible",
            "base_url": "https://user:server-password@example.test/v1?token=query-secret",
        },
        "capsule_source": {"path": "docs/miner/2026-08-15-pilot-capsules.json", "hash": SHA256},
        "requested_jobs": 1,
        "instance_type": "gh200",
        "instance_price_usd_per_hour": 2.29,
        "command_args": [
            "python",
            "miner/generate.py",
            "--token=super-secret-token",
            "--password",
            "super-secret-password",
            "--endpoint",
            "https://user:secret-endpoint-password@example.test/v1",
            "--private-key",
            "C:/secrets/id_rsa",
        ],
        "runtime_versions": {"python": "3.13.0", "vllm": "0.27.1"},
    }


def _attempt(run, *, request_id=None, attempt=1, retry_count=0):
    return {
        "schema_version": 1,
        "experiment_id": run.experiment_id,
        "run_id": run.run_id,
        "request_id": request_id or run.new_request_id(),
        "attempt": attempt,
        "timestamp": "2026-08-20T12:00:01+00:00",
        "prompt_sha256": SHA256,
        "schema_sha256": SHA256,
        "recipe_hash": SHA256,
        "outcome": "completed",
        "retry_count": retry_count,
        "queue_ms": None,
        "server_ttft_ms": None,
        "client_ttft_ms": 12.5,
        "raw_response_sha256": None,
        "raw_path": None,
        "downstream_manifest_path": None,
    }


def test_experiment_id_uses_the_exact_safe_regex():
    assert experiment.EXPERIMENT_ID_PATTERN == r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
    assert experiment.validate_experiment_id("qwen38-27b_bf16.v1") == "qwen38-27b_bf16.v1"
    assert experiment.validate_experiment_id("a") == "a"
    assert experiment.validate_experiment_id("A" * 128) == "A" * 128

    for value in ("", "_starts-with-symbol", "A" * 129, "has space", "has/slash", "has\\slash", "a:b"):
        with pytest.raises(ValueError):
            experiment.validate_experiment_id(value)


@pytest.mark.parametrize(
    "unsafe_id",
    [
        "..",
        "../escape",
        "..\\escape",
        "/absolute",
        "\\absolute",
        "C:\\absolute",
        "CON",
        "con.txt",
        "NUL",
        "COM1",
        "LPT9.log",
    ],
)
def test_experiment_id_rejects_traversal_absolute_device_and_separator_forms(unsafe_id):
    with pytest.raises(ValueError):
        experiment.validate_experiment_id(unsafe_id)


def test_experiment_root_is_injectable_and_cannot_escape(tmp_path):
    root = experiment.experiment_root("pilot-v1", output_root=tmp_path / "inference")

    assert root == tmp_path / "inference" / "pilot-v1"
    assert root.parent == tmp_path / "inference"
    assert ".." not in root.parts

    with pytest.raises(ValueError):
        experiment.experiment_root("../outside", output_root=tmp_path / "inference")


def test_start_run_rejects_a_symlinked_experiment_directory(tmp_path, monkeypatch):
    output_root = tmp_path / "inference"
    output_root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    symlink = output_root / "pilot-v1"
    monkeypatch.setattr(experiment.Path, "is_symlink", lambda path: path == symlink)

    with pytest.raises(ValueError):
        experiment.start_run("pilot-v1", metadata=_metadata(), output_root=output_root)

    assert not (outside / "runs").exists()


def test_run_and_request_ids_are_unique_canonical_uuid4_values():
    run_ids = {experiment.new_run_id() for _ in range(32)}
    request_ids = {experiment.new_request_id() for _ in range(32)}

    assert len(run_ids) == 32
    assert len(request_ids) == 32
    for value in run_ids | request_ids:
        parsed = uuid.UUID(value)
        assert str(parsed) == value
        assert parsed.version == 4
        assert parsed.variant == uuid.RFC_4122


def test_pilot_seed_matches_the_preregistered_algorithm_vectors():
    assert experiment.pilot_seed("0" * 64, 1) == 1174993467
    assert experiment.pilot_seed("0" * 64, 2) == 1408309935
    assert experiment.pilot_seed("f" * 64, 1) == 1156277564
    assert experiment.pilot_seed("abc123" * 10 + "ab", 7) == 1508197270


def test_start_run_creates_isolated_layout_and_complete_run_record(tmp_path):
    run = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=tmp_path / "inference")

    assert run.experiment_dir == tmp_path / "inference" / "pilot-v1"
    assert run.run_dir == run.experiment_dir / "runs" / run.run_id
    assert run.run_json_path == run.run_dir / "run.json"
    assert run.calls_path == run.run_dir / "calls.jsonl"
    assert run.raw_dir == run.run_dir / "raw"
    assert run.run_json_path.is_file()
    assert run.calls_path.is_file()
    assert run.raw_dir.is_dir()
    assert all(path.is_relative_to(run.experiment_dir) for path in (run.run_json_path, run.calls_path, run.raw_dir))

    record = json.loads(run.run_json_path.read_text(encoding="utf-8"))
    assert record["schema_version"] == 1
    assert record["experiment_id"] == "pilot-v1"
    assert record["run_id"] == run.run_id
    assert record["started_at"] == _metadata()["started_at"]
    assert record["git"] == _metadata()["git"]
    assert record["recipe"] == _metadata()["recipe"]
    assert record["model"] == _metadata()["model"]
    assert record["server"]["api"] == "openai-compatible"
    assert record["capsule_source"] == _metadata()["capsule_source"]
    assert record["requested_jobs"] == 1
    assert record["instance_type"] == "gh200"
    assert record["instance_price_usd_per_hour"] == 2.29
    assert record["runtime_versions"] == _metadata()["runtime_versions"]

    serialized = run.run_json_path.read_text(encoding="utf-8")
    for secret in (
        "super-secret-token",
        "super-secret-password",
        "secret-endpoint-password",
        "server-password",
        "query-secret",
        "id_rsa",
    ):
        assert secret not in serialized
    assert record["command_args"] != _metadata()["command_args"]


def test_run_json_is_exclusive_and_never_rewritten(tmp_path):
    first = experiment.start_run(
        "pilot-v1",
        metadata=_metadata(),
        output_root=tmp_path / "inference",
        run_id=RUN_ID,
    )
    before = first.run_json_path.read_bytes()

    with pytest.raises(FileExistsError):
        experiment.start_run(
            "pilot-v1",
            metadata={**_metadata(), "requested_jobs": 8},
            output_root=tmp_path / "inference",
            run_id=RUN_ID,
        )

    assert first.run_json_path.read_bytes() == before


def test_append_attempts_is_canonical_append_only_and_preserves_nulls(tmp_path):
    run = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=tmp_path / "inference")
    first = _attempt(run, attempt=1, retry_count=0)
    second = _attempt(run, request_id=first["request_id"], attempt=2, retry_count=1)

    assert experiment.append_attempts(run.calls_path, [first, second]) == 2
    raw = run.calls_path.read_bytes()
    lines = raw.splitlines()
    assert len(lines) == 2
    assert raw.endswith(b"\n")
    assert b": " not in raw
    assert json.loads(lines[0].decode("utf-8"))["queue_ms"] is None
    assert json.loads(lines[0].decode("utf-8"))["server_ttft_ms"] is None
    assert json.loads(lines[1].decode("utf-8"))["retry_count"] == 1
    assert json.loads(lines[0].decode("utf-8")) == first


@pytest.mark.parametrize(
    "missing_field",
    [
        "schema_version",
        "experiment_id",
        "run_id",
        "request_id",
        "attempt",
        "timestamp",
        "prompt_sha256",
        "schema_sha256",
        "recipe_hash",
        "outcome",
        "retry_count",
    ],
)
def test_append_attempts_rejects_missing_mandatory_fields_without_partial_write(tmp_path, missing_field):
    run = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=tmp_path / "inference")
    row = _attempt(run)
    del row[missing_field]

    with pytest.raises(ValueError):
        experiment.append_attempts(run.calls_path, [row])

    assert run.calls_path.read_bytes() == b""


@pytest.mark.parametrize("field", ["schema_version", "attempt", "retry_count"])
def test_append_attempts_rejects_bool_values_where_integers_are_required(tmp_path, field):
    run = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=tmp_path / "inference")
    row = _attempt(run)
    row[field] = True

    with pytest.raises(ValueError):
        experiment.append_attempts(run.calls_path, [row])

    assert run.calls_path.read_bytes() == b""


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", "not-a-uuid"),
        ("request_id", "../../escape"),
        ("experiment_id", "../escape"),
        ("prompt_sha256", "not-a-sha256"),
        ("schema_sha256", ""),
        ("recipe_hash", None),
        ("outcome", None),
        ("retry_count", -1),
    ],
)
def test_append_attempts_fails_closed_on_invalid_identity_hash_outcome_or_retry(tmp_path, field, value):
    run = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=tmp_path / "inference")
    row = _attempt(run)
    row[field] = value

    with pytest.raises(ValueError):
        experiment.append_attempts(run.calls_path, [row])

    assert run.calls_path.read_bytes() == b""


def test_store_raw_hashes_exact_utf8_bytes_and_returns_repo_relative_ignored_path(tmp_path):
    run = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=tmp_path / "inference")
    text = "héllo\n```python\nvalue = 'é'\n```\n"
    expected_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

    relative_path = run.store_raw(text)
    stored = run.raw_dir / expected_hash
    stored_with_suffix = run.raw_dir / f"{expected_hash}.txt"

    assert relative_path == (
        Path("miner/out/inference/pilot-v1/runs") / run.run_id / "raw" / f"{expected_hash}.txt"
    ).as_posix()
    assert not Path(relative_path).is_absolute()
    assert stored_with_suffix.read_bytes() == text.encode("utf-8")
    assert not stored.exists()


def test_store_raw_deduplicates_identical_bytes_and_verifies_collisions(tmp_path):
    run = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=tmp_path / "inference")
    text = "same bytes"

    first = run.store_raw(text)
    second = run.store_raw(text)
    assert first == second
    assert len(list(run.raw_dir.glob("*.txt"))) == 1

    target = run.raw_dir / f"{hashlib.sha256(text.encode('utf-8')).hexdigest()}.txt"
    target.write_bytes(b"different bytes")
    with pytest.raises(ValueError, match="collision"):
        run.store_raw(text)


@pytest.mark.skipif(os.name != "nt", reason="Windows path-length regression")
def test_store_raw_supports_phase2_evidence_paths_over_260_characters(tmp_path):
    raw_root = tmp_path / ("e" * 150)
    target = raw_root / (hashlib.sha256(b"long-path").hexdigest() + ".txt")
    assert len(str(target)) > 260

    relative_path = experiment.store_raw(raw_root, "long-path")

    with open(experiment._filesystem_path(target), "rb") as handle:
        assert handle.read() == b"long-path"
    assert relative_path.endswith(target.name)


def test_two_runs_under_one_experiment_have_separate_calls_and_raw_directories(tmp_path):
    output_root = tmp_path / "inference"
    first = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=output_root)
    second = experiment.start_run("pilot-v1", metadata=_metadata(), output_root=output_root)

    assert first.experiment_dir == second.experiment_dir
    assert first.run_id != second.run_id
    assert first.run_dir != second.run_dir
    assert first.raw_dir != second.raw_dir

    first_row = _attempt(first)
    second_row = _attempt(second)
    first.append_attempts([first_row])
    second.append_attempts([second_row])
    assert len(first.calls_path.read_text(encoding="utf-8").splitlines()) == 1
    assert len(second.calls_path.read_text(encoding="utf-8").splitlines()) == 1
    assert json.loads(first.run_json_path.read_text(encoding="utf-8"))["run_id"] == first.run_id
    assert json.loads(second.run_json_path.read_text(encoding="utf-8"))["run_id"] == second.run_id
