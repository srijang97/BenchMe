"""Fail-closed, attempt-aware reporting for one Qwen experiment.

The report is deliberately derived from raw evidence instead of maintaining a
second ledger.  Attempts remain useful for transport reliability, but every
content and quality result is calculated from the latest attempt for each
stable logical ``request_id``.  This is the boundary that prevents retries from
being counted as independent model outputs.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping, Sequence

try:
    from . import experiment
except ImportError:  # pragma: no cover - supports ``python miner/qwen_report.py``
    import experiment  # type: ignore


class LedgerError(ValueError):
    """The evidence ledger is malformed or has inconsistent identities."""


@dataclass(frozen=True)
class RunEvidence:
    run_id: str
    data: Mapping[str, Any]
    directory: Path
    start: datetime
    end: datetime | None
    price: float | None
    ordinal: int


@dataclass(frozen=True)
class ExperimentLedger:
    experiment_id: str
    root: Path
    runs: tuple[RunEvidence, ...]
    attempts: tuple[Mapping[str, Any], ...]
    specs: tuple[Mapping[str, Any], ...]
    manifest: tuple[Mapping[str, Any], ...]
    patchruns: tuple[Mapping[str, Any], ...]


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise LedgerError(f"malformed JSON: {path}: {exc}") from exc


def _load_jsonl(path: Path, *, optional: bool = False) -> list[dict[str, Any]]:
    if not path.exists():
        if optional:
            return []
        raise LedgerError(f"missing ledger: {path}")
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise LedgerError(f"cannot read ledger: {path}: {exc}") from exc
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError as exc:
            raise LedgerError(f"malformed JSONL at {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise LedgerError(f"ledger row must be an object at {path}:{line_number}")
        rows.append(value)
    return rows


def _parse_time(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise LedgerError(f"{field} must be a non-empty ISO timestamp")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise LedgerError(f"{field} is not an ISO timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _uuid4(value: Any, field: str) -> str:
    try:
        return experiment._validate_uuid4(value, field)  # type: ignore[attr-defined]
    except (TypeError, ValueError) as exc:
        raise LedgerError(str(exc)) from exc


def _experiment_id_from_root(root: Path) -> str:
    try:
        return experiment.validate_experiment_id(root.name)
    except (TypeError, ValueError) as exc:
        raise LedgerError(f"invalid experiment directory: {root}") from exc


def _validate_run(run: Mapping[str, Any], directory: Path, experiment_id: str, ordinal: int) -> RunEvidence:
    if run.get("experiment_id") != experiment_id:
        raise LedgerError("run.json experiment_id is inconsistent")
    run_id = _uuid4(run.get("run_id"), "run_id")
    if directory.name != run_id:
        raise LedgerError("run.json run_id does not match its directory")
    start = _parse_time(run.get("started_at"), "started_at")
    end_value = run.get("ended_at", run.get("finished_at", run.get("run_end")))
    end = None if end_value is None else _parse_time(end_value, "ended_at")
    if end is not None and end < start:
        raise LedgerError("run end precedes run start")
    price = run.get("instance_price_usd_per_hour")
    if price is not None:
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price < 0:
            raise LedgerError("instance price must be a non-negative number or null")
        price = float(price)
    return RunEvidence(run_id, run, directory, start, end, price, ordinal)


def _validate_attempt(
    row: Mapping[str, Any],
    *,
    experiment_id: str,
    known_runs: Mapping[str, RunEvidence],
    identity_seen: set[tuple[str, str, int]],
) -> dict[str, Any]:
    if row.get("experiment_id") != experiment_id:
        raise LedgerError("attempt experiment_id is inconsistent")
    run_id = _uuid4(row.get("run_id"), "run_id")
    if run_id not in known_runs:
        raise LedgerError("attempt references an unknown run_id")
    request_id = _uuid4(row.get("request_id"), "request_id")
    attempt = row.get("attempt")
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt <= 0:
        raise LedgerError("attempt must be a positive integer")
    identity = (run_id, request_id, attempt)
    if identity in identity_seen:
        raise LedgerError("duplicate attempt identity")
    identity_seen.add(identity)
    schema_version = row.get("schema_version")
    if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version <= 0:
        raise LedgerError("attempt schema_version must be a positive integer")
    retry_count = row.get("retry_count")
    if isinstance(retry_count, bool) or not isinstance(retry_count, int) or retry_count < 0:
        raise LedgerError("attempt retry_count must be a non-negative integer")
    if not isinstance(row.get("timestamp"), str) or not row["timestamp"].strip():
        raise LedgerError("attempt timestamp must be a non-empty string")
    _parse_time(row["timestamp"], "attempt timestamp")
    if not isinstance(row.get("outcome"), str) or not row["outcome"].strip():
        raise LedgerError("attempt outcome must be explicit")
    for field in ("prompt_sha256", "schema_sha256", "recipe_hash"):
        value = row.get(field)
        if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            raise LedgerError(f"attempt {field} must be lowercase SHA-256")
    return dict(row)


def _validate_linked_rows(rows: Iterable[Mapping[str, Any]], experiment_id: str, known_runs: Mapping[str, RunEvidence], label: str) -> tuple[dict[str, Any], ...]:
    result = []
    for row in rows:
        if row.get("experiment_id") not in (None, experiment_id):
            raise LedgerError(f"{label} experiment_id is inconsistent")
        if row.get("run_id") is not None:
            run_id = _uuid4(row["run_id"], "run_id")
            if run_id not in known_runs:
                raise LedgerError(f"{label} references an unknown run_id")
        if row.get("request_id") is not None:
            _uuid4(row["request_id"], "request_id")
        if row.get("timestamp") is not None:
            _parse_time(row["timestamp"], f"{label} timestamp")
        result.append(dict(row))
    return tuple(result)


def _load_spec_records(
    root: Path,
    experiment_id: str,
    known_runs: Mapping[str, RunEvidence],
) -> tuple[dict[str, Any], ...]:
    specs_root = root / "specs"
    if not specs_root.exists():
        return ()
    rows: list[dict[str, Any]] = []
    for path in sorted(specs_root.glob("*.json"), key=lambda item: item.name):
        value = _load_json(path)
        if not isinstance(value, dict):
            raise LedgerError(f"spec record must be an object: {path}")
        row = dict(value)
        row["_source_path"] = str(path)
        rows.append(row)
    return _validate_linked_rows(rows, experiment_id, known_runs, "spec")


def load_experiment(
    root: Path | str,
    *,
    manifest_path: Path | str | None = None,
    patchruns_path: Path | str | None = None,
) -> ExperimentLedger:
    """Read every run and linked ledger under one experiment directory."""

    root = Path(root)
    if not root.is_dir():
        raise LedgerError(f"experiment directory does not exist: {root}")
    experiment_id = _experiment_id_from_root(root)
    run_dirs = sorted((path for path in (root / "runs").glob("*") if path.is_dir()), key=lambda path: path.name)
    if not run_dirs:
        raise LedgerError(f"experiment has no runs: {root}")
    runs: list[RunEvidence] = []
    all_attempts: list[dict[str, Any]] = []
    seen_runs: set[str] = set()
    identity_seen: set[tuple[str, str, int]] = set()
    for ordinal, run_dir in enumerate(run_dirs):
        run_json = run_dir / "run.json"
        calls_jsonl = run_dir / "calls.jsonl"
        run = _load_json(run_json)
        if not isinstance(run, dict):
            raise LedgerError(f"run.json must be an object: {run_json}")
        evidence = _validate_run(run, run_dir, experiment_id, ordinal)
        if evidence.run_id in seen_runs:
            raise LedgerError("duplicate run_id")
        seen_runs.add(evidence.run_id)
        runs.append(evidence)
        for row in _load_jsonl(calls_jsonl):
            all_attempts.append(
                _validate_attempt(
                    row,
                    experiment_id=experiment_id,
                    known_runs={item.run_id: item for item in runs},
                    identity_seen=identity_seen,
                )
            )
    known_runs = {item.run_id: item for item in runs}
    # Re-check after all runs have been discovered so a row cannot rely on a
    # partial identity set in a future refactor.
    for row in all_attempts:
        if row["run_id"] not in known_runs:
            raise LedgerError("attempt references an unknown run_id")
    manifest = Path(manifest_path) if manifest_path is not None else root / "patches" / "manifest.jsonl"
    patchruns = Path(patchruns_path) if patchruns_path is not None else root / "patchruns.jsonl"
    specs = _load_spec_records(root, experiment_id, known_runs)
    manifest_rows = _validate_linked_rows(_load_jsonl(manifest, optional=True), experiment_id, known_runs, "manifest")
    _validate_manifest_identity(manifest_rows)
    patchrun_rows = _validate_linked_rows(_load_jsonl(patchruns, optional=True), experiment_id, known_runs, "patchruns")
    return ExperimentLedger(experiment_id, root, tuple(runs), tuple(all_attempts), specs, manifest_rows, patchrun_rows)


def nearest_rank(values: Iterable[float], percentile: float) -> float | None:
    """Return the exact nearest-rank percentile, with explicit empty semantics.

    Percentiles are inclusive: p=0 selects the first ordered value, p=100
    selects the last, and ties remain ties.  A one-value input returns that
    value for every valid percentile.  Empty input returns ``None``.
    """

    if isinstance(percentile, bool) or not isinstance(percentile, (int, float)) or not 0 <= percentile <= 100:
        raise ValueError("percentile must be between 0 and 100")
    ordered = sorted(values)
    if not ordered:
        return None
    rank = max(1, math.ceil(float(percentile) / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def _rate(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "n": numerator,
        "d": denominator,
        "rate": None if denominator == 0 else numerator / denominator,
    }


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _latest_attempts(ledger: ExperimentLedger) -> dict[str, dict[str, Any]]:
    run_by_id = {run.run_id: run for run in ledger.runs}
    latest: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
    for row in ledger.attempts:
        run = run_by_id[row["run_id"]]
        timestamp = _parse_time(row["timestamp"], "attempt timestamp").timestamp()
        key = (run.start.timestamp(), run.ordinal, row["attempt"], timestamp)
        request_id = row["request_id"]
        previous = latest.get(request_id)
        if previous is None or key > previous[0]:
            latest[request_id] = (key, dict(row))
    return {request_id: row for request_id, (_key, row) in latest.items()}


def _record_key(
    row: Mapping[str, Any],
    run_by_id: Mapping[str, RunEvidence],
    index: int,
) -> tuple[Any, ...]:
    timestamp = row.get("timestamp")
    parsed = 0.0 if timestamp is None else _parse_time(timestamp, "linked timestamp").timestamp()
    run = run_by_id.get(row.get("run_id"))
    return (
        run.start.timestamp() if run is not None else -1.0,
        run.ordinal if run is not None else -1,
        parsed,
        index,
    )


def _canonical_manifest_key(row: Mapping[str, Any]) -> str | None:
    key = row.get("manifest_key")
    downstream_key = row.get("downstream_manifest_key")
    if key is not None and downstream_key is not None and key != downstream_key:
        raise LedgerError("manifest has inconsistent manifest_key/downstream_manifest_key")
    if key is not None and not isinstance(key, str):
        raise LedgerError("manifest_key must be a string or null")
    if downstream_key is not None and not isinstance(downstream_key, str):
        raise LedgerError("downstream_manifest_key must be a string or null")
    return key if key is not None else downstream_key


def _validate_manifest_identity(rows: Sequence[Mapping[str, Any]]) -> None:
    by_key: dict[str, str] = {}
    for row in rows:
        key = _canonical_manifest_key(row)
        request_id = row.get("request_id")
        if key is None or request_id is None:
            continue
        previous = by_key.get(key)
        if previous is not None and previous != request_id:
            raise LedgerError(f"ambiguous manifest key {key!r} refers to multiple request_id values")
        by_key[key] = request_id


def _latest_records(
    rows: Sequence[Mapping[str, Any]],
    ledger: ExperimentLedger,
    *,
    label: str,
) -> dict[str, dict[str, Any]]:
    run_by_id = {run.run_id: run for run in ledger.runs}
    result: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
    for index, row in enumerate(rows):
        request_id = row.get("request_id")
        if request_id is None:
            continue
        key = _record_key(row, run_by_id, index)
        if request_id not in result or key > result[request_id][0]:
            result[request_id] = (key, dict(row))
    return {request_id: row for request_id, (_key, row) in result.items()}


def _latest_manifest(ledger: ExperimentLedger) -> dict[str, dict[str, Any]]:
    _validate_manifest_identity(ledger.manifest)
    return _latest_records(ledger.manifest, ledger, label="manifest")


def _latest_specs(ledger: ExperimentLedger) -> dict[str, dict[str, Any]]:
    return _latest_records(ledger.specs, ledger, label="spec")


def _artifact_indexes(
    manifest: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Mapping[str, Any]]]:
    by_key: dict[str, Mapping[str, Any]] = {}
    by_path: dict[str, Mapping[str, Any]] = {}
    for row in manifest.values():
        request_id = row.get("request_id")
        key = _canonical_manifest_key(row)
        if key is not None:
            previous = by_key.get(key)
            if previous is not None and previous.get("request_id") != request_id:
                raise LedgerError(f"ambiguous manifest key {key!r} refers to multiple request_id values")
            by_key[key] = row
        patch_path = row.get("patch_path")
        if patch_path is None:
            continue
        if not isinstance(patch_path, str) or not patch_path:
            raise LedgerError("manifest patch_path must be a non-empty string or null")
        previous = by_path.get(patch_path)
        if previous is not None and previous.get("request_id") != request_id:
            raise LedgerError(f"ambiguous patch_path {patch_path!r} refers to multiple request_id values")
        by_path[patch_path] = row
    return by_key, by_path


def _artifact_links(
    ledger: ExperimentLedger,
    latest: Mapping[str, Mapping[str, Any]],
    manifest: Mapping[str, Mapping[str, Any]],
    specs: Mapping[str, Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    by_key, _by_path = _artifact_indexes(manifest)
    expected_path = f"miner/out/inference/{ledger.experiment_id}/patches/manifest.jsonl"
    links: dict[str, Mapping[str, Any]] = {}
    for request_id, attempt in latest.items():
        family = attempt.get("family")
        owner = specs.get(request_id) if family == "spec" else manifest.get(request_id)
        downstream_path = attempt.get("downstream_manifest_path")
        downstream_key = attempt.get("downstream_manifest_key")
        if downstream_path is not None or downstream_key is not None:
            if family == "spec":
                raise LedgerError(f"spec request {request_id} has a downstream manifest link")
            if not isinstance(downstream_path, str) or downstream_path != expected_path:
                raise LedgerError(f"request {request_id} has an inconsistent downstream_manifest_path")
            if not isinstance(downstream_key, str) or not downstream_key:
                raise LedgerError(f"request {request_id} has an incomplete downstream manifest identity")
            keyed = by_key.get(downstream_key)
            if keyed is None:
                raise LedgerError(f"request {request_id} references unknown downstream manifest key {downstream_key!r}")
            if keyed.get("request_id") != request_id:
                raise LedgerError(f"request {request_id} downstream manifest key has inconsistent request identity")
            owner = keyed
        if owner is not None:
            owner_request = owner.get("request_id")
            if owner_request != request_id:
                raise LedgerError(f"request {request_id} is linked to an inconsistent artifact request_id")
            owner_family = owner.get("family")
            if family != "spec" and owner_family not in (None, family):
                raise LedgerError(f"request {request_id} artifact family is inconsistent")
        links[request_id] = owner or {}
    return links


def _execution_by_request(
    ledger: ExperimentLedger,
    manifest: Mapping[str, Mapping[str, Any]],
) -> dict[str, list[str]]:
    _by_key, by_path = _artifact_indexes(manifest)
    run_by_id = {run.run_id: run for run in ledger.runs}
    latest_by_path: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
    latest_by_request: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
    result: dict[str, list[str]] = {}
    for index, row in enumerate(ledger.patchruns):
        patch_path = row.get("patch_path")
        request_id = row.get("request_id")
        verdict = row.get("verdict", row.get("status", row.get("outcome")))
        if not isinstance(verdict, str) or not verdict:
            if patch_path is not None or request_id is not None:
                raise LedgerError(f"patchrun row {index + 1} has no explicit verdict")
            continue
        owner = by_path.get(patch_path) if isinstance(patch_path, str) else None
        if owner is None and isinstance(request_id, str):
            owner = manifest.get(request_id)
        if owner is None:
            continue
        if isinstance(patch_path, str) and owner.get("patch_path") != patch_path:
            raise LedgerError("patchrun patch_path disagrees with request identity")
        owner_request = owner.get("request_id")
        if request_id is not None and request_id != owner_request:
            raise LedgerError("patchrun request_id disagrees with canonical patch_path owner")
        if not isinstance(owner_request, str):
            raise LedgerError("linked manifest patch has no request_id")
        key = _record_key(row, run_by_id, index)
        identity_key = patch_path if isinstance(patch_path, str) else owner_request
        target = latest_by_path if isinstance(patch_path, str) else latest_by_request
        previous = target.get(identity_key)
        if previous is None or key > previous[0]:
            normalized = dict(row)
            normalized["_normalized_verdict"] = verdict
            target[identity_key] = (key, normalized)
    for patch_path, (_key, row) in latest_by_path.items():
        owner = by_path[patch_path]
        result.setdefault(owner["request_id"], []).append(row["_normalized_verdict"])
    for request_id, (_key, row) in latest_by_request.items():
        result.setdefault(request_id, []).append(row["_normalized_verdict"])
    return result


def _is_excluded(row: Mapping[str, Any]) -> bool:
    outcome = row.get("outcome")
    failure = row.get("failure")
    return outcome in {"apparatus", "error"} or failure in {"apparatus", "error"}


def _schema_valid(row: Mapping[str, Any]) -> bool:
    if row.get("validation_ok") is True:
        return True
    return row.get("outcome") == "completed" and row.get("validation_reason") in (None, "")


def _effective_patch_status(
    row: Mapping[str, Any], experiment_root: Path,
) -> tuple[str | None, bool]:
    """Return the stored reason and whether the linked patch is non-empty."""
    reason = row.get("validation_reason")
    patch_path = row.get("patch_path")
    if not isinstance(patch_path, str) or not patch_path:
        return reason, False

    path = Path(patch_path)
    if not path.is_absolute():
        direct = experiment_root / path
        if direct.exists():
            path = direct
        else:
            canonical = f"miner/out/inference/{experiment_root.name}/patches/"
            normalized = patch_path.replace("\\", "/")
            if normalized.startswith(canonical):
                path = experiment_root / "patches" / normalized[len(canonical):]
            else:
                path = direct
    try:
        if not path.is_file():
            return reason, False
        if path.stat().st_size == 0:
            return "no_change", False
    except OSError:
        return reason, False
    return reason, True


def _family_rows(
    latest: Mapping[str, Mapping[str, Any]],
    artifacts: Mapping[str, Mapping[str, Any]],
    family: str,
) -> list[dict[str, Any]]:
    rows = []
    for request_id, attempt in latest.items():
        if attempt.get("family") != family:
            continue
        rows.append(
            {
                "request_id": request_id,
                "attempt": attempt,
                "artifact": artifacts.get(request_id, {}),
            }
        )
    return rows


def _format_quality(
    rows: Sequence[Mapping[str, Any]],
    family: str,
    execution: Mapping[str, list[str]],
    experiment_root: Path,
) -> dict[str, Any]:
    def attempt(row: Mapping[str, Any]) -> Mapping[str, Any]:
        return row["attempt"]

    def artifact(row: Mapping[str, Any]) -> Mapping[str, Any]:
        return row["artifact"]

    def patch_status(row: Mapping[str, Any]) -> tuple[str | None, bool]:
        return _effective_patch_status(artifact(row), experiment_root)

    eligible = [
        row
        for row in rows
        if not _is_excluded(attempt(row)) and not _is_excluded(artifact(row))
    ]
    schema_rows = [row for row in eligible if _schema_valid(attempt(row))]
    result: dict[str, Any] = {
        "attempted": len(rows),
        "format": _rate(len(schema_rows), len(eligible)),
        "invalid": _rate(
            sum(
                1
                for row in eligible
                if attempt(row).get("outcome") == "invalid"
                or attempt(row).get("failure") == "invalid"
                or artifact(row).get("failure") == "invalid"
            ),
            len(eligible),
        ),
        "usable": _rate(0, len(schema_rows)),
    }
    if family == "spec":
        unclear = [row for row in schema_rows if artifact(row).get("unclear") is True]
        leaked = [
            row
            for row in schema_rows
            if artifact(row).get("leaked") is True
            or artifact(row).get("symbols_leaked") not in (None, [], ())
        ]
        usable = [
            row
            for row in schema_rows
            if artifact(row).get("failure") is None
            and isinstance(artifact(row).get("spec"), str)
            and bool(artifact(row)["spec"].strip())
            and artifact(row).get("unclear") is False
            and artifact(row).get("leaked") is False
            and artifact(row).get("symbols_leaked") in (None, [], ())
        ]
        result.update({"unclear": _rate(len(unclear), len(schema_rows)), "leak": _rate(len(leaked), len(schema_rows)), "usable": _rate(len(usable), len(schema_rows))})
        return result
    syntax = [row for row in schema_rows if patch_status(row)[0] == "syntax_error"]
    splice = [row for row in schema_rows if patch_status(row)[0] == "splice_error"]
    drift = [row for row in schema_rows if patch_status(row)[0] == "drift_guard"]
    no_change = [row for row in schema_rows if patch_status(row)[0] == "no_change"]
    patches = [row for row in schema_rows if patch_status(row)[1]]
    result.update(
        {
            "syntax": _rate(len(syntax), len(schema_rows)),
            "splice": _rate(len(splice), len(schema_rows)),
            "drift": _rate(len(drift), len(schema_rows)),
            "no_change": _rate(len(no_change), len(schema_rows)),
            "patch_yield": _rate(len(patches), len(schema_rows)),
            "usable": _rate(len(patches), len(schema_rows)),
        }
    )
    if family == "alternate":
        divergent = [
            row
            for row in patches
            if artifact(row).get("divergent") is True
            or artifact(row).get("divergence") in (True, "divergent")
        ]
        result["divergence"] = _rate(len(divergent), len(patches))
    quality_keys = ("syntax", "splice", "drift", "no_change", "patch_yield", "usable")
    result["quality"] = {key: result[key] for key in quality_keys if key in result}
    verdicts: list[str] = []
    for row in rows:
        verdicts.extend(execution.get(row["request_id"], []))
    measured = [verdict for verdict in verdicts if verdict not in {"error", "apparatus", "invalid", "unstable"}]
    result["execution"] = {
        "killed": _rate(sum(1 for verdict in measured if verdict == "killed"), len(measured)),
        "killed_regression": _rate(sum(1 for verdict in measured if verdict == "killed:regression"), len(measured)),
        "survived": _rate(sum(1 for verdict in measured if verdict == "survived"), len(measured)),
        "excluded": _rate(len(verdicts) - len(measured), len(verdicts)),
    }
    return result


def _telemetry(latest: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    fields = {
        "client_latency_ms": ("elapsed_ms",),
        "server_latency_ms": ("server_elapsed_ms", "server_latency_ms"),
        "queue_ms": ("queue_ms",),
        "client_ttft_ms": ("client_ttft_ms",),
        "server_ttft_ms": ("server_ttft_ms",),
        "decode_ms": ("decode_ms",),
        "tokens_per_second": ("tokens_per_second",),
        "prompt_tokens": ("prompt_tokens",),
        "reasoning_tokens": ("reasoning_tokens",),
        "completion_tokens": ("completion_tokens",),
        "total_tokens": ("total_tokens",),
        "content_tokens": ("content_tokens",),
        "unassigned_tokens": ("unassigned_tokens",),
        "reasoning_chars": ("reasoning_chars",),
        "reasoning_bytes": ("reasoning_bytes",),
        "content_chars": ("content_chars",),
        "content_bytes": ("content_bytes",),
    }
    result = {}
    total = len(latest)
    for name, aliases in fields.items():
        values = []
        for row in latest.values():
            value = next((_numeric(row.get(alias)) for alias in aliases if _numeric(row.get(alias)) is not None), None)
            if value is not None:
                values.append(value)
        result[name] = {
            "p50": nearest_rank(values, 50),
            "p95": nearest_rank(values, 95),
            "measured": len(values),
            "total": total,
            "numerator": len(values),
            "denominator": total,
        }
    statuses = {"exact": 0, "ambiguous": 0, "unavailable": 0}
    measured = 0
    for row in latest.values():
        status = row.get("token_accounting_status")
        if status in statuses:
            statuses[status] += 1
            measured += 1
    total = len(latest)
    result["accounting_status"] = {
        status: _rate(count, total) for status, count in statuses.items()
    }
    result["accounting_status"]["measured"] = measured
    result["accounting_status"]["total"] = total
    return result


def _interval_union(runs: Sequence[RunEvidence], *, warm_only: bool = False) -> tuple[float | None, float | None]:
    intervals = []
    prices = []
    considered = [run for run in runs if not (warm_only and run.data.get("warm_run") is False)]
    if any(run.end is None or run.price is None for run in considered):
        return None, None
    for run in considered:
        intervals.append((run.start.timestamp(), run.end.timestamp()))
        prices.append(run.price)
    if not intervals:
        return None, None
    intervals.sort()
    merged: list[list[float]] = []
    for start, end in intervals:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    seconds = sum(end - start for start, end in merged)
    if not prices or any(price != prices[0] for price in prices):
        return seconds, None
    return seconds, seconds / 3600.0 * prices[0]


def _cold_cost(runs: Sequence[RunEvidence]) -> float | None:
    total = 0.0
    measured = False
    for run in runs:
        cold = run.data.get("cold_start")
        if isinstance(cold, Mapping):
            start = cold.get("started_at", cold.get("start"))
            end = cold.get("ended_at", cold.get("end"))
            if start is not None and end is not None and run.price is not None:
                total += max(0.0, (_parse_time(end, "cold_start.end") - _parse_time(start, "cold_start.start")).total_seconds()) / 3600 * run.price
                measured = True
        elif isinstance(run.data.get("cold_start_seconds"), (int, float)) and run.price is not None:
            total += max(0.0, float(run.data["cold_start_seconds"])) / 3600 * run.price
            measured = True
    return total if measured else None


def _cost_measure(
    numerator: Any,
    denominator: int,
    value: Any,
    *,
    numerator_name: str,
    denominator_name: str,
    value_name: str,
) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": value,
        numerator_name: numerator,
        denominator_name: denominator,
        value_name: value,
    }


def _cost(ledger: ExperimentLedger, completed: int, schema_valid: int, usable: int) -> dict[str, Any]:
    run_costs = [
        None if run.end is None or run.price is None else (run.end - run.start).total_seconds() / 3600.0 * run.price
        for run in ledger.runs
    ]
    seconds, operational = _interval_union(ledger.runs)
    warm_seconds, warm_cost = _interval_union(ledger.runs, warm_only=True)
    cold_denominator = sum(
        1
        for run in ledger.runs
        if isinstance(run.data.get("cold_start"), Mapping)
        or isinstance(run.data.get("cold_start_seconds"), (int, float))
    )
    def per(denominator: int) -> float | None:
        return None if operational is None or denominator == 0 else operational / denominator
    cold_cost = _cold_cost(ledger.runs)
    run_denominator = len(ledger.runs)
    return {
        "run_costs_usd": run_costs,
        "operational_wall_seconds": seconds,
        "operational_wall_cost_usd": operational,
        "warm_run_wall_seconds": warm_seconds,
        "warm_run_cost_usd": warm_cost,
        "cold_start_cost_usd": cold_cost,
        "completed_denominator": completed,
        "schema_valid_denominator": schema_valid,
        "usable_denominator": usable,
        "per_completed_usd": per(completed),
        "per_schema_valid_usd": per(schema_valid),
        "per_usable_usd": per(usable),
        "operational_wall": {
            "seconds": _cost_measure(
                seconds,
                run_denominator,
                seconds,
                numerator_name="numerator_seconds",
                denominator_name="denominator_runs",
                value_name="value_seconds",
            ),
            "usd": _cost_measure(
                operational,
                run_denominator,
                operational,
                numerator_name="numerator_usd",
                denominator_name="denominator_runs",
                value_name="value_usd",
            ),
        },
        "warm_run": {
            "seconds": _cost_measure(
                warm_seconds,
                run_denominator,
                warm_seconds,
                numerator_name="numerator_seconds",
                denominator_name="denominator_runs",
                value_name="value_seconds",
            ),
            "usd": _cost_measure(
                warm_cost,
                run_denominator,
                warm_cost,
                numerator_name="numerator_usd",
                denominator_name="denominator_runs",
                value_name="value_usd",
            ),
        },
        "cold_start": {
            "usd": _cost_measure(
                cold_cost,
                cold_denominator,
                cold_cost,
                numerator_name="numerator_usd",
                denominator_name="denominator_intervals",
                value_name="value_usd",
            ),
        },
        "per_completed": {
            "numerator_usd": operational,
            "denominator_requests": completed,
            "value_usd": per(completed),
            "numerator": operational,
            "denominator": completed,
            "value": per(completed),
        },
        "per_schema_valid": {
            "numerator_usd": operational,
            "denominator_requests": schema_valid,
            "value_usd": per(schema_valid),
            "numerator": operational,
            "denominator": schema_valid,
            "value": per(schema_valid),
        },
        "per_usable": {
            "numerator_usd": operational,
            "denominator_requests": usable,
            "value_usd": per(usable),
            "numerator": operational,
            "denominator": usable,
            "value": per(usable),
        },
    }


def summarize(ledger: ExperimentLedger) -> dict[str, Any]:
    latest = _latest_attempts(ledger)
    manifest = _latest_manifest(ledger)
    specs = _latest_specs(ledger)
    artifacts = _artifact_links(ledger, latest, manifest, specs)
    execution = _execution_by_request(ledger, manifest)
    logical_rows = list(latest.values())
    completed = sum(1 for row in logical_rows if row.get("outcome") == "completed")
    schema_valid = sum(1 for row in logical_rows if _schema_valid(row))
    families = {
        family: _format_quality(
            _family_rows(latest, artifacts, family), family, execution, ledger.root
        )
        for family in ("spec", "semantic", "alternate")
    }
    usable = sum(value["usable"]["n"] for value in families.values())
    retry = sum(1 for row in ledger.attempts if isinstance(row.get("retry_count"), int) and row["retry_count"] > 0)
    errors = sum(1 for row in ledger.attempts if row.get("outcome") == "error" or row.get("failure") == "error")
    apparatus = sum(1 for row in ledger.attempts if row.get("outcome") == "apparatus" or row.get("failure") == "apparatus")
    output_limit = sum(1 for row in ledger.attempts if row.get("inference_reason") == "output_limit" or row.get("finish_reason") == "length")
    report = {
        "schema_version": 1,
        "experiment_id": ledger.experiment_id,
        "attempts": len(ledger.attempts),
        "logical_requests": len(logical_rows),
        "logical_outcomes": {request_id: row.get("outcome") for request_id, row in sorted(latest.items())},
        "completed": _rate(completed, len(logical_rows)),
        "schema_valid": _rate(schema_valid, len(logical_rows)),
        "usable_outputs": _rate(usable, len(logical_rows)),
        "spec_records": len(ledger.specs),
        "manifest_records": len(ledger.manifest),
        "patchrun_records": len(ledger.patchruns),
        "families": families,
        "reliability": {
            "retry": _rate(retry, len(ledger.attempts)),
            "error": _rate(errors, len(ledger.attempts)),
            "apparatus": _rate(apparatus, len(ledger.attempts)),
            "output_limit": _rate(output_limit, len(ledger.attempts)),
        },
        "telemetry": _telemetry(latest),
    }
    report["cost"] = _cost(ledger, completed, schema_valid, usable)
    return report


def _rate_text(value: Mapping[str, Any]) -> str:
    n, d = value.get("n", 0), value.get("d", 0)
    rate = value.get("rate")
    return f"{n}/{d} ({'null' if rate is None else f'{rate * 100:.1f}%'})"


def _money(value: Any) -> str:
    return "null" if value is None else f"${value:.6f}"


def render(report: Mapping[str, Any]) -> str:
    out = ["# Qwen experiment report", "", f"experiment: {report['experiment_id']}", f"attempts: {report['attempts']}", f"logical requests: {report['logical_requests']}"]
    out.extend(
        [
            f"completed: {_rate_text(report['completed'])}",
            f"schema-valid: {_rate_text(report['schema_valid'])}",
            f"usable: {_rate_text(report['usable_outputs'])}",
            "",
        ]
    )
    for family in ("spec", "semantic", "alternate"):
        metrics = report["families"][family]
        out.append(f"## {family}")
        out.append(f"{family} format: {_rate_text(metrics['format'])}")
        if family == "spec":
            out.append(f"spec unclear: {_rate_text(metrics['unclear'])}")
            out.append(f"spec leak: {_rate_text(metrics['leak'])}")
        else:
            for name in ("syntax", "splice", "drift", "no_change") if family == "semantic" else ("syntax", "no_change", "divergence"):
                if name in metrics:
                    out.append(f"{family} {name}: {_rate_text(metrics[name])}")
            out.append(f"{family} patch yield: {_rate_text(metrics['patch_yield'])}")
            execution = metrics["execution"]
            for verdict in ("killed", "killed_regression", "survived"):
                out.append(f"{family} execution {verdict}: {_rate_text(execution[verdict])}")
        out.append(f"{family} usable: {_rate_text(metrics['usable'])}")
        out.append("")
    out.append("## reliability")
    for name in ("retry", "error", "apparatus", "output_limit"):
        out.append(f"{name}: {_rate_text(report['reliability'][name])}")
    out.append("")
    out.append("## telemetry")
    for name, metrics in report["telemetry"].items():
        if name == "accounting_status":
            for status in ("exact", "ambiguous", "unavailable"):
                out.append(
                    f"accounting_status {status}: {_rate_text(metrics[status])} "
                    f"({metrics['measured']}/{metrics['total']} measured)"
                )
            continue
        out.append(
            f"{name} p50: {'null' if metrics['p50'] is None else metrics['p50']} "
            f"({metrics['measured']}/{metrics['total']} measured) ["
            f"numerator={metrics['numerator']} / denominator={metrics['denominator']}]"
        )
        out.append(
            f"{name} p95: {'null' if metrics['p95'] is None else metrics['p95']} "
            f"({metrics['measured']}/{metrics['total']} measured) ["
            f"numerator={metrics['numerator']} / denominator={metrics['denominator']}]"
        )
    out.append("")
    cost = report["cost"]
    out.extend(
        [
            "## cost",
            f"operational wall: {_money(cost['operational_wall_cost_usd'])} "
            f"({'null' if cost['operational_wall_seconds'] is None else cost['operational_wall_seconds']} seconds; "
            f"numerator_seconds={cost['operational_wall']['seconds']['numerator']} / "
            f"denominator_runs={cost['operational_wall']['seconds']['denominator']})",
            f"warm-run cost: {_money(cost['warm_run_cost_usd'])} "
            f"(numerator_usd={cost['warm_run']['usd']['numerator']} / "
            f"denominator_runs={cost['warm_run']['usd']['denominator']})",
            f"cold-start cost: {_money(cost['cold_start_cost_usd'])} "
            f"(numerator_usd={cost['cold_start']['usd']['numerator']} / "
            f"denominator_intervals={cost['cold_start']['usd']['denominator']})",
            f"cost/completed: {_money(cost['per_completed_usd'])} (cost/{cost['completed_denominator']}) ["
            f"numerator_usd={cost['per_completed']['numerator_usd']} / "
            f"denominator_requests={cost['per_completed']['denominator_requests']}]",
            f"cost/schema-valid: {_money(cost['per_schema_valid_usd'])} (cost/{cost['schema_valid_denominator']}) ["
            f"numerator_usd={cost['per_schema_valid']['numerator_usd']} / "
            f"denominator_requests={cost['per_schema_valid']['denominator_requests']}]",
            f"cost/usable: {_money(cost['per_usable_usd'])} (cost/{cost['usable_denominator']}) ["
            f"numerator_usd={cost['per_usable']['numerator_usd']} / "
            f"denominator_requests={cost['per_usable']['denominator_requests']}]",
        ]
    )
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Report one Qwen experiment")
    parser.add_argument("experiment_root", type=Path)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--patchruns", type=Path, default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = summarize(load_experiment(args.experiment_root, manifest_path=args.manifest, patchruns_path=args.patchruns))
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    else:
        print(render(report))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "ExperimentLedger",
    "LedgerError",
    "RunEvidence",
    "build_parser",
    "load_experiment",
    "main",
    "nearest_rank",
    "render",
    "summarize",
]
