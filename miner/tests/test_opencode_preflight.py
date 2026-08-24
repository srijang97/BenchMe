from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from miner import opencode_full_pilot as pilot
from miner import opencode_preflight as preflight
from miner import opencode_runner


REPO = Path(__file__).resolve().parents[2]
PROFILES = ("none", "source_edit")
NATIVE_TOOLS = ("edit", "glob", "grep", "read")


def _attempt(tmp_path: Path, profile: str = "source_edit") -> opencode_runner.OpenCodeAttempt:
    case_root = tmp_path / f"case-{profile}"
    case_root.mkdir()
    workspace = case_root / "workspace"
    config = case_root / "config"
    data = case_root / "data"
    cache = case_root / "cache"
    evidence = case_root / "evidence"
    plugin = case_root / "benchme-guard.js"
    for directory in (workspace, config, data, cache, evidence):
        directory.mkdir()
    config_source = REPO / "ops" / "opencode" / ("config-spec" if profile == "none" else "config")
    for name in (".gitignore", "opencode.json"):
        shutil.copyfile(config_source / name, config / name)
    shutil.copyfile(REPO / "ops" / "opencode" / "benchme-guard.js", plugin)
    (data / "state").mkdir()
    auth_file = tmp_path / f"external-auth-{profile}.json"
    auth_file.write_text('{"opencode-go":{"type":"api","key":"credential-value"}}', encoding="utf-8")
    logical_key = f"preflight:{profile}:v1"
    return opencode_runner.OpenCodeAttempt(
        logical_key=logical_key,
        prompt=b"",
        case_root=case_root,
        workspace=workspace,
        config=config,
        data=data,
        cache=cache,
        evidence=evidence,
        auth_file=auth_file,
        plugin_file=plugin,
        write_allowlist=(),
        image=pilot.DEFAULT_IMAGE,
        title=logical_key,
        agent="benchme",
        tool_profile=profile,
    )


def _json_output(attempt: opencode_runner.OpenCodeAttempt, command: tuple[str, ...]) -> bytes:
    if command == ("--version",):
        return b'{"version":"1.18.15"}\n'
    if command == ("debug", "config"):
        enabled = {tool: attempt.tool_profile == "source_edit" for tool in NATIVE_TOOLS}
        permission = {"*": "deny", "external_directory": "deny"}
        if attempt.tool_profile == "source_edit":
            permission.update({tool: "allow" for tool in NATIVE_TOOLS})
        return (
            json.dumps(
                {
                    "model": "opencode-go/deepseek-v4-flash",
                    "agent": "benchme",
                    "plugin": "file:///plugin/benchme-guard.js",
                    "tools": enabled,
                    "permission": permission,
                },
                sort_keys=True,
            ).encode("utf-8")
            + b"\n"
        )
    if command == ("debug", "agent", "benchme"):
        enabled = {tool: attempt.tool_profile == "source_edit" for tool in NATIVE_TOOLS}
        enabled["write"] = attempt.tool_profile == "source_edit"
        return (
            json.dumps(
                {
                    "name": "benchme",
                    "model": {"modelID": "deepseek-v4-flash", "providerID": "opencode-go"},
                    "steps": 32,
                    "tools": enabled,
                },
                sort_keys=True,
            ).encode("utf-8")
            + b"\n"
        )
    if command == ("auth", "list"):
        return b'{"provider":"opencode-go","type":"api","key":"credential-value"}\n'
    if command == ("models", "opencode-go"):
        return b'{"provider":"opencode-go","models":["deepseek-v4-flash"]}\n'
    raise AssertionError(f"unexpected command: {command!r}")


def _fake_runner(attempts: dict[str, opencode_runner.OpenCodeAttempt], calls: list[tuple[str, ...]]):
    def run(argv, **kwargs):
        attempt = next(
            value
            for value in attempts.values()
            if any(
                item.startswith("type=bind,src=")
                and f"src={value.config.resolve()}," in item
                and item.endswith(",dst=/home/opencode/.config/opencode,readonly")
                for item in argv
            )
        )
        image = attempt.image
        command = tuple(argv[argv.index(image) + 1 :])
        calls.append(command)
        assert kwargs["input"] == b""
        return SimpleNamespace(returncode=0, stdout=_json_output(attempt, command), stderr=b"")

    return run


def test_debug_invocations_allowlist_commands_and_reuse_exact_hardened_prefix(tmp_path: Path):
    attempt = _attempt(tmp_path)
    prefix, env = opencode_runner._docker_prefix(attempt)

    invocations = preflight.build_preflight_invocations(attempt)

    assert tuple(invocation.command for invocation in invocations) == preflight.SUPPORTED_COMMANDS
    for invocation, command in zip(invocations, preflight.SUPPORTED_COMMANDS, strict=True):
        command_args = tuple(command.split())
        assert invocation.argv == tuple(prefix + [attempt.image, *command_args[1:]])
        assert dict(invocation.env) == env
        assert invocation.stdin == b""
    with pytest.raises(preflight.PreflightCommandError):
        preflight.build_debug_invocation(attempt, ("opencode", "run"))
    with pytest.raises(preflight.PreflightCommandError):
        preflight.build_debug_invocation(attempt, ("opencode", "debug", "agent", "other"))


def test_preflight_roots_are_separate_six_child_profiles_with_external_auth(tmp_path: Path):
    auth = tmp_path / "auth.json"
    auth.write_text('{"opencode-go":{"type":"api","key":"credential-value"}}', encoding="utf-8")

    attempts = preflight.prepare_preflight_attempts(tmp_path / "evidence", repo_root=REPO, auth_file=auth)

    assert tuple(attempt.tool_profile for attempt in attempts) == PROFILES
    assert attempts[0].case_root != attempts[1].case_root
    for attempt in attempts:
        assert {child.name for child in attempt.case_root.iterdir()} == {
            "workspace",
            "config",
            "data",
            "cache",
            "evidence",
            "benchme-guard.js",
        }
        assert attempt.auth_file == auth.resolve()
        assert not attempt.auth_file.is_relative_to(attempt.case_root)
        expected_config = REPO / "ops" / "opencode" / ("config-spec" if attempt.tool_profile == "none" else "config")
        assert (attempt.config / "opencode.json").read_bytes() == (expected_config / "opencode.json").read_bytes()


def test_preflight_redacts_auth_and_keeps_only_whitelisted_fields(tmp_path: Path):
    attempt = _attempt(tmp_path)
    calls: list[tuple[str, ...]] = []
    record_path = tmp_path / "record.json"
    result = preflight.run_preflight(
        attempt,
        scanner=opencode_runner.ExactValueScanner(["not-present-secret"]),
        process_runner=_fake_runner({"source_edit": attempt}, calls),
        repo_root=REPO,
        record_path=record_path,
    )

    assert result["schema_version"] == 1
    assert [row["command"] for row in result["commands"]] == list(preflight.SUPPORTED_COMMANDS)
    assert result["commands"][0]["stdout_bytes"] == len(b'{"version":"1.18.15"}\n')
    assert result["commands"][0]["stdout_sha256"] == hashlib.sha256(b'{"version":"1.18.15"}\n').hexdigest()
    assert result["facts"]["version"] == "1.18.15"
    assert result["facts"]["provider"] == "opencode-go"
    assert result["facts"]["model"] == "opencode-go/deepseek-v4-flash"
    assert result["facts"]["agent"] == "benchme"
    assert result["facts"]["steps"] == 32
    assert result["facts"]["enabled_tools"] == list(NATIVE_TOOLS)
    assert result["facts"]["agent_enabled_tools"] == ["edit", "glob", "grep", "read", "write"]
    assert result["facts"]["visible_but_guard_denied_tools"] == ["write"]
    assert result["facts"]["permissions"]["edit"] == "allow"
    assert result["commands"][3]["fields"] == {}
    encoded = record_path.read_bytes()
    assert b"credential-value" not in encoded
    assert b"auth_file" not in encoded
    assert b"raw_stdout" not in encoded
    assert calls == [tuple(command.split()[1:]) for command in preflight.SUPPORTED_COMMANDS]


def test_secret_contamination_is_rejected_before_any_persistence(tmp_path: Path):
    attempt = _attempt(tmp_path)
    record_path = tmp_path / "record.json"
    calls: list[tuple[str, ...]] = []
    scanner = opencode_runner.ExactValueScanner(["credential-value"])

    with pytest.raises(preflight.SecretContaminationError):
        preflight.run_preflight(
            attempt,
            scanner=scanner,
            process_runner=_fake_runner({"source_edit": attempt}, calls),
            repo_root=REPO,
            record_path=record_path,
        )

    assert not record_path.exists()


def test_plan_audit_recounts_exact_rows_profiles_bases_and_stage_order():
    plan = pilot.build_full_pilot_plan()

    audit = preflight.audit_plan(plan)

    assert audit["counts"] == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    assert audit["unique_key_count"] == 186
    assert audit["callable_identities"] == 18
    assert audit["alternate_positions_per_callable"] == 2
    assert audit["semantic_angles"] == 4
    assert audit["semantic_rows_per_capsule"] == 4
    assert audit["jobs"] == {"spec": 4, "alternate": 4, "semantic": 4}
    assert audit["attempts_per_key"] == 1
    assert audit["retries"] == 0
    assert audit["candidate_bases"] == {"alternate": "parent", "semantic": "gold"}
    assert audit["tool_profiles"] == {"spec": "none", "alternate": "source_edit", "semantic": "source_edit"}
    assert audit["stage_order"] == list(pilot.STAGE_ORDER)


def test_same_physical_id_is_read_only_and_changed_bytes_fail(tmp_path: Path):
    path = tmp_path / "attempt.json"
    record = {"schema_version": 1, "physical_id": "preflight:source_edit:v1", "value": "first"}
    scanner = opencode_runner.ExactValueScanner(["secret-not-present"])

    first_bytes = preflight.persist_preflight_record(path, record, scanner=scanner)
    second_bytes = preflight.persist_preflight_record(path, record, scanner=scanner)

    assert first_bytes == second_bytes == path.read_bytes()
    with pytest.raises(preflight.AppendOnlyError):
        preflight.persist_preflight_record(
            path,
            {"schema_version": 1, "physical_id": "preflight:source_edit:v1", "value": "changed"},
            scanner=scanner,
        )
    assert path.read_bytes() == first_bytes


def test_two_profiles_never_invoke_run_or_export_and_summary_is_pure_offline(tmp_path: Path, monkeypatch, capsys):
    auth = tmp_path / "auth.json"
    auth.write_text('{"opencode-go":{"type":"api","key":"credential-value"}}', encoding="utf-8")
    attempts = preflight.prepare_preflight_attempts(tmp_path / "evidence", repo_root=REPO, auth_file=auth)
    calls: list[tuple[str, ...]] = []
    by_profile = {attempt.tool_profile: attempt for attempt in attempts}
    for attempt in attempts:
        preflight.run_preflight(
            attempt,
            scanner=opencode_runner.ExactValueScanner(["not-present-secret"]),
            process_runner=_fake_runner(by_profile, calls),
            repo_root=REPO,
            record_path=tmp_path / "evidence" / attempt.tool_profile / "preflight.json",
        )

    assert all(command not in {("run",), ("export",)} for command in calls)
    assert all(command[:1] != ("run",) and command[:1] != ("export",) for command in calls)

    def forbidden(*args, **kwargs):
        raise AssertionError("offline summary attempted a subprocess call")

    monkeypatch.setattr(preflight.subprocess, "run", forbidden)
    assert preflight.main(["summary", "--repo", str(REPO)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["offline"] is True
    assert summary["plan_audit"]["unique_key_count"] == 186


def test_ops_wrapper_exports_only_the_preflight_cli():
    from ops.opencode import run_preflight as wrapper

    assert wrapper.main is preflight.main


def test_version_parser_accepts_the_exact_plain_cli_shape():
    assert preflight._parse_output_fields("opencode --version", b"1.18.15\n") == {
        "version": "1.18.15"
    }


def test_preflight_physical_version_is_explicit_and_changes_root_and_identity(tmp_path: Path):
    auth = tmp_path / "auth.json"
    auth.write_text('{"opencode-go":{"type":"api","key":"credential-value"}}', encoding="utf-8")

    attempts = preflight.prepare_preflight_attempts(
        tmp_path / "evidence",
        repo_root=REPO,
        auth_file=auth,
        physical_version="v2",
    )

    assert {attempt.case_root.name for attempt in attempts} == {"case-v2"}
    assert {attempt.logical_key for attempt in attempts} == {
        "opencode-preflight:none:v2",
        "opencode-preflight:source_edit:v2",
    }


def test_debug_agent_parser_accepts_the_exact_1_18_15_model_object_shape():
    payload = {
        "name": "benchme",
        "mode": "primary",
        "model": {"modelID": "deepseek-v4-flash", "providerID": "opencode-go"},
        "steps": 32,
        "tools": {"read": False, "glob": False, "grep": False, "edit": False},
        "permission": [
            {"action": "deny", "pattern": "*", "permission": "*"},
            {"action": "deny", "pattern": "*", "permission": "external_directory"},
        ],
    }

    fields = preflight._parse_output_fields(
        "opencode debug agent benchme",
        json.dumps(payload).encode("utf-8"),
    )

    assert fields == {
        "agent": "benchme",
        "agent_tools": [],
        "model": "opencode-go/deepseek-v4-flash",
        "provider": "opencode-go",
        "steps": 32,
    }
