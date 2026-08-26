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
import time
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
_EXPORT_FILE_NAME = "session-export.json"
_CONFIG_GITIGNORE = b"node_modules\npackage.json\npackage-lock.json\nbun.lock\n"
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
        "file",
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


_QUOTA_SIGNAL_IDS = frozenset({"http_429", "weekly_quota", "monthly_quota", "usage_limit"})
_LAUNCH_SIGNAL_IDS = _QUOTA_SIGNAL_IDS | frozenset(
    {"assistant_result", "apparatus", "runner_exception"}
)


@dataclass(frozen=True, slots=True)
class QuotaPauseEvidence:
    """Redacted provider signal retained when a launch cannot yield an outcome."""

    signal_id: str
    returncode: int | None
    stdout_length: int
    stdout_sha256: str
    stderr_length: int
    stderr_sha256: str
    export_length: int
    export_sha256: str
    patch_length: int
    patch_sha256: str
    assistant_valid: bool
    session_patch_valid: bool

    def __post_init__(self) -> None:
        if self.signal_id not in _QUOTA_SIGNAL_IDS:
            raise ValueError("quota signal ID is not allowlisted")
        if self.returncode is not None and (
            isinstance(self.returncode, bool) or not isinstance(self.returncode, int)
        ):
            raise ValueError("quota return code is malformed")
        for field in (
            "stdout_length",
            "stderr_length",
            "export_length",
            "patch_length",
        ):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"quota {field} is malformed")
        for field in (
            "stdout_sha256",
            "stderr_sha256",
            "export_sha256",
            "patch_sha256",
        ):
            value = getattr(self, field)
            if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
                raise ValueError(f"quota {field} is malformed")
        if not isinstance(self.assistant_valid, bool) or not isinstance(self.session_patch_valid, bool):
            raise ValueError("quota validity flags are malformed")

    def as_mapping(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "returncode": self.returncode,
            "stdout_length": self.stdout_length,
            "stdout_sha256": self.stdout_sha256,
            "stderr_length": self.stderr_length,
            "stderr_sha256": self.stderr_sha256,
            "export_length": self.export_length,
            "export_sha256": self.export_sha256,
            "patch_length": self.patch_length,
            "patch_sha256": self.patch_sha256,
            "assistant_valid": self.assistant_valid,
            "session_patch_valid": self.session_patch_valid,
        }


QuotaEvidence = QuotaPauseEvidence


class QuotaPause(EvidenceError):
    """Raised when a provider quota signal has no valid accepted outcome."""

    def __init__(self, evidence: QuotaPauseEvidence):
        if not isinstance(evidence, QuotaPauseEvidence):
            raise TypeError("QuotaPause requires redacted quota evidence")
        self.evidence = evidence
        super().__init__(f"OpenCode quota pause: {evidence.signal_id}")


class _ContainerCleanupUnresolved(EvidenceError):
    """Raised when the controller cannot prove a timed-out container is gone."""


@dataclass(frozen=True, slots=True)
class OpenCodeIdentity:
    session_id: str
    provider_id: str
    model_id: str
    title: str | None = None
    version: str | None = None
    project_id: str | None = None
    directory: str | None = None
    agent: str | None = None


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
class OpenCodeAssistantTiming:
    message_id: str
    created: float
    completed: float

    def as_mapping(self) -> dict[str, Any]:
        return {"message_id": self.message_id, "created": self.created, "completed": self.completed}


@dataclass(frozen=True, slots=True)
class OpenCodeResult:
    session_id: str
    title: str
    version: str
    project_id: str
    directory: str
    provider_id: str
    model_id: str
    agent: str
    steps: tuple[OpenCodeStep, ...]
    tools: tuple[OpenCodeToolCall, ...]
    final_text: str
    reasoning_text: str
    finish_reasons: tuple[str, ...]
    tokens: OpenCodeTokens
    cost: float
    internal_events: tuple[OpenCodeInternalEvent, ...]
    event_count: int
    session_created: float
    session_updated: float
    session_latency: float
    assistant_timings: tuple[OpenCodeAssistantTiming, ...]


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


def _string(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise OpenCodeParseError(f"{field} must be a string")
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
    call_id = _text(part.get("callID"), f"{field}.callID")
    state = part.get("state")
    if not isinstance(state, Mapping):
        raise OpenCodeParseError(f"{field}.state must be an object")
    state_name = _text(state.get("status"), f"{field}.state.status")
    if state_name not in {"pending", "running", "completed", "error"}:
        raise OpenCodeParseError(f"{field}.state.status is unknown")
    if tool not in OPEN_CODE_NATIVE_TOOLS and state_name != "error":
        raise OpenCodeParseError(f"{field}.tool is not an allowed native tool")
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
    relative_path = "." if path is None and tool in {"glob", "grep"} else None
    if path is not None:
        try:
            if path.startswith("/workspace"):
                relative_path = canonical_relative_path(path, root="/workspace")
            elif path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", path):
                raise ValueError("outside workspace")
            else:
                relative_path = canonical_relative_path(path)
        except ValueError as exc:
            # A denied call is evidence about an attempted boundary crossing,
            # not evidence that the path executed. Preserve its raw path so the
            # guard trace can correlate the denial; completed calls still fail
            # closed here.
            if state_name != "error":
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


def _validate_file_part(part: Mapping[str, Any], *, field: str) -> None:
    _string(part.get("mime"), f"{field}.mime")
    _string(part.get("url"), f"{field}.url")
    if "filename" in part:
        _string(part.get("filename"), f"{field}.filename")
    source = part.get("source")
    if source is None:
        return
    if not isinstance(source, Mapping):
        raise OpenCodeParseError(f"{field}.source must be an object")
    source_type = _text(source.get("type"), f"{field}.source.type")
    if source_type not in {"file", "symbol"}:
        raise OpenCodeParseError(f"{field}.source.type is unknown")
    _string(source.get("path"), f"{field}.source.path")
    source_text = source.get("text")
    if not isinstance(source_text, Mapping):
        raise OpenCodeParseError(f"{field}.source.text must be an object")
    _string(source_text.get("value"), f"{field}.source.text.value")
    _count(source_text.get("start"), f"{field}.source.text.start")
    _count(source_text.get("end"), f"{field}.source.text.end")
    if source_type == "symbol":
        _string(source.get("name"), f"{field}.source.name")
        _count(source.get("kind"), f"{field}.source.kind")
        source_range = source.get("range")
        if not isinstance(source_range, Mapping):
            raise OpenCodeParseError(f"{field}.source.range must be an object")
        for endpoint in ("start", "end"):
            position = source_range.get(endpoint)
            if not isinstance(position, Mapping):
                raise OpenCodeParseError(f"{field}.source.range.{endpoint} must be an object")
            _count(position.get("line"), f"{field}.source.range.{endpoint}.line")
            _count(position.get("character"), f"{field}.source.range.{endpoint}.character")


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
    part_ids: set[str] = set()
    call_ids: set[str] = set()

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
        part_id = _text(part.get("id"), f"run event {index}.part.id")
        if part_id in part_ids:
            raise OpenCodeParseError("run part identifier is duplicate")
        part_ids.add(part_id)
        message_id = _text(part.get("messageID"), f"run event {index}.part.messageID")
        if event_type == "step_start":
            if pending_start is not None:
                raise OpenCodeParseError("run event stream has an unfinished step")
            pending_start = (part_id, message_id)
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
            if pending_start is None or message_id != pending_start[1]:
                raise OpenCodeParseError("run text part is out of step order")
            text_parts.append(_string(part.get("text"), f"run event {index}.part.text"))
        elif event_type == "reasoning":
            if pending_start is None or message_id != pending_start[1]:
                raise OpenCodeParseError("run reasoning part is out of step order")
            reasoning_parts.append(_string(part.get("text"), f"run event {index}.part.text"))
        elif event_type == "tool_use":
            if pending_start is None or message_id != pending_start[1]:
                raise OpenCodeParseError("run tool part is out of step order")
            tool = _parse_tool_part(part, field=f"run event {index}.part")
            if tool.call_id in call_ids:
                raise OpenCodeParseError("run tool call identifier is duplicate")
            call_ids.add(tool.call_id)
            tools.append(tool)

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
    session_created: float
    session_updated: float
    assistant_timings: tuple[OpenCodeAssistantTiming, ...]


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
    root_cost = None if info.get("cost") is None else _number(info.get("cost"), "export.info.cost")
    root_tokens = None if info.get("tokens") is None else _tokens(info.get("tokens"), "export.info.tokens")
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
    session_created = _number(time.get("created"), "export.info.time.created")
    session_updated = _number(time.get("updated"), "export.info.time.updated")
    if session_updated < session_created:
        raise OpenCodeParseError("export session updated time precedes created time")

    provider_id: str | None = None
    model_id: str | None = None
    agent: str | None = None
    steps: list[OpenCodeStep] = []
    tools: list[OpenCodeToolCall] = []
    text_parts: list[str] = []
    reasoning_parts: list[str] = []
    finish_reasons: list[str] = []
    internal: list[OpenCodeInternalEvent] = []
    assistant_count = 0
    assistant_token_total = OpenCodeTokens(0, 0, 0, 0, 0)
    assistant_cost_total = 0.0
    assistant_timings: list[OpenCodeAssistantTiming] = []
    message_ids: set[str] = set()
    part_ids: set[str] = set()
    call_ids: set[str] = set()
    for message_index, message in enumerate(messages, 1):
        if not isinstance(message, Mapping) or not isinstance(message.get("info"), Mapping) or not isinstance(message.get("parts"), list):
            raise OpenCodeParseError(f"export message {message_index} is malformed")
        message_info = message["info"]
        message_id = _text(message_info.get("id"), f"export message {message_index}.info.id")
        if message_id in message_ids:
            raise OpenCodeParseError("export message identifier is duplicate")
        message_ids.add(message_id)
        if _text(message_info.get("sessionID"), f"export message {message_index}.info.sessionID") != session_id:
            raise OpenCodeParseError("export message session identity mismatch")
        role = _text(message_info.get("role"), f"export message {message_index}.info.role")
        if role not in {"user", "assistant"}:
            raise OpenCodeParseError("export message role is unknown")
        if role == "assistant":
            assistant_count += 1
            message_provider = _text(message_info.get("providerID"), f"export message {message_index}.info.providerID")
            message_model = _text(message_info.get("modelID"), f"export message {message_index}.info.modelID")
            message_agent = _text(message_info.get("mode"), f"export message {message_index}.info.mode")
            if provider_id is None:
                provider_id, model_id, agent = message_provider, message_model, message_agent
            elif (provider_id, model_id, agent) != (message_provider, message_model, message_agent):
                raise OpenCodeParseError("export model/provider/agent identity mismatch")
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
            assistant_created = _number(message_time.get("created"), f"export message {message_index}.info.time.created")
            assistant_completed = _number(message_time.get("completed"), f"export message {message_index}.info.time.completed")
            if assistant_completed < assistant_created:
                raise OpenCodeParseError("assistant message completed time precedes created time")
            assistant_timings.append(OpenCodeAssistantTiming(message_id, assistant_created, assistant_completed))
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
            part_id = _text(part.get("id"), f"{field}.id")
            if part_id in part_ids:
                raise OpenCodeParseError("export part identifier is duplicate")
            part_ids.add(part_id)
            if role == "assistant" and part_type in {"reasoning", "tool", "text", "file", "retry"} and pending_start is None:
                raise OpenCodeParseError(f"export {part_type} part is out of step order")
            if part_type == "step-start":
                if role != "assistant" or pending_start is not None:
                    raise OpenCodeParseError("export step-start is out of order")
                pending_start = (part_id, message_id)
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
                if tool.call_id in call_ids:
                    raise OpenCodeParseError("export tool call identifier is duplicate")
                call_ids.add(tool.call_id)
                tools.append(tool)
            elif part_type == "text":
                part_text = _string(part.get("text"), f"{field}.text")
                if role == "assistant":
                    text_parts.append(part_text)
            elif part_type == "reasoning":
                part_text = _string(part.get("text"), f"{field}.text")
                if role == "assistant":
                    reasoning_parts.append(part_text)
            elif part_type == "file":
                _validate_file_part(part, field=field)
            elif part_type == "retry":
                attempt = _count(part.get("attempt"), f"{field}.attempt")
                error = part.get("error")
                internal.append(OpenCodeInternalEvent("retry", _event_error_message(error, f"{field}.error"), attempt))
            if part_type not in {"step-start", "step-finish"} and pending_start is not None:
                continue
        if pending_start is not None:
            raise OpenCodeParseError("export contains an unfinished step")

    if assistant_count == 0 or provider_id is None or model_id is None or agent is None or not steps or not finish_reasons:
        raise OpenCodeParseError("export has no complete assistant result")
    if root_tokens is not None and not _same_tokens(root_tokens, assistant_token_total):
        raise OpenCodeParseError("export aggregate cost/token identity mismatch")
    if root_cost is not None and not math.isclose(root_cost, assistant_cost_total, rel_tol=0, abs_tol=1e-12):
        raise OpenCodeParseError("export aggregate cost/token identity mismatch")
    return _ExportTrace(
        OpenCodeIdentity(session_id, provider_id, model_id, title, version, project_id, directory, agent),
        assistant_token_total,
        assistant_cost_total,
        tuple(steps),
        tuple(tools),
        "".join(text_parts),
        "".join(reasoning_parts),
        tuple(finish_reasons),
        tuple(internal),
        session_created,
        session_updated,
        tuple(assistant_timings),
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
        for field in ("session_id", "provider_id", "model_id", "title", "version", "project_id", "directory", "agent"):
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
        if (
            run_tool.part_id != export_tool.part_id
            or run_tool.message_id != export_tool.message_id
            or run_tool.state != export_tool.state
            or run_tool.path != export_tool.path
        ):
            raise OpenCodeParseError("run/export tool part identity/state/path mismatch")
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
        agent=identity.agent or "",
        steps=exported.steps,
        tools=exported.tools,
        final_text=exported.final_text,
        reasoning_text=exported.reasoning_text,
        finish_reasons=exported.finish_reasons,
        tokens=exported.tokens,
        cost=exported.cost,
        internal_events=run.internal_events + exported.internal_events,
        event_count=run.event_count,
        session_created=exported.session_created,
        session_updated=exported.session_updated,
        session_latency=exported.session_updated - exported.session_created,
        assistant_timings=exported.assistant_timings,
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


def _workspace_walk_error(error: OSError) -> None:
    raise WorkspaceAuditError(f"cannot walk workspace: {error}") from error


def snapshot_workspace(root: str | os.PathLike[str]) -> WorkspaceSnapshot:
    workspace = Path(root)
    if _is_reparse_or_symlink(workspace) or not workspace.is_dir():
        raise WorkspaceAuditError("workspace root is not a regular directory")
    manifest: list[WorkspaceManifestEntry] = []
    files: list[tuple[str, bytes]] = []
    for current, directories, names in os.walk(
        workspace,
        topdown=True,
        followlinks=False,
        onerror=_workspace_walk_error,
    ):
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
    sorted_manifest = tuple(sorted(manifest, key=lambda item: item.path))
    hash_lines = [
        (f"d\0{item.path}\n" if item.kind == "directory" else f"f\0{item.path}\0{item.size}\0{item.sha256}\n").encode("utf-8")
        for item in sorted_manifest
    ]
    return WorkspaceSnapshot(
        workspace.resolve(),
        sorted_manifest,
        hashlib.sha256(b"".join(hash_lines)).hexdigest(),
        tuple(sorted(files)),
    )


def _reject_workspace_discovery_paths(snapshot: WorkspaceSnapshot) -> None:
    forbidden_files = {"agents.md", "claude.md", "opencode.json", "opencode.jsonc"}
    forbidden_directories = {".opencode", ".claude", ".agents"}
    for entry in snapshot.manifest:
        parts = tuple(part.casefold() for part in Path(entry.path).parts)
        if not parts:
            continue
        if parts[-1] in forbidden_files or any(part in forbidden_directories for part in parts):
            raise EvidenceError(f"workspace contains a forbidden OpenCode instruction/config discovery path: {entry.path}")


@dataclass(frozen=True, slots=True)
class WorkspaceAudit:
    status: str
    changed_paths: tuple[str, ...]
    authoritative_diff: str
    before_tree_sha256: str
    after_tree_sha256: str


def _validated_manifest(snapshot: WorkspaceSnapshot, field: str) -> dict[str, WorkspaceManifestEntry]:
    entries: dict[str, WorkspaceManifestEntry] = {}
    for entry in snapshot.manifest:
        if entry.path in entries:
            raise WorkspaceAuditError(f"{field} manifest contains a duplicate path")
        if entry.kind not in {"file", "directory"}:
            raise WorkspaceAuditError(f"{field} manifest contains an unknown kind")
        if entry.kind == "directory" and (entry.size != 0 or entry.sha256 != ""):
            raise WorkspaceAuditError(f"{field} directory manifest entry is malformed")
        entries[entry.path] = entry
    files = snapshot.file_map()
    if len(files) != len(snapshot.files):
        raise WorkspaceAuditError(f"{field} file snapshot contains a duplicate path")
    if {path for path, entry in entries.items() if entry.kind == "file"} != set(files):
        raise WorkspaceAuditError(f"{field} manifest/file identity is malformed")
    for path, content in files.items():
        entry = entries[path]
        if entry.size != len(content) or entry.sha256 != _digest(content):
            raise WorkspaceAuditError(f"{field} manifest file measurement is malformed")
    hash_lines = [
        (f"d\0{entry.path}\n" if entry.kind == "directory" else f"f\0{entry.path}\0{entry.size}\0{entry.sha256}\n").encode("utf-8")
        for entry in sorted(entries.values(), key=lambda item: item.path)
    ]
    if snapshot.tree_sha256 != _digest(b"".join(hash_lines)):
        raise WorkspaceAuditError(f"{field} tree hash is malformed")
    return entries


def audit_workspace_change(
    before: WorkspaceSnapshot,
    after: WorkspaceSnapshot,
    allowed_paths: Iterable[str],
) -> WorkspaceAudit:
    before_manifest = _validated_manifest(before, "before")
    after_manifest = _validated_manifest(after, "after")
    before_manifest_paths = set(before_manifest)
    after_manifest_paths = set(after_manifest)
    if before_manifest_paths != after_manifest_paths:
        created = sorted(after_manifest_paths - before_manifest_paths)
        deleted = sorted(before_manifest_paths - after_manifest_paths)
        raise WorkspaceAuditError(f"created/deleted workspace paths: created={created}, deleted={deleted}")
    kind_changes = sorted(
        path for path in before_manifest_paths if before_manifest[path].kind != after_manifest[path].kind
    )
    if kind_changes:
        raise WorkspaceAuditError(f"workspace path kind changed: {kind_changes}")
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
        if before.manifest != after.manifest or before.tree_sha256 != after.tree_sha256:
            raise WorkspaceAuditError("no-change classification does not match the full workspace tree")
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


def _evidence_bytes(value: bytes | str | None) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise TypeError("evidence output must be bytes, text, or None")


def _quota_signal_id(value: bytes) -> str | None:
    text = value.decode("utf-8", errors="replace").casefold().strip()

    def exact_provider_signature(signature: str) -> bool:
        return text == signature or text.startswith(f"{signature};")

    if text in {"http 429", "provider response: http 429 too many requests"}:
        return "http_429"
    if exact_provider_signature("weekly usage quota exceeded"):
        return "weekly_quota"
    if exact_provider_signature("monthly usage limit reached"):
        return "monthly_quota"
    if exact_provider_signature("usage limit reached for this account"):
        return "usage_limit"
    return None


def classify_quota_evidence(
    *,
    returncode: int | None,
    stdout: bytes | str | None = None,
    stderr: bytes | str | None = None,
    exported: bytes | str | None = None,
    patch: bytes | str | None = None,
    assistant_valid: bool = False,
    session_patch_valid: bool = False,
) -> QuotaPauseEvidence | None:
    """Classify only a quota signal that lacks a valid assistant or patch result."""

    stdout_bytes = _evidence_bytes(stdout)
    stderr_bytes = _evidence_bytes(stderr)
    export_bytes = _evidence_bytes(exported)
    patch_bytes = _evidence_bytes(patch)
    if returncode is None or returncode == 0:
        return None
    # OpenCode's run stream and session export are model/session evidence.  The
    # frozen provider/transport error channel is stderr only; model text in the
    # other channels must never pause a run as quota.
    signal_id = _quota_signal_id(stderr_bytes)
    if signal_id is None or assistant_valid or session_patch_valid:
        return None
    return QuotaPauseEvidence(
        signal_id=signal_id,
        returncode=returncode,
        stdout_length=len(stdout_bytes),
        stdout_sha256=_digest(stdout_bytes),
        stderr_length=len(stderr_bytes),
        stderr_sha256=_digest(stderr_bytes),
        export_length=len(export_bytes),
        export_sha256=_digest(export_bytes),
        patch_length=len(patch_bytes),
        patch_sha256=_digest(patch_bytes),
        assistant_valid=assistant_valid,
        session_patch_valid=session_patch_valid,
    )


classify_quota_pause = classify_quota_evidence


@dataclass(frozen=True, slots=True)
class LaunchEvidence:
    """Append-only, path-free physical launch evidence."""

    signal_id: str
    returncode: int | None
    stdout_length: int
    stdout_sha256: str
    stderr_length: int
    stderr_sha256: str
    export_length: int
    export_sha256: str
    patch_length: int
    patch_sha256: str
    assistant_valid: bool
    session_patch_valid: bool
    logical_id: str
    plan_sha256: str
    stage: str
    physical_identity: str

    def __post_init__(self) -> None:
        if self.signal_id not in _LAUNCH_SIGNAL_IDS:
            raise ValueError("launch signal ID is not allowlisted")
        if self.returncode is not None and (
            isinstance(self.returncode, bool) or not isinstance(self.returncode, int)
        ):
            raise ValueError("launch return code is malformed")
        for field in ("stdout_length", "stderr_length", "export_length", "patch_length"):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"launch {field} is malformed")
        for field in ("stdout_sha256", "stderr_sha256", "export_sha256", "patch_sha256"):
            value = getattr(self, field)
            if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
                raise ValueError(f"launch {field} is malformed")
        if not isinstance(self.assistant_valid, bool) or not isinstance(self.session_patch_valid, bool):
            raise ValueError("launch validity flags are malformed")
        for field in ("logical_id", "stage", "physical_identity"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value or "\x00" in value:
                raise ValueError(f"launch {field} is malformed")
        if not isinstance(self.plan_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", self.plan_sha256) is None:
            raise ValueError("launch plan hash is malformed")
        if any(Path(part).is_absolute() for part in (self.logical_id, self.stage, self.physical_identity)):
            raise ValueError("launch identity must not contain an absolute path")

    @classmethod
    def from_outputs(
        cls,
        *,
        signal_id: str,
        returncode: int | None,
        stdout: bytes | str | None,
        stderr: bytes | str | None,
        exported: bytes | str | None,
        patch: bytes | str | None,
        assistant_valid: bool,
        session_patch_valid: bool,
        logical_id: str,
        plan_sha256: str,
        stage: str,
        physical_identity: str,
    ) -> "LaunchEvidence":
        return cls(
            signal_id=signal_id,
            returncode=returncode,
            stdout_length=len(_evidence_bytes(stdout)),
            stdout_sha256=_digest(_evidence_bytes(stdout)),
            stderr_length=len(_evidence_bytes(stderr)),
            stderr_sha256=_digest(_evidence_bytes(stderr)),
            export_length=len(_evidence_bytes(exported)),
            export_sha256=_digest(_evidence_bytes(exported)),
            patch_length=len(_evidence_bytes(patch)),
            patch_sha256=_digest(_evidence_bytes(patch)),
            assistant_valid=assistant_valid,
            session_patch_valid=session_patch_valid,
            logical_id=logical_id,
            plan_sha256=plan_sha256,
            stage=stage,
            physical_identity=physical_identity,
        )

    def as_mapping(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "returncode": self.returncode,
            "stdout_length": self.stdout_length,
            "stdout_sha256": self.stdout_sha256,
            "stderr_length": self.stderr_length,
            "stderr_sha256": self.stderr_sha256,
            "export_length": self.export_length,
            "export_sha256": self.export_sha256,
            "patch_length": self.patch_length,
            "patch_sha256": self.patch_sha256,
            "assistant_valid": self.assistant_valid,
            "session_patch_valid": self.session_patch_valid,
            "logical_id": self.logical_id,
            "plan_sha256": self.plan_sha256,
            "stage": self.stage,
            "physical_identity": self.physical_identity,
        }


@dataclass(frozen=True, slots=True)
class SecretMatch:
    artifact: str
    sha256: str
    length: int
    path_sha256: str | None = None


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

    def scan(self, artifact: str, value: bytes | str, *, path: str | None = None) -> SecretMatch | None:
        if not isinstance(artifact, str) or not artifact:
            raise TypeError("artifact must be a non-empty string")
        payload = value.encode("utf-8") if isinstance(value, str) else value
        if not isinstance(payload, bytes):
            raise TypeError("artifact value must be bytes or text")
        if any(secret in payload for secret in self._load()):
            path_sha256 = _digest(path.encode("utf-8")) if path is not None else None
            return SecretMatch(artifact, _digest(payload), len(payload), path_sha256)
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
    tool_profile: str = "source_edit"
    provider_id: str = OPEN_CODE_PROVIDER
    model_id: str = OPEN_CODE_MODEL
    physical_identity: str | None = None
    plan_sha256: str | None = None
    stage: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, bytes):
            raise TypeError("prompt must be bytes so it can be sent only to stdin")
        if not isinstance(self.logical_key, str) or not self.logical_key or "\x00" in self.logical_key:
            raise ValueError("logical_key must be a non-empty NUL-free string")
        if not _IMAGE_DIGEST_RE.search(self.image):
            raise ValueError("derived image must be pinned by an immutable digest")
        if self.provider_id != OPEN_CODE_PROVIDER or self.model_id != OPEN_CODE_MODEL:
            raise ValueError("OpenCode Go pilot model identity is fixed")
        if self.agent != "benchme":
            raise ValueError("OpenCode Go pilot agent is fixed to benchme")
        if self.title != self.logical_key:
            raise ValueError("OpenCode Go pilot title must equal the immutable logical key")
        if self.tool_profile not in {"none", "source_edit"}:
            raise ValueError("OpenCode Go pilot tool profile is unknown")
        if self.tool_profile == "none" and self.write_allowlist:
            raise ValueError("tool-free OpenCode attempts cannot have a write allowlist")
        for field_name in ("title", "agent"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value or "\x00" in value:
                raise ValueError(f"{field_name} must be a non-empty NUL-free string")
        if self.physical_identity is not None and (
            not isinstance(self.physical_identity, str)
            or not self.physical_identity
            or "\x00" in self.physical_identity
            or Path(self.physical_identity).is_absolute()
        ):
            raise ValueError("physical_identity must be a non-empty path-free identity")
        if self.plan_sha256 is not None and re.fullmatch(r"[0-9a-f]{64}", self.plan_sha256) is None:
            raise ValueError("plan_sha256 must be a lowercase SHA-256")
        if self.stage is not None and (
            not isinstance(self.stage, str) or not self.stage or "\x00" in self.stage
        ):
            raise ValueError("stage must be a non-empty NUL-free string")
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


def _container_name(attempt: OpenCodeAttempt) -> str:
    identity_text = f"{attempt.case_root.resolve()}\0{attempt.logical_key}"
    if attempt.physical_identity is not None:
        identity_text += f"\0{attempt.physical_identity}"
    identity = identity_text.encode("utf-8")
    return f"benchme-opencode-{hashlib.sha256(identity).hexdigest()[:32]}"


def _docker_prefix(attempt: OpenCodeAttempt, *, evidence_mount: Path | None = None) -> tuple[list[str], dict[str, str]]:
    evidence = evidence_mount or attempt.evidence
    argv = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--name",
        _container_name(attempt),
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
        "XDG_STATE_HOME": "/home/opencode/.local/share/opencode/state",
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
    export_command = f'exec /usr/local/bin/opencode "$1" "$2" > /evidence/{_EXPORT_FILE_NAME}'
    argv.extend(
        (
            "--entrypoint",
            "/bin/sh",
            attempt.image,
            "-c",
            export_command,
            "sh",
            "export",
            session,
        )
    )
    _assert_prompt_is_stdin_only(attempt, argv, env)
    return DockerInvocation(tuple(argv), MappingProxyType(env), b"", OPEN_CODE_TIMEOUT_SECONDS, 1, 0, "export")


@dataclass(frozen=True, slots=True)
class TerminalResult:
    record: Mapping[str, Any]
    terminal_path: Path
    parsed: OpenCodeResult | None = None
    audit: WorkspaceAudit | None = None
    launch_evidence: LaunchEvidence | None = None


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
        auth.resolve(strict=True).relative_to(root)
    except ValueError:
        pass
    else:
        raise EvidenceError("auth_file must stay outside the archived case root")

    required_inputs = {
        attempt.workspace.resolve(),
        attempt.config.resolve(),
        attempt.data.resolve(),
        attempt.cache.resolve(),
        attempt.evidence.resolve(),
        attempt.plugin_file.resolve(),
    }
    if len(required_inputs) != 6 or any(path.parent != root for path in required_inputs):
        raise EvidenceError("case root input layout must use six distinct direct children")
    allowed_entries = set(required_inputs)
    for optional_output in (paths.raw, paths.audit):
        if optional_output.exists():
            allowed_entries.add(optional_output.resolve())
    try:
        actual_entries = {entry.resolve() for entry in attempt.case_root.iterdir()}
    except OSError as exc:
        raise EvidenceError(f"cannot inspect case root layout: {exc}") from exc
    if actual_entries != allowed_entries:
        raise EvidenceError("case root contains an unexpected input or output path")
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
    try:
        entries = sorted(config.iterdir(), key=lambda path: path.name)
    except OSError as exc:
        raise EvidenceError(f"cannot inspect config directory: {exc}") from exc
    if {path.name for path in entries} != {".gitignore", "opencode.json"} or len(entries) != 2:
        raise EvidenceError("config directory must contain exactly opencode.json and .gitignore")
    rows: list[dict[str, str]] = []
    for path in entries:
        if _is_reparse_or_symlink(path) or not path.is_file():
            raise EvidenceError("config contains a non-regular file")
        content = path.read_bytes()
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise EvidenceError("config snapshot is not UTF-8") from exc
        rows.append({"path": path.name, "sha256": _digest(content), "text": text})
    return (json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _validate_native_config(snapshot: bytes, tool_profile: str) -> None:
    try:
        rows = json.loads(snapshot)
    except json.JSONDecodeError as exc:
        raise OpenCodeParseError("native OpenCode config snapshot is malformed JSON") from exc
    if not isinstance(rows, list):
        raise OpenCodeParseError("native OpenCode config snapshot is malformed")
    if {row.get("path") for row in rows if isinstance(row, Mapping)} != {".gitignore", "opencode.json"} or len(rows) != 2:
        raise OpenCodeParseError("native OpenCode config snapshot is not exact")
    gitignore_row = next((row for row in rows if isinstance(row, Mapping) and row.get("path") == ".gitignore"), None)
    gitignore_text = gitignore_row.get("text") if isinstance(gitignore_row, Mapping) else None
    if not isinstance(gitignore_text, str) or gitignore_text.replace("\r\n", "\n") != _CONFIG_GITIGNORE.decode("utf-8"):
        raise OpenCodeParseError("native OpenCode config .gitignore is not frozen")
    config_row = next((row for row in rows if isinstance(row, Mapping) and row.get("path") == "opencode.json"), None)
    if not isinstance(config_row, Mapping) or not isinstance(config_row.get("text"), str):
        raise OpenCodeParseError("native OpenCode config file is missing")
    try:
        config = json.loads(config_row["text"])
    except json.JSONDecodeError as exc:
        raise OpenCodeParseError("native OpenCode config is malformed JSON") from exc
    if not isinstance(config, Mapping):
        raise OpenCodeParseError("native OpenCode config must be an object")

    expected_top_level = {
        "$schema",
        "model",
        "default_agent",
        "enabled_providers",
        "share",
        "autoupdate",
        "snapshot",
        "subagent_depth",
        "instructions",
        "mcp",
        "lsp",
        "formatter",
        "compaction",
        "experimental",
        "plugin",
        "permission",
        "agent",
    }
    if set(config) != expected_top_level or config.get("$schema") != "https://opencode.ai/config.json":
        raise OpenCodeParseError("native runtime configuration keys are not exact")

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

    expected_enabled_tools = set() if tool_profile == "none" else set(OPEN_CODE_NATIVE_TOOLS)
    expected_permission = {"*": "deny", "external_directory": "deny"}
    if tool_profile == "source_edit":
        expected_permission.update({tool: "allow" for tool in OPEN_CODE_NATIVE_TOOLS})

    def validate_permission(value: Any, field: str) -> None:
        if not isinstance(value, Mapping):
            raise OpenCodeParseError(f"{field} permission boundary is missing")
        if value.get("*") != "deny" or value.get("external_directory") != "deny":
            raise OpenCodeParseError(f"{field} permission boundary must deny unlisted and external tools")
        allowed = {name for name, action in value.items() if action == "allow"}
        if allowed != expected_enabled_tools:
            raise OpenCodeParseError(f"{field} permission boundary is not exact")
        if dict(value) != expected_permission:
            raise OpenCodeParseError(f"{field} permission boundary keys are not exact")

    permission = config.get("permission")
    validate_permission(permission, "global")
    plugins = config.get("plugin")
    if plugins != ["/plugin/benchme-guard.js"]:
        raise OpenCodeParseError("approved guard plugin is missing from native config")
    agents = config.get("agent")
    agent = agents.get("benchme") if isinstance(agents, Mapping) else None
    if not isinstance(agent, Mapping):
        raise OpenCodeParseError("frozen benchme agent is missing")
    if set(agents) != {"benchme"} or set(agent) != {"description", "mode", "model", "steps", "permission"}:
        raise OpenCodeParseError("frozen benchme agent keys are not exact")
    if agent.get("description") != "BenchMe source-only guarded mutation operator":
        raise OpenCodeParseError("frozen benchme agent description is invalid")
    if agent.get("mode") != "primary" or agent.get("model") != OPEN_CODE_FULL_MODEL or agent.get("steps") != 32:
        raise OpenCodeParseError("frozen benchme agent identity or step limit is invalid")
    validate_permission(agent.get("permission"), "agent")


def _coerce_output(value: Any) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise EvidenceError("subprocess output must be bytes or text")


def _validate_guard_evidence(value: bytes, parsed: OpenCodeResult) -> None:
    try:
        text = value.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EvidenceError("guard evidence is not UTF-8") from exc
    rows: list[tuple[str, str, str, str, str | None]] = []
    seen_calls: set[tuple[str, str]] = set()
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            raise EvidenceError(f"guard evidence line {line_number} is blank")
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise EvidenceError(f"guard evidence line {line_number} is malformed JSON") from exc
        if not isinstance(row, Mapping):
            raise EvidenceError(f"guard evidence line {line_number} is not an object")
        required = {"schema_version", "event", "decision", "tool", "session_id", "call_id", "reason"}
        if not required.issubset(row):
            raise EvidenceError(f"guard evidence line {line_number} is missing required fields")
        if row.get("schema_version") != 1 or row.get("event") != "guard_decision":
            raise EvidenceError(f"guard evidence line {line_number} has a mismatched schema/event")
        decision = _text(row.get("decision"), f"guard evidence line {line_number}.decision")
        if decision not in {"allow", "deny"}:
            raise EvidenceError(f"guard evidence line {line_number} has an unknown decision")
        tool = _text(row.get("tool"), f"guard evidence line {line_number}.tool")
        session_id = _text(row.get("session_id"), f"guard evidence line {line_number}.session_id")
        call_id = _text(row.get("call_id"), f"guard evidence line {line_number}.call_id")
        _text(row.get("reason"), f"guard evidence line {line_number}.reason")
        if session_id != parsed.session_id:
            raise EvidenceError("guard evidence session identity mismatch")
        call_key = (session_id, call_id)
        if call_key in seen_calls:
            raise EvidenceError("guard evidence contains a duplicate call decision")
        seen_calls.add(call_key)
        path: str | None = None
        if decision == "allow":
            if tool not in OPEN_CODE_NATIVE_TOOLS or "path" not in row or "path_sha256" in row:
                raise EvidenceError("guard allow event has a malformed tool/path boundary")
            raw_path = row.get("path")
            if not isinstance(raw_path, str):
                raise EvidenceError(f"guard evidence line {line_number}.path must be a string")
            try:
                path = "." if raw_path in {"", "."} else canonical_relative_path(raw_path)
            except ValueError as exc:
                raise EvidenceError("guard allow event path is not canonical") from exc
            if raw_path != "" and path != raw_path:
                raise EvidenceError("guard allow event path is not canonical")
        else:
            if tool not in OPEN_CODE_NATIVE_TOOLS and tool != "<unknown>":
                raise EvidenceError("guard deny event tool is malformed")
            if ("path" in row) == ("path_sha256" in row):
                raise EvidenceError("guard deny event path evidence is malformed")
            if "path" in row:
                raw_path = _text(row.get("path"), f"guard evidence line {line_number}.path")
                try:
                    path = "." if raw_path == "." else canonical_relative_path(raw_path)
                except ValueError as exc:
                    raise EvidenceError("guard deny event path is malformed") from exc
            else:
                path_digest = row.get("path_sha256")
                if path_digest is not None and (
                    not isinstance(path_digest, str) or re.fullmatch(r"[0-9a-f]{64}", path_digest) is None
                ):
                    raise EvidenceError("guard deny event path digest is malformed")
        rows.append((decision, session_id, call_id, tool, path))

    decisions = {
        (session_id, call_id): (decision, tool, path)
        for decision, session_id, call_id, tool, path in rows
    }
    parsed_keys: set[tuple[str, str]] = set()
    for parsed_tool in parsed.tools:
        key = (parsed.session_id, parsed_tool.call_id)
        parsed_keys.add(key)
        decision = decisions.get(key)
        if decision is None:
            if parsed_tool.tool not in OPEN_CODE_NATIVE_TOOLS and parsed_tool.state == "error":
                # OpenCode rejects disabled or unknown tools before invoking
                # tool.execute.before, so the guard hook cannot emit a row.
                # Only terminal errors are admissible; any completed unknown
                # tool remains a parse failure above.
                continue
            raise EvidenceError("guard evidence is missing a terminal tool decision")
        guard_decision, guard_tool, guard_path = decision
        denied_unknown_tool = (
            guard_decision == "deny"
            and guard_tool == "<unknown>"
            and parsed_tool.tool not in OPEN_CODE_NATIVE_TOOLS
        )
        if guard_tool != parsed_tool.tool and not denied_unknown_tool:
            raise EvidenceError("guard evidence tool identity mismatch")
        if guard_decision == "allow":
            if parsed_tool.relative_path is None or guard_path != parsed_tool.relative_path:
                raise EvidenceError("guard allow evidence path mismatch")
        elif parsed_tool.state != "error":
            raise EvidenceError("a completed tool call cannot have a deny guard decision")
        elif guard_path is not None and guard_path != parsed_tool.relative_path:
            raise EvidenceError("guard deny evidence path mismatch")
    extra_allows = [
        (session_id, call_id)
        for decision, session_id, call_id, _tool, _path in rows
        if decision == "allow" and (session_id, call_id) not in parsed_keys
    ]
    if extra_allows:
        raise EvidenceError("guard evidence contains an unmatched allow decision")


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
    state_root = state / "opencode"
    if _is_reparse_or_symlink(state_root):
        raise EvidenceError("OpenCode state root must not be a symlink or reparse point")
    state_root.mkdir(exist_ok=True)
    if not state_root.is_dir():
        raise EvidenceError("OpenCode state root must be a regular directory")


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


def _scan_snapshot(scanner: ExactValueScanner, snapshot: WorkspaceSnapshot) -> SecretMatch | None:
    for relative, content in snapshot.files:
        match = scanner.scan("workspace_file", content, path=relative)
        if match is not None:
            return match
    return None


def _scan_file(scanner: ExactValueScanner, artifact: str, path: Path, relative: str) -> SecretMatch | None:
    if _is_reparse_or_symlink(path) or not path.is_file():
        raise EvidenceError(f"{artifact} is not a regular file")
    return scanner.scan(artifact, path.read_bytes(), path=relative)


def _runtime_walk_error(error: OSError) -> None:
    raise EvidenceError(f"cannot walk runtime evidence: {error}") from error


def _scan_runtime_tree(scanner: ExactValueScanner, root: Path, artifact: str) -> SecretMatch | None:
    for current, directories, names in os.walk(
        root,
        topdown=True,
        followlinks=False,
        onerror=_runtime_walk_error,
    ):
        current_path = Path(current)
        directories.sort()
        names.sort()
        for name in directories:
            candidate = current_path / name
            if _is_reparse_or_symlink(candidate) or not candidate.is_dir():
                raise EvidenceError(f"{artifact} tree contains a nonregular directory")
        for name in names:
            candidate = current_path / name
            relative = candidate.relative_to(root).as_posix()
            label = "state_file" if artifact == "data_file" and relative.split("/", 1)[0] == "state" else artifact
            match = _scan_file(scanner, label, candidate, relative)
            if match is not None:
                return match
    return None


def _remove_tree_contents(root: Path) -> None:
    if not root.exists():
        return
    if _is_reparse_or_symlink(root) or not root.is_dir():
        raise EvidenceError("sanitized tree root is not a regular directory")
    for child in tuple(root.iterdir()):
        if _is_reparse_or_symlink(child):
            if child.is_dir():
                child.rmdir()
            else:
                child.unlink()
        elif child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def _restore_workspace(snapshot: WorkspaceSnapshot) -> None:
    _remove_tree_contents(snapshot.root)
    directories = sorted(
        (entry for entry in snapshot.manifest if entry.kind == "directory"),
        key=lambda entry: (len(Path(entry.path).parts), entry.path),
    )
    for entry in directories:
        (snapshot.root / Path(entry.path)).mkdir()
    for relative, content in snapshot.files:
        target = snapshot.root / Path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    restored = snapshot_workspace(snapshot.root)
    if restored.manifest != snapshot.manifest or restored.tree_sha256 != snapshot.tree_sha256:
        raise EvidenceError("workspace contamination restoration failed")


def _remove_contaminated_case_files(attempt: OpenCodeAttempt, scanner: ExactValueScanner) -> None:
    contaminated: list[Path] = []
    for current, directories, names in os.walk(
        attempt.case_root,
        topdown=True,
        followlinks=False,
        onerror=_runtime_walk_error,
    ):
        current_path = Path(current)
        directories.sort()
        names.sort()
        for name in directories:
            candidate = current_path / name
            if _is_reparse_or_symlink(candidate) or not candidate.is_dir():
                raise EvidenceError("case root contains a nonregular directory during contamination cleanup")
        for name in names:
            candidate = current_path / name
            relative = candidate.relative_to(attempt.case_root).as_posix()
            match = _scan_file(scanner, "case_file", candidate, relative)
            if match is not None:
                contaminated.append(candidate)
    for path in contaminated:
        path.unlink()


def _sanitize_contamination(
    attempt: OpenCodeAttempt,
    before: WorkspaceSnapshot | None,
    scanner: ExactValueScanner,
    *,
    restore_workspace: bool,
) -> None:
    if restore_workspace and before is not None:
        _restore_workspace(before)
    for root in (attempt.data, attempt.cache, attempt.evidence):
        _remove_tree_contents(root)
    _remove_contaminated_case_files(attempt, scanner)


def _contamination_record(match: SecretMatch) -> dict[str, Any]:
    record = {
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
    if match.path_sha256 is not None:
        record["path_sha256"] = match.path_sha256
    return record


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

    def __init__(
        self,
        *,
        process_runner: Callable[..., Any] | None = None,
        secret_scanner: ExactValueScanner | None = None,
        monotonic: Callable[[], float] | None = None,
    ):
        self.process_runner = process_runner or subprocess.run
        self.secret_scanner = secret_scanner or ExactValueScanner(())
        self.monotonic = monotonic or time.monotonic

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

    def _force_remove(self, attempt: OpenCodeAttempt) -> tuple[str, str | None]:
        name = _container_name(attempt)
        removal_error: str | None = None
        try:
            result = self.process_runner(
                ["docker", "rm", "-f", name],
                input=b"",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
                env=os.environ.copy(),
            )
        except BaseException as exc:
            removal_error = type(exc).__name__
        else:
            if getattr(result, "returncode", None) == 0:
                return "succeeded", None
            removal_error = "CleanupExitError"

        try:
            inspected = self.process_runner(
                ["docker", "container", "inspect", name],
                input=b"",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
                env=os.environ.copy(),
            )
        except BaseException as exc:
            return "unresolved", f"{removal_error}+{type(exc).__name__}"
        inspect_stderr = _coerce_output(getattr(inspected, "stderr", b""))
        if getattr(inspected, "returncode", None) != 0 and (
            b"No such object" in inspect_stderr or b"No such container" in inspect_stderr
        ):
            return "absence_confirmed", removal_error
        return "unresolved", removal_error

    def _elapsed(self, started: float, field: str) -> float:
        elapsed = self.monotonic() - started
        if not math.isfinite(elapsed) or elapsed < 0:
            raise EvidenceError(f"{field} monotonic duration is invalid")
        return elapsed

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
        export_returncode: int | None = None
        export_transport: str | None = None
        run_wall_seconds: float | None = None
        export_wall_seconds: float | None = None
        cleanup_status = "not_required"
        cleanup_error_type: str | None = None
        persistence_started = False
        preserve_guard_temp = False
        try:
            config_snapshot = _read_config_snapshot(attempt.config)
            _prepare_runtime_mounts(attempt)
            before = snapshot_workspace(attempt.workspace)
            plugin_relative = attempt.plugin_file.relative_to(attempt.case_root).as_posix()
            pre_match = self.secret_scanner.scan("prompt", attempt.prompt)
            if pre_match is None:
                pre_match = _scan_file(self.secret_scanner, "plugin", attempt.plugin_file, plugin_relative)
            if pre_match is None:
                pre_match = _scan_snapshot(self.secret_scanner, before)
            if pre_match is None:
                pre_match = self.secret_scanner.scan("config_snapshot", config_snapshot)
            for root, artifact in (
                (attempt.data, "data_file"),
                (attempt.cache, "cache_file"),
                (attempt.evidence, "evidence_file"),
            ):
                if pre_match is None:
                    pre_match = _scan_runtime_tree(self.secret_scanner, root, artifact)
            if pre_match is not None:
                _sanitize_contamination(attempt, before, self.secret_scanner, restore_workspace=False)
                persistence_started = True
                return _write_terminal_only(paths, _contamination_record(pre_match), self.secret_scanner)
            _validate_native_config(config_snapshot, attempt.tool_profile)
            _reject_workspace_discovery_paths(before)
            invocation = build_docker_invocation(attempt, evidence_mount=guard_temp)
            run_started = self.monotonic()
            try:
                process = self._invoke(invocation)
                stdout = _coerce_output(getattr(process, "stdout", b""))
                stderr = _coerce_output(getattr(process, "stderr", b""))
                returncode = getattr(process, "returncode", None)
            except BaseException as exc:  # subprocess boundary must become terminal evidence
                process_exception = exc
                cleanup_status, cleanup_error_type = self._force_remove(attempt)
                stdout = _coerce_output(getattr(exc, "stdout", b""))
                stderr = _coerce_output(getattr(exc, "stderr", b""))
                reason = "process_exception"
                if cleanup_status == "unresolved":
                    raise _ContainerCleanupUnresolved("container cleanup did not establish container absence")
            finally:
                run_wall_seconds = self._elapsed(run_started, "run")

            if process_exception is not None:
                reason = "timeout" if isinstance(process_exception, subprocess.TimeoutExpired) else "process_exception"
                if cleanup_status not in {"succeeded", "absence_confirmed"}:
                    raise _ContainerCleanupUnresolved("container cleanup did not establish container absence")
            else:
                if returncode != 0:
                    reason = "process_exit"
                try:
                    run_trace = _parse_run_events(stdout)
                    export_invocation = build_export_invocation(attempt, run_trace.session_id, evidence_mount=guard_temp)
                    export_started = self.monotonic()
                    export_exception: BaseException | None = None
                    try:
                        export_process = self._invoke(export_invocation)
                        captured_export = _coerce_output(getattr(export_process, "stdout", b""))
                        export_stderr = _coerce_output(getattr(export_process, "stderr", b""))
                        export_returncode = getattr(export_process, "returncode", None)
                    except BaseException as exc:
                        export_exception = exc
                        process_exception = exc
                        cleanup_status, cleanup_error_type = self._force_remove(attempt)
                        captured_export = _coerce_output(getattr(exc, "stdout", b""))
                        export_stderr = _coerce_output(getattr(exc, "stderr", b""))
                        if cleanup_status == "unresolved":
                            raise _ContainerCleanupUnresolved("container cleanup did not establish container absence")
                    finally:
                        export_wall_seconds = self._elapsed(export_started, "export")
                    export_file = guard_temp / _EXPORT_FILE_NAME
                    if export_file.exists():
                        if _is_reparse_or_symlink(export_file) or not export_file.is_file():
                            raise EvidenceError("OpenCode export file is not a regular file")
                        exported = export_file.read_bytes()
                        export_transport = "bind_file"
                        if captured_export.strip():
                            reason = "export_stdout_unexpected"
                    else:
                        exported = captured_export
                        export_transport = "captured_stdout"
                    if export_stderr:
                        stderr += export_stderr
                    if export_exception is not None:
                        reason = "export_timeout" if isinstance(export_exception, subprocess.TimeoutExpired) else "export_failure"
                        if cleanup_status not in {"succeeded", "absence_confirmed"}:
                            raise _ContainerCleanupUnresolved("container cleanup did not establish container absence")
                    elif export_returncode != 0:
                        reason = "export_exit"
                    else:
                        parsed = parse_opencode_result(
                            stdout,
                            exported,
                            expected_identity=OpenCodeIdentity(
                                session_id=run_trace.session_id,
                                provider_id=attempt.provider_id,
                                model_id=attempt.model_id,
                                title=attempt.title,
                                version=OPEN_CODE_VERSION,
                                directory="/workspace",
                                agent=attempt.agent,
                            ),
                        )
                        if returncode != 0:
                            reason = "completed"
                except _ContainerCleanupUnresolved:
                    raise
                except BaseException as exc:
                    if reason == "completed":
                        reason = "parse_failure" if isinstance(exc, (OpenCodeParseError, json.JSONDecodeError)) else "export_failure"

            try:
                after = snapshot_workspace(attempt.workspace)
            except BaseException:
                after = None
                reason = "workspace_snapshot_failure"
            guard_file = guard_temp / "guard.jsonl"
            guard_present = False
            guard_path_invalid = False
            if guard_file.exists() or _is_reparse_or_symlink(guard_file):
                if _is_reparse_or_symlink(guard_file) or not guard_file.is_file():
                    guard = b""
                    guard_path_invalid = True
                else:
                    try:
                        guard = guard_file.read_bytes()
                        guard_present = True
                    except OSError:
                        guard = b""
                        guard_path_invalid = True
            else:
                guard = b""
            if guard_path_invalid:
                reason = "guard_evidence_failure"
            elif not guard_present and reason == "completed":
                reason = "missing_guard_evidence"
            if parsed is not None and guard_present:
                try:
                    _validate_guard_evidence(guard or b"", parsed)
                except BaseException:
                    reason = "guard_evidence_failure"
            post_match = _scan_snapshot(self.secret_scanner, after) if after is not None else None
            for root, artifact in ((attempt.data, "data_file"), (attempt.cache, "cache_file"), (attempt.config, "config_file")):
                if post_match is None:
                    post_match = _scan_runtime_tree(self.secret_scanner, root, artifact)
            if post_match is None:
                post_match = _scan_file(self.secret_scanner, "plugin", attempt.plugin_file, plugin_relative)
            if post_match is not None:
                _sanitize_contamination(attempt, before, self.secret_scanner, restore_workspace=True)
                persistence_started = True
                return _write_terminal_only(paths, _contamination_record(post_match), self.secret_scanner)
            if before is not None and after is not None:
                try:
                    audit = audit_workspace_change(before, after, attempt.write_allowlist)
                    patch = audit.authoritative_diff.encode("utf-8")
                except BaseException:
                    reason = "workspace_audit_failure"
                    audit = None
                    patch = None
            elif reason == "completed":
                reason = "missing_terminal_measurement"

            pre_quota_match = _find_secret(
                self.secret_scanner,
                {
                    name: value
                    for name, value in (
                        ("stdout", stdout),
                        ("stderr", stderr),
                        ("export", exported),
                        ("guard", guard),
                        ("patch", patch),
                    )
                    if value is not None
                },
            )
            if pre_quota_match is not None:
                _sanitize_contamination(
                    attempt,
                    before,
                    self.secret_scanner,
                    restore_workspace=before is not None,
                )
                persistence_started = True
                return _write_terminal_only(
                    paths, _contamination_record(pre_quota_match), self.secret_scanner
                )

            quota_evidence = None
            quota_eligible = (
                process_exception is None
                and reason == "process_exit"
                and parsed is None
                and not guard_present
                and not guard_path_invalid
                and audit is not None
                and audit.status == "no_change"
                and not patch
            )
            if quota_eligible:
                quota_evidence = classify_quota_evidence(
                    returncode=returncode,
                    stdout=stdout,
                    stderr=stderr,
                    exported=exported,
                    patch=patch,
                    assistant_valid=parsed is not None,
                    session_patch_valid=(
                        audit is not None
                        and audit.status == "changed"
                        and bool(patch)
                    ),
                )
            if quota_evidence is not None:
                raise QuotaPause(quota_evidence)

            internal_retry_count = (
                sum(event.kind == "retry" for event in parsed.internal_events) if parsed is not None else None
            )
            assistant_message_times = (
                [timing.as_mapping() for timing in parsed.assistant_timings] if parsed is not None else []
            )
            telemetry = {
                "internal_retry_count": internal_retry_count,
                "request_ids": [],
                "request_id_source": "not_exposed_by_opencode_1.18.15",
                "session_created": parsed.session_created if parsed is not None else None,
                "session_updated": parsed.session_updated if parsed is not None else None,
                "session_latency": parsed.session_latency if parsed is not None else None,
                "assistant_message_times": assistant_message_times,
                "controller_run_wall_seconds": run_wall_seconds,
                "controller_export_wall_seconds": export_wall_seconds,
                "run_returncode": returncode,
                "export_returncode": export_returncode,
                "container_cleanup_status": cleanup_status,
                "container_cleanup_error_type": cleanup_error_type,
                "export_transport": export_transport,
            }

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
                    "agent": parsed.agent,
                    "title": parsed.title,
                    "version": parsed.version,
                    "directory": parsed.directory,
                    "steps": len(parsed.steps),
                    "tool_calls": len(parsed.tools),
                    "finish_reasons": list(parsed.finish_reasons),
                    "tokens": parsed.tokens.as_mapping(),
                    "cost": parsed.cost,
                    "final_text_sha256": _digest(parsed.final_text.encode("utf-8")),
                    "final_text_length": len(parsed.final_text.encode("utf-8")),
                    "attempt_count": 1,
                    "retry_count": 0,
                    **telemetry,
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
                    **telemetry,
                }
            before_hash = before.tree_sha256 if before is not None else None
            after_hash = after.tree_sha256 if after is not None else None
            metadata = {
                "logical_key": attempt.logical_key,
                "image": attempt.image,
                "model": OPEN_CODE_FULL_MODEL,
                "agent": attempt.agent,
                "tool_profile": attempt.tool_profile,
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
                "container_name": _container_name(attempt),
                "container_cleanup_status": cleanup_status,
                "container_cleanup_error_type": cleanup_error_type,
                "run_returncode": returncode,
                "export_returncode": export_returncode,
                **telemetry,
            }
            metadata_bytes = _json_bytes(metadata)
            hash_values = {
                name: {"sha256": _digest(value), "length": len(value)}
                for name, value in (("stdout", stdout), ("stderr", stderr), ("export", exported), ("guard", guard), ("config_snapshot", config_snapshot), ("patch", patch))
                if value is not None
            }
            hashes_bytes = _json_bytes(hash_values)
            terminal_bytes = _json_bytes(record)
            launch_evidence = LaunchEvidence.from_outputs(
                signal_id="assistant_result" if parsed is not None else "apparatus",
                returncode=returncode,
                stdout=stdout,
                stderr=stderr,
                exported=exported,
                patch=patch,
                assistant_valid=parsed is not None,
                session_patch_valid=(
                    audit is not None
                    and audit.status == "changed"
                    and bool(patch)
                ),
                logical_id=attempt.logical_key,
                plan_sha256=attempt.plan_sha256 or "0" * 64,
                stage=attempt.stage or "unknown",
                physical_identity=attempt.physical_identity or attempt.logical_key,
            )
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
                _sanitize_contamination(attempt, before, self.secret_scanner, restore_workspace=True)
                persistence_started = True
                return _write_terminal_only(paths, _contamination_record(match), self.secret_scanner)
            persistence_started = True
            _write_clean_artifacts(attempt, paths, artifacts)
            return TerminalResult(record, paths.terminal, parsed, audit, launch_evidence)
        except QuotaPause:
            raise
        except _ContainerCleanupUnresolved:
            preserve_guard_temp = True
            raise
        except BaseException as exc:
            if persistence_started:
                raise
            # No process/parse/audit failure may escape without a durable apparatus row.
            internal_retry_count = (
                sum(event.kind == "retry" for event in parsed.internal_events) if parsed is not None else None
            )
            telemetry = {
                "internal_retry_count": internal_retry_count,
                "request_ids": [],
                "request_id_source": "not_exposed_by_opencode_1.18.15",
                "session_created": parsed.session_created if parsed is not None else None,
                "session_updated": parsed.session_updated if parsed is not None else None,
                "session_latency": parsed.session_latency if parsed is not None else None,
                "assistant_message_times": [timing.as_mapping() for timing in parsed.assistant_timings] if parsed is not None else [],
                "controller_run_wall_seconds": run_wall_seconds,
                "controller_export_wall_seconds": export_wall_seconds,
            }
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
                **telemetry,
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
                metadata=_json_bytes({"logical_key": attempt.logical_key, "terminal_status": "apparatus", "prompt_sha256": _digest(attempt.prompt), "prompt_length": len(attempt.prompt), **telemetry}),
                hashes=_json_bytes({}),
                terminal=_json_bytes(safe_record),
            )
            match = _find_secret(self.secret_scanner, artifacts)
            if match is not None:
                _sanitize_contamination(attempt, before, self.secret_scanner, restore_workspace=before is not None)
                persistence_started = True
                return _write_terminal_only(paths, _contamination_record(match), self.secret_scanner)
            persistence_started = True
            _write_clean_artifacts(attempt, paths, artifacts)
            return TerminalResult(
                safe_record,
                paths.terminal,
                launch_evidence=LaunchEvidence.from_outputs(
                    signal_id="runner_exception",
                    returncode=returncode,
                    stdout=stdout,
                    stderr=stderr,
                    exported=exported,
                    patch=patch,
                    assistant_valid=parsed is not None,
                    session_patch_valid=False,
                    logical_id=attempt.logical_key,
                    plan_sha256=attempt.plan_sha256 or "0" * 64,
                    stage=attempt.stage or "unknown",
                    physical_identity=attempt.physical_identity or attempt.logical_key,
                ),
            )
        finally:
            if guard_temp.exists() and not preserve_guard_temp:
                shutil.rmtree(guard_temp)


__all__ = [
    "DockerInvocation",
    "EvidenceError",
    "ExactValueScanner",
    "LaunchEvidence",
    "OPEN_CODE_BASE_IMAGE",
    "OPEN_CODE_FULL_MODEL",
    "OPEN_CODE_MODEL",
    "OPEN_CODE_OUTPUT_TOKEN_CAP",
    "OPEN_CODE_PROVIDER",
    "OPEN_CODE_TIMEOUT_SECONDS",
    "OPEN_CODE_VERSION",
    "OpenCodeAssistantTiming",
    "OpenCodeAttempt",
    "OpenCodeIdentity",
    "OpenCodeInternalEvent",
    "OpenCodeParseError",
    "OpenCodeResult",
    "OpenCodeRunner",
    "OpenCodeStep",
    "OpenCodeTokens",
    "OpenCodeToolCall",
    "QuotaEvidence",
    "QuotaPause",
    "QuotaPauseEvidence",
    "SecretMatch",
    "TerminalResult",
    "WorkspaceAudit",
    "WorkspaceAuditError",
    "WorkspaceManifestEntry",
    "WorkspaceSnapshot",
    "audit_workspace_change",
    "build_docker_invocation",
    "build_export_invocation",
    "classify_quota_evidence",
    "classify_quota_pause",
    "parse_opencode_result",
    "snapshot_workspace",
]
