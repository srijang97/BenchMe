"""Pure planning and fail-closed Qwen stage coordination.

The coordinator owns the frozen handoff, logical scheduling, and durable stage
barriers. Provider calls are injected by the caller; planning and dry-run paths
never construct a provider, store, SSH client, or output.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any

try:  # pragma: no cover - supports package and miner-script imports
    from . import inference, prompts, validate_response
    from .experiment import validate_experiment_id
    from .pipeline_records import LogicalOutcomeKey
except ImportError:  # pragma: no cover
    import inference  # type: ignore
    import prompts  # type: ignore
    import validate_response  # type: ignore
    from experiment import validate_experiment_id  # type: ignore
    from pipeline_records import LogicalOutcomeKey  # type: ignore


ROOT = Path(__file__).resolve().parent
BENCH_ROOT = ROOT.parent
CAPSULE_SOURCE_PATH = BENCH_ROOT / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
HISTORICAL_SPEC_PATH = BENCH_ROOT / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json"
RECIPE_PATH = ROOT / "recipes" / "qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
PROMPTS_PATH = ROOT / "prompts.py"
VALIDATOR_PATH = ROOT / "validate_response.py"
TOKENIZER_COUNTS_PATH = BENCH_ROOT / "docs" / "miner" / "2026-08-20-qwen-tokenizer-counts.json"
PREREGISTRATION_PATH = BENCH_ROOT / "docs" / "miner" / "2026-08-23-qwen-pipeline-preregistration.json"

CAPSULE_SOURCE_SHA256 = "2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e"
RECIPE_RAW_SHA256 = "5362a3ec31a6e0a1aec1dc5b85a5f52927b1f2403bf17ba64b52538401a1b57e"
RECIPE_SHA256 = "75d7faf34d814551a5005ed89ee742e82d9650f453901b26af5049ab4786d94c"
MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
SERVED_MODEL_ALIAS = "benchme-qwen3.8-27b-bf16"
DEFAULT_SEMANTIC_ANGLES = prompts.ANGLES
SOURCE_MODES = ("production", "comparison")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
CAPSULE_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9._:-]+$")
TERMINAL_STATUSES = frozenset({"completed", "invalid", "apparatus_stop", "session_limit"})
PROVENANCE_FIELDS = frozenset({"provider", "model_repository", "model_revision", "recipe_hash"})
PRODUCTION_ROW_FIELDS = frozenset(
    {
        "provider", "model", "served_model_alias", "model_repository", "model_revision",
        "precision", "thinking", "recipe_raw_sha256", "recipe_hash", "prompt_sha256",
        "schema_sha256", "capsule_source_sha256", "source_file_path", "source_file_sha256",
        "capsule_source_row_sha256", "experiment_id", "run_id", "request_id",
        "attempt_count", "retry_count", "finish_reason", "terminal", "terminal_status",
        "raw_attempt_path", "raw_attempt_sha256", "provenance", "apparatus_status",
        "structural_status", "substantive_status", "hidden_status", "queue_ms", "seed",
        "code_path_count", "run_evidence_root",
    }
)
FORBIDDEN_RAW_KEYS = {
    "raw_response", "raw_response_text", "raw_response_body", "response_body",
    "request_body", "transcript", "body",
}


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA256_RE.fullmatch(value))


def _is_capsule_sha(value: Any) -> bool:
    return isinstance(value, str) and bool(CAPSULE_SHA_RE.fullmatch(value))


def _read_json(value: Any) -> Any:
    if isinstance(value, (str, Path)):
        return json.loads(Path(value).read_text(encoding="utf-8"))
    return deepcopy(value)


def _assert_no_symlink_ancestor(path: Path, label: str) -> None:
    candidate = Path(path)
    while True:
        if candidate.exists() and candidate.is_symlink():
            raise ValueError(f"{label} must not use a symlink ancestor: {candidate}")
        if candidate.parent == candidate:
            break
        candidate = candidate.parent


def _resolve_contained(path: str | Path, root: str | Path, label: str) -> Path:
    candidate = Path(path)
    root_path = Path(root)
    _assert_no_symlink_ancestor(candidate, label)
    _assert_no_symlink_ancestor(root_path, label)
    resolved_root = root_path.resolve()
    resolved_candidate = candidate.resolve(strict=False)
    try:
        resolved_candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"{label} is not contained under the allowed root") from exc
    return resolved_candidate


def _rows_and_metadata(records: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    payload = _read_json(records)
    if isinstance(payload, Mapping):
        rows = payload.get("specs", payload.get("rows"))
        if rows is None:
            raise ValueError("frozen specification source must contain specs or rows")
        metadata = dict(payload)
    elif isinstance(payload, Sequence) and not isinstance(payload, (str, bytes, bytearray)):
        rows, metadata = payload, {}
    else:
        raise TypeError("frozen specification source must be a JSON object or row sequence")
    if not isinstance(rows, list) or any(not isinstance(row, Mapping) for row in rows):
        raise ValueError("frozen specification rows must be a list of objects")
    return [dict(row) for row in rows], metadata


def _capsule_rows(source: Any) -> tuple[Mapping[str, Any], ...]:
    payload = _read_json(source)
    if isinstance(payload, Mapping) and isinstance(payload.get("capsules"), list):
        rows = payload["capsules"]
    elif isinstance(payload, Mapping) and isinstance(payload.get("specs"), list):
        rows = payload["specs"]
    elif isinstance(payload, Sequence) and not isinstance(payload, (str, bytes, bytearray)):
        rows = payload
    else:
        raise ValueError("capsule source must contain a capsules/specs list")
    if any(not isinstance(row, Mapping) for row in rows):
        raise ValueError("capsule source rows must be objects")
    return tuple(dict(row) for row in rows)


def _expected_capsule_order() -> tuple[str, ...]:
    return tuple(row["sha"] for row in _capsule_rows(CAPSULE_SOURCE_PATH))


def _historical_baseline() -> dict[str, Mapping[str, Any]]:
    try:
        payload = _read_json(HISTORICAL_SPEC_PATH)
        return {row["sha"]: row for row in payload.get("specs", [])}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def _known_spec_prompt_hashes() -> set[str]:
    try:
        payload = _read_json(TOKENIZER_COUNTS_PATH)
        return {
            row["prompt_sha256"]
            for row in payload["maps"]["nonthinking"]["eligible_prompt_identities"]
            if row.get("family") == "spec"
        }
    except (OSError, ValueError, TypeError, KeyError):
        return set()


def _reject_raw_or_secret(value: Any, field_name: str = "record") -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            normalized = str(key).casefold().replace("-", "_")
            if normalized in FORBIDDEN_RAW_KEYS and child is not None:
                raise ValueError(f"{field_name} cannot contain raw response/body content")
            if normalized in {"token", "password", "secret", "authorization", "api_key"} and child is not None:
                raise ValueError(f"{field_name} contains a secret-bearing field")
            _reject_raw_or_secret(child, f"{field_name}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _reject_raw_or_secret(child, f"{field_name}[{index}]")


def _source_metadata(metadata: Mapping[str, Any], mode: str) -> tuple[str, str, tuple[str, ...], Path | None, Path | None]:
    if mode not in SOURCE_MODES:
        raise ValueError("source mode must be production or comparison")
    source_type = metadata.get("source_type") or (
        "qwen_spec_handoff" if mode == "production" else "historical_comparison"
    )
    if not isinstance(source_type, str) or not source_type:
        raise ValueError("source_type must be a non-empty string")
    expected_order = _expected_capsule_order()
    source_path_value = metadata.get("capsule_source_path")
    source_path = Path(source_path_value) if source_path_value else None
    evidence_root_value = metadata.get("run_evidence_root")
    evidence_root = Path(evidence_root_value) if evidence_root_value else None
    declared_source = metadata.get("source_sha256")
    if declared_source is not None and not _is_sha256(declared_source):
        raise ValueError("source_sha256 must be a lowercase SHA-256 digest")
    if mode == "production":
        if source_type != "qwen_spec_handoff":
            raise ValueError("production source_type must be qwen_spec_handoff")
        if source_path is None:
            raise ValueError("production handoff must name the capsule source on disk")
        _assert_no_symlink_ancestor(source_path, "capsule source")
        if not source_path.exists():
            raise ValueError("named capsule source does not exist")
        actual = _sha256(source_path.read_bytes())
        if actual != CAPSULE_SOURCE_SHA256 or declared_source != actual:
            raise ValueError("capsule source hash does not match the tracked source")
        order = metadata.get("source_order")
        if order != list(expected_order):
            raise ValueError("production handoff source order does not match the tracked source")
        if evidence_root is None or not evidence_root.is_dir():
            raise ValueError("production handoff must name an existing run evidence root")
        _assert_no_symlink_ancestor(evidence_root, "run evidence root")
        return source_type, actual, expected_order, source_path, evidence_root
    if declared_source is not None and declared_source != CAPSULE_SOURCE_SHA256:
        raise ValueError("capsule source hash does not match the frozen 30-capsule source")
    return source_type, declared_source or CAPSULE_SOURCE_SHA256, expected_order, source_path, evidence_root


def _row_identity(row: Mapping[str, Any]) -> str:
    value = row.get("sha", row.get("capsule_sha"))
    if not _is_capsule_sha(value):
        raise ValueError("specification row capsule SHA must be a lowercase 40-character hash")
    return value


def _validate_provenance(row: Mapping[str, Any], mode: str) -> None:
    provenance = row.get("provenance")
    if mode == "production":
        if not isinstance(provenance, Mapping) or not provenance:
            raise ValueError("production row provenance is required")
        if set(provenance) != PROVENANCE_FIELDS:
            raise ValueError("production row provenance has an unexpected keyset")
        if provenance.get("provider") != "qwen" or provenance.get("model_repository") != MODEL_REPOSITORY:
            raise ValueError("production row provenance does not identify Qwen")
        if provenance.get("model_revision") != MODEL_REVISION or provenance.get("recipe_hash") != RECIPE_SHA256:
            raise ValueError("production row provenance does not match the frozen recipe")
    elif "source_model_provenance" in row:
        source_provenance = row["source_model_provenance"]
        if not isinstance(source_provenance, Mapping) or not source_provenance:
            raise ValueError("source_model_provenance must be a non-empty object")
    if "source_model_provenance" in row:
        source_provenance = row["source_model_provenance"]
        if not isinstance(source_provenance, Mapping) or not source_provenance:
            raise ValueError("source_model_provenance must be a non-empty object")
        for key, value in source_provenance.items():
            if str(key).endswith(("sha256", "hash")) and value is not None and not _is_sha256(value):
                raise ValueError("provenance hash must be a lowercase SHA-256 digest")


def _validate_prompt_and_schema(row: Mapping[str, Any]) -> None:
    for field_name in ("prompt_sha256", "schema_sha256"):
        if not _is_sha256(row.get(field_name)):
            raise ValueError(f"imported specification {field_name} is malformed")
    expected_schema = inference.canonical_sha256(validate_response.json_schema_for("spec"))
    if row["schema_sha256"] != expected_schema:
        raise ValueError("imported specification schema does not match")
    known_prompts = _known_spec_prompt_hashes()
    if known_prompts and row["prompt_sha256"] not in known_prompts:
        raise ValueError("imported specification prompt does not match the frozen prompt panel")
    prompt = row.get("prompt") or row.get("prompt_text")
    if prompt is not None and _sha256(str(prompt).encode("utf-8")) != row["prompt_sha256"]:
        raise ValueError("imported specification prompt does not match its hash")


def _validate_production_row(row: Mapping[str, Any], source_sha256: str, source_path: Path, evidence_root: Path) -> None:
    missing = sorted(PRODUCTION_ROW_FIELDS - set(row))
    if missing:
        raise ValueError(f"production handoff row is missing fields: {missing}")
    if row.get("provider") != "qwen" or row.get("model_repository") != MODEL_REPOSITORY:
        raise ValueError("production frozen source requires provider=Qwen and exact model identity")
    if row.get("model_revision") != MODEL_REVISION or row.get("served_model_alias") != SERVED_MODEL_ALIAS:
        raise ValueError("production frozen source model identity does not match")
    if row.get("model") != SERVED_MODEL_ALIAS or row.get("precision") != "bf16" or row.get("thinking") is not False:
        raise ValueError("production frozen source precision/thinking identity does not match")
    if row.get("recipe_raw_sha256") != RECIPE_RAW_SHA256 or row.get("recipe_hash") != RECIPE_SHA256:
        raise ValueError("production frozen source recipe identity does not match")
    if row.get("capsule_source_sha256") != source_sha256 or row.get("source_file_sha256") != source_sha256:
        raise ValueError("production row source hash does not match the named source")
    if Path(row["source_file_path"]).resolve() != source_path.resolve():
        raise ValueError("production row source path does not match the named source")
    if not _is_sha256(row["capsule_source_row_sha256"]):
        raise ValueError("capsule_source_row_sha256 must be a lowercase SHA-256 digest")
    for field_name in ("experiment_id", "run_id", "request_id", "raw_attempt_path", "finish_reason", "terminal_status"):
        if not isinstance(row.get(field_name), str) or not row[field_name].strip():
            raise ValueError(f"production row {field_name} is required")
    if not RUN_ID_RE.fullmatch(row["run_id"]) or not RUN_ID_RE.fullmatch(row["request_id"]):
        raise ValueError("production row run/request identity is malformed")
    if row.get("attempt_count") != 1 or row.get("retry_count") != 0:
        raise ValueError("production frozen source permits exactly one attempt and zero retries")
    if row.get("terminal") is not True:
        raise ValueError("production frozen source requires a terminal record")
    if row["terminal_status"] not in TERMINAL_STATUSES:
        raise ValueError("production row terminal classification is unknown")
    if not _is_sha256(row["raw_attempt_sha256"]):
        raise ValueError("raw_attempt_sha256 must be a lowercase SHA-256 digest")
    row_evidence_root = Path(row["run_evidence_root"])
    if row_evidence_root.resolve() != evidence_root.resolve():
        raise ValueError("raw attempt evidence root does not match the handoff root")
    raw_path = _resolve_contained(row["raw_attempt_path"], evidence_root, "raw attempt reference")
    if not raw_path.is_file() or raw_path.is_symlink():
        raise ValueError("raw attempt reference must resolve to an existing regular file")
    if _sha256(raw_path.read_bytes()) != row["raw_attempt_sha256"]:
        raise ValueError("raw attempt bytes do not match raw_attempt_sha256")
    for field_name in ("apparatus_status", "structural_status", "substantive_status", "hidden_status"):
        if not isinstance(row.get(field_name), str) or not row[field_name].strip():
            raise ValueError(f"production row {field_name} is required")
    if isinstance(row.get("queue_ms"), bool) or not isinstance(row.get("queue_ms"), (int, float)):
        raise ValueError("production row queue_ms telemetry is required")
    if isinstance(row.get("seed"), bool) or not isinstance(row.get("seed"), int):
        raise ValueError("production row seed telemetry is required")
    _validate_prompt_and_schema(row)
    _validate_provenance(row, "production")


def _validate_rows(
    rows: list[dict[str, Any]], metadata: Mapping[str, Any], mode: str
) -> tuple[tuple[dict[str, Any], ...], str, tuple[str, ...], str, Path | None, Path | None]:
    if len(rows) != 30:
        raise ValueError(f"frozen specification source must contain all 30 rows, got {len(rows)}")
    source_type, source_sha256, expected_order, source_path, evidence_root = _source_metadata(metadata, mode)
    baseline = _historical_baseline()
    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    disk_capsules = {row["sha"]: row for row in _capsule_rows(CAPSULE_SOURCE_PATH)}
    for index, row in enumerate(rows, 1):
        _reject_raw_or_secret(row, f"row[{index}]")
        capsule_sha = _row_identity(row)
        if capsule_sha in seen:
            raise ValueError(f"duplicate specification row for capsule {capsule_sha}")
        seen.add(capsule_sha)
        if row.get("row_index", index) != index or capsule_sha != expected_order[index - 1]:
            raise ValueError("specification capsule identity/order does not match the frozen source")
        if mode == "production":
            _validate_production_row(row, source_sha256, source_path, evidence_root)  # type: ignore[arg-type]
            expected_row_hash = _sha256(inference.canonical_json_bytes(disk_capsules[capsule_sha]))
            if row["capsule_source_row_sha256"] != expected_row_hash:
                raise ValueError("capsule source row hash does not match the named source")
        else:
            if "source_file_sha256" in row and not _is_sha256(row["source_file_sha256"]):
                raise ValueError("source_file_sha256 must be a lowercase SHA-256 digest")
            historical = baseline.get(capsule_sha)
            if historical is not None and "source_file_sha256" in row and row["source_file_sha256"] != historical.get("source_file_sha256"):
                raise ValueError("source file hash does not match the historical specification row")
            _validate_provenance(row, mode)
            if row.get("provider") == "qwen":
                raise ValueError("Qwen-shaped rows require production source mode")
        spec = row.get("spec")
        eligible = (
            isinstance(spec, str) and bool(spec.strip()) and row.get("unclear") is False
            and row.get("leaked") is False and row.get("symbols_leaked") in (None, [])
        )
        code_path_count = row.get("code_path_count")
        if code_path_count is not None and (isinstance(code_path_count, bool) or not isinstance(code_path_count, int) or code_path_count < 1):
            raise ValueError("code_path_count must be a positive integer")
        quality_gate = True
        if mode == "production":
            quality_gate = (
                row.get("terminal_status") == "completed"
                and row.get("apparatus_status") == "clean"
                and row.get("structural_status") in {"valid", "clean"}
            )
        eligible = eligible and quality_gate
        callable_expected = eligible and code_path_count == 1
        if "eligible" in row and row["eligible"] != eligible:
            raise ValueError("specification eligibility does not match its structural fields")
        if "alternate_callable" in row and row["alternate_callable"] != callable_expected:
            raise ValueError("unclear/leaked or multi-file rows cannot be marked callable")
        if "alternate_call_count" in row and row["alternate_call_count"] != (2 if callable_expected else 0):
            raise ValueError("alternate call count does not match callable eligibility")
        normalized_row = dict(row)
        normalized_row.update({"sha": capsule_sha, "eligible": eligible, "alternate_callable": callable_expected, "alternate_call_count": 2 if callable_expected else 0})
        normalized.append(normalized_row)
    return tuple(normalized), source_sha256, expected_order, source_type, source_path, evidence_root


@dataclass(frozen=True, slots=True)
class FrozenSpecSource:
    path: Path | None
    file_sha256: str
    source_sha256: str
    rows: tuple[Mapping[str, Any], ...]
    provenance: Mapping[str, Any]
    mode: str = "comparison"
    source_type: str = "historical_comparison"
    capsule_source_path: Path | None = None
    source_order: tuple[str, ...] = ()
    run_evidence_root: Path | None = None

    @property
    def visible_rows(self) -> tuple[Mapping[str, Any], ...]:
        return self.rows

    @property
    def eligible_rows(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(row for row in self.rows if row["eligible"])

    @property
    def callable_rows(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(row for row in self.rows if row["alternate_callable"])

    @property
    def ineligible_rows(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(row for row in self.rows if not row["eligible"])

    @property
    def callable_capsule_shas(self) -> tuple[str, ...]:
        return tuple(row["sha"] for row in self.callable_rows)

    @property
    def entries(self) -> Mapping[str, str]:
        return MappingProxyType({row["sha"]: row["spec"] for row in self.eligible_rows})

    @property
    def exclusions(self) -> Mapping[str, str]:
        return MappingProxyType({row["sha"]: row.get("alternate_eligibility_reason", "ineligible") for row in self.rows if not row["alternate_callable"]})

    @property
    def denominators(self) -> Mapping[str, int]:
        return MappingProxyType({
            "spec": len(self.rows),
            "spec_eligible": len(self.eligible_rows),
            "spec_ineligible": len(self.ineligible_rows),
            "alternate_callable": len(self.callable_rows),
            "alternate_calls": len(self.callable_rows) * 2,
        })


def freeze_spec_source(records: Any, destination: str | Path | None = None, *, mode: str = "comparison", approved_root: str | Path | None = None) -> FrozenSpecSource:
    """Validate and optionally write a single immutable source handoff."""

    rows, metadata = _rows_and_metadata(records)
    normalized, source_sha256, expected_order, source_type, source_path, evidence_root = _validate_rows(rows, metadata, mode)
    provenance = metadata.get("provenance") or {}
    payload = {
        "schema_version": 2,
        "source_mode": mode,
        "source_type": source_type,
        "capsule_source_path": str(source_path) if source_path is not None else None,
        "run_evidence_root": str(evidence_root) if evidence_root is not None else None,
        "source_sha256": source_sha256,
        "source_order": list(expected_order),
        "provenance": provenance,
        "rows": normalized,
        "denominators": {
            "spec": 30,
            "spec_eligible": sum(row["eligible"] for row in normalized),
            "spec_ineligible": sum(not row["eligible"] for row in normalized),
            "alternate_callable": sum(row["alternate_callable"] for row in normalized),
            "alternate_calls": sum(row["alternate_callable"] for row in normalized) * 2,
        },
    }
    encoded = inference.canonical_json_bytes(payload) + b"\n"
    target = Path(destination) if destination is not None else None
    if target is not None:
        _assert_no_symlink_ancestor(target, "frozen handoff destination")
        if approved_root is not None:
            _resolve_contained(target, approved_root, "frozen handoff destination")
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    return FrozenSpecSource(
        path=target,
        file_sha256=_sha256(encoded),
        source_sha256=source_sha256,
        rows=tuple(MappingProxyType(dict(row)) for row in normalized),
        provenance=MappingProxyType(dict(provenance)) if isinstance(provenance, Mapping) else MappingProxyType({}),
        mode=mode,
        source_type=source_type,
        capsule_source_path=source_path,
        source_order=expected_order,
        run_evidence_root=evidence_root,
    )


def load_frozen_spec_source(path: str | Path) -> FrozenSpecSource:
    target = Path(path)
    raw = target.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, Mapping) or not isinstance(payload.get("rows"), list):
        raise ValueError("frozen handoff must contain rows")
    mode = payload.get("source_mode", "comparison")
    rows, source_sha256, expected_order, source_type, source_path, evidence_root = _validate_rows([dict(row) for row in payload["rows"]], payload, mode)
    if payload.get("source_order") != list(expected_order):
        raise ValueError("frozen handoff source order is not canonical")
    expected_denominators = {
        "spec": 30,
        "spec_eligible": sum(row["eligible"] for row in rows),
        "spec_ineligible": sum(not row["eligible"] for row in rows),
        "alternate_callable": sum(row["alternate_callable"] for row in rows),
        "alternate_calls": sum(row["alternate_callable"] for row in rows) * 2,
    }
    if payload.get("denominators") != expected_denominators:
        raise ValueError("frozen handoff denominators are not canonical")
    return FrozenSpecSource(
        path=target,
        file_sha256=_sha256(raw),
        source_sha256=source_sha256,
        rows=tuple(MappingProxyType(dict(row)) for row in rows),
        provenance=MappingProxyType(dict(payload.get("provenance") or {})),
        mode=mode,
        source_type=source_type,
        capsule_source_path=source_path,
        source_order=expected_order,
        run_evidence_root=evidence_root,
    )


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    experiment_id: str = "qwen-three-generator-pilot"
    capsule_source: Any = field(default_factory=lambda: CAPSULE_SOURCE_PATH)
    frozen_spec_source: FrozenSpecSource | None = None
    source_mode: str = "production"
    source_type: str = "qwen_spec_handoff"
    capsule_source_sha256: str = CAPSULE_SOURCE_SHA256
    family_treatments: Mapping[str, Any] = field(default_factory=dict)
    counts: Mapping[str, int] = field(default_factory=dict)
    jobs: Mapping[str, int] = field(default_factory=dict)
    prompts: Mapping[str, str] = field(default_factory=dict)
    schemas: Mapping[str, str] = field(default_factory=dict)
    controllers: Mapping[str, str] = field(default_factory=dict)
    validator: str = ""
    runtime_hashes: Mapping[str, str] = field(default_factory=dict)
    semantic_angles: tuple[str, ...] = DEFAULT_SEMANTIC_ANGLES
    semantic_selection: str | None = None
    output_root: Path | None = None
    enforce_preregistration: bool = False

    def __post_init__(self) -> None:
        validate_experiment_id(self.experiment_id)
        if self.source_mode not in SOURCE_MODES:
            raise ValueError("source_mode must be production or comparison")
        if len(self.semantic_angles) != 4 or len(set(self.semantic_angles)) != 4:
            raise ValueError("exactly four distinct semantic angles are required")
        for name in ("family_treatments", "counts", "jobs", "prompts", "schemas", "controllers", "runtime_hashes"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
        if self.output_root is not None:
            object.__setattr__(self, "output_root", Path(self.output_root))


def _validate_config(config: PipelineConfig) -> None:
    expected_maps = {
        "family_treatments": {"spec", "alternate", "semantic"},
        "counts": {"spec", "semantic_per_capsule", "alternate_per_callable"},
        "jobs": {"spec", "alternate", "semantic"},
        "prompts": {"spec", "alternate", "semantic"},
        "schemas": {"spec", "alternate", "semantic"},
        "controllers": {"qwen", "dsh"},
        "runtime_hashes": {"recipe", "model_revision"},
    }
    for name, expected in expected_maps.items():
        if set(getattr(config, name)) != expected:
            raise ValueError(f"{name} must have exact keys {sorted(expected)}")
    if dict(config.family_treatments) != {
        "spec": "direct-qwen",
        "alternate": "dsh",
        "semantic": "dsh-virtual-region",
    }:
        raise ValueError("family treatments do not match the preregistered controller contract")
    if dict(config.jobs) != {"spec": 2, "alternate": 4, "semantic": 4}:
        raise ValueError("jobs do not match the preregistered bounded dispatcher contract")
    if dict(config.counts) != {"spec": 30, "semantic_per_capsule": 4, "alternate_per_callable": 2}:
        raise ValueError("counts do not match the preregistered formulas")
    for name in ("prompts", "schemas", "controllers"):
        if any(not _is_sha256(value) for value in getattr(config, name).values()):
            raise ValueError(f"{name} must contain lowercase SHA-256 identities")
    if not _is_sha256(config.validator) or not _is_sha256(config.runtime_hashes["recipe"]):
        raise ValueError("validator and recipe identities must be lowercase SHA-256 digests")
    if config.capsule_source_sha256 != CAPSULE_SOURCE_SHA256:
        raise ValueError("capsule source digest does not match the preregistered source")
    if config.source_mode == "production":
        source_path = Path(config.capsule_source)
        _assert_no_symlink_ancestor(source_path, "capsule source")
        if not source_path.is_file() or _sha256(source_path.read_bytes()) != config.capsule_source_sha256:
            raise ValueError("capsule source file identity does not match the preregistered source")
    if config.output_root is not None:
        _assert_no_symlink_ancestor(config.output_root, "experiment output root")
    if config.runtime_hashes["model_revision"] != MODEL_REVISION:
        raise ValueError("runtime model revision does not match the preregistered revision")
    if any(isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 64 for value in config.jobs.values()):
        raise ValueError("jobs must be bounded positive integers")
    if config.frozen_spec_source is not None:
        if config.frozen_spec_source.mode != config.source_mode:
            raise ValueError("config and frozen source modes do not match")
        if config.source_mode == "production" and config.frozen_spec_source.source_type != config.source_type:
            raise ValueError("config and frozen source types do not match")
    if config.enforce_preregistration:
        _validate_preregistration(config)


def _validate_preregistration(config: PipelineConfig) -> None:
    try:
        prereg = _read_json(PREREGISTRATION_PATH)
        source_path = Path(prereg["capsule_source"]["path"])
        if not source_path.is_absolute():
            source_path = BENCH_ROOT / source_path
        source_hash = _sha256(source_path.read_bytes())
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("preregistration identity bundle is unreadable") from exc
    if source_path.resolve() != Path(config.capsule_source).resolve() or source_hash != prereg["capsule_source"]["sha256"]:
        raise ValueError("capsule source identity does not match preregistration")
    prompt_hash = _sha256(PROMPTS_PATH.read_bytes())
    if prereg["prompt_builder"]["sha256"] != prompt_hash or any(value != prompt_hash for value in config.prompts.values()):
        raise ValueError("prompt builder identity does not match preregistration")
    if prereg["schemas"] != dict(config.schemas):
        raise ValueError("schema identities do not match preregistration")
    if prereg["validator"]["sha256"] != config.validator:
        raise ValueError("validator identity does not match preregistration")
    if prereg["recipe"]["canonical_sha256"] != config.runtime_hashes["recipe"] or prereg["model"]["revision"] != config.runtime_hashes["model_revision"]:
        raise ValueError("recipe/runtime identity does not match preregistration")
    for name, entry in (("qwen", prereg["controllers"]["qwen_pipeline"]), ("dsh", prereg["controllers"]["dsh_pipeline"])):
        if config.controllers[name] != entry["sha256"]:
            raise ValueError(f"{name} controller identity does not match preregistration")
        controller_path = BENCH_ROOT / entry["path"]
        if _sha256(controller_path.read_bytes()) != entry["sha256"]:
            raise ValueError(f"{name} controller file hash does not match preregistration")


@dataclass(frozen=True, slots=True)
class PipelineItem:
    key: LogicalOutcomeKey
    row_index: int
    angle: str | None = None
    callable_spec: bool = False


@dataclass(frozen=True, slots=True)
class PipelineStage:
    name: str
    items: tuple[PipelineItem, ...]


@dataclass(frozen=True, slots=True)
class PipelinePlan:
    config: PipelineConfig
    stages: tuple[PipelineStage, ...]
    frozen_spec_source: FrozenSpecSource | None

    @property
    def stage_names(self) -> tuple[str, ...]:
        return tuple(stage.name for stage in self.stages)

    @property
    def stage_order(self) -> tuple[str, ...]:
        return self.stage_names

    @property
    def logical_keys(self) -> tuple[LogicalOutcomeKey, ...]:
        return tuple(item.key for stage in self.stages for item in stage.items)

    @property
    def keys(self) -> tuple[LogicalOutcomeKey, ...]:
        return self.logical_keys

    @property
    def spec_items(self) -> tuple[PipelineItem, ...]:
        return self.stages[0].items

    @property
    def alternate_items(self) -> tuple[PipelineItem, ...]:
        return next(stage.items for stage in self.stages if stage.name == "alternate")

    @property
    def semantic_items(self) -> tuple[PipelineItem, ...]:
        return next(stage.items for stage in self.stages if stage.name == "semantic")


@dataclass(frozen=True, slots=True)
class PipelineStageTransport:
    """Typed provider adapter for exactly one production stage."""

    stage: str
    treatment: str
    provider: str
    jobs: int
    runner: Callable[[PipelineItem], Any]


@dataclass(frozen=True, slots=True)
class PipelineTransportMap:
    """Explicit stage-to-provider mapping used by production coordinators."""

    store: Any
    spec: PipelineStageTransport
    alternate: PipelineStageTransport
    semantic: PipelineStageTransport


def validate_stage_transport_map(
    transports: PipelineTransportMap, config: PipelineConfig
) -> None:
    """Reject monolithic or wrong-provider dispatch before a provider call."""

    _validate_config(config)
    if not isinstance(transports, PipelineTransportMap):
        raise TypeError("production pipeline requires a typed stage transport map")
    if config.semantic_selection != config.family_treatments["semantic"]:
        raise ValueError("semantic selection is absent or unknown")
    expected = {
        "spec": ("direct-qwen", "qwen", 2),
        "alternate": ("dsh", "dsh", 4),
        "semantic": ("dsh-virtual-region", "dsh", 4),
    }
    for stage_name, adapter in (
        ("spec", transports.spec),
        ("alternate", transports.alternate),
        ("semantic", transports.semantic),
    ):
        treatment, provider, jobs = expected[stage_name]
        if not isinstance(adapter, PipelineStageTransport):
            raise TypeError(f"{stage_name} stage requires a typed provider adapter")
        if adapter.stage != stage_name or adapter.treatment != treatment:
            raise ValueError(f"{stage_name} stage treatment identity does not match preregistration")
        if adapter.provider != provider:
            raise ValueError(f"{stage_name} stage provider must be {provider}")
        if adapter.jobs != jobs:
            raise ValueError(f"{stage_name} stage jobs must be {jobs}")
        if not callable(adapter.runner):
            raise TypeError(f"{stage_name} stage adapter runner is not callable")


def validate_runtime_dispatch(
    config: PipelineConfig,
    recipe_path: str | Path,
    *,
    semantic_selection: str | None = None,
    model_repository: str = MODEL_REPOSITORY,
    model_revision: str = MODEL_REVISION,
    precision: str = "BF16",
    thinking: bool = False,
    stage_transports: PipelineTransportMap | None = None,
) -> Mapping[str, Any]:
    """Validate every preregistered runtime identity before construction.

    This function is deliberately pure with respect to providers and stores:
    it reads the tracked recipe/controller/profile files only.
    """

    _validate_config(config)
    recipe_file = Path(recipe_path)
    try:
        raw_digest = _sha256(recipe_file.read_bytes())
        recipe = inference.load_recipe(recipe_file)
    except (OSError, TypeError, ValueError) as exc:
        raise ValueError("recipe identity cannot be read") from exc
    if raw_digest != RECIPE_RAW_SHA256:
        raise ValueError("recipe raw hash does not match preregistration")
    if recipe.recipe_hash != RECIPE_SHA256 or recipe.recipe_hash != config.runtime_hashes["recipe"]:
        raise ValueError("recipe canonical hash does not match preregistration")
    identity = recipe.identity
    if (
        identity.get("provider") != "qwen"
        or identity.get("model_repository") != model_repository
        or identity.get("model_revision") != model_revision
        or identity.get("served_model_alias") != SERVED_MODEL_ALIAS
        or str(identity.get("precision", "")).upper() != precision.upper()
        or bool(recipe.sampling.get("enable_thinking")) is not thinking
    ):
        raise ValueError("model, revision, precision, or thinking identity does not match preregistration")
    if config.runtime_hashes["model_revision"] != model_revision:
        raise ValueError("runtime model revision does not match preregistration")
    selected = semantic_selection if semantic_selection is not None else config.semantic_selection
    if selected != config.family_treatments["semantic"]:
        raise ValueError("semantic selection is absent or unknown")
    _validate_preregistration(config)
    prereg = _read_json(PREREGISTRATION_PATH)
    for key in ("image_dockerfile_path", "plugin_path", "profile_path"):
        entry = prereg["dsh_runtime"]
        path = BENCH_ROOT / entry[key]
        if _sha256(path.read_bytes()) != entry[key.replace("_path", "_sha256")]:
            raise ValueError(f"DSH {key} hash does not match preregistration")
    if stage_transports is not None:
        validate_stage_transport_map(stage_transports, config)
    return MappingProxyType(
        {
            "recipe_raw_sha256": raw_digest,
            "recipe_hash": recipe.recipe_hash,
            "model_repository": model_repository,
            "model_revision": model_revision,
            "precision": precision.upper(),
            "thinking": thinking,
            "semantic_selection": selected,
        }
    )


def plan_pipeline(config: PipelineConfig) -> PipelinePlan:
    """Build an exact plan without provider/store/SSH/output side effects."""

    _validate_config(config)
    if config.source_mode != "production":
        raise ValueError("comparison frozen sources cannot reach production scheduling")
    if config.counts["spec"] != 30 or config.counts["semantic_per_capsule"] != 4 or config.counts["alternate_per_callable"] != 2:
        raise ValueError("pipeline counts are frozen at 30/4/2")
    if tuple(config.semantic_angles) != tuple(DEFAULT_SEMANTIC_ANGLES):
        raise ValueError("pipeline semantic angles are frozen to the four registered angles")
    capsule_rows = _capsule_rows(config.capsule_source)
    if len(capsule_rows) != 30:
        raise ValueError(f"pipeline requires exactly 30 capsules, got {len(capsule_rows)}")
    frozen = config.frozen_spec_source
    if frozen is not None and frozen.mode != "production":
        raise ValueError("comparison frozen sources cannot reach production scheduling")
    by_sha = {row["sha"]: row for row in frozen.rows} if frozen is not None else {}
    seen: set[LogicalOutcomeKey] = set()
    spec_items: list[PipelineItem] = []
    alternate_items: list[PipelineItem] = []
    semantic_items: list[PipelineItem] = []
    expected_order = _expected_capsule_order()
    for row_index, capsule in enumerate(capsule_rows, 1):
        capsule_sha = capsule.get("sha", capsule.get("capsule_sha"))
        if not _is_capsule_sha(capsule_sha) or capsule_sha != expected_order[row_index - 1]:
            raise ValueError("capsule source identity/order does not match the tracked source")
        key = LogicalOutcomeKey(config.experiment_id, capsule_sha, "spec", 1)
        spec_items.append(PipelineItem(key, row_index))
        seen.add(key)
        spec_row = by_sha.get(capsule_sha)
        if spec_row and spec_row.get("alternate_callable"):
            for sample_index in (1, 2):
                key = LogicalOutcomeKey(config.experiment_id, capsule_sha, "alternate", sample_index)
                alternate_items.append(PipelineItem(key, row_index, callable_spec=True))
                seen.add(key)
        for sample_index, angle in enumerate(config.semantic_angles, 1):
            key = LogicalOutcomeKey(config.experiment_id, capsule_sha, "semantic", sample_index)
            semantic_items.append(PipelineItem(key, row_index, angle=angle))
            seen.add(key)
    stages = (PipelineStage("spec", tuple(spec_items)), PipelineStage("alternate", tuple(alternate_items)), PipelineStage("semantic", tuple(semantic_items)))
    if len(seen) != sum(len(stage.items) for stage in stages):
        raise ValueError("pipeline plan contains duplicate logical keys")
    return PipelinePlan(config, stages, frozen)


@dataclass(frozen=True, slots=True)
class DurableTerminalRecord:
    record: Mapping[str, Any]
    path: Path
    content_sha256: str

    @property
    def request_id(self) -> Any:
        return self.record.get("request_id")

    @property
    def seed(self) -> Any:
        return self.record.get("seed")


TerminalRecord = DurableTerminalRecord


@dataclass(frozen=True, slots=True)
class PipelineRunResult:
    dry_run: bool
    logical_keys: tuple[LogicalOutcomeKey, ...]
    completed_stage_names: tuple[str, ...]
    outcomes: tuple[Any, ...] = ()
    stage_stop: str | None = None


def _transport_for(transports: Any, stage_name: str) -> Any:
    if isinstance(transports, Mapping):
        if stage_name not in transports:
            raise RuntimeError(f"no transport registered for {stage_name} stage")
        return transports[stage_name]
    method = getattr(transports, stage_name, None)
    if method is None:
        raise RuntimeError(f"no transport registered for {stage_name} stage")
    return method


def _store_for(transports: Any) -> Any:
    if isinstance(transports, Mapping):
        return transports.get("store")
    return getattr(transports, "store", None)


def _invoke_transport(transport: Any, item: PipelineItem) -> Any:
    if isinstance(transport, PipelineStageTransport):
        return transport.runner(item)
    if callable(transport):
        return transport(item)
    method = getattr(transport, "run", None)
    if method is None:
        raise TypeError("stage transport must be callable or expose run(item)")
    return method(item)


def _validate_durable_terminal(result: Any, item: PipelineItem, *, allowed_root: Path | None = None) -> DurableTerminalRecord:
    if not isinstance(result, DurableTerminalRecord):
        raise RuntimeError(f"{item.key.family} transport did not return a durable terminal record for {item.key}")
    record = result.record
    if not isinstance(record, Mapping) or record.get("terminal") is not True:
        raise RuntimeError("durable terminal record is not terminal")
    key = LogicalOutcomeKey.from_mapping(record)
    if key != item.key:
        raise RuntimeError(f"{item.key.family} transport returned the wrong logical key")
    required = ("apparatus_status", "structural_status", "substantive_status", "hidden_status", "queue_ms", "request_id", "seed", "terminal_status")
    if any(field not in record for field in required):
        raise RuntimeError("durable terminal record is missing independent status or core telemetry")
    if not _is_sha256(result.content_sha256):
        raise RuntimeError("durable terminal acknowledgment has a malformed content hash")
    path = Path(result.path)
    if allowed_root is not None:
        path = _resolve_contained(path, allowed_root, "durable terminal acknowledgment")
    if not path.is_file():
        raise RuntimeError("durable terminal acknowledgment path does not exist")
    raw = path.read_bytes()
    if _sha256(raw) != result.content_sha256:
        raise RuntimeError("durable terminal acknowledgment content hash does not match")
    try:
        persisted = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise RuntimeError("durable terminal record is not readable JSON") from exc
    if persisted != dict(record):
        raise RuntimeError("durable terminal reload does not match the acknowledged record")
    return result


def _reconstruct_terminal_acknowledgments(transports: Any, experiment_id: str) -> dict[LogicalOutcomeKey, DurableTerminalRecord]:
    acknowledgments: dict[LogicalOutcomeKey, DurableTerminalRecord] = {}
    if isinstance(transports, Mapping):
        owners = (transports.get("store"),)
    else:
        owners = (transports, getattr(transports, "store", None))
    for owner in owners:
        root = getattr(owner, "root", None)
        if root is None:
            continue
        outcome_root = Path(root) / experiment_id / "outcomes"
        if not outcome_root.exists():
            continue
        for path in outcome_root.glob("*/*/*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                item = PipelineItem(LogicalOutcomeKey.from_mapping(record), 0)
                _validate_durable_terminal(
                    DurableTerminalRecord(record, path, _sha256(path.read_bytes())),
                    item,
                    allowed_root=Path(root),
                )
                if item.key in acknowledgments and acknowledgments[item.key].content_sha256 != _sha256(path.read_bytes()):
                    raise RuntimeError("duplicate durable terminal logical key has mismatched content")
                acknowledgments[item.key] = DurableTerminalRecord(
                    dict(record), path, _sha256(path.read_bytes())
                )
            except (OSError, ValueError, TypeError, RuntimeError) as exc:
                raise RuntimeError(f"malformed persisted terminal record: {path}") from exc
    return acknowledgments


def _reconstruct_terminal_records(transports: Any, experiment_id: str) -> dict[LogicalOutcomeKey, Mapping[str, Any]]:
    return {
        key: acknowledgment.record
        for key, acknowledgment in _reconstruct_terminal_acknowledgments(transports, experiment_id).items()
    }


def _reconstruct_terminal_keys(transports: Any, experiment_id: str) -> set[LogicalOutcomeKey]:
    return set(_reconstruct_terminal_records(transports, experiment_id))


def reload_durable_terminal_keys(
    store: Any,
    experiment_id: str,
    expected_keys: Sequence[LogicalOutcomeKey] = (),
) -> frozenset[LogicalOutcomeKey]:
    """Reload only validated durable records; injected key sets are ignored."""

    keys = frozenset(_reconstruct_terminal_keys(store, experiment_id))
    missing = set(expected_keys) - set(keys)
    if missing:
        raise RuntimeError("malformed persisted terminal records: expected durable key is missing")
    return keys


_IDENTITY_FILENAME = "pipeline-identity.json"
_PROGRESS_ROOT = "terminal-progress"


def _progress_path(output_root: Path, key: LogicalOutcomeKey) -> Path:
    return output_root / _PROGRESS_ROOT / key.family / key.capsule_sha / f"{key.sample_index}.json"


def _write_terminal_progress(output_root: Path, acknowledgment: DurableTerminalRecord) -> None:
    key = LogicalOutcomeKey.from_mapping(acknowledgment.record)
    target = _progress_path(output_root, key)
    _resolve_contained(target, output_root, "terminal progress")
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "logical_key": key.as_mapping(),
        "content_sha256": acknowledgment.content_sha256,
    }
    with open(target, "xb") as handle:
        handle.write(inference.canonical_json_bytes(payload) + b"\n")
        handle.flush()
        os.fsync(handle.fileno())


def _load_terminal_progress(output_root: Path) -> dict[LogicalOutcomeKey, str]:
    progress_root = output_root / _PROGRESS_ROOT
    if not progress_root.exists():
        return {}
    _assert_no_symlink_ancestor(progress_root, "terminal progress")
    loaded: dict[LogicalOutcomeKey, str] = {}
    for path in progress_root.glob("*/*/*.json"):
        try:
            _resolve_contained(path, output_root, "terminal progress")
            payload = json.loads(path.read_text(encoding="utf-8"))
            key = LogicalOutcomeKey.from_mapping(payload["logical_key"])
            digest = payload["content_sha256"]
            if not _is_sha256(digest) or _progress_path(output_root, key) != path:
                raise ValueError("terminal progress identity is malformed")
            if key in loaded and loaded[key] != digest:
                raise ValueError("terminal progress has duplicate logical keys")
            loaded[key] = digest
        except (OSError, UnicodeError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            raise RuntimeError(f"malformed terminal progress: {path}") from exc
    return loaded


def _validate_terminal_progress(
    output_root: Path,
    acknowledgments: Mapping[LogicalOutcomeKey, DurableTerminalRecord],
) -> None:
    progress = _load_terminal_progress(output_root)
    for key, digest in progress.items():
        acknowledgment = acknowledgments.get(key)
        if acknowledgment is None:
            raise RuntimeError("missing durable terminal record for terminal progress")
        if acknowledgment.content_sha256 != digest:
            raise RuntimeError("terminal progress content hash does not match durable record")


def _pipeline_identity_payload(plan: PipelinePlan) -> dict[str, Any]:
    config = plan.config
    source_path = Path(config.capsule_source)
    frozen = plan.frozen_spec_source
    return {
        "schema_version": 1,
        "experiment_id": config.experiment_id,
        "output_root": str(config.output_root) if config.output_root is not None else None,
        "source_mode": config.source_mode,
        "source_type": config.source_type,
        "capsule_source": {
            "path": str(source_path),
            "sha256": _sha256(source_path.read_bytes()),
        },
        "capsule_source_sha256": config.capsule_source_sha256,
        "family_treatments": dict(config.family_treatments),
        "counts": dict(config.counts),
        "jobs": dict(config.jobs),
        "prompts": dict(config.prompts),
        "schemas": dict(config.schemas),
        "controllers": dict(config.controllers),
        "validator": config.validator,
        "runtime_hashes": dict(config.runtime_hashes),
        "semantic_angles": list(config.semantic_angles),
        "semantic_selection": config.semantic_selection,
        "frozen_spec_source": None
        if frozen is None
        else {
            "path": str(frozen.path) if frozen.path is not None else None,
            "file_sha256": frozen.file_sha256,
            "source_sha256": frozen.source_sha256,
        },
    }


def _write_pipeline_identity(plan: PipelinePlan, output_root: Path) -> None:
    payload = _pipeline_identity_payload(plan)
    encoded = inference.canonical_json_bytes(
        {"identity_sha256": _sha256(inference.canonical_json_bytes(payload)), "identity": payload}
    ) + b"\n"
    target = output_root / _IDENTITY_FILENAME
    _assert_no_symlink_ancestor(target, "pipeline identity")
    with open(target, "xb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())


def _validate_pipeline_identity(plan: PipelinePlan, output_root: Path) -> None:
    target = _resolve_contained(output_root / _IDENTITY_FILENAME, output_root, "pipeline identity")
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
        identity = payload["identity"]
        declared = payload["identity_sha256"]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("pipeline identity is missing or malformed") from exc
    if not isinstance(identity, Mapping) or not _is_sha256(declared):
        raise RuntimeError("pipeline identity is missing or malformed")
    if _sha256(inference.canonical_json_bytes(identity)) != declared:
        raise RuntimeError("pipeline identity hash does not match")
    expected = _pipeline_identity_payload(plan)
    if dict(identity) != expected:
        raise RuntimeError("resume config/frozen identity does not match")


def _validate_terminal_scope(records: Mapping[LogicalOutcomeKey, Mapping[str, Any]], plan: PipelinePlan) -> None:
    allowed = set(plan.logical_keys)
    unexpected = set(records) - allowed
    if unexpected:
        raise RuntimeError("persisted terminal record does not match the planned logical keys")


def _reload_frozen_barrier(plan: PipelinePlan) -> FrozenSpecSource:
    frozen = plan.frozen_spec_source
    if frozen is None or frozen.path is None or frozen.mode != "production":
        raise RuntimeError("production frozen source must be materialized before downstream stages")
    reloaded = load_frozen_spec_source(frozen.path)
    if (
        reloaded.mode != "production"
        or reloaded.source_sha256 != frozen.source_sha256
        or reloaded.file_sha256 != frozen.file_sha256
    ):
        raise RuntimeError("production frozen source reload/hash barrier failed")
    return reloaded


def preflight_plan(plan: PipelinePlan, output_root: str | Path, *, additional_destinations: Sequence[str | Path] = ()) -> Path:
    """Reject a non-empty experiment root and atomically reserve fresh spec keys."""

    root = Path(output_root)
    _assert_no_symlink_ancestor(root, "experiment output root")
    resolved_root = root.resolve(strict=False)
    for destination in additional_destinations:
        candidate = Path(destination)
        _resolve_contained(candidate, root, "derived output destination")
        if candidate.exists():
            raise FileExistsError(f"collision: derived output already exists: {candidate}")
    if root.exists():
        raise FileExistsError(f"collision: experiment output root already exists: {root}")
    reservation_root = root / "reservations"
    reservation_root.mkdir(parents=True, exist_ok=False)
    _reserve_items(plan.spec_items, reservation_root)
    return root


def reserve_stage_keys(plan: PipelinePlan, output_root: str | Path, stage_name: str, *, existing_keys: set[LogicalOutcomeKey] | None = None) -> None:
    """Atomically reserve a downstream stage only after its barrier source exists."""

    stage = next(stage for stage in plan.stages if stage.name == stage_name)
    reservation_root = Path(output_root) / "reservations"
    if not reservation_root.is_dir():
        raise FileNotFoundError("stage reservation root is not present")
    _reserve_items(stage.items, reservation_root, existing_keys or set())


def _reserve_items(items: Sequence[PipelineItem], reservation_root: Path, existing_keys: set[LogicalOutcomeKey] | None = None) -> None:
    _assert_no_symlink_ancestor(reservation_root, "reservation root")
    destinations: set[Path] = set()
    for item in items:
        if existing_keys and item.key in existing_keys:
            continue
        path = reservation_root / item.key.family / item.key.capsule_sha / f"{item.key.sample_index}.json"
        resolved_path = _resolve_contained(path, reservation_root, "reservation destination")
        if resolved_path in destinations:
            raise ValueError("logical plan contains duplicate output destinations")
        destinations.add(resolved_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "xb") as handle:
            handle.write(inference.canonical_json_bytes(item.key.as_mapping()) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())


def dispatch_bounded_stop(jobs: Sequence[Any] | Any, invoke: Callable[[Any], Any], *, max_workers: int, should_stop: Callable[[Any], bool]):
    """Dispatch one bounded window; a stop result never replenishes it."""

    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or not 1 <= max_workers <= 64:
        raise ValueError("max_workers must be between 1 and 64")
    iterator = iter(jobs)
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="benchme-qwen-stage") as executor:
        pending = {}
        stopped = False
        for _ in range(max_workers):
            try:
                job = next(iterator)
            except StopIteration:
                break
            pending[executor.submit(invoke, job)] = job
        while pending:
            done, _ = wait(tuple(pending), return_when=FIRST_COMPLETED)
            for future in done:
                job = pending.pop(future)
                result = future.result()
                yield result
                if should_stop(result):
                    stopped = True
            if stopped:
                continue
            while len(pending) < max_workers:
                try:
                    job = next(iterator)
                except StopIteration:
                    break
                pending[executor.submit(invoke, job)] = job


def run_pipeline(
    plan: PipelinePlan,
    transports: Any,
    *,
    dry_run: bool = False,
    stop_after_stage: str | None = None,
    resume: bool = False,
) -> PipelineRunResult:
    """Run spec -> frozen handoff -> alternate -> semantic barriers."""

    if dry_run:
        return PipelineRunResult(True, plan.logical_keys, (), ())
    if plan.config.source_mode == "production" and not isinstance(transports, PipelineTransportMap):
        raise TypeError("production run_pipeline requires PipelineTransportMap")
    store = _store_for(transports)
    if store is None or not isinstance(getattr(store, "root", None), (str, Path)):
        raise RuntimeError("run_pipeline requires an exclusive durable outcome store")
    if isinstance(transports, PipelineTransportMap):
        validate_stage_transport_map(transports, plan.config)
    store_root = Path(store.root)
    store_experiment_root = store_root / plan.config.experiment_id
    output_root: Path | None = None
    if plan.config.output_root is not None:
        output_root = Path(plan.config.output_root)
        _assert_no_symlink_ancestor(output_root, "experiment output root")
        if resume:
            if not output_root.is_dir():
                raise RuntimeError("resume requires the existing experiment root")
            if not store_experiment_root.is_dir():
                raise RuntimeError("resume requires the existing durable outcome root")
            _validate_pipeline_identity(plan, output_root)
            if plan.frozen_spec_source is not None:
                _reload_frozen_barrier(plan)
        else:
            if output_root.exists():
                raise FileExistsError(f"collision: experiment output root already exists: {output_root}")
            if store_experiment_root.exists():
                raise FileExistsError(f"collision: durable outcome root already exists: {store_experiment_root}")
            preflight_plan(
                plan,
                output_root,
                additional_destinations=[output_root / _IDENTITY_FILENAME],
            )
            _write_pipeline_identity(plan, output_root)
    elif resume:
        raise RuntimeError("resume requires a configured experiment output root")
    elif store_experiment_root.exists():
        raise FileExistsError(f"collision: durable outcome root already exists: {store_experiment_root}")

    terminal_acknowledgments = _reconstruct_terminal_acknowledgments(
        transports, plan.config.experiment_id
    )
    terminal_records = {key: ack.record for key, ack in terminal_acknowledgments.items()}
    _validate_terminal_scope(terminal_records, plan)
    if resume and output_root is not None:
        _validate_terminal_progress(output_root, terminal_acknowledgments)
    if resume:
        for record in terminal_records.values():
            if record.get("terminal_status") in {"session_limit", "apparatus_stop"}:
                return PipelineRunResult(
                    False,
                    plan.logical_keys,
                    (),
                    (),
                    str(record["terminal_status"]),
                )
    terminal_keys = set(terminal_records)
    completed: list[str] = []
    outcomes: list[Any] = []
    for stage in plan.stages:
        # The in-memory set is only a scheduling hint. Every barrier is
        # released from a fresh reload of the exclusive durable store.
        terminal_acknowledgments = _reconstruct_terminal_acknowledgments(
            transports, plan.config.experiment_id
        )
        terminal_records = {key: ack.record for key, ack in terminal_acknowledgments.items()}
        _validate_terminal_scope(terminal_records, plan)
        if resume and output_root is not None:
            _validate_terminal_progress(output_root, terminal_acknowledgments)
        terminal_keys = set(terminal_records)
        if resume:
            for record in terminal_records.values():
                if record.get("terminal_status") in {"session_limit", "apparatus_stop"}:
                    return PipelineRunResult(
                        False,
                        plan.logical_keys,
                        tuple(completed),
                        tuple(outcomes),
                        str(record["terminal_status"]),
                    )
        if stage.name != "spec":
            if plan.frozen_spec_source is None:
                raise RuntimeError("frozen specification source is required before downstream stages")
            if not set(item.key for item in plan.spec_items).issubset(terminal_keys):
                raise RuntimeError("specification stage has no terminal record for every capsule")
            if plan.frozen_spec_source.mode != "production":
                raise RuntimeError("comparison frozen sources cannot reach downstream scheduling")
            _reload_frozen_barrier(plan)
        if stage.name == "semantic" and not set(item.key for item in plan.alternate_items).issubset(terminal_keys):
            raise RuntimeError("alternate stage has no terminal record for every scheduled callable capsule")
        transport = _transport_for(transports, stage.name) if stage.items else None
        if stage.name in {"alternate", "semantic"} and plan.config.output_root is not None and stage.items:
            reserve_stage_keys(plan, plan.config.output_root, stage.name, existing_keys=terminal_keys)
        if not stage.items:
            completed.append(stage.name)
            if stop_after_stage == stage.name:
                return PipelineRunResult(False, plan.logical_keys, tuple(completed), tuple(outcomes))
            continue
        for item in stage.items:
            if item.key in terminal_keys:
                continue
            acknowledged = _validate_durable_terminal(
                _invoke_transport(transport, item), item, allowed_root=Path(store.root)
            )
            terminal_keys.add(item.key)
            outcomes.append(acknowledged)
            if output_root is not None:
                _write_terminal_progress(output_root, acknowledged)
            if acknowledged.record.get("terminal_status") in {"session_limit", "apparatus_stop"}:
                return PipelineRunResult(False, plan.logical_keys, tuple(completed), tuple(outcomes), acknowledged.record["terminal_status"])
        completed.append(stage.name)
        if stop_after_stage == stage.name:
            return PipelineRunResult(False, plan.logical_keys, tuple(completed), tuple(outcomes))
    return PipelineRunResult(False, plan.logical_keys, tuple(completed), tuple(outcomes))


def default_config(frozen_spec_source: FrozenSpecSource | None = None) -> PipelineConfig:
    prompt_hash = _sha256(PROMPTS_PATH.read_bytes())
    return PipelineConfig(
        capsule_source=CAPSULE_SOURCE_PATH,
        frozen_spec_source=frozen_spec_source,
        source_mode="production",
        source_type="qwen_spec_handoff",
        family_treatments={"spec": "direct-qwen", "alternate": "dsh", "semantic": "dsh-virtual-region"},
        counts={"spec": 30, "semantic_per_capsule": 4, "alternate_per_callable": 2},
        jobs={"spec": 2, "alternate": 4, "semantic": 4},
        prompts={family: prompt_hash for family in ("spec", "alternate", "semantic")},
        schemas={family: inference.canonical_sha256(validate_response.json_schema_for(family)) for family in ("spec", "alternate", "semantic")},
        controllers={"qwen": _sha256((ROOT / "qwen_pipeline.py").read_bytes()), "dsh": _sha256((ROOT / "dsh_pipeline.py").read_bytes())},
        validator=_sha256(VALIDATOR_PATH.read_bytes()),
        runtime_hashes={"recipe": RECIPE_SHA256, "model_revision": MODEL_REVISION},
        enforce_preregistration=True,
    )


def _cli_plan(config: PipelineConfig, *, dry_run: bool) -> int:
    plan = plan_pipeline(config)
    result = run_pipeline(plan, {}, dry_run=True)
    print(json.dumps({"dry_run": dry_run, "source_mode": config.source_mode, "stages": list(plan.stage_names), "counts": {stage.name: len(stage.items) for stage in plan.stages}, "logical_key_count": len(result.logical_keys), "logical_keys": [key.as_mapping() for key in result.logical_keys]}, sort_keys=True, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BenchMe Qwen stage coordinator")
    sub = parser.add_subparsers(dest="command", required=True)
    plan_parser = sub.add_parser("plan")
    plan_parser.add_argument("--frozen-specs", required=True)
    plan_parser.add_argument("--dry-run", action="store_true")
    freeze_parser = sub.add_parser("freeze-specs")
    freeze_parser.add_argument("source")
    freeze_parser.add_argument("destination")
    freeze_parser.add_argument("--mode", choices=SOURCE_MODES, default="comparison")
    freeze_parser.add_argument("--dry-run", action="store_true")
    run_parser = sub.add_parser("run-stage")
    run_parser.add_argument("stage", choices=("spec", "alternate", "semantic"))
    run_parser.add_argument("--frozen-specs", required=True)
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument("--transports", help="Python module:factory providing coordinator transports for a real stage run")
    run_parser.add_argument("--output-root")
    run_parser.add_argument("--semantic-selection")
    sub.add_parser("audit")
    sub.add_parser("report")
    args = parser.parse_args(argv)
    if args.command == "freeze-specs":
        frozen = freeze_spec_source(Path(args.source), None if args.dry_run else args.destination, mode=args.mode)
        print(json.dumps({"dry_run": args.dry_run, "source_mode": frozen.mode, "denominators": dict(frozen.denominators)}, sort_keys=True))
        return 0
    if args.command in {"audit", "report"}:
        if args.command == "audit":
            try:
                _validate_preregistration(default_config())
            except ValueError as exc:
                print(f"audit identity failure: {exc}", file=os.sys.stderr)
                return 2
        print(f"{args.command} unavailable until Task6", file=os.sys.stderr)
        return 2
    frozen = load_frozen_spec_source(args.frozen_specs)
    config = default_config(frozen)
    if args.command == "plan":
        return _cli_plan(config, dry_run=True)
    plan = plan_pipeline(config)
    stage = next(stage for stage in plan.stages if stage.name == args.stage)
    if not args.dry_run:
        if not args.transports:
            print("run-stage requires --transports module:factory for a real operator invocation", file=os.sys.stderr)
            return 2
        if not args.semantic_selection:
            print("run-stage requires an explicit frozen --semantic-selection", file=os.sys.stderr)
            return 2
        if args.output_root is not None:
            config = type(config)(
                **{**{field: getattr(config, field) for field in config.__dataclass_fields__}, "output_root": Path(args.output_root), "semantic_selection": args.semantic_selection},
            )
        else:
            config = type(config)(
                **{**{field: getattr(config, field) for field in config.__dataclass_fields__}, "semantic_selection": args.semantic_selection},
            )
        plan = plan_pipeline(config)
        stage = next(stage for stage in plan.stages if stage.name == args.stage)
        try:
            validate_runtime_dispatch(config, RECIPE_PATH, semantic_selection=args.semantic_selection)
        except (OSError, TypeError, ValueError) as exc:
            print(f"run-stage runtime identity failure: {exc}", file=os.sys.stderr)
            return 2
        module_name, separator, factory_name = args.transports.partition(":")
        if not separator or not module_name or not factory_name:
            print("--transports must be module:factory", file=os.sys.stderr)
            return 2
        factory = getattr(importlib.import_module(module_name), factory_name)
        transports = factory(plan)
        if not isinstance(transports, PipelineTransportMap):
            print("run-stage factory must return PipelineTransportMap", file=os.sys.stderr)
            return 2
        try:
            validate_stage_transport_map(transports, config)
        except (TypeError, ValueError) as exc:
            print(f"run-stage transport identity failure: {exc}", file=os.sys.stderr)
            return 2
        result = run_pipeline(plan, transports, stop_after_stage=args.stage)
        print(json.dumps({"dry_run": False, "stage": args.stage, "completed_stages": list(result.completed_stage_names), "stage_stop": result.stage_stop}, sort_keys=True))
        return 3 if result.stage_stop else 0
    print(json.dumps({"dry_run": True, "source_mode": config.source_mode, "stage": args.stage, "count": len(stage.items)}, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "DurableTerminalRecord", "FrozenSpecSource", "PipelineConfig", "PipelineItem", "PipelinePlan",
    "PipelineRunResult", "PipelineStage", "PipelineStageTransport", "PipelineTransportMap",
    "TerminalRecord", "default_config", "dispatch_bounded_stop",
    "freeze_spec_source", "load_frozen_spec_source", "main", "plan_pipeline", "preflight_plan", "run_pipeline",
    "reload_durable_terminal_keys", "reserve_stage_keys", "validate_runtime_dispatch",
    "validate_stage_transport_map",
]
