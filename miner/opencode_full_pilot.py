"""Offline planner and bounded coordinator for the OpenCode Go full pilot.

The module deliberately keeps planning, preparation, and execution separate.
Planning reads only frozen repository inputs. Preparation creates one fresh
OpenCode runner root per logical key. Execution accepts an injected runner in
tests and uses the real runner only when the explicit ``run-stage`` command is
used. A terminal JSONL ledger is write-once by logical key, so a resumed run
can only consume untouched keys.
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import difflib
from dataclasses import dataclass
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import threading
import time
from types import MappingProxyType, SimpleNamespace
from typing import Any, Callable, Iterable, Mapping, Sequence
import uuid

try:  # pragma: no cover - supports package and direct script imports
    from . import dsh_pipeline, inference, opencode_guard, opencode_runner, prompts, regions, validate, validate_response
    from .pipeline_records import LogicalOutcomeKey
    from .record import REPO
except ImportError:  # pragma: no cover
    import dsh_pipeline  # type: ignore
    import inference  # type: ignore
    import opencode_guard  # type: ignore
    import opencode_runner  # type: ignore
    import prompts  # type: ignore
    import regions  # type: ignore
    import validate  # type: ignore
    import validate_response  # type: ignore
    from pipeline_records import LogicalOutcomeKey  # type: ignore
    from record import REPO  # type: ignore


EXPERIMENT_ID = "opencode-go-full-30-pilot-v1"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CAPSULE_SOURCE_PATH = Path(__file__).resolve().parents[1] / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
CALLABLE_SOURCE_PATH = Path(__file__).resolve().parents[1] / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json"
CAPSULE_SOURCE_SHA256 = "2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e"
CALLABLE_SOURCE_SHA256 = "d9245fc585449b8dd47433efad8da3906b445feeb7c1906f95b5a0b53a1b7ac7"
DEFAULT_IMAGE = (
    "benchme-opencode-go-task2-closure:local@sha256:"
    "ef837abb46d9d71c0468f00c85adfe0cd339a291a6ce8311098823d4a00fea02"
)
OPEN_CODE_IMAGE = DEFAULT_IMAGE
JOBS = 4
ATTEMPTS_PER_KEY = 1
CONTROLLER_RETRIES = 0
QUOTA_PAUSE_EXIT_STATUS = 75
SEMANTIC_ANGLES = tuple(prompts.ANGLES)
CASE_VERSION = "v6"
STAGE_ORDER = (
    "spec_tripwire",
    "spec_remaining",
    "freeze_handoff",
    "downstream_tripwire",
    "downstream_remaining",
    "accounting",
)
_IMAGE_DIGEST = "@sha256:"
_PLUGIN_NAME = "benchme-guard.js"
_CONFIG_NAMES = (".gitignore", "opencode.json")
_LAUNCH_EVIDENCE_FIELDS = frozenset(
    {
        "signal_id",
        "returncode",
        "stdout_length",
        "stdout_sha256",
        "stderr_length",
        "stderr_sha256",
        "export_length",
        "export_sha256",
        "patch_length",
        "patch_sha256",
        "assistant_valid",
        "session_patch_valid",
        "logical_id",
        "plan_sha256",
        "stage",
        "physical_identity",
    }
)
QUOTA_PAUSE_EXIT_STATUS = 75
QuotaPause = opencode_runner.QuotaPause
QuotaPauseEvidence = opencode_runner.QuotaPauseEvidence


class PilotError(RuntimeError):
    """Base class for controller failures that must stop the pilot."""


class StageBarrierError(PilotError):
    """Raised when a later frozen stage is requested before its barrier."""


class StageStopped(PilotError):
    """Raised when safety, apparatus, persistence, or treatment identity fails."""


class PersistenceError(StageStopped):
    """Raised when append-only evidence cannot be trusted."""


def sha256(value: bytes | str) -> str:
    payload = value.encode("utf-8") if isinstance(value, str) else value
    if not isinstance(payload, bytes):
        raise TypeError("sha256 input must be bytes or text")
    return hashlib.sha256(payload).hexdigest()


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _json_line(value: Any) -> bytes:
    return _canonical_json(value) + b"\n"


def _digest_path(path: Path) -> str:
    return sha256(path.read_bytes())


def _repo_relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise ValueError(f"path is outside repository root: {path}") from exc


def _tree_hash(tree: Mapping[str, bytes]) -> str:
    return sha256(b"".join(path.encode("utf-8") + b"\0" + tree[path] for path in sorted(tree)))


def _config_hash(path: Path) -> str:
    rows: list[dict[str, str]] = []
    if not path.is_dir() or {item.name for item in path.iterdir()} != set(_CONFIG_NAMES):
        raise ValueError(f"OpenCode config directory is not the exact frozen pair: {path}")
    for name in _CONFIG_NAMES:
        child = path / name
        if child.is_symlink() or not child.is_file():
            raise ValueError(f"OpenCode config entry is not a regular file: {child}")
        rows.append({"path": name, "sha256": _digest_path(child)})
    return sha256(_canonical_json(rows))


def _require_pinned_image(image: str) -> str:
    if not isinstance(image, str) or not image or _IMAGE_DIGEST not in image:
        raise ValueError("OpenCode image must be supplied with an immutable @sha256 digest")
    digest = image.rsplit(_IMAGE_DIGEST, 1)[1]
    if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
        raise ValueError("OpenCode image digest must be a lowercase SHA-256")
    return image


def _safe_source_path(path: str) -> bool:
    pure = PurePosixPath(path)
    return not (
        pure.is_absolute()
        or ".." in pure.parts
        or dsh_pipeline._is_hidden(path)
        or dsh_pipeline._is_test_path(path)
        or dsh_pipeline._is_credential_path(path)
    )


def _has_valid_terminal_workspace_audit(record: Mapping[str, Any]) -> bool:
    """Return whether terminal tree and authoritative-patch fields are coherent."""

    before_hash = record.get("before_tree_sha256")
    after_hash = record.get("after_tree_sha256")
    patch_hash = record.get("authoritative_patch_sha256")
    patch_length = record.get("authoritative_patch_length")
    valid_tree_hashes = all(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None
        for value in (before_hash, after_hash)
    )
    valid_patch = (
        isinstance(patch_length, int)
        and not isinstance(patch_length, bool)
        and patch_length >= 0
        and (
            (patch_length == 0 and patch_hash is None and before_hash == after_hash)
            or (
                patch_length > 0
                and isinstance(patch_hash, str)
                and re.fullmatch(r"[0-9a-f]{64}", patch_hash) is not None
            )
        )
    )
    return valid_tree_hashes and valid_patch


def _is_resumable_timeout(record: Mapping[str, Any]) -> bool:
    """Return whether a persisted timeout is safe to skip on a later launch.

    A timeout still stops the batch that observed it.  A later controller may
    continue only when the terminal row proves one attempt, successful cleanup,
    and a complete target-only workspace audit.  The timed-out logical key
    remains consumed and is never regenerated.
    """

    return bool(
        record.get("terminal") is True
        and record.get("terminal_status") == "apparatus"
        and record.get("apparatus_status") == "apparatus"
        and record.get("reason") == "timeout"
        and record.get("error_type") == "TimeoutExpired"
        and record.get("run_returncode") is None
        and record.get("export_returncode") is None
        and record.get("container_cleanup_status") in {"succeeded", "absence_confirmed"}
        and record.get("attempt_count") == 1
        and record.get("retry_count") == 0
        and record.get("internal_retry_count") in {None, 0}
        and record.get("structural_status") in {"changed", "no_change"}
        and _has_valid_terminal_workspace_audit(record)
    )


def _is_resumable_parse_failure(record: Mapping[str, Any]) -> bool:
    """Return whether a persisted pre-export parse failure may remain consumed.

    The observing batch still stops. A later invocation may skip only the
    exact fail-closed shape produced when the model process returned cleanly,
    the run stream failed parsing before export, and one audited attempt was
    terminalized. The row is apparatus forever and can never be a candidate.
    """

    return bool(
        record.get("terminal") is True
        and record.get("terminal_status") == "apparatus"
        and record.get("apparatus_status") == "apparatus"
        and record.get("reason") == "parse_failure"
        and record.get("error_type") is None
        and record.get("returncode") == 0
        and record.get("run_returncode") == 0
        and record.get("export_returncode") is None
        and record.get("export_transport") is None
        and record.get("container_cleanup_status") == "not_required"
        and record.get("attempt_count") == 1
        and record.get("retry_count") == 0
        and record.get("internal_retry_count") is None
        and record.get("structural_status") in {"changed", "no_change"}
        and (
            record.get("model_run_repeated") is None
            or record.get("model_run_repeated") is False
        )
        and "candidate_manifest" not in record
        and _has_valid_terminal_workspace_audit(record)
    )


def _audit_parse_failure_session_evidence(
    stdout: bytes,
    guard: bytes,
    write_allowlist: Sequence[str],
) -> str:
    """Revalidate a malformed run stream without treating it as model output."""

    try:
        opencode_runner._parse_run_events(stdout)  # type: ignore[attr-defined]
    except opencode_runner.OpenCodeParseError:
        pass
    else:
        raise PersistenceError("parse-failure source stream is strictly parseable")

    try:
        text = stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PersistenceError("parse-failure run stream is not UTF-8") from exc
    events: list[Mapping[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            raise PersistenceError(
                f"parse-failure run stream line {line_number} is blank"
            )
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PersistenceError(
                f"parse-failure run stream line {line_number} is malformed"
            ) from exc
        if not isinstance(event, Mapping):
            raise PersistenceError(
                f"parse-failure run stream line {line_number} is not an object"
            )
        events.append(event)
    if not events:
        raise PersistenceError("parse-failure run stream is empty")

    session_id: str | None = None
    part_ids: set[str] = set()
    call_ids: set[str] = set()
    tools: list[Any] = []
    completed_tools: list[Any] = []
    for index, event in enumerate(events, 1):
        event_type = event.get("type")
        if event_type not in opencode_runner._EVENT_TYPES:  # type: ignore[attr-defined]
            raise PersistenceError(
                f"parse-failure run event {index} has an unsafe type"
            )
        event_session = event.get("sessionID")
        if not isinstance(event_session, str) or not event_session:
            raise PersistenceError(
                f"parse-failure run event {index} has no session identity"
            )
        if session_id is None:
            session_id = event_session
        elif event_session != session_id:
            raise PersistenceError("parse-failure run stream mixes sessions")
        part = event.get("part")
        if not isinstance(part, Mapping):
            raise PersistenceError(
                f"parse-failure run event {index} has no part object"
            )
        expected_part_type = opencode_runner._EVENT_TYPES[event_type]  # type: ignore[attr-defined]
        if part.get("type") != expected_part_type or part.get("sessionID") != session_id:
            raise PersistenceError(
                f"parse-failure run event {index} has a mismatched part"
            )
        part_id = part.get("id")
        message_id = part.get("messageID")
        if (
            not isinstance(part_id, str)
            or not part_id
            or part_id in part_ids
            or not isinstance(message_id, str)
            or not message_id
        ):
            raise PersistenceError(
                f"parse-failure run event {index} has malformed identities"
            )
        part_ids.add(part_id)
        try:
            if event_type == "tool_use":
                tool = opencode_runner._parse_tool_part(  # type: ignore[attr-defined]
                    part, field=f"parse-failure run event {index}.part"
                )
                if tool.call_id in call_ids or (
                    tool.state != "completed"
                    and not (
                        tool.state == "error"
                        and tool.path is None
                        and tool.relative_path is None
                    )
                ):
                    raise PersistenceError(
                        "parse-failure run stream has duplicate or incomplete tools"
                    )
                call_ids.add(tool.call_id)
                tools.append(tool)
                if tool.state == "completed":
                    completed_tools.append(tool)
            elif event_type == "step_finish":
                opencode_runner._parse_step_finish(  # type: ignore[attr-defined]
                    part, field=f"parse-failure run event {index}.part"
                )
            elif event_type in {"text", "reasoning"}:
                opencode_runner._string(  # type: ignore[attr-defined]
                    part.get("text"), f"parse-failure run event {index}.part.text"
                )
        except opencode_runner.OpenCodeParseError as exc:
            raise PersistenceError(
                f"parse-failure run event {index} has malformed evidence"
            ) from exc
    if session_id is None or not tools or not completed_tools:
        raise PersistenceError("parse-failure run stream has no completed tool calls")

    try:
        guard_text = guard.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PersistenceError("parse-failure guard evidence is not UTF-8") from exc
    guard_rows: list[Mapping[str, Any]] = []
    for line_number, line in enumerate(guard_text.splitlines(), 1):
        if not line.strip():
            raise PersistenceError(
                f"parse-failure guard line {line_number} is blank"
            )
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PersistenceError(
                f"parse-failure guard line {line_number} is malformed"
            ) from exc
        if not isinstance(row, Mapping):
            raise PersistenceError(
                f"parse-failure guard line {line_number} is not an object"
            )
        if row.get("decision") != "allow" or row.get("reason") != "within_contract":
            raise PersistenceError("parse-failure guard evidence is not wholly allowed")
        guard_rows.append(row)
    if not guard_rows:
        raise PersistenceError("parse-failure guard evidence is empty")

    try:
        opencode_runner._validate_guard_evidence(  # type: ignore[attr-defined]
            guard,
            SimpleNamespace(session_id=session_id, tools=tuple(completed_tools)),
        )
    except opencode_runner.EvidenceError as exc:
        raise PersistenceError("parse-failure guard evidence is invalid") from exc
    allowed_writes = set(write_allowlist)
    if any(
        tool.tool == "edit" and tool.relative_path not in allowed_writes
        for tool in completed_tools
    ):
        raise PersistenceError("parse-failure edit escaped the write allowlist")
    return session_id


@dataclass(frozen=True, slots=True)
class FrozenCapsule:
    row_index: int
    capsule_sha: str
    parent_sha: str
    source_files: tuple[str, ...]
    source_row_sha256: str

    def as_mapping(self) -> dict[str, Any]:
        return {
            "row_index": self.row_index,
            "sha": self.capsule_sha,
            "parent": self.parent_sha,
            "source_files": list(self.source_files),
            "source_row_sha256": self.source_row_sha256,
        }


@dataclass(frozen=True, slots=True)
class FrozenCallableIdentity:
    row_index: int
    capsule_sha: str
    parent_sha: str
    source_files: tuple[str, ...]
    code_path_count: int
    alternate_slots: tuple[int, ...] = (1, 2)

    def __post_init__(self) -> None:
        slots = tuple(self.alternate_slots)
        if not slots or slots != tuple(range(1, len(slots) + 1)):
            raise ValueError("alternate slots must be contiguous and start at one")
        object.__setattr__(self, "alternate_slots", slots)

    def as_mapping(self) -> dict[str, Any]:
        return {
            "row_index": self.row_index,
            "capsule_sha": self.capsule_sha,
            "parent_sha": self.parent_sha,
            "source_files": list(self.source_files),
            "code_path_count": self.code_path_count,
            "alternate_slots": list(self.alternate_slots),
        }


@dataclass(frozen=True, slots=True)
class SourceBundle:
    """Controller-side source and prompt inputs for one capsule."""

    capsule_sha: str
    parent_sha: str
    subject: str
    buggy_parent_source: Mapping[str, bytes]
    gold_applied_source: Mapping[str, bytes]
    allowed_write_paths: tuple[str, ...]
    reference_source_diff: str
    spec_regions_text: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.subject, str) or not self.subject.strip():
            raise ValueError("source bundle subject must be nonempty")
        if not isinstance(self.reference_source_diff, str) or not self.reference_source_diff.strip():
            raise ValueError("source bundle reference diff must be nonempty")
        buggy = {str(path): value for path, value in self.buggy_parent_source.items()}
        gold = {str(path): value for path, value in self.gold_applied_source.items()}
        if set(buggy) != set(gold) or any(not isinstance(value, bytes) for value in (*buggy.values(), *gold.values())):
            raise ValueError("source bundle trees must have identical byte-valued paths")
        if any(not _safe_source_path(path) for path in buggy):
            raise ValueError("source bundle contains a forbidden source path")
        touched = tuple(sorted(path for path in buggy if buggy[path] != gold[path]))
        if tuple(sorted(self.allowed_write_paths)) != touched or not touched:
            raise ValueError("source bundle write paths must equal all gold-touched source paths")
        object.__setattr__(self, "buggy_parent_source", MappingProxyType(dict(sorted(buggy.items()))))
        object.__setattr__(self, "gold_applied_source", MappingProxyType(dict(sorted(gold.items()))))
        object.__setattr__(self, "allowed_write_paths", touched)

    @property
    def buggy_tree_sha256(self) -> str:
        return _tree_hash(self.buggy_parent_source)

    @property
    def gold_tree_sha256(self) -> str:
        return _tree_hash(self.gold_applied_source)

    @property
    def reference_diff_sha256(self) -> str:
        return sha256(self.reference_source_diff)


@dataclass(frozen=True, slots=True)
class FreshSpecHandoff:
    path: Path
    file_sha256: str
    plan_sha256: str
    source_order: tuple[str, ...]
    rows: tuple[Mapping[str, Any], ...]

    @property
    def specs(self) -> Mapping[str, str]:
        return MappingProxyType({row["capsule_sha"]: row["spec_text"] for row in self.rows if row.get("spec_text") is not None})


@dataclass(slots=True)
class PreparedCase:
    key: LogicalOutcomeKey
    attempt: opencode_runner.OpenCodeAttempt
    binding: dict[str, Any]
    source_bundle: SourceBundle | None = None

    @property
    def physical_identity(self) -> str:
        return self.binding["physical_identity"]


@dataclass(frozen=True, slots=True)
class FullPilotPlan:
    experiment_id: str
    capsules: tuple[FrozenCapsule, ...]
    callable_identities: tuple[FrozenCallableIdentity, ...]
    logical_keys: tuple[LogicalOutcomeKey, ...]
    semantic_angles: tuple[str, ...]
    counts: Mapping[str, int]
    jobs: Mapping[str, int]
    attempts_per_key: int
    retries: int
    image: str
    capsule_source_path: str
    capsule_source_sha256: str
    callable_source_path: str
    callable_source_sha256: str
    treatment: Mapping[str, Mapping[str, Any]]
    input_hashes: Mapping[str, str]
    tripwire_capsule_shas: tuple[str, ...]
    tripwire_callable_capsule_shas: tuple[str, ...]
    tripwire_downstream_capsule_shas: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "capsules", tuple(self.capsules))
        object.__setattr__(self, "callable_identities", tuple(self.callable_identities))
        object.__setattr__(self, "logical_keys", tuple(self.logical_keys))
        object.__setattr__(self, "semantic_angles", tuple(self.semantic_angles))
        object.__setattr__(self, "counts", MappingProxyType(dict(self.counts)))
        object.__setattr__(self, "jobs", MappingProxyType(dict(self.jobs)))
        object.__setattr__(self, "treatment", MappingProxyType({key: MappingProxyType(dict(value)) for key, value in self.treatment.items()}))
        object.__setattr__(self, "input_hashes", MappingProxyType(dict(self.input_hashes)))
        object.__setattr__(self, "tripwire_downstream_capsule_shas", tuple(self.tripwire_downstream_capsule_shas))

    @property
    def plan_sha256(self) -> str:
        return sha256(self.to_json_bytes())

    @property
    def callable_capsule_shas(self) -> tuple[str, ...]:
        return tuple(row.capsule_sha for row in self.callable_identities)

    @property
    def spec_keys(self) -> tuple[LogicalOutcomeKey, ...]:
        return tuple(key for key in self.logical_keys if key.family == "spec")

    @property
    def alternate_keys(self) -> tuple[LogicalOutcomeKey, ...]:
        return tuple(key for key in self.logical_keys if key.family == "alternate")

    @property
    def semantic_keys(self) -> tuple[LogicalOutcomeKey, ...]:
        return tuple(key for key in self.logical_keys if key.family == "semantic")

    @property
    def historical_spec_texts(self) -> Mapping[str, str]:
        """The OpenCode plan intentionally carries no historical specifications."""

        return MappingProxyType({})

    def to_mapping(self, *, include_plan_hash: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": 1,
            "experiment_id": self.experiment_id,
            "capsule_source_path": self.capsule_source_path,
            "capsule_source_sha256": self.capsule_source_sha256,
            "capsules": [row.as_mapping() for row in self.capsules],
            "callable_source_path": self.callable_source_path,
            "callable_source_sha256": self.callable_source_sha256,
            "callable_identities": [row.as_mapping() for row in self.callable_identities],
            "semantic_angles": list(self.semantic_angles),
            "logical_keys": [key.as_mapping() for key in self.logical_keys],
            "counts": dict(self.counts),
            "jobs": dict(self.jobs),
            "attempts_per_key": self.attempts_per_key,
            "retries": self.retries,
            "image": self.image,
            "treatment": {key: dict(value) for key, value in self.treatment.items()},
            "input_hashes": dict(self.input_hashes),
            "tripwire_capsules": list(self.tripwire_capsule_shas),
            "tripwire_callable_capsules": list(self.tripwire_callable_capsule_shas),
            "barrier": "all_specs_terminal_and_hash_bound_handoff",
            "candidate_bases": {"alternate": "parent", "semantic": "gold"},
            "stage_order": list(STAGE_ORDER),
        }
        if self.tripwire_downstream_capsule_shas:
            payload["tripwire_downstream_capsules"] = list(self.tripwire_downstream_capsule_shas)
        if include_plan_hash:
            payload["plan_sha256"] = self.plan_sha256
        return payload

    def to_json_bytes(self) -> bytes:
        return _canonical_json(self.to_mapping())


def _load_capsules(
    path: Path,
    *,
    expected_sha256: str = CAPSULE_SOURCE_SHA256,
    expected_count: int = 30,
    source_rows_are_json_lines: bool = False,
) -> tuple[FrozenCapsule, ...]:
    if _digest_path(path) != expected_sha256:
        raise ValueError("capsule source hash does not match the frozen source")
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("capsules") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list) or len(rows) != expected_count:
        raise ValueError(f"frozen capsule source must contain exactly {expected_count} rows")
    result: list[FrozenCapsule] = []
    seen: set[str] = set()
    for index, raw in enumerate(rows, 1):
        if not isinstance(raw, Mapping):
            raise ValueError(f"capsule row {index} is not an object")
        capsule_sha = raw.get("sha")
        parent_sha = raw.get("parent")
        source_files = raw.get("source_files")
        if not isinstance(capsule_sha, str) or len(capsule_sha) != 40 or capsule_sha != capsule_sha.lower() or capsule_sha in seen:
            raise ValueError(f"capsule row {index} has a duplicate or malformed SHA")
        if not isinstance(parent_sha, str) or len(parent_sha) != 40 or parent_sha != parent_sha.lower():
            raise ValueError(f"capsule row {index} has a malformed parent SHA")
        if not isinstance(source_files, list) or not source_files or any(not isinstance(item, str) for item in source_files):
            raise ValueError(f"capsule row {index} has no source file list")
        if any(not _safe_source_path(item) for item in source_files):
            raise ValueError(f"capsule row {index} contains a forbidden source path")
        seen.add(capsule_sha)
        canonical_row = inference.canonical_json_bytes(dict(raw))
        if source_rows_are_json_lines:
            canonical_row += b"\n"
        result.append(FrozenCapsule(index, capsule_sha, parent_sha, tuple(source_files), sha256(canonical_row)))
    return tuple(result)


def load_frozen_capsules(
    path: str | Path,
    *,
    expected_sha256: str,
    expected_count: int,
    source_rows_are_json_lines: bool = False,
) -> tuple[FrozenCapsule, ...]:
    """Load a validated frozen capsule source for any approved panel size."""

    if expected_count < 1:
        raise ValueError("expected capsule count must be positive")
    return _load_capsules(
        Path(path),
        expected_sha256=expected_sha256,
        expected_count=expected_count,
        source_rows_are_json_lines=source_rows_are_json_lines,
    )


def _load_callable_identities(path: Path, capsules: tuple[FrozenCapsule, ...]) -> tuple[FrozenCallableIdentity, ...]:
    if _digest_path(path) != CALLABLE_SOURCE_SHA256:
        raise ValueError("callable source hash does not match the frozen historical identity source")
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("specs") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list) or len(rows) != 30:
        raise ValueError("callable source must retain all 30 capsule rows")
    if payload.get("source_sha256") != CAPSULE_SOURCE_SHA256:
        raise ValueError("callable source does not bind the frozen capsule source")
    by_sha = {capsule.capsule_sha: capsule for capsule in capsules}
    identities: list[FrozenCallableIdentity] = []
    for index, raw in enumerate(rows, 1):
        if not isinstance(raw, Mapping) or raw.get("row_index") != index or raw.get("sha") != capsules[index - 1].capsule_sha:
            raise ValueError("callable source order does not match the frozen capsule order")
        if raw.get("alternate_callable") is True:
            if raw.get("alternate_call_count") != 2 or raw.get("code_path_count") != 1:
                raise ValueError("callable source has a non-canonical alternate identity")
            identities.append(FrozenCallableIdentity(index, raw["sha"], by_sha[raw["sha"]].parent_sha, tuple(by_sha[raw["sha"]].source_files), 1))
    if len(identities) != 18:
        raise ValueError(f"frozen callable source must contain exactly 18 identities, got {len(identities)}")
    return tuple(identities)


def _input_hashes(project_root: Path, capsule_path: Path, callable_path: Path, config_spec: Path, config_source: Path, plugin: Path) -> dict[str, str]:
    return {
        "planner": _digest_path(Path(__file__)),
        "runner": _digest_path(project_root / "miner" / "opencode_runner.py"),
        "guard": _digest_path(project_root / "miner" / "opencode_guard.py"),
        "prompts": _digest_path(project_root / "miner" / "prompts.py"),
        "schema": sha256(_canonical_json(validate_response.json_schema_for("spec"))),
        "capsule_source": _digest_path(capsule_path),
        "callable_source": _digest_path(callable_path),
        "config_spec": _config_hash(config_spec),
        "config_source_edit": _config_hash(config_source),
        "plugin": _digest_path(plugin),
    }


def _treatment_descriptors(project_root: Path, hashes: Mapping[str, str], image: str) -> dict[str, dict[str, Any]]:
    common = {
        "provider": opencode_runner.OPEN_CODE_PROVIDER,
        "model": opencode_runner.OPEN_CODE_FULL_MODEL,
        "image": image,
        "image_digest": image.rsplit(_IMAGE_DIGEST, 1)[1],
        "plugin_path": "ops/opencode/benchme-guard.js",
        "plugin_sha256": hashes["plugin"],
        "jobs": JOBS,
        "attempts_per_key": ATTEMPTS_PER_KEY,
        "controller_retries": CONTROLLER_RETRIES,
        "physical_version": CASE_VERSION,
        "max_model_steps": 32,
        "max_response_tokens": opencode_runner.OPEN_CODE_OUTPUT_TOKEN_CAP,
        "wall_timeout_seconds": opencode_runner.OPEN_CODE_TIMEOUT_SECONDS,
        "native_tools": sorted(opencode_runner.OPEN_CODE_NATIVE_TOOLS),
        "candidate_bases": {"alternate": "parent", "semantic": "gold"},
    }
    spec = {
        **common,
        "family": "spec",
        "tool_profile": "none",
        "config_path": "ops/opencode/config-spec",
        "config_sha256": hashes["config_spec"],
        "write_allowlist": [],
        "source_context": "prompt-context-with-empty-source-workspace",
        "schema_sha256": hashes["schema"],
    }
    source_edit = {
        **common,
        "tool_profile": "source_edit",
        "config_path": "ops/opencode/config",
        "config_sha256": hashes["config_source_edit"],
        "write_allowlist_policy": "exact-existing-source-paths-only",
        "source_context": "complete-source-only",
    }
    return {
        "spec": spec,
        "alternate": {**source_edit, "family": "alternate", "source_context": "complete-buggy-parent-source-only"},
        "semantic": {**source_edit, "family": "semantic", "source_context": "complete-gold-applied-source-only"},
    }


def build_full_pilot_plan(
    capsules_path: str | Path = CAPSULE_SOURCE_PATH,
    callable_source_path: str | Path = CALLABLE_SOURCE_PATH,
    *,
    image: str = DEFAULT_IMAGE,
) -> FullPilotPlan:
    image = _require_pinned_image(image)
    capsule_path = Path(capsules_path)
    callable_path = Path(callable_source_path)
    capsules = _load_capsules(capsule_path)
    callable_identities = _load_callable_identities(callable_path, capsules)
    project_root = capsule_path.resolve().parents[2]
    config_spec = project_root / "ops" / "opencode" / "config-spec"
    config_source = project_root / "ops" / "opencode" / "config"
    plugin = project_root / "ops" / "opencode" / _PLUGIN_NAME
    hashes = _input_hashes(project_root, capsule_path, callable_path, config_spec, config_source, plugin)
    treatments = _treatment_descriptors(project_root, hashes, image)
    source_order = tuple(row.capsule_sha for row in capsules)
    callable_order = tuple(row.capsule_sha for row in callable_identities)
    spec_keys = tuple(LogicalOutcomeKey(EXPERIMENT_ID, sha, "spec", 1) for sha in source_order)
    alternate_keys = tuple(
        LogicalOutcomeKey(EXPERIMENT_ID, identity.capsule_sha, "alternate", sample)
        for identity in callable_identities
        for sample in (1, 2)
    )
    semantic_keys = tuple(
        LogicalOutcomeKey(EXPERIMENT_ID, sha, "semantic", sample)
        for sha in source_order
        for sample in range(1, len(SEMANTIC_ANGLES) + 1)
    )
    logical_keys = spec_keys + alternate_keys + semantic_keys
    if len(logical_keys) != 186 or len(set(logical_keys)) != 186:
        raise ValueError("frozen logical key plan is not exactly 186 unique rows")
    return FullPilotPlan(
        experiment_id=EXPERIMENT_ID,
        capsules=capsules,
        callable_identities=callable_identities,
        logical_keys=logical_keys,
        semantic_angles=SEMANTIC_ANGLES,
        counts={"spec": 30, "alternate": 36, "semantic": 120, "total": 186},
        jobs={"spec": JOBS, "alternate": JOBS, "semantic": JOBS},
        attempts_per_key=ATTEMPTS_PER_KEY,
        retries=CONTROLLER_RETRIES,
        image=image,
        capsule_source_path=_repo_relative(capsule_path, project_root),
        capsule_source_sha256=hashes["capsule_source"],
        callable_source_path=_repo_relative(callable_path, project_root),
        callable_source_sha256=hashes["callable_source"],
        treatment=treatments,
        input_hashes=hashes,
        tripwire_capsule_shas=source_order[:3],
        tripwire_callable_capsule_shas=callable_order[:3],
    )


def _case_id(key: LogicalOutcomeKey) -> str:
    return f"{key.experiment_id}:{key.capsule_sha}:{key.family}:{key.sample_index}"


def _key_from_id(value: str) -> LogicalOutcomeKey:
    parts = value.split(":")
    if len(parts) != 4:
        raise ValueError("logical key identity is malformed")
    return LogicalOutcomeKey(parts[0], parts[1], parts[2], int(parts[3]))


def _write_exclusive(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    created = False
    try:
        with temporary.open("xb") as handle:
            created = True
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        # A hard-link publish is atomic and remains exclusive: it cannot
        # replace a file another controller already published.
        os.link(temporary, path)
    finally:
        if created:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


def _rewrite_jsonl_atomically(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    created = False
    try:
        with temporary.open("xb") as handle:
            created = True
            for row in rows:
                handle.write(_json_line(row))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if created:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


@contextmanager
def _initialization_lock(root: Path):
    """Serialize plan/run initialization across controllers and processes."""

    lock_path = root / ".initialization.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.01)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:  # pragma: no cover - exercised on POSIX workers
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            raise PersistenceError(f"blank ledger line {line_number}")
        value = json.loads(line)
        if not isinstance(value, dict):
            raise PersistenceError(f"ledger line {line_number} is not an object")
        rows.append(value)
    return rows


def _read_candidate_manifest(path: Path) -> tuple[list[dict[str, Any]], bool]:
    """Read candidate rows and identify only a malformed final JSONL record."""

    if not path.exists():
        return [], False
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PersistenceError("candidate manifest is unreadable") from exc
    rows: list[dict[str, Any]] = []
    lines = text.splitlines()
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            raise PersistenceError(f"blank candidate manifest line {line_number}")
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            if line_number == len(lines):
                return rows, True
            raise PersistenceError("candidate manifest contains malformed interior JSON") from exc
        if not isinstance(value, dict):
            if line_number == len(lines):
                return rows, True
            raise PersistenceError("candidate manifest interior row is not an object")
        if line_number == len(lines):
            try:
                LogicalOutcomeKey.from_mapping(value)
            except (TypeError, ValueError):
                return rows, True
        rows.append(value)
    return rows, False


def _auth_string_values(value: Any) -> tuple[str, ...]:
    values: list[str] = []
    credential_fields = {"access", "bearer", "credential", "key", "password", "refresh", "secret", "token"}

    def visit(item: Any, *, credential_context: bool = False) -> None:
        if isinstance(item, str) and item and credential_context:
            values.append(item)
        elif isinstance(item, Mapping):
            for field, child in item.items():
                normalized = re.sub(r"[^a-z0-9]+", "_", str(field).casefold()).strip("_")
                is_credential = bool(set(normalized.split("_")) & credential_fields)
                visit(child, credential_context=is_credential)
        elif isinstance(item, list):
            for child in item:
                visit(child, credential_context=credential_context)
    visit(value)
    return tuple(dict.fromkeys(values))


def auth_string_values(auth_json: str) -> tuple[str, ...]:
    if not isinstance(auth_json, str):
        raise TypeError("auth JSON must be a string")
    values = _auth_string_values(json.loads(auth_json))
    if not values:
        raise ValueError("auth JSON contains no recognized credential values to scan")
    return values


def _git_bytes(repo: Path, revision: str, path: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), "show", f"{revision}:{path}"],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        raise StageStopped(f"git source read failed for {revision[:12]}:{path}")
    return result.stdout


def _git_text(repo: Path, revision: str, path: str) -> str:
    try:
        return _git_bytes(repo, revision, path).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StageStopped(f"git source is not UTF-8: {revision[:12]}:{path}") from exc


def _git_subject(repo: Path, revision: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), "show", "-s", "--format=%s", revision],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise StageStopped(f"git subject read failed for {revision[:12]}")
    return result.stdout.strip()


def _git_source_paths(repo: Path, revision: str, source_roots: Sequence[str]) -> tuple[str, ...]:
    roots = tuple(sorted(set(source_roots)))
    if not roots or any(PurePosixPath(root).parts != (root,) or not _safe_source_path(root) for root in roots):
        raise StageStopped("frozen source roots are invalid")
    result = subprocess.run(
        ["git", "-C", str(repo), "ls-tree", "-r", "-z", revision],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        raise StageStopped(f"git tree read failed for {revision[:12]}")
    paths: list[str] = []
    for raw_entry in result.stdout.split(b"\0"):
        if not raw_entry:
            continue
        metadata, raw_path = raw_entry.split(b"\t", 1)
        mode, _kind, _object_id = metadata.split()
        path = raw_path.decode("utf-8")
        if (
            mode in {b"100644", b"100755"}
            and _safe_source_path(path)
            and PurePosixPath(path).parts[0] in roots
        ):
            paths.append(path)
    if not paths:
        raise StageStopped(f"git parent {revision[:12]} has no safe source files")
    return tuple(sorted(paths))


def _git_changed_added_lines(repo: Path, parent: str, child: str, path: str) -> list[int]:
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--unified=0", parent, child, "--", path],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise StageStopped(f"git diff failed for {child[:12]}:{path}")
    lines: list[int] = []
    current: int | None = None
    for raw in result.stdout.splitlines():
        if raw.startswith("@@"):
            try:
                current = int(raw.split("+")[1].split(",", 1)[0].split()[0])
            except (IndexError, ValueError):
                current = None
            continue
        if current is None:
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            lines.append(current)
            current += 1
        elif raw.startswith(" "):
            current += 1
    return lines


def _reference_diff(before: Mapping[str, bytes], after: Mapping[str, bytes], paths: Iterable[str]) -> str:
    parts: list[str] = []
    for path in sorted(paths):
        try:
            old = before[path].decode("utf-8").splitlines(keepends=True)
            new = after[path].decode("utf-8").splitlines(keepends=True)
        except UnicodeDecodeError as exc:
            raise StageStopped(f"source file is not UTF-8: {path}") from exc
        parts.append(f"diff --git a/{path} b/{path}\n")
        parts.extend(difflib.unified_diff(old, new, fromfile=f"a/{path}", tofile=f"b/{path}", n=3))
    result = "".join(parts)
    if not result:
        raise StageStopped("source reference diff is empty")
    return result


def _render_spec_regions(repo: Path, capsule: FrozenCapsule, source: Mapping[str, bytes], code_paths: Sequence[str]) -> str:
    chunks: list[str] = []
    for path in code_paths:
        raw = source.get(path)
        if raw is None:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise StageStopped(f"spec source is not UTF-8: {path}") from exc
        changed = _git_changed_added_lines(repo, capsule.parent_sha, capsule.capsule_sha, path)
        enclosing = regions.enclosing_regions(text, changed)
        if not enclosing:
            continue
        rendered = regions.render_region(text, enclosing, changed=changed)
        chunks.append(f"### FILE: {path}\n{rendered}" if len(code_paths) > 1 else rendered)
    return "\n".join(chunks)


def _default_source_loader(repo: Path) -> Callable[[FrozenCapsule], SourceBundle]:
    def load(capsule: FrozenCapsule) -> SourceBundle:
        source_roots = tuple(sorted({PurePosixPath(path).parts[0] for path in capsule.source_files}))
        parent_paths = _git_source_paths(repo, capsule.parent_sha, source_roots)
        buggy = {path: _git_bytes(repo, capsule.parent_sha, path) for path in parent_paths}
        _tests, listed_code_paths = validate.split_paths(capsule.source_files)
        code_paths = tuple(path for path in listed_code_paths if path in buggy)
        if not code_paths:
            raise StageStopped(f"capsule {capsule.capsule_sha} has no source-only changed path")
        gold = dict(buggy)
        for path in code_paths:
            gold[path] = _git_bytes(repo, capsule.capsule_sha, path)
        reference = _reference_diff(buggy, gold, code_paths)
        return SourceBundle(
            capsule_sha=capsule.capsule_sha,
            parent_sha=capsule.parent_sha,
            subject=_git_subject(repo, capsule.capsule_sha),
            buggy_parent_source=buggy,
            gold_applied_source=gold,
            allowed_write_paths=code_paths,
            reference_source_diff=reference,
            spec_regions_text=_render_spec_regions(repo, capsule, buggy, code_paths),
        )

    return load


def _empty_workspace_tree_sha256() -> str:
    return sha256(b"")


def _copy_frozen_inputs(config_source: Path, plugin_source: Path, case_root: Path) -> tuple[Path, Path, Path, Path, Path, Path]:
    if case_root.exists():
        raise FileExistsError(f"physical case root already exists: {case_root}")
    case_root.parent.mkdir(parents=True, exist_ok=True)
    case_root.mkdir()
    workspace = case_root / "workspace"
    config = case_root / "config"
    data = case_root / "data"
    cache = case_root / "cache"
    evidence = case_root / "evidence"
    plugin = case_root / _PLUGIN_NAME
    for directory in (workspace, config, data, cache, evidence):
        directory.mkdir()
    for name in _CONFIG_NAMES:
        source = config_source / name
        if source.is_symlink() or not source.is_file():
            raise StageStopped(f"frozen config input is not a regular file: {source}")
        shutil.copyfile(source, config / name)
    if plugin_source.is_symlink() or not plugin_source.is_file():
        raise StageStopped("approved guard plugin is not a regular file")
    shutil.copyfile(plugin_source, plugin)
    return workspace, config, data, cache, evidence, plugin


def _validate_case_layout(case_root: Path) -> tuple[Path, Path, Path, Path, Path, Path]:
    required = {
        "workspace": case_root / "workspace",
        "config": case_root / "config",
        "data": case_root / "data",
        "cache": case_root / "cache",
        "evidence": case_root / "evidence",
        _PLUGIN_NAME: case_root / _PLUGIN_NAME,
    }
    if not case_root.is_dir() or {child.name for child in case_root.iterdir()} != set(required):
        raise PersistenceError(f"physical case root layout is not exact: {case_root}")
    for name, path in required.items():
        if path.is_symlink() or (path.is_dir() is False and name != _PLUGIN_NAME) or (name == _PLUGIN_NAME and not path.is_file()):
            raise PersistenceError(f"physical case root entry is not regular: {path}")
    return tuple(required[name] for name in ("workspace", "config", "data", "cache", "evidence", _PLUGIN_NAME))  # type: ignore[return-value]


def _accepted_spec(text: Any, source_bundle: SourceBundle) -> tuple[str | None, str, tuple[str, ...]]:
    if not isinstance(text, str):
        return None, "unparseable", ()
    validation = validate_response.validate(text, "spec")
    if not validation.ok or not isinstance(validation.data, dict) or set(validation.data) != {"spec", "unclear"}:
        return None, validation.reason or "schema_invalid", ()
    data = validation.data
    spec_text = data.get("spec")
    if data.get("unclear") is not False:
        return None, "unclear", ()
    try:
        leaks = tuple(
            qwen_leaks(spec_text, source_bundle)
        )
    except Exception:
        return None, "leakage_unparseable", ()
    if leaks:
        return None, "leaked", leaks
    return spec_text, "accepted", ()


def qwen_leaks(spec_text: str, source_bundle: SourceBundle) -> list[str]:
    """Apply the existing v2 source-aware leakage lint without Qwen transport."""

    try:
        from . import qwen_spec_context  # type: ignore
    except ImportError:  # pragma: no cover
        import qwen_spec_context  # type: ignore
    return qwen_spec_context.spec_leaks_v2_from_sources(
        spec_text,
        source_bundle.buggy_parent_source,
        source_bundle.gold_applied_source,
    )


def _spec_prompt(bundle: SourceBundle) -> str:
    regions_text = bundle.spec_regions_text
    if regions_text is None:
        regions_text = "\n".join(
            f"### FILE: {path}\n{bundle.buggy_parent_source[path].decode('utf-8')}"
            for path in bundle.allowed_write_paths
        )
    return prompts.build_spec_prompt(bundle.subject, bundle.reference_source_diff, regions_text)


class PilotController:
    """Own stage barriers, case preparation, terminal persistence, and resume."""

    def __init__(
        self,
        plan: FullPilotPlan,
        root: str | Path,
        *,
        repo: str | Path = REPO,
        project_root: str | Path = PROJECT_ROOT,
        auth_file: str | Path | None = None,
        auth_json: str | None = None,
        runner: Any | None = None,
        source_loader: Callable[[FrozenCapsule], SourceBundle] | None = None,
    ):
        self.plan = plan
        self.root = Path(root)
        self.repo = Path(repo).resolve()
        self.project_root = Path(project_root).resolve()
        if source_loader is None and not self.repo.is_dir():
            raise FileNotFoundError(f"source repository is missing: {self.repo}")
        self.auth_file = Path(auth_file).resolve() if auth_file is not None else None
        if self.auth_file is None and auth_json is not None:
            raise ValueError("auth_json requires an external auth_file path")
        if self.auth_file is not None and (self.auth_file.is_symlink() or not self.auth_file.is_file()):
            raise FileNotFoundError(f"external auth file is not a regular file: {self.auth_file}")
        self.auth_json = auth_json if auth_json is not None else (self.auth_file.read_text(encoding="utf-8") if self.auth_file is not None else None)
        self.auth_values = auth_string_values(self.auth_json) if self.auth_json is not None else ()
        self.secret_scanner = opencode_runner.ExactValueScanner(lambda: self.auth_values)
        self.runner = runner
        self.source_loader = source_loader or _default_source_loader(self.repo)
        self._lock = threading.RLock()
        self._candidate_lock = threading.Lock()
        self._ledger_lock = threading.Lock()
        self._cases: dict[str, PreparedCase] = {}
        self._handoff: FreshSpecHandoff | None = None
        self.root.mkdir(parents=True, exist_ok=True)
        self._plan_path = self.root / "plan.json"
        encoded_plan = _json_line(self.plan.to_mapping(include_plan_hash=True))
        with _initialization_lock(self.root):
            if self._plan_path.exists():
                if self._plan_path.read_bytes() != encoded_plan:
                    raise PersistenceError("existing plan JSON does not match the frozen plan hash")
            else:
                try:
                    _write_exclusive(self._plan_path, encoded_plan)
                except FileExistsError:
                    if self._plan_path.read_bytes() != encoded_plan:
                        raise PersistenceError("concurrent plan initialization produced a different frozen plan")
            self._physical_run_id = self._load_or_create_physical_run()
            self._reconcile_candidate_manifest()

    @property
    def ledger_path(self) -> Path:
        return self.root / "records.jsonl"

    @property
    def handoff_path(self) -> Path:
        return self.root / "fresh-spec-handoff.json"

    @property
    def candidate_manifest_path(self) -> Path:
        return self.root / "candidates.jsonl"

    @property
    def imported_outcomes_path(self) -> Path:
        return self.root / "imported-outcomes.jsonl"

    @property
    def launch_attempts_path(self) -> Path:
        return self.root / "launch-attempts.jsonl"

    @property
    def physical_runs_path(self) -> Path:
        return self.root / "physical-runs.jsonl"

    def _append_physical_run(self, physical_run_id: str) -> None:
        row = {
            "physical_run_id": physical_run_id,
            "plan_sha256": self.plan.plan_sha256,
        }
        try:
            with self.physical_runs_path.open("ab") as handle:
                handle.write(_json_line(row))
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise PersistenceError("physical run identity persistence failed") from exc

    def _load_or_create_physical_run(self) -> str:
        def validated_last(rows: Sequence[Mapping[str, Any]]) -> str | None:
            if not rows:
                return None
            for row in rows:
                physical_run_id = row.get("physical_run_id")
                if (
                    row.get("plan_sha256") != self.plan.plan_sha256
                    or not isinstance(physical_run_id, str)
                    or re.fullmatch(r"run-[0-9a-f]{32}", physical_run_id) is None
                ):
                    raise PersistenceError("physical run identity is not bound to the frozen plan")
            return str(rows[-1]["physical_run_id"])

        with self._ledger_lock:
            existing = validated_last(_read_jsonl(self.physical_runs_path))
            if existing is not None:
                return existing
            physical_run_id = f"run-{uuid.uuid4().hex}"
            encoded = _json_line(
                {"physical_run_id": physical_run_id, "plan_sha256": self.plan.plan_sha256}
            )
            try:
                _write_exclusive(self.physical_runs_path, encoded)
                return physical_run_id
            except FileExistsError:
                concurrent = validated_last(_read_jsonl(self.physical_runs_path))
                if concurrent is None:
                    raise PersistenceError("concurrent physical run initialization left no identity")
                return concurrent

    def _new_physical_run(self) -> str:
        physical_run_id = f"run-{uuid.uuid4().hex}"
        with self._ledger_lock:
            self._append_physical_run(physical_run_id)
        self._physical_run_id = physical_run_id
        return physical_run_id

    def import_clean_spec_outcomes(
        self,
        source_root: str | Path,
        capsule_shas: Sequence[str],
    ) -> tuple[dict[str, Any], ...]:
        """Import clean specification outcomes across an apparatus-only amendment.

        This never invokes the model. Static treatment bindings must be equal;
        only planner/controller/runner hashes and the physical version may differ.
        """

        source = Path(source_root).resolve()
        source_plan_path = source / "plan.json"
        source_records_path = source / "records.jsonl"
        if source.is_symlink() or not source.is_dir():
            raise PersistenceError("import source root is not a regular directory")
        try:
            source_plan = json.loads(source_plan_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PersistenceError("import source plan is unreadable") from exc
        if not isinstance(source_plan, Mapping):
            raise PersistenceError("import source plan is malformed")
        source_rows = _read_jsonl(source_records_path)
        source_plan_sha = source_plan.get("plan_sha256")
        if not isinstance(source_plan_sha, str) or re.fullmatch(r"[0-9a-f]{64}", source_plan_sha) is None:
            raise PersistenceError("import source plan hash is malformed")

        current_plan = self.plan.to_mapping(include_plan_hash=True)
        if source_plan.get("capsule_source_sha256") != current_plan.get("capsule_source_sha256") or source_plan.get(
            "callable_source_sha256"
        ) != current_plan.get("callable_source_sha256"):
            raise PersistenceError("import source uses a different frozen panel")
        source_treatment = json.loads(json.dumps(source_plan.get("treatment")))
        current_treatment = json.loads(json.dumps(current_plan.get("treatment")))
        for treatment in (source_treatment, current_treatment):
            if not isinstance(treatment, dict):
                raise PersistenceError("import treatment descriptor is malformed")
            for descriptor in treatment.values():
                if isinstance(descriptor, dict):
                    descriptor.pop("physical_version", None)
        if source_treatment != current_treatment:
            raise PersistenceError("import source treatment differs from the amended treatment")
        source_hashes = source_plan.get("input_hashes")
        current_hashes = current_plan.get("input_hashes")
        if not isinstance(source_hashes, Mapping) or not isinstance(current_hashes, Mapping):
            raise PersistenceError("import plan input hashes are malformed")
        for field, value in current_hashes.items():
            if field not in {"planner", "controller", "runner"} and source_hashes.get(field) != value:
                raise PersistenceError(f"import source changed frozen input {field}")

        source_by_key: dict[LogicalOutcomeKey, dict[str, Any]] = {}
        for row in source_rows:
            key = LogicalOutcomeKey.from_mapping(row)
            if key in source_by_key:
                raise PersistenceError("import source contains duplicate logical outcomes")
            source_by_key[key] = row

        imported: list[dict[str, Any]] = []
        for capsule_sha in capsule_shas:
            key = LogicalOutcomeKey(self.plan.experiment_id, capsule_sha, "spec", 1)
            if key not in self.plan.spec_keys or key in self._record_map():
                raise PersistenceError(f"import target key is unavailable: {_case_id(key)}")
            source_row = source_by_key.get(key)
            if source_row is None:
                raise PersistenceError(f"import source has no outcome: {_case_id(key)}")
            clean_completed = (
                source_row.get("terminal_status") == "completed"
                and isinstance(source_row.get("accepted_spec"), str)
                and bool(source_row.get("accepted_spec", "").strip())
            )
            clean_unusable = (
                source_row.get("terminal_status") == "spec_unusable"
                and source_row.get("structural_status") == "unusable_spec"
                and "accepted_spec" not in source_row
            )
            if not (
                source_row.get("plan_sha256") == source_plan_sha
                and source_row.get("terminal") is True
                and source_row.get("apparatus_status") == "clean"
                and (clean_completed or clean_unusable)
            ):
                raise PersistenceError(f"import source outcome is not a clean specification: {_case_id(key)}")
            case = self.prepare_case(key)
            if case is None:
                raise PersistenceError(f"import target case was unexpectedly terminal: {_case_id(key)}")
            source_binding = source_row.get("bindings")
            if not isinstance(source_binding, Mapping):
                raise PersistenceError("import source binding is malformed")
            source_normalized = json.loads(json.dumps(dict(source_binding)))
            target_normalized = json.loads(json.dumps(dict(case.binding)))
            for binding in (source_normalized, target_normalized):
                for field in ("physical_identity", "physical_version", "physical_root", "physical_run_id"):
                    binding.pop(field, None)
            if source_normalized != target_normalized:
                differing = sorted(
                    field
                    for field in set(source_normalized) | set(target_normalized)
                    if source_normalized.get(field) != target_normalized.get(field)
                )
                raise PersistenceError(
                    f"import source binding differs from current treatment in {differing}: {_case_id(key)}"
                )

            relative_source = source_binding.get("physical_root")
            if not isinstance(relative_source, str):
                raise PersistenceError("import source physical root is malformed")
            source_case = (source / relative_source).resolve()
            try:
                source_case.relative_to(source)
            except ValueError as exc:
                raise PersistenceError("import source physical root escapes its run root") from exc
            if source_case.is_symlink() or not source_case.is_dir():
                raise PersistenceError("import source physical root is unavailable")
            for path in source_case.rglob("*"):
                if opencode_runner._is_reparse_or_symlink(path):  # type: ignore[attr-defined]
                    raise PersistenceError("import source contains a symlink or reparse point")
            if (
                opencode_runner.snapshot_workspace(source_case / "workspace").file_map()
                != opencode_runner.snapshot_workspace(case.attempt.workspace).file_map()
                or _config_hash(source_case / "config") != _config_hash(case.attempt.config)
                or _digest_path(source_case / _PLUGIN_NAME) != _digest_path(case.attempt.plugin_file)
            ):
                raise PersistenceError("import source static case inputs are not treatment-equivalent")

            target_evidence = case.attempt.case_root / "evidence"
            if any(target_evidence.iterdir()):
                raise PersistenceError("import target evidence directory is not empty")
            shutil.copytree(source_case / "evidence", target_evidence, dirs_exist_ok=True)
            for name in ("raw", "audit"):
                shutil.copytree(source_case / name, case.attempt.case_root / name)
            for name in ("terminal.json", "metadata.json", "hashes.json", "authoritative.patch"):
                shutil.copy2(source_case / name, case.attempt.case_root / name)
            for path in case.attempt.case_root.rglob("*"):
                if path.is_file() and self.secret_scanner.scan(
                    path.relative_to(case.attempt.case_root).as_posix(), path.read_bytes()
                ) is not None:
                    raise PersistenceError("imported outcome contains credential material")

            transformed = dict(source_row)
            transformed["plan_sha256"] = self.plan.plan_sha256
            transformed["bindings"] = dict(case.binding)
            transformed["model_run_repeated"] = False
            transformed["imported_outcome"] = {
                "source_plan_sha256": source_plan_sha,
                "source_record_sha256": sha256(_json_line(source_row)),
                "source_physical_identity": source_binding.get("physical_identity"),
                "target_physical_identity": case.physical_identity,
                "amendment": "apparatus-only runner and physical-version change",
            }
            self._mark_attempted(case)
            self._append_record(transformed)
            manifest = {
                **key.as_mapping(),
                "plan_sha256": self.plan.plan_sha256,
                **transformed["imported_outcome"],
                "target_record_sha256": sha256(_json_line(transformed)),
            }
            with self.imported_outcomes_path.open("ab") as handle:
                handle.write(_json_line(manifest))
                handle.flush()
                os.fsync(handle.fileno())
            imported.append(transformed)
        return tuple(imported)

    def import_downstream_outcomes(
        self,
        source_root: str | Path,
        keys: Sequence[LogicalOutcomeKey],
    ) -> tuple[dict[str, Any], ...]:
        """Import frozen downstream model outcomes after offline evidence repair.

        The source model session is never invoked again. Clean rows, the exact
        ``guard_evidence_failure`` shape, narrowly audited terminal timeouts,
        and narrowly audited pre-export parse failures are reparsed from
        immutable run, guard, workspace, and patch artifacts under the current
        runner. Completed rows additionally require export.
        """

        source = Path(source_root).resolve()
        if source.is_symlink() or not source.is_dir():
            raise PersistenceError("import source root is not a regular directory")
        try:
            source_plan = json.loads((source / "plan.json").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PersistenceError("import source plan is unreadable") from exc
        if not isinstance(source_plan, Mapping):
            raise PersistenceError("import source plan is malformed")
        source_plan_sha = source_plan.get("plan_sha256")
        if not isinstance(source_plan_sha, str) or re.fullmatch(r"[0-9a-f]{64}", source_plan_sha) is None:
            raise PersistenceError("import source plan hash is malformed")

        current_plan = self.plan.to_mapping(include_plan_hash=True)
        if source_plan.get("capsule_source_sha256") != current_plan.get("capsule_source_sha256") or source_plan.get(
            "callable_source_sha256"
        ) != current_plan.get("callable_source_sha256"):
            raise PersistenceError("import source uses a different frozen panel")
        source_treatment = json.loads(json.dumps(source_plan.get("treatment")))
        current_treatment = json.loads(json.dumps(current_plan.get("treatment")))
        for treatment in (source_treatment, current_treatment):
            if not isinstance(treatment, dict):
                raise PersistenceError("import treatment descriptor is malformed")
            for descriptor in treatment.values():
                if isinstance(descriptor, dict):
                    descriptor.pop("physical_version", None)
        if source_treatment != current_treatment:
            raise PersistenceError("import source treatment differs from the amended treatment")
        source_hashes = source_plan.get("input_hashes")
        current_hashes = current_plan.get("input_hashes")
        if not isinstance(source_hashes, Mapping) or not isinstance(current_hashes, Mapping):
            raise PersistenceError("import plan input hashes are malformed")
        for field, value in current_hashes.items():
            if field not in {"planner", "controller", "runner"} and source_hashes.get(field) != value:
                raise PersistenceError(f"import source changed frozen input {field}")

        source_by_key: dict[LogicalOutcomeKey, dict[str, Any]] = {}
        for row in _read_jsonl(source / "records.jsonl"):
            key = LogicalOutcomeKey.from_mapping(row)
            if key in source_by_key:
                raise PersistenceError("import source contains duplicate logical outcomes")
            source_by_key[key] = row

        self._reconcile_candidate_manifest()
        requested_keys = tuple(keys)
        if len(set(requested_keys)) != len(requested_keys):
            raise PersistenceError("import request contains duplicate logical outcomes")
        target_records = self._record_map()
        for key in requested_keys:
            if key.family not in {"alternate", "semantic"} or key not in self.plan.logical_keys:
                raise PersistenceError(f"import target is not a downstream plan key: {_case_id(key)}")
            if key in target_records:
                raise PersistenceError(f"import target key is unavailable: {_case_id(key)}")
            source_row = source_by_key.get(key)
            if (
                source_row is None
                or source_row.get("plan_sha256") != source_plan_sha
                or source_row.get("terminal") is not True
            ):
                raise PersistenceError(f"import source has no bound terminal outcome: {_case_id(key)}")

        plan_positions = {key: index for index, key in enumerate(self.plan.logical_keys)}
        source_candidate_keys = tuple(
            key
            for key in self.plan.logical_keys
            if key.family in {"alternate", "semantic"}
            and key in source_by_key
            and source_by_key[key].get("plan_sha256") == source_plan_sha
            and source_by_key[key].get("terminal") is True
            and source_by_key[key].get("terminal_status") == "completed"
            and source_by_key[key].get("apparatus_status") == "clean"
            and (
                isinstance(source_by_key[key].get("candidate_manifest"), Mapping)
                or (
                    source_by_key[key].get("structural_status") == "changed"
                    and isinstance(source_by_key[key].get("authoritative_patch_length"), int)
                    and source_by_key[key]["authoritative_patch_length"] > 0
                )
            )
        )
        source_candidate_set = set(source_candidate_keys)
        prospective_candidate_keys = {
            key
            for key, record in target_records.items()
            if isinstance(record.get("candidate_manifest"), Mapping)
        } | (set(requested_keys) & source_candidate_set)
        if prospective_candidate_keys:
            final_position = max(plan_positions[key] for key in prospective_candidate_keys)
            required_prefix = {
                key for key in source_candidate_keys if plan_positions[key] <= final_position
            }
            if not required_prefix.issubset(prospective_candidate_keys):
                raise PersistenceError(
                    "candidate imports are not an exact canonical source prefix"
                )

        ordered_keys = tuple(sorted(requested_keys, key=plan_positions.__getitem__))
        imported: list[dict[str, Any]] = []
        for key in ordered_keys:
            source_row = source_by_key[key]
            source_clean = (
                source_row.get("terminal_status") == "completed"
                and source_row.get("apparatus_status") == "clean"
            )
            source_recoverable = (
                source_row.get("terminal_status") == "apparatus"
                and source_row.get("apparatus_status") == "apparatus"
                and source_row.get("reason") == "guard_evidence_failure"
            )
            source_timeout = _is_resumable_timeout(source_row)
            source_parse_failure = _is_resumable_parse_failure(source_row)
            source_preserved_apparatus = source_timeout or source_parse_failure
            if not (
                source_clean
                or source_recoverable
                or source_preserved_apparatus
            ):
                raise PersistenceError(
                    "import source outcome is not clean, guard-recoverable, "
                    f"or narrowly audited apparatus: {_case_id(key)}"
                )
            clean_transport = (
                source_row.get("run_returncode") == 0
                and source_row.get("export_returncode") == 0
                and source_row.get("container_cleanup_status")
                in {"not_required", "succeeded", "absence_confirmed"}
            )
            if not source_preserved_apparatus and not clean_transport:
                raise PersistenceError(f"import source transport is not clean: {_case_id(key)}")

            case = self.prepare_case(key)
            if case is None:
                raise PersistenceError(f"import target case was unexpectedly terminal: {_case_id(key)}")
            source_binding = source_row.get("bindings")
            if not isinstance(source_binding, Mapping):
                raise PersistenceError("import source binding is malformed")
            source_normalized = json.loads(json.dumps(dict(source_binding)))
            target_normalized = json.loads(json.dumps(dict(case.binding)))
            for binding in (source_normalized, target_normalized):
                for field in ("physical_identity", "physical_version", "physical_root", "physical_run_id", "handoff_sha256"):
                    binding.pop(field, None)
            if source_normalized != target_normalized:
                differing = sorted(
                    field
                    for field in set(source_normalized) | set(target_normalized)
                    if source_normalized.get(field) != target_normalized.get(field)
                )
                raise PersistenceError(
                    f"import source binding differs from current treatment in {differing}: {_case_id(key)}"
                )

            relative_source = source_binding.get("physical_root")
            if not isinstance(relative_source, str):
                raise PersistenceError("import source physical root is malformed")
            source_case = (source / relative_source).resolve()
            try:
                source_case.relative_to(source)
            except ValueError as exc:
                raise PersistenceError("import source physical root escapes its run root") from exc
            if source_case.is_symlink() or not source_case.is_dir():
                raise PersistenceError("import source physical root is unavailable")
            for path in source_case.rglob("*"):
                if opencode_runner._is_reparse_or_symlink(path):  # type: ignore[attr-defined]
                    raise PersistenceError("import source contains a symlink or reparse point")
            source_metadata = source_case / "metadata.json"
            if not source_metadata.is_file():
                source_metadata = source_case / "source-metadata.json"
            source_hashes = source_case / "hashes.json"
            if not source_hashes.is_file():
                source_hashes = source_case / "source-hashes.json"
            source_stdout = source_case / "raw" / "stdout.jsonl"
            source_export = source_case / "raw" / "export.json"
            source_guard = source_case / "evidence" / "guard.jsonl"
            source_patch = source_case / "authoritative.patch"
            if source_parse_failure and source_export.exists():
                raise PersistenceError(
                    f"parse-failure source has an unexpected export: {_case_id(key)}"
                )
            required = (
                source_stdout,
                source_guard,
                source_patch,
                source_case / "terminal.json",
                source_metadata,
                source_hashes,
            )
            if any(not path.is_file() for path in required) or (
                not source_preserved_apparatus and not source_export.is_file()
            ):
                raise PersistenceError(f"import source evidence is incomplete: {_case_id(key)}")
            if (
                _config_hash(source_case / "config") != _config_hash(case.attempt.config)
                or _digest_path(source_case / _PLUGIN_NAME) != _digest_path(case.attempt.plugin_file)
            ):
                raise PersistenceError("import source static controller inputs are not treatment-equivalent")

            parsed: Any | None = None
            run_trace: Any | None = None
            apparatus_session_id: str | None = None
            try:
                if source_timeout:
                    run_trace = opencode_runner._parse_run_events(  # type: ignore[attr-defined]
                        source_stdout.read_bytes()
                    )
                    opencode_runner._validate_guard_evidence(  # type: ignore[attr-defined]
                        source_guard.read_bytes(), run_trace
                    )
                    internal_retry_count = sum(
                        event.kind == "retry" for event in run_trace.internal_events
                    )
                    if internal_retry_count != 0:
                        raise PersistenceError(
                            f"import source contains an internal retry: {_case_id(key)}"
                        )
                    apparatus_session_id = run_trace.session_id
                elif source_parse_failure:
                    apparatus_session_id = _audit_parse_failure_session_evidence(
                        source_stdout.read_bytes(),
                        source_guard.read_bytes(),
                        case.attempt.write_allowlist,
                    )
                    internal_retry_count = 0
                else:
                    parsed = opencode_runner.parse_opencode_result(
                        source_stdout.read_bytes(),
                        source_export.read_bytes(),
                    )
                    opencode_runner._validate_guard_evidence(  # type: ignore[attr-defined]
                        source_guard.read_bytes(), parsed
                    )
                    internal_retry_count = sum(
                        event.kind == "retry" for event in parsed.internal_events
                    )
                if not source_preserved_apparatus and (
                    parsed.provider_id != case.attempt.provider_id
                    or parsed.model_id != case.attempt.model_id
                    or parsed.title != case.attempt.title
                    or parsed.version != opencode_runner.OPEN_CODE_VERSION
                    or parsed.directory != "/workspace"
                    or parsed.agent != case.attempt.agent
                ):
                    raise PersistenceError("import source session identity differs from the frozen treatment")
            except (OSError, opencode_runner.OpenCodeParseError, opencode_runner.EvidenceError) as exc:
                raise PersistenceError(f"import source session evidence is invalid: {_case_id(key)}") from exc
            if internal_retry_count != 0:
                raise PersistenceError(f"import source contains an internal retry: {_case_id(key)}")

            before = opencode_runner.snapshot_workspace(case.attempt.workspace)
            after = opencode_runner.snapshot_workspace(source_case / "workspace")
            audit = opencode_runner.audit_workspace_change(before, after, case.attempt.write_allowlist)
            try:
                patch_bytes = source_patch.read_bytes()
                patch = patch_bytes.decode("utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise PersistenceError("import source authoritative patch is unreadable") from exc
            if (
                audit.authoritative_diff != patch
                or source_row.get("before_tree_sha256") != audit.before_tree_sha256
                or source_row.get("after_tree_sha256") != audit.after_tree_sha256
                or source_row.get("authoritative_patch_sha256") != (sha256(patch) if patch else None)
                or source_row.get("authoritative_patch_length") != len(patch_bytes)
            ):
                raise PersistenceError(f"import source workspace/patch evidence disagrees: {_case_id(key)}")

            target_evidence = case.attempt.case_root / "evidence"
            if any(target_evidence.iterdir()):
                raise PersistenceError("import target evidence directory is not empty")
            shutil.copytree(source_case / "evidence", target_evidence, dirs_exist_ok=True)
            for name in ("raw", "audit"):
                shutil.copytree(source_case / name, case.attempt.case_root / name)
            shutil.copytree(source_case / "workspace", case.attempt.workspace, dirs_exist_ok=True)
            shutil.copy2(source_patch, case.attempt.case_root / "authoritative.patch")
            for source_path, target_name in (
                (source_case / "terminal.json", "source-terminal.json"),
                (source_metadata, "source-metadata.json"),
                (source_hashes, "source-hashes.json"),
            ):
                shutil.copy2(source_path, case.attempt.case_root / target_name)
            for path in case.attempt.case_root.rglob("*"):
                if path.is_file() and self.secret_scanner.scan(
                    path.relative_to(case.attempt.case_root).as_posix(), path.read_bytes()
                ) is not None:
                    raise PersistenceError("imported outcome contains credential material")

            if source_preserved_apparatus:
                transformed = self._record_for_result(
                    case,
                    source_row,
                    None,
                    before_hash=audit.before_tree_sha256,
                    after_hash=audit.after_tree_sha256,
                    structural_status=audit.status,
                    patch=patch,
                )
                transformed["session_id"] = apparatus_session_id
                transformed.pop("candidate_manifest", None)
            else:
                runner_record = {
                    "terminal": True,
                    "terminal_status": "completed",
                    "apparatus_status": "clean",
                    "structural_status": audit.status,
                    "substantive_status": "not_run",
                    "hidden_status": "not_run",
                    "logical_key": _case_id(key),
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
                    "final_text_sha256": sha256(parsed.final_text),
                    "final_text_length": len(parsed.final_text.encode("utf-8")),
                    "attempt_count": 1,
                    "retry_count": 0,
                    "internal_retry_count": internal_retry_count,
                    "request_ids": list(source_row.get("request_ids") or ()),
                    "request_id_source": source_row.get(
                        "request_id_source", "not_exposed_by_opencode_1.18.15"
                    ),
                    "session_created": parsed.session_created,
                    "session_updated": parsed.session_updated,
                    "session_latency": parsed.session_latency,
                    "assistant_message_times": [
                        timing.as_mapping() for timing in parsed.assistant_timings
                    ],
                    "controller_run_wall_seconds": source_row.get(
                        "controller_run_wall_seconds"
                    ),
                    "controller_export_wall_seconds": source_row.get(
                        "controller_export_wall_seconds"
                    ),
                    "run_returncode": source_row.get("run_returncode"),
                    "export_returncode": source_row.get("export_returncode"),
                    "container_cleanup_status": source_row.get(
                        "container_cleanup_status"
                    ),
                    "container_cleanup_error_type": source_row.get(
                        "container_cleanup_error_type"
                    ),
                    "export_transport": source_row.get("export_transport"),
                }
                transformed = self._record_for_result(
                    case,
                    runner_record,
                    parsed,
                    before_hash=audit.before_tree_sha256,
                    after_hash=audit.after_tree_sha256,
                    structural_status=audit.status,
                    patch=patch,
                )
            transformed["model_run_repeated"] = False
            transformed["imported_outcome"] = {
                "source_plan_sha256": source_plan_sha,
                "source_record_sha256": sha256(_json_line(source_row)),
                "source_physical_identity": source_binding.get("physical_identity"),
                "target_physical_identity": case.physical_identity,
                "amendment": "apparatus-only runner evidence reconciliation and physical-version change",
                "recovered_guard_evidence": source_recoverable,
                "preserved_timeout": source_timeout,
                "preserved_parse_failure": source_parse_failure,
            }
            candidate_row = (
                self._write_candidate(case, transformed, patch)
                if patch and not source_preserved_apparatus
                else None
            )
            if candidate_row is not None:
                transformed["candidate_manifest"] = candidate_row
            recovery = {
                **key.as_mapping(),
                **transformed["imported_outcome"],
                "model_run_repeated": False,
                "source_terminal_sha256": _digest_path(source_case / "terminal.json"),
                "source_stdout_sha256": _digest_path(source_stdout),
                "source_export_sha256": (
                    _digest_path(source_export) if source_export.is_file() else None
                ),
                "source_guard_sha256": _digest_path(source_guard),
                "target_record_sha256": sha256(_json_line(transformed)),
            }
            _write_exclusive(case.attempt.case_root / "recovery.json", _json_line(recovery))
            _write_exclusive(case.attempt.case_root / "terminal.json", _json_line(transformed))
            self._mark_attempted(case)
            self._append_record(transformed)
            with self.imported_outcomes_path.open("ab") as handle:
                handle.write(_json_line(recovery))
                handle.flush()
                os.fsync(handle.fileno())
            imported.append(transformed)
        self._reconcile_candidate_manifest()
        return tuple(imported)

    def _capsule(self, capsule_sha: str) -> FrozenCapsule:
        for capsule in self.plan.capsules:
            if capsule.capsule_sha == capsule_sha:
                return capsule
        raise ValueError(f"capsule is not in the frozen plan: {capsule_sha}")

    def _records(self) -> list[dict[str, Any]]:
        return _read_jsonl(self.ledger_path)

    def read_records(self) -> list[dict[str, Any]]:
        rows = self._records()
        seen: set[LogicalOutcomeKey] = set()
        for row in rows:
            try:
                key = LogicalOutcomeKey.from_mapping(row)
            except (TypeError, ValueError) as exc:
                raise PersistenceError("terminal ledger contains malformed logical identity") from exc
            if row.get("terminal") is not True:
                raise PersistenceError(f"ledger row is not terminal: {_case_id(key)}")
            if key in seen:
                raise PersistenceError(f"terminal ledger contains duplicate logical key: {_case_id(key)}")
            seen.add(key)
            self._validate_persisted_binding(row, key)
        return rows

    def _record_map(self) -> dict[LogicalOutcomeKey, dict[str, Any]]:
        return {LogicalOutcomeKey.from_mapping(row): row for row in self.read_records()}

    def _validate_persisted_binding(self, row: Mapping[str, Any], key: LogicalOutcomeKey) -> None:
        if row.get("plan_sha256") != self.plan.plan_sha256:
            raise PersistenceError(f"terminal row is bound to another plan: {_case_id(key)}")
        if row.get("attempt_count") not in {0, 1} or row.get("retry_count") != 0:
            raise PersistenceError(f"terminal row violates attempt/retry contract: {_case_id(key)}")
        bindings = row.get("bindings")
        if not isinstance(bindings, Mapping):
            raise PersistenceError(f"terminal row has no input bindings: {_case_id(key)}")
        for field in ("prompt_sha256", "config_sha256", "plugin_sha256", "image", "physical_identity", "tool_profile"):
            if field not in bindings:
                raise PersistenceError(f"terminal row is missing binding {field}: {_case_id(key)}")
        for field in ("prompt_sha256", "config_sha256", "plugin_sha256", "schema_sha256", "capsule_source_sha256", "capsule_source_row_sha256", "callable_source_sha256"):
            value = bindings.get(field)
            if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
                raise PersistenceError(f"terminal row has invalid {field}: {_case_id(key)}")
        expected_hashes = {
            "config_sha256": self.plan.input_hashes["config_spec"] if key.family == "spec" else self.plan.input_hashes["config_source_edit"],
            "plugin_sha256": self.plan.input_hashes["plugin"],
            "schema_sha256": self.plan.input_hashes["schema"],
            "capsule_source_sha256": self.plan.capsule_source_sha256,
            "capsule_source_row_sha256": next(capsule.source_row_sha256 for capsule in self.plan.capsules if capsule.capsule_sha == key.capsule_sha),
            "callable_source_sha256": self.plan.callable_source_sha256,
        }
        for field, expected in expected_hashes.items():
            if bindings.get(field) != expected:
                raise PersistenceError(f"terminal row {field} binding mismatch: {_case_id(key)}")
        source_hashes = bindings.get("source_file_sha256")
        if not isinstance(source_hashes, Mapping) or any(
            not isinstance(path, str) or not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None
            for path, value in source_hashes.items()
        ):
            raise PersistenceError(f"terminal row source-file hash binding is malformed: {_case_id(key)}")
        if bindings.get("image") != self.plan.image:
            raise PersistenceError(f"terminal row image identity mismatch: {_case_id(key)}")
        expected_profile = "none" if key.family == "spec" else "source_edit"
        if bindings.get("tool_profile") != expected_profile:
            raise PersistenceError(f"terminal row tool profile mismatch: {_case_id(key)}")

    def _case_root(self, key: LogicalOutcomeKey) -> Path:
        return (
            self.root
            / "cases"
            / self._physical_run_id
            / key.family
            / key.capsule_sha
            / str(key.sample_index)
            / CASE_VERSION
        )

    def _config_path(self, profile: str) -> Path:
        name = "config-spec" if profile == "none" else "config"
        return self.project_root / "ops" / "opencode" / name

    def _prepare_root(
        self,
        key: LogicalOutcomeKey,
        prompt: str,
        profile: str,
        write_allowlist: tuple[str, ...],
        workspace_writer: Callable[[Path], None],
        bundle: SourceBundle | None,
        *,
        spec_sha256: str | None = None,
        handoff_sha256: str | None = None,
        angle: str | None = None,
        stage: str = "unknown",
    ) -> PreparedCase:
        if self.auth_file is None:
            raise ValueError("an external auth_file is required before preparing a model case")
        case_root = self._case_root(key)
        config_source = self._config_path(profile)
        plugin_source = self.project_root / "ops" / "opencode" / _PLUGIN_NAME
        if case_root.exists():
            workspace, config, data, cache, evidence, plugin = _validate_case_layout(case_root)
            if any(data.iterdir()) or any(cache.iterdir()) or any(evidence.iterdir()):
                raise PersistenceError(f"existing physical case has attempted runtime bytes: {case_root}")
            expected_config = _config_hash(config_source)
            if _config_hash(config) != expected_config or _digest_path(plugin) != self.plan.input_hashes["plugin"]:
                raise PersistenceError(f"existing physical case inputs do not match the frozen treatment: {case_root}")
            expected_workspace = {}
            if profile != "none":
                if bundle is None:
                    raise PersistenceError(f"source-edit case has no source binding: {case_root}")
                expected_workspace = dict(bundle.buggy_parent_source if key.family == "alternate" else bundle.gold_applied_source)
            actual_workspace = dict(opencode_runner.snapshot_workspace(workspace).file_map())
            if actual_workspace != expected_workspace:
                raise PersistenceError(f"existing physical case workspace does not match its frozen source: {case_root}")
        else:
            workspace, config, data, cache, evidence, plugin = _copy_frozen_inputs(config_source, plugin_source, case_root)
            workspace_writer(workspace)
        relative_allowlist = tuple(sorted(write_allowlist))
        prompt_bytes = prompt.encode("utf-8")
        physical_identity = f"{self._physical_run_id}:{_case_id(key)}:{CASE_VERSION}"
        binding: dict[str, Any] = {
            "physical_run_id": self._physical_run_id,
            "physical_identity": physical_identity,
            "physical_version": CASE_VERSION,
            "physical_root": case_root.relative_to(self.root).as_posix(),
            "prompt_sha256": sha256(prompt_bytes),
            "config_path": f"ops/opencode/{'config-spec' if profile == 'none' else 'config'}",
            "config_sha256": _config_hash(config),
            "plugin_path": "ops/opencode/benchme-guard.js",
            "plugin_sha256": _digest_path(plugin),
            "tool_profile": profile,
            "write_allowlist": list(relative_allowlist),
            "image": self.plan.image,
            "source_tree_sha256": _empty_workspace_tree_sha256() if profile == "none" else (bundle.buggy_tree_sha256 if key.family == "alternate" else bundle.gold_tree_sha256),
            "candidate_base": "parent" if key.family == "alternate" else ("gold" if key.family == "semantic" else None),
            "buggy_parent_tree_sha256": bundle.buggy_tree_sha256 if bundle is not None else None,
            "gold_applied_tree_sha256": bundle.gold_tree_sha256 if bundle is not None else None,
            "capsule_source_sha256": self.plan.capsule_source_sha256,
            "capsule_source_row_sha256": next(capsule.source_row_sha256 for capsule in self.plan.capsules if capsule.capsule_sha == key.capsule_sha),
            "callable_source_sha256": self.plan.callable_source_sha256,
            "schema_sha256": self.plan.input_hashes["schema"],
            "source_file_sha256": {
                path: sha256(content)
                for path, content in (bundle.buggy_parent_source.items() if key.family == "alternate" else bundle.gold_applied_source.items())
            } if bundle is not None else {},
            "spec_sha256": spec_sha256,
            "handoff_sha256": handoff_sha256,
            "angle": angle,
            "reference_diff_sha256": bundle.reference_diff_sha256 if bundle is not None else None,
            "reference_touched_paths": tuple(bundle.allowed_write_paths) if bundle is not None else (),
        }
        attempt = opencode_runner.OpenCodeAttempt(
            logical_key=_case_id(key),
            prompt=prompt_bytes,
            case_root=case_root,
            workspace=workspace,
            config=config,
            data=data,
            cache=cache,
            evidence=evidence,
            auth_file=self.auth_file,
            plugin_file=plugin,
            write_allowlist=relative_allowlist,
            image=self.plan.image,
            title=_case_id(key),
            agent="benchme",
            tool_profile=profile,
            physical_identity=physical_identity,
            plan_sha256=self.plan.plan_sha256,
            stage=stage,
        )
        prepared = PreparedCase(key, attempt, binding, bundle)
        self._validate_case_binding(prepared)
        self._cases[_case_id(key)] = prepared
        return prepared

    def _validate_case_binding(self, case: PreparedCase) -> None:
        key = case.key
        binding = case.binding
        expected_profile = "none" if key.family == "spec" else "source_edit"
        if binding.get("tool_profile") != expected_profile or case.attempt.tool_profile != expected_profile:
            raise ValueError(f"case tool profile does not match family: {_case_id(key)}")
        if binding.get("image") != self.plan.image or case.attempt.image != self.plan.image:
            raise ValueError("case image is not bound to the frozen plan")
        if (
            binding.get("physical_identity") != case.physical_identity
            or case.attempt.physical_identity != case.physical_identity
            or binding.get("physical_run_id") != case.physical_identity.split(":", 1)[0]
        ):
            raise ValueError("case physical identity binding mismatch")
        if case.attempt.plan_sha256 != self.plan.plan_sha256:
            raise ValueError("case plan identity binding mismatch")
        if tuple(case.attempt.write_allowlist) != tuple(binding.get("write_allowlist", ())):
            raise ValueError("case write allowlist binding mismatch")
        if key.family == "spec" and (case.attempt.write_allowlist or any(case.attempt.workspace.iterdir())):
            raise ValueError("specification case is not empty/tool-free")
        if key.family != "spec" and not case.attempt.write_allowlist:
            raise ValueError("source-edit case has no exact write allowlist")
        if case.attempt.title != _case_id(key) or case.attempt.agent != "benchme":
            raise ValueError("case title/agent identity mismatch")

    def prepare_case(self, key: LogicalOutcomeKey, *, stage: str = "unknown") -> PreparedCase | None:
        expected = set(self.plan.logical_keys)
        if key not in expected:
            raise ValueError("logical key is not in the frozen plan")
        self._rotate_after_quota_if_needed()
        existing = self._record_map().get(key)
        if existing is not None:
            return None
        capsule = self._capsule(key.capsule_sha)
        if key.family == "spec":
            bundle = self.source_loader(capsule)
            prompt = _spec_prompt(bundle)
            return self._prepare_root(key, prompt, "none", (), lambda _workspace: None, bundle, stage=stage)
        handoff = self._load_handoff()
        if handoff is None:
            raise StageBarrierError("downstream case preparation requires a hash-bound fresh handoff")
        spec_text = handoff.specs.get(key.capsule_sha)
        if key.family == "alternate" and spec_text is None:
            return None
        bundle = self.source_loader(capsule)
        if key.family == "alternate":
            if len(bundle.allowed_write_paths) != 1:
                raise StageStopped("alternate treatment identity requires exactly one callable source path")
            request = dsh_pipeline.AlternateRequest(
                capsule_sha=key.capsule_sha,
                parent_sha=capsule.parent_sha,
                subject=bundle.subject,
                spec_text=spec_text or "",
                spec_sha256=sha256(spec_text or ""),
                spec_provenance=f"opencode-fresh-handoff:{handoff.file_sha256}",
                source_paths=bundle.buggy_parent_source,
                allowed_write_paths=bundle.allowed_write_paths,
            )
            prompt = dsh_pipeline.render_alternate_prompt(request)
            return self._prepare_root(
                key,
                prompt,
                "source_edit",
                bundle.allowed_write_paths,
                lambda workspace: dsh_pipeline.stage_alternate_workspace(request, workspace),
                bundle,
                spec_sha256=sha256(spec_text or ""),
                handoff_sha256=handoff.file_sha256,
                stage=stage,
            )
        angle = self.plan.semantic_angles[key.sample_index - 1]
        request = dsh_pipeline.FullSourceSemanticRequest(
            capsule_sha=key.capsule_sha,
            parent_sha=capsule.parent_sha,
            subject=bundle.subject,
            angle=angle,
            reference_source_diff=bundle.reference_source_diff,
            buggy_parent_source=bundle.buggy_parent_source,
            gold_applied_source=bundle.gold_applied_source,
            allowed_write_paths=bundle.allowed_write_paths,
            buggy_parent_source_sha256=bundle.buggy_tree_sha256,
            gold_applied_source_sha256=bundle.gold_tree_sha256,
            reference_source_diff_sha256=bundle.reference_diff_sha256,
        )
        prompt = dsh_pipeline.render_full_source_semantic_prompt(request)
        return self._prepare_root(
            key,
            prompt,
            "source_edit",
            bundle.allowed_write_paths,
            lambda workspace: dsh_pipeline.stage_full_source_semantic_workspace(request, workspace),
            bundle,
            handoff_sha256=handoff.file_sha256,
            angle=angle,
            stage=stage,
        )

    def _load_handoff(self) -> FreshSpecHandoff | None:
        if self._handoff is not None:
            return self._handoff
        if not self.handoff_path.exists():
            return None
        raw = self.handoff_path.read_bytes()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PersistenceError("fresh specification handoff is malformed") from exc
        if not isinstance(payload, Mapping) or payload.get("plan_sha256") != self.plan.plan_sha256:
            raise PersistenceError("fresh specification handoff is not bound to this plan")
        order = tuple(payload.get("source_order", ()))
        expected_order = tuple(capsule.capsule_sha for capsule in self.plan.capsules)
        rows = payload.get("rows")
        if order != expected_order or not isinstance(rows, list) or len(rows) != len(self.plan.spec_keys):
            raise PersistenceError("fresh specification handoff order or denominator is not frozen")
        declared_hash = payload.get("handoff_sha256")
        unsigned = dict(payload)
        unsigned.pop("handoff_sha256", None)
        if declared_hash != sha256(_json_line(unsigned)):
            raise PersistenceError("fresh specification handoff self-hash is invalid")
        for index, row in enumerate(rows, 1):
            if not isinstance(row, Mapping) or row.get("row_index") != index or row.get("capsule_sha") != expected_order[index - 1]:
                raise PersistenceError("fresh specification handoff row order is not canonical")
            if row.get("spec_text") is not None and row.get("spec_text_sha256") != sha256(row["spec_text"]):
                raise PersistenceError("fresh specification handoff specification hash is invalid")
        records = self._record_map()
        for index, row in enumerate(rows, 1):
            key = self.plan.spec_keys[index - 1]
            terminal = records.get(key)
            if terminal is None:
                raise PersistenceError("fresh specification handoff has no terminal specification ledger row")
            expected = {
                "terminal_status": terminal.get("terminal_status"),
                "spec_text": terminal.get("accepted_spec"),
                "spec_text_sha256": sha256(terminal["accepted_spec"]) if terminal.get("accepted_spec") is not None else None,
                "spec_validation_reason": terminal.get("spec_validation_reason"),
                "spec_leaks": list(terminal.get("spec_leaks", ())),
                "prompt_sha256": terminal["bindings"]["prompt_sha256"],
                "reference_diff_sha256": terminal["bindings"].get("reference_diff_sha256"),
                "capsule_source_row_sha256": next(c.source_row_sha256 for c in self.plan.capsules if c.capsule_sha == key.capsule_sha),
                "binding_sha256": sha256(_canonical_json(terminal["bindings"])),
            }
            if any(row.get(field) != value for field, value in expected.items()):
                raise PersistenceError("fresh specification handoff ledger binding mismatch")
        self._handoff = FreshSpecHandoff(self.handoff_path, sha256(raw), self.plan.plan_sha256, order, tuple(dict(row) for row in rows))
        return self._handoff

    def freeze_handoff(self) -> FreshSpecHandoff:
        records = self._record_map()
        spec_rows: list[dict[str, Any]] = []
        for index, key in enumerate(self.plan.spec_keys, 1):
            row = records.get(key)
            if row is None:
                raise StageBarrierError(
                    f"fresh specification handoff requires all {len(self.plan.spec_keys)} terminal specification rows"
                )
            if row.get("apparatus_status") != "clean":
                raise StageStopped("fresh specification handoff cannot freeze apparatus outcomes")
            if row.get("terminal_status") not in {"completed", "spec_unusable"}:
                raise StageStopped("fresh specification handoff contains an unknown terminal outcome")
            spec_text = row.get("accepted_spec")
            if spec_text is not None and (not isinstance(spec_text, str) or not spec_text.strip()):
                raise PersistenceError("accepted fresh specification text is malformed")
            spec_rows.append(
                {
                    "row_index": index,
                    "capsule_sha": key.capsule_sha,
                    "terminal_status": row["terminal_status"],
                    "spec_text": spec_text,
                    "spec_text_sha256": sha256(spec_text) if spec_text is not None else None,
                    "spec_validation_reason": row.get("spec_validation_reason"),
                    "spec_leaks": list(row.get("spec_leaks", ())),
                    "prompt_sha256": row["bindings"]["prompt_sha256"],
                    "reference_diff_sha256": row["bindings"].get("reference_diff_sha256"),
                    "capsule_source_row_sha256": next(c.source_row_sha256 for c in self.plan.capsules if c.capsule_sha == key.capsule_sha),
                    "binding_sha256": sha256(_canonical_json(row["bindings"])),
                }
            )
        payload: dict[str, Any] = {
            "schema_version": 1,
            "experiment_id": self.plan.experiment_id,
            "plan_sha256": self.plan.plan_sha256,
            "capsule_source_sha256": self.plan.capsule_source_sha256,
            "callable_source_sha256": self.plan.callable_source_sha256,
            "source_order": [capsule.capsule_sha for capsule in self.plan.capsules],
            "rows": spec_rows,
        }
        body = _canonical_json(payload)
        payload["handoff_sha256"] = sha256(body + b"\n")
        encoded = _json_line(payload)
        if self.handoff_path.exists():
            if self.handoff_path.read_bytes() != encoded:
                raise PersistenceError("existing fresh specification handoff differs; refusing overwrite")
        else:
            _write_exclusive(self.handoff_path, encoded)
        self._handoff = FreshSpecHandoff(self.handoff_path, sha256(encoded), self.plan.plan_sha256, tuple(capsule.capsule_sha for capsule in self.plan.capsules), tuple(spec_rows))
        return self._handoff

    def _append_record(self, record: Mapping[str, Any]) -> None:
        key = LogicalOutcomeKey.from_mapping(record)
        encoded = _json_line(dict(record))
        with self._ledger_lock:
            existing = self._records()
            existing_keys = {LogicalOutcomeKey.from_mapping(row) for row in existing}
            if key in existing_keys:
                raise PersistenceError(f"logical key already has a terminal record: {_case_id(key)}")
            try:
                self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
                with self.ledger_path.open("ab") as handle:
                    handle.write(encoded)
                    handle.flush()
                    os.fsync(handle.fileno())
            except OSError as exc:
                raise PersistenceError(f"terminal record persistence failed: {_case_id(key)}") from exc

    def _launch_records(self) -> list[dict[str, Any]]:
        rows = _read_jsonl(self.launch_attempts_path)
        seen_physical: set[str] = set()
        for row in rows:
            if set(row) != _LAUNCH_EVIDENCE_FIELDS:
                raise PersistenceError("launch evidence contains an unexpected or missing field")
            try:
                opencode_runner.LaunchEvidence(**row)
            except (TypeError, ValueError) as exc:
                raise PersistenceError("launch evidence is malformed") from exc
            if row.get("plan_sha256") != self.plan.plan_sha256:
                raise PersistenceError("launch evidence is bound to another plan")
            logical_id = row.get("logical_id")
            if not isinstance(logical_id, str):
                raise PersistenceError("launch evidence logical identity is malformed")
            try:
                key = _key_from_id(logical_id)
            except ValueError as exc:
                raise PersistenceError("launch evidence logical identity is malformed") from exc
            if key not in set(self.plan.logical_keys):
                raise PersistenceError("launch evidence logical identity is outside the frozen plan")
            for field in ("stage", "physical_identity"):
                value = row.get(field)
                if not isinstance(value, str) or not value or "\x00" in value or Path(value).is_absolute():
                    raise PersistenceError(f"launch evidence {field} is malformed")
            physical_identity = row["physical_identity"]
            if physical_identity in seen_physical:
                raise PersistenceError("launch evidence contains a duplicate physical identity")
            seen_physical.add(physical_identity)
        return rows

    def _append_launch_evidence(self, evidence: opencode_runner.LaunchEvidence) -> None:
        if not isinstance(evidence, opencode_runner.LaunchEvidence):
            raise PersistenceError("launch evidence has the wrong immutable type")
        row = evidence.as_mapping()
        if set(row) != _LAUNCH_EVIDENCE_FIELDS:
            raise PersistenceError("launch evidence shape is not redacted")
        with self._ledger_lock:
            existing = self._launch_records()
            if any(item["physical_identity"] == row["physical_identity"] for item in existing):
                raise PersistenceError("physical launch identity was already recorded")
            try:
                self.launch_attempts_path.parent.mkdir(parents=True, exist_ok=True)
                with self.launch_attempts_path.open("ab") as handle:
                    handle.write(_json_line(row))
                    handle.flush()
                    os.fsync(handle.fileno())
            except OSError as exc:
                raise PersistenceError("launch evidence persistence failed") from exc

    def _launch_evidence_for_case(
        self,
        case: PreparedCase,
        record: Mapping[str, Any],
        parsed: Any | None,
        supplied: opencode_runner.LaunchEvidence | None = None,
    ) -> opencode_runner.LaunchEvidence:
        if supplied is not None:
            if not isinstance(supplied, opencode_runner.LaunchEvidence):
                raise PersistenceError("runner launch evidence has the wrong type")
            if supplied.logical_id != _case_id(case.key) or supplied.physical_identity != case.physical_identity:
                raise StageStopped(f"runner launch identity mismatch for {_case_id(case.key)}")
            if supplied.plan_sha256 != self.plan.plan_sha256:
                raise StageStopped(f"runner launch plan mismatch for {_case_id(case.key)}")
            return supplied
        return opencode_runner.LaunchEvidence.from_outputs(
            signal_id="assistant_result" if parsed is not None else "apparatus",
            returncode=record.get("run_returncode"),
            stdout=b"",
            stderr=b"",
            exported=b"",
            patch=b"",
            assistant_valid=parsed is not None,
            session_patch_valid=(
                record.get("apparatus_status") in {"clean", None}
                and record.get("structural_status") == "changed"
            ),
            logical_id=_case_id(case.key),
            plan_sha256=self.plan.plan_sha256,
            stage=case.attempt.stage or "unknown",
            physical_identity=case.physical_identity,
        )

    def _quota_launch_evidence(
        self,
        case: PreparedCase,
        pause: opencode_runner.QuotaPause,
    ) -> opencode_runner.LaunchEvidence:
        evidence = pause.evidence
        return opencode_runner.LaunchEvidence(
            **evidence.as_mapping(),
            logical_id=_case_id(case.key),
            plan_sha256=self.plan.plan_sha256,
            stage=case.attempt.stage or "unknown",
            physical_identity=case.physical_identity,
        )

    def _has_quota_launch_in_current_run(self) -> bool:
        for row in self._launch_records():
            if row["physical_identity"].startswith(f"{self._physical_run_id}:") and row["signal_id"] in {
                "http_429",
                "weekly_quota",
                "monthly_quota",
                "usage_limit",
            }:
                return True
        return False

    def _rotate_after_quota_if_needed(self) -> None:
        if self._has_quota_launch_in_current_run():
            self._new_physical_run()

    @property
    def attempts_path(self) -> Path:
        return self.root / "attempts.jsonl"

    def _attempted_keys(self) -> set[LogicalOutcomeKey]:
        rows = _read_jsonl(self.attempts_path)
        result: set[LogicalOutcomeKey] = set()
        for row in rows:
            try:
                key = LogicalOutcomeKey.from_mapping(row)
            except (TypeError, ValueError) as exc:
                raise PersistenceError("attempt ledger contains malformed logical identity") from exc
            if row.get("plan_sha256") != self.plan.plan_sha256 or row.get("attempt_count") != 1 or row.get("retry_count") != 0:
                raise PersistenceError(f"attempt ledger binding is not frozen: {_case_id(key)}")
            if key in result:
                raise PersistenceError(f"attempt ledger contains a duplicate logical key: {_case_id(key)}")
            result.add(key)
        return result

    def _mark_attempted(self, case: PreparedCase) -> None:
        key = case.key
        with self._ledger_lock:
            attempted = self._attempted_keys()
            if key in attempted:
                raise StageStopped(f"logical key was already attempted without a terminal row: {_case_id(key)}")
            row = {
                **key.as_mapping(),
                "plan_sha256": self.plan.plan_sha256,
                "attempt_count": 1,
                "retry_count": 0,
                "physical_identity": case.physical_identity,
                "bindings": dict(case.binding),
            }
            try:
                with self.attempts_path.open("ab") as handle:
                    handle.write(_json_line(row))
                    handle.flush()
                    os.fsync(handle.fileno())
            except OSError as exc:
                raise PersistenceError(f"attempt marker persistence failed: {_case_id(key)}") from exc

    def _spec_unusable_rows(self, capsule_sha: str, handoff: FreshSpecHandoff) -> list[dict[str, Any]]:
        spec_row = next(row for row in handoff.rows if row["capsule_sha"] == capsule_sha)
        rows: list[dict[str, Any]] = []
        scheduled_alternates = tuple(
            key for key in self.plan.alternate_keys if key.capsule_sha == capsule_sha
        )
        for key in scheduled_alternates:
            rows.append(
                {
                    **key.as_mapping(),
                    "terminal": True,
                    "terminal_status": "spec_unusable",
                    "apparatus_status": "clean",
                    "structural_status": "unusable_spec",
                    "substantive_status": "not_run",
                    "hidden_status": "not_applicable",
                    "attempt_count": 0,
                    "retry_count": 0,
                    "reason": "fresh specification was unusable; alternate was not dispatched",
                    "plan_sha256": self.plan.plan_sha256,
                    "bindings": {
                        "physical_identity": f"{_case_id(key)}:not-materialized",
                        "physical_version": CASE_VERSION,
                        "prompt_sha256": spec_row["prompt_sha256"],
                        "config_path": "ops/opencode/config",
                        "config_sha256": self.plan.input_hashes["config_source_edit"],
                        "plugin_path": "ops/opencode/benchme-guard.js",
                        "plugin_sha256": self.plan.input_hashes["plugin"],
                        "tool_profile": "source_edit",
                        "write_allowlist": [],
                        "image": self.plan.image,
                        "source_tree_sha256": None,
                        "buggy_parent_tree_sha256": None,
                        "gold_applied_tree_sha256": None,
                        "capsule_source_sha256": self.plan.capsule_source_sha256,
                        "capsule_source_row_sha256": next(capsule.source_row_sha256 for capsule in self.plan.capsules if capsule.capsule_sha == capsule_sha),
                        "callable_source_sha256": self.plan.callable_source_sha256,
                        "schema_sha256": self.plan.input_hashes["schema"],
                        "source_file_sha256": {},
                        "spec_sha256": None,
                        "handoff_sha256": handoff.file_sha256,
                        "angle": None,
                        "reference_diff_sha256": None,
                        "reference_touched_paths": [],
                    },
                }
            )
        return rows

    def _ensure_spec_unusable_rows(
        self,
        handoff: FreshSpecHandoff,
        *,
        max_new: int | None = None,
    ) -> tuple[int, bool]:
        existing = self._record_map()
        pending_by_key: dict[LogicalOutcomeKey, dict[str, Any]] = {}
        for identity in self.plan.callable_identities:
            if identity.capsule_sha in handoff.specs:
                continue
            for row in self._spec_unusable_rows(identity.capsule_sha, handoff):
                key = LogicalOutcomeKey.from_mapping(row)
                if key not in existing:
                    pending_by_key[key] = row
        pending = tuple(
            pending_by_key[key]
            for key in self.plan.alternate_keys
            if key in pending_by_key
        )
        selected = pending if max_new is None else pending[:max_new]
        for row in selected:
            key = LogicalOutcomeKey.from_mapping(row)
            self._append_record(row)
            existing[key] = row
        return len(selected), len(selected) < len(pending)

    def _stage_keys(self, stage: str) -> tuple[LogicalOutcomeKey, ...]:
        if stage == "spec_tripwire":
            tripwire = set(self.plan.tripwire_capsule_shas)
            return tuple(key for key in self.plan.spec_keys if key.capsule_sha in tripwire)
        if stage == "spec_remaining":
            tripwire = set(self._stage_keys("spec_tripwire"))
            return tuple(key for key in self.plan.spec_keys if key not in tripwire)
        if stage == "downstream_tripwire":
            callable_tripwire = set(self.plan.tripwire_callable_capsule_shas)
            alternate = tuple(key for key in self.plan.alternate_keys if key.capsule_sha in callable_tripwire)
            capsules = set(self.plan.tripwire_downstream_capsule_shas or self.plan.tripwire_capsule_shas)
            semantic = tuple(key for key in self.plan.semantic_keys if key.capsule_sha in capsules)
            return alternate + semantic
        if stage == "downstream_remaining":
            subset = set(self._stage_keys("downstream_tripwire"))
            return tuple(key for key in self.plan.alternate_keys + self.plan.semantic_keys if key not in subset)
        raise ValueError(f"unknown executable stage: {stage}")

    def prepare_stage(self, stage: str, *, max_new: int | None = None) -> tuple[PreparedCase, ...]:
        original_record_map = self._record_map
        cached_signature: tuple[int, int] | None = None
        cached_records: dict[LogicalOutcomeKey, dict[str, Any]] | None = None

        def ledger_signature() -> tuple[int, int]:
            if not self.ledger_path.exists():
                return (0, 0)
            stat = self.ledger_path.stat()
            return (stat.st_size, stat.st_mtime_ns)

        def cached_record_map() -> dict[LogicalOutcomeKey, dict[str, Any]]:
            nonlocal cached_signature, cached_records
            signature = ledger_signature()
            if cached_records is None or signature != cached_signature:
                cached_records = original_record_map()
                cached_signature = ledger_signature()
            return cached_records

        self._record_map = cached_record_map
        try:
            if max_new is not None and (isinstance(max_new, bool) or not isinstance(max_new, int) or max_new <= 0):
                raise ValueError("max_new must be positive")
            materialized = 0
            if stage in {"downstream_tripwire", "downstream_remaining"}:
                if len(self._record_map()) < len(self.plan.spec_keys) or any(
                    key not in self._record_map() for key in self.plan.spec_keys
                ):
                    raise StageBarrierError(
                        f"downstream preparation requires all {len(self.plan.spec_keys)} terminal specification rows"
                    )
                handoff = self._load_handoff()
                if handoff is None:
                    raise StageBarrierError("downstream preparation requires a hash-bound fresh handoff")
                materialized, unusable_remaining = self._ensure_spec_unusable_rows(
                    handoff,
                    max_new=max_new,
                )
                if unusable_remaining:
                    return ()
            case_budget = None if max_new is None else max_new - materialized
            if case_budget == 0:
                return ()
            cases: list[PreparedCase] = []
            for key in self._stage_keys(stage):
                if case_budget is not None and len(cases) >= case_budget:
                    break
                if key in self._record_map():
                    continue
                prepared = self.prepare_case(key, stage=stage)
                if prepared is not None:
                    cases.append(prepared)
            return tuple(cases)
        finally:
            self._record_map = original_record_map

    def _runner(self) -> Any:
        if self.runner is None:
            if self.auth_file is None:
                raise ValueError("real OpenCode execution requires an external auth_file")
            self.runner = opencode_runner.OpenCodeRunner(secret_scanner=self.secret_scanner)
        return self.runner

    @staticmethod
    def _result_parts(result: Any) -> tuple[dict[str, Any], Any | None]:
        if isinstance(result, opencode_runner.TerminalResult):
            return dict(result.record), result.parsed
        record = getattr(result, "record", None)
        if isinstance(record, Mapping):
            return dict(record), getattr(result, "parsed", None)
        if isinstance(result, Mapping):
            return dict(result), None
        raise PersistenceError("injected runner returned no terminal record")

    def _runner_call(
        self,
        case: PreparedCase,
    ) -> tuple[dict[str, Any], Any | None, opencode_runner.LaunchEvidence | None]:
        runner = self._runner()
        try:
            result = runner.run(case.attempt) if hasattr(runner, "run") else runner(case.attempt)
            record, parsed = self._result_parts(result)
            return record, parsed, getattr(result, "launch_evidence", None)
        except opencode_runner.QuotaPause:
            raise
        except BaseException as exc:
            raise StageStopped(f"runner apparatus failure for {_case_id(case.key)}: {type(exc).__name__}") from exc

    def _record_for_result(
        self,
        case: PreparedCase,
        runner_record: Mapping[str, Any],
        parsed: Any | None,
        *,
        before_hash: str | None,
        after_hash: str | None,
        structural_status: str,
        patch: str,
    ) -> dict[str, Any]:
        key = case.key
        logical_key = runner_record.get("logical_key")
        if logical_key is not None and logical_key != _case_id(key):
            raise StageStopped(f"runner treatment identity mismatch for {_case_id(key)}")
        record = dict(runner_record)
        record.update(key.as_mapping())
        record.update(
            {
                "terminal": True,
                "plan_sha256": self.plan.plan_sha256,
                "attempt_count": 1,
                "retry_count": 0,
                "bindings": dict(case.binding),
                "before_tree_sha256": before_hash,
                "after_tree_sha256": after_hash,
                "authoritative_patch_sha256": sha256(patch) if patch else None,
                "authoritative_patch_length": len(patch.encode("utf-8")),
            }
        )
        if key.family != "spec":
            record["structural_status"] = structural_status
        if key.family == "spec" and parsed is not None and isinstance(getattr(parsed, "final_text", None), str):
            spec_text, reason, leaks = _accepted_spec(parsed.final_text, case.source_bundle)  # type: ignore[arg-type]
            record["spec_validation_reason"] = reason
            record["spec_leaks"] = list(leaks)
            if spec_text is None:
                record["terminal_status"] = "spec_unusable"
                record["apparatus_status"] = "clean"
                record["structural_status"] = "unusable_spec"
                record["substantive_status"] = "not_run"
                record["hidden_status"] = "not_applicable"
            else:
                record["accepted_spec"] = spec_text
                record["spec_text_sha256"] = sha256(spec_text)
                record["terminal_status"] = "completed"
                record["apparatus_status"] = "clean"
                record["structural_status"] = "valid"
        record.pop("final_text", None)
        record.pop("raw_response", None)
        return record

    def _finish_case(
        self,
        case: PreparedCase,
        runner_record: Mapping[str, Any],
        parsed: Any | None,
        before_snapshot: opencode_runner.WorkspaceSnapshot,
    ) -> dict[str, Any]:
        key = case.key
        try:
            expected_files = {} if key.family == "spec" else dict(
                case.source_bundle.buggy_parent_source
                if key.family == "alternate"
                else case.source_bundle.gold_applied_source
            )  # type: ignore[union-attr]
            if before_snapshot.file_map() != expected_files:
                raise opencode_runner.WorkspaceAuditError("case preimage files do not match the frozen source tree")
            after_snapshot = opencode_runner.snapshot_workspace(case.attempt.workspace)
            audit = opencode_runner.audit_workspace_change(
                before_snapshot,
                after_snapshot,
                case.attempt.write_allowlist,
            )
            before_hash = audit.before_tree_sha256
            after_hash = audit.after_tree_sha256
            structural = audit.status
            patch = audit.authoritative_diff
        except (OSError, ValueError, opencode_runner.WorkspaceAuditError) as exc:
            raise StageStopped(f"workspace safety/audit failure for {_case_id(key)}") from exc
        record = self._record_for_result(
            case,
            runner_record,
            parsed,
            before_hash=before_hash,
            after_hash=after_hash,
            structural_status=structural,
            patch=patch,
        )
        if record.get("terminal_status") not in {"completed", "spec_unusable", "apparatus", "secret_contamination", "invalid"}:
            raise PersistenceError(f"runner returned an unknown terminal status for {_case_id(key)}")
        if record.get("apparatus_status") is None:
            record["apparatus_status"] = "clean"
        record.setdefault("substantive_status", "not_run")
        record.setdefault("hidden_status", "not_run")
        candidate_row = None
        if patch and record.get("apparatus_status") == "clean" and record.get("terminal_status") not in {"apparatus", "secret_contamination", "spec_unusable"}:
            candidate_row = self._write_candidate(case, record, patch)
            record["candidate_manifest"] = candidate_row
        self._append_record(record)
        if candidate_row is not None:
            record = dict(record)
            record["_candidate_row"] = candidate_row
        return record

    def _write_candidate(self, case: PreparedCase, record: Mapping[str, Any], patch: str) -> dict[str, Any]:
        key = case.key
        base = "parent" if key.family == "alternate" else "gold"
        base_revision = case.key.capsule_sha if base == "gold" else self._capsule(key.capsule_sha).parent_sha
        candidate_relative = Path("candidates") / key.family / key.capsule_sha / str(key.sample_index) / "candidate.patch"
        candidate_path = self.root / candidate_relative
        try:
            _write_exclusive(candidate_path, patch.encode("utf-8"))
            row = {
                **key.as_mapping(),
                "candidate_base": base,
                "candidate_base_revision": base_revision,
                "candidate_base_tree_sha256": case.binding["gold_applied_tree_sha256"] if base == "gold" else case.binding["buggy_parent_tree_sha256"],
                "candidate_patch": candidate_relative.as_posix(),
                "candidate_patch_sha256": sha256(patch),
                "candidate_source_paths": list(case.attempt.write_allowlist),
                "physical_identity": case.physical_identity,
                "plan_sha256": self.plan.plan_sha256,
            }
            return row
        except (OSError, ValueError) as exc:
            raise PersistenceError(f"candidate patch persistence failed for {_case_id(key)}") from exc

    def _append_candidate_manifest(self, row: Mapping[str, Any]) -> None:
        try:
            encoded = _json_line(row)
            with self._candidate_lock:
                self.candidate_manifest_path.parent.mkdir(parents=True, exist_ok=True)
                with self.candidate_manifest_path.open("ab") as handle:
                    handle.write(encoded)
                    handle.flush()
                    os.fsync(handle.fileno())
        except (OSError, ValueError) as exc:
            raise PersistenceError("candidate manifest persistence failed") from exc

    def _validate_candidate_manifest_row(
        self, key: LogicalOutcomeKey, candidate_row: Mapping[str, Any]
    ) -> None:
        if candidate_row.get("plan_sha256") != self.plan.plan_sha256:
            raise PersistenceError("candidate manifest row is not bound to the frozen plan")
        relative = candidate_row.get("candidate_patch")
        expected_hash = candidate_row.get("candidate_patch_sha256")
        if (
            not isinstance(relative, str)
            or not relative
            or "\\" in relative
            or PurePosixPath(relative).is_absolute()
            or ".." in PurePosixPath(relative).parts
        ):
            raise PersistenceError("candidate manifest row has an unsafe patch path")
        patch_path = self.root / Path(*PurePosixPath(relative).parts)
        current = self.root
        for part in PurePosixPath(relative).parts:
            current = current / part
            if current.exists() and opencode_runner._is_reparse_or_symlink(current):  # type: ignore[attr-defined]
                raise PersistenceError("candidate manifest row uses a symlinked patch path")
        try:
            patch_path.resolve().relative_to(self.root.resolve())
        except ValueError as exc:
            raise PersistenceError("candidate manifest row escapes its run root") from exc
        if (
            not isinstance(expected_hash, str)
            or patch_path.is_symlink()
            or not patch_path.is_file()
            or _digest_path(patch_path) != expected_hash
        ):
            raise PersistenceError(
                f"candidate manifest row does not match its immutable patch: {_case_id(key)}"
            )

    def _reconcile_candidate_manifest(self) -> None:
        if self.candidate_manifest_path.is_symlink():
            raise PersistenceError("candidate manifest is not a regular file")
        existing_rows, malformed_tail = _read_candidate_manifest(self.candidate_manifest_path)
        existing: dict[LogicalOutcomeKey, dict[str, Any]] = {}
        for raw in existing_rows:
            try:
                key = LogicalOutcomeKey.from_mapping(raw)
            except (TypeError, ValueError) as exc:
                raise PersistenceError("candidate manifest contains a malformed logical identity") from exc
            if key in existing:
                raise PersistenceError("candidate manifest contains a duplicate logical identity")
            existing[key] = raw

        records = self._record_map()
        terminal_candidates: dict[LogicalOutcomeKey, dict[str, Any]] = {}
        for key in self.plan.logical_keys:
            record = records.get(key)
            candidate = record.get("candidate_manifest") if record is not None else None
            if candidate is None:
                continue
            if not isinstance(candidate, Mapping):
                raise PersistenceError("terminal candidate index is malformed")
            candidate_row = dict(candidate)
            try:
                candidate_key = LogicalOutcomeKey.from_mapping(candidate_row)
            except (TypeError, ValueError) as exc:
                raise PersistenceError("terminal candidate index has a malformed logical identity") from exc
            if candidate_key != key or candidate_row.get("plan_sha256") != self.plan.plan_sha256:
                raise PersistenceError("terminal candidate index is not bound to its logical plan key")
            self._validate_candidate_manifest_row(key, candidate_row)
            terminal_candidates[key] = candidate_row

        for key, prior in existing.items():
            candidate = terminal_candidates.get(key)
            if candidate is None:
                raise PersistenceError("candidate manifest row has no immutable terminal backing")
            if prior != candidate:
                raise PersistenceError("candidate manifest conflicts with terminal candidate index")

        canonical_rows = [
            terminal_candidates[key]
            for key in self.plan.logical_keys
            if key in terminal_candidates
        ]
        missing_rows = [
            candidate_row
            for candidate_row in canonical_rows
            if LogicalOutcomeKey.from_mapping(candidate_row) not in existing
        ]
        if malformed_tail:
            if not missing_rows:
                raise PersistenceError(
                    "candidate manifest trailing corruption has no deterministic terminal backing"
                )
            _rewrite_jsonl_atomically(
                self.candidate_manifest_path,
                [*existing_rows, *missing_rows],
            )
            return

        for candidate_row in missing_rows:
            self._append_candidate_manifest(candidate_row)

    def _execute_cases(
        self,
        cases: Sequence[PreparedCase],
        *,
        max_new: int | None = None,
    ) -> tuple[dict[str, Any], ...]:
        if max_new is not None and (isinstance(max_new, bool) or not isinstance(max_new, int) or max_new <= 0):
            raise ValueError("max_new must be positive")
        if not cases:
            return ()
        if max_new is not None:
            cases = tuple(cases[:max_new])
        ordered_cases = tuple(cases)
        case_positions = {_case_id(case.key): index for index, case in enumerate(ordered_cases)}
        results: dict[str, dict[str, Any]] = {}
        failures: list[tuple[int, BaseException]] = []
        pauses: list[tuple[int, opencode_runner.QuotaPause]] = []
        candidate_rows: dict[str, Mapping[str, Any]] = {}
        job_values = {int(value) for value in self.plan.jobs.values()}
        if len(job_values) != 1 or any(value <= 0 for value in job_values):
            raise ValueError("plan jobs must define one positive global bound")
        worker_count = next(iter(job_values))
        active: dict[Any, PreparedCase] = {}
        next_index = 0
        scheduler_lock = threading.RLock()
        stop_event = threading.Event()

        def is_terminal_safety(record: Mapping[str, Any]) -> bool:
            return (
                record.get("apparatus_status") not in {"clean", None}
                or record.get("terminal_status") in {"apparatus", "secret_contamination"}
            )

        def publish_stop() -> None:
            with scheduler_lock:
                stop_event.set()
                for future in tuple(active):
                    if not future.done():
                        future.cancel()

        def execute(case: PreparedCase) -> tuple[str, dict[str, Any]]:
            try:
                self._validate_case_binding(case)
                before_snapshot = opencode_runner.snapshot_workspace(case.attempt.workspace)
                try:
                    runner_record, parsed, supplied_evidence = self._runner_call(case)
                except opencode_runner.QuotaPause as pause:
                    launch_evidence = self._quota_launch_evidence(case, pause)
                    self._append_launch_evidence(launch_evidence)
                    pause.launch_evidence = launch_evidence
                    raise
                except BaseException:
                    self._mark_attempted(case)
                    raise
                launch_evidence = self._launch_evidence_for_case(
                    case, runner_record, parsed, supplied_evidence
                )
                self._append_launch_evidence(launch_evidence)
                self._mark_attempted(case)
                record = self._finish_case(case, runner_record, parsed, before_snapshot)
            except opencode_runner.QuotaPause:
                publish_stop()
                raise
            except BaseException:
                publish_stop()
                raise
            if is_terminal_safety(record):
                publish_stop()
            return _case_id(case.key), record

        def submit_available(executor: ThreadPoolExecutor) -> None:
            nonlocal next_index
            with scheduler_lock:
                while (
                    not stop_event.is_set()
                    and next_index < len(ordered_cases)
                    and len(active) < worker_count
                ):
                    case = ordered_cases[next_index]
                    future = executor.submit(execute, case)
                    active[future] = case
                    next_index += 1

        def process_done(done: Iterable[Any]) -> None:
            with scheduler_lock:
                ordered_done = sorted(
                    (future for future in done if future in active),
                    key=lambda item: case_positions[_case_id(active[item].key)],
                )
            for future in ordered_done:
                with scheduler_lock:
                    case = active.pop(future)
                if future.cancelled():
                    continue
                position = case_positions[_case_id(case.key)]
                try:
                    case_id, record = future.result()
                except opencode_runner.QuotaPause as exc:
                    pauses.append((position, exc))
                    publish_stop()
                except BaseException as exc:
                    failures.append((position, exc))
                    publish_stop()
                else:
                    results[case_id] = record
                    candidate_row = record.get("_candidate_row")
                    if candidate_row is not None:
                        candidate_rows[case_id] = candidate_row
                    try:
                        self._stop_if_terminal_failure((record,))
                    except StageStopped as exc:
                        failures.append((position, exc))
                        publish_stop()

        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="opencode-pilot") as executor:
            submit_available(executor)
            while active:
                done, _pending = wait(tuple(active), return_when=FIRST_COMPLETED)
                process_done(done)
                submit_available(executor)

        for case in ordered_cases:
            case_id = _case_id(case.key)
            record = results.get(case_id)
            if record is not None and case_id in candidate_rows:
                candidate_row = record.pop("_candidate_row")
                self._append_candidate_manifest(candidate_row)
        if failures:
            first = sorted(failures, key=lambda item: item[0])[0][1]
            if isinstance(first, StageStopped):
                raise first
            raise StageStopped("OpenCode stage stopped on worker failure") from first
        if pauses:
            raise sorted(pauses, key=lambda item: item[0])[0][1]
        return tuple(
            results[case_id]
            for case_id in (_case_id(case.key) for case in ordered_cases)
            if case_id in results
        )

    def _stop_if_terminal_failure(self, records: Sequence[Mapping[str, Any]]) -> None:
        for record in records:
            if record.get("apparatus_status") not in {"clean", None} or record.get("terminal_status") in {"apparatus", "secret_contamination"}:
                raise StageStopped(f"stage stopped on apparatus terminal row: {_case_id(LogicalOutcomeKey.from_mapping(record))}")

    def run_stage(
        self,
        stage: str,
        *,
        max_new: int | None = None,
    ) -> tuple[dict[str, Any], ...] | dict[str, int] | FreshSpecHandoff:
        if stage not in STAGE_ORDER:
            raise ValueError(f"unknown stage: {stage}")
        if max_new is not None and (isinstance(max_new, bool) or not isinstance(max_new, int) or max_new <= 0):
            raise ValueError("max_new must be positive")
        if stage == "freeze_handoff":
            return self.freeze_handoff()
        if stage == "accounting":
            summary = self.audit()
            if summary["total"] != self.plan.counts["total"]:
                raise StageBarrierError(f"exact accounting is incomplete: {summary}")
            return summary
        if stage == "spec_remaining":
            records = self._record_map()
            tripwire = self._stage_keys("spec_tripwire")
            if any(key not in records for key in tripwire):
                raise StageBarrierError(
                    f"remaining specifications require the designated {len(tripwire)} specifications first"
                )
        if stage == "downstream_tripwire":
            records = self._record_map()
            if any(key not in records for key in self.plan.spec_keys):
                raise StageBarrierError(
                    f"downstream tripwire requires all {len(self.plan.spec_keys)} terminal specification rows"
                )
            if self._load_handoff() is None:
                raise StageBarrierError("downstream tripwire requires a hash-bound fresh handoff")
        if stage == "downstream_remaining":
            records = self._record_map()
            if any(key not in records for key in self.plan.spec_keys):
                raise StageBarrierError("remaining downstream keys require all terminal specifications")
            tripwire = self._stage_keys("downstream_tripwire")
            if any(key not in records for key in tripwire):
                raise StageBarrierError("remaining downstream keys require the designated subset first")
        persisted = self._record_map()
        if stage in {"spec_tripwire", "spec_remaining", "downstream_tripwire", "downstream_remaining"}:
            attempted_without_terminal = self._attempted_keys() - set(persisted)
            for key in self._stage_keys(stage):
                if key in attempted_without_terminal:
                    raise StageStopped(f"stage contains an attempted key without a terminal row: {_case_id(key)}")
            for key in self._stage_keys(stage):
                row = persisted.get(key)
                if (
                    row is not None
                    and not (
                        _is_resumable_timeout(row)
                        or _is_resumable_parse_failure(row)
                    )
                    and (
                        row.get("apparatus_status") not in {"clean", None}
                        or row.get("terminal_status")
                        in {"apparatus", "secret_contamination"}
                    )
                ):
                    raise StageStopped(f"stage has a terminal apparatus row: {_case_id(key)}")
        before = set(self._record_map())
        cases = self.prepare_stage(stage, max_new=max_new)
        executed = self._execute_cases(cases, max_new=max_new)
        after = self._record_map()
        records = tuple(
            after[key]
            for key in self.plan.logical_keys
            if key in after and key not in before
        )
        self._stop_if_terminal_failure(records or executed)
        return records

    def audit(self) -> dict[str, int]:
        return audit_terminal_accounting(self.plan, self.read_records())


def audit_terminal_accounting(plan: FullPilotPlan, rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    expected = set(plan.logical_keys)
    observed: list[LogicalOutcomeKey] = []
    for row in rows:
        if row.get("terminal") is not True:
            raise ValueError("terminal accounting received a non-terminal row")
        observed.append(LogicalOutcomeKey.from_mapping(row))
    if len(observed) != len(set(observed)) or set(observed) != expected:
        raise ValueError("terminal accounting has duplicate or missing logical keys")
    return dict(plan.counts)


def _dry_run_payload(plan: FullPilotPlan) -> dict[str, Any]:
    payload = plan.to_mapping(include_plan_hash=True)
    payload.update(
        {
            "dry_run": True,
            "logical_key_count": len(plan.logical_keys),
            "plan_sha256": plan.plan_sha256,
            "resume": "terminal logical keys are skipped; untouched keys only",
            "stop_on": ["apparatus", "safety", "persistence", "treatment_identity"],
            "continue_on": ["no_change", "wrong", "quality", "spec_unusable"],
            "candidate_manifest": {
                "alternate": {"base": "parent", "nonempty_only": True},
                "semantic": {"base": "gold", "nonempty_only": True},
            },
        }
    )
    return payload


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("value must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OpenCode Go DeepSeek frozen 30-capsule pilot controller")
    sub = parser.add_subparsers(dest="command", required=True)
    plan_parser = sub.add_parser("plan", help="print the frozen plan without model or Docker calls")
    plan_parser.add_argument("--dry-run", action="store_true")
    plan_parser.add_argument("--capsules", default=str(CAPSULE_SOURCE_PATH))
    plan_parser.add_argument("--callable-source", default=str(CALLABLE_SOURCE_PATH))
    plan_parser.add_argument("--image", default=DEFAULT_IMAGE)
    dry_parser = sub.add_parser("dry-run", help="print the frozen plan and mechanical gates")
    dry_parser.add_argument("--capsules", default=str(CAPSULE_SOURCE_PATH))
    dry_parser.add_argument("--callable-source", default=str(CALLABLE_SOURCE_PATH))
    dry_parser.add_argument("--image", default=DEFAULT_IMAGE)

    def add_runtime_args(runtime_parser: argparse.ArgumentParser) -> None:
        runtime_parser.add_argument("--root", required=True)
        runtime_parser.add_argument("--auth-file", required=True)
        runtime_parser.add_argument("--repo", required=True)
        runtime_parser.add_argument("--capsules", default=str(CAPSULE_SOURCE_PATH))
        runtime_parser.add_argument("--callable-source", default=str(CALLABLE_SOURCE_PATH))
        runtime_parser.add_argument("--image", default=DEFAULT_IMAGE)

    import_parser = sub.add_parser(
        "import-clean-spec",
        help="import hash-equivalent clean specification outcomes without another model call",
    )
    add_runtime_args(import_parser)
    import_parser.add_argument("--source-root", required=True)
    import_parser.add_argument("--capsule-sha", action="append", required=True)
    downstream_import_parser = sub.add_parser(
        "import-downstream",
        help="revalidate and import frozen downstream evidence without another model call",
    )
    add_runtime_args(downstream_import_parser)
    downstream_import_parser.add_argument("--source-root", required=True)
    downstream_import_parser.add_argument("--logical-key", action="append", required=True)
    prepare_parser = sub.add_parser("prepare", help="prepare one local stage; never invokes Docker")
    add_runtime_args(prepare_parser)
    prepare_parser.add_argument("--stage", choices=("spec_tripwire", "spec_remaining", "downstream_tripwire", "downstream_remaining"), required=True)
    run_parser = sub.add_parser("run-stage", help="run one explicitly selected stage")
    add_runtime_args(run_parser)
    run_parser.add_argument(
        "--stage",
        choices=("spec_tripwire", "spec_remaining", "freeze_handoff", "downstream_tripwire", "downstream_remaining"),
        required=True,
    )
    run_parser.add_argument("--max-new", type=_positive_int)
    audit_parser = sub.add_parser("audit", help="audit persisted terminal accounting")
    audit_parser.add_argument("--root", required=True)
    audit_parser.add_argument("--repo", required=True)
    audit_parser.add_argument("--capsules", default=str(CAPSULE_SOURCE_PATH))
    audit_parser.add_argument("--callable-source", default=str(CALLABLE_SOURCE_PATH))
    audit_parser.add_argument("--image", default=DEFAULT_IMAGE)
    args = parser.parse_args(argv)
    plan = build_full_pilot_plan(args.capsules, args.callable_source, image=args.image)
    if args.command in {"plan", "dry-run"}:
        print(json.dumps(_dry_run_payload(plan), ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    if args.command == "audit":
        controller = PilotController(plan, args.root, repo=args.repo)
        print(json.dumps({"plan_sha256": plan.plan_sha256, "accounting": controller.audit()}, sort_keys=True, indent=2))
        return 0
    controller = PilotController(plan, args.root, repo=args.repo, auth_file=args.auth_file)
    if args.command == "import-clean-spec":
        imported = controller.import_clean_spec_outcomes(args.source_root, args.capsule_sha)
        print(
            json.dumps(
                {
                    "plan_sha256": plan.plan_sha256,
                    "imported": len(imported),
                    "capsule_shas": list(args.capsule_sha),
                    "model_runs": 0,
                },
                sort_keys=True,
            )
        )
        return 0
    if args.command == "import-downstream":
        downstream_by_id = {
            _case_id(key): key
            for key in plan.alternate_keys + plan.semantic_keys
        }
        if len(args.logical_key) != len(set(args.logical_key)):
            raise ValueError("downstream import logical keys contain duplicates")
        try:
            keys = tuple(downstream_by_id[value] for value in args.logical_key)
        except KeyError as exc:
            raise ValueError(f"unknown downstream logical key: {exc.args[0]}") from exc
        imported = controller.import_downstream_outcomes(args.source_root, keys)
        print(
            json.dumps(
                {
                    "plan_sha256": plan.plan_sha256,
                    "imported": len(imported),
                    "logical_keys": list(args.logical_key),
                    "model_runs": 0,
                },
                sort_keys=True,
            )
        )
        return 0
    if args.command == "prepare":
        cases = controller.prepare_stage(args.stage)
        print(json.dumps({"stage": args.stage, "prepared": len(cases), "plan_sha256": plan.plan_sha256}, sort_keys=True))
        return 0
    try:
        result = (
            controller.run_stage(args.stage)
            if args.max_new is None
            else controller.run_stage(args.stage, max_new=args.max_new)
        )
    except QuotaPause as pause:
        print(
            json.dumps(
                {
                    "status": "quota_pause",
                    "stage": args.stage,
                    "signal_id": pause.evidence.signal_id,
                    "plan_sha256": plan.plan_sha256,
                    "evidence": pause.evidence.as_mapping(),
                },
                sort_keys=True,
            )
        )
        return QUOTA_PAUSE_EXIT_STATUS
    if isinstance(result, FreshSpecHandoff):
        payload = {"stage": args.stage, "handoff_sha256": result.file_sha256, "plan_sha256": plan.plan_sha256}
    else:
        payload = {"stage": args.stage, "terminal_rows": len(result), "plan_sha256": plan.plan_sha256}
    print(json.dumps(payload, sort_keys=True))
    return 0


__all__ = [
    "CALLABLE_SOURCE_PATH",
    "CALLABLE_SOURCE_SHA256",
    "CAPSULE_SOURCE_PATH",
    "CAPSULE_SOURCE_SHA256",
    "DEFAULT_IMAGE",
    "EXPERIMENT_ID",
    "FreshSpecHandoff",
    "FrozenCallableIdentity",
    "FrozenCapsule",
    "FullPilotPlan",
    "PilotController",
    "PilotError",
    "PersistenceError",
    "PreparedCase",
    "QUOTA_PAUSE_EXIT_STATUS",
    "SEMANTIC_ANGLES",
    "SourceBundle",
    "StageBarrierError",
    "StageStopped",
    "audit_terminal_accounting",
    "auth_string_values",
    "build_full_pilot_plan",
    "load_frozen_capsules",
    "main",
    "qwen_leaks",
    "sha256",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
