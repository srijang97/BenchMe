"""Immutable logical outcomes and append-only pipeline event evidence."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import re
import time
from typing import Any, Iterator

try:  # pragma: no cover - supports both package and script-style imports
    from .experiment import experiment_root, validate_experiment_id
    from .inference import canonical_json_bytes
except ImportError:  # pragma: no cover
    from experiment import experiment_root, validate_experiment_id  # type: ignore
    from inference import canonical_json_bytes  # type: ignore


_CAPSULE_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_KEY_SEPARATOR_RE = re.compile(r"[^a-z0-9]+")
_CREDENTIAL_URL_RE = re.compile(
    r"(?i)[a-z][a-z0-9+.-]*://[^/\s@]+@"
    r"|[?&](?:token|password|passwd|secret|api[_-]?key|access[_-]?key|authorization)=[^&\s]+"
)
_AUTHORIZATION_HEADER_VALUE_RE = re.compile(
    r"(?i)\b(?:authorization|auth[ _-]*header)\s*[:=]\s*(?:bearer|basic)\s+\S+"
)
_AUTHORIZATION_SCHEME_VALUE_RE = re.compile(
    r"(?i)\b(?:bearer|basic)\s+(?=\S*[0-9._~+/=-])\S+"
)
_PEM_PRIVATE_KEY_RE = re.compile(r"(?i)-----BEGIN [^-]*PRIVATE KEY-----")
_RAW_CONTENT_KEYS = {
    "rawrequest",
    "rawrequestbody",
    "rawrequestcontent",
    "rawrequesttext",
    "rawresponse",
    "rawresponsebody",
    "rawresponsecontent",
    "rawresponsetext",
    "requestbody",
    "requestbodycontent",
    "requestbodytext",
    "responsebody",
    "responsebodycontent",
    "responsebodytext",
    "transcript",
    "transcriptbody",
    "transcriptcontent",
    "transcripttext",
}
_BODY_PARENT_KEYS = {"rawrequest", "rawresponse", "request", "response", "transcript"}
_HASH_REFERENCE_KEYS = {"rawresponsesha256", "transcriptsha256"}
_SECRET_KEY_NAMES = {
    "accesskey",
    "apikey",
    "auth",
    "authheader",
    "authorization",
    "authorizationheader",
    "basicauthorization",
    "credential",
    "credentials",
    "password",
    "passwd",
    "privatekey",
    "secret",
    "secretkey",
    "sshkey",
    "token",
    "accesstoken",
    "apitoken",
    "authtoken",
    "bearertoken",
    "clientsecret",
    "refreshtoken",
}
_COMPOSITE_STATUS_KEYS = {"status", "overallstatus", "compositestatus", "outcomestatus"}
_OUTCOME_STATUS_KEYS = (
    "apparatus_status",
    "structural_status",
    "substantive_status",
    "hidden_status",
)
_OUTCOME_TELEMETRY_KEYS = ("queue_ms", "request_id", "seed")


@dataclass(frozen=True, slots=True)
class LogicalOutcomeKey:
    """The immutable identity of one generator outcome."""

    experiment_id: str
    capsule_sha: str
    family: str
    sample_index: int

    def __post_init__(self) -> None:
        validate_experiment_id(self.experiment_id)
        if not isinstance(self.capsule_sha, str) or not _CAPSULE_SHA_RE.fullmatch(self.capsule_sha):
            raise ValueError("capsule_sha must be a lowercase 40-character commit SHA")
        validate_experiment_id(self.family)
        if isinstance(self.sample_index, bool) or not isinstance(self.sample_index, int):
            raise TypeError("sample_index must be a non-negative integer")
        if self.sample_index < 0:
            raise ValueError("sample_index must be a non-negative integer")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "LogicalOutcomeKey":
        if not isinstance(value, Mapping):
            raise TypeError("outcome must be a mapping")
        fields = ("experiment_id", "capsule_sha", "family", "sample_index")
        missing = [field for field in fields if field not in value]
        if missing:
            raise ValueError(f"outcome is missing logical identity fields: {missing}")
        return cls(*(value[field] for field in fields))

    def as_mapping(self) -> dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "capsule_sha": self.capsule_sha,
            "family": self.family,
            "sample_index": self.sample_index,
        }


def _normalize_key(key: str) -> str:
    return _KEY_SEPARATOR_RE.sub("", key.casefold())


def _is_secret_key(normalized_key: str) -> bool:
    return normalized_key in _SECRET_KEY_NAMES


def _is_secret_value(value: str) -> bool:
    return bool(
        _AUTHORIZATION_HEADER_VALUE_RE.search(value)
        or _AUTHORIZATION_SCHEME_VALUE_RE.search(value)
        or _PEM_PRIVATE_KEY_RE.search(value)
        or _CREDENTIAL_URL_RE.search(value)
    )


def _validate_record_data(
    value: Any,
    *,
    field_name: str = "record",
    parent_key: str | None = None,
) -> None:
    if isinstance(value, str):
        if _is_secret_value(value):
            raise ValueError(f"{field_name} contains a secret-bearing or credential-bearing value")
    elif isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{field_name} mapping keys must be strings")
            normalized_key = _normalize_key(key)
            if (
                normalized_key in _RAW_CONTENT_KEYS
                or (normalized_key == "body" and parent_key in _BODY_PARENT_KEYS)
            ) and child is not None:
                raise ValueError(f"{field_name} must keep raw content hash-addressed")
            if _is_secret_key(normalized_key) and child is not None:
                raise ValueError(f"{field_name}.{key} contains a non-null secret-bearing key")
            if isinstance(child, str) and _is_secret_value(child):
                raise ValueError(
                    f"{field_name}.{key} contains a secret-bearing or credential-bearing value"
                )
            if normalized_key in _HASH_REFERENCE_KEYS and child is not None:
                if not isinstance(child, str) or not _SHA256_RE.fullmatch(child):
                    raise ValueError(f"{field_name}.{key} must be a lowercase SHA-256 reference")
            _validate_record_data(
                child,
                field_name=f"{field_name}.{key}",
                parent_key=normalized_key,
            )
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _validate_record_data(
                child,
                field_name=f"{field_name}[{index}]",
                parent_key=parent_key,
            )


def _validate_record(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError("outcome/event must be a mapping")
    record = dict(value)
    _validate_record_data(record)
    canonical_json_bytes(record)
    return record


def _validate_outcome(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError("outcome must be a mapping")
    record = dict(value)
    normalized_top_level = {_normalize_key(key) for key in record if isinstance(key, str)}
    if normalized_top_level & _COMPOSITE_STATUS_KEYS:
        raise ValueError("outcome cannot contain a composite status field")
    required = (*_OUTCOME_STATUS_KEYS, *_OUTCOME_TELEMETRY_KEYS)
    missing = [field for field in required if field not in record]
    if missing:
        raise ValueError(f"outcome is missing required fields: {missing}")
    for field in _OUTCOME_STATUS_KEYS:
        _validate_status(field, record[field])
    _validate_record_data(record)
    canonical_json_bytes(record)
    return record


@contextmanager
def _locked(lock_path: Path) -> Iterator[None]:
    """Hold a small cross-process advisory lock for one append operation."""

    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+b") as handle:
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
        else:  # pragma: no cover - exercised on POSIX CI
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@dataclass(frozen=True, slots=True)
class OutcomeStore:
    """Write-once logical outcomes and flushed append-only session events."""

    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root))

    @property
    def events_path(self) -> Path:
        return self.root / "events.jsonl"

    @property
    def events_lock_path(self) -> Path:
        return self.root / "events.jsonl.lock"

    def _outcome_path(self, key: LogicalOutcomeKey) -> Path:
        return (
            experiment_root(key.experiment_id, output_root=self.root)
            / "outcomes"
            / key.family
            / key.capsule_sha
            / f"{key.sample_index}.json"
        )

    @staticmethod
    def _ensure_directory_tree(path: Path, anchor: Path) -> None:
        if anchor.is_symlink():
            raise ValueError("pipeline output root must not be a symlink")
        anchor.mkdir(parents=True, exist_ok=True)
        current = anchor
        for part in path.relative_to(anchor).parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("pipeline output path must not contain a symlink")
            current.mkdir(exist_ok=True)

    def create(self, outcome: Mapping[str, Any]) -> Path:
        """Create one canonical logical record without permitting replacement."""

        record = _validate_outcome(outcome)
        key = LogicalOutcomeKey.from_mapping(record)
        path = self._outcome_path(key)
        self._ensure_directory_tree(path.parent, experiment_root(key.experiment_id, output_root=self.root))
        encoded = canonical_json_bytes(record) + b"\n"
        with open(path, "xb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        return path

    def append_event(self, event: Mapping[str, Any]) -> Path:
        """Append one canonical event while holding the store-wide lock."""

        record = _validate_record(event)
        path = self.events_path
        self._ensure_directory_tree(self.root, self.root)
        with _locked(self.events_lock_path):
            with open(path, "ab") as handle:
                handle.write(canonical_json_bytes(record) + b"\n")
                handle.flush()
                os.fsync(handle.fileno())
        return path


def _validate_status(name: str, value: str | None) -> str | None:
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise ValueError(f"{name} must be a non-empty string or null")
    return value


def classify_outcome(
    apparatus_status: str | None = None,
    structural_status: str | None = None,
    substantive_status: str | None = None,
    hidden_status: str | None = None,
) -> dict[str, str | None]:
    """Return four independent status dimensions without a composite verdict."""

    return {
        "apparatus_status": _validate_status("apparatus_status", apparatus_status),
        "structural_status": _validate_status("structural_status", structural_status),
        "substantive_status": _validate_status("substantive_status", substantive_status),
        "hidden_status": _validate_status("hidden_status", hidden_status),
    }


__all__ = ["LogicalOutcomeKey", "OutcomeStore", "classify_outcome"]
