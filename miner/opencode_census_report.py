"""Pure, deterministic pre-adjudication reporting for the OpenCode census.

The reporter accepts already-frozen evidence mappings.  It does not read the
filesystem, call a runner or validator, or interpret model/patch quality.  All
row collections are copied, checked for stable identity, and reduced into a
canonical JSON-ready mapping.  Raw model/provider text and credential-bearing
fields are rejected rather than copied into the report.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import PurePosixPath
import re
from typing import Any, Iterable, Mapping, Sequence


FAMILIES = ("spec", "alternate", "semantic")
DOWNSTREAM_FAMILIES = ("alternate", "semantic")
CENSUS_COUNTS = {"spec": 322, "alternate": 264, "semantic": 1266, "total": 1852}
_EXPECTED_EXPERIMENT_ID = "opencode-go-census-v1"

_FAMILY_ORDER = {family: index for index, family in enumerate(FAMILIES)}
_CAPSULE_RE = re.compile(r"^[a-z0-9]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_TEXT_RE = re.compile(r"^[^\x00\r\n]*$")
_LAUNCH_SIGNALS = frozenset(
    {"assistant_result", "apparatus", "runner_exception", "http_429", "weekly_quota", "monthly_quota", "usage_limit"}
)
_QUOTA_SIGNALS = frozenset({"http_429", "weekly_quota", "monthly_quota", "usage_limit"})
_NATIVE_TOOLS = frozenset({"read", "glob", "grep", "edit"})
_GUARD_REQUIRED_FIELDS = frozenset(
    {"schema_version", "event", "decision", "tool", "session_id", "call_id", "reason"}
)
_GUARD_OPTIONAL_FIELDS = frozenset({"logical_key", "path", "path_sha256"})
_TERMINAL_STATUSES = frozenset(
    {"completed", "apparatus", "secret_contamination", "invalid", "spec_unusable"}
)
_VALIDATOR_STATUSES = frozenset(
    {
        "killed",
        "killed:regression",
        "survived",
        "apparatus",
        "invalid",
        "error",
        "unstable",
        "unstable_test_identity",
        "apparatus:unstable_test_identity",
        "not_run",
    }
)
_STRUCTURAL_NOT_MEASURED = frozenset({None, "not_measured"})
_CLAIM_COMPACT_PREFIXES = frozenset(
    {
        "correctalternate",
        "meaningfulmutant",
        "qualitypass",
        "sourceadjudicat",
        "adjudicat",
        "correctness",
        "meaningfulness",
        "wrongpatch",
        "equivalent",
        "validmutant",
        "validalternate",
    }
)
_CLAIM_WORDS = frozenset(
    {
        "correct",
        "incorrect",
        "meaningful",
        "meaningless",
        "equivalent",
        "correctness",
        "meaningfulness",
        "adjudication",
        "adjudicate",
    }
)
_SECRET_KEY_RE = re.compile(
    r"(?i)^(?:api[_-]?key|access[_-]?token|refresh[_-]?token|auth(?:entication|orization)?|"
    r"password|passwd|secret|credential(?:s)?|private[_-]?key|client[_-]?secret|bearer|"
    r"raw(?:[_-]?(?:response|provider[_-]?text|text))?|provider[_-]?text|stdout|stderr|"
    r"prompt|session[_-]?export|final[_-]?text|reasoning[_-]?text|model[_-]?output|"
    r"response[_-]?text|spec[_-]?text)(?:[_-].*)?$"
)
_SECRET_VALUE_RE = re.compile(
    r"(?i)(?:\bbearer\s+\S+|\b(?:sk|pk|ghp|xox[baprs])[-_][a-z0-9_-]{8,}|"
    r"\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)\s*[:=]\s*\S+|"
    r"-----BEGIN [^-]*PRIVATE KEY-----)"
)
_SAFE_REDACTED_KEYS = frozenset(
    {
        "stdout_length",
        "stdout_sha256",
        "stderr_length",
        "stderr_sha256",
        "export_length",
        "export_sha256",
        "patch_length",
        "patch_sha256",
        "prompt_length",
        "prompt_sha256",
        "secret_contamination",
    }
)


Identity = tuple[str, str, str, int]


class ReportError(ValueError):
    """Base class for fail-closed report input errors."""


class ReportInputError(ReportError):
    """Raised when supplied evidence is not a frozen reportable schema."""


def canonical_json_bytes(value: Any, *, trailing_newline: bool = True) -> bytes:
    """Serialize a report with stable UTF-8 key and container ordering."""

    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return encoded + (b"\n" if trailing_newline else b"")


def to_json_bytes(value: Mapping[str, Any]) -> bytes:
    """Return canonical report bytes after checking the output boundary."""

    if not isinstance(value, Mapping):
        raise TypeError("report must be a mapping")
    _reject_sensitive(value, "report")
    return canonical_json_bytes(value)


def _normal_key(value: Any) -> str:
    return str(value).replace("-", "_").casefold()


def _contains_adjudication_claim(value: str) -> bool:
    tokens = re.findall(r"[a-z0-9]+", value.casefold())
    if any(token in _CLAIM_WORDS for token in tokens):
        return True
    compact = "".join(tokens)
    return any(compact.startswith(prefix) for prefix in _CLAIM_COMPACT_PREFIXES)


def _reject_sensitive(value: Any, field: str) -> None:
    """Reject raw provider/credential material and semantic claim fields."""

    if isinstance(value, Mapping):
        for key, child in value.items():
            key_text = str(key)
            normalized = _normal_key(key_text)
            if _contains_adjudication_claim(key_text):
                raise ReportInputError(f"{field}.{key_text} contains an adjudication claim")
            report_metric_section = field == "report" and key_text == "model_output" and isinstance(child, Mapping)
            if (
                key_text not in _SAFE_REDACTED_KEYS
                and not report_metric_section
                and (_SECRET_KEY_RE.fullmatch(key_text) or normalized in {"token", "tokens_text"})
            ):
                raise ReportInputError(f"{field}.{key_text} contains secret or raw provider evidence")
            _reject_sensitive(child, f"{field}.{key_text}")
        return
    if isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _reject_sensitive(child, f"{field}[{index}]")
        return
    if isinstance(value, str) and _SECRET_VALUE_RE.search(value):
        raise ReportInputError(f"{field} contains a credential-shaped value")
    if isinstance(value, str) and _contains_adjudication_claim(value):
        raise ReportInputError(f"{field} contains an adjudication claim")


def _rows(value: Iterable[Mapping[str, Any]] | None, field: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, (str, bytes, bytearray, Mapping)):
        raise ReportInputError(f"{field} must be an iterable of row mappings")
    try:
        raw_rows = list(value)
    except TypeError as exc:
        raise ReportInputError(f"{field} is not an iterable of rows") from exc
    result: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_rows):
        if not isinstance(raw, Mapping):
            raise ReportInputError(f"{field}[{index}] is not a mapping")
        _reject_sensitive(raw, f"{field}[{index}]")
        copied = dict(raw)
        _validate_numeric_evidence(copied, f"{field}[{index}]")
        result.append(copied)
    return result


def _reject_nonvalidator_survived(rows: Sequence[Mapping[str, Any]], field: str) -> None:
    for index, row in enumerate(rows):
        for key in (
            "terminal_status",
            "apparatus_status",
            "structural_status",
            "substantive_status",
            "hidden_status",
            "status",
            "verdict",
        ):
            if row.get(key) == "survived":
                raise ReportInputError(
                    f"{field}[{index}] uses survived outside an unchanged validator status"
                )


def _text(value: Any, field: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value) or _SAFE_TEXT_RE.fullmatch(value) is None:
        raise ReportInputError(f"{field} is malformed")
    return value


def _sha256(value: Any, field: str) -> str:
    text = _text(value, field)
    if _SHA256_RE.fullmatch(text) is None:
        raise ReportInputError(f"{field} is not a lowercase SHA-256")
    return text


def _capsule(value: Any, field: str) -> str:
    text = _text(value, field)
    if _CAPSULE_RE.fullmatch(text) is None:
        raise ReportInputError(f"{field} is malformed")
    return text


def _sample(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ReportInputError(f"{field} is malformed")
    return value


def _identity_from_string(value: Any, field: str) -> Identity:
    text = _text(value, field)
    parts = text.split(":")
    if len(parts) != 4:
        raise ReportInputError(f"{field} is a malformed logical identity")
    experiment, capsule, family, sample = parts
    try:
        sample_value = int(sample)
    except ValueError as exc:
        raise ReportInputError(f"{field} is a malformed logical identity") from exc
    return _make_identity(experiment, capsule, family, sample_value, field)


def _make_identity(experiment: Any, capsule: Any, family: Any, sample: Any, field: str) -> Identity:
    experiment_text = _text(experiment, f"{field}.experiment_id")
    capsule_text = _capsule(capsule, f"{field}.capsule_sha")
    family_text = _text(family, f"{field}.family")
    if family_text not in FAMILIES:
        raise ReportInputError(f"{field}.family is unknown")
    return experiment_text, capsule_text, family_text, _sample(sample, f"{field}.sample_index")


def _identity(row: Mapping[str, Any], field: str) -> Identity:
    explicit: Identity | None = None
    if all(name in row for name in ("experiment_id", "capsule_sha", "family", "sample_index")):
        explicit = _make_identity(
            row["experiment_id"], row["capsule_sha"], row["family"], row["sample_index"], field
        )
    string_value = row.get("logical_id", row.get("logical_key"))
    if string_value is not None:
        string_identity = (
            _identity_from_string(string_value, f"{field}.logical_id")
            if isinstance(string_value, str)
            else _identity_from_mapping(string_value, f"{field}.logical_key")
        )
        if explicit is not None and explicit != string_identity:
            raise ReportInputError(f"{field} contains conflicting logical identities")
        explicit = string_identity
    if explicit is None:
        raise ReportInputError(f"{field} is missing a logical identity")
    return explicit


def _identity_from_mapping(value: Any, field: str) -> Identity:
    if not isinstance(value, Mapping):
        raise ReportInputError(f"{field} is malformed")
    required = ("experiment_id", "capsule_sha", "family", "sample_index")
    if any(key not in value for key in required):
        raise ReportInputError(f"{field} is missing logical identity fields")
    return _make_identity(value[required[0]], value[required[1]], value[required[2]], value[required[3]], field)


def _identity_text(identity: Identity) -> str:
    return ":".join((identity[0], identity[1], identity[2], str(identity[3])))


def _family_count(counts: Mapping[str, int], *, include_total: bool = True) -> dict[str, int]:
    result = {family: int(counts.get(family, 0)) for family in FAMILIES}
    if include_total:
        result["total"] = sum(result.values())
    return result


def _downstream_count(counts: Mapping[str, int]) -> dict[str, int]:
    result = {family: int(counts.get(family, 0)) for family in DOWNSTREAM_FAMILIES}
    result["total"] = sum(result.values())
    return result


def _spec_count(count: int) -> dict[str, int]:
    return {"spec": int(count), "total": int(count)}


def _positions(scheduled: Sequence[Identity]) -> dict[Identity, int]:
    return {identity: index for index, identity in enumerate(scheduled)}


def _validate_schedule(rows: Sequence[Mapping[str, Any]]) -> tuple[tuple[Identity, ...], dict[Identity, int]]:
    identities: list[Identity] = []
    seen: set[Identity] = set()
    last: tuple[int, int, int] | None = None
    capsule_order: dict[str, int] = {}
    next_capsule = 0
    experiment_id: str | None = None
    for index, row in enumerate(rows):
        identity = _identity(row, f"scheduled_rows[{index}]")
        if identity[0] != _EXPECTED_EXPERIMENT_ID:
            raise ReportInputError("scheduled logical identities use an unknown experiment ID")
        if experiment_id is None:
            experiment_id = identity[0]
        elif identity[0] != experiment_id:
            raise ReportInputError("scheduled logical identities mix experiment IDs")
        if identity in seen:
            raise ReportInputError("scheduled logical identities contain a duplicate")
        seen.add(identity)
        if identity[2] == "spec" and identity[1] not in capsule_order:
            capsule_order[identity[1]] = next_capsule
            next_capsule += 1
        elif identity[1] not in capsule_order:
            capsule_order[identity[1]] = next_capsule
            next_capsule += 1
        current = (_FAMILY_ORDER[identity[2]], capsule_order[identity[1]], identity[3])
        if last is not None and current <= last:
            raise ReportInputError("scheduled logical identities have order drift")
        last = current
        identities.append(identity)
    if not identities:
        raise ReportInputError("scheduled logical identities are empty")
    return tuple(identities), _positions(identities)


def _validate_keyed_rows(
    rows: Sequence[Mapping[str, Any]],
    field: str,
    positions: Mapping[Identity, int],
    *,
    unique: bool = True,
    allow_repeated_identity: bool = False,
) -> list[tuple[dict[str, Any], Identity]]:
    result: list[tuple[dict[str, Any], Identity]] = []
    seen: set[Identity] = set()
    seen_physical: set[str] = set()
    for index, row in enumerate(rows):
        identity = _identity(row, f"{field}[{index}]")
        if identity not in positions:
            raise ReportInputError(f"{field}[{index}] has an unknown logical identity")
        if unique and identity in seen and not allow_repeated_identity:
            raise ReportInputError(f"{field} contains a duplicate logical identity")
        seen.add(identity)
        physical = row.get("physical_identity")
        if physical is not None:
            physical_text = _text(physical, f"{field}[{index}].physical_identity")
            if physical_text in seen_physical:
                raise ReportInputError(f"{field} contains a duplicate physical identity")
            seen_physical.add(physical_text)
        result.append((row, identity))
    return sorted(result, key=lambda item: positions[item[1]])


def _plan_hashes(
    collections: Sequence[Sequence[Mapping[str, Any]]], expected: str | None
) -> str | None:
    values: list[str] = []
    for collection in collections:
        for row in collection:
            if "plan_sha256" not in row or row["plan_sha256"] is None:
                continue
            value = _sha256(row["plan_sha256"], "plan_sha256")
            values.append(value)
    if expected is not None:
        expected = _sha256(expected, "plan_sha256")
        values.append(expected)
    if len(set(values)) > 1:
        raise ReportInputError("evidence rows have a plan hash mismatch")
    return values[0] if values else None


def _int_or_none(value: Any, field: str, *, minimum: int = 0) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ReportInputError(f"{field} is malformed")
    return value


def _number_or_none(value: Any, field: str) -> float | None:
    """Accept finite, nonnegative int/float measurements and normalize to float."""

    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReportInputError(f"{field} is malformed")
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ReportInputError(f"{field} is malformed") from exc
    if not math.isfinite(number) or number < 0:
        raise ReportInputError(f"{field} is malformed")
    return number


def _validate_numeric_evidence(row: Mapping[str, Any], field: str) -> None:
    """Validate known integer counters and nonnegative timing/cost measurements."""

    for name in (
        "steps",
        "tool_calls",
        "internal_retry_count",
        "attempt_count",
        "retry_count",
        "stdout_length",
        "stderr_length",
        "export_length",
        "patch_length",
        "size",
        "bytes",
        "observation",
    ):
        if name in row:
            _int_or_none(row[name], f"{field}.{name}")
    for name in (
        "session_latency",
        "controller_run_wall_seconds",
        "session_created",
        "session_updated",
        "latency_seconds",
        "controller_wall_seconds",
        "cost",
        "cost_usd",
        "exported_cost",
    ):
        if name in row:
            _number_or_none(row[name], f"{field}.{name}")

    tokens = row.get("tokens")
    if tokens is not None:
        if not isinstance(tokens, Mapping):
            raise ReportInputError(f"{field}.tokens is malformed")
        for name in ("input", "output", "reasoning"):
            if name in tokens:
                _int_or_none(tokens[name], f"{field}.tokens.{name}")
        cache = tokens.get("cache")
        if cache is not None:
            if not isinstance(cache, Mapping):
                raise ReportInputError(f"{field}.tokens.cache is malformed")
            for name in ("read", "write"):
                if name in cache:
                    _int_or_none(cache[name], f"{field}.tokens.cache.{name}")


def _status(row: Mapping[str, Any], field: str) -> str:
    candidates = [row[name] for name in ("status", "verdict", "validation_status") if name in row]
    if not candidates:
        raise ReportInputError(f"{field} is missing a status")
    text = _text(candidates[0], f"{field}.status")
    if any(candidate != text for candidate in candidates[1:]):
        raise ReportInputError(f"{field} contains conflicting statuses")
    if text not in _VALIDATOR_STATUSES:
        raise ReportInputError(f"{field} contains an unknown validator status")
    return text


def _status_counts(statuses: Iterable[str]) -> dict[str, int]:
    return {key: count for key, count in sorted(Counter(statuses).items())}


def _nearest_rank(values: Sequence[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(quantile * len(ordered)))
    return ordered[rank - 1]


def _numeric_stat(values: Sequence[float], missing: int) -> dict[str, Any]:
    return {
        "observed": len(values),
        "missing": missing,
        "sum": sum(values) if values else None,
        "p50": _nearest_rank(values, 0.50),
        "p95": _nearest_rank(values, 0.95),
        "max": max(values) if values else None,
    }


def _safe_path(value: Any, field: str, *, allow_root: bool = False) -> str:
    """Require an already-canonical POSIX path inside the repository boundary."""

    text = _text(value, field)
    if allow_root and text == ".":
        return text
    pure = PurePosixPath(text)
    parts = text.split("/")
    if (
        "\\" in text
        or re.match(r"^[A-Za-z]:", text) is not None
        or pure.is_absolute()
        or not pure.parts
        or any(part in {"", ".", ".."} for part in parts)
        or pure.as_posix() != text
    ):
        raise ReportInputError(f"{field} is an unsafe relative path")
    return text


def _sha256_or_none(value: Any, field: str) -> str | None:
    if value is None:
        return None
    return _sha256(value, field)


def _physical_runs(rows: Sequence[Mapping[str, Any]], plan_hash: str | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        run_id = _text(row.get("physical_run_id"), f"physical_run_rows[{index}].physical_run_id")
        if re.fullmatch(r"run-[0-9a-f]{32}", run_id) is None:
            raise ReportInputError("physical_run_rows contains a malformed physical run identity")
        if run_id in seen:
            raise ReportInputError("physical_run_rows contains a duplicate physical run identity")
        seen.add(run_id)
        row_hash = row.get("plan_sha256")
        if row_hash is None:
            raise ReportInputError("physical_run_rows is missing its plan hash")
        if plan_hash is not None and _sha256(row_hash, "physical_run.plan_sha256") != plan_hash:
            raise ReportInputError("physical run evidence has a plan hash mismatch")
        result.append({"physical_run_id": run_id, "plan_sha256": plan_hash})
    return sorted(result, key=lambda item: item["physical_run_id"])


def _launch_rows(
    rows: Sequence[Mapping[str, Any]], positions: Mapping[Identity, int], plan_hash: str | None
) -> tuple[list[tuple[dict[str, Any], Identity]], dict[str, int]]:
    checked: list[tuple[dict[str, Any], Identity]] = []
    signals: Counter[str] = Counter()
    physical: set[str] = set()
    assistant_identities: set[Identity] = set()
    for index, row in enumerate(rows):
        signal = _text(row.get("signal_id"), f"launch_attempt_rows[{index}].signal_id")
        if signal not in _LAUNCH_SIGNALS:
            raise ReportInputError("launch_attempt_rows contains an unknown signal ID")
        returncode = row.get("returncode")
        if returncode is not None and (isinstance(returncode, bool) or not isinstance(returncode, int)):
            raise ReportInputError("launch_attempt_rows returncode is malformed")
        for name in ("stdout_length", "stderr_length", "export_length", "patch_length"):
            _int_or_none(row.get(name), f"launch_attempt_rows[{index}].{name}")
        for name in ("stdout_sha256", "stderr_sha256", "export_sha256", "patch_sha256"):
            _sha256(row.get(name), f"launch_attempt_rows[{index}].{name}")
        for name in ("assistant_valid", "session_patch_valid"):
            if not isinstance(row.get(name), bool):
                raise ReportInputError(f"launch_attempt_rows[{index}].{name} is malformed")
        if signal in _QUOTA_SIGNALS:
            if returncode is None or returncode == 0:
                raise ReportInputError("quota launch evidence requires a nonzero return code")
            if row["assistant_valid"] or row["session_patch_valid"]:
                raise ReportInputError("quota launch evidence requires invalid assistant and patch flags")
        identity = _identity_from_string(row.get("logical_id"), f"launch_attempt_rows[{index}].logical_id")
        if identity not in positions:
            raise ReportInputError("launch_attempt_rows contains an unknown logical identity")
        if signal == "assistant_result":
            if not row["assistant_valid"]:
                raise ReportInputError("assistant_result launch evidence is not a valid model output")
            if identity in assistant_identities:
                raise ReportInputError("launch_attempt_rows contains multiple assistant_result outcomes for a logical key")
            assistant_identities.add(identity)
        row_hash = row.get("plan_sha256")
        if row_hash is None:
            raise ReportInputError("launch_attempt_rows is missing its plan hash")
        if plan_hash is not None and _sha256(row_hash, "launch.plan_sha256") != plan_hash:
            raise ReportInputError("launch attempt evidence has a plan hash mismatch")
        stage = _text(row.get("stage"), f"launch_attempt_rows[{index}].stage")
        if stage != identity[2]:
            raise ReportInputError("launch attempt stage does not match its logical family")
        physical_identity = _text(row.get("physical_identity"), f"launch_attempt_rows[{index}].physical_identity")
        if physical_identity in physical:
            raise ReportInputError("launch_attempt_rows contains a duplicate physical identity")
        physical.add(physical_identity)
        signals[signal] += 1
        checked.append((dict(row), identity))
    return sorted(
        checked,
        key=lambda item: (
            positions[item[1]],
            str(item[0].get("signal_id")),
            str(item[0].get("physical_identity")),
        ),
    ), dict(signals)


def _session_rows(
    rows: Sequence[Mapping[str, Any]], positions: Mapping[Identity, int]
) -> tuple[list[tuple[dict[str, Any], Identity]], dict[str, Identity]]:
    checked = _validate_keyed_rows(rows, "session_rows", positions)
    sessions: dict[str, Identity] = {}
    for index, (row, identity) in enumerate(checked):
        session_id = _text(row.get("session_id"), f"session_rows[{index}].session_id")
        prior = sessions.get(session_id)
        if prior is not None:
            raise ReportInputError("session_rows contains a duplicate session identity")
        sessions[session_id] = identity
    return checked, sessions


def _accepted_attempt_rows(
    rows: Sequence[Mapping[str, Any]],
    positions: Mapping[Identity, int],
    terminal: Mapping[Identity, Mapping[str, Any]],
    plan_hash: str | None,
) -> list[tuple[dict[str, Any], Identity]]:
    checked = _validate_keyed_rows(rows, "accepted_attempt_rows", positions)
    for index, (row, identity) in enumerate(checked):
        if identity not in terminal:
            raise ReportInputError("accepted_attempt_rows has no terminal backing")
        if _int_or_none(row.get("attempt_count"), f"accepted_attempt_rows[{index}].attempt_count", minimum=1) != 1:
            raise ReportInputError("accepted_attempt_rows violates the one-attempt contract")
        if _int_or_none(row.get("retry_count"), f"accepted_attempt_rows[{index}].retry_count") != 0:
            raise ReportInputError("accepted_attempt_rows violates the zero-retry contract")
        physical = _text(row.get("physical_identity"), f"accepted_attempt_rows[{index}].physical_identity")
        if "\x00" in physical:
            raise ReportInputError("accepted_attempt_rows physical identity is malformed")
        row_hash = row.get("plan_sha256")
        if row_hash is None:
            raise ReportInputError("accepted_attempt_rows is missing its plan hash")
        if plan_hash is not None and _sha256(row_hash, "accepted_attempt.plan_sha256") != plan_hash:
            raise ReportInputError("accepted attempt evidence has a plan hash mismatch")
    return checked


def _guard_rows(
    rows: Sequence[Mapping[str, Any]],
    positions: Mapping[Identity, int],
    session_identities: Mapping[str, Identity],
) -> tuple[list[tuple[dict[str, Any], Identity]], Counter[str]]:
    checked: list[tuple[dict[str, Any], Identity]] = []
    decisions: Counter[str] = Counter()
    calls: set[tuple[str, str]] = set()
    for index, row in enumerate(rows):
        fields = set(row)
        allowed = _GUARD_REQUIRED_FIELDS | _GUARD_OPTIONAL_FIELDS
        if not _GUARD_REQUIRED_FIELDS.issubset(fields) or not fields <= allowed:
            raise ReportInputError("guard_rows has an unexpected or missing field")
        schema_version = row.get("schema_version")
        if isinstance(schema_version, bool) or schema_version != 1:
            raise ReportInputError("guard_rows has an unsupported schema version")
        if row.get("event") != "guard_decision":
            raise ReportInputError("guard_rows contains an unknown event")
        decision = _text(row.get("decision"), f"guard_rows[{index}].decision")
        if decision not in {"allow", "deny"}:
            raise ReportInputError("guard_rows contains an unknown decision")
        tool = _text(row.get("tool"), f"guard_rows[{index}].tool")
        if decision == "allow" and tool not in _NATIVE_TOOLS:
            raise ReportInputError("guard allow decision contains a disallowed tool")
        if decision == "deny" and tool not in _NATIVE_TOOLS and tool != "<unknown>":
            raise ReportInputError("guard deny decision contains an unknown tool")
        session_id = _text(row.get("session_id"), f"guard_rows[{index}].session_id")
        call_id = _text(row.get("call_id"), f"guard_rows[{index}].call_id")
        _text(row.get("reason"), f"guard_rows[{index}].reason")
        if decision == "allow":
            if "path" not in row or "path_sha256" in row:
                raise ReportInputError("guard allow decision has a malformed path boundary")
            _safe_path(row.get("path"), f"guard_rows[{index}].path", allow_root=True)
        else:
            if ("path" in row) == ("path_sha256" in row):
                raise ReportInputError("guard deny decision has a malformed path boundary")
            if "path" in row:
                _safe_path(row.get("path"), f"guard_rows[{index}].path", allow_root=True)
            else:
                _sha256_or_none(row.get("path_sha256"), f"guard_rows[{index}].path_sha256")
        call_key = (session_id, call_id)
        if call_key in calls:
            raise ReportInputError("guard_rows contains a duplicate call decision")
        calls.add(call_key)
        if "logical_key" in row or all(name in row for name in ("experiment_id", "capsule_sha", "family", "sample_index")):
            identity = _identity(row, f"guard_rows[{index}]")
            mapped_identity = session_identities.get(session_id)
            if mapped_identity is not None and mapped_identity != identity:
                raise ReportInputError("guard row and session logical identities disagree")
        else:
            identity = session_identities.get(session_id)  # type: ignore[assignment]
            if identity is None:
                raise ReportInputError("guard_rows is missing a logical identity")
        if identity not in positions:
            raise ReportInputError("guard_rows contains an unknown logical identity")
        decisions[str(decision)] += 1
        checked.append((dict(row), identity))
    return sorted(checked, key=lambda item: positions[item[1]]), decisions


def _candidate_rows(
    rows: Sequence[Mapping[str, Any]], positions: Mapping[Identity, int], plan_hash: str | None
) -> list[tuple[dict[str, Any], Identity]]:
    checked = _validate_keyed_rows(rows, "candidate_rows", positions)
    for index, (row, identity) in enumerate(checked):
        if identity[2] not in DOWNSTREAM_FAMILIES:
            raise ReportInputError("candidate_rows contains a specification candidate")
        expected_base = "parent" if identity[2] == "alternate" else "gold"
        if row.get("candidate_base") != expected_base:
            raise ReportInputError("candidate_rows candidate base does not match its family")
        _safe_path(row.get("candidate_patch"), f"candidate_rows[{index}].candidate_patch")
        _sha256(row.get("candidate_patch_sha256"), f"candidate_rows[{index}].candidate_patch_sha256")
        source_paths = row.get("candidate_source_paths")
        if not isinstance(source_paths, list) or not source_paths:
            raise ReportInputError("candidate_rows source paths are malformed")
        for path_index, path in enumerate(source_paths):
            _safe_path(path, f"candidate_rows[{index}].candidate_source_paths[{path_index}]")
        row_hash = row.get("plan_sha256")
        if row_hash is None:
            raise ReportInputError("candidate_rows is missing its plan hash")
        if plan_hash is not None and _sha256(row_hash, "candidate.plan_sha256") != plan_hash:
            raise ReportInputError("candidate evidence has a plan hash mismatch")
    return checked


def _archive_inventory(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    paths: set[str] = set()
    for index, row in enumerate(rows):
        path = _safe_path(row.get("path", row.get("archive_path")), f"archive_rows[{index}].path")
        if path in paths:
            raise ReportInputError("archive_rows contains a duplicate path")
        paths.add(path)
        size = row.get("size", row.get("bytes"))
        size_value = _int_or_none(size, f"archive_rows[{index}].size")
        if size_value is None:
            raise ReportInputError("archive_rows size is missing")
        digest = row.get("sha256", row.get("hash"))
        digest_value = _sha256(digest, f"archive_rows[{index}].sha256")
        evidence_class = _text(
            row.get("evidence_class", row.get("class")), f"archive_rows[{index}].evidence_class"
        )
        result.append(
            {"path": path, "size": size_value, "sha256": digest_value, "evidence_class": evidence_class}
        )
    return sorted(result, key=lambda item: (item["path"], item["evidence_class"]))


def _cost_rows(
    rows: Sequence[Mapping[str, Any]],
    terminal: Mapping[Identity, Mapping[str, Any]],
    scheduled: Sequence[Identity],
    positions: Mapping[Identity, int],
) -> tuple[dict[Identity, float | None], int, str | None]:
    if rows:
        checked = _validate_keyed_rows(rows, "cost_rows", positions)
        observations: dict[Identity, float | None] = {}
        currencies: set[str] = set()
        for index, (row, identity) in enumerate(checked):
            if identity in observations:
                raise ReportInputError("cost_rows contains a duplicate logical identity")
            raw = row.get("exported_cost", row.get("cost"))
            observations[identity] = _number_or_none(raw, f"cost_rows[{index}].exported_cost")
            currency = row.get("currency")
            if currency is not None:
                currencies.add(_text(currency, f"cost_rows[{index}].currency"))
        if len(currencies) > 1:
            raise ReportInputError("cost_rows contains mixed currency values")
        return observations, len(rows), next(iter(currencies), None)
    observations = {}
    currencies = set()
    for identity in scheduled:
        row = terminal.get(identity)
        if row is not None:
            observations[identity] = _number_or_none(row.get("cost"), "terminal.cost")
            if row.get("currency") is not None:
                currencies.add(_text(row["currency"], "terminal.currency"))
    if len(currencies) > 1:
        raise ReportInputError("terminal cost evidence contains mixed currencies")
    return observations, len(observations), next(iter(currencies), None)


def _telemetry_source(
    identity: Identity,
    terminal: Mapping[Identity, Mapping[str, Any]],
    sessions: Mapping[Identity, Mapping[str, Any]],
    field: str,
) -> Any:
    terminal_row = terminal.get(identity)
    session_row = sessions.get(identity)
    if terminal_row is not None and field in terminal_row:
        return terminal_row[field]
    if session_row is not None and field in session_row:
        return session_row[field]
    return None


def _telemetry(
    scheduled: Sequence[Identity],
    terminal_rows: Mapping[Identity, Mapping[str, Any]],
    session_rows: Mapping[Identity, Mapping[str, Any]],
    terminal_count: Mapping[str, int],
    session_count: int,
) -> dict[str, Any]:
    terminal_identities = [identity for identity in scheduled if identity in terminal_rows]

    def values(field: str) -> tuple[list[float], int]:
        observed: list[float] = []
        missing = 0
        for identity in terminal_identities:
            value = _telemetry_source(identity, terminal_rows, session_rows, field)
            number = _number_or_none(value, f"telemetry.{field}")
            if number is None:
                missing += 1
            else:
                observed.append(number)
        return observed, missing

    steps, missing_steps = values("steps")
    latency, missing_latency = values("session_latency")
    wall, missing_wall = values("controller_run_wall_seconds")
    retries, missing_retries = values("internal_retry_count")

    token_stats: dict[str, dict[str, Any]] = {}
    for token_name in ("input", "output", "reasoning"):
        token_values: list[float] = []
        missing = 0
        for identity in terminal_identities:
            raw = _telemetry_source(identity, terminal_rows, session_rows, "tokens")
            if raw is None:
                missing += 1
                continue
            if not isinstance(raw, Mapping):
                raise ReportInputError("telemetry tokens are malformed")
            number = _number_or_none(raw.get(token_name), f"telemetry.tokens.{token_name}")
            if number is None:
                missing += 1
            else:
                token_values.append(number)
        token_stats[token_name] = _numeric_stat(token_values, missing)

    for token_name, cache_name in (("cache_read", "read"), ("cache_write", "write")):
        token_values = []
        missing = 0
        for identity in terminal_identities:
            raw = _telemetry_source(identity, terminal_rows, session_rows, "tokens")
            if raw is None or not isinstance(raw, Mapping) or not isinstance(raw.get("cache"), Mapping):
                missing += 1
                continue
            number = _number_or_none(raw["cache"].get(cache_name), f"telemetry.tokens.cache.{cache_name}")
            if number is None:
                missing += 1
            else:
                token_values.append(number)
        token_stats[token_name] = _numeric_stat(token_values, missing)

    created: list[float] = []
    updated: list[float] = []
    for identity in terminal_identities:
        created_value = _number_or_none(
            _telemetry_source(identity, terminal_rows, session_rows, "session_created"),
            "telemetry.session_created",
        )
        updated_value = _number_or_none(
            _telemetry_source(identity, terminal_rows, session_rows, "session_updated"),
            "telemetry.session_updated",
        )
        if created_value is not None and updated_value is not None:
            if updated_value < created_value:
                raise ReportInputError("telemetry session time order is malformed")
            created.append(created_value)
            updated.append(updated_value)
    span = (max(updated) - min(created)) if created and updated else None
    throughput = (len(created) / span) if span is not None and span > 0 else None

    def unavailable(field: str) -> Any:
        values_seen: list[Any] = []
        for identity in terminal_identities:
            value = _telemetry_source(identity, terminal_rows, session_rows, field)
            if field == "request_ids" and value in ([], ()):
                value = None
            if value is not None:
                values_seen.append(value)
        if not values_seen:
            return None
        canonical = {json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for item in values_seen}
        return values_seen[0] if len(canonical) == 1 else sorted(canonical)

    missing = {
        "steps": missing_steps,
        "latency_seconds": missing_latency,
        "controller_wall_seconds": missing_wall,
        "internal_retries": missing_retries,
    }
    return {
        "denominator": {
            "terminal_rows": sum(terminal_count.values()),
            "session_rows": session_count,
        },
        "by_family": _family_count(terminal_count),
        "steps": _numeric_stat(steps, missing_steps),
        "tokens": token_stats,
        "latency_seconds": _numeric_stat(latency, missing_latency),
        "controller_wall_seconds": _numeric_stat(wall, missing_wall),
        "internal_retries": _numeric_stat(retries, missing_retries),
        "missing": missing,
        "unavailable": {
            "provider_revision": unavailable("provider_revision"),
            "sampling_parameters": unavailable("sampling_parameters"),
            "seed": unavailable("seed"),
            "request_ids": unavailable("request_ids"),
        },
        "throughput": {
            "denominator": len(created),
            "span_seconds": span,
            "outcomes_per_second": throughput,
        },
    }


def _matched(
    rows: Sequence[Mapping[str, Any]], positions: Mapping[Identity, int]
) -> dict[str, Any]:
    by_arm: dict[str, list[tuple[dict[str, Any], Identity]]] = {}
    seen: set[tuple[str, Identity]] = set()
    for index, row in enumerate(rows):
        arm = _text(row.get("arm", row.get("baseline")), f"matched_baseline_rows[{index}].arm")
        identity = _identity(row, f"matched_baseline_rows[{index}]")
        if identity not in positions:
            raise ReportInputError("matched baseline contains an unknown logical identity")
        key = (arm, identity)
        if key in seen:
            raise ReportInputError("matched baseline contains a duplicate logical identity")
        seen.add(key)
        by_arm.setdefault(arm, []).append((dict(row), identity))

    arms: dict[str, Any] = {}
    for arm in sorted(by_arm):
        arm_rows = by_arm[arm]
        harnesses = {_text(row.get("harness"), "matched harness") for row, _identity_value in arm_rows if row.get("harness") is not None}
        bases = {
            _text(row.get("denominator_basis"), "matched denominator_basis")
            for row, _identity_value in arm_rows
            if row.get("denominator_basis") is not None
        }
        plan_hashes = sorted(
            {
                _sha256(row["plan_sha256"], "matched plan_sha256")
                for row, _identity_value in arm_rows
                if row.get("plan_sha256") is not None
            }
        )
        status_values = [_status(row, "matched baseline") for row, _identity_value in arm_rows if any(name in row for name in ("status", "verdict", "validation_status"))]
        arms[arm] = {
            "denominator": len(arm_rows),
            "harness": next(iter(harnesses)) if len(harnesses) == 1 else sorted(harnesses) if harnesses else None,
            "denominator_basis": next(iter(bases)) if len(bases) == 1 else sorted(bases) if bases else None,
            "plan_hashes": plan_hashes if plan_hashes else None,
            "status_counts": _status_counts(status_values),
        }

    key_sets = [set(identity for _row, identity in arm_rows) for arm_rows in by_arm.values()]
    comparable = len(key_sets) >= 2
    shared = set.intersection(*key_sets) if comparable else set()
    return {
        "status": "comparable" if comparable else "not_comparable",
        "denominator": {arm: len(by_arm[arm]) for arm in sorted(by_arm)},
        "arms": arms,
        "shared_keys": len(shared),
        "shared_key_identities": [_identity_text(identity) for identity in sorted(shared, key=lambda item: positions[item])],
    }


def _controls(rows: Sequence[Mapping[str, Any]], scheduled: Sequence[Identity]) -> dict[str, Any]:
    seen: set[tuple[str, str, int]] = set()
    statuses: list[str] = []
    by_control: Counter[str] = Counter()
    unstable = 0
    scheduled_capsules = {identity[1] for identity in scheduled}
    for index, row in enumerate(rows):
        capsule = _capsule(row.get("capsule_sha", row.get("sha")), f"control_rows[{index}].capsule_sha")
        if capsule not in scheduled_capsules:
            raise ReportInputError("control_rows contains an unknown capsule identity")
        control = _text(row.get("control", row.get("provenance")), f"control_rows[{index}].control")
        observation = _sample(row.get("observation", 1), f"control_rows[{index}].observation")
        status = _status(row, f"control_rows[{index}]")
        key = (capsule, control, observation)
        if key in seen:
            raise ReportInputError("control_rows contains a duplicate observation")
        seen.add(key)
        statuses.append(status)
        by_control[control] += 1
        if "unstable" in status.casefold() or row.get("unstable_test_identity") is True:
            unstable += 1
    return {
        "denominator": len(rows),
        "by_control": {key: by_control[key] for key in sorted(by_control)},
        "status_counts": _status_counts(statuses),
        "unstable_identities": unstable,
    }


def _validation_keyed_rows(
    rows: Sequence[Mapping[str, Any]],
    positions: Mapping[Identity, int],
    candidates: Mapping[Identity, Mapping[str, Any]],
) -> list[tuple[dict[str, Any], Identity]]:
    candidate_by_path = {
        row.get("candidate_patch"): identity
        for identity, row in candidates.items()
        if isinstance(row.get("candidate_patch"), str)
    }
    result: list[tuple[dict[str, Any], Identity]] = []
    seen: set[Identity] = set()
    for index, row in enumerate(rows):
        has_identity_fields = any(
            name in row for name in ("experiment_id", "capsule_sha", "family", "sample_index", "logical_id", "logical_key")
        )
        try:
            identity = _identity(row, f"validation_rows[{index}]")
        except ReportInputError as exc:
            if has_identity_fields:
                raise exc
            patch_path = row.get("patch_path", row.get("source_patch_path"))
            if not isinstance(patch_path, str) or patch_path not in candidate_by_path:
                raise exc
            identity = candidate_by_path[patch_path]
        if identity not in positions:
            raise ReportInputError("validation_rows contains an unknown logical identity")
        if identity in seen:
            raise ReportInputError("validation_rows contains a duplicate logical identity")
        seen.add(identity)
        result.append((dict(row), identity))
    return sorted(result, key=lambda item: positions[item[1]])


def _validation(
    rows: Sequence[Mapping[str, Any]],
    controls: Sequence[Mapping[str, Any]],
    scheduled: Sequence[Identity],
    positions: Mapping[Identity, int],
    candidates: Mapping[Identity, Mapping[str, Any]],
) -> dict[str, Any]:
    downstream = [identity for identity in scheduled if identity[2] in DOWNSTREAM_FAMILIES]
    checked = _validation_keyed_rows(rows, positions, candidates)
    statuses: list[str] = []
    for index, (row, identity) in enumerate(checked):
        if identity[2] not in DOWNSTREAM_FAMILIES:
            raise ReportInputError("validation_rows contains a specification row")
        if identity not in candidates:
            raise ReportInputError("validation_rows has no candidate backing")
        statuses.append(_status(row, f"validation_rows[{index}]")
        )
    observed_counts = Counter(identity[2] for _row, identity in checked)
    missing_counts = Counter(identity[2] for identity in downstream if identity not in {key for _row, key in checked})
    return {
        "denominator": _downstream_count(Counter(identity[2] for identity in downstream)),
        "observed": _downstream_count(observed_counts),
        "missing": _downstream_count(missing_counts),
        "status_counts": _status_counts(statuses),
        "controls": _controls(controls, scheduled),
    }


def _model_output(
    scheduled: Sequence[Identity], launches: Sequence[tuple[Mapping[str, Any], Identity]]
) -> tuple[dict[str, Any], set[Identity]]:
    """Count valid assistant results against the complete frozen schedule."""

    observed = {
        identity for row, identity in launches if row.get("signal_id") == "assistant_result"
    }
    observed_counts = Counter(identity[2] for identity in observed)
    missing_counts = Counter(identity[2] for identity in scheduled if identity not in observed)
    return (
        {
            "denominator": _family_count(Counter(identity[2] for identity in scheduled)),
            "observed": _family_count(observed_counts),
            "missing": _family_count(missing_counts),
        },
        observed,
    )


_APPLICABLE_VALIDATOR_STATUSES = frozenset({"killed", "killed:regression", "survived"})


def _applicability(
    scheduled: Sequence[Identity],
    model_output: set[Identity],
    candidates: Mapping[Identity, Mapping[str, Any]],
    validation_rows: Sequence[Mapping[str, Any]],
    positions: Mapping[Identity, int],
) -> dict[str, Any]:
    """Report applicable downstream outputs separately from structural candidates."""

    checked = _validation_keyed_rows(validation_rows, positions, candidates)
    validation_applicable: dict[Identity, bool] = {}
    for index, (row, identity) in enumerate(checked):
        if "applicable" in row:
            if not isinstance(row["applicable"], bool):
                raise ReportInputError(f"validation_rows[{index}].applicable is malformed")
            validation_applicable[identity] = row["applicable"]
        elif "applicability_status" in row:
            status = _text(row["applicability_status"], f"validation_rows[{index}].applicability_status")
            if status == "applicable":
                validation_applicable[identity] = True
            elif status in {"not_applicable", "inapplicable"}:
                validation_applicable[identity] = False
            else:
                raise ReportInputError("validation_rows contains an unknown applicability status")
        else:
            validation_applicable[identity] = (
                _status(row, f"validation_rows[{index}]") in _APPLICABLE_VALIDATOR_STATUSES
            )

    downstream = [identity for identity in scheduled if identity[2] in DOWNSTREAM_FAMILIES]
    output_keys = {identity for identity in downstream if identity in model_output}
    applicable = {
        identity
        for identity in output_keys
        if identity in candidates and validation_applicable.get(identity, False)
    }
    not_applicable = output_keys - applicable
    missing_output = set(downstream) - output_keys
    return {
        "denominator": _downstream_count(Counter(identity[2] for identity in output_keys)),
        "applicable": _downstream_count(Counter(identity[2] for identity in applicable)),
        "not_applicable": _downstream_count(Counter(identity[2] for identity in not_applicable)),
        "missing_model_output": _downstream_count(Counter(identity[2] for identity in missing_output)),
    }


def _generation(
    scheduled: Sequence[Identity],
    terminal: Mapping[Identity, Mapping[str, Any]],
    candidates: Mapping[Identity, Mapping[str, Any]],
) -> dict[str, Any]:
    downstream = [identity for identity in scheduled if identity[2] in DOWNSTREAM_FAMILIES]
    classifications: dict[str, Counter[str]] = {family: Counter() for family in DOWNSTREAM_FAMILIES}
    for identity in downstream:
        row = terminal.get(identity)
        if row is None:
            classification = "missing"
        else:
            terminal_status = row.get("terminal_status")
            structural_status = row.get("structural_status")
            if terminal_status in {"apparatus", "secret_contamination"} or row.get("apparatus_status") not in {"clean", None}:
                classification = "apparatus"
            elif terminal_status == "invalid":
                classification = "invalid"
            elif terminal_status == "spec_unusable" or structural_status == "unusable_spec":
                classification = "spec_unusable"
            elif structural_status == "no_change":
                classification = "no_change"
            elif structural_status == "changed":
                classification = "non_empty" if identity in candidates else "missing"
            else:
                classification = "missing"
        classifications[identity[2]][classification] += 1
    result: dict[str, Any] = {
        "denominator": _downstream_count(Counter(identity[2] for identity in downstream)),
        "terminal": _downstream_count(Counter(identity[2] for identity in downstream if identity in terminal)),
        "candidate_rows": _downstream_count(Counter(identity[2] for identity in candidates)),
    }
    for classification in ("non_empty", "no_change", "invalid", "missing", "apparatus", "spec_unusable"):
        result[classification] = _downstream_count(
            {family: classifications[family][classification] for family in DOWNSTREAM_FAMILIES}
        )
    result["status_counts"] = {
        classification: sum(classifications[family][classification] for family in DOWNSTREAM_FAMILIES)
        for classification in ("non_empty", "no_change", "invalid", "missing", "apparatus", "spec_unusable")
        if sum(classifications[family][classification] for family in DOWNSTREAM_FAMILIES)
    }
    return result


def _spec_report(
    scheduled: Sequence[Identity], terminal: Mapping[Identity, Mapping[str, Any]]
) -> dict[str, Any]:
    spec_keys = [identity for identity in scheduled if identity[2] == "spec"]
    usable = 0
    unusable = 0
    leakage = 0
    missing = 0
    apparatus = 0
    reasons: list[str] = []
    for identity in spec_keys:
        row = terminal.get(identity)
        if row is None:
            missing += 1
            continue
        status = row.get("terminal_status")
        reason = row.get("spec_validation_reason")
        if reason is not None:
            reasons.append(_text(reason, "spec_validation_reason"))
        leaks = row.get("spec_leaks", [])
        if leaks is not None and (not isinstance(leaks, list) or any(not isinstance(item, str) for item in leaks)):
            raise ReportInputError("spec_leaks is malformed")
        if leaks:
            leakage += 1
        elif isinstance(reason, str) and "leak" in reason.casefold():
            leakage += 1
        if status in {"apparatus", "secret_contamination"}:
            apparatus += 1
        elif status == "spec_unusable" or row.get("structural_status") == "unusable_spec":
            unusable += 1
        elif status == "completed" and row.get("structural_status") == "valid":
            usable += 1
        else:
            missing += 1
    return {
        "denominator": _spec_count(len(spec_keys)),
        "usable": _spec_count(usable),
        "unusable": _spec_count(unusable),
        "leakage": _spec_count(leakage),
        "missing": _spec_count(missing),
        "apparatus": _spec_count(apparatus),
        "validation_reason_counts": _status_counts(reasons),
    }


def _cost_report(
    observations: Mapping[Identity, float | None],
    scheduled: Sequence[Identity],
    source_count: int,
    currency: str | None,
) -> dict[str, Any]:
    observed_by_family: Counter[str] = Counter()
    missing_by_family: Counter[str] = Counter()
    numbers: list[float] = []
    for identity in scheduled:
        if identity not in observations or observations[identity] is None:
            missing_by_family[identity[2]] += 1
        else:
            observed_by_family[identity[2]] += 1
            numbers.append(float(observations[identity]))
    return {
        "denominator": {
            "scheduled_rows": len(scheduled),
            "cost_rows": source_count,
            "observed_values": len(numbers),
        },
        "observed": _family_count(observed_by_family),
        "missing": _family_count(missing_by_family),
        "total_exported": sum(numbers) if numbers else None,
        "currency": currency,
        "basis": "exported provider/session metadata",
    }


def build_report(
    terminal_rows: Iterable[Mapping[str, Any]] | None = None,
    *,
    scheduled_rows: Iterable[Mapping[str, Any]] | None = None,
    accepted_attempt_rows: Iterable[Mapping[str, Any]] | None = None,
    launch_attempt_rows: Iterable[Mapping[str, Any]] | None = None,
    physical_run_rows: Iterable[Mapping[str, Any]] | None = None,
    guard_rows: Iterable[Mapping[str, Any]] | None = None,
    session_rows: Iterable[Mapping[str, Any]] | None = None,
    candidate_rows: Iterable[Mapping[str, Any]] | None = None,
    validation_rows: Iterable[Mapping[str, Any]] | None = None,
    control_rows: Iterable[Mapping[str, Any]] | None = None,
    cost_rows: Iterable[Mapping[str, Any]] | None = None,
    archive_rows: Iterable[Mapping[str, Any]] | None = None,
    matched_baseline_rows: Iterable[Mapping[str, Any]] | None = None,
    plan_sha256: str | None = None,
) -> dict[str, Any]:
    """Reduce supplied frozen evidence into a deterministic mechanical report."""

    terminals = _rows(terminal_rows, "terminal_rows")
    accepted_attempts = _rows(accepted_attempt_rows, "accepted_attempt_rows")
    launches = _rows(launch_attempt_rows, "launch_attempt_rows")
    physical = _rows(physical_run_rows, "physical_run_rows")
    guards = _rows(guard_rows, "guard_rows")
    sessions = _rows(session_rows, "session_rows")
    candidates = _rows(candidate_rows, "candidate_rows")
    validations = _rows(validation_rows, "validation_rows")
    controls = _rows(control_rows, "control_rows")
    costs = _rows(cost_rows, "cost_rows")
    archives = _rows(archive_rows, "archive_rows")
    matched = _rows(matched_baseline_rows, "matched_baseline_rows")
    _reject_nonvalidator_survived(terminals, "terminal_rows")
    _reject_nonvalidator_survived(accepted_attempts, "accepted_attempt_rows")
    _reject_nonvalidator_survived(candidates, "candidate_rows")
    _reject_nonvalidator_survived(costs, "cost_rows")

    if scheduled_rows is None:
        raise ReportInputError("scheduled_rows are required and cannot be inferred")
    schedule_values = _rows(scheduled_rows, "scheduled_rows")
    scheduled, positions = _validate_schedule(schedule_values)
    primary_collections = [
        schedule_values,
        terminals,
        accepted_attempts,
        launches,
        sessions,
        candidates,
        validations,
        costs,
        physical,
    ]
    resolved_plan_hash = _plan_hashes(primary_collections, plan_sha256)

    keyed_terminals = _validate_keyed_rows(terminals, "terminal_rows", positions)
    terminal_by_key: dict[Identity, dict[str, Any]] = {}
    for index, (row, identity) in enumerate(keyed_terminals):
        if row.get("plan_sha256") is None:
            raise ReportInputError(f"terminal_rows[{index}] is missing its plan hash")
        if row.get("terminal") is not True:
            raise ReportInputError(f"terminal_rows[{index}] is not terminal")
        status = row.get("terminal_status")
        if status not in _TERMINAL_STATUSES:
            raise ReportInputError("terminal_rows contains an unknown terminal status")
        apparatus_status = row.get("apparatus_status")
        if apparatus_status is not None:
            _text(apparatus_status, f"terminal_rows[{index}].apparatus_status")
        structural_status = row.get("structural_status")
        if structural_status is not None:
            _text(structural_status, f"terminal_rows[{index}].structural_status")
        terminal_by_key[identity] = row

    accepted_checked = _accepted_attempt_rows(
        accepted_attempts,
        positions,
        terminal_by_key,
        resolved_plan_hash,
    )

    keyed_sessions, session_identities = _session_rows(sessions, positions)
    session_by_key = {identity: row for row, identity in keyed_sessions}
    for identity, row in terminal_by_key.items():
        session_id = row.get("session_id")
        if session_id is not None:
            session_text = _text(session_id, "terminal.session_id")
            mapped = session_identities.get(session_text)
            if mapped is not None and mapped != identity:
                raise ReportInputError("terminal and session logical identities disagree")
            if mapped is None:
                session_identities[session_text] = identity

    launch_checked, signal_counts = _launch_rows(launches, positions, resolved_plan_hash)
    signal_counts = {signal: signal_counts.get(signal, 0) for signal in sorted(_LAUNCH_SIGNALS)}
    physical_checked = _physical_runs(physical, resolved_plan_hash)
    guard_checked, decisions = _guard_rows(guards, positions, session_identities)
    candidate_checked = _candidate_rows(candidates, positions, resolved_plan_hash)
    candidate_by_key = {identity: row for row, identity in candidate_checked}
    for identity in candidate_by_key:
        terminal = terminal_by_key.get(identity)
        if terminal is None or terminal.get("structural_status") != "changed":
            raise ReportInputError("candidate_rows has no changed terminal backing")

    terminal_counts = Counter(identity[2] for identity in terminal_by_key)
    schedule_counts = Counter(identity[2] for identity in scheduled)
    untouched_counts = Counter(identity[2] for identity in scheduled if identity not in terminal_by_key)
    quota_counts = Counter(
        identity[2]
        for _row, identity in launch_checked
        if _row.get("signal_id") in _QUOTA_SIGNALS
    )
    apparatus_counts = Counter(
        identity[2]
        for identity, row in terminal_by_key.items()
        if row.get("terminal_status") in {"apparatus", "secret_contamination"}
        or row.get("apparatus_status") not in {"clean", None}
    )
    structural_counts = Counter(
        identity[2]
        for identity, row in terminal_by_key.items()
        if row.get("structural_status") not in _STRUCTURAL_NOT_MEASURED
    )
    tool_calls: Counter[str] = Counter()
    for identity in scheduled:
        if identity not in terminal_by_key:
            continue
        value = terminal_by_key[identity].get("tool_calls")
        if value is None:
            value = session_by_key.get(identity, {}).get("tool_calls")
        number = _int_or_none(value, "tool_calls")
        if number is not None:
            tool_calls[identity[2]] += number

    cost_observations, cost_source_count, cost_currency = _cost_rows(costs, terminal_by_key, scheduled, positions)
    validation_report = _validation(validations, controls, scheduled, positions, candidate_by_key)
    model_output_report, model_output_keys = _model_output(scheduled, launch_checked)
    applicability_report = _applicability(
        scheduled,
        model_output_keys,
        candidate_by_key,
        validations,
        positions,
    )
    archive_inventory = _archive_inventory(archives)
    matched_report = _matched(matched, positions)
    telemetry_report = _telemetry(
        scheduled,
        terminal_by_key,
        session_by_key,
        terminal_counts,
        len(session_identities),
    )

    itt = {
        "denominator": _family_count(schedule_counts),
        "terminal": _family_count(terminal_counts),
        "untouched": _family_count(untouched_counts),
    }
    accepted_counts = Counter(identity[2] for _row, identity in accepted_checked)
    attempts = {
        "denominator": _family_count(accepted_counts),
        "missing": _family_count(
            Counter(identity[2] for identity in scheduled if identity not in {key for _row, key in accepted_checked})
        ),
        "retry_count": sum(int(row.get("retry_count", 0)) for row, _identity_value in accepted_checked),
    }
    structural = {
        "denominator": _family_count(terminal_counts),
        "measured": _family_count(structural_counts),
        "status_counts": _status_counts(
            str(row.get("structural_status"))
            for row in terminal_by_key.values()
            if row.get("structural_status") is not None
        ),
    }
    quota = {
        "denominator": {
            "launch_attempts": len(launch_checked),
            "physical_runs": len(physical_checked),
        },
        "signals": signal_counts,
        "accepted": {
            "spec": sum(1 for row, identity in launch_checked if row.get("signal_id") == "assistant_result" and identity[2] == "spec"),
            "alternate": sum(1 for row, identity in launch_checked if row.get("signal_id") == "assistant_result" and identity[2] == "alternate"),
            "semantic": sum(1 for row, identity in launch_checked if row.get("signal_id") == "assistant_result" and identity[2] == "semantic"),
        },
        "pauses": _family_count(quota_counts),
        "untouched": _family_count(untouched_counts),
    }
    quota["accepted"]["total"] = sum(quota["accepted"].values())
    safety = {
        "denominator": {
            "terminal_rows": len(terminal_by_key),
            "launch_attempts": len(launch_checked),
            "physical_runs": len(physical_checked),
            "guard_decisions": len(guard_checked),
        },
        "apparatus": _family_count(apparatus_counts),
        "secret_contamination": _family_count(
            Counter(identity[2] for identity, row in terminal_by_key.items() if row.get("terminal_status") == "secret_contamination")
        ),
        "guard_decisions": {key: decisions.get(key, 0) for key in ("allow", "deny")},
        "denied_attempts": decisions.get("deny", 0),
    }
    tool = {
        "denominator": {"guard_decisions": len(guard_checked), "sessions": len(session_identities)},
        "allowed": decisions.get("allow", 0),
        "denied": decisions.get("deny", 0),
        "disallowed_attempts": decisions.get("deny", 0),
        "tool_calls": _family_count(tool_calls),
    }
    generation_report = _generation(scheduled, terminal_by_key, candidate_by_key)
    report = {
        "schema_version": 1,
        "report_type": "opencode_go_census_mechanical",
        "experiment_id": scheduled[0][0],
        "plan_sha256": resolved_plan_hash,
        "attempts": attempts,
        "itt": itt,
        "structural": structural,
        "quota": quota,
        "safety": safety,
        "model_output": model_output_report,
        "applicability": applicability_report,
        "spec": _spec_report(scheduled, terminal_by_key),
        "generation": generation_report,
        "tool": tool,
        "telemetry": telemetry_report,
        "cost": _cost_report(cost_observations, scheduled, cost_source_count, cost_currency),
        "validation": validation_report,
        "matched": matched_report,
        "archive_inventory": archive_inventory,
        "physical_runs": physical_checked,
    }
    _reject_sensitive(report, "report")
    return report


build_census_report = build_report
build_pre_adjudication_report = build_report
report_census = build_report


__all__ = [
    "CENSUS_COUNTS",
    "DOWNSTREAM_FAMILIES",
    "FAMILIES",
    "ReportError",
    "ReportInputError",
    "build_census_report",
    "build_pre_adjudication_report",
    "build_report",
    "canonical_json_bytes",
    "report_census",
    "to_json_bytes",
]
