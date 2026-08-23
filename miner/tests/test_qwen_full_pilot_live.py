from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from miner import qwen_full_pilot as pilot
from miner import qwen_full_pilot_live as live


def test_fresh_callable_specs_bind_to_handoff_rows_not_historical_plan_text():
    plan = pilot.build_full_pilot_plan()
    first = plan.callable_capsule_shas[0]
    second = plan.callable_capsule_shas[1]
    source = SimpleNamespace(
        rows=(
            {"sha": first, "alternate_callable": True, "eligible": True, "spec": "fresh-first"},
            {"sha": second, "alternate_callable": True, "eligible": False, "spec": ""},
        ),
        entries={first: "fresh-first"},
    )

    selected, unusable = live.select_fresh_callable_specs(plan, source)

    assert selected == {first: "fresh-first"}
    assert unusable == (second, *plan.callable_capsule_shas[2:])
    assert selected[first] != plan.callable_specs[first]


def test_tripwire_partition_is_exactly_six_alternate_and_twelve_semantic_cases():
    plan = pilot.build_full_pilot_plan()
    rows = [
        {"case_id": ":".join((key.experiment_id, key.capsule_sha, key.family, str(key.sample_index))), "family": key.family, "capsule_sha": key.capsule_sha}
        for key in plan.logical_keys
        if key.family in {"alternate", "semantic"}
    ]

    tripwire, remaining = live.partition_tripwire(rows, plan)

    assert len([row for row in tripwire if row["family"] == "alternate"]) == 6
    assert len([row for row in tripwire if row["family"] == "semantic"]) == 12
    assert len(tripwire) == 18
    assert len(remaining) == 138
    assert {row["case_id"] for row in tripwire}.isdisjoint({row["case_id"] for row in remaining})


def test_live_root_must_be_absent_before_creation(tmp_path: Path):
    root = tmp_path / "qwen38-full30-standard-dsh-v1"
    live.require_absent_root(root)
    root.mkdir()

    with pytest.raises(FileExistsError, match="refusing existing live root"):
        live.require_absent_root(root)


def test_attempted_empty_root_gets_a_fresh_versioned_physical_root(tmp_path: Path):
    root = tmp_path / "qwen38-full30-standard-dsh-v1"
    root.mkdir()

    fresh = live.choose_local_root(root)

    assert fresh == tmp_path / "qwen38-full30-standard-dsh-v1-r2"
    assert not fresh.exists()


def test_terminal_accounting_requires_all_186_unique_logical_keys():
    plan = pilot.build_full_pilot_plan()
    rows = [key.as_mapping() | {"terminal": True} for key in plan.logical_keys]

    summary = live.audit_terminal_accounting(plan, rows)

    assert summary == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    with pytest.raises(ValueError, match="duplicate or missing"):
        live.audit_terminal_accounting(plan, rows[:-1] + [rows[0]])


def test_unusable_fresh_callable_rows_create_two_terminal_rows_without_cases():
    plan = pilot.build_full_pilot_plan()

    rows = live.spec_unusable_terminal_rows(plan, plan.callable_capsule_shas[:2])

    assert len(rows) == 4
    assert all(row["terminal_status"] == "spec_unusable" for row in rows)
    assert {row["family"] for row in rows} == {"alternate"}
    assert {row["sample_index"] for row in rows} == {1, 2}


def test_remote_root_selector_uses_a_non_arithmetic_scoped_probe(monkeypatch):
    calls = []

    def fake_ssh(key, host, command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess([], 0, "qwen38-full30-standard-dsh-v1\n", "")

    monkeypatch.setattr(live, "_run_ssh", fake_ssh)
    assert str(live._remote_root_choice("key", "ubuntu@host")) == "/opt/benchme/runs/qwen38-full30-standard-dsh-v1-2"
    assert calls and "$( (" not in calls[0] and "$((" not in calls[0]
    assert "ls -1d" in calls[0]


def test_qwen_membership_probe_uses_json_and_does_not_reconnect_attached_container(monkeypatch):
    calls = []

    def fake_ssh(key, host, command, **kwargs):
        calls.append(command)
        if "NetworkSettings.Networks" in command:
            return subprocess.CompletedProcess([], 0, '{"benchme-qwen-private":{}}\n', "")
        if "network inspect" in command and "--format" in command:
            return subprocess.CompletedProcess([], 0, "true\n", "")
        if "docker inspect --format" in command:
            return subprocess.CompletedProcess([], 0, "running\n", "")
        raise AssertionError(command)

    monkeypatch.setattr(live, "_run_ssh", fake_ssh)
    operations = []
    assert live._remote_network_and_qwen("key", "ubuntu@host", operations) is False
    assert not any("network connect" in command for command in calls)
    assert any("{{json .NetworkSettings.Networks}}" in command for command in calls)


def test_stale_active_manifest_is_moved_into_the_scoped_attempt_root(monkeypatch):
    calls = []

    def fake_ssh(key, host, command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess([], 0, "", "")

    monkeypatch.setattr(live, "_run_ssh", fake_ssh)
    live._preserve_stale_active_manifest("key", "ubuntu@host", "/opt/benchme/runs/qwen38-full30-standard-dsh-v1-r3")

    assert calls
    assert "active-snapshot-manifest.json" in calls[0]
    assert "mv" in calls[0]
    assert "/opt/benchme/runs/qwen38-full30-standard-dsh-v1-r3" in calls[0]
    assert " rm " not in calls[0]


def test_qwen_health_wait_retries_transport_until_ready(monkeypatch):
    calls = []
    responses = [subprocess.CompletedProcess([], 7, "", "not ready"), subprocess.CompletedProcess([], 0, "ok\n", "")]

    def fake_ssh(key, host, command, **kwargs):
        calls.append(command)
        return responses.pop(0)

    monkeypatch.setattr(live, "_run_ssh", fake_ssh)
    monkeypatch.setattr(live.time, "sleep", lambda seconds: None)

    live._wait_for_qwen_health("key", "ubuntu@host", timeout_seconds=10, poll_seconds=1)

    assert len(calls) == 2
    assert all("127.0.0.1:8000/health" in command for command in calls)


def test_local_attestation_builder_accepts_preserved_exact_runtime_evidence():
    evidence = (
        Path(__file__).resolve().parents[1]
        / "out"
        / "qwen-pipeline-rd"
        / "qwen38-task5-v6-revision-attestation-r3"
        / "remote-evidence"
    )

    payload = live.build_attestation_from_evidence(evidence)

    assert payload["schema_version"] == "qwen-runtime-attestation-v1"
    assert payload["runtime"]["resolved_executable"] == "/usr/local/bin/vllm"
    assert payload["runtime"]["model_mount"]["rw"] is False


def test_local_attestation_builder_accepts_scp_nested_runtime_evidence(tmp_path):
    source = (
        Path(__file__).resolve().parents[1]
        / "out"
        / "qwen-pipeline-rd"
        / "qwen38-task5-v6-revision-attestation-r3"
        / "remote-evidence"
    )
    nested = tmp_path / "remote-runtime-evidence" / "attestation"
    shutil.copytree(source, nested)

    payload = live.build_attestation_from_evidence(nested.parent)

    assert payload["schema_version"] == "qwen-runtime-attestation-v1"
    assert payload["runtime"]["resolved_executable"] == "/usr/local/bin/vllm"


def test_local_attestation_builder_accepts_stable_collector_filenames(tmp_path):
    source = (
        Path(__file__).resolve().parents[1]
        / "out"
        / "qwen-pipeline-rd"
        / "qwen38-task5-v6-revision-attestation-r3"
        / "remote-evidence"
    )
    nested = tmp_path / "remote-runtime-evidence" / "attestation"
    nested.mkdir(parents=True)
    for pattern, destination in (
        ("container-inspect-*.json", "container-inspect.json"),
        ("image-inspect-*.json", "image-inspect.json"),
        ("model-realpath-*.txt", "model-realpath.txt"),
        ("models-*.json", "models.json"),
        ("version-*.json", "version.json"),
        ("*active-snapshot-manifest*.json", "snapshot-manifest.json"),
    ):
        shutil.copy2(next(source.glob(pattern)), nested / destination)

    payload = live.build_attestation_from_evidence(nested.parent)

    assert payload["schema_version"] == "qwen-runtime-attestation-v1"
    assert payload["runtime"]["resolved_executable"] == "/usr/local/bin/vllm"


def test_live_qwen_preflight_matches_served_snapshot_root(monkeypatch):
    calls = {}

    def fake_preflight(base_url, **kwargs):
        calls["base_url"] = base_url
        calls.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr(live.qwen, "preflight_qwen_models", fake_preflight)

    assert live.preflight_live_qwen_models("http://127.0.0.1:18000/v1") == {"ok": True}
    assert calls == {
        "base_url": "http://127.0.0.1:18000/v1",
        "model_repository": live.qwen_runtime_attestation.MODEL_CONTAINER_PATH,
        "model_revision": live.qwen_runtime_attestation.MODEL_REVISION,
        "served_model_alias": live.qwen_runtime_attestation.SERVED_MODEL_ALIAS,
    }


def test_start_tunnel_waits_for_local_forward_listener(monkeypatch):
    class FakeProcess:
        def poll(self):
            return None

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    attempts = []

    def fake_connect(address, timeout=None):
        attempts.append((address, timeout))
        if len(attempts) == 1:
            raise ConnectionRefusedError
        return FakeSocket()

    monkeypatch.setattr(live.subprocess, "Popen", lambda *args, **kwargs: FakeProcess())
    monkeypatch.setattr(live.socket, "create_connection", fake_connect)
    monkeypatch.setattr(live.time, "sleep", lambda _seconds: None)

    assert live._start_tunnel("key", "ubuntu@host").poll() is None
    assert len(attempts) == 2


def test_qwen_network_membership_probe_retries_ssh_transport_timeout(monkeypatch):
    calls = []
    responses = [
        subprocess.CompletedProcess([], 255, "", "ssh: connect to host timed out"),
        subprocess.CompletedProcess([], 0, '{"benchme-qwen-private": {}}', ""),
    ]

    def fake_ssh(key, host, command, **kwargs):
        calls.append((key, host, command, kwargs))
        return responses.pop(0)

    monkeypatch.setattr(live, "_run_ssh", fake_ssh)
    monkeypatch.setattr(live.time, "sleep", lambda _seconds: None)

    result = live._inspect_qwen_network_membership("key", "ubuntu@host")

    assert result.returncode == 0
    assert len(calls) == 2
    assert all(call[3]["timeout"] == 120 for call in calls)


def test_nonrunning_named_qwen_container_is_rechecked_and_removed_before_start(monkeypatch):
    calls = []

    def fake_ssh(key, host, command, **kwargs):
        calls.append(command)
        if "docker inspect --format" in command:
            return subprocess.CompletedProcess([], 0, "exited\n", "")
        return subprocess.CompletedProcess([], 0, "removed\n", "")

    monkeypatch.setattr(live, "_run_ssh", fake_ssh)
    live._remove_nonrunning_qwen_container("key", "ubuntu@host")

    assert any("docker stop" in command for command in calls)
    assert any("docker rm" in command for command in calls)


def test_remote_runtime_evidence_directory_is_owned_before_shell_redirection(monkeypatch):
    calls = []

    def fake_ssh(key, host, command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess([], 0, "", "")

    monkeypatch.setattr(live, "_run_ssh", fake_ssh)
    live._collect_remote_runtime_evidence("key", "ubuntu@host", "/opt/benchme/runs/qwen38-full30-standard-dsh-v1-r4")

    command = calls[0]
    assert command.index("chown ubuntu:ubuntu") < command.index("docker container inspect")
    assert live.qwen_runtime_attestation.IMAGE_DIGEST_REF in command
    assert live.DSH_IMAGE not in command
