"""Guarded OpenCode transport, trace parsing, and immutable attempt evidence."""

from __future__ import annotations

import difflib
import hashlib
import json
import math
import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping, Sequence

from .opencode_guard import canonical_relative_path


OPEN_CODE_BASE_IMAGE = (
    "ghcr.io/anomalyco/opencode@sha256:"
    "2f2e2256fd67fe73c62c60a5a0fd0784836df08373d57e08ab3d62c8a9a47190"
)
OPEN_CODE_VERSION = "1.18.15"
OPEN_CODE_PROVIDER = "opencode-go"
OPEN_CODE_MODEL = "deepseek-v4-flash"
OPEN_CODE_FULL_MODEL = f"{OPEN_CODE_PROVIDER}/{OPEN_CODE_MODEL}"
OPEN_CODE_TIMEOUT_SECONDS = 1800
OPEN_CODE_OUTPUT_TOKEN_CAP = 16384
OPEN_CODE_USER = "opencode"
OPEN_CODE_NATIVE_TOOLS = frozenset({"read", "glob", "grep", "edit"})
_IMAGE_DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}\Z")
_EVENT_TYPES = {
    "step_start": "step-start",
    "step_finish": "step-finish",
    "reasoning": "reasoning",
    "text": "text",
    "tool_use": "tool",
}
_EXPORT_PART_TYPES = frozenset(
    {
        "step-start",
        "reasoning",
        "tool",
        "text",
        "step-finish",
        "retry",
        "snapshot",
        "patch",
        "agent",
        "compaction",
        "subtask",
    }
)


class OpenCodeParseError(ValueError):
    """Raised when OpenCode evidence is malformed, incomplete, or inconsistent."""


class WorkspaceAuditError(ValueError):
    """Raised when the final workspace cannot be treated as an exact patch."""


class EvidenceError(RuntimeError):
    """Raised when immutable physical evidence cannot be safely created."""


@dataclass(frozen=True, slots=True)
class OpenCodeIdentity:
    session_id: str
    provider_id: str
    model_id: str
    title: str | None = None
    version: str | None = None
    project_id: str | None = None
    directory: str | None = None


@dataclass(frozen=True, slots=True)
class OpenCodeTokens:
    input: int
    output: int
    reasoning: int
    cache_read: int
    cache_write: int

    def as_mapping(self) -> dict[str, Any]:
        return {
            "input": self.input,
            "output": self.output,
            "reasoning": self.reasoning,
            "cache": {"read": self.cache_read, "write": self.cache_write},
        }


@dataclass(frozen=True, slots=True)
class OpenCodeStep:
    start_part_id: str
    finish_part_id: str
    message_id: str
    finish_reason: str
    tokens: OpenCodeTokens
    cost: float


@dataclass(frozen=True, slots=True)
class OpenCodeToolCall:
    tool: str
    call_id: str
    state: str
    path: str | None
    relative_path: str | None
    part_id: str
    message_id: str


@dataclass(frozen=True, slots=True)
class OpenCodeInternalEvent:
    kind: str
    message: str
    attempt: int | None = None


@dataclass(frozen=True, slots=True)
class OpenCodeResult:
    session_id: str
    title: str
    version: str
    project_id: str
    directory: str
    provider_id: str
    model_id: str
    steps: tuple[OpenCodeStep, ...]
    tools: tuple[OpenCodeToolCall, ...]
    final_text: str
    reasoning_text: str
    finish_reasons: tuple[str, ...]
    tokens: OpenCodeTokens
    cost: float
    internal_events: tuple[OpenCodeInternalEvent, ...]
    event_count: int


@dataclass(frozen=True, slots=True)
class _RunTrace:
    session_id: str
    steps: tuple[OpenCodeStep, ...]
    tools: tuple[OpenCodeToolCall, ...]
    text: str
    reasoning: str
    finish_reasons: tuple[str, ...]
    internal_events: tuple[OpenCodeInternalEvent, ...]
    event_count: int


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise OpenCodeParseError(f"{field} must be a non-empty string")
    return value


def _optional_text(value: Any, field: str) -> str | None:
    if value is None:
        return None
    return _text(value, field)


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise OpenCodeParseError(f"{field} must be finite numeric")
    return float(value)


def _count(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise OpenCodeParseError(f"{field} must be a non-negative integer")
    return value


def _tokens(value: Any, field: str) -> OpenCodeTokens:
    if not isinstance(value, Mapping):
        raise OpenCodeParseError(f"{field} must be an object")
    cache = value.get("cache")
    if not isinstance(cache, Mapping):
        raise OpenCodeParseError(f"{field}.cache must be an object")
    return OpenCodeTokens(
        input=_count(value.get("input"), f"{field}.input"),
        output=_count(value.get("output"), f"{field}.output"),
        reasoning=_count(value.get("reasoning"), f"{field}.reasoning"),
        cache_read=_count(cache.get("read"), f"{field}.cache.read"),
        cache_write=_count(cache.get("write"), f"{field}.cache.write"),
    )


def _add_tokens(left: OpenCodeTokens, right: OpenCodeTokens) -> OpenCodeTokens:
    return OpenCodeTokens(
        left.input + right.input,
        left.output + right.output,
        left.reasoning + right.reasoning,
        left.cache_read + right.cache_read,
        left.cache_write + right.cache_write,
    )


def _same_tokens(left: OpenCodeTokens, right: OpenCodeTokens) -> bool:
    return left == right


def _as_jsonl_bytes(value: bytes | str, field: str) -> str:
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise OpenCodeParseError(f"{field} is not UTF-8") from exc
    if not isinstance(value, str):
        raise OpenCodeParseError(f"{field} must be UTF-8 bytes or text")
    return value


def _parse_tool_part(part: Mapping[str, Any], *, field: str) -> OpenCodeToolCall:
    part_id = _text(part.get("id"), f"{field}.id")
    message_id = _text(part.get("messageID"), f"{field}.messageID")
    tool = _text(part.get("tool"), f"{field}.tool")
    if tool not in OPEN_CODE_NATIVE_TOOLS:
        raise OpenCodeParseError(f"{field}.tool is not an allowed native tool")
    call_id = _text(part.get("callID"), f"{field}.callID")
    state = part.get("state")
    if not isinstance(state, Mapping):
        raise OpenCodeParseError(f"{field}.state must be an object")
    state_name = _text(state.get("status"), f"{field}.state.status")
    if state_name not in {"pending", "running", "completed", "error"}:
        raise OpenCodeParseError(f"{field}.state.status is unknown")
    tool_input = state.get("input")
    if not isinstance(tool_input, Mapping):
        raise OpenCodeParseError(f"{field}.state.input must be an object")
    if state_name == "pending":
        _text(state.get("raw"), f"{field}.state.raw")
    if state_name == "completed":
        _text(state.get("output"), f"{field}.state.output")
    if state_name == "error":
        _text(state.get("error"), f"{field}.state.error")

    raw_path = tool_input.get("filePath")
    if raw_path is None:
        raw_path = tool_input.get("path")
    path = None if raw_path is None else _text(raw_path, f"{field}.state.input.path")
    relative_path = None
    if path is not None:
        try:
            if path.startswith("/workspace"):
                relative_path = canonical_relative_path(path, root="/workspace")
            elif path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", path):
                raise ValueError("outside workspace")
            else:
                relative_path = canonical_relative_path(path)
        except ValueError as exc:
            raise OpenCodeParseError(f"{field}.state.input.path is outside workspace") from exc
    return OpenCodeToolCall(tool, call_id, state_name, path, relative_path, part_id, message_id)


def _parse_step_finish(part: Mapping[str, Any], *, field: str) -> tuple[str, str, str, OpenCodeTokens, float]:
    return (
        _text(part.get("id"), f"{field}.id"),
        _text(part.get("messageID"), f"{field}.messageID"),
        _text(part.get("reason"), f"{field}.reason"),
        _tokens(part.get("tokens"), f"{field}.tokens"),
        _number(part.get("cost"), f"{field}.cost"),
    )


def _event_error_message(value: Any, field: str) -> str:
    if not isinstance(value, Mapping):
        raise OpenCodeParseError(f"{field} must be an object")
    name = _text(value.get("name"), f"{field}.name")
    data = value.get("data")
    if isinstance(data, Mapping) and isinstance(data.get("message"), str):
        return f"{name}: {data['message']}"
    return name


def _parse_run_events(value: bytes | str) -> _RunTrace:
    text = _as_jsonl_bytes(value, "run events")
    events: list[Mapping[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (TypeError, json.JSONDecodeError) as exc:
            raise OpenCodeParseError(f"malformed run event JSON at line {line_number}") from exc
        if not isinstance(event, Mapping):
            raise OpenCodeParseError(f"run event at line {line_number} is not an object")
        events.append(event)
    if not events:
        raise OpenCodeParseError("run event stream is incomplete")

    session_id: str | None = None
    pending_start: tuple[str, str] | None = None
    steps: list[OpenCodeStep] = []
    tools: list[OpenCodeToolCall] = []
    text_parts: list[str] = []
    reasoning_parts: list[str] = []
    finish_reasons: list[str] = []
    internal: list[OpenCodeInternalEvent] = []

    for index, event in enumerate(events, 1):
        event_type = event.get("type")
        event_session = _text(event.get("sessionID"), f"run event {index}.sessionID")
        if session_id is None:
            session_id = event_session
        elif event_session != session_id:
            raise OpenCodeParseError("run event session identity mismatch")
        if event_type == "error":
            internal.append(OpenCodeInternalEvent("error", _event_error_message(event.get("error"), f"run event {index}.error")))
            continue
        if event_type not in _EVENT_TYPES:
            raise OpenCodeParseError(f"unknown run event type: {event_type!r}")
        part = event.get("part")
        if not isinstance(part, Mapping):
            raise OpenCodeParseError(f"run event {index}.part must be an object")
        expected_part_type = _EVENT_TYPES[event_type]
        if part.get("type") != expected_part_type:
            raise OpenCodeParseError(f"run event {index} part type mismatch")
        if _text(part.get("sessionID"), f"run event {index}.part.sessionID") != session_id:
            raise OpenCodeParseError("run part session identity mismatch")
        if event_type == "step_start":
            if pending_start is not None:
                raise OpenCodeParseError("run event stream has an unfinished step")
            pending_start = (_text(part.get("id"), f"run event {index}.part.id"), _text(part.get("messageID"), f"run event {index}.part.messageID"))
        elif event_type == "step_finish":
            if pending_start is None:
                raise OpenCodeParseError("run step-finish has no step-start")
            part_id, message_id, reason, tokens, cost = _parse_step_finish(part, field=f"run event {index}.part")
            if message_id != pending_start[1]:
                raise OpenCodeParseError("run step message identity mismatch")
            steps.append(OpenCodeStep(pending_start[0], part_id, message_id, reason, tokens, cost))
            finish_reasons.append(reason)
            pending_start = None
        elif event_type == "text":
            text_parts.append(_text(part.get("text"), f"run event {index}.part.text"))
        elif event_type == "reasoning":
            reasoning_parts.append(_text(part.get("text"), f"run event {index}.part.text"))
        elif event_type == "tool_use":
            tools.append(_parse_tool_part(part, field=f"run event {index}.part"))

    if session_id is None or pending_start is not None or not steps:
        raise OpenCodeParseError("run event stream is incomplete")
    return _RunTrace(
        session_id,
        tuple(steps),
        tuple(tools),
        "".join(text_parts),
        "".join(reasoning_parts),
        tuple(finish_reasons),
        tuple(internal),
        len(events),
    )


@dataclass(frozen=True, slots=True)
class _ExportTrace:
    identity: OpenCodeIdentity
    tokens: OpenCodeTokens
    cost: float
    steps: tuple[OpenCodeStep, ...]
    tools: tuple[OpenCodeToolCall, ...]
    final_text: str
    reasoning_text: str
    finish_reasons: tuple[str, ...]
    internal_events: tuple[OpenCodeInternalEvent, ...]


def _parse_export(value: bytes | str | Mapping[str, Any]) -> _ExportTrace:
    if isinstance(value, Mapping):
        payload: Any = value
    else:
        raw = _as_jsonl_bytes(value, "session export")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise OpenCodeParseError("malformed session export JSON") from exc
    if not isinstance(payload, Mapping):
        raise OpenCodeParseError("session export root must be an object")
    info = payload.get("info")
    messages = payload.get("messages")
    if not isinstance(info, Mapping) or not isinstance(messages, list) or not messages:
        raise OpenCodeParseError("session export is incomplete")
    session_id = _text(info.get("id"), "export.info.id")
    title = _text(info.get("title"), "export.info.title")
    version = _text(info.get("version"), "export.info.version")
    project_id = _text(info.get("projectID"), "export.info.projectID")
    directory = _text(info.get("directory"), "export.info.directory")
    cost = _number(info.get("cost"), "export.info.cost")
    root_tokens = _tokens(info.get("tokens"), "export.info.tokens")
    declared_model = info.get("model")
    declared_provider_id: str | None = None
    declared_model_id: str | None = None
    if declared_model is not None:
        if not isinstance(declared_model, Mapping):
            raise OpenCodeParseError("export.info.model must be an object")
        declared_provider_id = _text(declared_model.get("providerID"), "export.info.model.providerID")
        declared_model_id = _text(declared_model.get("id"), "export.info.model.id")
    time = info.get("time")
    if not isinstance(time, Mapping):
        raise OpenCodeParseError("export.info.time must be an object")
    _number(time.get("created"), "export.info.time.created")
    _number(time.get("updated"), "export.info.time.updated")

    provider_id: str | None = None
    model_id: str | None = None
    steps: list[OpenCodeStep] = []
    tools: list[OpenCodeToolCall] = []
    text_parts: list[str] = []
    reasoning_parts: list[str] = []
    finish_reasons: list[str] = []
    internal: list[OpenCodeInternalEvent] = []
    assistant_count = 0
    assistant_token_total = OpenCodeTokens(0, 0, 0, 0, 0)
    assistant_cost_total = 0.0
    for message_index, message in enumerate(messages, 1):
        if not isinstance(message, Mapping) or not isinstance(message.get("info"), Mapping) or not isinstance(message.get("parts"), list):
            raise OpenCodeParseError(f"export message {message_index} is malformed")
        message_info = message["info"]
        message_id = _text(message_info.get("id"), f"export message {message_index}.info.id")
        if _text(message_info.get("sessionID"), f"export message {message_index}.info.sessionID") != session_id:
            raise OpenCodeParseError("export message session identity mismatch")
        role = _text(message_info.get("role"), f"export message {message_index}.info.role")
        if role not in {"user", "assistant"}:
            raise OpenCodeParseError("export message role is unknown")
        if role == "assistant":
            assistant_count += 1
            message_provider = _text(message_info.get("providerID"), f"export message {message_index}.info.providerID")
            message_model = _text(message_info.get("modelID"), f"export message {message_index}.info.modelID")
            if provider_id is None:
                provider_id, model_id = message_provider, message_model
            elif (provider_id, model_id) != (message_provider, message_model):
                raise OpenCodeParseError("export model/provider identity mismatch")
            if declared_provider_id is not None and (declared_provider_id, declared_model_id) != (message_provider, message_model):
                raise OpenCodeParseError("export root model/provider identity mismatch")
            message_cost = _number(message_info.get("cost"), f"export message {message_index}.info.cost")
            message_tokens = _tokens(message_info.get("tokens"), f"export message {message_index}.info.tokens")
            assistant_cost_total += message_cost
            assistant_token_total = _add_tokens(assistant_token_total, message_tokens)
            finish = _text(message_info.get("finish"), f"export message {message_index}.info.finish")
            finish_reasons.append(finish)
            message_time = message_info.get("time")
            if not isinstance(message_time, Mapping):
                raise OpenCodeParseError("assistant message time is malformed")
            _number(message_time.get("created"), f"export message {message_index}.info.time.created")
            _number(message_time.get("completed"), f"export message {message_index}.info.time.completed")
            if message_info.get("error") is not None:
                internal.append(OpenCodeInternalEvent("assistant_error", _event_error_message(message_info.get("error"), f"export message {message_index}.info.error")))
        else:
            message_time = message_info.get("time")
            if not isinstance(message_time, Mapping):
                raise OpenCodeParseError("user message time is malformed")
            _number(message_time.get("created"), f"export message {message_index}.info.time.created")

        pending_start: tuple[str, str] | None = None
        for part_index, part in enumerate(message["parts"], 1):
            if not isinstance(part, Mapping):
                raise OpenCodeParseError(f"export message {message_index} part {part_index} is malformed")
            part_type = _text(part.get("type"), f"export message {message_index} part {part_index}.type")
            if part_type not in _EXPORT_PART_TYPES:
                raise OpenCodeParseError(f"unknown export part type: {part_type!r}")
            if _text(part.get("sessionID"), f"export message {message_index} part {part_index}.sessionID") != session_id:
                raise OpenCodeParseError("export part session identity mismatch")
            if _text(part.get("messageID"), f"export message {message_index} part {part_index}.messageID") != message_id:
                raise OpenCodeParseError("export part message identity mismatch")
            field = f"export message {message_index} part {part_index}"
            if part_type == "step-start":
                if role != "assistant" or pending_start is not None:
                    raise OpenCodeParseError("export step-start is out of order")
                pending_start = (_text(part.get("id"), f"{field}.id"), message_id)
            elif part_type == "step-finish":
                if pending_start is None:
                    raise OpenCodeParseError("export step-finish has no step-start")
                part_id, part_message_id, reason, part_tokens, part_cost = _parse_step_finish(part, field=field)
                if part_message_id != pending_start[1]:
                    raise OpenCodeParseError("export step message identity mismatch")
                steps.append(OpenCodeStep(pending_start[0], part_id, message_id, reason, part_tokens, part_cost))
                pending_start = None
            elif part_type == "tool":
                tool = _parse_tool_part(part, field=field)
                if tool.state in {"pending", "running"}:
                    raise OpenCodeParseError("export contains an incomplete tool call")
                tools.append(tool)
            elif part_type == "text":
                part_text = _text(part.get("text"), f"{field}.text")
                if role == "assistant":
                    text_parts.append(part_text)
            elif part_type == "reasoning":
                part_text = _text(part.get("text"), f"{field}.text")
                if role == "assistant":
                    reasoning_parts.append(part_text)
            elif part_type == "retry":
                attempt = _count(part.get("attempt"), f"{field}.attempt")
                error = part.get("error")
                internal.append(OpenCodeInternalEvent("retry", _event_error_message(error, f"{field}.error"), attempt))
            if part_type not in {"step-start", "step-finish"} and pending_start is not None:
                continue
        if pending_start is not None:
            raise OpenCodeParseError("export contains an unfinished step")

    if assistant_count == 0 or provider_id is None or model_id is None or not steps or not finish_reasons:
        raise OpenCodeParseError("export has no complete assistant result")
    if not _same_tokens(root_tokens, assistant_token_total) or not math.isclose(cost, assistant_cost_total, rel_tol=0, abs_tol=1e-12):
        raise OpenCodeParseError("export aggregate cost/token identity mismatch")
    return _ExportTrace(
        OpenCodeIdentity(session_id, provider_id, model_id, title, version, project_id, directory),
        root_tokens,
        cost,
        tuple(steps),
        tuple(tools),
        "".join(text_parts),
        "".join(reasoning_parts),
        tuple(finish_reasons),
        tuple(internal),
    )


def parse_opencode_result(
    run_events: bytes | str,
    exported_session: bytes | str | Mapping[str, Any],
    *,
    expected_identity: OpenCodeIdentity | None = None,
) -> OpenCodeResult:
    """Parse one completed OpenCode run plus its offline session export."""

    run = _parse_run_events(run_events)
    exported = _parse_export(exported_session)
    identity = exported.identity
    if run.session_id != identity.session_id:
        raise OpenCodeParseError("run/export session identity mismatch")
    if expected_identity is not None:
        for field in ("session_id", "provider_id", "model_id", "title", "version", "project_id", "directory"):
            expected_value = getattr(expected_identity, field)
            if expected_value is not None and expected_value != getattr(identity, field):
                raise OpenCodeParseError(f"expected identity mismatch for {field}")
    if run.finish_reasons != exported.finish_reasons:
        raise OpenCodeParseError("run/export finish reason mismatch")
    if len(run.steps) != len(exported.steps):
        raise OpenCodeParseError("run/export step count mismatch")
    for run_step, export_step in zip(run.steps, exported.steps):
        if (
            run_step.start_part_id != export_step.start_part_id
            or run_step.finish_part_id != export_step.finish_part_id
            or run_step.message_id != export_step.message_id
            or run_step.finish_reason != export_step.finish_reason
            or run_step.tokens != export_step.tokens
            or not math.isclose(run_step.cost, export_step.cost, rel_tol=0, abs_tol=1e-12)
        ):
            raise OpenCodeParseError("run/export step identity mismatch")
    export_tools = {(tool.call_id, tool.tool): tool for tool in exported.tools}
    run_tools = {(tool.call_id, tool.tool): tool for tool in run.tools}
    if set(run_tools) != set(export_tools):
        raise OpenCodeParseError("run/export tool-call identity mismatch")
    for key, run_tool in run_tools.items():
        export_tool = export_tools[key]
        if run_tool.state != export_tool.state or run_tool.path != export_tool.path:
            raise OpenCodeParseError("run/export tool state/path mismatch")
    if run.text != exported.final_text:
        raise OpenCodeParseError("run/export final text mismatch")
    if run.reasoning and run.reasoning != exported.reasoning_text:
        raise OpenCodeParseError("run/export reasoning mismatch")
    return OpenCodeResult(
        session_id=identity.session_id,
        title=identity.title or "",
        version=identity.version or "",
        project_id=identity.project_id or "",
        directory=identity.directory or "",
        provider_id=identity.provider_id,
        model_id=identity.model_id,
        steps=exported.steps,
        tools=exported.tools,
        final_text=exported.final_text,
        reasoning_text=exported.reasoning_text,
        finish_reasons=exported.finish_reasons,
        tokens=exported.tokens,
        cost=exported.cost,
        internal_events=run.internal_events + exported.internal_events,
        event_count=run.event_count,
    )


@dataclass(frozen=True, slots=True)
class WorkspaceManifestEntry:
    path: str
    kind: str
    size: int
    sha256: str

    def as_mapping(self) -> dict[str, Any]:
        return {"path": self.path, "kind": self.kind, "size": self.size, "sha256": self.sha256}


@dataclass(frozen=True, slots=True)
class WorkspaceSnapshot:
    root: Path
    manifest: tuple[WorkspaceManifestEntry, ...]
    tree_sha256: str
    files: tuple[tuple[str, bytes], ...]

    def file_map(self) -> dict[str, bytes]:
        return dict(self.files)

    def manifest_json(self) -> bytes:
        return (json.dumps({"tree_sha256": self.tree_sha256, "manifest": [item.as_mapping() for item in self.manifest]}, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400))


def snapshot_workspace(root: str | os.PathLike[str]) -> WorkspaceSnapshot:
    workspace = Path(root)
    if _is_reparse_or_symlink(workspace) or not workspace.is_dir():
        raise WorkspaceAuditError("workspace root is not a regular directory")
    manifest: list[WorkspaceManifestEntry] = []
    hash_lines: list[bytes] = []
    files: list[tuple[str, bytes]] = []
    for current, directories, names in os.walk(workspace, topdown=True, followlinks=False):
        current_path = Path(current)
        directories.sort()
        names.sort()
        kept: list[str] = []
        for name in directories:
            candidate = current_path / name
            if _is_reparse_or_symlink(candidate):
                raise WorkspaceAuditError(f"workspace contains symlink or reparse entry: {candidate}")
            if not candidate.is_dir():
                raise WorkspaceAuditError(f"workspace contains non-directory entry: {candidate}")
            relative = candidate.relative_to(workspace).as_posix()
            kept.append(name)
            manifest.append(WorkspaceManifestEntry(relative, "directory", 0, ""))
            hash_lines.append(f"d\0{relative}\n".encode("utf-8"))
        directories[:] = kept
        for name in names:
            candidate = current_path / name
            if _is_reparse_or_symlink(candidate) or not candidate.is_file():
                raise WorkspaceAuditError(f"workspace contains non-regular file: {candidate}")
            content = candidate.read_bytes()
            relative = candidate.relative_to(workspace).as_posix()
            digest = hashlib.sha256(content).hexdigest()
            manifest.append(WorkspaceManifestEntry(relative, "file", len(content), digest))
            files.append((relative, content))
            hash_lines.append(f"f\0{relative}\0{len(content)}\0{digest}\n".encode("utf-8"))
    return WorkspaceSnapshot(
        workspace.resolve(),
        tuple(sorted(manifest, key=lambda item: item.path)),
        hashlib.sha256(b"".join(hash_lines)).hexdigest(),
        tuple(sorted(files)),
    )


@dataclass(frozen=True, slots=True)
class WorkspaceAudit:
    status: str
    changed_paths: tuple[str, ...]
    authoritative_diff: str
    before_tree_sha256: str
    after_tree_sha256: str


def audit_workspace_change(
    before: WorkspaceSnapshot,
    after: WorkspaceSnapshot,
    allowed_paths: Iterable[str],
) -> WorkspaceAudit:
    before_files = before.file_map()
    after_files = after.file_map()
    before_paths = set(before_files)
    after_paths = set(after_files)
    if before_paths != after_paths:
        created = sorted(after_paths - before_paths)
        deleted = sorted(before_paths - after_paths)
        raise WorkspaceAuditError(f"created/deleted workspace paths: created={created}, deleted={deleted}")
    changed = tuple(sorted(path for path in before_paths if before_files[path] != after_files[path]))
    if not changed:
        return WorkspaceAudit("no_change", (), "", before.tree_sha256, after.tree_sha256)
    try:
        allowlist = {canonical_relative_path(path) for path in allowed_paths}
    except ValueError as exc:
        raise WorkspaceAuditError("malformed write allowlist") from exc
    forbidden = sorted(set(changed) - allowlist)
    if forbidden:
        raise WorkspaceAuditError(f"forbidden changed workspace paths: {forbidden}")
    parts: list[str] = []
    for path in changed:
        try:
            old_text = before_files[path].decode("utf-8")
            new_text = after_files[path].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceAuditError(f"changed path is not UTF-8: {path}") from exc
        parts.append(f"diff --git a/{path} b/{path}\n")
        parts.extend(difflib.unified_diff(old_text.splitlines(keepends=True), new_text.splitlines(keepends=True), fromfile=f"a/{path}", tofile=f"b/{path}", n=3))
    patch = "".join(parts)
    if not patch:
        raise WorkspaceAuditError("changed workspace produced a malformed empty diff")
    return WorkspaceAudit("changed", changed, patch, before.tree_sha256, after.tree_sha256)


def _digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


@dataclass(frozen=True, slots=True)
class SecretMatch:
    artifact: str
    sha256: str
    length: int


class ExactValueScanner:
    """Scan bytes for exact credential values supplied only by an injector."""

    def __init__(self, values: Iterable[str] | Callable[[], Iterable[str]]):
        self._loader = values
        self._loaded = False
        self._values: tuple[bytes, ...] = ()

    def _load(self) -> tuple[bytes, ...]:
        if not self._loaded:
            raw_values = self._loader() if callable(self._loader) else self._loader
            encoded: list[bytes] = []
            for value in raw_values:
                if not isinstance(value, str) or not value:
                    raise TypeError("secret scanner values must be non-empty strings")
                encoded.append(value.encode("utf-8"))
            self._values = tuple(dict.fromkeys(encoded))
            self._loaded = True
        return self._values

    def scan(self, artifact: str, value: bytes | str) -> SecretMatch | None:
        if not isinstance(artifact, str) or not artifact:
            raise TypeError("artifact must be a non-empty string")
        payload = value.encode("utf-8") if isinstance(value, str) else value
        if not isinstance(payload, bytes):
            raise TypeError("artifact value must be bytes or text")
        if any(secret in payload for secret in self._load()):
            return SecretMatch(artifact, _digest(payload), len(payload))
        return None


@dataclass(frozen=True, slots=True)
class OpenCodeAttempt:
    logical_key: str
    prompt: bytes
    case_root: Path
    workspace: Path
    config: Path
    data: Path
    cache: Path
    evidence: Path
    auth_file: Path
    plugin_file: Path
    write_allowlist: tuple[str, ...]
    image: str
    title: str
    agent: str
    provider_id: str = OPEN_CODE_PROVIDER
    model_id: str = OPEN_CODE_MODEL

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, bytes):
            raise TypeError("prompt must be bytes so it can be sent only to stdin")
        if not isinstance(self.logical_key, str) or not self.logical_key or "\x00" in self.logical_key:
            raise ValueError("logical_key must be a non-empty NUL-free string")
        if not _IMAGE_DIGEST_RE.search(self.image):
            raise ValueError("derived image must be pinned by an immutable digest")
        if self.provider_id != OPEN_CODE_PROVIDER or self.model_id != OPEN_CODE_MODEL:
            raise ValueError("OpenCode Go pilot model identity is fixed")
        for field_name in ("title", "agent"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value or "\x00" in value:
                raise ValueError(f"{field_name} must be a non-empty NUL-free string")
        for field_name in ("case_root", "workspace", "config", "data", "cache", "evidence", "auth_file", "plugin_file"):
            object.__setattr__(self, field_name, Path(getattr(self, field_name)))
        object.__setattr__(self, "write_allowlist", tuple(self.write_allowlist))


@dataclass(frozen=True, slots=True)
class DockerInvocation:
    argv: tuple[str, ...]
    env: Mapping[str, str]
    stdin: bytes
    timeout_seconds: int
    controller_attempts: int
    controller_retries: int
    purpose: str


def _mount(source: Path, destination: str, mode: str) -> str:
    if mode == "rw":
        return f"type=bind,src={source.resolve()},dst={destination}"
    if mode == "ro":
        return f"type=bind,src={source.resolve()},dst={destination},readonly"
    raise ValueError(f"unknown mount mode: {mode}")


def _docker_prefix(attempt: OpenCodeAttempt, *, evidence_mount: Path | None = None) -> tuple[list[str], dict[str, str]]:
    evidence = evidence_mount or attempt.evidence
    state = attempt.data / "state"
    argv = [
        "docker",
        "run",
        "--rm",
        "--read-only",
        "--user",
        OPEN_CODE_USER,
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "64",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
        "--mount",
        _mount(attempt.workspace, "/workspace", "rw"),
        "--mount",
        _mount(attempt.data, "/home/opencode/.local/share/opencode", "rw"),
        "--mount",
        _mount(attempt.cache, "/home/opencode/.cache/opencode", "rw"),
        "--mount",
        _mount(state, "/home/opencode/.local/state", "rw"),
        "--mount",
        _mount(evidence, "/evidence", "rw"),
        "--mount",
        _mount(attempt.config, "/home/opencode/.config/opencode", "ro"),
        "--mount",
        _mount(attempt.plugin_file, "/plugin/benchme-guard.js", "ro"),
        "--mount",
        _mount(attempt.auth_file, "/home/opencode/.local/share/opencode/auth.json", "ro"),
        "--workdir",
        "/workspace",
    ]
    env = {
        "XDG_CONFIG_HOME": "/home/opencode/.config",
        "XDG_DATA_HOME": "/home/opencode/.local/share",
        "XDG_CACHE_HOME": "/home/opencode/.cache",
        "XDG_STATE_HOME": "/home/opencode/.local/state",
        "OPENCODE_CONFIG_DIR": "/home/opencode/.config/opencode",
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX": str(OPEN_CODE_OUTPUT_TOKEN_CAP),
        "BENCHME_OPENCODE_WORKSPACE": "/workspace",
        "BENCHME_OPENCODE_EVIDENCE": "/evidence/guard.jsonl",
        "BENCHME_OPENCODE_WRITE_ALLOWLIST": json.dumps(list(attempt.write_allowlist), separators=(",", ":")),
    }
    for key, value in env.items():
        argv.extend(("--env", f"{key}={value}"))
    return argv, env


def _assert_prompt_is_stdin_only(attempt: OpenCodeAttempt, argv: Sequence[str], env: Mapping[str, str]) -> None:
    if not attempt.prompt:
        return
    serialized = "\0".join(argv).encode("utf-8") + b"\0" + "\0".join(f"{key}={value}" for key, value in env.items()).encode("utf-8")
    if attempt.prompt in serialized:
        raise ValueError("prompt bytes must be supplied through stdin only")


def build_docker_invocation(attempt: OpenCodeAttempt, *, evidence_mount: Path | None = None) -> DockerInvocation:
    argv, env = _docker_prefix(attempt, evidence_mount=evidence_mount)
    argv.extend(
        (
            attempt.image,
            "run",
            "--format",
            "json",
            "--model",
            OPEN_CODE_FULL_MODEL,
            "--agent",
            attempt.agent,
            "--title",
            attempt.title,
            "--dir",
            "/workspace",
        )
    )
    _assert_prompt_is_stdin_only(attempt, argv, env)
    return DockerInvocation(tuple(argv), MappingProxyType(env), attempt.prompt, OPEN_CODE_TIMEOUT_SECONDS, 1, 0, "run")


def build_export_invocation(attempt: OpenCodeAttempt, session_id: str, *, evidence_mount: Path | None = None) -> DockerInvocation:
    session = _text(session_id, "session_id")
    argv, env = _docker_prefix(attempt, evidence_mount=evidence_mount)
    argv.extend((attempt.image, "export", session))
    _assert_prompt_is_stdin_only(attempt, argv, env)
    return DockerInvocation(tuple(argv), MappingProxyType(env), b"", OPEN_CODE_TIMEOUT_SECONDS, 1, 0, "export")


@dataclass(frozen=True, slots=True)
class TerminalResult:
    record: Mapping[str, Any]
    terminal_path: Path
    parsed: OpenCodeResult | None = None
    audit: WorkspaceAudit | None = None


@dataclass(frozen=True, slots=True)
class _AttemptPaths:
    root: Path
    raw: Path
    audit: Path
    evidence: Path
    terminal: Path
    metadata: Path
    hashes: Path
    patch: Path


def _attempt_paths(attempt: OpenCodeAttempt) -> _AttemptPaths:
    root = attempt.case_root
    return _AttemptPaths(root, root / "raw", root / "audit", root / "evidence", root / "terminal.json", root / "metadata.json", root / "hashes.json", root / "authoritative.patch")


def _inside(root: Path, child: Path, field: str) -> None:
    child = Path(child).absolute()
    current = child
    ancestors: list[Path] = []
    while True:
        ancestors.append(current)
        if current == root or current.parent == current:
            break
        current = current.parent
    if root not in ancestors:
        raise EvidenceError(f"{field} must stay inside the fresh case root")
    if any(_is_reparse_or_symlink(item) for item in ancestors if item.exists()):
        raise EvidenceError(f"{field} must not use a symlink or reparse ancestor")
    try:
        child.resolve(strict=False).relative_to(root.resolve(strict=True))
    except (ValueError, FileNotFoundError) as exc:
        raise EvidenceError(f"{field} must stay inside the fresh case root") from exc
    if _is_reparse_or_symlink(child):
        raise EvidenceError(f"{field} must not be a symlink or reparse point")


def _validate_fresh_attempt(attempt: OpenCodeAttempt, paths: _AttemptPaths) -> None:
    if _is_reparse_or_symlink(attempt.case_root) or not attempt.case_root.is_dir():
        raise EvidenceError("case root must be an existing regular directory")
    root = attempt.case_root.resolve()
    for field_name in ("workspace", "config", "data", "cache", "evidence", "plugin_file"):
        path = getattr(attempt, field_name)
        _inside(root, path, field_name)
        if not path.exists():
            raise EvidenceError(f"{field_name} does not exist")
    auth = attempt.auth_file.absolute()
    if not auth.exists() or _is_reparse_or_symlink(auth) or not auth.is_file():
        raise EvidenceError("auth_file must be an existing regular file")
    current = auth
    while current.parent != current:
        if current.exists() and _is_reparse_or_symlink(current):
            raise EvidenceError("auth_file must not use a symlink or reparse ancestor")
        current = current.parent
    try:
        auth.resolve(strict=True).relative_to(attempt.workspace.resolve(strict=True))
    except ValueError:
        pass
    else:
        raise EvidenceError("auth_file must stay outside the model workspace")
    for output_directory in (paths.raw, paths.audit, paths.evidence):
        if output_directory.exists():
            if _is_reparse_or_symlink(output_directory) or not output_directory.is_dir():
                raise EvidenceError("physical attempt output directory is not a regular directory")
            if any(output_directory.iterdir()):
                raise EvidenceError("fresh physical attempt output directory is already nonempty")
    for output in (paths.terminal, paths.metadata, paths.hashes, paths.patch, paths.raw / "stdout.jsonl", paths.raw / "stderr.txt", paths.raw / "export.json", paths.raw / "config.snapshot.json", paths.audit / "before-manifest.json", paths.audit / "after-manifest.json", paths.evidence / "guard.jsonl"):
        if output.exists() or _is_reparse_or_symlink(output):
            raise EvidenceError(f"physical attempt output already exists: {output.name}")


def _read_config_snapshot(config: Path) -> bytes:
    if not config.is_dir():
        raise EvidenceError("config must be a directory")
    rows: list[dict[str, str]] = []
    for current, directories, names in os.walk(config, topdown=True, followlinks=False):
        current_path = Path(current)
        directories.sort()
        names.sort()
        for name in directories:
            if _is_reparse_or_symlink(current_path / name):
                raise EvidenceError("config contains a symlink or reparse point")
        for name in names:
            path = current_path / name
            if _is_reparse_or_symlink(path) or not path.is_file():
                raise EvidenceError("config contains a non-regular file")
            relative = path.relative_to(config).as_posix()
            content = path.read_bytes()
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise EvidenceError("config snapshot is not UTF-8") from exc
            rows.append({"path": relative, "sha256": _digest(content), "text": text})
    return (json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _validate_native_config(snapshot: bytes) -> None:
    try:
        rows = json.loads(snapshot)
    except json.JSONDecodeError as exc:
        raise OpenCodeParseError("native OpenCode config snapshot is malformed JSON") from exc
    if not isinstance(rows, list):
        raise OpenCodeParseError("native OpenCode config snapshot is malformed")
    config_row = next((row for row in rows if isinstance(row, Mapping) and row.get("path") == "opencode.json"), None)
    if not isinstance(config_row, Mapping) or not isinstance(config_row.get("text"), str):
        raise OpenCodeParseError("native OpenCode config file is missing")
    try:
        config = json.loads(config_row["text"])
    except json.JSONDecodeError as exc:
        raise OpenCodeParseError("native OpenCode config is malformed JSON") from exc
    if not isinstance(config, Mapping):
        raise OpenCodeParseError("native OpenCode config must be an object")

    frozen_scalars = {
        "model": OPEN_CODE_FULL_MODEL,
        "default_agent": "benchme",
        "share": "disabled",
        "autoupdate": False,
        "snapshot": False,
        "subagent_depth": 0,
        "lsp": False,
        "formatter": False,
    }
    for field, expected in frozen_scalars.items():
        if config.get(field) != expected:
            raise OpenCodeParseError(f"native runtime field is not frozen: {field}")
    if config.get("enabled_providers") != [OPEN_CODE_PROVIDER]:
        raise OpenCodeParseError("native provider allowlist is not frozen")
    if config.get("mcp") != {} or config.get("instructions") != []:
        raise OpenCodeParseError("native external context must be empty")
    if "small_model" in config or config.get("command") not in (None, {}):
        raise OpenCodeParseError("native auxiliary model or command configuration is forbidden")
    compaction = config.get("compaction")
    if not isinstance(compaction, Mapping) or compaction.get("auto") is not False or compaction.get("prune") is not False:
        raise OpenCodeParseError("native compaction profile is not frozen")
    experimental = config.get("experimental")
    if (
        not isinstance(experimental, Mapping)
        or experimental.get("batch_tool") is not False
        or experimental.get("continue_loop_on_deny") is not False
    ):
        raise OpenCodeParseError("native experimental profile is not frozen")

    def validate_tools(value: Any, field: str) -> None:
        if not isinstance(value, Mapping) or any(not isinstance(enabled, bool) for enabled in value.values()):
            raise OpenCodeParseError(f"{field} tool boundary is malformed")
        enabled = {name for name, allowed in value.items() if allowed}
        if enabled != set(OPEN_CODE_NATIVE_TOOLS):
            raise OpenCodeParseError(f"{field} tool boundary is not exact")

    def validate_permission(value: Any, field: str) -> None:
        if not isinstance(value, Mapping):
            raise OpenCodeParseError(f"{field} permission boundary is missing")
        if value.get("*") != "deny" or value.get("external_directory") != "deny":
            raise OpenCodeParseError(f"{field} permission boundary must deny unlisted and external tools")
        allowed = {name for name, action in value.items() if action == "allow"}
        if allowed != set(OPEN_CODE_NATIVE_TOOLS):
            raise OpenCodeParseError(f"{field} permission boundary is not exact")

    validate_tools(config.get("tools"), "global")
    permission = config.get("permission")
    validate_permission(permission, "global")
    plugins = config.get("plugin")
    if plugins != ["/plugin/benchme-guard.js"]:
        raise OpenCodeParseError("approved guard plugin is missing from native config")
    agents = config.get("agent")
    agent = agents.get("benchme") if isinstance(agents, Mapping) else None
    if not isinstance(agent, Mapping):
        raise OpenCodeParseError("frozen benchme agent is missing")
    if agent.get("mode") != "primary" or agent.get("model") != OPEN_CODE_FULL_MODEL or agent.get("steps") != 32:
        raise OpenCodeParseError("frozen benchme agent identity or step limit is invalid")
    validate_tools(agent.get("tools"), "agent")
    validate_permission(agent.get("permission"), "agent")


def _coerce_output(value: Any) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise EvidenceError("subprocess output must be bytes or text")


def _prepare_runtime_mounts(attempt: OpenCodeAttempt) -> None:
    for name, path in (("data", attempt.data), ("cache", attempt.cache)):
        if _is_reparse_or_symlink(path) or not path.is_dir():
            raise EvidenceError(f"OpenCode {name} mount must be a regular directory")
    state = attempt.data / "state"
    if _is_reparse_or_symlink(state):
        raise EvidenceError("OpenCode state mount must not be a symlink or reparse point")
    state.mkdir(parents=True, exist_ok=True)
    if not state.is_dir():
        raise EvidenceError("OpenCode state mount must be a regular directory")


def _write_exclusive(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _json_bytes(value: Mapping[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _artifact_map(
    *,
    stdout: bytes,
    stderr: bytes,
    exported: bytes | None,
    guard: bytes | None,
    config_snapshot: bytes | None,
    patch: bytes | None,
    before_manifest: bytes | None,
    after_manifest: bytes | None,
    metadata: bytes,
    hashes: bytes,
    terminal: bytes,
) -> dict[str, bytes]:
    artifacts = {"stdout": stdout, "stderr": stderr, "metadata": metadata, "hashes": hashes, "terminal": terminal}
    if exported is not None:
        artifacts["export"] = exported
    if guard is not None:
        artifacts["guard"] = guard
    if config_snapshot is not None:
        artifacts["config_snapshot"] = config_snapshot
    if patch is not None:
        artifacts["patch"] = patch
    if before_manifest is not None:
        artifacts["before_manifest"] = before_manifest
    if after_manifest is not None:
        artifacts["after_manifest"] = after_manifest
    return artifacts


def _find_secret(scanner: ExactValueScanner, artifacts: Mapping[str, bytes]) -> SecretMatch | None:
    for name in ("stdout", "stderr", "export", "guard", "config_snapshot", "patch", "before_manifest", "after_manifest", "metadata", "hashes", "terminal"):
        value = artifacts.get(name)
        if value is None:
            continue
        match = scanner.scan(name, value)
        if match is not None:
            return match
    return None


def _contamination_record(match: SecretMatch) -> dict[str, Any]:
    return {
        "terminal": True,
        "terminal_status": "secret_contamination",
        "apparatus_status": "secret_contamination",
        "structural_status": "not_measured",
        "substantive_status": "not_run",
        "hidden_status": "not_run",
        "artifact": match.artifact,
        "sha256": match.sha256,
        "length": match.length,
        "attempt_count": 1,
        "retry_count": 0,
    }


def _write_clean_artifacts(attempt: OpenCodeAttempt, paths: _AttemptPaths, artifacts: Mapping[str, bytes]) -> None:
    targets = {
        "stdout": paths.raw / "stdout.jsonl",
        "stderr": paths.raw / "stderr.txt",
        "export": paths.raw / "export.json",
        "guard": paths.evidence / "guard.jsonl",
        "config_snapshot": paths.raw / "config.snapshot.json",
        "patch": paths.patch,
        "before_manifest": paths.audit / "before-manifest.json",
        "after_manifest": paths.audit / "after-manifest.json",
        "metadata": paths.metadata,
        "hashes": paths.hashes,
        "terminal": paths.terminal,
    }
    order = ("stdout", "stderr", "export", "guard", "config_snapshot", "patch", "before_manifest", "after_manifest", "metadata", "hashes", "terminal")
    for name in order:
        content = artifacts.get(name)
        if content is None:
            continue
        target = targets.get(name)
        if target is not None:
            _write_exclusive(target, content)


def _write_terminal_only(paths: _AttemptPaths, record: Mapping[str, Any], scanner: ExactValueScanner | None = None) -> TerminalResult:
    content = _json_bytes(record)
    if scanner is not None and scanner.scan("terminal", content) is not None:
        content = _json_bytes(_contamination_record(SecretMatch("terminal", _digest(content), len(content))))
    _write_exclusive(paths.terminal, content)
    return TerminalResult(json.loads(content), paths.terminal)


class OpenCodeRunner:
    """Run one immutable physical attempt through an injectable subprocess seam."""

    def __init__(self, *, process_runner: Callable[..., Any] | None = None, secret_scanner: ExactValueScanner | None = None):
        self.process_runner = process_runner or subprocess.run
        self.secret_scanner = secret_scanner or ExactValueScanner(())

    def _invoke(self, invocation: DockerInvocation) -> Any:
        host_env = os.environ.copy()
        return self.process_runner(
            list(invocation.argv),
            input=invocation.stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=invocation.timeout_seconds,
            check=False,
            env=host_env,
        )

    def run(self, attempt: OpenCodeAttempt) -> TerminalResult:
        paths = _attempt_paths(attempt)
        _validate_fresh_attempt(attempt, paths)
        guard_temp = Path(tempfile.mkdtemp(prefix=".guard-", dir=attempt.case_root))
        stdout = b""
        stderr = b""
        exported: bytes | None = None
        config_snapshot: bytes | None = None
        guard: bytes | None = None
        patch: bytes | None = None
        parsed: OpenCodeResult | None = None
        audit: WorkspaceAudit | None = None
        before: WorkspaceSnapshot | None = None
        after: WorkspaceSnapshot | None = None
        reason = "completed"
        returncode: int | None = None
        process_exception: BaseException | None = None
        try:
            config_snapshot = _read_config_snapshot(attempt.config)
            _validate_native_config(config_snapshot)
            config_match = self.secret_scanner.scan("config_snapshot", config_snapshot)
            if config_match is not None:
                return _write_terminal_only(paths, _contamination_record(config_match), self.secret_scanner)
            _prepare_runtime_mounts(attempt)
            before = snapshot_workspace(attempt.workspace)
            invocation = build_docker_invocation(attempt, evidence_mount=guard_temp)
            try:
                process = self._invoke(invocation)
                stdout = _coerce_output(getattr(process, "stdout", b""))
                stderr = _coerce_output(getattr(process, "stderr", b""))
                returncode = getattr(process, "returncode", None)
            except BaseException as exc:  # subprocess boundary must become terminal evidence
                process_exception = exc
                stdout = _coerce_output(getattr(exc, "stdout", b""))
                stderr = _coerce_output(getattr(exc, "stderr", b""))
                reason = "process_exception"

            if process_exception is not None:
                reason = "timeout" if isinstance(process_exception, subprocess.TimeoutExpired) else "process_exception"
            elif returncode != 0:
                reason = "process_exit"
            else:
                try:
                    run_trace = _parse_run_events(stdout)
                    export_invocation = build_export_invocation(attempt, run_trace.session_id, evidence_mount=guard_temp)
                    export_process = self._invoke(export_invocation)
                    exported = _coerce_output(getattr(export_process, "stdout", b""))
                    export_stderr = _coerce_output(getattr(export_process, "stderr", b""))
                    if export_stderr:
                        stderr += export_stderr
                    if getattr(export_process, "returncode", None) != 0:
                        reason = "export_exit"
                    else:
                        parsed = parse_opencode_result(stdout, exported)
                except BaseException as exc:
                    reason = "parse_failure" if isinstance(exc, (OpenCodeParseError, json.JSONDecodeError)) else "export_failure"

            try:
                after = snapshot_workspace(attempt.workspace)
            except BaseException:
                after = None
                reason = "workspace_snapshot_failure"
            guard_file = guard_temp / "guard.jsonl"
            guard_present = False
            if guard_file.exists() and not _is_reparse_or_symlink(guard_file) and guard_file.is_file():
                guard = guard_file.read_bytes()
                guard_present = True
            else:
                guard = b""
            if not guard_present and reason == "completed":
                reason = "missing_guard_evidence"
            if parsed is not None and before is not None and after is not None:
                try:
                    audit = audit_workspace_change(before, after, attempt.write_allowlist)
                    patch = audit.authoritative_diff.encode("utf-8")
                except BaseException:
                    reason = "workspace_audit_failure"
                    audit = None
                    patch = None
            elif reason == "completed":
                reason = "missing_terminal_measurement"

            if parsed is not None and audit is not None and reason == "completed":
                record = {
                    "terminal": True,
                    "terminal_status": "completed",
                    "apparatus_status": "clean",
                    "structural_status": audit.status,
                    "substantive_status": "not_run",
                    "hidden_status": "not_run",
                    "logical_key": attempt.logical_key,
                    "session_id": parsed.session_id,
                    "provider_id": parsed.provider_id,
                    "model_id": parsed.model_id,
                    "steps": len(parsed.steps),
                    "tool_calls": len(parsed.tools),
                    "finish_reasons": list(parsed.finish_reasons),
                    "tokens": parsed.tokens.as_mapping(),
                    "cost": parsed.cost,
                    "final_text_sha256": _digest(parsed.final_text.encode("utf-8")),
                    "final_text_length": len(parsed.final_text.encode("utf-8")),
                    "attempt_count": 1,
                    "retry_count": 0,
                }
            else:
                record = {
                    "terminal": True,
                    "terminal_status": "apparatus",
                    "apparatus_status": "apparatus",
                    "structural_status": "not_measured",
                    "substantive_status": "not_run",
                    "hidden_status": "not_run",
                    "logical_key": attempt.logical_key,
                    "reason": reason,
                    "returncode": returncode,
                    "error_type": type(process_exception).__name__ if process_exception is not None else None,
                    "attempt_count": 1,
                    "retry_count": 0,
                }
            before_hash = before.tree_sha256 if before is not None else None
            after_hash = after.tree_sha256 if after is not None else None
            metadata = {
                "logical_key": attempt.logical_key,
                "image": attempt.image,
                "model": OPEN_CODE_FULL_MODEL,
                "agent": attempt.agent,
                "title": attempt.title,
                "timeout_seconds": OPEN_CODE_TIMEOUT_SECONDS,
                "output_token_cap": OPEN_CODE_OUTPUT_TOKEN_CAP,
                "controller_attempts": 1,
                "controller_retries": 0,
                "prompt_sha256": _digest(attempt.prompt),
                "prompt_length": len(attempt.prompt),
                "before_tree_sha256": before_hash,
                "after_tree_sha256": after_hash,
                "terminal_status": record["terminal_status"],
            }
            metadata_bytes = _json_bytes(metadata)
            hash_values = {
                name: {"sha256": _digest(value), "length": len(value)}
                for name, value in (("stdout", stdout), ("stderr", stderr), ("export", exported), ("guard", guard), ("config_snapshot", config_snapshot), ("patch", patch))
                if value is not None
            }
            hashes_bytes = _json_bytes(hash_values)
            terminal_bytes = _json_bytes(record)
            artifacts = _artifact_map(
                stdout=stdout,
                stderr=stderr,
                exported=exported,
                guard=guard,
                config_snapshot=config_snapshot,
                patch=patch,
                before_manifest=before.manifest_json() if before is not None else None,
                after_manifest=after.manifest_json() if after is not None else None,
                metadata=metadata_bytes,
                hashes=hashes_bytes,
                terminal=terminal_bytes,
            )
            match = _find_secret(self.secret_scanner, artifacts)
            if match is not None:
                return _write_terminal_only(paths, _contamination_record(match), self.secret_scanner)
            _write_clean_artifacts(attempt, paths, artifacts)
            return TerminalResult(record, paths.terminal, parsed, audit)
        except BaseException as exc:
            # No process/parse/audit failure may escape without a durable apparatus row.
            safe_record = {
                "terminal": True,
                "terminal_status": "apparatus",
                "apparatus_status": "apparatus",
                "structural_status": "not_measured",
                "substantive_status": "not_run",
                "hidden_status": "not_run",
                "logical_key": attempt.logical_key,
                "reason": "runner_exception",
                "error_type": type(exc).__name__,
                "attempt_count": 1,
                "retry_count": 0,
            }
            artifacts = _artifact_map(
                stdout=stdout,
                stderr=stderr,
                exported=exported,
                guard=guard,
                config_snapshot=config_snapshot,
                patch=patch,
                before_manifest=before.manifest_json() if before is not None else None,
                after_manifest=after.manifest_json() if after is not None else None,
                metadata=_json_bytes({"logical_key": attempt.logical_key, "terminal_status": "apparatus", "prompt_sha256": _digest(attempt.prompt), "prompt_length": len(attempt.prompt)}),
                hashes=_json_bytes({}),
                terminal=_json_bytes(safe_record),
            )
            match = _find_secret(self.secret_scanner, artifacts)
            if match is not None:
                return _write_terminal_only(paths, _contamination_record(match), self.secret_scanner)
            return _write_clean_artifacts(attempt, paths, artifacts) or TerminalResult(safe_record, paths.terminal)
        finally:
            shutil.rmtree(guard_temp, ignore_errors=True)


__all__ = [
    "DockerInvocation",
    "EvidenceError",
    "ExactValueScanner",
    "OPEN_CODE_BASE_IMAGE",
    "OPEN_CODE_FULL_MODEL",
    "OPEN_CODE_MODEL",
    "OPEN_CODE_OUTPUT_TOKEN_CAP",
    "OPEN_CODE_PROVIDER",
    "OPEN_CODE_TIMEOUT_SECONDS",
    "OpenCodeAttempt",
    "OpenCodeIdentity",
    "OpenCodeInternalEvent",
    "OpenCodeParseError",
    "OpenCodeResult",
    "OpenCodeRunner",
    "OpenCodeStep",
    "OpenCodeTokens",
    "OpenCodeToolCall",
    "SecretMatch",
    "TerminalResult",
    "WorkspaceAudit",
    "WorkspaceAuditError",
    "WorkspaceManifestEntry",
    "WorkspaceSnapshot",
    "audit_workspace_change",
    "build_docker_invocation",
    "build_export_invocation",
    "parse_opencode_result",
    "snapshot_workspace",
]
