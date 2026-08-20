"""Hermetic smoke and concurrency probes for the Qwen experiment.

The probe controller owns the small amount of evidence written here. Provider
workers are handed an in-memory :class:`ProbeJob` and return an in-memory
value; they never create directories or write evidence.  In particular, this
module deliberately does not use ``generate.run_generation``: probes are not
generation runs and must not create patches, specifications, or production
manifests.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
import uuid
from typing import Any, Callable, Iterable, Mapping, Sequence

try:
    from . import experiment, inference, validate_response
except ImportError:  # pragma: no cover - supports ``python miner/qwen_probe.py``
    import experiment  # type: ignore
    import inference  # type: ignore
    import validate_response  # type: ignore


FAMILIES = ("spec", "semantic", "alternate")
SLOTS = ("shortest", "lower_median", "longest")
APPROVED_LEVELS = (1, 2, 4, 8)
PANEL_REPETITIONS = 3
PILOT_SOURCE_LABEL = "docs/miner/2026-08-15-pilot-capsules.json"
PILOT_CAPSULES_PATH = Path(__file__).resolve().parents[1] / PILOT_SOURCE_LABEL
HOLDOUT_SOURCE_LABEL = "docs/miner/2026-08-19-holdout-capsules.json"
CENSUS_SOURCE_LABEL = "docs/miner/2026-08-20-census-capsules.json"
DEFAULT_MAX_OUTPUT_TOKENS = 65_536
DEFAULT_MAX_MODEL_LENGTH = 131_072


class ProbeError(ValueError):
    """Base class for fail-closed probe input and evidence errors."""


class ContextBudgetError(ProbeError):
    """The measured tokenizer length cannot fit the requested output budget."""


class ImmutablePanelError(ProbeError):
    """A persisted panel exists and does not match the requested panel."""


@dataclass(frozen=True)
class PromptPayload:
    family: str
    capsule_sha: str
    prompt: str
    prompt_sha256: str = ""
    source: str = "pilot"
    sample_index: int = 1
    provenance: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.family not in FAMILIES:
            raise ProbeError(f"unknown payload family: {self.family}")
        if not isinstance(self.capsule_sha, str) or not self.capsule_sha:
            raise ProbeError("payload capsule_sha must be non-empty")
        if not isinstance(self.prompt, str):
            raise ProbeError("payload prompt must be text")
        digest = hashlib.sha256(self.prompt.encode("utf-8")).hexdigest()
        supplied = self.prompt_sha256 or digest
        if supplied != digest:
            raise ProbeError("prompt_sha256 does not match exact UTF-8 prompt bytes")
        object.__setattr__(self, "prompt_sha256", supplied)
        if self.source == "pilot":
            object.__setattr__(self, "source", PILOT_SOURCE_LABEL)
        if not isinstance(self.sample_index, int) or isinstance(self.sample_index, bool):
            raise ProbeError("sample_index must be an integer")

    @property
    def utf8_byte_length(self) -> int:
        return len(self.prompt.encode("utf-8"))


@dataclass(frozen=True)
class PanelItem:
    payload: PromptPayload
    slot: str
    repetition: int

    def __post_init__(self) -> None:
        if self.slot not in SLOTS:
            raise ProbeError(f"unknown panel slot: {self.slot}")
        if self.repetition not in range(1, PANEL_REPETITIONS + 1):
            raise ProbeError("panel repetition must be 1, 2, or 3")

    def __getattr__(self, name: str) -> Any:
        return getattr(self.payload, name)


@dataclass(frozen=True)
class ProbeJob:
    panel_item: PanelItem
    level: int
    sequence: int
    request_id: str

    @property
    def family(self) -> str:
        return self.panel_item.family

    @property
    def prompt(self) -> str:
        return self.panel_item.prompt

    @property
    def prompt_sha256(self) -> str:
        return self.panel_item.prompt_sha256

    @property
    def capsule_sha(self) -> str:
        return self.panel_item.capsule_sha


@dataclass(frozen=True)
class ProbeStore:
    experiment_id: str
    run_id: str
    root: Path
    run_dir: Path
    run_json: Path
    calls_jsonl: Path
    raw_dir: Path
    probe_dir: Path


def _canonical_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def _payload_from(value: PromptPayload | Mapping[str, Any]) -> PromptPayload:
    if isinstance(value, PromptPayload):
        return value
    if not isinstance(value, Mapping):
        raise ProbeError("payload must be a PromptPayload or mapping")
    prompt_sha = value.get("prompt_sha256", value.get("prompt_sha")) or ""
    return PromptPayload(
        family=value.get("family"),
        capsule_sha=value.get("capsule_sha", value.get("sha")),
        prompt=value.get("prompt"),
        prompt_sha256=prompt_sha,
        source=value.get("source", "pilot"),
        sample_index=value.get("sample_index", 1),
        provenance=value.get("provenance"),
    )


def _canonical_tie_key(payload: PromptPayload) -> tuple[str, int, str]:
    provenance = json.dumps(payload.provenance or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return payload.capsule_sha, payload.sample_index, provenance


def ensure_pilot_payloads(payloads: Iterable[PromptPayload | Mapping[str, Any]]) -> tuple[PromptPayload, ...]:
    normalized = tuple(_payload_from(item) for item in payloads)
    if not normalized:
        raise ProbeError("30-capsule pilot payload set is empty")
    forbidden = {HOLDOUT_SOURCE_LABEL, CENSUS_SOURCE_LABEL}
    for payload in normalized:
        if payload.source in forbidden or payload.source != PILOT_SOURCE_LABEL:
            raise ProbeError("longest/concurrency probes require the approved 30-capsule pilot")
    return normalized


def _unique_payloads(payloads: Sequence[PromptPayload]) -> tuple[tuple[PromptPayload, ...], int, list[str]]:
    by_hash: dict[tuple[str, str], list[PromptPayload]] = {}
    for payload in payloads:
        by_hash.setdefault((payload.family, payload.prompt_sha256), []).append(payload)
    unique: list[PromptPayload] = []
    duplicate_hashes: list[str] = []
    duplicate_count = 0
    for (family, digest), values in sorted(by_hash.items()):
        if any(item.prompt != values[0].prompt for item in values):
            raise ProbeError(f"duplicate prompt hash has conflicting prompt bytes: {digest}")
        unique.append(min(values, key=_canonical_tie_key))
        if len(values) > 1:
            duplicate_hashes.append(digest)
            duplicate_count += len(values) - 1
    return tuple(unique), duplicate_count, sorted(duplicate_hashes)


def select_extremes(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Select one deterministic shortest/lower-median/longest payload per family.

    Selection first collapses exact duplicate prompt hashes using the canonical
    ``(capsule_sha, sample_index, provenance)`` tie-break.  The actual ordering
    is exactly ``(UTF-8 byte length, prompt_sha256)``; the canonical tie-break is
    only relevant when the first two keys are identical.
    """

    normalized = ensure_pilot_payloads(payloads)
    result: dict[str, dict[str, Any]] = {}
    for family in FAMILIES:
        family_payloads = tuple(item for item in normalized if item.family == family)
        if not family_payloads:
            continue
        unique, duplicate_count, duplicate_hashes = _unique_payloads(family_payloads)
        ordered = tuple(
            sorted(
                unique,
                key=lambda item: (item.utf8_byte_length, item.prompt_sha256, _canonical_tie_key(item)),
            )
        )
        if len(ordered) < 3:
            raise ProbeError(f"family {family} needs at least three unique eligible payloads")
        result[family] = {
            "shortest": ordered[0],
            "lower_median": ordered[(len(ordered) - 1) // 2],
            "longest": ordered[-1],
            "duplicate_count": duplicate_count,
            "duplicate_hashes": duplicate_hashes,
            "eligible_count": len(ordered),
        }
    return result


def build_fixed_panel(payloads: Iterable[PromptPayload | Mapping[str, Any]]) -> tuple[PanelItem, ...]:
    selected = select_extremes(payloads)
    missing = [family for family in FAMILIES if family not in selected]
    if missing:
        raise ProbeError(f"fixed panel is missing eligible families: {', '.join(missing)}")
    panel: list[PanelItem] = []
    for repetition in range(1, PANEL_REPETITIONS + 1):
        for family in FAMILIES:
            for slot in SLOTS:
                panel.append(PanelItem(selected[family][slot], slot, repetition))
    return tuple(panel)


def _panel_record(item: PanelItem) -> dict[str, Any]:
    payload = item.payload
    return {
        "family": payload.family,
        "slot": item.slot,
        "repetition": item.repetition,
        "capsule_sha": payload.capsule_sha,
        "prompt_sha256": payload.prompt_sha256,
        "utf8_byte_length": payload.utf8_byte_length,
        "sample_index": payload.sample_index,
        "source": payload.source,
        "provenance": payload.provenance,
    }


def persist_panel(path: Path | str, panel: Iterable[PanelItem]) -> Path:
    """Persist panel hashes/provenance immutably before any provider call."""

    path = Path(path)
    records = [_panel_record(item) for item in panel]
    encoded = _canonical_bytes({"schema_version": 1, "panel": records})
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "xb") as handle:
            handle.write(encoded)
            handle.flush()
    except FileExistsError:
        if path.read_bytes() != encoded:
            raise ImmutablePanelError(f"immutable panel already exists with different content: {path}")
    return path


def _token_count(tokenizer: Any, prompt: str) -> int:
    if tokenizer is None:
        raise ContextBudgetError("a real or injected tokenizer is required")
    if hasattr(tokenizer, "count_tokens"):
        value = tokenizer.count_tokens(prompt)
    elif hasattr(tokenizer, "encode"):
        try:
            value = tokenizer.encode(prompt, add_special_tokens=False)
        except TypeError:
            value = tokenizer.encode(prompt)
    elif callable(tokenizer):
        value = tokenizer(prompt)
    else:
        raise ContextBudgetError("tokenizer must be callable or expose encode/count_tokens")
    if isinstance(value, bool):
        raise ContextBudgetError("tokenizer returned a boolean token count")
    if isinstance(value, int):
        count = value
    else:
        try:
            count = len(value)
        except TypeError as exc:
            raise ContextBudgetError("tokenizer did not return a count or token sequence") from exc
    if count < 0:
        raise ContextBudgetError("tokenizer returned a negative token count")
    return count


def enforce_context_budget(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
    *,
    tokenizer: Any,
    max_output_tokens: int,
    server_max_model_length: int,
) -> dict[str, int]:
    if isinstance(max_output_tokens, bool) or not isinstance(max_output_tokens, int) or max_output_tokens < 0:
        raise ContextBudgetError("max_output_tokens must be a non-negative integer")
    if isinstance(server_max_model_length, bool) or not isinstance(server_max_model_length, int) or server_max_model_length <= 0:
        raise ContextBudgetError("server_max_model_length must be a positive integer")
    counts = {}
    for payload in (_payload_from(item) for item in payloads):
        count = _token_count(tokenizer, payload.prompt)
        if count + max_output_tokens > server_max_model_length:
            raise ContextBudgetError(
                "context budget exceeded for %s: %d input tokens + %d output tokens > %d model tokens"
                % (payload.prompt_sha256, count, max_output_tokens, server_max_model_length)
            )
        counts[payload.prompt_sha256] = count
    return counts


def validate_levels(levels: Iterable[int]) -> tuple[int, ...]:
    values = tuple(levels)
    if not values or any(isinstance(level, bool) or not isinstance(level, int) for level in values):
        raise ValueError("concurrency levels must be drawn from 1, 2, 4, 8")
    if any(level not in APPROVED_LEVELS for level in values):
        raise ValueError("concurrency levels must be drawn from 1, 2, 4, 8")
    if tuple(sorted(set(values))) != values:
        raise ValueError("concurrency levels must be strictly increasing")
    return values


def _utc_value(clock: Callable[[], Any] | None = None) -> str:
    value = clock() if clock is not None else datetime.now(timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def _make_probe_store(
    experiment_id: str,
    output_root: Path | str | None,
    *,
    clock: Callable[[], Any] | None = None,
) -> ProbeStore:
    experiment.validate_experiment_id(experiment_id)
    base = Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT
    root = base / experiment_id
    run_id = experiment.new_run_id()
    run_dir = root / "runs" / run_id
    probe_dir = root / "probes" / f"concurrency-{run_id}"
    raw_dir = run_dir / "raw"
    for directory in (run_dir, raw_dir, probe_dir):
        directory.mkdir(parents=True, exist_ok=False)
    run_json = run_dir / "run.json"
    record = {
        "schema_version": 1,
        "experiment_id": experiment_id,
        "run_id": run_id,
        "probe": "concurrency",
        "started_at": _utc_value(clock),
        "ended_at": None,
        "requested_jobs": None,
        "instance_price_usd_per_hour": None,
        "command_args": [],
    }
    with open(run_json, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
    calls_jsonl = run_dir / "calls.jsonl"
    with open(calls_jsonl, "x", encoding="utf-8", newline="\n"):
        pass
    return ProbeStore(experiment_id, run_id, root, run_dir, run_json, calls_jsonl, raw_dir, probe_dir)


def _value(result: Any, name: str, default: Any = None) -> Any:
    if isinstance(result, Mapping):
        return result.get(name, default)
    return getattr(result, name, default)


def _result_attempts(result: Any) -> list[Mapping[str, Any]]:
    attempts = _value(result, "attempts", ()) or ()
    if isinstance(attempts, Mapping):
        attempts = [attempts]
    return [item for item in attempts if isinstance(item, Mapping)]


def _normalise_attempt_rows(
    store: ProbeStore,
    job: ProbeJob,
    result: Any,
    schema_hash: str,
    recipe_hash: str,
    *,
    clock: Callable[[], Any] | None = None,
) -> list[dict[str, Any]]:
    attempts = _result_attempts(result)
    if not attempts:
        attempts = [{}]
    outcome = _value(result, "outcome")
    failure = _value(result, "failure")
    reason = _value(result, "reason")
    if outcome is None:
        outcome = "completed" if _value(result, "ok", True) and not failure else failure or "error"
    rows = []
    for index, original in enumerate(attempts, 1):
        row = dict(original)
        raw = row.get("raw_response_text", _value(result, "text", ""))
        if not isinstance(raw, str):
            raw = str(raw)
        raw_path = experiment.store_raw(
            store.raw_dir,
            raw,
            repo_relative_dir=Path("miner/out/inference") / store.experiment_id / "runs" / store.run_id / "raw",
        )
        row.update(
            {
                "schema_version": row.get("schema_version", 1),
                "experiment_id": store.experiment_id,
                "run_id": store.run_id,
                "request_id": job.request_id,
                "attempt": index,
                "retry_count": index - 1,
                "timestamp": row.get("timestamp") or _utc_value(clock),
                "prompt_sha256": job.prompt_sha256,
                "schema_sha256": schema_hash,
                "recipe_hash": recipe_hash,
                "capsule_sha": job.capsule_sha,
                "family": job.family,
                "requested_concurrency": job.level,
                "outcome": row.get("outcome") or outcome,
                "failure": row.get("failure", failure),
                "inference_reason": row.get("inference_reason", reason),
                "raw_response_text": raw,
                "raw_response_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                "raw_path": raw_path,
                "downstream_manifest_path": None,
                "downstream_manifest_key": None,
            }
        )
        rows.append(row)
    return rows


def _invoke_provider(provider: Any, job: ProbeJob, recipe_hash: str = "0" * 64) -> Any:
    try:
        if callable(provider) and not hasattr(provider, "complete"):
            return provider(job)
        schema = validate_response.json_schema_for(job.family)
        return provider.complete(
            job.prompt,
            schema,
            0,
            family={"spec": "spec", "semantic": "mutant", "alternate": "alternate"}[job.family],
            experiment_id=None,
            run_id=None,
            request_id=job.request_id,
            prompt_sha256=job.prompt_sha256,
            schema_sha256=inference.canonical_sha256(schema),
            capsule_sha=job.capsule_sha,
            requested_concurrency=job.level,
        )
    except Exception as exc:
        message = " ".join(str(exc).split())[:200]
        return {
            "text": "",
            "outcome": "error",
            "failure": "error",
            "reason": f"worker_exception:{type(exc).__name__}: {message}",
            "elapsed_ms": None,
        }


def _nearest_rank(values: Sequence[float], percentile: float) -> float | None:
    if isinstance(percentile, bool) or not isinstance(percentile, (int, float)) or not 0 <= percentile <= 100:
        raise ValueError("percentile must be between 0 and 100")
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(float(percentile) / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def _stop_reason(result: Any) -> str | None:
    text = " ".join(
        str(_value(result, key, "") or "")
        for key in ("failure", "reason", "inference_reason", "error_text", "outcome")
    ).lower()
    if any(token in text for token in ("out of memory", "oom", "cuda out of memory")):
        return "oom"
    if any(token in text for token in ("server restart", "server_restarted", "restart")):
        return "server_restart"
    if any(token in text for token in ("schema", "malformed_json", "malformed_data", "validation")) and (
        _value(result, "failure") or _value(result, "outcome") in ("invalid", "apparatus")
    ):
        return "schema_corruption"
    failure = _value(result, "failure")
    if failure == "error":
        known = ("timeout", "connection_reset", "http_408", "http_425", "http_429", "http_500", "http_502", "http_503", "http_504")
        if not any(token in text for token in known):
            return "unexplained_error"
    return None


def _job_json(job: ProbeJob, result: Any) -> dict[str, Any]:
    return {
        "sequence": job.sequence,
        "request_id": job.request_id,
        "family": job.family,
        "slot": job.panel_item.slot,
        "repetition": job.panel_item.repetition,
        "capsule_sha": job.capsule_sha,
        "prompt_sha256": job.prompt_sha256,
        "concurrency": job.level,
        "outcome": _value(result, "outcome") or ("completed" if _value(result, "ok", True) else _value(result, "failure")),
        "failure": _value(result, "failure"),
        "reason": _value(result, "reason"),
        "elapsed_ms": _value(result, "elapsed_ms"),
    }


def run_concurrency(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
    *,
    levels: Iterable[int],
    provider: Any,
    tokenizer: Any,
    max_model_length: int = DEFAULT_MAX_MODEL_LENGTH,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    experiment_id: str = "qwen-probe",
    output_root: Path | str | None = None,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    levels = validate_levels(levels)
    panel = build_fixed_panel(payloads)
    counts = enforce_context_budget(
        (item.payload for item in panel),
        tokenizer=tokenizer,
        max_output_tokens=max_output_tokens,
        server_max_model_length=max_model_length,
    )
    store = _make_probe_store(experiment_id, output_root, clock=clock)
    selected_path = persist_panel(store.probe_dir / "selected.json", panel)
    recipe_hash = getattr(getattr(provider, "recipe", None), "recipe_hash", "0" * 64)
    all_level_records = []
    stop = None
    baseline_p95 = None
    sequence = 0
    for level in levels:
        jobs = []
        for item in panel:
            jobs.append(
                ProbeJob(
                    panel_item=item,
                    level=level,
                    sequence=sequence,
                    request_id=experiment.new_request_id(),
                )
            )
            sequence += 1
        if level == 1:
            results = [_invoke_provider(provider, job, recipe_hash) for job in jobs]
        else:
            with ThreadPoolExecutor(max_workers=level, thread_name_prefix="benchme-qwen-probe") as executor:
                futures = [executor.submit(_invoke_provider, provider, job, recipe_hash) for job in jobs]
                results = [future.result() for future in futures]
        for job, result in zip(jobs, results):
            rows = _normalise_attempt_rows(
                store,
                job,
                result,
                inference.canonical_sha256(validate_response.json_schema_for(job.family)),
                recipe_hash,
                clock=clock,
            )
            experiment.append_attempts(store.calls_jsonl, rows)
        elapsed = [
            float(value)
            for result in results
            for value in [_value(result, "elapsed_ms")]
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        ]
        p95 = _nearest_rank(elapsed, 95)
        level_record = {
            "concurrency": level,
            "logical_requests": len(jobs),
            "attempts": sum(len(_result_attempts(result) or [{}]) for result in results),
            "p50_elapsed_ms": _nearest_rank(elapsed, 50),
            "p95_elapsed_ms": p95,
            "measured_elapsed": len(elapsed),
            "context_tokens": max(counts.values()) if counts else None,
        }
        all_level_records.append(level_record)
        exact_stop = next((_stop_reason(result) for result in results if _stop_reason(result)), None)
        if exact_stop is not None:
            stop = {"level": level, "reason": exact_stop}
            break
        if level == 1:
            baseline_p95 = p95
        elif baseline_p95 is not None and p95 is not None and p95 > 3 * baseline_p95:
            stop = {"level": level, "reason": "p95_above_3x_c1"}
            break
    output = {
        "schema_version": 1,
        "experiment_id": experiment_id,
        "run_id": store.run_id,
        "selected_panel": selected_path.as_posix(),
        "panel_hash": hashlib.sha256(selected_path.read_bytes()).hexdigest(),
        "levels": all_level_records,
        "stop": stop,
    }
    probe_json = store.probe_dir / "probe.json"
    with open(probe_json, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(output, sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
    return output


def longest_payload(payloads: Iterable[PromptPayload | Mapping[str, Any]]) -> PromptPayload:
    normalized = ensure_pilot_payloads(payloads)
    return max(normalized, key=lambda item: (item.utf8_byte_length, item.prompt_sha256))


def run_longest(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
    *,
    provider: Any,
    tokenizer: Any,
    max_model_length: int = DEFAULT_MAX_MODEL_LENGTH,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    experiment_id: str = "qwen-longest",
    output_root: Path | str | None = None,
) -> dict[str, Any]:
    payload = longest_payload(payloads)
    enforce_context_budget(
        [payload],
        tokenizer=tokenizer,
        max_output_tokens=max_output_tokens,
        server_max_model_length=max_model_length,
    )
    # A one-item panel uses the same exclusive probe evidence contract.
    store = _make_probe_store(experiment_id, output_root)
    item = PanelItem(payload, "longest", 1)
    selected_path = persist_panel(store.probe_dir / "selected.json", [item])
    job = ProbeJob(item, 1, 0, experiment.new_request_id())
    result = _invoke_provider(provider, job)
    rows = _normalise_attempt_rows(
        store,
        job,
        result,
        inference.canonical_sha256(validate_response.json_schema_for(payload.family)),
        getattr(getattr(provider, "recipe", None), "recipe_hash", "0" * 64),
    )
    experiment.append_attempts(store.calls_jsonl, rows)
    output = {
        "schema_version": 1,
        "experiment_id": experiment_id,
        "run_id": store.run_id,
        "selected_panel": selected_path.as_posix(),
        "payload_sha256": payload.prompt_sha256,
        "utf8_byte_length": payload.utf8_byte_length,
        "outcome": _value(result, "outcome") or _value(result, "failure"),
    }
    with open(store.probe_dir / "probe.json", "x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(output, sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
    return output


def synthetic_round_trips() -> list[dict[str, Any]]:
    values = [
        (
            "spec",
            {
                "spec": "Unicode café ☃; quote \"x\"; slash \\\\; fence ```python\\npass\\n```." ,
                "unclear": False,
            },
        ),
        (
            "semantic",
            {
                "region": "value = \"café \\\\ path ```\"",
                "why_wrong": "quote \" and backslash \\\\",
                "distinguishing_input": "emoji 🚀",
                "confidence": "high",
            },
        ),
        (
            "alternate",
            {
                "full_file": "print(\"café\")\\n# ``` fence and \\\\ path",
                "approach": "independent \"document\"",
                "confidence": "medium",
            },
        ),
    ]
    rows = []
    for family, value in values:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
        validation = validate_response.validate(
            encoded,
            {"spec": "spec", "semantic": "mutant", "alternate": "alternate"}[family],
        )
        rows.append(
            {
                "source": "synthetic",
                "family": family,
                "value": value,
                "encoded": encoded,
                "validation_ok": validation.ok,
            }
        )
    return rows


def _print_utf8(text: str) -> None:
    """Emit machine-readable UTF-8 even when a Windows console is CP1252."""
    stream = getattr(sys.stdout, "buffer", None)
    encoding = (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "")
    if stream is not None and encoding not in {"utf8", "utf16", "utf32"}:
        stream.write(text.encode("utf-8"))
        stream.flush()
        return
    sys.stdout.write(text)


def _pilot_payloads(path: Path, alternate_specs: Path | None) -> tuple[PromptPayload, ...]:
    resolved = path.resolve()
    if resolved != PILOT_CAPSULES_PATH.resolve():
        raise ProbeError("longest/concurrency probes may use only the committed 30-capsule pilot")
    if not path.exists():
        raise FileNotFoundError(path)
    if alternate_specs is None:
        raise ProbeError("current frozen alternate source is required for the full concurrency panel")
    try:
        import generate
        import record
        import prompts
    except ImportError:  # pragma: no cover - script-style execution path
        from . import generate, record, prompts  # type: ignore
    capsules = generate.load_pilot_capsules(path)
    if len(capsules) != 30:
        raise ProbeError("pilot source must contain exactly 30 capsules")
    frozen = generate._load_frozen_alternate_source(alternate_specs)
    if frozen.error:
        raise ProbeError(f"frozen alternate source is not eligible: {frozen.error}")
    validated = record.read_all(record.VALIDATED)
    contexts = generate._prepare_qwen_contexts(capsules, validated, frozen, None)
    values: list[PromptPayload] = []
    for context in contexts:
        if context.spec_ref_diff or context.spec_regions_text:
            prompt = prompts.build_spec_prompt(context.subject, context.spec_ref_diff, context.spec_regions_text)
            values.append(PromptPayload("spec", context.sha, prompt, source=PILOT_SOURCE_LABEL, sample_index=1))
        if context.mutable_paths:
            for index, angle in enumerate(prompts.ANGLES, 1):
                prompt = prompts.build_mutant_prompt(
                    context.subject,
                    context.semantic_regions_text,
                    context.semantic_ref_diff,
                    angle,
                    ", ".join(context.mutable_paths),
                )
                values.append(PromptPayload("semantic", context.sha, prompt, source=PILOT_SOURCE_LABEL, sample_index=index))
        if context.frozen_spec_text and len(context.mutable_paths) == 1:
            for index in (1, 2):
                prompt = prompts.build_alternate_prompt(
                    context.subject,
                    context.frozen_spec_text,
                    context.sources_parent[context.mutable_paths[0]],
                    context.mutable_paths[0],
                )
                values.append(PromptPayload("alternate", context.sha, prompt, source=PILOT_SOURCE_LABEL, sample_index=index))
    return tuple(values)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Qwen smoke and fixed-panel probes")
    subparsers = parser.add_subparsers(dest="command", required=True)
    synthetic = subparsers.add_parser("synthetic", help="round-trip generated hard JSON strings")
    synthetic.set_defaults(command_handler="synthetic")
    for name in ("longest", "concurrency"):
        command = subparsers.add_parser(name, help=f"run the approved pilot {name} probe")
        command.add_argument("--recipe", required=True)
        command.add_argument("--experiment-id", required=True)
        command.add_argument("--capsules", default=str(PILOT_CAPSULES_PATH))
        command.add_argument("--alternate-specs", required=True)
        command.add_argument(
            "--tokenizer-counts",
            required=True,
            help="immutable JSON token-count artifact with tokenizer provenance",
        )
        command.add_argument("--max-model-length", type=int, default=DEFAULT_MAX_MODEL_LENGTH)
        command.add_argument("--max-output-tokens", type=int, default=DEFAULT_MAX_OUTPUT_TOKENS)
        command.add_argument("--output-root", default=None)
        command.set_defaults(command_handler=name)
    concurrency = subparsers.choices["concurrency"]
    concurrency.add_argument("--levels", nargs="+", type=int, default=list(APPROVED_LEVELS))
    return parser


def _runtime_provider(recipe_path: str) -> Any:
    recipe = inference.load_recipe(recipe_path)
    endpoint = os.environ.get(recipe.server["base_url_env"])
    if not endpoint:
        raise ProbeError(f"Qwen endpoint environment variable {recipe.server['base_url_env']} is missing")
    try:
        import qwen
    except ImportError:  # pragma: no cover
        from . import qwen  # type: ignore
    return qwen.QwenClient(recipe, endpoint=endpoint)


def _count_map_tokenizer(path: str) -> Callable[[str], int]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ProbeError(f"cannot read tokenizer count artifact: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ProbeError("tokenizer count artifact must be a JSON object")
    provenance = data.get("tokenizer")
    counts = data.get("counts")
    if not isinstance(provenance, dict) or not isinstance(counts, dict):
        raise ProbeError("tokenizer provenance and counts are required")
    if not isinstance(provenance.get("repository"), str) or not provenance["repository"].strip():
        raise ProbeError("tokenizer provenance repository is required")
    if not isinstance(provenance.get("revision"), str) or not provenance["revision"].strip():
        raise ProbeError("tokenizer provenance revision is required")
    tokenizer_sha = provenance.get("sha256")
    if (
        not isinstance(tokenizer_sha, str)
        or len(tokenizer_sha) != 64
        or any(char not in "0123456789abcdef" for char in tokenizer_sha)
    ):
        raise ProbeError("tokenizer provenance sha256 must be lowercase SHA-256")
    for digest, value in counts.items():
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
        ):
            raise ProbeError("token count keys must be lowercase SHA-256")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ProbeError("token counts must be non-negative integers")
    def count(prompt: str) -> int:
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        value = counts.get(digest)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ContextBudgetError(f"missing measured tokenizer count for {digest}")
        return value
    return count


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "synthetic":
        _print_utf8(json.dumps({"schema_version": 1, "round_trips": synthetic_round_trips()}, ensure_ascii=False, sort_keys=True) + "\n")
        return 0
    payloads = _pilot_payloads(Path(args.capsules), Path(args.alternate_specs))
    tokenizer = _count_map_tokenizer(args.tokenizer_counts)
    provider = _runtime_provider(args.recipe)
    if args.command == "longest":
        result = run_longest(
            payloads,
            provider=provider,
            tokenizer=tokenizer,
            max_model_length=args.max_model_length,
            max_output_tokens=args.max_output_tokens,
            experiment_id=args.experiment_id,
            output_root=args.output_root,
        )
    else:
        result = run_concurrency(
            payloads,
            levels=args.levels,
            provider=provider,
            tokenizer=tokenizer,
            max_model_length=args.max_model_length,
            max_output_tokens=args.max_output_tokens,
            experiment_id=args.experiment_id,
            output_root=args.output_root,
        )
    _print_utf8(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "APPROVED_LEVELS",
    "ContextBudgetError",
    "FAMILIES",
    "ImmutablePanelError",
    "PILOT_SOURCE_LABEL",
    "PanelItem",
    "ProbeJob",
    "PromptPayload",
    "build_fixed_panel",
    "build_parser",
    "enforce_context_budget",
    "ensure_pilot_payloads",
    "longest_payload",
    "main",
    "persist_panel",
    "run_concurrency",
    "run_longest",
    "select_extremes",
    "synthetic_round_trips",
    "validate_levels",
]
