"""Canonical pytest collection identities and fail-closed status maps."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


class UnstableTestIdentity(RuntimeError):
    """The collected test set cannot be matched without ambiguity."""


def _relative_path(path: str) -> str:
    if not isinstance(path, str) or not path:
        raise ValueError("test path must be a non-empty string")
    normalized = path.replace("\\", "/")
    if normalized.startswith("/") or any(part == ".." for part in normalized.split("/")):
        raise ValueError("test path must be repository-relative")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts:
        raise ValueError("test path must be a non-empty relative path")
    return "/".join(parts)


def stable_test_identity(
    path: str,
    class_chain: tuple[str, ...] | list[str],
    function_name: str,
    callspec_indices: Mapping[str, int] | None,
) -> str:
    """Return an identity derived only from pytest's collection structure.

    Runtime parameter representations are intentionally not accepted. Pytest's
    integer parameter indices are deterministic for a collected item, while
    reprs may contain addresses, temporary paths, UUIDs, or unordered output.
    """
    if not isinstance(function_name, str) or not function_name:
        raise ValueError("test function name must be a non-empty string")
    if not isinstance(class_chain, (tuple, list)):
        raise ValueError("class chain must be a tuple or list")
    classes = []
    for name in class_chain:
        if not isinstance(name, str) or not name:
            raise ValueError("class names must be non-empty strings")
        classes.append(name)
    if callspec_indices is None:
        callspec_indices = {}
    if not isinstance(callspec_indices, Mapping):
        raise ValueError("callspec indices must be a mapping")

    parts = [_relative_path(path), *classes, function_name]
    identity = "::".join(parts)
    if callspec_indices:
        rendered = []
        for name, index in sorted(callspec_indices.items(), key=lambda pair: str(pair[0])):
            if not isinstance(name, str) or not name:
                raise ValueError("callspec parameter names must be non-empty strings")
            if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                raise ValueError("callspec indices must be non-negative integers")
            rendered.append(f"{name}={index}")
        identity += "[" + ",".join(rendered) + "]"
    return identity


@dataclass(frozen=True)
class StableOutcome:
    nodeid: str
    stable_id: str
    status: str


@dataclass(frozen=True)
class StableStatusMap:
    """A status map retaining one entry per collected outcome."""

    entries: tuple[StableOutcome, ...]
    statuses: Mapping[str, str]
    raw_nodeids: Mapping[str, tuple[str, ...]]
    multiplicity: Mapping[str, int]

    def __post_init__(self) -> None:
        object.__setattr__(self, "statuses", MappingProxyType(dict(self.statuses)))
        object.__setattr__(self, "raw_nodeids", MappingProxyType(dict(self.raw_nodeids)))
        object.__setattr__(self, "multiplicity", MappingProxyType(dict(self.multiplicity)))

    def __len__(self) -> int:
        return len(self.entries)


def _value(record: Any, key: str) -> Any:
    if isinstance(record, Mapping):
        return record.get(key)
    return getattr(record, key, None)


def stable_status_map(
    outcomes: Iterable[StableOutcome | Mapping[str, Any]],
    *,
    expected_count: int | None = None,
) -> StableStatusMap:
    """Convert outcome records to a multiplicity-preserving stable map.

    Two distinct raw selectors may not claim the same stable key. Repeated
    records for the same selector are retained in ``entries``; they are not
    silently overwritten by a dict conversion. A caller that expects a fixed
    collection cardinality may supply ``expected_count``.
    """
    entries: list[StableOutcome] = []
    raw_by_stable: dict[str, list[str]] = {}
    statuses: dict[str, str] = {}
    multiplicity: dict[str, int] = {}

    for record in outcomes:
        nodeid = _value(record, "nodeid")
        stable_id = _value(record, "stable_id")
        status = _value(record, "status")
        if status is None:
            status = _value(record, "outcome")
        if not isinstance(nodeid, str) or not nodeid:
            raise UnstableTestIdentity("missing raw nodeid")
        if not isinstance(stable_id, str) or not stable_id:
            raise UnstableTestIdentity(f"missing stable_id for {nodeid!r}")
        if not isinstance(status, str) or not status:
            raise UnstableTestIdentity(f"missing status for {stable_id!r}")

        previous_raw = raw_by_stable.setdefault(stable_id, [])
        if nodeid not in previous_raw:
            if previous_raw:
                raise UnstableTestIdentity(
                    f"stable identity collision for {stable_id!r}: "
                    f"{previous_raw[0]!r} and {nodeid!r}"
                )
            previous_raw.append(nodeid)
        previous_status = statuses.get(stable_id)
        if previous_status is not None and previous_status != status:
            raise UnstableTestIdentity(
                f"multiple statuses for stable identity {stable_id!r}"
            )
        statuses[stable_id] = status
        multiplicity[stable_id] = multiplicity.get(stable_id, 0) + 1
        entries.append(StableOutcome(nodeid, stable_id, status))

    if expected_count is not None and len(entries) != expected_count:
        raise UnstableTestIdentity(
            f"stable identity cardinality changed: expected {expected_count}, "
            f"got {len(entries)}"
        )

    return StableStatusMap(
        entries=tuple(entries),
        statuses=statuses,
        raw_nodeids={key: tuple(value) for key, value in raw_by_stable.items()},
        multiplicity=multiplicity,
    )
