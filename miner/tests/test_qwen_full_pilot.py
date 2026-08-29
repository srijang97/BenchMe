from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from miner import qwen_full_pilot as pilot
from miner import qwen_runtime_attestation as attestation


EVIDENCE_ROOT = (
    Path(__file__).resolve().parents[1]
    / "out"
    / "qwen-pipeline-rd"
    / "qwen38-task5-v6-revision-attestation-r3"
    / "remote-evidence"
)


def _preserved_container_and_image() -> tuple[dict, dict]:
    container_path = next(EVIDENCE_ROOT.glob("container-inspect-*.json"))
    image_path = next(EVIDENCE_ROOT.glob("image-inspect-*.json"))
    return json.loads(container_path.read_text()), json.loads(image_path.read_text())


def test_replay_of_preserved_runtime_attestation_accepts_the_real_docker_shape():
    payload = pilot.replay_preserved_attestation(EVIDENCE_ROOT)

    assert payload["image_digest"] == attestation.IMAGE_DIGEST_REF
    assert payload["runtime"]["actual_command"][0:2] == ["vllm", "serve"]
    assert payload["runtime"]["resolved_executable"] == "/usr/local/bin/vllm"
    assert payload["runtime"]["model_mount"]["rw"] is False
    assert payload["runtime"]["blob_mount"]["rw"] is False
    assert payload["http"]["served_model_root"] == attestation.MODEL_CONTAINER_PATH
    assert attestation.validate_attestation_payload(payload)["schema_version"] == "qwen-runtime-attestation-v1"


def test_runtime_attestation_rejects_non_exact_resolution_and_writable_mounts():
    container, image = _preserved_container_and_image()

    bad_path = json.loads(json.dumps(container))
    bad_path["Path"] = "/usr/bin/vllm"
    with pytest.raises(attestation.AttestationError, match="path|executable"):
        attestation.validate_runtime_inspect(bad_path, image)

    bad_path = json.loads(json.dumps(container))
    bad_path["Config"]["Env"] = [item for item in bad_path["Config"]["Env"] if not item.startswith("PATH=")]
    with pytest.raises(attestation.AttestationError, match="PATH|resolution"):
        attestation.validate_runtime_inspect(bad_path, image)

    bad_mount = json.loads(json.dumps(container))
    bad_mount["HostConfig"]["Mounts"][0]["ReadOnly"] = False
    with pytest.raises(attestation.AttestationError, match="read-only|mount"):
        attestation.validate_runtime_inspect(bad_mount, image)

    bad_mount = json.loads(json.dumps(container))
    bad_mount["Mounts"][0]["RW"] = True
    with pytest.raises(attestation.AttestationError, match="read-only|mount"):
        attestation.validate_runtime_inspect(bad_mount, image)


def test_full_pilot_plan_freezes_exact_counts_order_treatment_and_tripwire():
    plan = pilot.build_full_pilot_plan()

    assert plan.experiment_id == "qwen38-full30-standard-dsh-v1"
    assert plan.counts == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    assert plan.jobs == {"spec": 4, "alternate": 4, "semantic": 4}
    assert plan.attempts_per_key == 1
    assert plan.retries == 0
    assert plan.treatment["alternate"]["max_model_steps"] == 32
    assert plan.treatment["alternate"]["max_response_tokens"] == 16384
    assert plan.treatment["alternate"]["wall_timeout_seconds"] == 1800
    assert plan.treatment["alternate"]["image"] == (
        "benchme-dsh:qwen-dsh-optimized-64b4144-20260822@"
        "sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3"
    )
    assert plan.treatment_hashes["alternate"] != plan.treatment_hashes["semantic"]
    assert len(plan.logical_keys) == 186
    assert len(plan.outcome_identities) == 186
    assert all(
        set(identity) == {
            "key",
            "destination",
            "terminal_row",
            "raw_session_root",
            "authoritative_diff",
            "evidence_root",
            "identity_sha256",
        }
        for identity in plan.outcome_identities
    )
    assert all(identity["destination"] == identity["terminal_row"] for identity in plan.outcome_identities)
    assert len({identity["identity_sha256"] for identity in plan.outcome_identities}) == 186
    assert len({key.as_mapping().__repr__() for key in plan.logical_keys}) == 186
    assert [key.family for key in plan.logical_keys[:30]] == ["spec"] * 30
    assert [key.family for key in plan.logical_keys[30:66]] == ["alternate"] * 36
    assert [key.family for key in plan.logical_keys[66:]] == ["semantic"] * 120
    assert plan.tripwire_capsule_shas == (
        "02f963cc91e4363c3ebaaa2754c2af3c46999368",
        "0ca1cf2649fc2f0d7fa795a65d9c84aef62ef462",
        "09d2036f872e5ab2a8df229c6315311d2ec454b9",
    )
    assert len(plan.tripwire_capsule_shas) == 3
    assert plan.frozen_callable_count == 18


def test_plan_dry_run_makes_no_subprocess_or_output_root_calls(monkeypatch, capsys, tmp_path):
    def forbidden(*args, **kwargs):
        raise AssertionError(f"live/process call in dry-run: {args!r}")

    monkeypatch.setattr(subprocess, "run", forbidden)
    assert pilot.main(["plan", "--dry-run"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["dry_run"] is True
    assert payload["counts"] == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    assert payload["logical_key_count"] == 186
    assert payload["tripwire_capsules"] == list(pilot.build_full_pilot_plan().tripwire_capsule_shas)
    assert not list(tmp_path.iterdir())


def test_prepare_refuses_an_existing_destination_before_any_materialization(tmp_path):
    destination = tmp_path / "prepared"
    destination.mkdir()
    marker = destination / "user-owned.txt"
    marker.write_text("preserve", encoding="utf-8")

    with pytest.raises(FileExistsError, match="destination"):
        pilot.prepare_full_pilot_plan(pilot.build_full_pilot_plan(), destination)

    assert marker.read_text(encoding="utf-8") == "preserve"
