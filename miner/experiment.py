"""Safe, append-only evidence storage for provider inference experiments.

The controller owns this module's filesystem writes. Provider workers return
in-memory results; they do not call these helpers or write repository files.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import uuid


EXPERIMENT_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
_EXPERIMENT_ID_RE = re.compile(EXPERIMENT_ID_PATTERN)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----", re.S)
_URL_CREDENTIALS_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/\s@]+@")
_INLINE_SECRET_RE = re.compile(
    r"(?i)(\b(?:token|password|passwd|secret|api[_-]?key|access[_-]?key)\s*[=:]\s*)[^\s,;]+"
)
_BEARER_RE = re.compile(r"(?i)(\bBearer\s+)[^\s,;]+")
_SECRET_KEY_RE = re.compile(
    r"(?i)(?:token|password|passwd|secret|private[_-]?key|ssh[_-]?key|api[_-]?key|"
    r"access[_-]?key|authorization|cookie|credential|bearer)"
)
_COMMAND_KEYS = {"args", "argv", "command", "command_args", "command_line"}
_SENSITIVE_FLAGS = re.compile(
    r"(?i)^(?:--?(?:token|password|passwd|secret|api[_-]?key|access[_-]?key|"
    r"private[_-]?key|ssh[_-]?key|credential|authorization)|-i)$"
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_ROOT = Path(__file__).resolve().parent / "out" / "inference"
INFERENCE_OUTPUT_ROOT = DEFAULT_OUTPUT_ROOT
_DEVICE_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}
_WINDOWS_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_REDACTED = "[REDACTED]"


class RawCollisionError(ValueError):
    """The same digest path exists but contains different bytes."""


def validate_experiment_id(experiment_id: str) -> str:
    """Validate and return an experiment ID safe as one path component."""

    if not isinstance(experiment_id, str) or not _EXPERIMENT_ID_RE.fullmatch(experiment_id):
        raise ValueError("experiment_id must match the exact safe ID pattern")
    device_stem = experiment_id.split(".", 1)[0].rstrip(" .").upper()
    if device_stem in _DEVICE_NAMES:
        raise ValueError("experiment_id must not name a Windows device")
    if Path(experiment_id).is_absolute() or "/" in experiment_id or "\\" in experiment_id:
        raise ValueError("experiment_id must be one safe path component")
    return experiment_id


def _validate_uuid4(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not _UUID_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a canonical UUID4")
    parsed = uuid.UUID(value)
    if parsed.version != 4 or parsed.variant != uuid.RFC_4122 or str(parsed) != value:
        raise ValueError(f"{field_name} must be a canonical UUID4")
    return value


def new_run_id() -> str:
    """Return a fresh canonical RFC-4122 UUID4 run identity."""

    return str(uuid.uuid4())


def new_request_id() -> str:
    """Return a fresh canonical RFC-4122 UUID4 logical-request identity."""

    return str(uuid.uuid4())


def pilot_seed(prompt_sha256: str, sample_index: int) -> int:
    """Derive the pre-registered deterministic Qwen pilot seed."""

    material = (
        "benchme-qwen-pilot-v1\0"
        + prompt_sha256
        + "\0"
        + str(sample_index)
    ).encode("utf-8")
    return int.from_bytes(hashlib.sha256(material).digest()[:4], "big") & 0x7fffffff


def experiment_root(experiment_id: str, *, output_root: Path | str | None = None) -> Path:
    """Return ``<output_root>/<experiment_id>`` without normalizing user IDs."""

    validate_experiment_id(experiment_id)
    base = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    root = base / experiment_id
    try:
        if root.is_symlink() or root.resolve().parent != base.resolve():
            raise ValueError("experiment root must remain under output_root")
    except (OSError, RuntimeError) as exc:
        raise ValueError("experiment root cannot be resolved safely") from exc
    return root


def _redact_string(value: str) -> str:
    value = _PRIVATE_KEY_RE.sub(_REDACTED, value)
    value = _URL_CREDENTIALS_RE.sub(r"\1", value)
    value = _INLINE_SECRET_RE.sub(rf"\1{_REDACTED}", value)
    value = _BEARER_RE.sub(rf"\1{_REDACTED}", value)
    return value


def _redact_command_args(values: Iterable[object]) -> list[object]:
    redacted = []
    redact_next = False
    for value in values:
        if not isinstance(value, str):
            redacted.append(_redact_value(value))
            redact_next = False
            continue
        if redact_next:
            redacted.append(_REDACTED)
            redact_next = False
            continue
        if _SENSITIVE_FLAGS.fullmatch(value):
            redacted.append(value)
            redact_next = True
            continue
        if "=" in value:
            flag, _separator, _secret = value.partition("=")
            if _SENSITIVE_FLAGS.fullmatch(flag):
                redacted.append(f"{flag}={_REDACTED}")
                continue
        redacted.append(_redact_string(value))
    return redacted


def _redact_value(value: object, *, key: str | None = None) -> object:
    if value is None:
        return None
    if isinstance(value, Path):
        value = str(value)
    if key is not None and _SECRET_KEY_RE.search(key):
        return _REDACTED
    if isinstance(value, Mapping):
        return {str(child_key): _redact_value(child_value, key=str(child_key)) for child_key, child_value in value.items()}
    if isinstance(value, (list, tuple)):
        if key in _COMMAND_KEYS:
            return _redact_command_args(value)
        return [_redact_value(child) for child in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def _run_record(experiment_id: str, run_id: str, metadata: Mapping[str, object] | None) -> dict[str, object]:
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, Mapping):
        raise TypeError("metadata must be a mapping")
    record = _redact_value(metadata)
    if not isinstance(record, dict):
        raise TypeError("metadata must be a JSON object")
    record.update(
        {
            "schema_version": 1,
            "experiment_id": experiment_id,
            "run_id": run_id,
        }
    )
    record.setdefault("started_at", datetime.now(timezone.utc).isoformat())
    record.setdefault("git", {"commit": None, "dirty": None})
    record.setdefault("recipe", {"name": None, "hash": None})
    record.setdefault("model", {"repository": None, "revision": None, "served_model_alias": None})
    record.setdefault("server", {"api": None, "base_url": None})
    record.setdefault("capsule_source", {"path": None, "hash": None})
    record.setdefault("requested_jobs", None)
    record.setdefault("instance_type", None)
    record.setdefault("instance_price_usd_per_hour", None)
    record.setdefault("command_args", [])
    record.setdefault("runtime_versions", {})
    return record


@dataclass(frozen=True)
class RunStore:
    """Paths and controller-side operations for one process invocation."""

    experiment_id: str
    run_id: str
    experiment_dir: Path
    run_dir: Path
    run_json_path: Path
    calls_path: Path
    raw_dir: Path

    @property
    def run_json(self) -> Path:
        return self.run_json_path

    @property
    def calls_jsonl(self) -> Path:
        return self.calls_path

    def new_request_id(self) -> str:
        return new_request_id()

    def append_attempts(self, attempts: Iterable[Mapping[str, object]]) -> int:
        return append_attempts(self.calls_path, attempts)

    def store_raw(self, value: str | bytes) -> str:
        relative_dir = Path("miner/out/inference") / self.experiment_id / "runs" / self.run_id / "raw"
        return store_raw(self.raw_dir, value, repo_relative_dir=relative_dir)


def start_run(
    experiment_id: str,
    metadata: Mapping[str, object] | None = None,
    *,
    output_root: Path | str | None = None,
    run_id: str | None = None,
) -> RunStore:
    """Create one isolated run directory and its immutable ``run.json``.

    ``run.json`` uses exclusive creation. A caller may supply a canonical UUID4
    only for deterministic recovery/tests; normal invocations generate one.
    """

    validate_experiment_id(experiment_id)
    chosen_run_id = new_run_id() if run_id is None else _validate_uuid4(run_id, "run_id")
    root = experiment_root(experiment_id, output_root=output_root)
    run_dir = root / "runs" / chosen_run_id
    run_json_path = run_dir / "run.json"
    calls_path = run_dir / "calls.jsonl"
    raw_dir = run_dir / "raw"

    directories = (root / "patches", root / "specs", root / "runs", root / "probes", run_dir, raw_dir)
    for directory in directories:
        if directory.is_symlink():
            raise ValueError("run path must not contain a symlink")
        directory.mkdir(parents=True, exist_ok=True)

    record = _run_record(experiment_id, chosen_run_id, metadata)
    encoded = json.dumps(
        record,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ) + "\n"
    with open(run_json_path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)
        handle.flush()
    with open(calls_path, "x", encoding="utf-8", newline="\n"):
        pass

    return RunStore(
        experiment_id=experiment_id,
        run_id=chosen_run_id,
        experiment_dir=root,
        run_dir=run_dir,
        run_json_path=run_json_path,
        calls_path=calls_path,
        raw_dir=raw_dir,
    )


create_run = start_run


_MANDATORY_ATTEMPT_FIELDS = {
    "schema_version",
    "experiment_id",
    "run_id",
    "request_id",
    "attempt",
    "timestamp",
    "prompt_sha256",
    "schema_sha256",
    "recipe_hash",
    "outcome",
    "retry_count",
}


def _raw_digest(value: str | bytes) -> bytes:
    if isinstance(value, str):
        return value.encode("utf-8")
    if isinstance(value, bytes):
        return value
    raise TypeError("raw output must be text or UTF-8 bytes")


def _filesystem_path(path: Path | str) -> str | Path:
    """Canonicalize a filesystem path, using Windows extended syntax when long."""

    if os.name != "nt":
        return Path(os.path.abspath(os.fspath(path)))
    raw = os.fspath(path)
    if raw.startswith("\\\\?\\"):
        return raw
    candidate = os.path.abspath(raw)
    if candidate.startswith("\\\\?\\"):
        return candidate
    if len(candidate) < 248:
        return candidate
    if candidate.startswith("\\\\"):
        return "\\\\?\\UNC\\" + candidate[2:]
    return "\\\\?\\" + candidate


def _reject_reparse_stat(stat_result: object, display_path: object) -> None:
    """Reject symlinks and Windows reparse points from an lstat result."""

    if stat.S_ISLNK(getattr(stat_result, "st_mode", 0)):
        raise ValueError(f"path must not be a symlink: {display_path}")
    attributes = getattr(stat_result, "st_file_attributes", 0)
    if os.name == "nt" and attributes & _WINDOWS_REPARSE_POINT:
        raise ValueError(f"path must not be a reparse point: {display_path}")


def _windows_path_components(path: Path | str) -> Iterable[Path]:
    native = _filesystem_path(path)
    if os.name == "nt":
        pure = PureWindowsPath(os.fspath(native))
        parts = pure.parts
        current = PureWindowsPath(parts[0])
        yield Path(str(current))
        for part in parts[1:]:
            current /= part
            yield Path(str(current))
        return
    candidate = Path(native)
    parts = candidate.parts
    current = Path(parts[0])
    yield current
    for part in parts[1:]:
        current /= part
        yield current


def _reject_reparse_points(path: Path | str) -> None:
    """lstat every existing component and fail closed on link/reparse paths."""

    for component in _windows_path_components(path):
        native = _filesystem_path(component)
        try:
            stat_result = os.lstat(native)
        except FileNotFoundError:
            break
        except OSError as exc:
            raise ValueError(f"cannot inspect path component: {component}") from exc
        _reject_reparse_stat(stat_result, component)


def _validate_attempt(row: Mapping[str, object]) -> dict[str, object]:
    if not isinstance(row, Mapping):
        raise ValueError("attempt must be a mapping")
    missing = _MANDATORY_ATTEMPT_FIELDS - set(row)
    if missing:
        raise ValueError(f"attempt is missing mandatory fields: {sorted(missing)}")
    candidate = dict(row)
    schema_version = candidate["schema_version"]
    if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version <= 0:
        raise ValueError("schema_version must be a positive integer")
    validate_experiment_id(candidate["experiment_id"])
    _validate_uuid4(candidate["run_id"], "run_id")
    _validate_uuid4(candidate["request_id"], "request_id")
    attempt = candidate["attempt"]
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt <= 0:
        raise ValueError("attempt must be a positive integer")
    retry_count = candidate["retry_count"]
    if isinstance(retry_count, bool) or not isinstance(retry_count, int) or retry_count < 0:
        raise ValueError("retry_count must be a non-negative integer")
    if not isinstance(candidate["timestamp"], str) or not candidate["timestamp"].strip():
        raise ValueError("timestamp must be a non-empty string")
    for field_name in ("prompt_sha256", "schema_sha256", "recipe_hash"):
        value = candidate[field_name]
        if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
            raise ValueError(f"{field_name} must be a lowercase SHA-256 hex digest")
    if not isinstance(candidate["outcome"], str) or not candidate["outcome"].strip():
        raise ValueError("outcome must be a non-empty string")
    try:
        json.dumps(candidate, ensure_ascii=False, allow_nan=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"attempt is not canonical JSON data: {exc}") from exc
    return candidate


def append_attempts(calls_path: Path | str, attempts: Iterable[Mapping[str, object]]) -> int:
    """Validate all rows, then append canonical one-line UTF-8 JSON records."""

    validated = [_validate_attempt(row) for row in attempts]
    path = Path(calls_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for row in validated:
            encoded = json.dumps(
                row,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            handle.write(encoded + "\n")
        handle.flush()
    return len(validated)


def _relative_raw_path(target: Path, raw_root: Path, repo_relative_dir: Path | None) -> str:
    if repo_relative_dir is not None:
        if repo_relative_dir.is_absolute() or ".." in repo_relative_dir.parts:
            raise ValueError("repo-relative raw path must not escape")
        return (repo_relative_dir / target.name).as_posix()
    try:
        return target.resolve().relative_to(_REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return (Path(raw_root.name) / target.name).as_posix()


def store_raw(
    raw_root: Path | str,
    value: str | bytes,
    *,
    repo_relative_dir: Path | str | None = None,
) -> str:
    """Exclusively store exact bytes at ``raw/<sha256>.txt`` and deduplicate safely."""

    data = _raw_digest(value)
    digest = hashlib.sha256(data).hexdigest()
    root = Path(raw_root)
    _reject_reparse_points(root)
    os.makedirs(_filesystem_path(root), exist_ok=True)
    _reject_reparse_points(root)
    target = root / f"{digest}.txt"
    _reject_reparse_points(target)
    try:
        with open(_filesystem_path(target), "xb") as handle:
            handle.write(data)
            handle.flush()
    except FileExistsError:
        _reject_reparse_points(target)
        try:
            with open(_filesystem_path(target), "rb") as handle:
                existing = handle.read()
        except (OSError, IsADirectoryError) as exc:
            raise RawCollisionError(f"raw output hash collision at {target}") from exc
        if existing != data:
            raise RawCollisionError(f"raw output hash collision at {target}")
    relative_dir = None if repo_relative_dir is None else Path(repo_relative_dir)
    return _relative_raw_path(target, root, relative_dir)
