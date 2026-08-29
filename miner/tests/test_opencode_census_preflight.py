from __future__ import annotations

import copy
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import re
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEDULE = REPO_ROOT / "docs" / "miner" / "2026-08-26-opencode-go-census-schedule.json"


def _preflight():
    module_spec = importlib.util.find_spec("miner.opencode_census_preflight")
    assert module_spec is not None, "preflight implementation module is not present"
    return importlib.import_module("miner.opencode_census_preflight")


@pytest.fixture(scope="module")
def frozen_plan() -> dict:
    from miner import opencode_census

    return opencode_census.build_census_plan().to_mapping(include_plan_hash=True)


def _canonical_plan_hash(payload: dict) -> str:
    unsigned = copy.deepcopy(payload)
    unsigned.pop("plan_sha256", None)
    encoded = json.dumps(
        unsigned,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _write_plan(tmp_path: Path, payload: dict, *, pretty: bool = False) -> Path:
    path = tmp_path / "frozen-plan.json"
    if pretty:
        text = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return path


SAFE_EXTERNAL_AUTH_METADATA = {
    "mechanism": "external_file",
    "source": "opencode-go",
    "kind": "api",
    "location": "outside_repository",
    "credential_values": None,
}


def test_freeze_packet_binds_exact_counts_and_all_frozen_hashes(frozen_plan):
    preflight = _preflight()

    packet = preflight.build_treatment_freeze_packet(
        frozen_plan,
        repo_root=REPO_ROOT,
        auth_metadata={"mechanism": "external_file"},
    )
    payload = packet.to_mapping(include_packet_hash=True)

    assert payload["experiment_id"] == "opencode-go-census-v1"
    assert payload["counts"] == {
        "spec": 322,
        "alternate": 264,
        "semantic": 1266,
        "total": 1852,
    }
    assert payload["hashes"]["schedule"] == (
        "b8ca0b500fb868de9b9b896a9a8c0a83d38def38989bce3e78a535f06db673bc"
    )
    assert payload["hashes"]["schedule_file"] == (
        "0db6e944dadb026b9915f0ffc2f169ba8722580c2b9e147f8d3d29d3bc056590"
    )
    assert payload["hashes"]["capsule_source"] == (
        "07125058d09b72c93f85d69611a7b6a8630cc81b64e6337f1248bf9d5e9a22e6"
    )
    assert payload["hashes"]["callable_source"] == (
        "c02b7ff201912d61bae32900af679fed5ac1a0b540cd505f1386b4c66b4430ed"
    )
    required_hashes = {
        "planner",
        "controller",
        "runner",
        "guard",
        "prompts",
        "schema",
        "schedule_contract",
        "dsh_pipeline",
        "regions",
        "validate",
        "validate_response",
        "qwen_spec_context",
        "pipeline_records",
        "config_spec",
        "config_source_edit",
        "plugin",
        "preflight",
        "preflight_launcher",
        "census_launcher",
        "image",
        "base_image",
    }
    assert required_hashes <= set(payload["hashes"])
    assert all(
        isinstance(payload["hashes"][name], str)
        and re.fullmatch(r"[0-9a-f]{64}", payload["hashes"][name])
        for name in required_hashes
    )


def test_freeze_packet_binds_exact_runtime_limits_retries_and_tools(frozen_plan):
    preflight = _preflight()

    payload = preflight.build_freeze_packet(
        frozen_plan,
        repo_root=REPO_ROOT,
        auth_metadata={"mechanism": "external_file"},
    ).to_mapping(include_packet_hash=True)
    runtime = payload["runtime"]

    assert runtime["provider"] == "opencode-go"
    assert runtime["model"] == "opencode-go/deepseek-v4-flash"
    assert runtime["version"] == "1.18.15"
    assert runtime["max_model_steps"] == 32
    assert runtime["max_response_tokens"] == 16_384
    assert runtime["wall_timeout_seconds"] == 1_800
    assert runtime["jobs"] == {"spec": 4, "alternate": 4, "semantic": 4}
    assert runtime["attempts_per_key"] == 1
    assert runtime["controller_retries"] == 0
    assert runtime["repair_turns"] == 0
    assert runtime["tool_permissions"]["spec"]["allowed_tools"] == []
    assert runtime["tool_permissions"]["alternate"]["allowed_tools"] == [
        "edit",
        "glob",
        "grep",
        "read",
    ]
    assert runtime["tool_permissions"]["semantic"] == runtime["tool_permissions"]["alternate"]
    assert runtime["tool_permissions"]["spec"]["permissions"] == {
        "*": "deny",
        "external_directory": "deny",
    }
    assert runtime["tool_permissions"]["alternate"]["permissions"] == {
        "*": "deny",
        "edit": "allow",
        "external_directory": "deny",
        "glob": "allow",
        "grep": "allow",
        "read": "allow",
    }


def test_freeze_packet_rejects_runner_identity_drift(monkeypatch, frozen_plan):
    preflight = _preflight()
    monkeypatch.setattr(preflight.runner, "OPEN_CODE_VERSION", "99.99.99")

    with pytest.raises(ValueError, match="(?i)(runner|version|runtime|frozen)"):
        preflight.build_freeze_packet(
            frozen_plan,
            repo_root=REPO_ROOT,
            auth_metadata={"mechanism": "external_file"},
        )


def test_freeze_packet_keeps_unavailable_provider_telemetry_as_explicit_nulls(frozen_plan):
    preflight = _preflight()

    packet = preflight.build_freeze_packet(
        frozen_plan,
        repo_root=REPO_ROOT,
        auth_metadata={"mechanism": "external_file"},
    )
    payload = packet.to_mapping(include_packet_hash=True)
    runtime = payload["runtime"]

    assert runtime["provider_revision"] is None
    assert runtime["model_revision"] is None
    assert runtime["sampling_parameters"] is None
    assert runtime["seed"] is None
    assert runtime["request_ids"] is None
    assert payload["auth"] == {
        "mechanism": "external_file",
        "source": "opencode-go",
        "kind": "api",
        "location": "outside_repository",
        "credential_values": None,
    }
    assert payload["policies"]["provider_revision"] is None
    assert payload["policies"]["sampling"] is None
    assert payload["policies"]["seed"] is None
    assert payload["policies"]["request_ids"] is None
    encoded = packet.to_json_bytes().decode("utf-8").casefold()
    assert "unresolved" not in encoded
    assert "inferred" not in encoded
    assert "placeholder" not in encoded


@pytest.mark.parametrize("mutation", ["duplicate", "missing", "reordered"])
def test_freeze_packet_rejects_duplicate_missing_or_reordered_identities(frozen_plan, mutation):
    preflight = _preflight()
    changed = copy.deepcopy(frozen_plan)
    keys = changed["logical_keys"]
    if mutation == "duplicate":
        keys[1] = copy.deepcopy(keys[0])
    elif mutation == "missing":
        keys.pop()
    else:
        keys[0], keys[1] = keys[1], keys[0]
    changed["plan_sha256"] = _canonical_plan_hash(changed)

    with pytest.raises(ValueError, match="(?i)(logical|duplicate|missing|reorder|canonical)"):
        preflight.build_freeze_packet(
            changed,
            repo_root=REPO_ROOT,
            auth_metadata={"mechanism": "external_file"},
        )


def test_freeze_packet_rejects_hash_drift_even_when_plan_json_is_rehashed(frozen_plan):
    preflight = _preflight()
    changed = copy.deepcopy(frozen_plan)
    changed["input_hashes"]["runner"] = "0" * 64
    changed["plan_sha256"] = _canonical_plan_hash(changed)

    with pytest.raises(ValueError, match="(?i)(hash|frozen|treatment)"):
        preflight.build_freeze_packet(
            changed,
            repo_root=REPO_ROOT,
            auth_metadata={"mechanism": "external_file"},
        )


def test_freeze_packet_rejects_missing_or_placeholder_treatment_fields(frozen_plan):
    preflight = _preflight()
    for mutation in ("missing_hash", "placeholder_model"):
        changed = copy.deepcopy(frozen_plan)
        if mutation == "missing_hash":
            del changed["input_hashes"]["guard"]
        else:
            changed["treatment"]["spec"]["model"] = "placeholder-model"
        changed["plan_sha256"] = _canonical_plan_hash(changed)

        with pytest.raises(ValueError, match="(?i)(missing|hash|placeholder|frozen|treatment)"):
            preflight.build_freeze_packet(
                changed,
                repo_root=REPO_ROOT,
                auth_metadata={"mechanism": "external_file"},
            )


def test_auth_metadata_rejects_credential_values_instead_of_serializing_them(frozen_plan):
    preflight = _preflight()
    secret = "provider-secret-must-not-escape"

    with pytest.raises(ValueError, match="(?i)(auth|credential|secret|value)"):
        preflight.build_freeze_packet(
            frozen_plan,
            repo_root=REPO_ROOT,
            auth_metadata={
                "mechanism": "external_file",
                "credential_value": secret,
            },
        )


def test_auth_file_is_stat_only_and_binds_only_canonical_redacted_metadata(
    tmp_path: Path,
    frozen_plan,
    monkeypatch,
):
    preflight = _preflight()
    auth_file = tmp_path / "auth.json"
    secret = "sk-opencode-secret-must-never-be-read-or-serialized"
    auth_file.write_text(secret, encoding="utf-8")

    original_read_bytes = Path.read_bytes
    original_read_text = Path.read_text

    def fail_if_auth_is_read(path, *args, **kwargs):
        if path == auth_file:
            raise AssertionError("auth-file contents must not be read")
        return original_read_bytes(path, *args, **kwargs)

    def fail_if_auth_is_decoded(path, *args, **kwargs):
        if path == auth_file:
            raise AssertionError("auth-file contents must not be serialized")
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", fail_if_auth_is_read)
    monkeypatch.setattr(Path, "read_text", fail_if_auth_is_decoded)

    packet = preflight.build_freeze_packet(
        frozen_plan,
        repo_root=REPO_ROOT,
        auth_file=auth_file,
        auth_metadata=SAFE_EXTERNAL_AUTH_METADATA,
    )

    assert packet.to_mapping(include_packet_hash=True)["auth"] == SAFE_EXTERNAL_AUTH_METADATA
    assert secret.encode("utf-8") not in packet.to_json_bytes()


def test_auth_file_rejects_a_repo_contained_path_without_reading_it(frozen_plan):
    preflight = _preflight()
    auth_file = REPO_ROOT / "ops" / "opencode" / "config" / "opencode.json"

    with pytest.raises(ValueError, match="(?i)(external|repository|auth)"):
        preflight.build_freeze_packet(
            frozen_plan,
            repo_root=REPO_ROOT,
            auth_file=auth_file,
            auth_metadata=SAFE_EXTERNAL_AUTH_METADATA,
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mechanism", "sk-live-token-shaped-value"),
        ("source", "arbitrary-provider-secret"),
        ("kind", "Bearer-secret"),
        ("location", "C:/outside/token.txt"),
    ],
)
def test_auth_metadata_rejects_non_allowlisted_metadata_values(
    frozen_plan,
    field,
    value,
):
    preflight = _preflight()
    changed = dict(SAFE_EXTERNAL_AUTH_METADATA)
    changed[field] = value

    with pytest.raises(ValueError, match="(?i)(auth|allowlist|secret|metadata)"):
        preflight.build_freeze_packet(
            frozen_plan,
            repo_root=REPO_ROOT,
            auth_metadata=changed,
        )


def _mutate_config(config: dict, mutation: str) -> None:
    if mutation == "extra_top_level_key":
        config["unexpected"] = False
    elif mutation == "missing_top_level_key":
        del config["snapshot"]
    elif mutation == "plugin_binding":
        config["plugin"] = ["/plugin/other.js"]
    elif mutation == "enabled_providers":
        config["enabled_providers"] = ["other-provider"]
    elif mutation == "model":
        config["model"] = "opencode-go/other-model"
    elif mutation == "default_agent":
        config["default_agent"] = "other"
    elif mutation == "agent_description":
        config["agent"]["benchme"]["description"] = "arbitrary description"
    elif mutation == "agent_mode":
        config["agent"]["benchme"]["mode"] = "subagent"
    elif mutation == "agent_model":
        config["agent"]["benchme"]["model"] = "opencode-go/other-model"
    elif mutation == "agent_steps":
        config["agent"]["benchme"]["steps"] = 31
    elif mutation == "compaction":
        config["compaction"]["auto"] = True
    elif mutation == "experimental":
        config["experimental"]["batch_tool"] = True
    elif mutation == "lsp_control":
        config["lsp"] = True
    elif mutation == "formatter_control":
        config["formatter"] = True
    else:  # pragma: no cover - protects the fixture from silent omissions
        raise AssertionError(f"unknown config mutation: {mutation}")


@pytest.mark.parametrize(
    "mutation",
    [
        "extra_top_level_key",
        "missing_top_level_key",
        "plugin_binding",
        "enabled_providers",
        "model",
        "default_agent",
        "agent_description",
        "agent_mode",
        "agent_model",
        "agent_steps",
        "compaction",
        "experimental",
        "lsp_control",
        "formatter_control",
    ],
)
def test_freeze_packet_rejects_complete_config_semantic_drift_even_when_hashes_match(
    frozen_plan,
    monkeypatch,
    mutation,
):
    preflight = _preflight()
    original_read_json = preflight._read_json
    config_path = REPO_ROOT / "ops" / "opencode" / "config-spec" / "opencode.json"

    def read_mutated_config(path, label):
        value = original_read_json(path, label)
        if path == config_path:
            _mutate_config(value, mutation)
        return value

    monkeypatch.setattr(preflight, "_read_json", read_mutated_config)

    with pytest.raises(ValueError, match="(?i)(config|plugin|provider|agent|permission|control|frozen)"):
        preflight.build_freeze_packet(
            frozen_plan,
            repo_root=REPO_ROOT,
            auth_metadata=SAFE_EXTERNAL_AUTH_METADATA,
        )


def test_freeze_packet_rejects_a_profile_descriptor_that_erases_spec_source_difference(
    frozen_plan,
):
    preflight = _preflight()
    changed = copy.deepcopy(frozen_plan)
    changed["treatment"]["spec"]["tool_profile"] = "source_edit"
    changed["plan_sha256"] = _canonical_plan_hash(changed)

    with pytest.raises(ValueError, match="(?i)(profile|treatment|frozen)"):
        preflight.build_freeze_packet(
            changed,
            repo_root=REPO_ROOT,
            auth_metadata=SAFE_EXTERNAL_AUTH_METADATA,
        )


def test_freeze_packet_binds_census_and_preflight_launchers_under_distinct_names(frozen_plan):
    preflight = _preflight()
    payload = preflight.build_freeze_packet(
        frozen_plan,
        repo_root=REPO_ROOT,
        auth_metadata=SAFE_EXTERNAL_AUTH_METADATA,
    ).to_mapping(include_packet_hash=True)

    expected_preflight = hashlib.sha256(
        (REPO_ROOT / "ops" / "opencode" / "run_census_preflight.py").read_bytes()
    ).hexdigest()
    expected_census = hashlib.sha256(
        (REPO_ROOT / "ops" / "opencode" / "run_census.py").read_bytes()
    ).hexdigest()

    assert payload["hashes"]["preflight_launcher"] == expected_preflight
    assert payload["hashes"]["census_launcher"] == expected_census
    assert payload["hashes"]["preflight_launcher"] != payload["hashes"]["census_launcher"]
    assert payload["artifacts"]["launchers"] == {
        "preflight": {
            "path": "ops/opencode/run_census_preflight.py",
            "sha256": expected_preflight,
        },
        "census": {
            "path": "ops/opencode/run_census.py",
            "sha256": expected_census,
        },
    }


def test_freeze_packet_is_deterministic_and_self_hashed(frozen_plan):
    preflight = _preflight()
    kwargs = {
        "repo_root": REPO_ROOT,
        "auth_metadata": {"mechanism": "external_file"},
    }

    first = preflight.build_freeze_packet(frozen_plan, **kwargs)
    second = preflight.build_freeze_packet(frozen_plan, **kwargs)

    assert first.to_json_bytes() == second.to_json_bytes()
    payload = json.loads(first.to_json_bytes())
    unsigned = dict(payload)
    claimed = unsigned.pop("packet_sha256")
    canonical_unsigned = json.dumps(
        unsigned,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8") + b"\n"
    assert claimed == hashlib.sha256(canonical_unsigned).hexdigest()
    assert claimed == first.packet_sha256


def test_packet_writer_is_immutable_and_writes_no_sidecar(tmp_path: Path, frozen_plan):
    preflight = _preflight()
    output = tmp_path / "treatment-freeze.json"
    packet = preflight.build_freeze_packet(
        frozen_plan,
        repo_root=REPO_ROOT,
        auth_metadata={"mechanism": "external_file"},
    )

    preflight.write_freeze_packet(output, packet)
    first_bytes = output.read_bytes()
    assert {item.name for item in tmp_path.iterdir()} == {"treatment-freeze.json"}
    preflight.write_freeze_packet(output, packet)
    assert output.read_bytes() == first_bytes

    changed = preflight.build_freeze_packet(
        frozen_plan,
        repo_root=REPO_ROOT,
        auth_metadata={"mechanism": "environment"},
    )
    with pytest.raises(ValueError, match="(?i)(immutable|existing|different|overwrite)"):
        preflight.write_freeze_packet(output, changed)
    assert output.read_bytes() == first_bytes


def test_cli_reads_frozen_plan_and_writes_only_requested_packet_path(
    tmp_path: Path,
    frozen_plan,
    monkeypatch,
    capsys,
):
    preflight = _preflight()
    plan_path = _write_plan(tmp_path, frozen_plan, pretty=True)
    output = tmp_path / "requested-packet.json"

    def forbidden(*_args, **_kwargs):
        raise AssertionError("preflight CLI attempted a runtime or external call")

    monkeypatch.setattr(preflight, "subprocess", forbidden, raising=False)
    status = preflight.main(
        [
            "--repo",
            str(REPO_ROOT),
            "--plan",
            str(plan_path),
            "--output",
            str(output),
            "--auth-mechanism",
            "external_file",
        ]
    )

    assert status == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "ok"
    assert summary["packet_sha256"] == json.loads(output.read_text(encoding="utf-8"))["packet_sha256"]
    assert {item.name for item in tmp_path.iterdir()} == {
        "frozen-plan.json",
        "requested-packet.json",
    }


def test_cli_requires_a_requested_packet_path(frozen_plan, monkeypatch):
    preflight = _preflight()
    monkeypatch.setattr(preflight, "build_treatment_freeze_packet", lambda *_args, **_kwargs: frozen_plan)

    with pytest.raises(SystemExit):
        preflight.main(
            [
                "--repo",
                str(REPO_ROOT),
                "--plan",
                str(REPO_ROOT / "missing-plan.json"),
            ]
        )


def test_operator_wrapper_delegates_to_the_offline_preflight_cli():
    from ops.opencode import run_census_preflight

    preflight = _preflight()
    assert run_census_preflight.main is preflight.main
