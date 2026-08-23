from __future__ import annotations

import json
import hashlib
from pathlib import Path
import subprocess

import pytest

from miner.deepseek_harness import (
    DshTelemetry,
    PANEL,
    WorkspaceSnapshot,
    audit_workspace_diff,
    build_run_plan,
    load_dsh_panel,
    parse_dsh_session,
    render_alternate_task,
    stage_parent_workspace,
)


ROOT = Path(__file__).resolve().parents[2]


def _stage_fixture(tmp_path, files):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "BenchMe Tests"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "tests@example.com"],
        check=True,
    )
    for relative, content in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    subprocess.run(["git", "-C", str(repo), "add", "--", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-qm", "fixture"], check=True
    )
    parent = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    workspace = tmp_path / "workspace"
    stage_parent_workspace(repo, parent, workspace)
    return workspace


def test_panel_is_exact_three_case_matched_comparison():
    cases = load_dsh_panel(PANEL)
    assert [(c.slot, c.capsule_sha, c.parent_sha, c.target_path) for c in cases] == [
        (
            "shortest",
            "05bc5da8b40540eee8491ec5e81622b36f7db12f",
            "a187a65467a588ccc00761d80f325b45381ca819",
            "pydantic/_internal/_typing_extra.py",
        ),
        (
            "lower_median",
            "332eac4beb9f620fe8b13dc1aa59ef59ac5c67ae",
            "4541142df5e0b007bdac976aaca7b2f6007d67e0",
            "pydantic/fields.py",
        ),
        (
            "longest",
            "061e62ca0900a6d7c09d280792f6532192c06921",
            "2fd2e7863294e32bafba87f71787a1fe7dabdbe6",
            "pydantic/json_schema.py",
        ),
    ]


def test_agent_prompt_contains_only_allowed_task_facts():
    prompt = render_alternate_task(load_dsh_panel(PANEL)[0])
    assert "COMMIT SUBJECT:" in prompt
    assert "REQUIRED BEHAVIOUR:" in prompt
    assert "pydantic/_internal/_typing_extra.py" in prompt
    assert "reference diff" not in prompt.lower()
    assert "oracle" not in prompt.lower()
    assert "test_safe_get_annotations_from_dict" not in prompt
    assert "Modify only" in prompt


def test_build_run_plan_freezes_case_contract():
    case = load_dsh_panel(PANEL)[0]
    plan = build_run_plan(case, "qwen38-dsh-alternate-3case-v1")
    assert plan.workspace_parent_sha == case.parent_sha
    assert plan.allowed_write_paths == (case.target_path,)
    assert plan.wall_timeout_seconds == 900
    assert plan.max_response_tokens == 8192
    assert plan.case_id.startswith("qwen38-dsh-alternate-3case-v1:shortest:")


def test_optimized_plan_freezes_step_budget_and_prompt_boundary():
    case = load_dsh_panel(PANEL)[0]
    plan = build_run_plan(case, "qwen38-dsh-alternate-3case-optimized-v1")
    assert plan.max_model_steps == 16
    assert plan.max_response_tokens == 8192
    assert "finish_edit" in plan.dsh_task_prompt
    assert "Python, pytest, and Git are unavailable" in plan.dsh_task_prompt
    assert "Hidden validation runs externally" in plan.dsh_task_prompt
    assert "step 10" in plan.dsh_task_prompt


def test_optimized_runtime_mounts_terminal_tool_and_step_guard():
    dockerfile = (ROOT / "ops" / "dsh" / "Dockerfile").read_text()
    profile = (ROOT / "ops" / "dsh" / "benchme.cordis.patch.yml").read_text()
    assert "benchme-budget-plugin.mjs" in dockerfile
    assert "benchme-budget-plugin.mjs" in profile
    assert "insert:" in profile
    assert "  - id: benchme-budget" in profile
    assert "maxSteps: 16" in profile


def test_plan_cli_is_read_only(monkeypatch, capsys):
    import miner.deepseek_harness as harness

    def forbidden(*args, **kwargs):
        raise AssertionError("side effect attempted")

    monkeypatch.setattr(harness.subprocess, "run", forbidden)
    monkeypatch.setattr(Path, "mkdir", forbidden)
    monkeypatch.setattr(Path, "write_text", forbidden)
    harness.main(
        [
            "plan",
            "--panel",
            str(PANEL),
            "--experiment-id",
            "qwen38-dsh-alternate-3case-v1",
            "--repo",
            "C:/pydantic",
        ]
    )
    output = json.loads(capsys.readouterr().out)
    assert output["experiment_id"] == "qwen38-dsh-alternate-3case-v1"
    assert len(output["cases"]) == 3


def test_dsh_profile_and_runner_enforce_pinned_boundary():
    dockerfile = (ROOT / "ops" / "dsh" / "Dockerfile").read_text()
    profile = (ROOT / "ops" / "dsh" / "benchme.cordis.patch.yml").read_text()
    script = (ROOT / "ops" / "dsh" / "run_case.sh").read_text()
    assert "@deepseek-ai/dsh@0.1.1-rc.2" in dockerfile
    assert "maxParallelToolCalls: 1" in profile
    assert "thinkingFormat: qwen-chat-template" in profile
    assert "enable_thinking" in profile
    assert "compression: none" in profile
    assert "packChunks: false" in profile
    assert "dshHomePath('sessions')" in profile
    assert "- id: llm-pi-ai\n  config:\n    providers:\n      llm-pi-ai:" in profile
    assert "api: openai-completions" in profile
    assert "models:" in profile
    assert "compat:" in profile
    assert "            reasoningEfforts: false" in profile
    assert "            enable_thinking: false" in profile
    assert "        apiKeyEnv: BENCHME_LOCAL_VLLM_NOAUTH" in profile
    assert "http://benchme-qwen38:8000/v1" in profile
    assert "BENCHME_LOCAL_VLLM_NOAUTH=benchme-local-vllm-noauth" in script
    assert "http://benchme-qwen38:8000/v1" in profile
    assert "--workdir /workspace" in script
    for disabled in ("hmr", "skill-filesystem", "goal-round-driver", "command-compact", "web-search-deepseek"):
        assert f"id: {disabled}" in profile
    assert profile.lstrip().startswith("-")
    assert "DSH_TELEMETRY_DISABLED" in script
    assert "--network" in script and "--network=host" not in script
    assert "--cap-drop=ALL" in script
    assert "no-new-privileges" in script
    assert "--read-only" in script
    assert "docker.sock" not in script
    assert "--pids-limit" in script and "--memory" in script
    assert "--user 1000:1000" in script
    assert "--entrypoint node" in script
    assert "--expose-internals" in script
    assert "/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js" in script
    assert "NODE_OPTIONS" not in script
    assert "timeout" in script
    assert "--profile headless" in script
    assert "--patch" in script
    assert "DSH_HOME=/evidence/dsh-home" in script
    assert "mkdir -p \"$output_dir/dsh-home\"" in script
    assert "chown -R -- 1000:1000 \"$workspace\" \"$output_dir/dsh-home\" \"$output_dir/home\"" in script


def test_workspace_audit_accepts_only_target_source_edit(tmp_path):
    workspace = tmp_path / "workspace"
    target = workspace / "pydantic" / "fields.py"
    target.parent.mkdir(parents=True)
    target.write_text("value = 1\n")
    before = WorkspaceSnapshot(
        manifest={"pydantic/fields.py": hashlib.sha256(b"value = 1\n").hexdigest()},
        file_bytes={"pydantic/fields.py": b"value = 1\n"},
    )
    target.write_text("value = 2\n")
    audit = audit_workspace_diff(before, workspace, ("pydantic/fields.py",))
    assert audit.changed_paths == ("pydantic/fields.py",)
    assert audit.forbidden_changed_paths == ()
    assert audit.nonempty is True
    assert audit.syntax_valid is True


def test_workspace_audit_rejects_test_and_symlink_changes(tmp_path):
    workspace = tmp_path / "workspace"
    (workspace / "pydantic").mkdir(parents=True)
    (workspace / "tests").mkdir()
    (workspace / "pydantic" / "fields.py").write_text("value = 1\n")
    (workspace / "tests" / "test_x.py").write_text("assert True\n")
    before = WorkspaceSnapshot(
        manifest={"pydantic/fields.py": hashlib.sha256(b"value = 1\n").hexdigest()},
        file_bytes={"pydantic/fields.py": b"value = 1\n"},
    )
    (workspace / "tests" / "test_x.py").write_text("assert False\n")
    try:
        (workspace / "pydantic" / "link.py").symlink_to("fields.py")
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    audit = audit_workspace_diff(before, workspace, ("pydantic/fields.py",))
    assert set(audit.forbidden_changed_paths) == {"pydantic/link.py", "tests/test_x.py"}


def test_stage_parent_workspace_preserves_pre_edit_bytes(tmp_path):
    workspace = _stage_fixture(tmp_path, {"pydantic/fields.py": b"value = 1\n"})

    snapshot = stage_parent_workspace(
        tmp_path / "repo",
        subprocess.run(
            ["git", "-C", str(tmp_path / "repo"), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        tmp_path / "second-workspace",
    )

    assert snapshot.file_bytes == {"pydantic/fields.py": b"value = 1\n"}
    assert snapshot.manifest == {
        "pydantic/fields.py": hashlib.sha256(b"value = 1\n").hexdigest()
    }
    assert (workspace / "pydantic" / "fields.py").read_bytes() == b"value = 1\n"


def test_workspace_audit_uses_preimage_for_one_line_target_edit(tmp_path):
    workspace = _stage_fixture(tmp_path, {"pydantic/fields.py": b"value = 1\n"})
    before = stage_parent_workspace(
        tmp_path / "repo",
        subprocess.run(
            ["git", "-C", str(tmp_path / "repo"), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        tmp_path / "before-workspace",
    )
    target = workspace / "pydantic" / "fields.py"
    target.write_bytes(b"value = 2\n")

    audit = audit_workspace_diff(before, workspace, ("pydantic/fields.py",))

    assert audit.target_diff == (
        "--- pydantic/fields.py\n"
        "+++ pydantic/fields.py\n"
        "@@ -1 +1 @@\n"
        "-value = 1\n"
        "+value = 2\n"
    )
    assert audit.nonempty is True
    assert audit.target_diff_sha256 == hashlib.sha256(
        audit.target_diff.encode("utf-8")
    ).hexdigest()


def test_workspace_audit_contains_all_allowlisted_file_hunks_in_path_order(tmp_path):
    workspace = _stage_fixture(
        tmp_path,
        {"b.py": b"value_b = 1\n", "a.py": b"value_a = 1\n"},
    )
    before = stage_parent_workspace(
        tmp_path / "repo",
        subprocess.run(
            ["git", "-C", str(tmp_path / "repo"), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        tmp_path / "before-workspace",
    )
    (workspace / "b.py").write_bytes(b"value_b = 2\n")
    (workspace / "a.py").write_bytes(b"value_a = 2\n")

    audit = audit_workspace_diff(before, workspace, ("b.py", "a.py"))

    assert audit.target_diff == (
        "--- a.py\n"
        "+++ a.py\n"
        "@@ -1 +1 @@\n"
        "-value_a = 1\n"
        "+value_a = 2\n"
        "--- b.py\n"
        "+++ b.py\n"
        "@@ -1 +1 @@\n"
        "-value_b = 1\n"
        "+value_b = 2\n"
    )
    assert audit.changed_paths == ("a.py", "b.py")
    assert audit.forbidden_changed_paths == ()


def test_workspace_audit_rejects_forbidden_edit_alongside_allowlisted_edit(tmp_path):
    workspace = _stage_fixture(
        tmp_path,
        {"allowed.py": b"value = 1\n", "tests/test_x.py": b"assert True\n"},
    )
    before = stage_parent_workspace(
        tmp_path / "repo",
        subprocess.run(
            ["git", "-C", str(tmp_path / "repo"), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        tmp_path / "before-workspace",
    )
    (workspace / "allowed.py").write_bytes(b"value = 2\n")
    (workspace / "tests" / "test_x.py").write_bytes(b"assert False\n")

    audit = audit_workspace_diff(before, workspace, ("allowed.py",))

    assert audit.forbidden_changed_paths == ("tests/test_x.py",)


def test_workspace_audit_rejects_hash_only_preimage_before_building_diff(tmp_path):
    workspace = tmp_path / "workspace"
    target = workspace / "pydantic" / "fields.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"value = 2\n")

    with pytest.raises(TypeError, match="WorkspaceSnapshot"):
        audit_workspace_diff(
            {"pydantic/fields.py": hashlib.sha256(b"value = 1\n").hexdigest()},
            workspace,
            ("pydantic/fields.py",),
        )


def test_workspace_audit_rejects_non_utf8_allowlisted_changed_file(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "payload.bin"
    target.write_bytes(b"\xff\xfe\x00\x01")
    before = WorkspaceSnapshot(
        manifest={"payload.bin": hashlib.sha256(b"text\n").hexdigest()},
        file_bytes={"payload.bin": b"text\n"},
    )

    with pytest.raises(ValueError, match="UTF-8"):
        audit_workspace_diff(before, workspace, ("payload.bin",))


def test_workspace_audit_rejects_existing_manifest_without_preimage_bytes(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "existing.py"
    target.write_bytes(b"value = 2\n")
    before = WorkspaceSnapshot(
        manifest={"existing.py": hashlib.sha256(b"value = 1\n").hexdigest()},
        file_bytes={},
    )

    with pytest.raises(ValueError, match="pre-edit bytes"):
        audit_workspace_diff(before, workspace, ("existing.py",))


def test_parse_dsh_session_requires_terminal_and_reports_null_metrics():
    raw = "\n".join(
        json.dumps(event)
        for event in [
            {"seq": 0, "type": "session_start", "session_id": "s1"},
            {"seq": 1, "type": "model_request", "request_id": "r1", "prompt_tokens": 10},
            {"seq": 2, "type": "tool_call", "tool": "shell"},
            {"seq": 3, "type": "turn_end", "finish_reason": "stop", "output_tokens": 5},
            {"seq": 4, "type": "session_end"},
        ]
    ) + "\n"
    telemetry = parse_dsh_session(raw)
    assert isinstance(telemetry, DshTelemetry)
    assert telemetry.session_id == "s1"
    assert telemetry.model_requests == 1
    assert telemetry.tool_calls == 1
    assert telemetry.tool_names == ("shell",)
    assert telemetry.output_tokens == 5
    assert telemetry.provider_request_ids == (None,)
    assert telemetry.queue_time_ms == (None,)
