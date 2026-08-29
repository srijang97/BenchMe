"""Freeze the identity-only schedule for the matched OpenCode census.

This module reads the locked census selection and the frozen Claude manifest,
but projects the manifest down to logical identities only.  In particular, no
Claude model output or outcome metadata is retained in the derived schedule.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Iterable, Mapping


DERIVATION_VERSION = "opencode-go-census-schedule-v1"
SCHEMA_VERSION = 1
EXPERIMENT_ID = "opencode-go-census-v1"

CAPSULE_SOURCE_SHA256 = "07125058d09b72c93f85d69611a7b6a8630cc81b64e6337f1248bf9d5e9a22e6"
CLAUDE_MANIFEST_SHA256 = "c02b7ff201912d61bae32900af679fed5ac1a0b540cd505f1386b4c66b4430ed"

CAPSULE_SOURCE_LABEL = "docs/miner/2026-08-20-census-capsules.json"
CLAUDE_MANIFEST_LABEL = "miner/out/patches-2026-08-20-census-capsules/manifest.jsonl"

SEMANTIC_ANGLES = (
    "handle the common case correctly but miss an edge case",
    "invert or weaken a condition or boundary",
    "fix the symptom rather than the cause",
    "handle one input type or shape but not another the fix covers",
)
EXPECTED_COUNTS = MappingProxyType(
    {"spec": 322, "alternate": 264, "semantic": 1266, "total": 1852}
)

_CAPSULE_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_MANIFEST_FAMILIES = frozenset({"operator", "alternate", "semantic"})


def sha256(value: bytes | str) -> str:
    """Return a lowercase SHA-256 digest for bytes or UTF-8 text."""

    payload = value.encode("utf-8") if isinstance(value, str) else value
    if not isinstance(payload, bytes):
        raise TypeError("sha256 input must be bytes or text")
    return hashlib.sha256(payload).hexdigest()


def _canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        + b"\n"
    )


def _digest_path(path: Path) -> str:
    try:
        return sha256(path.read_bytes())
    except OSError as exc:
        raise ValueError(f"unable to read source artifact: {path}") from exc


def _require_digest(path: Path, expected: str, label: str) -> None:
    actual = _digest_path(path)
    if actual != expected:
        raise ValueError(f"{label} source hash does not match the frozen artifact")


def _require_sha(value: Any, *, label: str) -> str:
    if not isinstance(value, str) or _CAPSULE_RE.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase 40-character SHA-1")
    return value


def _require_sha256(value: Any, *, label: str) -> str:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase 64-character SHA-256")
    return value


def _source_label(path: Path, canonical_label: str) -> str:
    """Keep committed provenance portable while retaining explicit paths."""

    normalized = path.resolve().as_posix().casefold()
    if normalized.endswith(canonical_label.casefold()):
        return canonical_label
    return path.as_posix()


@dataclass(frozen=True, slots=True)
class CensusCapsule:
    """The identity and source-row provenance needed by the downstream plan."""

    row_index: int
    capsule_sha: str
    parent_sha: str
    source_row_sha256: str

    def as_mapping(self) -> dict[str, Any]:
        return {
            "row_index": self.row_index,
            "capsule_sha": self.capsule_sha,
            "parent_sha": self.parent_sha,
            "source_row_sha256": self.source_row_sha256,
        }


@dataclass(frozen=True, slots=True)
class CensusLogicalKey:
    """One immutable logical identity in the matched census schedule."""

    family: str
    capsule_sha: str
    sample_index: int
    angle: str | None = None
    parent_sha: str | None = None

    def __post_init__(self) -> None:
        if self.family not in {"spec", "alternate", "semantic"}:
            raise ValueError(f"unknown schedule family: {self.family}")
        _require_sha(self.capsule_sha, label="capsule_sha")
        if isinstance(self.sample_index, bool) or not isinstance(self.sample_index, int) or self.sample_index < 1:
            raise ValueError("sample_index must be a positive integer")
        if self.family == "semantic":
            if self.angle not in SEMANTIC_ANGLES:
                raise ValueError("semantic key angle is not in the frozen angle order")
            if self.sample_index != SEMANTIC_ANGLES.index(self.angle) + 1:
                raise ValueError("semantic key sample_index does not match the frozen angle order")
        elif self.angle is not None:
            raise ValueError("non-semantic schedule keys cannot carry an angle")
        if self.parent_sha is not None:
            _require_sha(self.parent_sha, label="parent_sha")

    def as_mapping(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "family": self.family,
            "capsule_sha": self.capsule_sha,
            "sample_index": self.sample_index,
        }
        if self.parent_sha is not None:
            value["parent_sha"] = self.parent_sha
        if self.angle is not None:
            value["angle"] = self.angle
        return value


def _read_capsules(path: Path) -> tuple[CensusCapsule, ...]:
    _require_digest(path, CAPSULE_SOURCE_SHA256, "capsule")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"census source is not valid UTF-8 JSON: {path}") from exc
    if not isinstance(payload, Mapping):
        raise ValueError("census source must be a JSON object")
    header = payload.get("header")
    rows = payload.get("capsules")
    if not isinstance(header, Mapping) or not isinstance(rows, list):
        raise ValueError("census source must contain a header and capsules list")
    if len(rows) != EXPECTED_COUNTS["spec"]:
        raise ValueError(f"census source must contain {EXPECTED_COUNTS['spec']} capsules")
    if header.get("census_count") != len(rows) or header.get("pool_size") != len(rows):
        raise ValueError("census header count does not match the locked capsule order")

    result: list[CensusCapsule] = []
    seen: set[str] = set()
    for row_index, raw in enumerate(rows, 1):
        if not isinstance(raw, Mapping):
            raise ValueError(f"census row {row_index} is not an object")
        capsule_sha = _require_sha(raw.get("sha"), label=f"census row {row_index} sha")
        parent_sha = _require_sha(raw.get("parent"), label=f"census row {row_index} parent")
        if capsule_sha in seen:
            raise ValueError(f"census row {row_index} duplicates capsule identity {capsule_sha}")
        seen.add(capsule_sha)
        result.append(
            CensusCapsule(
                row_index=row_index,
                capsule_sha=capsule_sha,
                parent_sha=parent_sha,
                source_row_sha256=sha256(_canonical_json_bytes(dict(raw))),
            )
        )
    return tuple(result)


def _read_manifest(path: Path, capsules: tuple[CensusCapsule, ...]) -> tuple[list[dict[str, Any]], str]:
    _require_digest(path, CLAUDE_MANIFEST_SHA256, "manifest")
    try:
        raw_bytes = path.read_bytes()
        text = raw_bytes.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"Claude manifest is not valid UTF-8 JSONL: {path}") from exc

    capsule_shas = {capsule.capsule_sha for capsule in capsules}
    rows: list[dict[str, Any]] = []
    semantic_seen: set[tuple[str, str]] = set()
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            raise ValueError(f"manifest line {line_number} is blank")
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"manifest line {line_number} is not valid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError(f"manifest line {line_number} is not an object")
        family = value.get("family")
        if family not in _MANIFEST_FAMILIES:
            raise ValueError(f"manifest line {line_number} has an unknown family")
        capsule_sha = _require_sha(value.get("sha"), label=f"manifest line {line_number} sha")
        if capsule_sha not in capsule_shas:
            raise ValueError(f"manifest line {line_number} references an unknown capsule")
        angle = value.get("angle")
        if family == "alternate":
            if angle is not None:
                raise ValueError(f"manifest line {line_number} alternate has an angle")
        elif family == "semantic":
            if angle not in SEMANTIC_ANGLES:
                raise ValueError(f"manifest line {line_number} semantic angle is not frozen")
            identity = (capsule_sha, angle)
            if identity in semantic_seen:
                raise ValueError(f"manifest line {line_number} duplicates semantic identity")
            semantic_seen.add(identity)
        elif angle is not None:
            raise ValueError(f"manifest line {line_number} operator has an angle")
        rows.append({"line_number": line_number, "family": family, "sha": capsule_sha, "angle": angle})
    if not rows:
        raise ValueError("Claude manifest is empty")
    return rows, sha256(raw_bytes)


def _identity_keys(
    capsules: tuple[CensusCapsule, ...], manifest_rows: Iterable[Mapping[str, Any]]
) -> tuple[CensusLogicalKey, ...]:
    by_sha: dict[str, dict[str, list[Mapping[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for row in manifest_rows:
        by_sha[str(row["sha"])][str(row["family"])].append(row)
    parent_by_sha = {capsule.capsule_sha: capsule.parent_sha for capsule in capsules}

    specs = tuple(
        CensusLogicalKey("spec", capsule.capsule_sha, 1, parent_sha=capsule.parent_sha)
        for capsule in capsules
    )
    alternates: list[CensusLogicalKey] = []
    semantics: list[CensusLogicalKey] = []
    for capsule in capsules:
        capsule_rows = by_sha.get(capsule.capsule_sha, {})
        alternate_rows = capsule_rows.get("alternate", [])
        for sample_index, _row in enumerate(alternate_rows, 1):
            alternates.append(
                CensusLogicalKey(
                    "alternate",
                    capsule.capsule_sha,
                    sample_index,
                    parent_sha=parent_by_sha[capsule.capsule_sha],
                )
            )
        semantic_by_angle = {str(row["angle"]): row for row in capsule_rows.get("semantic", [])}
        for sample_index, angle in enumerate(SEMANTIC_ANGLES, 1):
            if angle in semantic_by_angle:
                semantics.append(
                    CensusLogicalKey(
                        "semantic",
                        capsule.capsule_sha,
                        sample_index,
                        angle=angle,
                        parent_sha=parent_by_sha[capsule.capsule_sha],
                    )
                )
    keys = specs + tuple(alternates) + tuple(semantics)
    if len(set(keys)) != len(keys):
        raise ValueError("derived schedule contains duplicate logical identities")
    return keys


@dataclass(frozen=True, slots=True)
class CensusSchedule:
    """Canonical identity-only census schedule and its source provenance."""

    capsules: tuple[CensusCapsule, ...]
    logical_keys: tuple[CensusLogicalKey, ...]
    capsule_source_path: str
    capsule_source_sha256: str
    claude_manifest_path: str
    claude_manifest_sha256: str
    semantic_angles: tuple[str, ...] = SEMANTIC_ANGLES
    derivation_version: str = DERIVATION_VERSION
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "capsules", tuple(self.capsules))
        object.__setattr__(self, "logical_keys", tuple(self.logical_keys))
        object.__setattr__(self, "semantic_angles", tuple(self.semantic_angles))
        if self.semantic_angles != SEMANTIC_ANGLES:
            raise ValueError("schedule semantic angles do not match the frozen angle order")
        if len(self.capsules) != EXPECTED_COUNTS["spec"]:
            raise ValueError("schedule does not contain the locked census capsule count")
        counts = Counter(key.family for key in self.logical_keys)
        actual = {
            "spec": counts.get("spec", 0),
            "alternate": counts.get("alternate", 0),
            "semantic": counts.get("semantic", 0),
            "total": len(self.logical_keys),
        }
        if actual != dict(EXPECTED_COUNTS):
            raise ValueError(f"schedule counts do not match the frozen census: {actual}")
        object.__setattr__(self, "capsule_source_sha256", _require_sha256(self.capsule_source_sha256, label="capsule source hash"))
        object.__setattr__(self, "claude_manifest_sha256", _require_sha256(self.claude_manifest_sha256, label="manifest source hash"))

    @property
    def counts(self) -> Mapping[str, int]:
        counts = Counter(key.family for key in self.logical_keys)
        return MappingProxyType(
            {
                "spec": counts["spec"],
                "alternate": counts["alternate"],
                "semantic": counts["semantic"],
                "total": len(self.logical_keys),
            }
        )

    @property
    def spec_keys(self) -> tuple[CensusLogicalKey, ...]:
        return tuple(key for key in self.logical_keys if key.family == "spec")

    @property
    def alternate_keys(self) -> tuple[CensusLogicalKey, ...]:
        return tuple(key for key in self.logical_keys if key.family == "alternate")

    @property
    def semantic_keys(self) -> tuple[CensusLogicalKey, ...]:
        return tuple(key for key in self.logical_keys if key.family == "semantic")

    def to_mapping(self, *, include_schedule_hash: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "derivation_version": self.derivation_version,
            "experiment_id": EXPERIMENT_ID,
            "capsule_source_path": self.capsule_source_path,
            "capsule_source_sha256": self.capsule_source_sha256,
            "claude_manifest_path": self.claude_manifest_path,
            "claude_manifest_sha256": self.claude_manifest_sha256,
            "semantic_angles": list(self.semantic_angles),
            "capsules": [capsule.as_mapping() for capsule in self.capsules],
            "logical_keys": [key.as_mapping() for key in self.logical_keys],
            "counts": dict(self.counts),
        }
        if include_schedule_hash:
            payload["schedule_sha256"] = self.schedule_sha256
        return payload

    def to_json_bytes(self) -> bytes:
        """Return canonical unsigned schedule bytes for hashing and comparison."""

        return _canonical_json_bytes(self.to_mapping())

    @property
    def schedule_sha256(self) -> str:
        return sha256(self.to_json_bytes())


def derive_schedule(capsules_path: Path, claude_manifest_path: Path) -> CensusSchedule:
    """Derive the frozen matched schedule from the two locked source artifacts."""

    capsule_path = Path(capsules_path)
    manifest_path = Path(claude_manifest_path)
    capsules = _read_capsules(capsule_path)
    manifest_rows, manifest_sha256 = _read_manifest(manifest_path, capsules)
    keys = _identity_keys(capsules, manifest_rows)
    schedule = CensusSchedule(
        capsules=capsules,
        logical_keys=keys,
        capsule_source_path=_source_label(capsule_path, CAPSULE_SOURCE_LABEL),
        capsule_source_sha256=CAPSULE_SOURCE_SHA256,
        claude_manifest_path=_source_label(manifest_path, CLAUDE_MANIFEST_LABEL),
        claude_manifest_sha256=manifest_sha256,
    )
    if dict(schedule.counts) != dict(EXPECTED_COUNTS):
        raise ValueError(f"derived schedule has unexpected counts: {dict(schedule.counts)}")
    return schedule


__all__ = [
    "CAPSULE_SOURCE_LABEL",
    "CAPSULE_SOURCE_SHA256",
    "CLAUDE_MANIFEST_LABEL",
    "CLAUDE_MANIFEST_SHA256",
    "CensusCapsule",
    "CensusLogicalKey",
    "CensusSchedule",
    "DERIVATION_VERSION",
    "EXPECTED_COUNTS",
    "EXPERIMENT_ID",
    "SCHEMA_VERSION",
    "SEMANTIC_ANGLES",
    "derive_schedule",
    "sha256",
]
