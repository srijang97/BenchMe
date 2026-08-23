"""Pure planning and frozen specification handoff for the Qwen pilot.

This module deliberately owns coordination, not model transport.  Planning reads
committed inputs only; execution receives transport callables from the caller and
accepts a result only after that caller has produced a terminal record.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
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

CAPSULE_SOURCE_SHA256 = "2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e"
RECIPE_RAW_SHA256 = "5362a3ec31a6e0a1aec1dc5b85a5f52927b1f2403bf17ba64b52538401a1b57e"
RECIPE_SHA256 = "75d7faf34d814551a5005ed89ee742e82d9650f453901b26af5049ab4786d94c"
MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
SERVED_MODEL_ALIAS = "benchme-qwen3.8-27b-bf16"
DEFAULT_SEMANTIC_ANGLES = prompts.ANGLES
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
CAPSULE_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA256_RE.fullmatch(value))


def _is_capsule_sha(value: Any) -> bool:
    return isinstance(value, str) and bool(CAPSULE_SHA_RE.fullmatch(value))


def _read_json(value: Any) -> Any:
    if isinstance(value, (str, Path)):
        path = Path(value)
        raw = path.read_bytes()
        return json.loads(raw.decode("utf-8"))
    return deepcopy(value)


def _rows_and_metadata(records: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    payload = _read_json(records)
    if isinstance(payload, Mapping):
        rows = payload.get("specs", payload.get("rows"))
        if rows is None:
            raise ValueError("frozen specification source must contain specs or rows")
        metadata = dict(payload)
    elif isinstance(payload, Sequence) and not isinstance(payload, (str, bytes, bytearray)):
        rows = payload
        metadata = {}
    else:
        raise TypeError("frozen specification source must be a JSON object or row sequence")
    if not isinstance(rows, list):
        raise ValueError("frozen specification rows must be a list")
    if any(not isinstance(row, Mapping) for row in rows):
        raise ValueError("frozen specification rows must be objects")
    return [dict(row) for row in rows], metadata


def _expected_capsule_order() -> tuple[str, ...]:
    payload = json.loads(CAPSULE_SOURCE_PATH.read_text(encoding="utf-8"))
    return tuple(row["sha"] for row in payload["capsules"])


def _historical_baseline() -> dict[str, Mapping[str, Any]]:
    try:
        payload = json.loads(HISTORICAL_SPEC_PATH.read_text(encoding="utf-8"))
        return {row["sha"]: row for row in payload.get("specs", [])}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def _known_spec_prompt_hashes() -> set[str]:
    try:
        payload = json.loads(TOKENIZER_COUNTS_PATH.read_text(encoding="utf-8"))
        identities = payload["maps"]["nonthinking"]["eligible_prompt_identities"]
        return {row["prompt_sha256"] for row in identities if row.get("family") == "spec"}
    except (OSError, ValueError, TypeError, KeyError):
        return set()


def _validate_provenance(row: Mapping[str, Any]) -> None:
    for field_name in ("provenance", "source_model_provenance"):
        if field_name not in row:
            continue
        provenance = row[field_name]
        if not isinstance(provenance, Mapping) or not provenance:
            raise ValueError(f"{field_name} must be a non-empty object")
        for key, value in provenance.items():
            if key.endswith("sha256") or key.endswith("hash"):
                if value is not None and not _is_sha256(value):
                    raise ValueError(f"{field_name}.{key} must be a lowercase SHA-256 digest")
        if field_name == "source_model_provenance":
            if not provenance.get("provider") or not provenance.get("model"):
                raise ValueError("source_model_provenance needs provider and model")


def _validate_attempt_contract(row: Mapping[str, Any]) -> None:
    fields_present = {field for field in ("attempt_count", "retry_count", "attempts", "attempt") if field in row}
    if not fields_present:
        if row.get("provider") == "qwen":
            raise ValueError("Qwen specification rows must record exactly one attempt")
        return  # The committed Claude handoff predates the Qwen attempt ledger.
    if row.get("attempt_count") != 1 or row.get("retry_count") != 0:
        raise ValueError("imported specification must contain exactly one attempt and zero retries")
    attempts = row.get("attempts")
    if attempts is not None:
        if not isinstance(attempts, list) or len(attempts) != 1:
            raise ValueError("imported specification must contain exactly one attempt row")
        attempt = attempts[0]
        if not isinstance(attempt, Mapping) or attempt.get("attempt") != 1 or attempt.get("retry_count") != 0:
            raise ValueError("imported specification attempt row is not the first single attempt")
    if "attempt" in row and row.get("attempt") != 1:
        raise ValueError("imported specification attempt must be one")


def _validate_qwen_identity(row: Mapping[str, Any], capsule_sha: str) -> None:
    qwen_fields = {"provider", "model_repository", "model_revision", "recipe_hash", "prompt_sha256", "schema_sha256"}
    if not qwen_fields.intersection(row):
        return
    if row.get("provider") != "qwen":
        raise ValueError("imported specification provider does not match frozen Qwen treatment")
    if row.get("model_repository") != MODEL_REPOSITORY:
        raise ValueError("imported specification model repository does not match")
    if row.get("model_revision") != MODEL_REVISION:
        raise ValueError("imported specification model revision does not match")
    if row.get("recipe_hash") != RECIPE_SHA256:
        raise ValueError("imported specification recipe does not match")
    if "served_model_alias" in row and row["served_model_alias"] != SERVED_MODEL_ALIAS:
        raise ValueError("imported specification served model does not match")
    if "model" in row and row["model"] != SERVED_MODEL_ALIAS:
        raise ValueError("imported specification model alias does not match")
    if "capsule_sha" in row and row["capsule_sha"] != capsule_sha:
        raise ValueError("imported specification capsule identity does not match")
    for field_name in ("prompt_sha256", "schema_sha256"):
        if not _is_sha256(row.get(field_name)):
            raise ValueError(f"imported specification {field_name} is malformed")
    expected_schema = inference.canonical_sha256(validate_response.json_schema_for("spec"))
    if row.get("schema_sha256") != expected_schema:
        raise ValueError("imported specification schema does not match")
    known_prompts = _known_spec_prompt_hashes()
    if known_prompts and row["prompt_sha256"] not in known_prompts:
        raise ValueError("imported specification prompt does not match the frozen prompt panel")
    prompt = row.get("prompt") or row.get("prompt_text")
    if prompt is not None and _sha256(str(prompt).encode("utf-8")) != row["prompt_sha256"]:
        raise ValueError("imported specification prompt does not match its hash")


def _row_identity(row: Mapping[str, Any]) -> str:
    value = row.get("sha", row.get("capsule_sha"))
    if not _is_capsule_sha(value):
        raise ValueError("specification row capsule SHA must be a lowercase 40-character hash")
    return value


def _validate_rows(rows: list[dict[str, Any]], metadata: Mapping[str, Any]) -> tuple[tuple[dict[str, Any], ...], str, tuple[str, ...]]:
    if len(rows) != 30:
        raise ValueError(f"frozen specification source must contain all 30 rows, got {len(rows)}")
    declared_source = metadata.get("source_sha256")
    if declared_source is not None:
        if not _is_sha256(declared_source):
            raise ValueError("source_sha256 must be a lowercase SHA-256 digest")
        if declared_source != CAPSULE_SOURCE_SHA256:
            raise ValueError("capsule source hash does not match the frozen 30-capsule source")
    expected_order = _expected_capsule_order()
    baseline = _historical_baseline()
    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(rows, 1):
        capsule_sha = _row_identity(row)
        if capsule_sha in seen:
            raise ValueError(f"duplicate specification row for capsule {capsule_sha}")
        seen.add(capsule_sha)
        if row.get("row_index", index) != index:
            raise ValueError("specification rows must preserve one-based source order")
        if capsule_sha != expected_order[index - 1]:
            raise ValueError("specification capsule identity/order does not match the frozen source")
        if "source_file_sha256" in row and not _is_sha256(row["source_file_sha256"]):
            raise ValueError("source_file_sha256 must be a lowercase SHA-256 digest")
        historical = baseline.get(capsule_sha)
        if historical is not None and "source_file_sha256" in row and row["source_file_sha256"] != historical.get("source_file_sha256"):
            raise ValueError("source file hash does not match the historical specification row")
        if historical is not None and "source_model_provenance" in row and row["source_model_provenance"] != historical.get("source_model_provenance"):
            raise ValueError("historical specification provenance does not match")
        _validate_provenance(row)
        _validate_attempt_contract(row)
        _validate_qwen_identity(row, capsule_sha)
        spec = row.get("spec")
        eligible = isinstance(spec, str) and bool(spec.strip()) and row.get("unclear") is False and row.get("leaked") is False and row.get("symbols_leaked") in (None, [])
        code_path_count = row.get("code_path_count")
        if code_path_count is not None and (isinstance(code_path_count, bool) or not isinstance(code_path_count, int) or code_path_count < 1):
            raise ValueError("code_path_count must be a positive integer")
        callable_expected = eligible and code_path_count == 1
        if "eligible" in row and row["eligible"] != eligible:
            raise ValueError("specification eligibility does not match its structural fields")
        if "alternate_callable" in row and row["alternate_callable"] != callable_expected:
            raise ValueError("unclear/leaked or multi-file rows cannot be marked callable")
        if "alternate_call_count" in row and row["alternate_call_count"] != (2 if callable_expected else 0):
            raise ValueError("alternate call count does not match callable eligibility")
        normalized_row = dict(row)
        normalized_row["sha"] = capsule_sha
        normalized_row["eligible"] = eligible
        normalized_row["alternate_callable"] = callable_expected
        normalized_row["alternate_call_count"] = 2 if callable_expected else 0
        normalized.append(normalized_row)
    if len(seen) != 30:
        raise ValueError("frozen specification source contains duplicate or missing capsules")
    return tuple(normalized), declared_source or CAPSULE_SOURCE_SHA256, expected_order


@dataclass(frozen=True, slots=True)
class FrozenSpecSource:
    """The immutable, source-order-preserving specification handoff."""

    path: Path | None
    file_sha256: str
    source_sha256: str
    rows: tuple[Mapping[str, Any], ...]
    provenance: Mapping[str, Any]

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
        return MappingProxyType({
            row["sha"]: row.get("alternate_eligibility_reason", "ineligible")
            for row in self.rows
            if not row["alternate_callable"]
        })

    @property
    def denominators(self) -> Mapping[str, int]:
        return MappingProxyType({
            "spec": len(self.rows),
            "spec_eligible": len(self.eligible_rows),
            "spec_ineligible": len(self.ineligible_rows),
            "alternate_callable": len(self.callable_rows),
            "alternate_calls": len(self.callable_rows) * 2,
        })


def freeze_spec_source(records: Any, destination: str | Path | None = None) -> FrozenSpecSource:
    """Validate a historical source and optionally create its frozen handoff once."""

    rows, metadata = _rows_and_metadata(records)
    normalized, source_sha256, expected_order = _validate_rows(rows, metadata)
    provenance = metadata.get("provenance") or metadata.get("source_model_provenance") or {}
    payload = {
        "schema_version": 1,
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
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        file_sha256 = _sha256(encoded)
    else:
        file_sha256 = _sha256(encoded)
    return FrozenSpecSource(
        path=target,
        file_sha256=file_sha256,
        source_sha256=source_sha256,
        rows=tuple(MappingProxyType(dict(row)) for row in normalized),
        provenance=MappingProxyType(dict(provenance)) if isinstance(provenance, Mapping) else MappingProxyType({}),
    )


def load_frozen_spec_source(path: str | Path) -> FrozenSpecSource:
    """Read a frozen handoff without changing it."""

    target = Path(path)
    raw = target.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, Mapping) or not isinstance(payload.get("rows"), list):
        raise ValueError("frozen handoff must contain rows")
    rows, source_sha256, _ = _validate_rows(
        [dict(row) for row in payload["rows"]],
        {"source_sha256": payload.get("source_sha256"), "provenance": payload.get("provenance")},
    )
    return FrozenSpecSource(
        path=target,
        file_sha256=_sha256(raw),
        source_sha256=source_sha256,
        rows=tuple(MappingProxyType(dict(row)) for row in rows),
        provenance=MappingProxyType(dict(payload.get("provenance") or {})),
    )


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    """All inputs that affect a deterministic pilot plan."""

    experiment_id: str = "qwen-three-generator-pilot"
    capsule_source: Any = field(default_factory=lambda: CAPSULE_SOURCE_PATH)
    frozen_spec_source: FrozenSpecSource | None = None
    family_treatments: Mapping[str, Any] = field(default_factory=dict)
    counts: Mapping[str, int] = field(default_factory=dict)
    jobs: Mapping[str, int] = field(default_factory=dict)
    prompts: Mapping[str, str] = field(default_factory=dict)
    schemas: Mapping[str, str] = field(default_factory=dict)
    controllers: Mapping[str, str] = field(default_factory=dict)
    validator: str = ""
    runtime_hashes: Mapping[str, str] = field(default_factory=dict)
    semantic_angles: tuple[str, ...] = DEFAULT_SEMANTIC_ANGLES

    def __post_init__(self) -> None:
        validate_experiment_id(self.experiment_id)
        if len(self.semantic_angles) != 4 or len(set(self.semantic_angles)) != 4:
            raise ValueError("exactly four distinct semantic angles are required")
        object.__setattr__(self, "family_treatments", MappingProxyType(dict(self.family_treatments)))
        object.__setattr__(self, "counts", MappingProxyType(dict(self.counts)))
        object.__setattr__(self, "jobs", MappingProxyType(dict(self.jobs)))
        object.__setattr__(self, "prompts", MappingProxyType(dict(self.prompts)))
        object.__setattr__(self, "schemas", MappingProxyType(dict(self.schemas)))
        object.__setattr__(self, "controllers", MappingProxyType(dict(self.controllers)))
        object.__setattr__(self, "runtime_hashes", MappingProxyType(dict(self.runtime_hashes)))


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


def _capsule_rows(source: Any) -> tuple[Mapping[str, Any], ...]:
    payload = _read_json(source)
    if isinstance(payload, Mapping) and isinstance(payload.get("capsules"), list):
        return tuple(dict(row) for row in payload["capsules"])
    if isinstance(payload, Mapping) and isinstance(payload.get("specs"), list):
        return tuple(dict(row) for row in payload["specs"])
    if isinstance(payload, Sequence) and not isinstance(payload, (str, bytes, bytearray)):
        return tuple(dict(row) for row in payload)
    raise ValueError("capsule source must contain a capsules/specs list")


def plan_pipeline(config: PipelineConfig) -> PipelinePlan:
    """Build a deterministic plan without provider, store, SSH, or output calls."""

    if config.counts.get("spec", 30) != 30:
        raise ValueError("pipeline specification count is frozen at 30")
    if config.counts.get("semantic_per_capsule", 4) != 4:
        raise ValueError("pipeline semantic count is frozen at four angles per capsule")
    if config.counts.get("alternate_per_callable", 2) != 2:
        raise ValueError("pipeline alternate count is frozen at two samples per callable capsule")
    if tuple(config.semantic_angles) != tuple(DEFAULT_SEMANTIC_ANGLES):
        raise ValueError("pipeline semantic angles are frozen to the four registered angles")
    capsule_rows = _capsule_rows(config.capsule_source)
    if len(capsule_rows) != 30:
        raise ValueError(f"pipeline requires exactly 30 capsules, got {len(capsule_rows)}")
    frozen = config.frozen_spec_source
    by_sha = {row["sha"]: row for row in frozen.rows} if frozen is not None else {}
    seen: set[LogicalOutcomeKey] = set()
    spec_items: list[PipelineItem] = []
    alternate_items: list[PipelineItem] = []
    semantic_items: list[PipelineItem] = []
    for row_index, capsule in enumerate(capsule_rows, 1):
        capsule_sha = capsule.get("sha", capsule.get("capsule_sha"))
        if not _is_capsule_sha(capsule_sha):
            raise ValueError("capsule source contains a malformed capsule SHA")
        key = LogicalOutcomeKey(config.experiment_id, capsule_sha, "spec", 1)
        item = PipelineItem(key=key, row_index=row_index)
        spec_items.append(item)
        seen.add(key)
        spec_row = by_sha.get(capsule_sha, capsule)
        callable_spec = bool(spec_row.get("alternate_callable", False)) if frozen is not None else False
        if callable_spec:
            for sample_index in (1, 2):
                alternate_key = LogicalOutcomeKey(config.experiment_id, capsule_sha, "alternate", sample_index)
                alternate_items.append(PipelineItem(alternate_key, row_index, callable_spec=True))
                seen.add(alternate_key)
        for sample_index, angle in enumerate(config.semantic_angles, 1):
            semantic_key = LogicalOutcomeKey(config.experiment_id, capsule_sha, "semantic", sample_index)
            semantic_items.append(PipelineItem(semantic_key, row_index, angle=angle))
            seen.add(semantic_key)
    stages = (
        PipelineStage("spec", tuple(spec_items)),
        PipelineStage("alternate", tuple(alternate_items)),
        PipelineStage("semantic", tuple(semantic_items)),
    )
    if len(seen) != len(spec_items) + len(alternate_items) + len(semantic_items):
        raise ValueError("pipeline plan contains duplicate logical keys")
    return PipelinePlan(config=config, stages=stages, frozen_spec_source=frozen)


@dataclass(frozen=True, slots=True)
class PipelineRunResult:
    dry_run: bool
    logical_keys: tuple[LogicalOutcomeKey, ...]
    completed_stage_names: tuple[str, ...]
    outcomes: tuple[Any, ...] = ()


def _transport_for(transports: Any, stage_name: str) -> Any:
    if isinstance(transports, Mapping):
        if stage_name not in transports:
            raise RuntimeError(f"no transport registered for {stage_name} stage")
        return transports[stage_name]
    method = getattr(transports, stage_name, None)
    if method is not None:
        return method
    raise RuntimeError(f"no transport registered for {stage_name} stage")


def _invoke_transport(transport: Any, item: PipelineItem) -> Any:
    if callable(transport):
        return transport(item)
    method = getattr(transport, "run", None)
    if method is None:
        raise TypeError("stage transport must be callable or expose run(item)")
    return method(item)


def _is_terminal(result: Any) -> bool:
    if isinstance(result, Mapping):
        if "terminal" in result:
            return result["terminal"] is True
        if "terminal_record" in result:
            return result["terminal_record"] is not None
        return any(field in result for field in ("apparatus_status", "structural_status", "substantive_status", "hidden_status"))
    if result is None:
        return False
    terminal = getattr(result, "terminal", None)
    return terminal is not False


def run_pipeline(plan: PipelinePlan, transports: Any, *, dry_run: bool = False) -> PipelineRunResult:
    """Run serial stage barriers, accepting only terminal transport results."""

    if dry_run:
        return PipelineRunResult(True, plan.logical_keys, (), ())
    terminal_keys: set[LogicalOutcomeKey] = set()
    for owner in (transports, getattr(transports, "store", None)):
        existing = getattr(owner, "terminal_keys", ()) if owner is not None else ()
        terminal_keys.update(existing)
    completed: list[str] = []
    outcomes: list[Any] = []
    for stage in plan.stages:
        if stage.name != "spec" and plan.frozen_spec_source is None:
            raise RuntimeError("frozen specification source is required before downstream stages")
        if stage.name != "spec" and not set(item.key for item in plan.spec_items).issubset(terminal_keys):
            raise RuntimeError("specification stage has no terminal record for every capsule")
        if stage.name == "semantic" and not set(item.key for item in plan.alternate_items).issubset(terminal_keys):
            raise RuntimeError("alternate stage has no terminal record for every scheduled callable capsule")
        if not stage.items:
            completed.append(stage.name)
            continue
        transport = _transport_for(transports, stage.name)
        for item in stage.items:
            if item.key in terminal_keys:
                continue
            result = _invoke_transport(transport, item)
            if not _is_terminal(result):
                raise RuntimeError(f"{stage.name} transport did not return a terminal record for {item.key}")
            if isinstance(result, Mapping) and "key" in result:
                reported_key = result["key"]
                if isinstance(reported_key, Mapping):
                    reported_key = LogicalOutcomeKey.from_mapping(reported_key)
                if reported_key != item.key:
                    raise RuntimeError(f"{stage.name} transport returned the wrong logical key")
            terminal_keys.add(item.key)
            outcomes.append(result)
        completed.append(stage.name)
    return PipelineRunResult(False, plan.logical_keys, tuple(completed), tuple(outcomes))


def default_config(frozen_spec_source: FrozenSpecSource | None = None) -> PipelineConfig:
    return PipelineConfig(
        capsule_source=CAPSULE_SOURCE_PATH,
        frozen_spec_source=frozen_spec_source,
        family_treatments={"spec": "direct-qwen", "alternate": "dsh", "semantic": "dsh-virtual-region"},
        counts={"spec": 30, "semantic_per_capsule": 4, "alternate_per_callable": 2},
        jobs={"spec": 2, "alternate": 4, "semantic": 4},
        prompts={"spec": _sha256(PROMPTS_PATH.read_bytes()), "alternate": _sha256(PROMPTS_PATH.read_bytes()), "semantic": _sha256(PROMPTS_PATH.read_bytes())},
        schemas={family: inference.canonical_sha256(validate_response.json_schema_for(family)) for family in ("spec", "alternate", "semantic")},
        controllers={"qwen": _sha256((ROOT / "qwen_pipeline.py").read_bytes()), "dsh": _sha256((ROOT / "dsh_pipeline.py").read_bytes())},
        validator=_sha256(VALIDATOR_PATH.read_bytes()),
        runtime_hashes={"recipe": _sha256(RECIPE_PATH.read_bytes()), "model_revision": MODEL_REVISION},
    )


def _load_source_for_cli(path: str | None) -> Any:
    return Path(path) if path else HISTORICAL_SPEC_PATH


def _cli_plan(config: PipelineConfig, *, dry_run: bool) -> int:
    plan = plan_pipeline(config)
    result = run_pipeline(plan, {}, dry_run=True)
    print(json.dumps({
        "dry_run": dry_run,
        "stages": list(plan.stage_names),
        "counts": {stage.name: len(stage.items) for stage in plan.stages},
        "logical_key_count": len(result.logical_keys),
        "logical_keys": [key.as_mapping() for key in result.logical_keys],
    }, sort_keys=True, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BenchMe Qwen stage coordinator")
    sub = parser.add_subparsers(dest="command", required=True)
    plan_parser = sub.add_parser("plan")
    plan_parser.add_argument("--frozen-specs")
    plan_parser.add_argument("--dry-run", action="store_true")
    freeze_parser = sub.add_parser("freeze-specs")
    freeze_parser.add_argument("source")
    freeze_parser.add_argument("destination")
    freeze_parser.add_argument("--dry-run", action="store_true")
    run_parser = sub.add_parser("run-stage")
    run_parser.add_argument("stage", choices=("spec", "alternate", "semantic"))
    run_parser.add_argument("--dry-run", action="store_true")
    sub.add_parser("audit")
    sub.add_parser("report")
    args = parser.parse_args(argv)
    if args.command == "freeze-specs":
        source = _load_source_for_cli(args.source)
        frozen = freeze_spec_source(source, None if args.dry_run else args.destination)
        print(json.dumps({"dry_run": args.dry_run, "denominators": dict(frozen.denominators)}, sort_keys=True))
        return 0
    if args.command == "plan":
        frozen = load_frozen_spec_source(args.frozen_specs) if args.frozen_specs else freeze_spec_source(HISTORICAL_SPEC_PATH)
        return _cli_plan(default_config(frozen), dry_run=True)
    if args.command == "run-stage":
        if not args.dry_run:
            raise SystemExit("live stage transports are supplied by the generation coordinator, not this CLI")
        frozen = freeze_spec_source(HISTORICAL_SPEC_PATH)
        plan = plan_pipeline(default_config(frozen))
        stage = next(stage for stage in plan.stages if stage.name == args.stage)
        print(json.dumps({"dry_run": True, "stage": args.stage, "count": len(stage.items)}, sort_keys=True))
        return 0
    frozen = freeze_spec_source(HISTORICAL_SPEC_PATH)
    plan = plan_pipeline(default_config(frozen))
    print(json.dumps({"command": args.command, "denominators": dict(frozen.denominators), "logical_key_count": len(plan.logical_keys)}, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "FrozenSpecSource",
    "PipelineConfig",
    "PipelineItem",
    "PipelinePlan",
    "PipelineRunResult",
    "PipelineStage",
    "default_config",
    "freeze_spec_source",
    "load_frozen_spec_source",
    "main",
    "plan_pipeline",
    "run_pipeline",
]
