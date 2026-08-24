import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from miner.opencode_runner import (
    EvidenceError,
    ExactValueScanner,
    OPEN_CODE_BASE_IMAGE,
    OpenCodeAttempt,
    OpenCodeIdentity,
    OpenCodeParseError,
    OpenCodeRunner,
    WorkspaceAuditError,
    audit_workspace_change,
    build_docker_invocation,
    build_export_invocation,
    parse_opencode_result,
    snapshot_workspace,
)


SESSION_ID = "ses_synthetic_001"
PROJECT_ID = "prj_synthetic_001"
PROVIDER_ID = "opencode-go"
MODEL_ID = "deepseek-v4-flash"
MODEL = f"{PROVIDER_ID}/{MODEL_ID}"
LOGICAL_KEY = "opencode-go:spec:synthetic:1"
PROMPT = b"synthetic prompt bytes; never put these bytes in argv"


def _tokens():
    return {"total": 18, "input": 5, "output": 7, "reasoning": 2, "cache": {"read": 3, "write": 4}}


def _part_base(part_id, message_id="msg_assistant_001"):
    return {"id": part_id, "sessionID": SESSION_ID, "messageID": message_id}


def _parts():
    step_start = {**_part_base("prt_step_start"), "type": "step-start"}
    reasoning = {
        **_part_base("prt_reasoning"),
        "type": "reasoning",
        "text": "inspect the target",
        "time": {"start": 1001, "end": 1002},
    }
    tool = {
        **_part_base("prt_tool"),
        "type": "tool",
        "callID": "call_read_001",
        "tool": "read",
        "state": {
            "status": "completed",
            "input": {"filePath": "/workspace/src/target.py"},
            "output": "value = 1\n",
            "title": "Read src/target.py",
            "metadata": {},
            "time": {"start": 1003, "end": 1004},
        },
    }
    text = {**_part_base("prt_text"), "type": "text", "text": "value = 2", "time": {"start": 1005, "end": 1006}}
    retry = {
        **_part_base("prt_retry"),
        "type": "retry",
        "attempt": 1,
        "error": {
            "name": "APIError",
            "data": {"message": "transient provider error", "isRetryable": True},
        },
        "time": {"created": 1004},
    }
    step_finish = {
        **_part_base("prt_step_finish"),
        "type": "step-finish",
        "reason": "stop",
        "cost": 0.0125,
        "tokens": _tokens(),
    }
    return step_start, reasoning, tool, text, retry, step_finish


def _export_payload():
    step_start, reasoning, tool, text, retry, step_finish = _parts()
    return {
        "info": {
            "id": SESSION_ID,
            "title": LOGICAL_KEY,
            "version": "1.18.15",
            "projectID": PROJECT_ID,
            "directory": "/workspace",
            "cost": 0.0125,
            "tokens": _tokens(),
            "time": {"created": 1000, "updated": 1010},
        },
        "messages": [
            {
                "info": {
                    "id": "msg_user_001",
                    "sessionID": SESSION_ID,
                    "role": "user",
                    "providerID": PROVIDER_ID,
                    "modelID": MODEL_ID,
                    "time": {"created": 1000},
                },
                "parts": [{**_part_base("prt_user_text", "msg_user_001"), "type": "text", "text": PROMPT.decode()}],
            },
            {
                "info": {
                    "id": "msg_assistant_001",
                    "sessionID": SESSION_ID,
                    "role": "assistant",
                    "providerID": PROVIDER_ID,
                    "modelID": MODEL_ID,
                    "agent": "benchme",
                    "finish": "stop",
                    "cost": 0.0125,
                    "tokens": _tokens(),
                    "time": {"created": 1001, "completed": 1007},
                },
                "parts": [step_start, reasoning, tool, retry, text, step_finish],
            },
        ],
    }


def _run_events():
    step_start, reasoning, tool, text, _retry, step_finish = _parts()
    return [
        {"type": "step_start", "timestamp": 1001, "sessionID": SESSION_ID, "part": step_start},
        {"type": "reasoning", "timestamp": 1002, "sessionID": SESSION_ID, "part": reasoning},
        {"type": "tool_use", "timestamp": 1004, "sessionID": SESSION_ID, "part": tool},
        {"type": "error", "timestamp": 1004, "sessionID": SESSION_ID, "error": {"name": "APIError", "data": {"message": "transient provider error"}}},
        {"type": "text", "timestamp": 1006, "sessionID": SESSION_ID, "part": text},
        {"type": "step_finish", "timestamp": 1007, "sessionID": SESSION_ID, "part": step_finish},
    ]


def _jsonl(events):
    return b"".join(json.dumps(event, sort_keys=True).encode("utf-8") + b"\n" for event in events)


def _attempt(tmp_path, *, prompt=PROMPT):
    case = tmp_path / "case"
    case.mkdir()
    workspace = case / "workspace"
    config = case / "config"
    data = case / "data"
    cache = case / "cache"
    evidence = case / "evidence"
    for directory in (workspace, config, data, cache, evidence):
        directory.mkdir()
    (workspace / "src").mkdir()
    (workspace / "src" / "target.py").write_text("value = 1\n", encoding="utf-8")
    committed_config = Path(__file__).parents[2] / "ops" / "opencode" / "config" / "opencode.json"
    (config / "opencode.json").write_text(committed_config.read_text(encoding="utf-8"), encoding="utf-8")
    plugin = case / "benchme-guard.js"
    plugin.write_text("// synthetic approved plugin\n", encoding="utf-8")
    # The real credential file is a read-only host input, not a copied artifact
    # inside the immutable attempt root.
    auth = tmp_path / "host-auth.json"
    auth.write_text('{"token":"auth-value"}\n', encoding="utf-8")
    return OpenCodeAttempt(
        logical_key=LOGICAL_KEY,
        prompt=prompt,
        case_root=case,
        workspace=workspace,
        config=config,
        data=data,
        cache=cache,
        evidence=evidence,
        auth_file=auth,
        plugin_file=plugin,
        write_allowlist=("src/target.py",),
        title=LOGICAL_KEY,
        agent="benchme",
        image="benchme-opencode-go@sha256:" + "a" * 64,
    )


def _mount_source(argv, target):
    for index, item in enumerate(argv):
        if item == "--mount":
            mount = argv[index + 1]
            if f"dst={target}" in mount:
                return Path(next(piece.split("=", 1)[1] for piece in mount.split(",") if piece.startswith("src=")))
    raise AssertionError(f"missing mount for {target}: {argv}")


def test_parse_run_events_and_export_into_typed_result():
    result = parse_opencode_result(
        _jsonl(_run_events()),
        _export_payload(),
        expected_identity=OpenCodeIdentity(
            session_id=SESSION_ID,
            provider_id=PROVIDER_ID,
            model_id=MODEL_ID,
        ),
    )

    assert result.session_id == SESSION_ID
    assert result.title == LOGICAL_KEY
    assert result.version == "1.18.15"
    assert result.project_id == PROJECT_ID
    assert result.directory == "/workspace"
    assert result.provider_id == PROVIDER_ID
    assert result.model_id == MODEL_ID
    assert len(result.steps) == 1
    assert result.steps[0].finish_reason == "stop"
    assert result.final_text == "value = 2"
    assert result.finish_reasons == ("stop",)
    assert result.tokens.input == 5
    assert result.tokens.output == 7
    assert result.tokens.reasoning == 2
    assert result.tokens.cache_read == 3
    assert result.tokens.cache_write == 4
    assert result.cost == pytest.approx(0.0125)
    assert result.tools[0].tool == "read"
    assert result.tools[0].call_id == "call_read_001"
    assert result.tools[0].path == "/workspace/src/target.py"
    assert result.tools[0].relative_path == "src/target.py"
    assert result.tools[0].state == "completed"
    assert [event.kind for event in result.internal_events] == ["error", "retry"]


def test_parse_accepts_export_reasoning_when_nonthinking_run_omits_reasoning_event():
    events = [event for event in _run_events() if event["type"] != "reasoning"]
    result = parse_opencode_result(_jsonl(events), _export_payload())
    assert result.reasoning_text == "inspect the target"


def test_export_root_model_identity_is_checked_when_present():
    exported = _export_payload()
    exported["info"]["model"] = {"providerID": "wrong-provider", "id": MODEL_ID}
    with pytest.raises(OpenCodeParseError, match="identity|model|provider"):
        parse_opencode_result(_jsonl(_run_events()), exported)


def test_expected_session_metadata_identity_is_checked_when_supplied():
    with pytest.raises(OpenCodeParseError, match="identity|title"):
        parse_opencode_result(
            _jsonl(_run_events()),
            _export_payload(),
            expected_identity=OpenCodeIdentity(SESSION_ID, PROVIDER_ID, MODEL_ID, title="wrong-title"),
        )


def test_assistant_error_is_preserved_as_internal_evidence():
    exported = _export_payload()
    exported["messages"][1]["info"]["error"] = {
        "name": "APIError",
        "data": {"message": "provider recovered after an internal error"},
    }
    result = parse_opencode_result(_jsonl(_run_events()), exported)
    assert [event.kind for event in result.internal_events] == ["error", "assistant_error", "retry"]


@pytest.mark.parametrize(
    "mutator,match",
    [
        (lambda events, export: events[:-1], "incomplete|finish"),
        (lambda events, export: [{**events[0], "sessionID": "ses_wrong"}, *events[1:]], "identity|session"),
        (lambda events, export: [{"type": "unknown", "sessionID": SESSION_ID}], "unknown|event"),
        (lambda events, export: (events, {**export, "info": {**export["info"], "id": "ses_wrong"}}), "identity|session"),
        (lambda events, export: (events, {**export, "messages": []}), "assistant|message|incomplete"),
    ],
)
def test_malformed_incomplete_or_identity_mismatched_streams_fail_closed(mutator, match):
    events = _run_events()
    export = _export_payload()
    changed = mutator(events, export)
    if isinstance(changed, tuple):
        events, export = changed
    else:
        events = changed
    raw_events = events if isinstance(events, bytes) else _jsonl(events)
    with pytest.raises(OpenCodeParseError, match=match):
        parse_opencode_result(raw_events, export)


def test_malformed_json_line_fails_closed_before_any_partial_result():
    with pytest.raises(OpenCodeParseError, match="JSON|malformed"):
        parse_opencode_result(_jsonl(_run_events()) + b"{not-json}\n", _export_payload())


def test_dockerfile_is_a_minimal_pinned_non_root_derivation():
    dockerfile = Path(__file__).parents[2] / "ops" / "opencode" / "Dockerfile"
    text = dockerfile.read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert lines[0] == f"FROM {OPEN_CODE_BASE_IMAGE}"
    assert "3.24.1" in text
    assert any(line.startswith("RUN ") for line in lines)
    assert "addgroup" in text and "adduser" in text
    assert "10001" in text and "/home/opencode" in text
    assert "/home/opencode/.local/share/opencode" in text
    assert "/home/opencode/.local/state/opencode" in text
    assert "/home/opencode/.config/opencode" in text
    assert "/home/opencode/.cache/opencode" in text
    assert "USER opencode" in text
    assert "ENV HOME" not in text
    assert "apk add" not in text and "apt-get" not in text and "npm " not in text
    assert "ENTRYPOINT" not in text and "CMD " not in text


def test_committed_native_config_is_fail_closed_and_defines_the_frozen_agent():
    path = Path(__file__).parents[2] / "ops" / "opencode" / "config" / "opencode.json"
    gitignore = path.parent / ".gitignore"
    assert gitignore.read_text(encoding="utf-8").splitlines() == [
        "node_modules",
        "package.json",
        "package-lock.json",
        "bun.lock",
    ]
    config = json.loads(path.read_text(encoding="utf-8"))
    assert config["model"] == MODEL
    assert config["default_agent"] == "benchme"
    assert config["share"] == "disabled"
    assert config["autoupdate"] is False
    assert config["snapshot"] is False
    assert config["mcp"] == {}
    assert config["lsp"] is False
    assert config["formatter"] is False
    assert config["permission"]["*"] == "deny"
    assert config["permission"]["external_directory"] == "deny"
    assert {name for name, action in config["permission"].items() if action == "allow"} == {
        "read",
        "glob",
        "grep",
        "edit",
    }
    assert config["plugin"] == ["/plugin/benchme-guard.js"]
    agent = config["agent"]["benchme"]
    assert agent["mode"] == "primary"
    assert agent["model"] == MODEL
    assert agent["steps"] == 32
    assert agent["permission"] == config["permission"]
    assert agent["tools"] == config["tools"]
    assert config["subagent_depth"] == 0


def test_docker_invocation_keeps_prompt_on_stdin_and_enforces_the_guarded_contract(tmp_path):
    attempt = _attempt(tmp_path)
    invocation = build_docker_invocation(attempt)
    argv = invocation.argv
    env = invocation.env

    assert invocation.stdin == PROMPT
    assert PROMPT.decode() not in "\0".join(argv)
    assert PROMPT.decode() not in "\0".join(f"{key}={value}" for key, value in env.items())
    assert attempt.image in argv
    assert "--rm" in argv
    assert "--read-only" in argv
    assert argv[argv.index("--user") + 1] == "opencode"
    assert argv[argv.index("--cap-drop") + 1] == "ALL"
    assert "--security-opt" in argv and "no-new-privileges" in argv
    assert argv[argv.index("--pids-limit") + 1] == "64"
    assert "--tmpfs" in argv
    tmpfs = argv[argv.index("--tmpfs") + 1]
    assert tmpfs.startswith("/tmp:") and "nodev" in tmpfs and "mode=1777" in tmpfs
    assert all(
        f"dst={target}" in ",".join(argv)
        for target in (
            "/workspace",
            "/home/opencode/.local/share/opencode",
            "/home/opencode/.cache/opencode",
            "/home/opencode/.local/state",
            "/evidence",
            "/home/opencode/.config/opencode",
            "/plugin/benchme-guard.js",
        )
    )
    assert any("dst=/home/opencode/.config/opencode" in item and item.endswith(",readonly") for item in argv)
    assert any("dst=/plugin/benchme-guard.js" in item and item.endswith(",readonly") for item in argv)
    assert any("auth.json" in item and item.endswith(",readonly") for item in argv)
    assert not any(item.endswith(",rw") or item.endswith(",ro") for item in argv)
    assert "--workdir" in argv and argv[argv.index("--workdir") + 1] == "/workspace"
    assert env["OPENCODE_DISABLE_CLAUDE_CODE"] == "1"
    assert env["OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"] == "16384"
    assert "HOME" not in env
    assert env["XDG_CONFIG_HOME"] == "/home/opencode/.config"
    assert env["XDG_DATA_HOME"] == "/home/opencode/.local/share"
    assert env["XDG_CACHE_HOME"] == "/home/opencode/.cache"
    assert env["XDG_STATE_HOME"] == "/home/opencode/.local/state"
    assert env["OPENCODE_CONFIG_DIR"] == "/home/opencode/.config/opencode"
    assert [argv[argv.index(flag) + 1] for flag in ("--model", "--agent", "--title", "--dir")] == [MODEL, "benchme", LOGICAL_KEY, "/workspace"]
    assert "run" in argv and "--format" in argv and argv[argv.index("--format") + 1] == "json"
    assert "--auto" not in argv and "--yolo" not in argv
    assert "--network=none" not in argv and "--network" not in argv
    assert invocation.timeout_seconds == 1800
    assert invocation.controller_attempts == 1
    assert invocation.controller_retries == 0
    image_index = argv.index(attempt.image)
    assert argv[image_index + 1] == "run", "the image already has ENTRYPOINT [opencode]"
    assert argv[image_index + 1] != "opencode"

    export = build_export_invocation(attempt, SESSION_ID)
    export_image_index = export.argv.index(attempt.image)
    assert export.argv[export_image_index + 1 : export_image_index + 3] == ("export", SESSION_ID)


def test_docker_builder_rejects_a_prompt_embedded_in_any_model_visible_argument(tmp_path):
    attempt = _attempt(tmp_path)
    with pytest.raises(ValueError, match="prompt|stdin"):
        build_docker_invocation(replace(attempt, title=PROMPT.decode("utf-8")))


def test_workspace_audit_changed_target_is_authoritative_and_no_change_is_explicit(tmp_path):
    before_root = tmp_path / "before"
    after_root = tmp_path / "after"
    for root in (before_root, after_root):
        (root / "src").mkdir(parents=True)
        (root / "src" / "target.py").write_text("value = 1\n", encoding="utf-8")
    before = snapshot_workspace(before_root)
    unchanged = snapshot_workspace(after_root)
    no_change = audit_workspace_change(before, unchanged, ("src/target.py",))
    assert no_change.status == "no_change"
    assert no_change.authoritative_diff == ""

    (after_root / "src" / "target.py").write_text("value = 2\n", encoding="utf-8")
    changed = audit_workspace_change(before, snapshot_workspace(after_root), ("src/target.py",))
    assert changed.status == "changed"
    assert changed.changed_paths == ("src/target.py",)
    assert "diff --git a/src/target.py b/src/target.py" in changed.authoritative_diff
    assert "-value = 1" in changed.authoritative_diff
    assert "+value = 2" in changed.authoritative_diff


@pytest.mark.parametrize("mutation", ["created", "deleted", "forbidden", "non_utf8"])
def test_workspace_audit_fails_closed_for_created_deleted_forbidden_or_non_utf8_changes(tmp_path, mutation):
    before_root = tmp_path / "before"
    after_root = tmp_path / "after"
    for root in (before_root, after_root):
        (root / "src").mkdir(parents=True)
        (root / "src" / "target.py").write_text("value = 1\n", encoding="utf-8")
    if mutation == "created":
        (after_root / "src" / "new.py").write_text("new = 1\n", encoding="utf-8")
    elif mutation == "deleted":
        (after_root / "src" / "target.py").unlink()
    elif mutation == "forbidden":
        (after_root / "src" / "other.py").write_text("other = 1\n", encoding="utf-8")
    elif mutation == "non_utf8":
        (after_root / "src" / "target.py").write_bytes(b"\xff\xfe")

    with pytest.raises(WorkspaceAuditError, match="created|deleted|allowlist|UTF-8"):
        audit_workspace_change(snapshot_workspace(before_root), snapshot_workspace(after_root), ("src/target.py",))


def test_workspace_snapshot_rejects_symlink_and_nonregular_entries(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "target.py").write_text("value = 1\n", encoding="utf-8")
    try:
        (root / "link.py").symlink_to(root / "target.py")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink test requires filesystem support: {exc}")
    with pytest.raises(WorkspaceAuditError, match="symlink|regular|reparse"):
        snapshot_workspace(root)


def test_runner_persists_one_write_once_terminal_and_offline_export_without_retry(tmp_path):
    attempt = _attempt(tmp_path)
    calls = []

    def fake_process(argv, **kwargs):
        calls.append((tuple(argv), kwargs))
        evidence_source = _mount_source(argv, "/evidence")
        evidence_source.mkdir(parents=True, exist_ok=True)
        (evidence_source / "guard.jsonl").write_text(
            '{"event":"guard_decision","decision":"allow","tool":"read","path":"src/target.py"}\n',
            encoding="utf-8",
        )
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        (attempt.workspace / "src" / "target.py").write_text("value = 2\n", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert result.record["terminal_status"] == "completed"
    assert result.record["attempt_count"] == 1
    assert result.record["retry_count"] == 0
    assert result.parsed is not None and result.parsed.final_text == "value = 2"
    assert result.audit is not None and result.audit.status == "changed"
    assert len(calls) == 2
    assert "run" in calls[0][0] and "export" in calls[1][0]
    assert PROMPT not in calls[0][1]["env"].get("BENCHME_PROMPT", "").encode()
    assert calls[0][1]["input"] == PROMPT
    assert calls[1][1]["input"] == b""
    assert (attempt.case_root / "raw" / "stdout.jsonl").is_file()
    assert (attempt.case_root / "raw" / "stderr.txt").is_file()
    assert (attempt.case_root / "raw" / "export.json").is_file()
    assert (attempt.case_root / "evidence" / "guard.jsonl").is_file()
    assert (attempt.case_root / "audit" / "before-manifest.json").is_file()
    assert (attempt.case_root / "audit" / "after-manifest.json").is_file()
    assert (attempt.case_root / "authoritative.patch").is_file()
    assert (attempt.case_root / "metadata.json").is_file()
    assert (attempt.case_root / "hashes.json").is_file()
    terminal_bytes = (attempt.case_root / "terminal.json").read_bytes()
    with pytest.raises((FileExistsError, OpenCodeParseError, RuntimeError)):
        OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert (attempt.case_root / "terminal.json").read_bytes() == terminal_bytes
    assert len(calls) == 2


def test_process_and_parse_failures_still_create_terminal_apparatus_rows(tmp_path):
    attempt = _attempt(tmp_path)
    calls = []

    def failed_process(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 17, stdout=b"partial-not-json\n", stderr=b"transport failed\n")

    result = OpenCodeRunner(process_runner=failed_process).run(attempt)
    assert result.record["terminal_status"] == "apparatus"
    assert result.record["apparatus_status"] == "apparatus"
    assert result.record["reason"]
    assert len(calls) == 1
    assert (attempt.case_root / "terminal.json").is_file()
    assert (attempt.case_root / "raw" / "stdout.jsonl").read_bytes() == b"partial-not-json\n"
    assert (attempt.case_root / "evidence" / "guard.jsonl").is_file()


def test_exact_secret_match_writes_only_sanitized_contamination_terminal(tmp_path):
    secret = "credential-value-001"
    attempt = _attempt(tmp_path)

    def contaminated_process(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stdout=(secret + "\n").encode(), stderr=b"")

    scanner = ExactValueScanner(lambda: (value for value in (secret,)))
    result = OpenCodeRunner(process_runner=contaminated_process, secret_scanner=scanner).run(attempt)
    terminal = json.loads((attempt.case_root / "terminal.json").read_text(encoding="utf-8"))
    assert result.record["terminal_status"] == "secret_contamination"
    assert terminal["artifact"] == "stdout"
    assert terminal["sha256"] != ""
    assert terminal["length"] == len(secret.encode()) + 1
    serialized = "\n".join(path.read_text(encoding="utf-8") for path in attempt.case_root.rglob("*.json") if path.name == "terminal.json")
    assert secret not in serialized
    assert "auth.json" not in serialized
    assert not (attempt.case_root / "raw" / "stdout.jsonl").exists()
    assert not (attempt.case_root / "raw" / "export.json").exists()
    assert not (attempt.case_root / "metadata.json").exists()
    assert not (attempt.case_root / "authoritative.patch").exists()


def test_runner_requires_native_permission_config_before_starting_process(tmp_path):
    attempt = _attempt(tmp_path)
    (attempt.config / "opencode.json").write_text("{}\n", encoding="utf-8")
    calls = []

    def should_not_start(argv, **kwargs):
        calls.append(argv)
        raise AssertionError("invalid native config must stop before Docker")

    result = OpenCodeRunner(process_runner=should_not_start).run(attempt)
    assert calls == []
    assert result.record["terminal_status"] == "apparatus"
    assert result.record["reason"] == "runner_exception"


def test_runner_requires_native_config_to_deny_unlisted_tools(tmp_path):
    attempt = _attempt(tmp_path)
    config = json.loads((attempt.config / "opencode.json").read_text(encoding="utf-8"))
    config["permission"].pop("*")
    (attempt.config / "opencode.json").write_text(json.dumps(config), encoding="utf-8")
    calls = []

    def should_not_start(argv, **kwargs):
        calls.append(argv)
        raise AssertionError("unlisted native tools must be denied before Docker")

    result = OpenCodeRunner(process_runner=should_not_start).run(attempt)
    assert calls == []
    assert result.record["terminal_status"] == "apparatus"


@pytest.mark.parametrize(
    "mutation",
    ["wrong_default_agent", "wrong_steps", "extra_enabled_tool", "snapshot_enabled", "extra_provider"],
)
def test_runner_rejects_a_nonfrozen_agent_or_runtime_profile_before_docker(tmp_path, mutation):
    attempt = _attempt(tmp_path)
    config_path = attempt.config / "opencode.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config.update(
        {
            "model": MODEL,
            "default_agent": "benchme",
            "enabled_providers": ["opencode-go"],
            "share": "disabled",
            "autoupdate": False,
            "snapshot": False,
            "subagent_depth": 0,
            "mcp": {},
            "lsp": False,
            "formatter": False,
            "tools": {"read": True, "glob": True, "grep": True, "edit": True, "bash": False},
            "agent": {
                "benchme": {
                    "mode": "primary",
                    "model": MODEL,
                    "steps": 32,
                    "tools": {"read": True, "glob": True, "grep": True, "edit": True, "bash": False},
                    "permission": dict(config["permission"]),
                }
            },
        }
    )
    if mutation == "wrong_default_agent":
        config["default_agent"] = "build"
    elif mutation == "wrong_steps":
        config["agent"]["benchme"]["steps"] = 33
    elif mutation == "extra_enabled_tool":
        config["agent"]["benchme"]["tools"]["bash"] = True
    elif mutation == "snapshot_enabled":
        config["snapshot"] = True
    elif mutation == "extra_provider":
        config["enabled_providers"].append("anthropic")
    config_path.write_text(json.dumps(config), encoding="utf-8")
    calls = []

    def should_not_start(argv, **kwargs):
        calls.append(argv)
        raise AssertionError("nonfrozen runtime profile must stop before Docker")

    result = OpenCodeRunner(process_runner=should_not_start).run(attempt)
    assert result.record["terminal_status"] == "apparatus"
    assert calls == []


def test_runner_rejects_a_nonempty_prior_physical_output_root_without_overwrite(tmp_path):
    attempt = _attempt(tmp_path)
    (attempt.case_root / "raw").mkdir()
    (attempt.case_root / "raw" / "stale.txt").write_text("stale\n", encoding="utf-8")
    with pytest.raises(EvidenceError, match="fresh|already|output"):
        OpenCodeRunner(process_runner=lambda *args, **kwargs: pytest.fail("must not start")).run(attempt)
