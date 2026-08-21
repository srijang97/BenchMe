"""Bounded, serial Qwen thinking calibration and paired smoke probes.

This module is deliberately separate from :mod:`generate`. It persists only
probe evidence, never calls ``run_generation``, and never creates production
specifications, patches, or manifests.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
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


class ImmutableSelectionError(ValueError):
    """A frozen selection exists or the requested profile is not eligible."""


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


def _write_exclusive(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "xb") as handle:
            handle.write(data)
            handle.flush()
    except FileExistsError:
        if path.read_bytes() != data:
            raise ImmutableSelectionError(f"immutable artifact already exists with different content: {path}")
    return path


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
    return qwen_probe.persist_panel(path, panel)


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


def _invoke(provider: Any, call: ProbeCall, store: experiment.RunStore) -> Any:
    if callable(provider) and not hasattr(provider, "complete"):
        return provider(call)
    return provider.complete(
        call.prompt,
        call.schema,
        call.seed,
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
        validation = validate_response.validate(text, FAMILY_SCHEMA_KIND[family])
        if not validation.ok:
            reasons.append(f"schema_invalid:{validation.reason}")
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
    store: experiment.RunStore,
    call: ProbeCall,
    result: Any,
    *,
    gate_ok: bool,
    failure_reasons: Sequence[str],
    channel: str,
    clock: Callable[[], Any] | None,
) -> dict[str, Any]:
    text = _result_text(result)
    raw = _value(result, "raw_response_text", text)
    if not isinstance(raw, str):
        raw = str(raw)
    final_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    final_path = _final_path(store, text) if text else None
    elapsed_ms = _numeric(result, "elapsed_ms")
    warm_cost = None if elapsed_ms is None else float(elapsed_ms) / 3_600_000.0 * INSTANCE_PRICE_USD_PER_HOUR
    attempt_rows = _value(result, "attempts") or ()
    if isinstance(attempt_rows, Mapping):
        attempt_rows = (attempt_rows,)
    attempt_rows = tuple(row for row in attempt_rows if isinstance(row, Mapping)) or ({},)
    persisted_paths: list[str] = []
    for index, attempt in enumerate(attempt_rows, 1):
        attempt_raw = attempt.get("raw_response_text", raw)
        if not isinstance(attempt_raw, str):
            attempt_raw = str(attempt_raw)
        attempt_raw_path = store.store_raw(attempt_raw)
        row = {
            "schema_version": 1,
            "experiment_id": store.experiment_id,
            "run_id": store.run_id,
            "request_id": call.request_id,
            "attempt": index,
            "timestamp": attempt.get("timestamp") or _utc_value(clock),
            "prompt_sha256": call.prompt_sha256,
            "schema_sha256": call.schema_sha256,
            "recipe_hash": call.recipe.recipe_hash,
            "recipe_profile": call.profile_id,
            "retry_count": index - 1,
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
            "http_status": attempt.get("http_status", _latest_value(result, "http_status")),
            "finish_reason": attempt.get("finish_reason", _latest_value(result, "finish_reason")),
            "channel_classification": channel,
            "final_content_empty": not bool(text),
            "validation_ok": gate_ok,
            "validation_reason": ";".join(failure_reasons) if failure_reasons else None,
            "outcome": "completed" if gate_ok else (_value(result, "outcome") or "invalid"),
            "failure": _value(result, "failure"),
            "inference_reason": _value(result, "reason"),
            "raw_response_text": attempt_raw,
            "raw_response_sha256": hashlib.sha256(attempt_raw.encode("utf-8")).hexdigest(),
            "raw_path": attempt_raw_path,
            "final_output_path": final_path,
            "final_output_sha256": final_sha if text else None,
            "prompt_tokens": attempt.get("prompt_tokens", _numeric(result, "prompt_tokens")),
            "reasoning_tokens": attempt.get("reasoning_tokens", _numeric(result, "reasoning_tokens")),
            "completion_tokens": attempt.get("completion_tokens", _numeric(result, "completion_tokens")),
            "total_tokens": attempt.get("total_tokens", _numeric(result, "total_tokens")),
            "content_tokens": attempt.get("content_tokens", _numeric(result, "content_tokens")),
            "unassigned_tokens": attempt.get("unassigned_tokens", _numeric(result, "unassigned_tokens")),
            "token_accounting_status": attempt.get("token_accounting_status", _telemetry_value(result, "accounting_status") or _telemetry_value(result, "token_accounting_status")),
            "reasoning_chars": attempt.get("reasoning_chars", _telemetry_value(result, "reasoning_chars")),
            "reasoning_bytes": attempt.get("reasoning_bytes", _telemetry_value(result, "reasoning_bytes")),
            "content_chars": attempt.get("content_chars", len(text) if text else 0),
            "content_bytes": attempt.get("content_bytes", len(text.encode("utf-8")) if text else 0),
            "client_ttft_ms": attempt.get("client_ttft_ms", _numeric(result, "client_ttft_ms")),
            "server_ttft_ms": attempt.get("server_ttft_ms", _numeric(result, "server_ttft_ms")),
            "decode_ms": attempt.get("decode_ms", _numeric(result, "decode_ms")),
            "elapsed_ms": attempt.get("elapsed_ms", elapsed_ms),
            "warm_cost_usd": warm_cost,
        }
        store.append_attempts([row])
        persisted_paths.append(attempt_raw_path)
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
        "seed": call.seed,
        "request_id": call.request_id,
        "requested_jobs": 1,
            "http_status": _latest_value(result, "http_status"),
            "finish_reason": _latest_value(result, "finish_reason"),
        "channel_classification": channel,
        "structural_pass": gate_ok,
        "failure_reasons": list(failure_reasons),
        "validation_ok": gate_ok,
        "final_output_sha256": final_sha if text else None,
        "final_output_path": final_path,
        "raw_path": persisted_paths[0],
        "prompt_tokens": _numeric(result, "prompt_tokens"),
        "reasoning_tokens": _numeric(result, "reasoning_tokens"),
        "completion_tokens": _numeric(result, "completion_tokens"),
        "total_tokens": _numeric(result, "total_tokens"),
        "content_tokens": _numeric(result, "content_tokens"),
        "unassigned_tokens": _numeric(result, "unassigned_tokens"),
        "token_accounting_status": _telemetry_value(result, "accounting_status") or _telemetry_value(result, "token_accounting_status"),
        "reasoning_chars": _telemetry_value(result, "reasoning_chars"),
        "reasoning_bytes": _telemetry_value(result, "reasoning_bytes"),
        "content_chars": _telemetry_value(result, "content_chars"),
        "content_bytes": _telemetry_value(result, "content_bytes"),
        "client_ttft_ms": _numeric(result, "client_ttft_ms"),
        "server_ttft_ms": _numeric(result, "server_ttft_ms"),
        "decode_ms": _numeric(result, "decode_ms"),
        "elapsed_ms": elapsed_ms,
        "retry_count": _value(result, "retry_count", 0),
        "warm_cost_usd": warm_cost,
        "final_output_text": text,
    }


def _run_call(
    store: experiment.RunStore,
    call: ProbeCall,
    provider: Any,
    *,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    result = _invoke(provider, call, store)
    gate_ok, reasons, channel = _structural_gate(result, call.family)
    record = _persist_result(
        store,
        call,
        result,
        gate_ok=gate_ok,
        failure_reasons=reasons,
        channel=channel,
        clock=clock,
    )
    record["wire"] = dict(call.wire)
    return record


def _panel_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _start_store(
    experiment_id: str,
    recipe: Any,
    *,
    output_root: Path | str | None,
    probe: str,
    profile_id: str,
    recipe_path: Path | str | None,
) -> experiment.RunStore:
    metadata = {
        "probe": probe,
        "profile_id": profile_id,
        "recipe": {"name": str(recipe_path) if recipe_path is not None else None, "hash": recipe.recipe_hash},
        "model": dict(recipe.identity),
        "server": dict(recipe.server),
        "requested_jobs": 1,
        "instance_price_usd_per_hour": INSTANCE_PRICE_USD_PER_HOUR,
        "runtime_versions": {"engine": dict(recipe.engine)},
    }
    return experiment.start_run(experiment_id, metadata, output_root=output_root)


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
        if "thinking_token_budget" in recipe.sampling or "thinking_token_budget" in recipe.prompt:
            raise ValueError("thinking_token_budget is not supported")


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
                    generate.make_unified_diff(old_source, new_source, path)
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
            generate.make_unified_diff(old_source, returned, path)
            if not generate.check_syntax(returned):
                flags.append("syntax_error")
            if not generate.check_drift(old_source, returned, context.regions_by_path[path]):
                flags.append("drift_guard")
    visible_text = json.dumps(data, ensure_ascii=False)
    for marker, name in (("```", "fence"), ("+++", "diff_marker"), ("---", "diff_marker")):
        if marker in visible_text and name not in flags:
            flags.append(name)
    return {"flags": flags, "substantive": not flags}


def prepare_quality_contexts(capsules: Any, validated_records: Any, frozen_source: Any) -> Mapping[tuple[str, str], Any]:
    contexts: dict[tuple[str, str], Any] = {}
    for family in DIAGNOSTIC_FAMILIES:
        for context in generate._prepare_qwen_contexts(capsules, validated_records, frozen_source, family):
            contexts[(family, context.sha)] = context
    return contexts


def _markdown_record(row: Mapping[str, Any]) -> list[str]:
    answer = row.get("final_output_text", "")
    quality = row.get("quality", {})
    return [
        f"- `{row['family']}/{row['slot']}`: structural=`{row['structural_pass']}`, channel=`{row['channel_classification']}`, finish=`{row['finish_reason']}`, final_output_sha256=`{row['final_output_sha256']}`, final_output_path=`{row['final_output_path']}`, final=`{answer}`",
        f"  - quality_flags=`{quality.get('flags', [])}`, substantive=`{quality.get('substantive')}`, tokens total=`{row['completion_tokens']}`, reasoning=`{row['reasoning_tokens']}`, content=`{row['content_tokens']}`, unassigned=`{row['unassigned_tokens']}`, TTFT=`{row['client_ttft_ms']}`, latency=`{row['elapsed_ms']}`, retries=`{row['retry_count']}`, warm_cost=`{row['warm_cost_usd']}`",
    ]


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


def run_tripwire(
    payloads: Iterable[qwen_probe.PromptPayload | Mapping[str, Any]],
    *,
    recipe: Any,
    provider: Any,
    tokenizer: Any = None,
    tokenizer_count: Callable[[str], int] | None = None,
    experiment_id: str,
    output_root: Path | str | None = None,
    recipe_path: Path | str | None = None,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    normalized = qwen_probe.ensure_pilot_payloads(payloads)
    selected = qwen_probe.select_extremes(normalized)
    item = qwen_probe.PanelItem(selected["spec"]["longest"], "longest", 1)
    panel = (item,)
    _context_gate(panel, tokenizer, tokenizer_count)
    store = _start_store(experiment_id, recipe, output_root=output_root, probe="tripwire", profile_id="tripwire", recipe_path=recipe_path)
    panel_path = persist_probe_panel(store.experiment_dir / "tripwire-panel.json", panel)
    call = _new_call(arm="tripwire", profile_id="tripwire", recipe=recipe, item=item, index=0, store=store, panel_path=panel_path)
    row = _run_call(store, call, provider, clock=clock)
    result = {
        "schema_version": 1,
        "probe": "tripwire",
        "experiment_id": experiment_id,
        "run_id": store.run_id,
        "panel_path": panel_path.as_posix(),
        "panel_sha256": _panel_sha256(panel_path),
        "calls_path": store.calls_path.as_posix(),
        "call_count": 1,
        "eligible": row["structural_pass"],
        "failure_reasons": row["failure_reasons"],
        "call": row,
    }
    result["comparison_json"], result["comparison_markdown"], result["diagnostic_sha256"] = _write_comparison(store.experiment_dir, "tripwire", result)
    return result


def run_diagnostic(
    payloads: Iterable[qwen_probe.PromptPayload | Mapping[str, Any]],
    *,
    recipes: Mapping[str, Any],
    providers: Mapping[str, Any],
    tokenizer_counts: Mapping[str, Callable[[str], int]] | None = None,
    tokenizer: Any = None,
    experiment_prefix: str,
    output_root: Path | str | None = None,
    recipe_paths: Mapping[str, Path | str] | None = None,
    quality_contexts: Mapping[tuple[str, str], Any] | None = None,
    quality_inputs: tuple[Any, Any, Any] | None = None,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    _validate_diagnostic_recipes(recipes)
    if set(providers) != set(DIAGNOSTIC_PROFILE_ORDER):
        raise ValueError("diagnostic providers must match the exact four profiles")
    normalized = qwen_probe.ensure_pilot_payloads(payloads)
    panel = select_diagnostic_panel(normalized)
    base = Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT
    panel_path = persist_probe_panel(base / f"{experiment_prefix}-panel.json", panel)
    if tokenizer_counts is not None:
        if tuple(tokenizer_counts) != DIAGNOSTIC_PROFILE_ORDER:
            raise qwen_probe.ProbeError("tokenizer evidence must match the exact diagnostic profile order")
        for profile in DIAGNOSTIC_PROFILE_ORDER:
            _context_gate(panel, tokenizer, tokenizer_counts[profile])
    elif tokenizer is not None:
        _context_gate(panel, tokenizer)
    contexts = quality_contexts
    if contexts is None and quality_inputs is not None:
        contexts = prepare_quality_contexts(*quality_inputs)
    candidates: dict[str, Any] = {}
    all_calls: list[dict[str, Any]] = []
    for profile in DIAGNOSTIC_PROFILE_ORDER:
        recipe = recipes[profile]
        experiment_id = f"{experiment_prefix}-{profile}"
        store = _start_store(experiment_id, recipe, output_root=base, probe="diagnostic", profile_id=profile, recipe_path=(recipe_paths or {}).get(profile))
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
            "recipe_path": str((recipe_paths or {}).get(profile)) if (recipe_paths or {}).get(profile) is not None else None,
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
        "jobs": 1,
        "panel_path": panel_path.as_posix(),
        "panel_sha256": _panel_sha256(panel_path),
        "profile_order": list(DIAGNOSTIC_PROFILE_ORDER),
        "call_count": len(all_calls),
        "calls": all_calls,
        "candidates": candidates,
        "eligible_profiles": eligible_profiles,
        "recommended_profile": ranked[0] if ranked else None,
        "tie_hierarchy": list(TIE_HIERARCHY),
    }
    json_path, markdown_path, diagnostic_sha = _write_comparison(base, experiment_prefix, comparison)
    comparison["comparison_json"] = json_path.as_posix()
    comparison["comparison_markdown"] = markdown_path.as_posix()
    comparison["diagnostic_sha256"] = diagnostic_sha
    return comparison


def freeze_selection(
    diagnostic_path: Path | str,
    profile_id: str,
    *,
    recipe_path: Path | str | None = None,
    output_path: Path | str,
    clock: Callable[[], Any] | None = None,
) -> Path:
    diagnostic_path = Path(diagnostic_path)
    output_path = Path(output_path)
    try:
        diagnostic = json.loads(diagnostic_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ImmutableSelectionError(f"cannot read diagnostic artifact: {diagnostic_path}") from exc
    candidate = diagnostic.get("candidates", {}).get(profile_id)
    if not isinstance(candidate, Mapping) or candidate.get("eligible") is not True:
        raise ImmutableSelectionError(f"profile is not structurally eligible: {profile_id}")
    chosen_recipe_path = recipe_path or candidate.get("recipe_path")
    if not chosen_recipe_path:
        raise ImmutableSelectionError("eligible profile has no recipe path")
    recipe = inference.load_recipe(chosen_recipe_path)
    if recipe.recipe_hash != candidate.get("recipe_hash"):
        raise ImmutableSelectionError("selection recipe hash does not match diagnostic evidence")
    document = {
        "schema_version": 1,
        "profile_id": profile_id,
        "diagnostic_path": diagnostic_path.as_posix(),
        "diagnostic_sha256": hashlib.sha256(diagnostic_path.read_bytes()).hexdigest(),
        "recipe_path": Path(chosen_recipe_path).as_posix(),
        "recipe_sha256": recipe.recipe_hash,
        "rationale": {
            "structural_gate": f"{candidate['structural_passes']}/{candidate['calls']} structural calls passed",
            "candidate_only_elimination": "only candidates with a failed structural call are eliminated",
            "tie_hierarchy": list(diagnostic.get("tie_hierarchy", TIE_HIERARCHY)),
        },
        "selected_at": _utc_value(clock),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(output_path, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
            handle.flush()
    except FileExistsError as exc:
        raise ImmutableSelectionError(f"refusing to overwrite selection artifact: {output_path}") from exc
    return output_path


def run_paired_smoke(
    panel: Iterable[qwen_probe.PanelItem],
    *,
    thinking_recipe: Any,
    nonthinking_recipe: Any,
    thinking_provider: Any,
    nonthinking_provider: Any,
    experiment_prefix: str,
    output_root: Path | str | None = None,
    recipe_paths: Mapping[str, Path | str] | None = None,
    tokenizer_counts: Mapping[str, Callable[[str], int]] | None = None,
    quality_contexts: Mapping[tuple[str, str], Any] | None = None,
    quality_inputs: tuple[Any, Any, Any] | None = None,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    panel = tuple(panel)
    if len(panel) != 9:
        raise ValueError("paired smoke requires exactly nine panel items")
    expected = tuple((family, slot) for family in qwen_probe.FAMILIES for slot in qwen_probe.SLOTS)
    if tuple((item.family, item.slot) for item in panel) != expected:
        raise ValueError("paired panel order is not exact")
    base = Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT
    arm_recipes = {"thinking": thinking_recipe, "nonthinking": nonthinking_recipe}
    arm_providers = {"thinking": thinking_provider, "nonthinking": nonthinking_provider}
    arm_paths = {"thinking": (recipe_paths or {}).get("thinking"), "nonthinking": (recipe_paths or {}).get("nonthinking")}
    stores = {
        arm: _start_store(f"{experiment_prefix}-{arm}", recipe, output_root=base, probe="paired", profile_id=arm, recipe_path=arm_paths[arm])
        for arm, recipe in arm_recipes.items()
    }
    panel_paths = {arm: persist_probe_panel(stores[arm].experiment_dir / "paired-panel.json", panel) for arm in arm_recipes}
    if tokenizer_counts is not None:
        for arm in ("thinking", "nonthinking"):
            _context_gate(panel, tokenizer_count=tokenizer_counts[arm])
    contexts = quality_contexts
    if contexts is None and quality_inputs is not None:
        contexts = prepare_quality_contexts(*quality_inputs)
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
        "jobs": 1,
        "panel_paths": {arm: path.as_posix() for arm, path in panel_paths.items()},
        "panel_sha256": {arm: _panel_sha256(path) for arm, path in panel_paths.items()},
        "call_count": len(all_calls),
        "arm_order": ["thinking", "nonthinking"],
        "calls": all_calls,
        "pairs": pairs,
        "arms": arms,
    }
    json_path, markdown_path, diagnostic_sha = _write_comparison(base, experiment_prefix, comparison)
    comparison["comparison_json"] = json_path.as_posix()
    comparison["comparison_markdown"] = markdown_path.as_posix()
    comparison["diagnostic_sha256"] = diagnostic_sha
    return comparison


__all__ = [
    "DIAGNOSTIC_PROFILE_ORDER",
    "ImmutableSelectionError",
    "PANEL_SCHEMA_VERSION",
    "ProbeCall",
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
