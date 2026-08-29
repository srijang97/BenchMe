import copy
import hashlib
import json
import re
import subprocess
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

import miner.opencode_runner as opencode_runner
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
                    "mode": "benchme",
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
    committed_gitignore = committed_config.parent / ".gitignore"
    (config / ".gitignore").write_text(committed_gitignore.read_text(encoding="utf-8"), encoding="utf-8")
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


def _guard_event(
    *,
    decision="allow",
    tool="read",
    session_id=SESSION_ID,
    call_id="call_read_001",
    path="src/target.py",
):
    event = {
        "schema_version": 1,
        "event": "guard_decision",
        "decision": decision,
        "tool": tool,
        "session_id": session_id,
        "call_id": call_id,
        "reason": "within_contract" if decision == "allow" else "unknown tool",
    }
    if decision == "allow":
        event["path"] = path
    else:
        event["path_sha256"] = None
    return event


def _write_guard(argv, rows=None):
    evidence_source = _mount_source(argv, "/evidence")
    evidence_source.mkdir(parents=True, exist_ok=True)
    rows = [_guard_event()] if rows is None else rows
    (evidence_source / "guard.jsonl").write_bytes(_jsonl(rows))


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
    assert result.agent == "benchme"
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
    assert result.session_created == 1000
    assert result.session_updated == 1010
    assert result.session_latency == 10
    assert len(result.assistant_timings) == 1
    assert result.assistant_timings[0].message_id == "msg_assistant_001"
    assert result.assistant_timings[0].created == 1001
    assert result.assistant_timings[0].completed == 1007


def test_parse_preserves_guard_denied_outside_path_without_treating_it_as_executed():
    events = copy.deepcopy(_run_events())
    exported = copy.deepcopy(_export_payload())
    for tool in (events[2]["part"], exported["messages"][1]["parts"][2]):
        tool["state"] = {
            "status": "error",
            "input": {"filePath": "/plugin/benchme-guard.js"},
            "error": "BenchMe guard denied tool execution: path is outside workspace",
            "time": {"start": 1003, "end": 1004},
        }

    result = parse_opencode_result(_jsonl(events), exported)

    assert result.tools[0].state == "error"
    assert result.tools[0].path == "/plugin/benchme-guard.js"
    assert result.tools[0].relative_path is None


def test_parse_pinned_export_without_root_aggregates_accepts_empty_content_and_file_parts():
    exported = _export_payload()
    exported["info"].pop("cost")
    exported["info"].pop("tokens")
    exported["messages"][0]["parts"].append(
        {
            **_part_base("prt_file", "msg_user_001"),
            "type": "file",
            "mime": "text/plain",
            "filename": "target.py",
            "url": "data:text/plain;base64,dmFsdWUgPSAxCg==",
        }
    )
    exported["messages"][1]["parts"][1]["text"] = ""
    exported["messages"][1]["parts"][4]["text"] = ""
    events = _run_events()
    events[1]["part"]["text"] = ""
    events[4]["part"]["text"] = ""

    result = parse_opencode_result(_jsonl(events), exported)

    assert result.reasoning_text == ""
    assert result.final_text == ""
    assert result.tokens.as_mapping() == {
        "input": 5,
        "output": 7,
        "reasoning": 2,
        "cache": {"read": 3, "write": 4},
    }
    assert result.cost == pytest.approx(0.0125)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda part: part.pop("url"),
        lambda part: part.update({"mime": 17}),
        lambda part: part.update({"source": {"type": "file", "path": "src/target.py"}}),
    ],
)
def test_malformed_file_parts_fail_closed(mutation):
    exported = _export_payload()
    part = {
        **_part_base("prt_file", "msg_user_001"),
        "type": "file",
        "mime": "text/plain",
        "url": "data:text/plain;base64,dmFsdWUgPSAxCg==",
    }
    mutation(part)
    exported["messages"][0]["parts"].append(part)
    with pytest.raises(OpenCodeParseError, match="file|mime|url|source"):
        parse_opencode_result(_jsonl(_run_events()), exported)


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


@pytest.mark.parametrize(
    "field,value",
    [
        ("providerID", "wrong-provider"),
        ("modelID", "wrong-model"),
        ("mode", "build"),
    ],
)
def test_expected_assistant_identity_rejects_wrong_provider_model_or_agent(field, value):
    exported = _export_payload()
    exported["messages"][1]["info"][field] = value
    expected = OpenCodeIdentity(
        SESSION_ID,
        PROVIDER_ID,
        MODEL_ID,
        title=LOGICAL_KEY,
        version="1.18.15",
        directory="/workspace",
        agent="benchme",
    )
    with pytest.raises(OpenCodeParseError, match="identity|provider|model|agent"):
        parse_opencode_result(_jsonl(_run_events()), exported, expected_identity=expected)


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


def test_duplicate_tool_call_identifiers_fail_closed_even_when_run_and_export_match():
    events = _run_events()
    events.insert(3, copy.deepcopy(events[2]))
    exported = _export_payload()
    exported["messages"][1]["parts"].insert(3, copy.deepcopy(exported["messages"][1]["parts"][2]))
    with pytest.raises(OpenCodeParseError, match="duplicate|identifier|call"):
        parse_opencode_result(_jsonl(events), exported)


def test_run_export_tool_part_identity_must_match_not_only_call_and_tool():
    exported = copy.deepcopy(_export_payload())
    exported["messages"][1]["parts"][2]["id"] = "prt_substituted_tool"
    with pytest.raises(OpenCodeParseError, match="tool.*identity|part"):
        parse_opencode_result(_jsonl(_run_events()), exported)


def test_run_content_outside_a_started_step_fails_closed():
    events = _run_events()
    text_event = events.pop(4)
    events.insert(0, text_event)
    with pytest.raises(OpenCodeParseError, match="order|step"):
        parse_opencode_result(_jsonl(events), _export_payload())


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
    assert {item.name for item in path.parent.iterdir()} == {"opencode.json", ".gitignore"}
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
    assert "tools" not in config
    assert "tools" not in agent
    assert config["subagent_depth"] == 0


def test_tool_free_specification_profile_has_no_enabled_or_allowed_model_tools(tmp_path):
    root = Path(__file__).parents[2] / "ops" / "opencode"
    source_snapshot = opencode_runner._read_config_snapshot(root / "config")
    spec_snapshot = opencode_runner._read_config_snapshot(root / "config-spec")
    opencode_runner._validate_native_config(source_snapshot, "source_edit")
    opencode_runner._validate_native_config(spec_snapshot, "none")
    with pytest.raises(OpenCodeParseError, match="tool|permission"):
        opencode_runner._validate_native_config(source_snapshot, "none")
    with pytest.raises(OpenCodeParseError, match="tool|permission"):
        opencode_runner._validate_native_config(spec_snapshot, "source_edit")

    attempt = _attempt(tmp_path)
    with pytest.raises(ValueError, match="tool-free|allowlist"):
        replace(attempt, tool_profile="none")
    tool_free = replace(attempt, tool_profile="none", write_allowlist=())
    assert tool_free.tool_profile == "none"


def test_docker_invocation_keeps_prompt_on_stdin_and_enforces_the_guarded_contract(tmp_path):
    attempt = _attempt(tmp_path)
    invocation = build_docker_invocation(attempt)
    argv = invocation.argv
    env = invocation.env

    container_name = "benchme-opencode-" + hashlib.sha256(
        f"{attempt.case_root.resolve()}\0{attempt.logical_key}".encode("utf-8")
    ).hexdigest()[:32]
    expected_prefix = (
        "docker",
        "run",
        "--rm",
        "-i",
        "--name",
        container_name,
        "--read-only",
        "--user",
        "opencode",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "64",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
        "--mount",
        f"type=bind,src={attempt.workspace.resolve()},dst=/workspace",
        "--mount",
        f"type=bind,src={attempt.data.resolve()},dst=/home/opencode/.local/share/opencode",
        "--mount",
        f"type=bind,src={attempt.cache.resolve()},dst=/home/opencode/.cache/opencode",
        "--mount",
        f"type=bind,src={attempt.evidence.resolve()},dst=/evidence",
        "--mount",
        f"type=bind,src={attempt.config.resolve()},dst=/home/opencode/.config/opencode,readonly",
        "--mount",
        f"type=bind,src={attempt.plugin_file.resolve()},dst=/plugin/benchme-guard.js,readonly",
        "--mount",
        f"type=bind,src={attempt.auth_file.resolve()},dst=/home/opencode/.local/share/opencode/auth.json,readonly",
        "--workdir",
        "/workspace",
        "--env",
        "XDG_CONFIG_HOME=/home/opencode/.config",
        "--env",
        "XDG_DATA_HOME=/home/opencode/.local/share",
        "--env",
        "XDG_CACHE_HOME=/home/opencode/.cache",
        "--env",
        "XDG_STATE_HOME=/home/opencode/.local/share/opencode/state",
        "--env",
        "OPENCODE_CONFIG_DIR=/home/opencode/.config/opencode",
        "--env",
        "OPENCODE_DISABLE_CLAUDE_CODE=1",
        "--env",
        "OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX=16384",
        "--env",
        "BENCHME_OPENCODE_WORKSPACE=/workspace",
        "--env",
        "BENCHME_OPENCODE_EVIDENCE=/evidence/guard.jsonl",
        "--env",
        'BENCHME_OPENCODE_WRITE_ALLOWLIST=["src/target.py"]',
    )
    assert argv == expected_prefix + (
        attempt.image,
        "run",
        "--format",
        "json",
        "--model",
        MODEL,
        "--agent",
        "benchme",
        "--title",
        LOGICAL_KEY,
        "--dir",
        "/workspace",
    )
    assert re.fullmatch(r"benchme-opencode-[0-9a-f]{32}", container_name)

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
    assert env["XDG_STATE_HOME"] == "/home/opencode/.local/share/opencode/state"
    assert not any("dst=/home/opencode/.local/state" in item for item in argv)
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
    export_command = 'exec /usr/local/bin/opencode "$1" "$2" > /evidence/session-export.json'
    assert export.argv == expected_prefix + (
        "--entrypoint",
        "/bin/sh",
        attempt.image,
        "-c",
        export_command,
        "sh",
        "export",
        SESSION_ID,
    )
    export_image_index = export.argv.index(attempt.image)
    assert export.argv[export_image_index + 1 : export_image_index + 5] == (
        "-c",
        export_command,
        "sh",
        "export",
    )


def test_docker_builder_rejects_a_prompt_embedded_in_any_model_visible_argument(tmp_path):
    attempt = _attempt(tmp_path)
    with pytest.raises(ValueError, match="prompt|stdin|title|logical"):
        build_docker_invocation(replace(attempt, title=PROMPT.decode("utf-8")))


def test_container_name_is_deterministic_and_changes_with_logical_or_physical_identity(tmp_path):
    first = _attempt(tmp_path)
    logical_variant = replace(first, logical_key=LOGICAL_KEY + ":variant", title=LOGICAL_KEY + ":variant")
    other_parent = tmp_path / "other"
    other_parent.mkdir()
    physical_variant = _attempt(other_parent)

    def name(attempt):
        argv = build_docker_invocation(attempt).argv
        return argv[argv.index("--name") + 1]

    assert name(first) == name(first)
    assert name(first) != name(logical_variant)
    assert name(first) != name(physical_variant)
    assert re.fullmatch(r"benchme-opencode-[0-9a-f]{32}", name(first))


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


@pytest.mark.parametrize("mutation", ["created_directory", "deleted_directory", "kind_change"])
def test_workspace_audit_fails_closed_for_directory_and_kind_changes(tmp_path, mutation):
    before_root = tmp_path / "before"
    after_root = tmp_path / "after"
    for root in (before_root, after_root):
        root.mkdir()
        (root / "target.py").write_text("value = 1\n", encoding="utf-8")
    if mutation == "created_directory":
        (after_root / "empty").mkdir()
    elif mutation == "deleted_directory":
        (before_root / "empty").mkdir()
    else:
        (before_root / "entry").mkdir()
        (after_root / "entry").write_text("not a directory\n", encoding="utf-8")

    with pytest.raises(WorkspaceAuditError, match="created|deleted|kind"):
        audit_workspace_change(snapshot_workspace(before_root), snapshot_workspace(after_root), ("target.py",))


def test_workspace_snapshot_fails_closed_when_walk_reports_an_error(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()

    def failed_walk(*args, **kwargs):
        kwargs["onerror"](PermissionError("synthetic denied directory"))
        return iter(())

    monkeypatch.setattr(opencode_runner.os, "walk", failed_walk)
    with pytest.raises(WorkspaceAuditError, match="walk|denied"):
        snapshot_workspace(root)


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
    clock = iter((10.0, 12.5, 20.0, 20.75))

    def fake_process(argv, **kwargs):
        calls.append((tuple(argv), kwargs))
        assert (attempt.data / "state" / "opencode").is_dir()
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        _write_guard(argv)
        (attempt.workspace / "src" / "target.py").write_text("value = 2\n", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process, monotonic=lambda: next(clock)).run(attempt)
    assert result.record["terminal_status"] == "completed"
    assert result.record["attempt_count"] == 1
    assert result.record["retry_count"] == 0
    assert result.record["internal_retry_count"] == 1
    assert result.record["request_ids"] == []
    assert result.record["request_id_source"] == "not_exposed_by_opencode_1.18.15"
    assert result.record["session_created"] == 1000
    assert result.record["session_updated"] == 1010
    assert result.record["session_latency"] == 10
    assert result.record["assistant_message_times"] == [
        {"message_id": "msg_assistant_001", "created": 1001.0, "completed": 1007.0}
    ]
    assert result.record["controller_run_wall_seconds"] == pytest.approx(2.5)
    assert result.record["controller_export_wall_seconds"] == pytest.approx(0.75)
    assert result.record["run_returncode"] == 0
    assert result.record["export_returncode"] == 0
    assert result.record["container_cleanup_status"] == "not_required"
    assert result.record["container_cleanup_error_type"] is None
    assert result.record["export_transport"] == "captured_stdout"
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
    metadata = json.loads((attempt.case_root / "metadata.json").read_text(encoding="utf-8"))
    for field in (
        "internal_retry_count",
        "request_ids",
        "request_id_source",
        "session_created",
        "session_updated",
        "session_latency",
        "assistant_message_times",
        "controller_run_wall_seconds",
        "controller_export_wall_seconds",
    ):
        assert metadata[field] == result.record[field]
    terminal_bytes = (attempt.case_root / "terminal.json").read_bytes()
    with pytest.raises((FileExistsError, OpenCodeParseError, RuntimeError)):
        OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert (attempt.case_root / "terminal.json").read_bytes() == terminal_bytes
    assert len(calls) == 2


def test_runner_prefers_complete_bind_file_export_over_stdout(tmp_path):
    attempt = _attempt(tmp_path)
    exported = json.dumps(_export_payload()).encode()

    def fake_process(argv, **kwargs):
        if "export" in argv:
            evidence = _mount_source(argv, "/evidence")
            (evidence / "session-export.json").write_bytes(exported)
            return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"")
        _write_guard(argv)
        (attempt.workspace / "src" / "target.py").write_text("value = 2\n", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)

    assert result.record["terminal_status"] == "completed"
    assert result.record["export_transport"] == "bind_file"
    assert (attempt.case_root / "raw" / "export.json").read_bytes() == exported


def test_runner_exports_and_persists_a_guard_denied_outside_read(tmp_path):
    attempt = replace(_attempt(tmp_path), write_allowlist=())
    events = copy.deepcopy(_run_events())
    exported = copy.deepcopy(_export_payload())
    for tool in (events[2]["part"], exported["messages"][1]["parts"][2]):
        tool["state"] = {
            "status": "error",
            "input": {"filePath": "/plugin/benchme-guard.js"},
            "error": "BenchMe guard denied tool execution: path is outside workspace",
            "time": {"start": 1003, "end": 1004},
        }
    calls = []

    def fake_process(argv, **kwargs):
        calls.append(tuple(argv))
        if "export" in argv:
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps(exported).encode(), stderr=b""
            )
        _write_guard(argv, [_guard_event(decision="deny", tool="read")])
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(events), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)

    assert result.record["terminal_status"] == "completed"
    assert result.record["structural_status"] == "no_change"
    assert result.parsed is not None
    assert result.parsed.tools[0].state == "error"
    assert result.parsed.tools[0].path == "/plugin/benchme-guard.js"
    assert result.parsed.tools[0].relative_path is None
    assert len(calls) == 2
    assert "run" in calls[0] and "export" in calls[1]
    assert (attempt.case_root / "raw" / "export.json").is_file()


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


def test_run_timeout_force_removes_the_exact_container_before_snapshot_or_terminalization(tmp_path):
    attempt = _attempt(tmp_path)
    calls = []
    guard_root = None
    container_name = None

    def timed_out_process(argv, **kwargs):
        nonlocal guard_root, container_name
        calls.append(tuple(argv))
        if argv[1:3] == ["rm", "-f"]:
            assert tuple(argv) == ("docker", "rm", "-f", container_name)
            assert guard_root is not None and guard_root.exists()
            assert not (attempt.case_root / "terminal.json").exists()
            (attempt.workspace / "src" / "target.py").write_bytes(b"cleanup happened first\n")
            return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"")
        container_name = argv[argv.index("--name") + 1]
        guard_root = _mount_source(argv, "/evidence")
        guard_root.mkdir(parents=True, exist_ok=True)
        (guard_root / "guard.jsonl").write_bytes(b"")
        raise subprocess.TimeoutExpired(argv, 1800, output=b'partial run output\n', stderr=b'run timeout\n')

    result = OpenCodeRunner(process_runner=timed_out_process).run(attempt)

    assert result.record["terminal_status"] == "apparatus"
    assert result.record["reason"] == "timeout"
    assert calls[1] == ("docker", "rm", "-f", container_name)
    after = json.loads((attempt.case_root / "audit" / "after-manifest.json").read_text(encoding="utf-8"))
    target = next(row for row in after["manifest"] if row["path"] == "src/target.py")
    assert target["sha256"] == hashlib.sha256(b"cleanup happened first\n").hexdigest()
    assert (attempt.case_root / "raw" / "stdout.jsonl").read_bytes() == b"partial run output\n"
    assert (attempt.case_root / "raw" / "stderr.txt").read_bytes() == b"run timeout\n"


def test_unresolved_container_cleanup_aborts_without_snapshot_terminal_or_evidence_removal(tmp_path):
    attempt = _attempt(tmp_path)
    calls = []
    guard_root = None
    container_name = None

    def unresolved_cleanup(argv, **kwargs):
        nonlocal guard_root, container_name
        calls.append(tuple(argv))
        if argv[1:3] == ["rm", "-f"]:
            return subprocess.CompletedProcess(argv, 1, stdout=b"", stderr=b"permission denied\n")
        if argv[1:3] == ["container", "inspect"]:
            assert argv[-1] == container_name
            return subprocess.CompletedProcess(argv, 0, stdout=b"still-running\n", stderr=b"")
        container_name = argv[argv.index("--name") + 1]
        guard_root = _mount_source(argv, "/evidence")
        guard_root.mkdir(parents=True, exist_ok=True)
        (guard_root / "guard.jsonl").write_text("partial\n", encoding="utf-8")
        raise subprocess.TimeoutExpired(argv, 1800, output=b"partial\n", stderr=b"timeout\n")

    with pytest.raises(EvidenceError, match="container.*absence|cleanup"):
        OpenCodeRunner(process_runner=unresolved_cleanup).run(attempt)

    assert len(calls) == 3
    assert not (attempt.case_root / "terminal.json").exists()
    assert not (attempt.case_root / "audit").exists()
    assert guard_root is not None and guard_root.exists()


def test_subprocess_exception_also_force_removes_the_exact_container(tmp_path):
    attempt = _attempt(tmp_path)
    calls = []
    container_name = None

    def failed_process(argv, **kwargs):
        nonlocal container_name
        calls.append(tuple(argv))
        if argv[1:3] == ["rm", "-f"]:
            assert tuple(argv) == ("docker", "rm", "-f", container_name)
            return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"")
        container_name = argv[argv.index("--name") + 1]
        raise OSError("synthetic process launch failure")

    result = OpenCodeRunner(process_runner=failed_process).run(attempt)
    assert result.record["terminal_status"] == "apparatus"
    assert result.record["reason"] == "process_exception"
    assert len(calls) == 2
    assert calls[1] == ("docker", "rm", "-f", container_name)


def test_export_timeout_retains_partial_output_and_force_removes_the_named_container(tmp_path):
    attempt = _attempt(tmp_path)
    calls = []
    container_name = None

    def export_timeout(argv, **kwargs):
        nonlocal container_name
        calls.append(tuple(argv))
        if argv[1:3] == ["rm", "-f"]:
            assert tuple(argv) == ("docker", "rm", "-f", container_name)
            assert not (attempt.case_root / "terminal.json").exists()
            return subprocess.CompletedProcess(argv, 0, stdout=b"removed\n", stderr=b"")
        if "export" in argv:
            assert argv[argv.index("--name") + 1] == container_name
            raise subprocess.TimeoutExpired(argv, 1800, output=b'{"partial":true', stderr=b'export timeout\n')
        container_name = argv[argv.index("--name") + 1]
        _write_guard(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"run stderr\n")

    result = OpenCodeRunner(process_runner=export_timeout).run(attempt)

    assert result.record["terminal_status"] == "apparatus"
    assert result.record["reason"] == "export_timeout"
    assert calls[2] == ("docker", "rm", "-f", container_name)
    assert (attempt.case_root / "raw" / "export.json").read_bytes() == b'{"partial":true'
    assert (attempt.case_root / "raw" / "stderr.txt").read_bytes() == b"run stderr\nexport timeout\n"


@pytest.mark.parametrize(
    "field,value",
    [
        ("providerID", "wrong-provider"),
        ("modelID", "wrong-model"),
        ("mode", "build"),
        ("title", "wrong-title"),
        ("version", "1.18.14"),
        ("directory", "/other"),
    ],
)
def test_runner_binds_exported_evidence_to_the_requested_identity(tmp_path, field, value):
    attempt = _attempt(tmp_path)
    exported = _export_payload()
    if field in {"providerID", "modelID", "mode"}:
        exported["messages"][1]["info"][field] = value
    else:
        exported["info"][field] = value

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(exported).encode(), stderr=b"")
        _write_guard(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert result.record["terminal_status"] == "apparatus"
    assert result.record["reason"] == "parse_failure"


def _guard_payload(case):
    allowed = _guard_event()
    if case == "malformed_json":
        return b'{"not-json"\n'
    if case == "missing_field":
        allowed.pop("call_id")
        return _jsonl([allowed])
    if case == "duplicate":
        return _jsonl([allowed, allowed])
    if case == "wrong_session":
        allowed["session_id"] = "ses_wrong"
    elif case == "wrong_call":
        allowed["call_id"] = "call_wrong"
    elif case == "wrong_tool":
        allowed["tool"] = "edit"
    elif case == "wrong_path":
        allowed["path"] = "src/other.py"
    elif case == "missing_allow":
        return _jsonl([_guard_event(decision="deny", tool="<unknown>", call_id="call_denied_001")])
    elif case == "extra_allow":
        return _jsonl([allowed, _guard_event(call_id="call_extra_001")])
    return _jsonl([allowed])


@pytest.mark.parametrize(
    "case",
    [
        "malformed_json",
        "missing_field",
        "duplicate",
        "wrong_session",
        "wrong_call",
        "wrong_tool",
        "wrong_path",
        "missing_allow",
        "extra_allow",
    ],
)
def test_runner_rejects_malformed_missing_duplicate_or_mismatched_guard_evidence(tmp_path, case):
    attempt = _attempt(tmp_path)

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        evidence_source = _mount_source(argv, "/evidence")
        evidence_source.mkdir(parents=True, exist_ok=True)
        (evidence_source / "guard.jsonl").write_bytes(_guard_payload(case))
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert result.record["terminal_status"] == "apparatus"
    assert result.record["reason"] == "guard_evidence_failure"


def test_runner_accepts_well_formed_extra_guard_denials(tmp_path):
    attempt = _attempt(tmp_path)
    rows = [
        _guard_event(decision="deny", tool="<unknown>", call_id="call_denied_001"),
        _guard_event(),
    ]

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        _write_guard(argv, rows)
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert result.record["terminal_status"] == "completed"


@pytest.mark.parametrize("decision", ["allow", "deny"])
def test_terminal_tool_errors_correlate_with_their_allow_or_deny_guard_decision(tmp_path, decision):
    attempt = _attempt(tmp_path)
    events = copy.deepcopy(_run_events())
    exported = copy.deepcopy(_export_payload())
    for tool in (events[2]["part"], exported["messages"][1]["parts"][2]):
        tool["state"]["status"] = "error"
        tool["state"]["error"] = "synthetic read failure"

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(exported).encode(), stderr=b"")
        _write_guard(argv, [_guard_event(decision=decision)])
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(events), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert result.record["terminal_status"] == "completed"
    assert result.parsed is not None and result.parsed.tools[0].state == "error"


def test_guard_unknown_identity_correlates_with_a_denied_noncontract_tool(tmp_path):
    attempt = _attempt(tmp_path)
    events = copy.deepcopy(_run_events())
    exported = copy.deepcopy(_export_payload())
    for tool in (events[2]["part"], exported["messages"][1]["parts"][2]):
        tool["tool"] = "write"
        tool["state"]["status"] = "error"
        tool["state"]["error"] = "BenchMe guard denied tool execution: unknown tool"

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(exported).encode(), stderr=b"")
        _write_guard(argv, [_guard_event(decision="deny", tool="<unknown>")])
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(events), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)

    assert result.record["terminal_status"] == "completed"
    assert result.parsed is not None and result.parsed.tools[0].tool == "write"
    assert result.parsed.tools[0].state == "error"


def test_runner_accepts_noncontract_tool_rejected_before_guard_hook(tmp_path):
    attempt = _attempt(tmp_path)
    events = copy.deepcopy(_run_events())
    exported = copy.deepcopy(_export_payload())
    for tool in (events[2]["part"], exported["messages"][1]["parts"][2]):
        tool["tool"] = "finish_edit"
        tool["state"]["status"] = "error"
        tool["state"]["error"] = 'Tool "finish_edit" not found'
        tool["state"]["input"] = {"status": "completed"}

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(exported).encode(), stderr=b"")
        _write_guard(argv, [])
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(events), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)

    assert result.record["terminal_status"] == "completed"
    assert result.parsed is not None and result.parsed.tools[0].tool == "finish_edit"
    assert result.parsed.tools[0].state == "error"


def test_runner_correlates_omitted_search_path_with_workspace_root(tmp_path):
    attempt = _attempt(tmp_path)
    events = copy.deepcopy(_run_events())
    exported = copy.deepcopy(_export_payload())
    for tool in (events[2]["part"], exported["messages"][1]["parts"][2]):
        tool["tool"] = "glob"
        tool["state"]["input"] = {"pattern": "**/*.py"}

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(exported).encode(), stderr=b"")
        _write_guard(argv, [_guard_event(tool="glob", path=".")])
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(events), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)

    assert result.record["terminal_status"] == "completed"
    assert result.parsed is not None and result.parsed.tools[0].path is None
    assert result.parsed.tools[0].relative_path == "."


def test_runner_correlates_the_approved_plugins_empty_root_path_with_workspace_root(tmp_path):
    attempt = _attempt(tmp_path)
    events = copy.deepcopy(_run_events())
    exported = copy.deepcopy(_export_payload())
    events[2]["part"]["state"]["input"]["filePath"] = "/workspace"
    exported["messages"][1]["parts"][2]["state"]["input"]["filePath"] = "/workspace"

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(exported).encode(), stderr=b"")
        _write_guard(argv, [_guard_event(path="")])
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(events), stderr=b"")

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)
    assert result.record["terminal_status"] == "completed"
    assert result.parsed is not None and result.parsed.tools[0].relative_path == "."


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


@pytest.mark.parametrize("artifact", ["prompt", "plugin", "workspace"])
def test_runner_scans_model_inputs_for_credentials_before_docker_and_leaves_no_secret_in_case_root(tmp_path, artifact):
    secret = "credential-value-before-docker-001"
    attempt = _attempt(tmp_path)
    if artifact == "prompt":
        attempt = replace(attempt, prompt=secret.encode("utf-8"))
    elif artifact == "plugin":
        attempt.plugin_file.write_text(f"// {secret}\n", encoding="utf-8")
    else:
        (attempt.workspace / "src" / "target.py").write_text(f"value = '{secret}'\n", encoding="utf-8")
    calls = []

    def should_not_start(argv, **kwargs):
        calls.append(argv)
        raise AssertionError("contaminated model input must stop before Docker")

    result = OpenCodeRunner(
        process_runner=should_not_start,
        secret_scanner=ExactValueScanner((secret,)),
    ).run(attempt)

    assert calls == []
    assert result.record["terminal_status"] == "secret_contamination"
    expected_artifact = "workspace_file" if artifact == "workspace" else artifact
    assert result.record["artifact"] == expected_artifact
    if artifact in {"plugin", "workspace"}:
        assert "path_sha256" in result.record
    for path in attempt.case_root.rglob("*"):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()


def test_post_run_workspace_contamination_restores_the_exact_before_tree(tmp_path):
    secret = "credential-value-workspace-after-001"
    attempt = _attempt(tmp_path)
    before = snapshot_workspace(attempt.workspace)

    def contaminated_workspace(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        _write_guard(argv)
        (attempt.workspace / "src" / "target.py").write_text(f"value = '{secret}'\n", encoding="utf-8")
        (attempt.workspace / "created-empty").mkdir()
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(
        process_runner=contaminated_workspace,
        secret_scanner=ExactValueScanner((secret,)),
    ).run(attempt)

    assert result.record["terminal_status"] == "secret_contamination"
    assert result.record["artifact"] == "workspace_file"
    assert result.record["path_sha256"] == hashlib.sha256(b"src/target.py").hexdigest()
    assert snapshot_workspace(attempt.workspace).tree_sha256 == before.tree_sha256
    assert not (attempt.workspace / "created-empty").exists()
    assert not (attempt.case_root / "raw").exists()
    for path in attempt.case_root.rglob("*"):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()


def test_post_run_runtime_contamination_is_scanned_and_ephemeral_bytes_are_removed(tmp_path):
    secret = "credential-value-runtime-after-001"
    attempt = _attempt(tmp_path)

    def contaminated_runtime(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        _write_guard(argv)
        (attempt.data / "session.db").write_text(secret, encoding="utf-8")
        (attempt.data / "state").mkdir(exist_ok=True)
        (attempt.data / "state" / "state.json").write_text(secret, encoding="utf-8")
        (attempt.cache / "provider.cache").write_text(secret, encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    result = OpenCodeRunner(
        process_runner=contaminated_runtime,
        secret_scanner=ExactValueScanner((secret,)),
    ).run(attempt)

    assert result.record["terminal_status"] == "secret_contamination"
    assert result.record["artifact"] in {"data_file", "state_file", "cache_file"}
    assert not any(path.is_file() for path in attempt.data.rglob("*"))
    assert not any(path.is_file() for path in attempt.cache.rglob("*"))
    for path in attempt.case_root.rglob("*"):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()


def test_preexisting_runtime_credentials_are_sanitized_before_docker(tmp_path):
    secret = "credential-value-runtime-before-001"
    attempt = _attempt(tmp_path)
    (attempt.data / "preexisting.db").write_text(secret, encoding="utf-8")
    calls = []

    result = OpenCodeRunner(
        process_runner=lambda argv, **kwargs: calls.append(argv),
        secret_scanner=ExactValueScanner((secret,)),
    ).run(attempt)

    assert calls == []
    assert result.record["terminal_status"] == "secret_contamination"
    for path in attempt.case_root.rglob("*"):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()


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
            "agent": {
                "benchme": {
                    "mode": "primary",
                    "model": MODEL,
                    "steps": 32,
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
        config["agent"]["benchme"]["permission"]["bash"] = "allow"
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


@pytest.mark.parametrize("mutation", ["extra_file", "nested_directory", "wrong_gitignore", "extra_config_key"])
def test_runner_requires_the_exact_static_two_file_config_directory_before_docker(tmp_path, mutation):
    attempt = _attempt(tmp_path)
    if mutation == "extra_file":
        (attempt.config / "extra.json").write_text("{}\n", encoding="utf-8")
    elif mutation == "nested_directory":
        (attempt.config / "agents").mkdir()
    elif mutation == "wrong_gitignore":
        (attempt.config / ".gitignore").write_text("node_modules\nextra\n", encoding="utf-8")
    else:
        path = attempt.config / "opencode.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["unknown_runtime_source"] = True
        path.write_text(json.dumps(config), encoding="utf-8")
    calls = []

    def should_not_start(argv, **kwargs):
        calls.append(argv)
        raise AssertionError("non-exact config must stop before Docker")

    result = OpenCodeRunner(process_runner=should_not_start).run(attempt)
    assert result.record["terminal_status"] == "apparatus"
    assert calls == []


@pytest.mark.parametrize(
    "relative_path",
    [
        "opencode.json",
        "opencode.jsonc",
        "AGENTS.md",
        "CLAUDE.md",
        ".opencode/agents/reviewer.md",
        ".claude/skills/reviewer/SKILL.md",
        ".agents/skills/reviewer/SKILL.md",
        "src/nested/AGENTS.md",
    ],
)
def test_runner_rejects_workspace_instruction_and_config_discovery_paths_before_docker(tmp_path, relative_path):
    attempt = _attempt(tmp_path)
    target = attempt.workspace / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("untrusted project context\n", encoding="utf-8")
    calls = []

    def should_not_start(argv, **kwargs):
        calls.append(argv)
        raise AssertionError("workspace-discovered context must stop before Docker")

    result = OpenCodeRunner(process_runner=should_not_start).run(attempt)
    assert result.record["terminal_status"] == "apparatus"
    assert calls == []


def test_runner_rejects_a_nonempty_prior_physical_output_root_without_overwrite(tmp_path):
    attempt = _attempt(tmp_path)
    (attempt.case_root / "raw").mkdir()
    (attempt.case_root / "raw" / "stale.txt").write_text("stale\n", encoding="utf-8")
    with pytest.raises(EvidenceError, match="fresh|already|output"):
        OpenCodeRunner(process_runner=lambda *args, **kwargs: pytest.fail("must not start")).run(attempt)


def test_attempt_requires_frozen_agent_external_auth_and_exact_case_layout(tmp_path):
    attempt = _attempt(tmp_path)
    with pytest.raises(ValueError, match="agent|benchme"):
        replace(attempt, agent="build")

    copied_auth = attempt.case_root / "auth.json"
    copied_auth.write_text("copied credential\n", encoding="utf-8")
    with pytest.raises(EvidenceError, match="auth.*outside|case root"):
        OpenCodeRunner(process_runner=lambda *args, **kwargs: pytest.fail("must not start")).run(
            replace(attempt, auth_file=copied_auth)
        )

    copied_auth.unlink()
    unexpected = attempt.case_root / "unexpected.txt"
    unexpected.write_text("unexpected\n", encoding="utf-8")
    with pytest.raises(EvidenceError, match="case root|unexpected|layout"):
        OpenCodeRunner(process_runner=lambda *args, **kwargs: pytest.fail("must not start")).run(attempt)


def test_persistence_failure_propagates_without_retry_overwrite_or_false_terminal(tmp_path, monkeypatch):
    attempt = _attempt(tmp_path)

    def fake_process(argv, **kwargs):
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        _write_guard(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=_jsonl(_run_events()), stderr=b"")

    writes = []
    real_write = opencode_runner._write_exclusive

    def fail_metadata_once(path, content):
        writes.append(Path(path))
        if Path(path).name == "metadata.json":
            raise FileExistsError("synthetic immutable persistence collision")
        real_write(path, content)

    monkeypatch.setattr(opencode_runner, "_write_exclusive", fail_metadata_once)
    with pytest.raises(FileExistsError, match="persistence collision"):
        OpenCodeRunner(process_runner=fake_process).run(attempt)

    assert writes.count(attempt.case_root / "raw" / "stdout.jsonl") == 1
    assert writes.count(attempt.case_root / "metadata.json") == 1
    assert attempt.case_root / "terminal.json" not in writes
    assert not (attempt.case_root / "terminal.json").exists()


@pytest.mark.parametrize(
    ("fixture", "signal_id"),
    (
        (b"provider response: HTTP 429 Too Many Requests", "http_429"),
        (b"weekly usage quota exceeded", "weekly_quota"),
        (b"monthly usage limit reached", "monthly_quota"),
        (b"usage limit reached for this account", "usage_limit"),
    ),
)
def test_quota_fixtures_produce_strict_redacted_evidence(fixture, signal_id):
    evidence = opencode_runner.classify_quota_evidence(returncode=1, stderr=fixture)

    assert isinstance(evidence, opencode_runner.QuotaPauseEvidence)
    assert evidence.signal_id == signal_id
    assert evidence.returncode == 1
    assert evidence.stderr_length == len(fixture)
    assert evidence.stderr_sha256 == hashlib.sha256(fixture).hexdigest()
    assert fixture.decode() not in json.dumps(evidence.as_mapping(), sort_keys=True)


def test_ordinary_transport_and_valid_outcomes_do_not_classify_as_quota_pause():
    assert opencode_runner.classify_quota_evidence(returncode=1, stderr=b"connection reset by peer") is None
    assert opencode_runner.classify_quota_evidence(
        returncode=1,
        stderr=b"HTTP 429 but a valid assistant result was exported",
        assistant_valid=True,
    ) is None
    assert opencode_runner.classify_quota_evidence(
        returncode=1,
        stderr=b"monthly quota reached after session patch",
        session_patch_valid=True,
    ) is None


@pytest.mark.parametrize(
    "fixture",
    (
        b"processed 429 records successfully",
        b"model context limit reached",
        b"context window usage limit reached",
        b"local rate limiter cache initialized",
    ),
)
def test_quota_classifier_requires_nonzero_exit_and_frozen_provider_signatures(fixture):
    assert opencode_runner.classify_quota_evidence(returncode=1, stderr=fixture) is None
    assert opencode_runner.classify_quota_evidence(
        returncode=0,
        stderr=b"provider response: HTTP 429 Too Many Requests",
    ) is None


@pytest.mark.parametrize("field", ("stdout", "exported"))
def test_quota_classifier_never_scans_assistant_or_session_text_channels(field):
    model_text = b"The answer discusses HTTP 429 Too Many Requests and weekly usage quota exceeded."

    assert opencode_runner.classify_quota_evidence(
        returncode=1,
        stderr=b"connection reset by peer",
        **{field: model_text},
    ) is None


def test_quota_evidence_signal_id_is_allowlisted():
    empty = hashlib.sha256(b"").hexdigest()
    with pytest.raises(ValueError, match="signal"):
        opencode_runner.QuotaPauseEvidence(
            signal_id="credential_dump",
            returncode=1,
            stdout_length=0,
            stdout_sha256=empty,
            stderr_length=0,
            stderr_sha256=empty,
            export_length=0,
            export_sha256=empty,
            patch_length=0,
            patch_sha256=empty,
            assistant_valid=False,
            session_patch_valid=False,
        )


def test_launch_evidence_accepts_only_frozen_internal_signals():
    evidence = opencode_runner.LaunchEvidence.from_outputs(
        signal_id="runner_exception",
        returncode=None,
        stdout=b"",
        stderr=b"",
        exported=b"",
        patch=b"",
        assistant_valid=False,
        session_patch_valid=False,
        logical_id="opencode-go:spec:synthetic:1",
        plan_sha256="0" * 64,
        stage="spec",
        physical_identity="physical-1",
    )
    assert evidence.signal_id == "runner_exception"

    with pytest.raises(ValueError, match="signal"):
        opencode_runner.LaunchEvidence.from_outputs(
            signal_id="credential_dump",
            returncode=None,
            stdout=b"",
            stderr=b"",
            exported=b"",
            patch=b"",
            assistant_valid=False,
            session_patch_valid=False,
            logical_id="opencode-go:spec:synthetic:1",
            plan_sha256="0" * 64,
            stage="spec",
            physical_identity="physical-1",
        )


def test_quota_pause_is_an_evidence_error_with_immutable_redacted_payload():
    evidence = opencode_runner.classify_quota_evidence(returncode=1, stderr=b"HTTP 429")
    assert evidence is not None

    pause = opencode_runner.QuotaPause(evidence)

    assert isinstance(pause, EvidenceError)
    assert pause.evidence == evidence
    with pytest.raises(FrozenInstanceError):
        evidence.signal_id = "changed"


def test_nonzero_quota_exit_does_best_effort_parse_before_classifying(tmp_path):
    attempt = _attempt(tmp_path)
    calls = []

    def fake_process(argv, **kwargs):
        calls.append(tuple(argv))
        if "export" in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(_export_payload()).encode(), stderr=b"")
        _write_guard(argv)
        (attempt.workspace / "src" / "target.py").write_text("value = 2\n", encoding="utf-8")
        return subprocess.CompletedProcess(
            argv,
            1,
            stdout=_jsonl(_run_events()),
                    stderr=b"HTTP 429 after a complete assistant response",
        )

    result = OpenCodeRunner(process_runner=fake_process).run(attempt)

    assert result.record["terminal_status"] == "completed"
    assert result.parsed is not None
    assert calls and "export" in calls[-1]


def test_workspace_audit_failure_suppresses_quota_and_persists_safety_terminal(tmp_path):
    attempt = _attempt(tmp_path)

    def unsafe_quota_exit(argv, **kwargs):
        (attempt.workspace / "outside-allowlist.py").write_text("unsafe = True\n", encoding="utf-8")
        return subprocess.CompletedProcess(
            argv,
            1,
            stdout=b"provider denied before a valid session\n",
            stderr=b"provider response: HTTP 429 Too Many Requests",
        )

    result = OpenCodeRunner(process_runner=unsafe_quota_exit).run(attempt)

    assert result.record["terminal_status"] == "apparatus"
    assert result.record["apparatus_status"] == "apparatus"
    assert result.record["reason"] == "workspace_audit_failure"
    assert result.launch_evidence is not None
    assert result.launch_evidence.signal_id == "apparatus"
    assert json.loads((attempt.case_root / "terminal.json").read_text(encoding="utf-8")) == result.record


def test_invalid_guard_path_suppresses_quota_and_persists_guard_safety_terminal(tmp_path):
    attempt = _attempt(tmp_path)

    def invalid_guard_quota_exit(argv, **kwargs):
        evidence_source = _mount_source(argv, "/evidence")
        evidence_source.mkdir(parents=True, exist_ok=True)
        (evidence_source / "guard.jsonl").mkdir()
        return subprocess.CompletedProcess(
            argv,
            1,
            stdout=b'{"malformed-session"\n',
            stderr=b"provider response: HTTP 429 Too Many Requests",
        )

    result = OpenCodeRunner(process_runner=invalid_guard_quota_exit).run(attempt)

    assert result.record["terminal_status"] == "apparatus"
    assert result.record["apparatus_status"] == "apparatus"
    assert result.record["reason"] == "guard_evidence_failure"
    assert result.launch_evidence is not None
    assert result.launch_evidence.signal_id == "apparatus"
    assert json.loads((attempt.case_root / "terminal.json").read_text(encoding="utf-8")) == result.record
