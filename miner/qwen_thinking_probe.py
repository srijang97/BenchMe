"""Bounded, serial Qwen thinking calibration and paired smoke probes.

This module is deliberately separate from :mod:`generate`. It persists only
probe evidence, never calls ``run_generation``, and never creates production
specifications, patches, or manifests.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import inspect
import json
import os
from pathlib import Path
import stat
from typing import Any, Callable, Iterable, Mapping, Sequence

try:
    from . import experiment, generate, inference, qwen, qwen_probe, splice, validate_response
except ImportError:  # pragma: no cover - supports ``python miner/...py`` imports
    import experiment  # type: ignore
    import generate  # type: ignore
    import inference  # type: ignore
    import qwen  # type: ignore
    import qwen_probe  # type: ignore
    import splice  # type: ignore
    import validate_response  # type: ignore


PANEL_SCHEMA_VERSION = 1
DIAGNOSTIC_PROFILE_ORDER = (
    "thinking-xhigh-baseline-v2",
    "thinking-xhigh-selfcheck-v2",
    "thinking-medium-baseline-v2",
    "thinking-medium-selfcheck-v2",
)
DIAGNOSTIC_FAMILIES = qwen_probe.FAMILIES
PAIRED_ARM_ORDER = ("thinking", "nonthinking")
INSTANCE_PRICE_USD_PER_HOUR = 2.29
MAX_OUTPUT_TOKENS = qwen_probe.DEFAULT_MAX_OUTPUT_TOKENS
MAX_MODEL_LENGTH = qwen_probe.DEFAULT_MAX_MODEL_LENGTH
FAMILY_SCHEMA_KIND = {"spec": "spec", "semantic": "mutant", "alternate": "alternate"}
TIE_HIERARCHY = (
    "more substantive, contract-conforming outputs",
    "fewer no_change, line-gutter, diff-marker, fence, or header-contract failures",
    "xhigh over medium when quality evidence ties",
    "baseline over self-check when all earlier evidence ties",
)
QUALITY_SOURCE_KEYS = ("capsules", "validated", "alternate")
SOURCE_FILE_HASHES = {
    "capsules": "2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e",
    "validated": "3a65a47c0529dc2ec8e85a1346d63121b24f81f1df7a2b7f92dac15bbd4a30db",
    "alternate": "d9245fc585449b8dd47433efad8da3906b445feeb7c1906f95b5a0b53a1b7ac7",
}
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
APPROVED_RECIPE_HASHES = dict(getattr(qwen_probe, "EXPECTED_RECIPE_SET_HASHES", {}))
APPROVED_RECIPE_PATHS = {
    "thinking-xhigh-baseline-v2": "qwen3.8-27b-bf16-thinking-xhigh-v2.json",
    "thinking-xhigh-selfcheck-v2": "qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json",
    "thinking-medium-baseline-v2": "qwen3.8-27b-bf16-thinking-medium-v2.json",
    "thinking-medium-selfcheck-v2": "qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json",
    "nonthinking-v2": "qwen3.8-27b-bf16-nonthinking-v2.json",
}


class ImmutableSelectionError(ValueError):
    """A frozen selection exists or the requested profile is not eligible."""


class ImmutableReservationError(ValueError):
    """A Task 7 output root or reservation already exists."""


@dataclass(frozen=True)
class ProbeReservation:
    """The single transaction root exclusively owned by one probe invocation."""

    root_path: Path
    output_root: Path
    experiment_id: str


@dataclass
class _ProbeStore:
    """Task-7-only append-only store with no production generation folders."""

    experiment_id: str
    run_id: str
    experiment_dir: Path
    run_dir: Path
    run_json_path: Path
    calls_path: Path
    raw_dir: Path
    _persisted: dict[str, list[dict[str, Any]]]

    @property
    def experiment_root(self) -> Path:
        return self.experiment_dir

    def new_request_id(self) -> str:
        return experiment.new_request_id()

    def append_attempts(self, attempts: Iterable[Mapping[str, object]]) -> int:
        return experiment.append_attempts(self.calls_path, attempts)

    def store_raw(self, value: str | bytes) -> str:
        data = value.encode("utf-8") if isinstance(value, str) else value
        digest = hashlib.sha256(data).hexdigest()
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        target = self.raw_dir / f"{digest}.txt"
        try:
            with open(target, "xb") as handle:
                handle.write(data)
                handle.flush()
        except FileExistsError:
            if target.read_bytes() != data:
                raise ValueError(f"Task 7 raw artifact collision: {target}")
        return target.as_posix()

    def persist_provider_attempt(self, call: "ProbeCall", attempt: Mapping[str, Any]) -> dict[str, Any]:
        row = _canonical_attempt_row(
            self,
            call,
            attempt,
            ordinal=len(self._persisted.get(call.request_id, ())) + 1,
        )
        self.append_attempts([row])
        self._persisted.setdefault(call.request_id, []).append(row)
        return row


def _audit_transaction_path(
    root: Path | str,
    path: Path | str,
    *,
    kind: str,
    label: str,
) -> Path:
    """Audit one path component-by-component under the bounded threat model.

    This intentionally defends against accidental symlinks, junctions, and
    stray local writers. It does not attempt handle-based race closure against
    a malicious process that owns the checkout or running code.
    """

    root_path = Path(os.path.abspath(os.fspath(root)))
    target = Path(os.path.abspath(os.fspath(path)))
    try:
        relative = target.relative_to(root_path)
    except ValueError as exc:
        raise ImmutableSelectionError(f"{label} is outside its transaction root") from exc

    components = [root_path]
    cursor = root_path
    for part in relative.parts:
        cursor = cursor / part
        components.append(cursor)
    for index, component in enumerate(components):
        try:
            metadata = os.lstat(component)
        except OSError as exc:
            raise ImmutableSelectionError(f"{label} component is missing: {component}") from exc
        if stat.S_ISLNK(metadata.st_mode) or (
            os.name == "nt"
            and bool(getattr(metadata, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)
        ):
            raise ImmutableSelectionError(f"{label} component is a symlink or reparse point: {component}")
        is_final = index == len(components) - 1
        if not is_final and not stat.S_ISDIR(metadata.st_mode):
            raise ImmutableSelectionError(f"{label} component is not a directory: {component}")
        if is_final:
            if kind == "file" and not stat.S_ISREG(metadata.st_mode):
                raise ImmutableSelectionError(f"{label} is not a regular file: {component}")
            if kind == "dir" and not stat.S_ISDIR(metadata.st_mode):
                raise ImmutableSelectionError(f"{label} is not a directory: {component}")
            if kind not in {"file", "dir"}:
                raise ValueError(f"unknown audited path kind: {kind}")
    return target


def _audit_exact_tree(root: Path | str, *, expected_files: Iterable[Path | str], label: str) -> tuple[Path, ...]:
    """Require an exact regular-file tree and audit every component."""

    root_path = _audit_transaction_path(root, root, kind="dir", label=label)
    expected = {Path(value).as_posix().lstrip("./") for value in expected_files}
    if any(not value or Path(value).is_absolute() or ".." in Path(value).parts for value in expected):
        raise ImmutableSelectionError(f"{label} manifest contains an invalid relative path")
    expected_dirs = {"."}
    for value in expected:
        cursor = Path(value).parent
        while str(cursor) not in {"", "."}:
            expected_dirs.add(cursor.as_posix())
            cursor = cursor.parent
    for directory in sorted(expected_dirs):
        _audit_transaction_path(root_path, root_path / directory, kind="dir", label=f"{label} directory")
    for value in sorted(expected):
        _audit_transaction_path(root_path, root_path / value, kind="file", label=f"{label} artifact")

    actual_files: set[str] = set()
    actual_dirs: set[str] = {"."}

    def visit(directory: Path, relative: Path) -> None:
        try:
            entries = tuple(os.scandir(directory))
        except OSError as exc:
            raise ImmutableSelectionError(f"{label} directory cannot be read: {directory}") from exc
        for entry in entries:
            child_relative = relative / entry.name
            child = root_path / child_relative
            metadata = os.lstat(child)
            if stat.S_ISLNK(metadata.st_mode) or (
                os.name == "nt"
                and bool(getattr(metadata, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)
            ):
                raise ImmutableSelectionError(f"{label} component is a symlink or reparse point: {child}")
            if stat.S_ISDIR(metadata.st_mode):
                actual_dirs.add(child_relative.as_posix())
                visit(child, child_relative)
            elif stat.S_ISREG(metadata.st_mode):
                actual_files.add(child_relative.as_posix())
            else:
                raise ImmutableSelectionError(f"{label} contains a non-regular entry: {child}")

    visit(root_path, Path("."))
    if actual_files != expected or actual_dirs != expected_dirs:
        extra = sorted((actual_files | actual_dirs) - (expected | expected_dirs))
        missing = sorted((expected | expected_dirs) - (actual_files | actual_dirs))
        detail = extra[0] if extra else missing[0] if missing else label
        raise ImmutableSelectionError(f"{label} exact allowlist mismatch: {detail}")
    return tuple(root_path / value for value in sorted(expected))


def _reserve_outputs(
    *,
    output_root: Path | str | None,
    probe: str,
    identity: str,
    experiment_id: str | None = None,
) -> ProbeReservation:
    """Atomically create the one retained transaction root before providers."""

    base = (Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT).resolve()
    base.mkdir(parents=True, exist_ok=True)
    transaction_id = experiment.validate_experiment_id(experiment_id or identity)
    root = base / transaction_id
    try:
        root.mkdir(parents=False, exist_ok=False)
    except FileExistsError as exc:
        raise ImmutableReservationError(f"Task 7 transaction root already exists: {root}") from exc
    return ProbeReservation(root, base, transaction_id)


@dataclass(frozen=True)
class ProbeCall:
    """In-memory call contract passed to fake providers and workers."""

    arm: str
    profile_id: str
    recipe: Any
    panel_item: qwen_probe.PanelItem
    index: int
    request_id: str
    seed: int
    schema: Mapping[str, Any]
    schema_sha256: str
    calls_path: Path
    panel_path: Path
    wire: Mapping[str, Any]

    @property
    def family(self) -> str:
        return self.panel_item.family

    @property
    def slot(self) -> str:
        return self.panel_item.slot

    @property
    def repetition(self) -> int:
        return self.panel_item.repetition

    @property
    def prompt(self) -> str:
        return self.panel_item.prompt

    @property
    def prompt_sha256(self) -> str:
        return self.panel_item.prompt_sha256

    @property
    def capsule_sha(self) -> str:
        return self.panel_item.capsule_sha


def _value(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _latest_value(value: Any, name: str, default: Any = None) -> Any:
    direct = _value(value, name)
    if direct is not None:
        return direct
    attempts = _value(value, "attempts") or ()
    if isinstance(attempts, Mapping):
        attempts = (attempts,)
    for attempt in reversed(tuple(attempts)):
        if isinstance(attempt, Mapping) and attempt.get(name) is not None:
            return attempt[name]
    return default


def _utc_value(clock: Callable[[], Any] | None = None) -> str:
    value = clock() if clock is not None else datetime.now(timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def _canonical_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")


_ATTEMPT_FIELDS = (
    "http_status",
    "finish_reason",
    "channel_classification",
    "final_content_empty",
    "validation_ok",
    "validation_reason",
    "outcome",
    "failure",
    "inference_reason",
    "server_request_id",
    "http_request_id",
    "reasoning_text",
    "reasoning_content",
    "reasoning_content_compatibility",
    "queue_ms",
    "server_ttft_ms",
    "client_ttft_ms",
    "decode_ms",
    "mean_itl_ms",
    "tokens_per_second",
    "server_batch_size",
    "elapsed_ms",
    "prompt_tokens",
    "reasoning_tokens",
    "completion_tokens",
    "total_tokens",
    "content_tokens",
    "unassigned_tokens",
    "token_accounting_status",
    "reasoning_chars",
    "reasoning_bytes",
    "content_chars",
    "content_bytes",
    "reasoning_token_ids",
    "content_token_ids",
    "unassigned_token_ids",
)


def _attempt_digest(row: Mapping[str, Any]) -> str:
    payload = dict(row)
    payload.pop("attempt_digest_sha256", None)
    return hashlib.sha256(_canonical_bytes(payload)).hexdigest()


def _canonical_attempt_row(
    store: Any,
    call: "ProbeCall",
    attempt: Mapping[str, Any],
    *,
    ordinal: int,
    result: Any = None,
) -> dict[str, Any]:
    """Create the one authenticated attempt shape used by ledger and result."""

    row = dict(attempt)
    raw = row.get("raw_response_text", _result_text(result) if result is not None else "")
    if not isinstance(raw, str):
        raw = str(raw)
    raw_path = row.get("raw_path") or store.store_raw(raw)
    for name in _ATTEMPT_FIELDS:
        if name not in row:
            if name == "final_content_empty":
                row[name] = not bool(raw)
            elif name == "content_chars":
                row[name] = len(raw)
            elif name == "content_bytes":
                row[name] = len(raw.encode("utf-8"))
            elif name == "token_accounting_status" and result is not None:
                row[name] = _telemetry_value(result, "accounting_status") or _telemetry_value(result, name)
            elif result is not None:
                row[name] = _telemetry_value(result, name)
            else:
                row[name] = None
    row.update(
        {
            "schema_version": row.get("schema_version", 1),
            "experiment_id": store.experiment_id,
            "run_id": store.run_id,
            "request_id": call.request_id,
            "attempt": row.get("attempt", ordinal),
            "retry_count": row.get("retry_count", ordinal - 1),
            "timestamp": row.get("timestamp") or _utc_value(),
            "prompt_sha256": call.prompt_sha256,
            "schema_sha256": call.schema_sha256,
            "recipe_hash": call.recipe.recipe_hash,
            "recipe_profile": call.profile_id,
            "profile_id": call.profile_id,
            "requested_jobs": 1,
            "arm": call.arm,
            "family": call.family,
            "slot": call.slot,
            "repetition": call.repetition,
            "capsule_sha": call.capsule_sha,
            "sample_index": call.panel_item.sample_index,
            "source": call.panel_item.source,
            "provenance": call.panel_item.provenance,
            "seed": call.seed,
            "raw_response_text": raw,
            "raw_response_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "raw_path": raw_path,
            "final_output_path": row.get("final_output_path"),
            "final_output_sha256": row.get("final_output_sha256"),
            "downstream_manifest_path": row.get("downstream_manifest_path"),
            "downstream_manifest_key": row.get("downstream_manifest_key"),
        }
    )
    elapsed_value = row.get("elapsed_ms")
    row["warm_cost_usd"] = (
        row.get("warm_cost_usd")
        if "warm_cost_usd" in row
        else None
        if not isinstance(elapsed_value, (int, float))
        else float(elapsed_value) / 3_600_000.0 * INSTANCE_PRICE_USD_PER_HOUR
    )
    if row.get("outcome") is None:
        row["outcome"] = "completed" if row.get("validation_ok") is not False else "invalid"
    row["attempt_digest_sha256"] = _attempt_digest(row)
    return row


def _write_exclusive(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "xb") as handle:
            handle.write(data)
            handle.flush()
    except FileExistsError:
        raise ImmutableReservationError(f"immutable Task 7 artifact already exists: {path}")
    return path


def _stage_artifact_files(root: Path, probe: str, *, include_status: bool) -> tuple[Path, ...]:
    if probe == "selection":
        required = [root / "selection.json"]
        raw_dirs: tuple[Path, ...] = ()
    elif probe == "tripwire":
        required = [
            root / "panel.json",
            root / "comparison-comparison.json",
            root / "comparison-comparison.md",
            root / "run.json",
            root / "calls.jsonl",
        ]
        raw_dirs = (root / "raw",)
    elif probe == "diagnostic":
        required = [root / "panel.json", root / "comparison-comparison.json", root / "comparison-comparison.md"]
        raw_dirs = tuple(root / "profiles" / profile / "raw" for profile in DIAGNOSTIC_PROFILE_ORDER)
        required.extend(
            path
            for profile in DIAGNOSTIC_PROFILE_ORDER
            for path in (root / "profiles" / profile / "run.json", root / "profiles" / profile / "calls.jsonl")
        )
    elif probe == "paired":
        required = [root / "comparison-comparison.json", root / "comparison-comparison.md"]
        raw_dirs = tuple(root / arm / "raw" for arm in PAIRED_ARM_ORDER)
        required.extend(
            path
            for arm in PAIRED_ARM_ORDER
            for path in (root / arm / "panel.json", root / arm / "run.json", root / arm / "calls.jsonl")
        )
    else:
        raise ImmutableSelectionError(f"unknown Task 7 transaction stage: {probe}")
    expected = list(required)
    for raw_dir in raw_dirs:
        _audit_transaction_path(root, raw_dir, kind="dir", label=f"{probe} raw directory")
    calls_paths = [path for path in required if path.name == "calls.jsonl"]
    for calls_path in calls_paths:
        try:
            rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
        except (OSError, UnicodeError, ValueError) as exc:
            raise ImmutableSelectionError(f"{probe} calls ledger is not strict JSONL: {calls_path}") from exc
        for row in rows:
            if not isinstance(row, Mapping):
                raise ImmutableSelectionError(f"{probe} calls ledger row is not an object: {calls_path}")
            digest = row.get("raw_response_sha256")
            if not isinstance(digest, str) or len(digest) != 64:
                raise ImmutableSelectionError(f"{probe} calls ledger raw identity is invalid: {calls_path}")
            expected.append(calls_path.parent / "raw" / f"{digest}.txt")
    _audit_exact_tree(
        root,
        expected_files=[path.relative_to(root) for path in expected] + ([Path("status.json")] if include_status else []),
        label=f"{probe} transaction",
    )
    return tuple(sorted(set(expected), key=lambda path: path.as_posix()))


def _artifact_manifest(root: Path, probe: str) -> list[dict[str, str]]:
    files = _stage_artifact_files(root, probe, include_status=False)
    return [
        {"path": path.as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for path in files
    ]


def _validate_terminal_manifest(
    root: Path,
    probe: str,
    status: Mapping[str, Any],
    *,
    expected_experiment_id: str,
    expected_call_count: int | None = None,
) -> None:
    required = {"schema_version", "status", "probe", "experiment_id", "call_count", "artifacts"}
    if probe == "selection":
        required |= {"diagnostic_path", "diagnostic_sha256"}
    if set(status) != required:
        raise ImmutableSelectionError(f"{probe} terminal status schema is not exact")
    if (
        status.get("schema_version") != 2
        or status.get("status") != "completed"
        or status.get("probe") != probe
        or status.get("experiment_id") != expected_experiment_id
    ):
        raise ImmutableSelectionError(f"{probe} terminal status identity is invalid")
    if expected_call_count is not None and status.get("call_count") != expected_call_count:
        raise ImmutableSelectionError(f"{probe} terminal status call count is invalid")
    artifacts = status.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ImmutableSelectionError(f"{probe} terminal status artifacts are missing")
    published: dict[Path, str] = {}
    for artifact in artifacts:
        if not isinstance(artifact, Mapping) or set(artifact) != {"path", "sha256"}:
            raise ImmutableSelectionError(f"{probe} terminal artifact record schema is invalid")
        path = Path(artifact["path"])
        digest = artifact["sha256"]
        if path in published:
            raise ImmutableSelectionError(f"{probe} terminal artifact path is duplicated: {path}")
        if not isinstance(digest, str) or len(digest) != 64 or digest.lower() != digest:
            raise ImmutableSelectionError(f"{probe} terminal artifact digest is invalid: {path}")
        _audit_transaction_path(root, path, kind="file", label=f"{probe} published artifact")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ImmutableSelectionError(f"{probe} terminal artifact digest mismatch: {path}")
        published[path] = digest
    actual = set(_stage_artifact_files(root, probe, include_status=True))
    if actual != set(published):
        raise ImmutableSelectionError(f"{probe} terminal artifact allowlist does not match the exact tree")
    _audit_exact_tree(
        root,
        expected_files=[path.relative_to(root) for path in published] + [Path("status.json")],
        label=f"{probe} terminal tree",
    )
    _audit_transaction_path(root, root / "status.json", kind="file", label=f"{probe} status")
    if probe == "selection":
        diagnostic_path = Path(status["diagnostic_path"])
        if hashlib.sha256(diagnostic_path.read_bytes()).hexdigest() != status["diagnostic_sha256"]:
            raise ImmutableSelectionError("selection terminal diagnostic digest mismatch")


def _write_terminal_status(
    root: Path,
    *,
    probe: str,
    experiment_id: str,
    call_count: int,
    comparison_json: Path,
    comparison_markdown: Path,
) -> Path:
    """Write the terminal marker last; absence means the transaction failed."""

    status_path = root / "status.json"
    payload = {
        "schema_version": 2,
        "status": "completed",
        "probe": probe,
        "experiment_id": experiment_id,
        "call_count": call_count,
        "artifacts": _artifact_manifest(root, probe),
    }
    return _write_exclusive(status_path, _canonical_bytes(payload))


def _write_selection_status(
    root: Path,
    *,
    experiment_id: str,
    selection_path: Path,
    diagnostic_path: Path,
) -> Path:
    artifacts = _artifact_manifest(root, "selection")
    payload = {
        "schema_version": 2,
        "status": "completed",
        "probe": "selection",
        "experiment_id": experiment_id,
        "call_count": 0,
        "artifacts": artifacts,
        "diagnostic_path": diagnostic_path.as_posix(),
        "diagnostic_sha256": hashlib.sha256(diagnostic_path.read_bytes()).hexdigest(),
    }
    return _write_exclusive(root / "status.json", _canonical_bytes(payload))


def select_diagnostic_panel(
    payloads: Iterable[qwen_probe.PromptPayload | Mapping[str, Any]],
) -> tuple[qwen_probe.PanelItem, ...]:
    selected = qwen_probe.select_extremes(payloads)
    return tuple(
        qwen_probe.PanelItem(selected[family]["lower_median"], "lower_median", 1)
        for family in DIAGNOSTIC_FAMILIES
    )


def select_paired_panel(
    payloads: Iterable[qwen_probe.PromptPayload | Mapping[str, Any]],
) -> tuple[qwen_probe.PanelItem, ...]:
    selected = qwen_probe.select_extremes(payloads)
    return tuple(
        qwen_probe.PanelItem(selected[family][slot], slot, 1)
        for family in DIAGNOSTIC_FAMILIES
        for slot in qwen_probe.SLOTS
    )


def persist_probe_panel(path: Path | str, panel: Iterable[qwen_probe.PanelItem]) -> Path:
    path = Path(path)
    records = [qwen_probe._panel_record(item) for item in panel]
    panel_sha256 = hashlib.sha256(
        json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    _write_exclusive(path, _canonical_bytes({"schema_version": PANEL_SCHEMA_VERSION, "panel": records, "panel_sha256": panel_sha256}))
    return path


def _recipe_wire(recipe: Any, prompt: str, schema: Mapping[str, Any], seed: int) -> dict[str, Any]:
    sampling = recipe.sampling
    wire: dict[str, Any] = {
        "messages": qwen.recipe_messages(recipe, prompt),
        "schema_sha256": inference.canonical_sha256(schema),
        "seed": seed,
        "temperature": sampling["temperature"],
        "top_p": sampling["top_p"],
        "top_k": sampling["top_k"],
        "min_p": sampling["min_p"],
        "presence_penalty": sampling["presence_penalty"],
        "repetition_penalty": sampling["repetition_penalty"],
        "max_tokens": sampling["max_tokens"],
        "chat_template_kwargs": {"enable_thinking": sampling["enable_thinking"]},
    }
    if recipe.schema_version == 2:
        wire["chat_template_kwargs"]["preserve_thinking"] = recipe.prompt["preserve_thinking"]
        wire["return_token_ids"] = recipe.server["return_token_ids"]
    if sampling["reasoning_effort"] is not None:
        wire["reasoning_effort"] = sampling["reasoning_effort"]
    return wire


def _new_call(
    *,
    arm: str,
    profile_id: str,
    recipe: Any,
    item: qwen_probe.PanelItem,
    index: int,
    store: experiment.RunStore,
    panel_path: Path,
) -> ProbeCall:
    schema = validate_response.json_schema_for(item.family)
    seed = experiment.pilot_seed(item.prompt_sha256, item.sample_index)
    return ProbeCall(
        arm=arm,
        profile_id=profile_id,
        recipe=recipe,
        panel_item=item,
        index=index,
        request_id=store.new_request_id(),
        seed=seed,
        schema=schema,
        schema_sha256=inference.canonical_sha256(schema),
        calls_path=store.calls_path,
        panel_path=panel_path,
        wire=_recipe_wire(recipe, item.prompt, schema, seed),
    )


def _invoke(provider: Any, call: ProbeCall, store: _ProbeStore) -> tuple[Any, list[dict[str, Any]]]:
    if callable(provider) and not hasattr(provider, "complete"):
        return provider(call), []
    persisted: list[dict[str, Any]] = []
    callback = None
    try:
        parameters = inspect.signature(provider.complete).parameters
    except (TypeError, ValueError):
        parameters = {}
    if "attempt_callback" in parameters:
        callback = lambda attempt: persisted.append(store.persist_provider_attempt(call, attempt))
    kwargs = dict(
        family=FAMILY_SCHEMA_KIND[call.family],
        experiment_id=store.experiment_id,
        run_id=store.run_id,
        request_id=call.request_id,
        prompt_sha256=call.prompt_sha256,
        schema_sha256=call.schema_sha256,
        capsule_sha=call.capsule_sha,
        angle=None,
        requested_concurrency=1,
    )
    if callback is not None:
        kwargs["attempt_callback"] = callback
    return provider.complete(
        call.prompt,
        call.schema,
        call.seed,
        **kwargs,
    ), persisted


def _result_text(result: Any) -> str:
    text = _value(result, "text", "")
    return text if isinstance(text, str) else ""


def _channel(result: Any, text: str) -> str:
    explicit = _latest_value(result, "channel_classification")
    if isinstance(explicit, str) and explicit:
        return explicit
    reasoning = _latest_value(result, "reasoning_text", "")
    has_reasoning = isinstance(reasoning, str) and bool(reasoning)
    if has_reasoning and text:
        return "reasoning_and_content"
    if has_reasoning:
        return "reasoning_only"
    if text:
        return "content_only"
    return "empty"


def _strict_json_result(text: str, family: str) -> tuple[bool, str | None, Any]:
    if not isinstance(text, str) or not text.strip():
        return False, "unparseable:empty response", None

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        data = json.loads(
            text.strip(),
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"non-finite JSON: {value}")),
        )
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        return False, f"unparseable:{str(exc)[:200]}", None
    if not isinstance(data, dict):
        return False, f"wrong_type:top level is {type(data).__name__}", None
    expected = {
        "spec": {"spec": str, "unclear": bool},
        "semantic": {
            "region": str,
            "why_wrong": str,
            "distinguishing_input": str,
            "confidence": str,
        },
        "alternate": {"full_file": str, "approach": str, "confidence": str},
    }[family]
    if set(data) != set(expected):
        return False, "schema_invalid:exact object keys required", None
    for key, kind in expected.items():
        value = data[key]
        if kind is bool:
            if type(value) is not bool:
                return False, f"schema_invalid:{key} must be boolean", None
        elif not isinstance(value, str):
            return False, f"schema_invalid:{key} must be string", None
        elif not value.strip() and not (family == "alternate" and key == "approach"):
            return False, f"schema_invalid:{key} must be non-empty", None
    if family in {"semantic", "alternate"} and data["confidence"] not in {"high", "medium", "low"}:
        return False, "schema_invalid:confidence enum", None
    return True, None, data


def _structural_gate(result: Any, family: str) -> tuple[bool, list[str], str]:
    reasons: list[str] = []
    http_status = _latest_value(result, "http_status")
    if http_status != 200:
        reasons.append("http_status_not_200" if http_status is not None else "http_status_missing")
    finish_reason = _latest_value(result, "finish_reason")
    if finish_reason != "stop":
        reasons.append("finish_reason_not_stop")
    text = _result_text(result)
    if not text:
        reasons.append("empty_final_content")
    channel = _channel(result, text)
    if channel not in {"content_only", "reasoning_and_content"}:
        reasons.append(f"channel_{channel}")
    if text:
        valid_json, validation_reason, _parsed = _strict_json_result(text, family)
        if not valid_json:
            reasons.append(validation_reason or "schema_invalid")
    if _value(result, "validation_ok") is False:
        reasons.append("schema_invalid")
    failure = _value(result, "failure")
    if failure in {"error", "apparatus"} and "http_status_not_200" not in reasons:
        reasons.append(f"provider_failure:{failure}")
    return not reasons, reasons, channel


def _numeric(result: Any, name: str) -> Any:
    value = _telemetry_value(result, name)
    return value


def _telemetry_value(result: Any, name: str) -> Any:
    value = _latest_value(result, name)
    if value is not None:
        return value
    usage = _value(result, "usage")
    if isinstance(usage, Mapping):
        return usage.get(name)
    if usage is not None:
        value = getattr(usage, name, None)
        if value is not None:
            return value
    timing = _value(result, "timing")
    if isinstance(timing, Mapping):
        return timing.get(name)
    if timing is not None:
        value = getattr(timing, name, None)
        if value is not None:
            return value
    return None


def _final_path(store: experiment.RunStore, text: str) -> str:
    # The immutable raw artifact is also the final-output artifact. Keeping one
    # content-addressed file avoids a second copy and preserves exact bytes.
    return store.store_raw(text)


def _persist_result(
    store: _ProbeStore,
    call: ProbeCall,
    result: Any,
    *,
    gate_ok: bool,
    failure_reasons: Sequence[str],
    channel: str,
    clock: Callable[[], Any] | None,
    already_persisted: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    text = _result_text(result)
    final_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    final_path = _final_path(store, text) if text else None
    attempt_rows = tuple(already_persisted) or (_value(result, "attempts") or ())
    if isinstance(attempt_rows, Mapping):
        attempt_rows = (attempt_rows,)
    attempt_rows = tuple(row for row in attempt_rows if isinstance(row, Mapping))
    if not attempt_rows:
        attempt_rows = ({},)
    persisted_paths: list[str] = []
    normalized_attempts: list[dict[str, Any]] = []
    for index, attempt in enumerate(attempt_rows, 1):
        if already_persisted:
            row = dict(attempt)
        else:
            row = _canonical_attempt_row(
                store,
                call,
                attempt,
                ordinal=index,
                result=result,
            )
            store.append_attempts([row])
        normalized_attempts.append(row)
        persisted_paths.append(str(row["raw_path"]))
    final_attempt = normalized_attempts[-1]
    elapsed_values = [attempt.get("elapsed_ms") for attempt in normalized_attempts]
    elapsed_ms = sum(elapsed_values) if all(isinstance(value, (int, float)) for value in elapsed_values) else None
    if not normalized_attempts:
        elapsed_ms = _numeric(result, "elapsed_ms")
    warm_cost = None if elapsed_ms is None else float(elapsed_ms) / 3_600_000.0 * INSTANCE_PRICE_USD_PER_HOUR
    attempts_digest = hashlib.sha256(_canonical_bytes(normalized_attempts)).hexdigest()

    def final_value(name: str, default: Any = None) -> Any:
        return final_attempt[name] if name in final_attempt else _telemetry_value(result, name) if name in _ATTEMPT_FIELDS else _value(result, name, default)

    return {
        "arm": call.arm,
        "profile_id": call.profile_id,
        "family": call.family,
        "slot": call.slot,
        "repetition": call.repetition,
        "capsule_sha": call.capsule_sha,
        "sample_index": call.panel_item.sample_index,
        "source": call.panel_item.source,
        "provenance": call.panel_item.provenance,
        "prompt_sha256": call.prompt_sha256,
        "schema_sha256": call.schema_sha256,
        "recipe_hash": call.recipe.recipe_hash,
        "seed": call.seed,
        "request_id": call.request_id,
        "requested_jobs": 1,
        "http_status": final_value("http_status"),
        "finish_reason": final_value("finish_reason"),
        "outcome": final_attempt.get("outcome"),
        "failure": final_attempt.get("failure"),
        "inference_reason": final_attempt.get("inference_reason"),
        "schema_status": final_attempt.get("validation_ok"),
        "server_request_id": final_attempt.get("server_request_id"),
        "http_request_id": final_attempt.get("http_request_id"),
        "queue_ms": final_attempt.get("queue_ms"),
        "channel_classification": channel,
        "structural_pass": gate_ok,
        "failure_reasons": list(failure_reasons),
        "validation_ok": gate_ok,
        "final_output_sha256": final_sha if text else None,
        "final_output_path": final_path,
        "raw_path": persisted_paths[0],
        "calls_path": store.calls_path.as_posix(),
        "attempt_count": len(normalized_attempts),
        "attempts": normalized_attempts,
        "attempts_digest_sha256": attempts_digest,
        "prompt_tokens": final_value("prompt_tokens"),
        "reasoning_tokens": final_value("reasoning_tokens"),
        "completion_tokens": final_value("completion_tokens"),
        "total_tokens": final_value("total_tokens"),
        "content_tokens": final_value("content_tokens"),
        "unassigned_tokens": final_value("unassigned_tokens"),
        "token_accounting_status": final_value("token_accounting_status"),
        "reasoning_chars": final_value("reasoning_chars"),
        "reasoning_bytes": final_value("reasoning_bytes"),
        "content_chars": final_value("content_chars"),
        "content_bytes": final_value("content_bytes"),
        "client_ttft_ms": final_value("client_ttft_ms"),
        "server_ttft_ms": final_value("server_ttft_ms"),
        "decode_ms": final_value("decode_ms"),
        "mean_itl_ms": final_value("mean_itl_ms"),
        "tokens_per_second": final_value("tokens_per_second"),
        "elapsed_ms": elapsed_ms,
        "retry_count": final_attempt.get("retry_count", len(normalized_attempts) - 1),
        "warm_cost_usd": warm_cost,
        "final_output_text": text,
    }


def _run_call(
    store: _ProbeStore,
    call: ProbeCall,
    provider: Any,
    *,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    result, persisted_attempts = _invoke(provider, call, store)
    gate_ok, reasons, channel = _structural_gate(result, call.family)
    record = _persist_result(
        store,
        call,
        result,
        gate_ok=gate_ok,
        failure_reasons=reasons,
        channel=channel,
        clock=clock,
        already_persisted=persisted_attempts,
    )
    record["wire"] = dict(call.wire)
    return record


def _panel_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _start_store(
    experiment_id: str,
    recipe: Any,
    *,
    transaction_root: Path,
    store_root: Path | None = None,
    probe: str,
    profile_id: str,
    recipe_path: Path | str | None,
) -> _ProbeStore:
    root = Path(transaction_root)
    if not root.is_dir():
        raise ImmutableReservationError(f"Task 7 transaction root was not reserved: {root}")
    # The transaction root is the exclusive invocation identity.  The
    # existing attempt schema still requires a UUID run identifier, so keep a
    # schema-compatible in-root run id without creating another root.
    run_id = experiment.new_run_id()
    run_dir = root if store_root is None else Path(store_root)
    if run_dir != root:
        run_dir.mkdir(parents=True, exist_ok=True)
        if not run_dir.is_dir():
            raise ImmutableReservationError(f"Task 7 arm store is not a directory: {run_dir}")
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=False, exist_ok=False)
    run_json_path = run_dir / "run.json"
    calls_path = run_dir / "calls.jsonl"
    record = {
        "schema_version": 1,
        "probe": probe,
        "profile_id": profile_id,
        "experiment_id": experiment_id,
        "run_id": run_id,
        "output_root": str(root.parent),
        "recipe": {"name": str(recipe_path) if recipe_path is not None else None, "hash": recipe.recipe_hash},
        "model": dict(recipe.identity),
        "server": dict(recipe.server),
        "requested_jobs": 1,
        "instance_price_usd_per_hour": INSTANCE_PRICE_USD_PER_HOUR,
        "runtime_versions": {"engine": dict(recipe.engine)},
        "production_artifacts": False,
    }
    with open(run_json_path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
    with open(calls_path, "x", encoding="utf-8", newline="\n"):
        pass
    return _ProbeStore(experiment_id, run_id, root, run_dir, run_json_path, calls_path, raw_dir, {})


def _context_gate(
    panel: Iterable[qwen_probe.PanelItem],
    tokenizer: Any = None,
    tokenizer_count: Callable[[str], int] | None = None,
) -> None:
    if tokenizer is None and tokenizer_count is None:
        return
    qwen_probe.enforce_context_budget(
        (item.payload for item in panel),
        tokenizer=tokenizer if tokenizer is not None else tokenizer_count,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        server_max_model_length=MAX_MODEL_LENGTH,
    )


def _validate_diagnostic_recipes(recipes: Mapping[str, Any]) -> None:
    if tuple(recipes) != DIAGNOSTIC_PROFILE_ORDER:
        raise ValueError("diagnostic recipes must use the exact four-profile order")
    for profile in DIAGNOSTIC_PROFILE_ORDER:
        recipe = recipes[profile]
        if getattr(recipe, "schema_version", None) != 2:
            raise ValueError(f"recipe {profile} must be schema version 2")
        if getattr(recipe, "recipe_hash", None) != APPROVED_RECIPE_HASHES.get(profile):
            raise ValueError(f"recipe {profile} is not the approved Task 3 recipe entry")
        if "thinking_token_budget" in recipe.sampling or "thinking_token_budget" in recipe.prompt:
            raise ValueError("thinking_token_budget is not supported")


def _load_diagnostic_recipes(recipe_paths: Mapping[str, Path | str]) -> dict[str, Any]:
    if set(recipe_paths) != set(DIAGNOSTIC_PROFILE_ORDER) or tuple(recipe_paths) != DIAGNOSTIC_PROFILE_ORDER:
        raise ImmutableSelectionError("diagnostic recipe paths must use the exact four-profile order")
    recipe_root = Path(__file__).resolve().parent / "recipes"
    recipes: dict[str, Any] = {}
    for profile in DIAGNOSTIC_PROFILE_ORDER:
        path = Path(recipe_paths[profile])
        expected = recipe_root / APPROVED_RECIPE_PATHS[profile]
        if path.absolute() != expected.absolute():
            raise ImmutableSelectionError(f"diagnostic recipe path is not the approved Task 3 entry: {profile}")
        _audit_transaction_path(recipe_root.parents[1], path, kind="file", label=f"diagnostic recipe {profile}")
        recipe = inference.load_recipe(path)
        recipes[profile] = recipe
    _validate_diagnostic_recipes(recipes)
    return recipes


def _load_paired_recipes(recipe_paths: Mapping[str, Path | str], selection: Mapping[str, Any]) -> dict[str, Any]:
    if set(recipe_paths) != set(PAIRED_ARM_ORDER) or tuple(recipe_paths) != PAIRED_ARM_ORDER:
        raise ImmutableSelectionError("paired recipe paths must contain exact thinking and nonthinking entries")
    root = Path(__file__).resolve().parents[1]
    expected = {
        "thinking": Path(selection["recipe_path"]).absolute(),
        "nonthinking": (root / "miner" / "recipes" / APPROVED_RECIPE_PATHS["nonthinking-v2"]).absolute(),
    }
    recipes: dict[str, Any] = {}
    for arm in PAIRED_ARM_ORDER:
        path = Path(recipe_paths[arm])
        if path.absolute() != expected[arm]:
            raise ImmutableSelectionError(f"paired {arm} recipe path is not the authenticated Task 3 entry")
        _audit_transaction_path(root, path, kind="file", label=f"paired recipe {arm}")
        recipe = inference.load_recipe(path)
        if recipe.recipe_hash != _approved_recipe_set_identity()["recipe_hashes"][
            "nonthinking-v2" if arm == "nonthinking" else selection["profile_id"]
        ]:
            raise ImmutableSelectionError(f"paired {arm} recipe bytes are not the approved Task 3 entry")
        recipes[arm] = recipe
    return recipes


def _quality_flags(family: str, data: Any, context: Any = None) -> dict[str, Any]:
    flags: list[str] = []
    if not isinstance(data, Mapping):
        return {"flags": ["schema_invalid"], "substantive": False}
    if family == "spec":
        if data.get("unclear") is True:
            flags.append("unclear")
        if not str(data.get("spec", "")).strip():
            flags.append("empty_field")
    elif family == "semantic":
        returned = data.get("region", "")
        if not isinstance(returned, str) or not returned.strip():
            flags.append("empty_field")
        if context is not None and isinstance(returned, str):
            try:
                spliced = splice.splice_all(context.sources_parent, context.regions_by_path, returned)
                for path, new_source in spliced.items():
                    old_source = context.sources_parent[path]
                    diff = generate.make_unified_diff(old_source, new_source, path)
                    if not diff and "no_change" not in flags:
                        flags.append("no_change")
                    if not generate.check_syntax(new_source):
                        flags.append("syntax_error")
                    if not generate.check_drift(old_source, new_source, context.regions_by_path[path]):
                        flags.append("drift_guard")
            except splice.SpliceError:
                flags.append("splice_error")
    else:
        returned = data.get("full_file", "")
        if not isinstance(returned, str) or not returned.strip():
            flags.append("empty_field")
        if context is not None and isinstance(returned, str) and context.mutable_paths:
            path = context.mutable_paths[0]
            old_source = context.sources_parent[path]
            diff = generate.make_unified_diff(old_source, returned, path)
            if not diff:
                flags.append("no_change")
            if not generate.check_syntax(returned):
                flags.append("syntax_error")
            if not generate.check_drift(old_source, returned, context.regions_by_path[path]):
                flags.append("drift_guard")
    visible_fields = []
    for key in ("spec", "region", "full_file", "why_wrong", "distinguishing_input", "approach"):
        value = data.get(key)
        if isinstance(value, str):
            visible_fields.append(value)
    visible_text = "\n".join(visible_fields)
    if "```" in visible_text and "fence" not in flags:
        flags.append("fence")
    if any(splice.GUTTER.match(line) for line in visible_text.splitlines()):
        flags.append("line_gutter")
    if any(
        line.startswith(("--- ", "+++ ", "@@ ", "diff --git "))
        for line in visible_text.splitlines()
    ) and "diff_marker" not in flags:
        flags.append("diff_marker")
    return {"flags": flags, "substantive": not flags}


def prepare_quality_contexts(capsules: Any, validated_records: Any, frozen_source: Any) -> Mapping[tuple[str, str], Any]:
    contexts: dict[tuple[str, str], Any] = {}
    for family in DIAGNOSTIC_FAMILIES:
        for context in generate._prepare_qwen_contexts(capsules, validated_records, frozen_source, family):
            contexts[(family, context.sha)] = context
    return contexts


def _serialize_quality_contexts(contexts: Mapping[tuple[str, str], Any] | None) -> dict[str, Any]:
    """Persist only the frozen, pure inputs used by the quality helpers."""

    serialized: dict[str, Any] = {}
    for (family, capsule_sha), context in sorted((contexts or {}).items()):
        regions_by_path = {}
        for path, entries in getattr(context, "regions_by_path", {}).items():
            regions_by_path[path] = [
                [int(entry.start), int(entry.end), str(entry.kind), str(entry.name)]
                for entry in entries
            ]
        serialized[f"{family}:{capsule_sha}"] = {
            "family": family,
            "capsule_sha": capsule_sha,
            "sources_parent": dict(getattr(context, "sources_parent", {})),
            "regions_by_path": regions_by_path,
            "mutable_paths": list(getattr(context, "mutable_paths", ())),
        }
    return serialized


def _approved_quality_source_paths() -> dict[str, Path]:
    repo_root = Path(__file__).resolve().parents[1]
    return {
        "capsules": Path(qwen_probe.PILOT_CAPSULES_PATH).resolve(),
        "validated": Path(generate.record.VALIDATED).resolve(),
        "alternate": (repo_root / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json").resolve(),
    }


def _quality_source_manifest(source_paths: Mapping[str, Path | str] | None) -> dict[str, Any]:
    if source_paths is None or set(source_paths) != set(QUALITY_SOURCE_KEYS):
        raise ImmutableSelectionError("committed source paths must contain capsules, validated, and alternate")
    approved = _approved_quality_source_paths()
    manifest: dict[str, Any] = {}
    for key in QUALITY_SOURCE_KEYS:
        path = Path(source_paths[key])
        if path.absolute() != approved[key].absolute():
            raise ImmutableSelectionError(f"quality source path is not the committed frozen {key} source")
        _audit_transaction_path(approved[key].parents[1], path, kind="file", label=f"quality source {key}")
        actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual_hash != SOURCE_FILE_HASHES[key]:
            raise ImmutableSelectionError(f"quality source hash mismatch for committed {key}: {actual_hash}")
        manifest[key] = {
            "path": approved[key].as_posix(),
            "sha256": actual_hash,
        }
    alternate_document = _read_json_artifact(Path(manifest["alternate"]["path"]))
    if alternate_document.get("source_sha256") != manifest["capsules"]["sha256"]:
        raise ImmutableSelectionError("alternate source provenance does not name the committed pilot bytes")
    return manifest


def _source_paths_from_manifest(manifest: Mapping[str, Any]) -> dict[str, Path]:
    if not isinstance(manifest, Mapping) or set(manifest) != set(QUALITY_SOURCE_KEYS):
        raise ImmutableSelectionError("committed source manifest is not exact")
    paths: dict[str, Path] = {}
    for key in QUALITY_SOURCE_KEYS:
        record = manifest.get(key)
        if not isinstance(record, Mapping) or set(record) != {"path", "sha256"}:
            raise ImmutableSelectionError(f"committed source manifest record is invalid: {key}")
        paths[key] = Path(record["path"])
    # Re-run the path and byte boundary, including the committed static digest.
    checked = _quality_source_manifest(paths)
    if checked != dict(manifest):
        raise ImmutableSelectionError("committed source manifest provenance changed")
    return paths


def _contexts_from_source_paths(source_paths: Mapping[str, Path | str]) -> Mapping[tuple[str, str], Any]:
    manifest = _quality_source_manifest(source_paths)
    paths = _source_paths_from_manifest(manifest)
    try:
        capsules = generate.load_pilot_capsules(paths["capsules"])
        validated_records = generate.record.read_all(paths["validated"])
        frozen_source = generate._load_frozen_alternate_source(paths["alternate"])
        contexts = prepare_quality_contexts(capsules, validated_records, frozen_source)
    except (OSError, UnicodeError, ValueError, KeyError) as exc:
        raise ImmutableSelectionError(
            f"cannot prepare quality contexts from committed sources: {exc}"
        ) from exc
    if not contexts:
        raise ImmutableSelectionError("committed quality context derivation is empty")
    return contexts


def _derive_committed_payloads(source_paths: Mapping[str, Path | str]) -> tuple[qwen_probe.PromptPayload, ...]:
    manifest = _quality_source_manifest(source_paths)
    paths = _source_paths_from_manifest(manifest)
    try:
        from . import qwen_tokenizer_counts
    except ImportError:  # pragma: no cover
        import qwen_tokenizer_counts  # type: ignore
    try:
        # qwen_tokenizer_counts is the reviewed canonical prompt selector. Its
        # validated input is the committed path already authenticated above.
        payloads = qwen_tokenizer_counts.derive_eligible_payloads(paths["capsules"], paths["alternate"])
        validated = generate.record.read_all(paths["validated"])
    except (OSError, UnicodeError, ValueError, KeyError) as exc:
        raise ImmutableSelectionError("cannot derive eligible payloads from committed sources") from exc
    if not payloads or not validated:
        raise ImmutableSelectionError("committed source manifest or eligible payloads are empty")
    return tuple(payloads)


def _rebuild_quality_contexts(diagnostic: Mapping[str, Any]) -> Mapping[tuple[str, str], Any]:
    sources = diagnostic.get("source_manifest", diagnostic.get("quality_sources"))
    if not isinstance(sources, Mapping):
        raise ImmutableSelectionError("diagnostic committed quality sources are missing")
    paths = _source_paths_from_manifest(sources)
    contexts = _contexts_from_source_paths(paths)
    try:
        capsules = generate.load_pilot_capsules(paths["capsules"])
    except (OSError, UnicodeError, ValueError, KeyError) as exc:
        raise ImmutableSelectionError("cannot reload committed pilot capsules") from exc
    _panel_path, panel = _validate_panel_for_diagnostic(diagnostic)
    capsule_shas = {capsule.get("sha") for capsule in capsules if isinstance(capsule, Mapping)}
    for panel_row in panel:
        if panel_row.get("source") != qwen_probe.PILOT_SOURCE_LABEL:
            raise ImmutableSelectionError("diagnostic panel source provenance is not the committed pilot")
        if panel_row.get("capsule_sha") not in capsule_shas:
            raise ImmutableSelectionError(
                f"diagnostic panel capsule is not in committed source provenance: {panel_row.get('capsule_sha')}"
            )
        for family in DIAGNOSTIC_FAMILIES:
            if (family, panel_row.get("capsule_sha")) not in contexts:
                raise ImmutableSelectionError(
                    f"committed quality context is missing: {family}/{panel_row.get('capsule_sha')}"
                )
    return contexts


def _markdown_record(row: Mapping[str, Any]) -> list[str]:
    if row.get("structural_pass"):
        answer = row.get("final_output_text", "")
        final_display = f"final=`{answer}`"
    else:
        final_display = "final=`[REJECTED: structural gate; see raw artifact]`"
    quality = row.get("quality", {})
    lines = [
        f"- `{row['family']}/{row['slot']}`: structural=`{row['structural_pass']}`, outcome=`{row['outcome']}`, failure=`{row['failure']}`, inference_reason=`{row['inference_reason']}`, HTTP=`{row['http_status']}`, schema=`{row['schema_status']}`, channel=`{row['channel_classification']}`, finish=`{row['finish_reason']}`, request=`{row['http_request_id']}`, server=`{row['server_request_id']}`, final_output_sha256=`{row['final_output_sha256']}`, final_output_path=`{row['final_output_path']}`, raw_path=`{row['raw_path']}`, {final_display}",
        f"  - quality_flags=`{quality.get('flags', [])}`, substantive=`{quality.get('substantive')}`, tokens total=`{row['total_tokens']}`, reasoning=`{row['reasoning_tokens']}`, content=`{row['content_tokens']}`, unassigned=`{row['unassigned_tokens']}`, accounting=`{row['token_accounting_status']}`, queue=`{row['queue_ms']}`, client_TTFT=`{row['client_ttft_ms']}`, server_TTFT=`{row['server_ttft_ms']}`, decode=`{row['decode_ms']}`, mean_ITL=`{row['mean_itl_ms']}`, throughput=`{row['tokens_per_second']}`, latency=`{row['elapsed_ms']}`, retry_count=`{row['retry_count']}`, attempts=`{row['attempt_count']}`, warm_cost=`{row['warm_cost_usd']}`",
    ]
    for attempt in row.get("attempts", ()):
        lines.append(
            f"  - attempt=`{attempt.get('attempt')}` retry=`{attempt.get('retry_count')}` outcome=`{attempt.get('outcome')}` failure=`{attempt.get('failure')}` inference_reason=`{attempt.get('inference_reason')}` HTTP=`{attempt.get('http_status')}` finish=`{attempt.get('finish_reason')}` schema=`{attempt.get('validation_ok')}` channel=`{attempt.get('channel_classification')}` queue=`{attempt.get('queue_ms')}` client_TTFT=`{attempt.get('client_ttft_ms')}` server_TTFT=`{attempt.get('server_ttft_ms')}` decode=`{attempt.get('decode_ms')}` mean_ITL=`{attempt.get('mean_itl_ms')}` throughput=`{attempt.get('tokens_per_second')}` latency=`{attempt.get('elapsed_ms')}` cost=`{attempt.get('warm_cost_usd')}` request=`{attempt.get('http_request_id')}` server=`{attempt.get('server_request_id')}` total_tokens=`{attempt.get('total_tokens')}` reasoning_tokens=`{attempt.get('reasoning_tokens')}` content_tokens=`{attempt.get('content_tokens')}` unassigned_tokens=`{attempt.get('unassigned_tokens')}` accounting=`{attempt.get('token_accounting_status')}` raw_sha256=`{attempt.get('raw_response_sha256')}` raw_path=`{attempt.get('raw_path')}`"
        )
    return lines


def _comparison_markdown(comparison: Mapping[str, Any]) -> str:
    lines = [
        "# Qwen thinking calibration comparison",
        "",
        f"- Calls: `{comparison.get('call_count')}`",
        f"- Jobs: `{comparison.get('jobs', 1)}`",
        f"- Warm cost rate: `${INSTANCE_PRICE_USD_PER_HOUR:.2f}/hour`",
        "- Reasoning is excluded from all displayed final answers.",
        "",
    ]
    if "candidates" in comparison:
        lines.extend(["## Structural and quality results", ""])
        for profile in comparison.get("profile_order", ()):
            candidate = comparison["candidates"][profile]
            lines.extend([
                f"### {profile}",
                "",
                f"- Structural eligibility: `{candidate['eligible']}` ({candidate['structural_passes']}/3)",
                f"- Failure reasons: `{', '.join(candidate['failure_reasons']) or 'none'}`",
            ])
            for row in candidate["records"]:
                lines.extend(_markdown_record(row))
            lines.append("")
        lines.extend(["## Pre-registered tie hierarchy", ""])
        lines.extend(f"{index}. {rule}" for index, rule in enumerate(TIE_HIERARCHY, 1))
        lines.extend(["", "No composite ranking or winner is computed."])
    elif comparison.get("probe") == "tripwire":
        lines.extend(["## Tripwire", ""])
        lines.extend(_markdown_record(comparison["call"]))
    else:
        lines.extend(["## Paired arms", ""])
        for arm in comparison.get("arm_order", ()):
            arm_data = comparison["arms"][arm]
            lines.extend([
                f"### {arm}",
                "",
                f"- Structural eligibility: `{arm_data['eligible']}` ({arm_data['structural_passes']}/9)",
                f"- Failure reasons: `{', '.join(arm_data['failure_reasons']) or 'none'}`",
                "",
            ])
        lines.extend(["## Paired calls", ""])
        for pair in comparison.get("pairs", ()):
            lines.append(f"- Pair {pair['pair_index'] + 1} `{pair['family']}/{pair['slot']}`: `{pair['order']}`")
            for row in pair["records"]:
                lines.extend(_markdown_record(row))
        lines.extend(["", "No composite ranking or winner is computed."])
    return "\n".join(lines) + "\n"


def render_comparison(
    comparison: Mapping[str, Any],
    markdown_path: Path | str | None = None,
    json_path: Path | str | None = None,
    *,
    output_markdown: Path | str | None = None,
    output_json: Path | str | None = None,
) -> str:
    markdown = _comparison_markdown(comparison)
    markdown_target = output_markdown or markdown_path
    json_target = output_json or json_path
    if markdown_target is not None:
        _write_exclusive(Path(markdown_target), markdown.encode("utf-8"))
    if json_target is not None:
        _write_exclusive(Path(json_target), _canonical_bytes(comparison))
    return markdown


def _write_comparison(output_root: Path, name: str, comparison: Mapping[str, Any]) -> tuple[Path, Path, str]:
    json_path = output_root / f"{name}-comparison.json"
    markdown_path = output_root / f"{name}-comparison.md"
    _write_exclusive(json_path, _canonical_bytes(comparison))
    render_comparison(comparison, markdown_path)
    return json_path, markdown_path, hashlib.sha256(json_path.read_bytes()).hexdigest()


def _approved_recipe_set_identity() -> dict[str, Any]:
    if tuple(APPROVED_RECIPE_HASHES) != tuple(DIAGNOSTIC_PROFILE_ORDER) + ("nonthinking-v2",):
        raise ImmutableSelectionError("approved Task 3 recipe-set identity is unavailable")
    entries = [
        {"profile_id": profile, "recipe_sha256": APPROVED_RECIPE_HASHES[profile]}
        for profile in tuple(DIAGNOSTIC_PROFILE_ORDER) + ("nonthinking-v2",)
    ]
    return {
        "profile_order": [entry["profile_id"] for entry in entries],
        "recipe_hashes": {entry["profile_id"]: entry["recipe_sha256"] for entry in entries},
        "identity_sha256": inference.canonical_sha256(entries),
    }


def _read_json_artifact(path: Path) -> Mapping[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ImmutableSelectionError(f"cannot read immutable diagnostic artifact: {path}") from exc
    if not isinstance(value, Mapping):
        raise ImmutableSelectionError(f"diagnostic artifact must be an object: {path}")
    return value


def _require_sha(value: Any, name: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or value.lower() != value:
        raise ImmutableSelectionError(f"{name} must be a lowercase SHA-256")
    try:
        int(value, 16)
    except ValueError as exc:
        raise ImmutableSelectionError(f"{name} must be a lowercase SHA-256") from exc
    return value


def _validate_panel_for_diagnostic(diagnostic: Mapping[str, Any]) -> tuple[Path, tuple[Mapping[str, Any], ...]]:
    panel_path = Path(diagnostic.get("panel_path", ""))
    transaction_root = Path(diagnostic.get("experiment_root", ""))
    _audit_transaction_path(transaction_root, panel_path, kind="file", label="diagnostic panel")
    file_hash = hashlib.sha256(panel_path.read_bytes()).hexdigest()
    if file_hash != diagnostic.get("panel_sha256"):
        raise ImmutableSelectionError("diagnostic panel hash does not match the persisted panel")
    panel = _read_json_artifact(panel_path)
    records = panel.get("panel")
    if panel.get("schema_version") != PANEL_SCHEMA_VERSION or not isinstance(records, list):
        raise ImmutableSelectionError("diagnostic panel schema is invalid")
    expected_panel_hash = hashlib.sha256(
        json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if panel.get("panel_sha256") != expected_panel_hash:
        raise ImmutableSelectionError("diagnostic panel internal hash is invalid")
    expected_order = [(family, "lower_median", 1) for family in DIAGNOSTIC_FAMILIES]
    actual_order = [(row.get("family"), row.get("slot"), row.get("repetition")) for row in records]
    if actual_order != expected_order:
        raise ImmutableSelectionError("diagnostic panel identity/order is not exact")
    return panel_path, tuple(row for row in records if isinstance(row, Mapping))


def _require_canonical_panel(
    persisted: Sequence[Mapping[str, Any]],
    canonical: Iterable[qwen_probe.PanelItem],
    *,
    label: str,
) -> None:
    expected = tuple(qwen_probe._panel_record(item) for item in canonical)
    actual = tuple(dict(row) for row in persisted)
    if actual != expected:
        for index, (actual_row, expected_row) in enumerate(zip(actual, expected)):
            if actual_row != expected_row:
                raise ImmutableSelectionError(f"{label} persisted panel mismatch at record {index}")
        raise ImmutableSelectionError(f"{label} persisted panel population/order is not canonical")


def _verified_raw_response_text(
    attempt: Mapping[str, Any],
    *,
    expected_root: Path,
    expected_profile: str,
    record_label: str,
) -> str:
    raw_path = Path(attempt.get("raw_path", ""))
    raw_dir = expected_root / "profiles" / expected_profile / "raw"
    _audit_transaction_path(expected_root, raw_dir, kind="dir", label=f"diagnostic raw directory {record_label}")
    audited_path = _audit_transaction_path(
        expected_root,
        raw_path,
        kind="file",
        label=f"diagnostic raw artifact {record_label}",
    )
    if audited_path.parent != raw_dir.absolute():
        raise ImmutableSelectionError(f"diagnostic raw artifact is outside its exact profile directory: {record_label}")
    expected_hash = attempt.get("raw_response_sha256")
    if not isinstance(expected_hash, str) or len(expected_hash) != 64 or expected_hash.lower() != expected_hash:
        raise ImmutableSelectionError(f"diagnostic raw artifact hash is invalid: {record_label}")
    if audited_path.name != f"{expected_hash}.txt":
        raise ImmutableSelectionError(f"diagnostic raw artifact filename is not content-addressed: {record_label}")
    try:
        raw_bytes = audited_path.read_bytes()
        raw_text = raw_bytes.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise ImmutableSelectionError(f"diagnostic raw artifact cannot be decoded: {record_label}") from exc
    if hashlib.sha256(raw_bytes).hexdigest() != expected_hash:
        raise ImmutableSelectionError(f"diagnostic raw attempt hash mismatch: {record_label}")
    if attempt.get("raw_response_text") != raw_text:
        raise ImmutableSelectionError(f"diagnostic raw response text differs from raw artifact: {record_label}")
    return raw_text


def _reject_extra_raw_artifacts(raw_expectations: Mapping[Path, set[str]]) -> None:
    for raw_dir, expected_names in raw_expectations.items():
        _audit_transaction_path(raw_dir.parents[2], raw_dir, kind="dir", label="diagnostic raw directory")
        entries = tuple(os.scandir(raw_dir))
        actual_names = set()
        for entry in entries:
            _audit_transaction_path(raw_dir.parents[2], Path(entry.path), kind="file", label="diagnostic raw artifact")
            actual_names.add(entry.name)
        if actual_names != expected_names:
            extra = sorted(actual_names - expected_names)
            missing = sorted(expected_names - actual_names)
            detail = extra[0] if extra else missing[0] if missing else raw_dir.as_posix()
            raise ImmutableSelectionError(f"diagnostic extra raw artifact or missing raw artifact: {detail}")


def _validate_attempt_evidence(
    row: Mapping[str, Any],
    expected_experiment_id: str,
    *,
    expected_rows: Sequence[Mapping[str, Any]] | None = None,
    expected_root: Path | None = None,
) -> tuple[Mapping[str, Any], ...]:
    """Authenticate the complete calls ledger, never a filtered projection."""

    rows = tuple(expected_rows or (row,))
    request_ids = [item.get("request_id") for item in rows]
    if any(not isinstance(request_id, str) or not request_id for request_id in request_ids):
        raise ImmutableSelectionError("diagnostic call request identity is missing")
    if len(set(request_ids)) != len(request_ids):
        raise ImmutableSelectionError("diagnostic call request identity is duplicated")
    calls_paths = {Path(item.get("calls_path", "")) for item in rows}
    if len(calls_paths) != 1:
        raise ImmutableSelectionError("diagnostic call ledger path is inconsistent")
    calls_path = next(iter(calls_paths))
    if expected_root is not None and not calls_path.resolve().is_relative_to(expected_root.resolve()):
        raise ImmutableSelectionError("diagnostic calls ledger is outside its transaction root")
    if not calls_path.is_file():
        raise ImmutableSelectionError(f"diagnostic calls artifact is missing: {calls_path}")
    try:
        persisted = tuple(
            json.loads(line)
            for line in calls_path.read_text(encoding="utf-8").splitlines()
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise ImmutableSelectionError("diagnostic calls artifact is not strict JSONL") from exc
    expected: list[Mapping[str, Any]] = []
    raw_expectations: dict[Path, set[str]] = {}
    for expected_row in rows:
        attempts = expected_row.get("attempts")
        if not isinstance(attempts, list) or not attempts:
            raise ImmutableSelectionError("diagnostic call is missing attempt evidence")
        for index, attempt in enumerate(attempts, 1):
            if not isinstance(attempt, Mapping):
                raise ImmutableSelectionError("diagnostic attempt evidence must be objects")
            if attempt.get("experiment_id") != expected_experiment_id:
                raise ImmutableSelectionError("diagnostic attempt experiment identity mismatch")
            if attempt.get("request_id") != expected_row.get("request_id"):
                raise ImmutableSelectionError("diagnostic attempt request identity mismatch")
            if attempt.get("attempt") != index or attempt.get("retry_count") != index - 1:
                raise ImmutableSelectionError("diagnostic retry provenance is not exact")
            if attempt.get("attempt_digest_sha256") != _attempt_digest(attempt):
                raise ImmutableSelectionError("diagnostic attempt digest mismatch")
            record_label = f"{expected_row.get('profile_id')}/{expected_row.get('family')}/{expected_row.get('slot')}"
            raw_text = _verified_raw_response_text(
                attempt,
                expected_root=expected_root or Path("."),
                expected_profile=str(expected_row.get("profile_id")),
                record_label=record_label,
            )
            raw_dir = (expected_root / "profiles" / str(expected_row.get("profile_id")) / "raw").resolve() if expected_root is not None else Path(attempt["raw_path"]).resolve().parent
            raw_expectations.setdefault(raw_dir, set()).add(f"{attempt['raw_response_sha256']}.txt")
            expected.append(attempt)
    if any(not isinstance(item, Mapping) for item in persisted):
        raise ImmutableSelectionError("diagnostic calls ledger contains a non-object row")
    if list(persisted) != expected:
        raise ImmutableSelectionError("diagnostic calls ledger differs in complete order or membership")
    _reject_extra_raw_artifacts(raw_expectations)
    return tuple(row.get("attempts", ()))


def _validate_diagnostic_artifact(diagnostic_path: Path) -> Mapping[str, Any]:
    diagnostic_path = Path(diagnostic_path).resolve()
    diagnostic = _read_json_artifact(diagnostic_path)
    if diagnostic.get("schema_version") != 1 or diagnostic.get("probe") != "diagnostic":
        raise ImmutableSelectionError("diagnostic artifact schema is invalid")
    if diagnostic.get("profile_order") != list(DIAGNOSTIC_PROFILE_ORDER):
        raise ImmutableSelectionError("diagnostic profile order is not exact")
    if diagnostic.get("call_count") != 12 or not isinstance(diagnostic.get("calls"), list):
        raise ImmutableSelectionError("diagnostic call count/schema is not exact")
    transaction_root = Path(diagnostic.get("experiment_root", "")).resolve()
    if not transaction_root.is_dir() or transaction_root != diagnostic_path.resolve().parent:
        raise ImmutableSelectionError("diagnostic transaction root is missing or mismatched")
    status_path = transaction_root / "status.json"
    if not status_path.is_file():
        raise ImmutableSelectionError("diagnostic transaction has no terminal status")
    status = _read_json_artifact(status_path)
    _validate_terminal_manifest(
        transaction_root,
        "diagnostic",
        status,
        expected_experiment_id=str(diagnostic.get("experiment_id")),
        expected_call_count=12,
    )
    panel_path, panel_records = _validate_panel_for_diagnostic(diagnostic)
    if not panel_path.resolve().is_relative_to(transaction_root):
        raise ImmutableSelectionError("diagnostic panel is outside its transaction root")
    candidates = diagnostic.get("candidates")
    if not isinstance(candidates, Mapping) or set(candidates) != set(DIAGNOSTIC_PROFILE_ORDER):
        raise ImmutableSelectionError("diagnostic candidates are not exactly the four profiles")
    expected_experiment_id = diagnostic.get("experiment_id") or diagnostic.get("experiment_prefix")
    if not isinstance(expected_experiment_id, str) or not expected_experiment_id:
        raise ImmutableSelectionError("diagnostic transaction experiment identity is missing")
    source_manifest = diagnostic.get("source_manifest")
    source_paths = _source_paths_from_manifest(source_manifest) if isinstance(source_manifest, Mapping) else None
    if source_paths is None:
        raise ImmutableSelectionError("diagnostic committed source manifest is missing")
    derived_payloads = _derive_committed_payloads(source_paths)
    _require_canonical_panel(
        panel_records,
        select_diagnostic_panel(derived_payloads),
        label="diagnostic",
    )
    if "quality_contexts" not in diagnostic:
        raise ImmutableSelectionError("diagnostic quality contexts are missing")
    quality_contexts = _rebuild_quality_contexts(diagnostic)
    recomputed_context_snapshot = _serialize_quality_contexts(quality_contexts)
    if diagnostic["quality_contexts"] != recomputed_context_snapshot:
        raise ImmutableSelectionError("stored quality contexts do not match committed-source recomputation")
    expected_calls: list[Mapping[str, Any]] = []
    recomputed_quality_by_profile: dict[str, list[dict[str, Any]]] = {}
    expected_recipe_identity = _approved_recipe_set_identity()
    repo_recipe_root = Path(__file__).resolve().parent / "recipes"
    for profile in DIAGNOSTIC_PROFILE_ORDER:
        candidate = candidates.get(profile)
        if not isinstance(candidate, Mapping):
            raise ImmutableSelectionError("diagnostic candidate is not an object")
        if candidate.get("profile_id") != profile or candidate.get("calls") != 3:
            raise ImmutableSelectionError("diagnostic candidate call count/identity is not exact")
        recipe_hash = candidate.get("recipe_hash")
        if recipe_hash != expected_recipe_identity["recipe_hashes"][profile]:
            raise ImmutableSelectionError("diagnostic recipe hash is not the approved Task 3 entry")
        recipe_path = Path(candidate.get("recipe_path", ""))
        if not recipe_path.is_file() or recipe_path.resolve() != (repo_recipe_root / APPROVED_RECIPE_PATHS[profile]).resolve():
            raise ImmutableSelectionError("diagnostic recipe path is not the approved Task 3 entry")
        recipe = inference.load_recipe(recipe_path)
        if recipe.recipe_hash != recipe_hash:
            raise ImmutableSelectionError("diagnostic recipe file hash mismatch")
        records = candidate.get("records")
        if not isinstance(records, list) or len(records) != 3:
            raise ImmutableSelectionError("diagnostic candidate records are not exactly three")
        _validate_attempt_evidence(
            records[0],
            expected_experiment_id,
            expected_rows=records,
            expected_root=transaction_root,
        )
        structural_passes = 0
        failure_reasons: set[str] = set()
        recomputed_quality_by_profile[profile] = []
        for index, (family, panel_row) in enumerate(zip(DIAGNOSTIC_FAMILIES, _validate_panel_for_diagnostic(diagnostic)[1])):
            row = records[index]
            if not isinstance(row, Mapping):
                raise ImmutableSelectionError("diagnostic call record is not an object")
            if row.get("profile_id") != profile or row.get("family") != family or row.get("slot") != "lower_median" or row.get("repetition") != 1:
                raise ImmutableSelectionError("diagnostic call identity/order is not exact")
            for field in ("prompt_sha256", "capsule_sha", "source", "provenance", "sample_index"):
                if row.get(field) != panel_row.get(field):
                    raise ImmutableSelectionError(f"diagnostic panel identity mismatch: {field}")
            schema_hash = inference.canonical_sha256(validate_response.json_schema_for(family))
            if row.get("schema_sha256") != schema_hash or row.get("recipe_hash") != recipe_hash or row.get("requested_jobs") != 1:
                raise ImmutableSelectionError("diagnostic call schema/recipe/jobs identity mismatch")
            attempts = tuple(row.get("attempts", ()))
            if row.get("attempt_count") != len(attempts):
                raise ImmutableSelectionError("diagnostic attempt count projection was forged")
            if row.get("raw_path") != attempts[0].get("raw_path"):
                raise ImmutableSelectionError("diagnostic raw path projection was forged")
            if row.get("attempts_digest_sha256") != hashlib.sha256(_canonical_bytes(attempts)).hexdigest():
                raise ImmutableSelectionError("diagnostic attempt ledger digest was forged")
            final_attempt = attempts[-1]
            raw_text = _verified_raw_response_text(
                final_attempt,
                expected_root=transaction_root,
                expected_profile=profile,
                record_label=f"{profile}/{family}/{row.get('slot')}",
            )
            recomputed_pass, recomputed_reasons, recomputed_channel = _structural_gate(
                {**final_attempt, "text": raw_text}, family
            )
            if row.get("structural_pass") != recomputed_pass:
                raise ImmutableSelectionError("diagnostic structural eligibility was forged from attempt evidence")
            if row.get("failure_reasons") != recomputed_reasons:
                raise ImmutableSelectionError("diagnostic structural failure rationale was forged")
            if row.get("channel_classification") != recomputed_channel:
                raise ImmutableSelectionError("diagnostic channel classification was forged")
            quality = row.get("quality")
            valid_json, _validation_reason, parsed = _strict_json_result(raw_text, family)
            if not valid_json:
                parsed = None
            context = quality_contexts.get((family, row.get("capsule_sha")))
            recomputed_quality = _quality_flags(family, parsed, context)
            if quality != recomputed_quality:
                raise ImmutableSelectionError(
                    f"diagnostic quality mismatch: {profile}/{family}/{row.get('slot')}"
                )
            recomputed_quality_by_profile[profile].append(recomputed_quality)
            if row.get("structural_pass") is True:
                structural_passes += 1
            elif row.get("structural_pass") is not False:
                raise ImmutableSelectionError("diagnostic structural eligibility is not boolean")
            failure_reasons.update(row.get("failure_reasons") or ())
            expected_calls.append(row)
        if candidate.get("structural_passes") != structural_passes:
            raise ImmutableSelectionError("diagnostic structural pass count was forged")
        if candidate.get("eligible") is not (structural_passes == 3):
            raise ImmutableSelectionError("diagnostic eligibility was forged")
        if candidate.get("failure_reasons") != sorted(failure_reasons):
            raise ImmutableSelectionError("diagnostic failure rationale was forged")
    if diagnostic.get("calls") != expected_calls:
        raise ImmutableSelectionError("diagnostic global call list differs from candidate evidence")
    eligible = [profile for profile in DIAGNOSTIC_PROFILE_ORDER if candidates[profile]["eligible"]]
    if diagnostic.get("eligible_profiles") != eligible:
        raise ImmutableSelectionError("diagnostic eligible profile list was forged")
    ranked = sorted(
        eligible,
        key=lambda profile: (
            -sum(item["substantive"] for item in recomputed_quality_by_profile[profile]),
            sum(len(item["flags"]) for item in recomputed_quality_by_profile[profile]),
            0 if "xhigh" in profile else 1,
            0 if "baseline" in profile else 1,
            DIAGNOSTIC_PROFILE_ORDER.index(profile),
        ),
    )
    if diagnostic.get("recommended_profile") != (ranked[0] if ranked else None):
        raise ImmutableSelectionError("diagnostic recommendation was forged")
    if diagnostic.get("tie_hierarchy") != list(TIE_HIERARCHY):
        raise ImmutableSelectionError("diagnostic rationale hierarchy was forged")
    return diagnostic


def _validate_paired_selection(
    selection_path: Path | str,
    *,
    recipe_paths: Mapping[str, Path | str],
) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    selection_path = Path(selection_path).resolve()
    selection = _read_json_artifact(selection_path)
    if selection.get("schema_version") != 1 or selection.get("probe") != "selection":
        raise ImmutableSelectionError("selection artifact schema is invalid")
    selection_root = Path(selection.get("selection_root", "")).resolve()
    if selection_path != selection_root / "selection.json" or selection.get("selection_path") != selection_path.as_posix():
        raise ImmutableSelectionError("selection artifact path does not match its transaction root")
    selection_id = selection.get("selection_experiment_id")
    if not isinstance(selection_id, str) or selection_root.name != selection_id:
        raise ImmutableSelectionError("selection transaction identity is invalid")
    try:
        experiment.validate_experiment_id(selection_id)
    except ValueError as exc:
        raise ImmutableSelectionError("selection transaction identity is invalid") from exc
    status_path = selection_root / "status.json"
    if not status_path.is_file():
        raise ImmutableSelectionError("selection transaction has no terminal status")
    status = _read_json_artifact(status_path)
    _validate_terminal_manifest(
        selection_root,
        "selection",
        status,
        expected_experiment_id=selection_id,
        expected_call_count=0,
    )
    if (
        status.get("diagnostic_path") != selection.get("diagnostic_path")
        or status.get("diagnostic_sha256") != selection.get("diagnostic_sha256")
    ):
        raise ImmutableSelectionError("selection terminal diagnostic reference is invalid")
    diagnostic_path = Path(selection.get("diagnostic_path", ""))
    if not diagnostic_path.is_file() or hashlib.sha256(diagnostic_path.read_bytes()).hexdigest() != selection.get("diagnostic_sha256"):
        raise ImmutableSelectionError("selection diagnostic hash/path does not match")
    diagnostic_path = diagnostic_path.resolve()
    if selection_root == diagnostic_path.parent:
        raise ImmutableSelectionError("selection must use a separate transaction root from the diagnostic")
    diagnostic = _validate_diagnostic_artifact(diagnostic_path)
    approved = _approved_recipe_set_identity()
    if selection.get("approved_recipe_set") != approved:
        raise ImmutableSelectionError("selection approved recipe-set identity does not match")
    profile = selection.get("profile_id")
    if profile not in DIAGNOSTIC_PROFILE_ORDER or diagnostic["candidates"][profile].get("eligible") is not True:
        raise ImmutableSelectionError("selection profile is not an eligible diagnostic profile")
    candidate = diagnostic["candidates"][profile]
    if set(recipe_paths) != set(PAIRED_ARM_ORDER):
        raise ImmutableSelectionError("paired recipe paths must contain exact thinking and nonthinking entries")
    thinking_recipe_path = Path(recipe_paths["thinking"])
    nonthinking_recipe_path = Path(recipe_paths["nonthinking"])
    if selection.get("recipe_sha256") != candidate.get("recipe_hash"):
        raise ImmutableSelectionError("selection thinking recipe does not match diagnostic evidence")
    if thinking_recipe_path.absolute() != Path(selection["recipe_path"]).absolute():
        raise ImmutableSelectionError("paired thinking recipe path does not match selection")
    try:
        thinking_recipe = inference.load_recipe(thinking_recipe_path)
        nonthinking_recipe = inference.load_recipe(nonthinking_recipe_path)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ImmutableSelectionError(f"paired recipe artifact is invalid: {exc}") from exc
    if thinking_recipe.recipe_hash != candidate.get("recipe_hash"):
        raise ImmutableSelectionError("paired thinking recipe bytes do not match selection")
    if nonthinking_recipe.recipe_hash != approved["recipe_hashes"]["nonthinking-v2"]:
        raise ImmutableSelectionError("paired nonthinking recipe is not the approved Task 3 control")
    selected_recipe_path = Path(selection.get("recipe_path", ""))
    if not selected_recipe_path.is_file() or selected_recipe_path.resolve() != Path(candidate.get("recipe_path", "")).resolve():
        raise ImmutableSelectionError("selection recipe path does not match diagnostic evidence")
    expected_rationale = {
        "structural_gate": f"{candidate['structural_passes']}/{candidate['calls']} structural calls passed",
        "candidate_only_elimination": "only candidates with a failed structural call are eliminated",
        "tie_hierarchy": list(TIE_HIERARCHY),
    }
    if selection.get("rationale") != expected_rationale:
        raise ImmutableSelectionError("selection rationale does not match revalidated diagnostic evidence")
    if not isinstance(selection.get("selected_at"), str) or not selection["selected_at"].strip():
        raise ImmutableSelectionError("selection timestamp is missing")
    return selection, diagnostic


def run_tripwire(
    payloads: Iterable[qwen_probe.PromptPayload | Mapping[str, Any]],
    *,
    recipe: Any,
    provider: Any = None,
    provider_factory: Callable[[], Any] | None = None,
    tokenizer: Any = None,
    tokenizer_count: Callable[[str], int] | None = None,
    experiment_id: str,
    output_root: Path | str | None = None,
    recipe_path: Path | str | None = None,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    if (provider is None) == (provider_factory is None):
        raise ValueError("provide exactly one tripwire provider or provider_factory")
    normalized = qwen_probe.ensure_pilot_payloads(payloads)
    selected = qwen_probe.select_extremes(normalized)
    item = qwen_probe.PanelItem(selected["spec"]["longest"], "longest", 1)
    panel = (item,)
    _context_gate(panel, tokenizer, tokenizer_count)
    base = Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT
    reservation = _reserve_outputs(
        output_root=base,
        probe="tripwire",
        identity=experiment_id,
        experiment_id=experiment_id,
    )
    tripwire_root = reservation.root_path
    panel_path = tripwire_root / "panel.json"
    panel_path = persist_probe_panel(panel_path, panel)
    if provider_factory is not None:
        provider = provider_factory()
    store = _start_store(
        experiment_id,
        recipe,
        transaction_root=tripwire_root,
        probe="tripwire",
        profile_id="tripwire",
        recipe_path=recipe_path,
    )
    call = _new_call(arm="tripwire", profile_id="tripwire", recipe=recipe, item=item, index=0, store=store, panel_path=panel_path)
    row = _run_call(store, call, provider, clock=clock)
    result = {
        "schema_version": 1,
        "probe": "tripwire",
        "experiment_id": experiment_id,
        "run_id": store.run_id,
        "experiment_root": tripwire_root.as_posix(),
        "panel_path": panel_path.as_posix(),
        "panel_sha256": _panel_sha256(panel_path),
        "calls_path": store.calls_path.as_posix(),
        "call_count": 1,
        "eligible": row["structural_pass"],
        "failure_reasons": row["failure_reasons"],
        "call": row,
    }
    comparison_json, comparison_markdown, diagnostic_sha256 = _write_comparison(tripwire_root, "comparison", result)
    result["comparison_json"] = comparison_json.as_posix()
    result["comparison_markdown"] = comparison_markdown.as_posix()
    result["diagnostic_sha256"] = diagnostic_sha256
    result["status_path"] = _write_terminal_status(
        tripwire_root,
        probe="tripwire",
        experiment_id=experiment_id,
        call_count=1,
        comparison_json=comparison_json,
        comparison_markdown=comparison_markdown,
    ).as_posix()
    return result


def run_diagnostic(
    *,
    source_paths: Mapping[str, Path | str],
    recipe_paths: Mapping[str, Path | str],
    providers: Mapping[str, Any] | None = None,
    provider_factories: Mapping[str, Callable[[], Any]] | None = None,
    tokenizer_counts: Mapping[str, Callable[[str], int]] | None = None,
    experiment_prefix: str,
    output_root: Path | str | None = None,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    if (providers is None) == (provider_factories is None):
        raise ValueError("provide exactly one diagnostic providers or provider_factories mapping")
    recipes = _load_diagnostic_recipes(recipe_paths)
    provider_source = providers if providers is not None else provider_factories
    if tuple(provider_source or ()) != DIAGNOSTIC_PROFILE_ORDER:
        raise ValueError("diagnostic providers must match the exact four profiles")
    source_manifest = _quality_source_manifest(source_paths)
    normalized = _derive_committed_payloads(source_paths)
    panel = select_diagnostic_panel(normalized)
    contexts = _contexts_from_source_paths(source_paths)
    base = Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT
    if tokenizer_counts is None or tuple(tokenizer_counts) != DIAGNOSTIC_PROFILE_ORDER:
        raise qwen_probe.ProbeError("tokenizer evidence must match the exact diagnostic profile order")
    for profile in DIAGNOSTIC_PROFILE_ORDER:
        _context_gate(panel, tokenizer_count=tokenizer_counts[profile])
    reservation = _reserve_outputs(
        output_root=base,
        probe="diagnostic",
        identity=experiment_prefix,
        experiment_id=experiment_prefix,
    )
    transaction_root = reservation.root_path
    panel_path = persist_probe_panel(transaction_root / "panel.json", panel)
    stores = {
        profile: _start_store(
            experiment_prefix,
            recipes[profile],
            transaction_root=transaction_root,
            store_root=transaction_root / "profiles" / profile,
            probe="diagnostic",
            profile_id=profile,
            recipe_path=recipe_paths[profile],
        )
        for profile in DIAGNOSTIC_PROFILE_ORDER
    }
    if provider_factories is not None:
        providers = {profile: provider_factories[profile]() for profile in DIAGNOSTIC_PROFILE_ORDER}
    assert providers is not None
    candidates: dict[str, Any] = {}
    all_calls: list[dict[str, Any]] = []
    for profile in DIAGNOSTIC_PROFILE_ORDER:
        recipe = recipes[profile]
        store = stores[profile]
        candidate_records: list[dict[str, Any]] = []
        for index, item in enumerate(panel):
            call = _new_call(arm="diagnostic", profile_id=profile, recipe=recipe, item=item, index=index, store=store, panel_path=panel_path)
            row = _run_call(store, call, providers[profile], clock=clock)
            try:
                parsed = json.loads(row["final_output_text"]) if row["final_output_text"] else None
            except (TypeError, ValueError):
                parsed = None
            context = contexts.get((item.family, item.capsule_sha)) if contexts is not None else None
            row["quality"] = _quality_flags(item.family, parsed, context)
            candidate_records.append(row)
            all_calls.append(row)
        failures = sorted({reason for row in candidate_records for reason in row["failure_reasons"]})
        candidates[profile] = {
            "profile_id": profile,
            "recipe_hash": recipe.recipe_hash,
            "recipe_path": str(recipe_paths[profile]),
            "calls": len(candidate_records),
            "structural_passes": sum(row["structural_pass"] for row in candidate_records),
            "eligible": all(row["structural_pass"] for row in candidate_records),
            "failure_reasons": failures,
            "records": candidate_records,
        }
    eligible_profiles = [profile for profile in DIAGNOSTIC_PROFILE_ORDER if candidates[profile]["eligible"]]
    ranked = sorted(
        eligible_profiles,
        key=lambda profile: (
            -sum(row["quality"]["substantive"] for row in candidates[profile]["records"]),
            sum(len(row["quality"]["flags"]) for row in candidates[profile]["records"]),
            0 if "xhigh" in profile else 1,
            0 if "baseline" in profile else 1,
            DIAGNOSTIC_PROFILE_ORDER.index(profile),
        ),
    )
    comparison = {
        "schema_version": 1,
        "probe": "diagnostic",
        "experiment_prefix": experiment_prefix,
        "experiment_id": experiment_prefix,
        "experiment_root": transaction_root.as_posix(),
        "jobs": 1,
        "panel_path": panel_path.as_posix(),
        "panel_sha256": _panel_sha256(panel_path),
        "profile_order": list(DIAGNOSTIC_PROFILE_ORDER),
        "call_count": len(all_calls),
        "calls": all_calls,
        "candidates": candidates,
        "eligible_profiles": eligible_profiles,
        "recommended_profile": ranked[0] if ranked else None,
        "quality_contexts": _serialize_quality_contexts(contexts),
        "source_manifest": source_manifest,
        "tie_hierarchy": list(TIE_HIERARCHY),
    }
    json_path, markdown_path, diagnostic_sha = _write_comparison(transaction_root, "comparison", comparison)
    comparison["comparison_json"] = json_path.as_posix()
    comparison["comparison_markdown"] = markdown_path.as_posix()
    comparison["diagnostic_sha256"] = diagnostic_sha
    comparison["status_path"] = _write_terminal_status(
        transaction_root,
        probe="diagnostic",
        experiment_id=experiment_prefix,
        call_count=len(all_calls),
        comparison_json=json_path,
        comparison_markdown=markdown_path,
    ).as_posix()
    return comparison


def freeze_selection(
    diagnostic_path: Path | str,
    profile_id: str,
    *,
    selection_experiment_id: str,
    selection_output_root: Path | str,
    clock: Callable[[], Any] | None = None,
) -> Path:
    diagnostic_path = Path(diagnostic_path).resolve()
    try:
        diagnostic = _validate_diagnostic_artifact(diagnostic_path)
    except ImmutableSelectionError:
        raise
    except (OSError, UnicodeError, ValueError) as exc:
        raise ImmutableSelectionError(f"cannot validate diagnostic artifact: {diagnostic_path}") from exc
    candidate = diagnostic.get("candidates", {}).get(profile_id)
    if not isinstance(candidate, Mapping) or candidate.get("eligible") is not True:
        raise ImmutableSelectionError(f"profile is not structurally eligible: {profile_id}")
    chosen_recipe_path = candidate.get("recipe_path")
    if not chosen_recipe_path:
        raise ImmutableSelectionError("eligible profile has no recipe path")
    recipe = inference.load_recipe(chosen_recipe_path)
    if recipe.recipe_hash != candidate.get("recipe_hash"):
        raise ImmutableSelectionError("selection recipe hash does not match diagnostic evidence")
    approved_recipe_set = _approved_recipe_set_identity()
    if approved_recipe_set["recipe_hashes"].get(profile_id) != recipe.recipe_hash:
        raise ImmutableSelectionError("selection recipe is not the approved Task 3 recipe-set entry")
    reservation = _reserve_outputs(
        output_root=selection_output_root,
        probe="selection",
        identity=selection_experiment_id,
        experiment_id=selection_experiment_id,
    )
    selection_root = reservation.root_path
    output_path = selection_root / "selection.json"
    document = {
        "schema_version": 1,
        "probe": "selection",
        "profile_id": profile_id,
        "selection_experiment_id": selection_experiment_id,
        "selection_root": selection_root.as_posix(),
        "selection_path": output_path.as_posix(),
        "diagnostic_path": diagnostic_path.as_posix(),
        "diagnostic_sha256": hashlib.sha256(diagnostic_path.read_bytes()).hexdigest(),
        "recipe_path": Path(chosen_recipe_path).as_posix(),
        "recipe_sha256": recipe.recipe_hash,
        "approved_recipe_set": approved_recipe_set,
        "diagnostic_schema_version": diagnostic["schema_version"],
        "rationale": {
            "structural_gate": f"{candidate['structural_passes']}/{candidate['calls']} structural calls passed",
            "candidate_only_elimination": "only candidates with a failed structural call are eliminated",
            "tie_hierarchy": list(diagnostic.get("tie_hierarchy", TIE_HIERARCHY)),
        },
        "selected_at": _utc_value(clock),
    }
    _write_exclusive(output_path, _canonical_bytes(document))
    _write_selection_status(
        selection_root,
        experiment_id=selection_experiment_id,
        selection_path=output_path,
        diagnostic_path=diagnostic_path,
    )
    return output_path


def run_paired_smoke(
    *,
    source_paths: Mapping[str, Path | str],
    recipe_paths: Mapping[str, Path | str],
    thinking_provider: Any = None,
    nonthinking_provider: Any = None,
    provider_factories: Mapping[str, Callable[[], Any]] | None = None,
    experiment_prefix: str,
    output_root: Path | str | None = None,
    selection_path: Path | str,
    tokenizer_counts: Mapping[str, Callable[[str], int]],
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    if provider_factories is None and (thinking_provider is None or nonthinking_provider is None):
        raise ValueError("paired smoke requires both providers or provider_factories")
    if provider_factories is not None and (thinking_provider is not None or nonthinking_provider is not None):
        raise ValueError("paired smoke accepts providers or provider_factories, not both")
    if provider_factories is not None and tuple(provider_factories) != PAIRED_ARM_ORDER:
        raise ValueError("paired provider factories must use exact arm order")
    selection, diagnostic = _validate_paired_selection(selection_path, recipe_paths=recipe_paths)
    source_manifest = _quality_source_manifest(source_paths)
    normalized = _derive_committed_payloads(source_paths)
    panel = select_paired_panel(normalized)
    contexts = _contexts_from_source_paths(source_paths)
    arm_recipes = _load_paired_recipes(recipe_paths, selection)
    if set(tokenizer_counts) != set(PAIRED_ARM_ORDER):
        raise qwen_probe.ProbeError("paired tokenizer evidence must contain exactly thinking and nonthinking maps")
    for arm in PAIRED_ARM_ORDER:
        _context_gate(panel, tokenizer_count=tokenizer_counts[arm])
    base = Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT
    reservation = _reserve_outputs(
        output_root=base,
        probe="paired",
        identity=experiment_prefix,
        experiment_id=experiment_prefix,
    )
    transaction_root = reservation.root_path
    panel_paths = {
        arm: transaction_root / arm / "panel.json"
        for arm in PAIRED_ARM_ORDER
    }
    panel_paths = {
        arm: persist_probe_panel(path, panel)
        for arm, path in panel_paths.items()
    }
    if provider_factories is not None:
        thinking_provider = provider_factories["thinking"]()
        nonthinking_provider = provider_factories["nonthinking"]()
    arm_providers = {"thinking": thinking_provider, "nonthinking": nonthinking_provider}
    arm_paths = {"thinking": recipe_paths["thinking"], "nonthinking": recipe_paths["nonthinking"]}
    stores = {
        arm: _start_store(
            experiment_prefix,
            recipe,
            transaction_root=transaction_root,
            store_root=transaction_root / arm,
            probe="paired",
            profile_id=arm,
            recipe_path=arm_paths[arm],
        )
        for arm, recipe in arm_recipes.items()
    }
    all_calls: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    arm_records: dict[str, list[dict[str, Any]]] = {"thinking": [], "nonthinking": []}
    for pair_index, item in enumerate(panel):
        order = ("thinking", "nonthinking") if pair_index % 2 == 0 else ("nonthinking", "thinking")
        pair_records = []
        for arm in order:
            call = _new_call(arm=arm, profile_id=arm, recipe=arm_recipes[arm], item=item, index=pair_index, store=stores[arm], panel_path=panel_paths[arm])
            row = _run_call(stores[arm], call, arm_providers[arm], clock=clock)
            try:
                parsed = json.loads(row["final_output_text"]) if row["final_output_text"] else None
            except (TypeError, ValueError):
                parsed = None
            context = contexts.get((item.family, item.capsule_sha)) if contexts is not None else None
            row["quality"] = _quality_flags(item.family, parsed, context)
            arm_records[arm].append(row)
            all_calls.append(row)
            pair_records.append(row)
        pairs.append({"pair_index": pair_index, "family": item.family, "slot": item.slot, "order": list(order), "records": pair_records})
    arms = {}
    for arm in ("thinking", "nonthinking"):
        failures = sorted({reason for row in arm_records[arm] for reason in row["failure_reasons"]})
        arms[arm] = {
            "eligible": all(row["structural_pass"] for row in arm_records[arm]),
            "structural_passes": sum(row["structural_pass"] for row in arm_records[arm]),
            "calls": len(arm_records[arm]),
            "failure_reasons": failures,
            "experiment_id": stores[arm].experiment_id,
            "run_id": stores[arm].run_id,
        }
    comparison = {
        "schema_version": 1,
        "probe": "paired",
        "experiment_prefix": experiment_prefix,
        "experiment_id": experiment_prefix,
        "experiment_root": transaction_root.as_posix(),
        "jobs": 1,
        "panel_paths": {arm: path.as_posix() for arm, path in panel_paths.items()},
        "panel_sha256": {arm: _panel_sha256(path) for arm, path in panel_paths.items()},
        "call_count": len(all_calls),
        "arm_order": ["thinking", "nonthinking"],
        "calls": all_calls,
        "pairs": pairs,
        "arms": arms,
        "source_manifest": source_manifest,
        "diagnostic_path": diagnostic.get("comparison_json"),
        "diagnostic_sha256": diagnostic.get("diagnostic_sha256"),
    }
    json_path, markdown_path, diagnostic_sha = _write_comparison(transaction_root, "comparison", comparison)
    comparison["comparison_json"] = json_path.as_posix()
    comparison["comparison_markdown"] = markdown_path.as_posix()
    comparison["diagnostic_sha256"] = diagnostic_sha
    comparison["status_path"] = _write_terminal_status(
        transaction_root,
        probe="paired",
        experiment_id=experiment_prefix,
        call_count=len(all_calls),
        comparison_json=json_path,
        comparison_markdown=markdown_path,
    ).as_posix()
    return comparison


__all__ = [
    "DIAGNOSTIC_PROFILE_ORDER",
    "ImmutableReservationError",
    "ImmutableSelectionError",
    "PANEL_SCHEMA_VERSION",
    "ProbeReservation",
    "ProbeCall",
    "_validate_paired_selection",
    "freeze_selection",
    "prepare_quality_contexts",
    "persist_probe_panel",
    "render_comparison",
    "run_diagnostic",
    "run_paired_smoke",
    "run_tripwire",
    "select_diagnostic_panel",
    "select_paired_panel",
]
