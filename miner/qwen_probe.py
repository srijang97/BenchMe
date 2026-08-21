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
    from . import experiment, inference, qwen, validate_response
except ImportError:  # pragma: no cover - supports ``python miner/qwen_probe.py``
    import experiment  # type: ignore
    import inference  # type: ignore
    import qwen  # type: ignore
    import validate_response  # type: ignore


if __name__ == "__main__":
    # Keep qwen_tokenizer_counts runtime-only. A top-level import could observe
    # this alias while partially initialized.
    _executing_module = sys.modules[__name__]
    sys.modules.setdefault("qwen_probe", _executing_module)
    if __package__:
        sys.modules.setdefault(f"{__package__}.qwen_probe", _executing_module)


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
DEFAULT_MAX_INPUT_TOKENS = DEFAULT_MAX_MODEL_LENGTH - DEFAULT_MAX_OUTPUT_TOKENS
EXPECTED_MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
EXPECTED_MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
EXPECTED_SERVED_MODEL_ALIAS = "benchme-qwen3.8-27b-bf16"
EXPECTED_VLLM_VERSION = "0.27.1"
EXPECTED_VLLM_COMMIT = "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
EXPECTED_RECIPE_HASH_NONTHINKING = "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80"
EXPECTED_RECIPE_HASH_THINKING = "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff"
RECIPE_SET_PROFILE_ORDER = (
    "thinking-xhigh-baseline-v2",
    "thinking-xhigh-selfcheck-v2",
    "thinking-medium-baseline-v2",
    "thinking-medium-selfcheck-v2",
    "nonthinking-v2",
)
EXPECTED_RECIPE_SET_HASHES = {
    "thinking-xhigh-baseline-v2": "aabb84ed3992ee5fcc2effb230c18efa846ad8856cdb56fc0771925182f77697",
    "thinking-xhigh-selfcheck-v2": "2c06520759445bfd6b2409474dbb47735197b51cd7cda45aec4c544d7255b599",
    "thinking-medium-baseline-v2": "05614edff0e9e76ed8e8a664463d51473c43e686071e4a78354bb7dbfdca0152",
    "thinking-medium-selfcheck-v2": "7aee35bf38512277435504d28f78b52e78e7bdab83266155dadca96f1ee0a972",
    "nonthinking-v2": "09140fe22a70161f95d17a32d732c9024e0796ab3a9832cbc18ba59d6c3933ed",
}
QWEN_SELF_CHECK_INSTRUCTION = (
    "Use the private reasoning channel to solve and verify the task. Before emitting final JSON, "
    "check that every required field is non-empty and substantive; any returned code contains no "
    "line-number gutters, diff or change markers, or Markdown fences unless explicitly requested; "
    "file and region headers exactly follow the user's contract; and the final response contains "
    "only the schema-constrained JSON."
)
_SHA256_HEX = frozenset("0123456789abcdef")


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
    panel_sha256 = hashlib.sha256(
        json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    encoded = _canonical_bytes(
        {"schema_version": 1, "panel": records, "panel_sha256": panel_sha256}
    )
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


def enforce_all_context_budgets(
    payloads: Iterable[PromptPayload],
    *,
    tokenizer: Callable[[str], int],
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    server_max_model_length: int = DEFAULT_MAX_MODEL_LENGTH,
) -> dict[str, int]:
    """Measure every unique eligible prompt before any provider is used."""

    normalized = tuple(_payload_from(item) for item in payloads)
    unique, _, _ = _unique_payloads(normalized)
    return enforce_context_budget(
        unique,
        tokenizer=tokenizer,
        max_output_tokens=max_output_tokens,
        server_max_model_length=server_max_model_length,
    )


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_non_finite_json_constant(value: str) -> Any:
    raise ValueError(f"non-finite JSON constant is not allowed: {value}")


def _read_strict_json(path: Path | str) -> Any:
    artifact_path = Path(path)
    try:
        raw = artifact_path.read_bytes()
        text = raw.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_reject_non_finite_json_constant,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise ProbeError(f"cannot read tokenizer count artifact: {artifact_path}: {exc}") from exc


def _require_exact_object_keys(value: Any, expected: set[str], name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProbeError(f"{name} must be an object")
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        details = []
        if missing:
            details.append(f"missing {missing}")
        if extra:
            details.append(f"unknown {extra}")
        raise ProbeError(f"{name} has an invalid schema: {'; '.join(details)}")
    return value


def _require_sha256(value: Any, name: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or value.lower() != value
        or any(char not in _SHA256_HEX for char in value)
    ):
        raise ProbeError(f"{name} must be a lowercase SHA-256")
    return value


def _artifact_payload_identities(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
) -> tuple[tuple[PromptPayload, ...], list[tuple[str, str]]]:
    normalized = tuple(_payload_from(item) for item in payloads)
    if not normalized:
        raise ProbeError("eligible payloads are required")
    unique, _, _ = _unique_payloads(normalized)
    identities = sorted(
        ((payload.family, payload.prompt_sha256) for payload in unique),
        key=lambda item: (FAMILIES.index(item[0]), item[1]),
    )
    return unique, identities


def _artifact_identity_rows(value: Any, name: str) -> list[tuple[str, str]]:
    if not isinstance(value, list):
        raise ProbeError(f"{name} must be an array")
    rows: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(value):
        identity = _require_exact_object_keys(
            item,
            {"family", "prompt_sha256"},
            f"{name}[{index}]",
        )
        family = identity["family"]
        if family not in FAMILIES:
            raise ProbeError(f"{name}[{index}] has an unknown family")
        digest = _require_sha256(identity["prompt_sha256"], f"{name}[{index}].prompt_sha256")
        pair = (family, digest)
        if pair in seen:
            raise ProbeError(f"{name} contains a duplicate prompt identity")
        seen.add(pair)
        rows.append(pair)
    return rows


def _validate_recipe_identity(recipe: Any) -> None:
    identity = getattr(recipe, "identity", None)
    engine = getattr(recipe, "engine", None)
    sampling = getattr(recipe, "sampling", None)
    if not isinstance(identity, Mapping) or not isinstance(engine, Mapping) or not isinstance(sampling, Mapping):
        raise ProbeError("recipe identity is missing")
    expected_identity = {
        "provider": "qwen",
        "model_repository": EXPECTED_MODEL_REPOSITORY,
        "model_revision": EXPECTED_MODEL_REVISION,
        "served_model_alias": EXPECTED_SERVED_MODEL_ALIAS,
        "precision": "BF16",
        "quantization": None,
    }
    if dict(identity) != expected_identity:
        raise ProbeError("recipe identity does not match the pinned Qwen recipe")
    if dict(engine) != {"name": "vLLM", "version": EXPECTED_VLLM_VERSION}:
        raise ProbeError("recipe engine identity does not match the pinned vLLM engine")
    if sampling.get("max_tokens") != DEFAULT_MAX_OUTPUT_TOKENS:
        raise ProbeError("recipe max_tokens does not match the fixed context contract")
    if not isinstance(sampling.get("enable_thinking"), bool):
        raise ProbeError("recipe chat-template identity is missing")


def _recipe_set_tokenizer_sha256(
    recipes: Mapping[str, Any],
    engine_commit: str = EXPECTED_VLLM_COMMIT,
) -> str:
    identity = {
        "model_repository": EXPECTED_MODEL_REPOSITORY,
        "model_revision": EXPECTED_MODEL_REVISION,
        "served_model_alias": EXPECTED_SERVED_MODEL_ALIAS,
        "engine_name": "vLLM",
        "engine_version": EXPECTED_VLLM_VERSION,
        "engine_commit": engine_commit,
        "tokenize_endpoint": "/tokenize",
        "recipe_canonical_sha256_profiles": [
            {
                "profile_id": profile_id,
                "recipe_canonical_sha256": recipes[profile_id].recipe_hash,
            }
            for profile_id in RECIPE_SET_PROFILE_ORDER
        ],
        "add_special_tokens": False,
        "chat_template_applied": True,
    }
    return hashlib.sha256(_canonical_bytes(identity)[:-1]).hexdigest()


def _validate_recipe_set_recipes(recipes: Mapping[str, Any]) -> None:
    if not isinstance(recipes, Mapping):
        raise ProbeError("recipe set must be an object")
    actual_order = tuple(recipes)
    if actual_order != RECIPE_SET_PROFILE_ORDER:
        unknown = sorted(set(actual_order) - set(RECIPE_SET_PROFILE_ORDER))
        missing = sorted(set(RECIPE_SET_PROFILE_ORDER) - set(actual_order))
        if unknown:
            raise ProbeError(f"recipe set has unknown profile IDs: {unknown}")
        if missing:
            raise ProbeError(f"recipe set is missing recipe maps: {missing}")
        raise ProbeError("recipe set profile order is not exact")

    seen_hashes: set[str] = set()
    expected_modes = {
        "thinking-xhigh-baseline-v2": (True, "xhigh", None, True),
        "thinking-xhigh-selfcheck-v2": (True, "xhigh", QWEN_SELF_CHECK_INSTRUCTION, True),
        "thinking-medium-baseline-v2": (True, "medium", None, True),
        "thinking-medium-selfcheck-v2": (True, "medium", QWEN_SELF_CHECK_INSTRUCTION, True),
        "nonthinking-v2": (False, None, None, False),
    }
    for profile_id in RECIPE_SET_PROFILE_ORDER:
        recipe = recipes[profile_id]
        if getattr(recipe, "schema_version", None) != 2:
            raise ProbeError(f"recipe {profile_id} must be schema version 2")
        recipe_hash = getattr(recipe, "recipe_hash", None)
        _require_sha256(recipe_hash, f"recipes.{profile_id}.recipe_hash")
        if recipe_hash != EXPECTED_RECIPE_SET_HASHES[profile_id]:
            raise ProbeError(f"recipe {profile_id} has the wrong canonical hash")
        if recipe_hash in seen_hashes:
            raise ProbeError("recipe set must contain unique recipe hashes")
        seen_hashes.add(recipe_hash)
        _validate_recipe_identity(recipe)
        if dict(recipe.server) != {
            "base_url_env": "BENCHME_QWEN_BASE_URL",
            "api": "openai-compatible",
            "structured_output": "json_schema",
            "structured_outputs_enable_in_reasoning": False,
            "return_token_ids": True,
        }:
            raise ProbeError(f"recipe {profile_id} has the wrong server identity")
        enable_thinking, effort, instruction, preserve = expected_modes[profile_id]
        sampling = recipe.sampling
        prompt = recipe.prompt
        if sampling["enable_thinking"] is not enable_thinking:
            raise ProbeError(f"recipe {profile_id} has the wrong enable_thinking value")
        if sampling["reasoning_effort"] != effort:
            raise ProbeError(f"recipe {profile_id} has the wrong reasoning_effort value")
        if prompt["preserve_thinking"] is not preserve:
            raise ProbeError(f"recipe {profile_id} has the wrong preserve_thinking value")
        if prompt["system_instruction"] != instruction:
            raise ProbeError(f"recipe {profile_id} has the wrong system instruction")


def load_tokenizer_counts(
    artifact_path: Path,
    *,
    recipe: Any,
    payloads: Iterable[PromptPayload],
) -> Callable[[str], int]:
    """Load exactly one validated tokenizer map from the committed artifact."""

    artifact = _read_strict_json(artifact_path)
    top = _require_exact_object_keys(
        artifact,
        {"schema_version", "created_utc", "endpoint_identity", "tokenizer", "maps"},
        "tokenizer count artifact",
    )
    if top["schema_version"] != 1 or isinstance(top["schema_version"], bool):
        raise ProbeError("tokenizer count artifact schema_version must be 1")
    if not isinstance(top["created_utc"], str) or not top["created_utc"]:
        raise ProbeError("tokenizer count artifact created_utc is required")

    endpoint = _require_exact_object_keys(
        top["endpoint_identity"],
        {"model_repository", "model_revision", "served_model_alias", "vllm_version", "vllm_commit"},
        "endpoint_identity",
    )
    expected_endpoint = {
        "model_repository": EXPECTED_MODEL_REPOSITORY,
        "model_revision": EXPECTED_MODEL_REVISION,
        "served_model_alias": EXPECTED_SERVED_MODEL_ALIAS,
        "vllm_version": EXPECTED_VLLM_VERSION,
        "vllm_commit": EXPECTED_VLLM_COMMIT,
    }
    if endpoint != expected_endpoint:
        raise ProbeError("endpoint identity does not match the pinned Qwen endpoint")

    tokenizer_identity = _require_exact_object_keys(
        top["tokenizer"],
        {"repository", "revision", "sha256"},
        "tokenizer",
    )
    if tokenizer_identity["repository"] != EXPECTED_MODEL_REPOSITORY:
        raise ProbeError("tokenizer repository identity does not match the pinned model")
    if tokenizer_identity["revision"] != EXPECTED_MODEL_REVISION:
        raise ProbeError("tokenizer revision identity does not match the pinned model")
    _require_sha256(tokenizer_identity["sha256"], "tokenizer.sha256")

    maps = _require_exact_object_keys(top["maps"], {"nonthinking", "thinking"}, "maps")
    _validate_recipe_identity(recipe)
    recipe_hash = getattr(recipe, "recipe_hash", None)
    _require_sha256(recipe_hash, "recipe.recipe_hash")
    selected_names: list[str] = []
    map_values: dict[str, dict[str, Any]] = {}
    map_hashes: set[str] = set()
    for map_name in ("nonthinking", "thinking"):
        mode = map_name == "thinking"
        current = _require_exact_object_keys(
            maps[map_name],
            {"recipe_canonical_sha256", "chat_template", "eligible_prompt_identities", "counts"},
            f"maps.{map_name}",
        )
        current_hash = _require_sha256(
            current["recipe_canonical_sha256"],
            f"maps.{map_name}.recipe_canonical_sha256",
        )
        expected_map_hash = {
            "nonthinking": EXPECTED_RECIPE_HASH_NONTHINKING,
            "thinking": EXPECTED_RECIPE_HASH_THINKING,
        }[map_name]
        if current_hash != expected_map_hash:
            raise ProbeError(f"maps.{map_name} has the wrong exact recipe hash")
        if current_hash in map_hashes:
            raise ProbeError("maps must contain unique recipe hashes")
        map_hashes.add(current_hash)
        chat_template = _require_exact_object_keys(
            current["chat_template"],
            {"enable_thinking", "add_generation_prompt"},
            f"maps.{map_name}.chat_template",
        )
        if chat_template != {"enable_thinking": mode, "add_generation_prompt": True}:
            raise ProbeError(f"maps.{map_name} has the wrong chat_template")
        if bool(getattr(recipe, "sampling")["enable_thinking"]) != mode and current_hash == recipe_hash:
            raise ProbeError("selected recipe identity does not match its chat_template")
        map_values[map_name] = current
        if current_hash == recipe_hash:
            selected_names.append(map_name)
    if len(selected_names) != 1:
        raise ProbeError("artifact must contain exactly one map for the loaded recipe hash")

    tokenizer_identity_for_hash = {
        "model_repository": EXPECTED_MODEL_REPOSITORY,
        "model_revision": EXPECTED_MODEL_REVISION,
        "served_model_alias": EXPECTED_SERVED_MODEL_ALIAS,
        "engine_name": "vLLM",
        "engine_version": EXPECTED_VLLM_VERSION,
        "engine_commit": EXPECTED_VLLM_COMMIT,
        "tokenize_endpoint": "/tokenize",
        "recipe_canonical_sha256_nonthinking": map_values["nonthinking"]["recipe_canonical_sha256"],
        "recipe_canonical_sha256_thinking": map_values["thinking"]["recipe_canonical_sha256"],
        "add_special_tokens": False,
        "chat_template_applied": True,
    }
    expected_tokenizer_sha256 = hashlib.sha256(
        json.dumps(
            tokenizer_identity_for_hash,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    if tokenizer_identity["sha256"] != expected_tokenizer_sha256:
        raise ProbeError("tokenizer.sha256 does not match the exact tokenizer identity digest")

    _, expected_identities = _artifact_payload_identities(payloads)
    expected_identity_set = set(expected_identities)
    for map_name, current in map_values.items():
        actual_identities = _artifact_identity_rows(
            current["eligible_prompt_identities"],
            f"maps.{map_name}.eligible_prompt_identities",
        )
        if actual_identities != expected_identities:
            actual_set = set(actual_identities)
            if actual_set != expected_identity_set:
                raise ProbeError(f"maps.{map_name} eligible prompt identities do not match supplied payloads")
            raise ProbeError(f"maps.{map_name} eligible prompt identities are not canonically ordered")
        counts = current["counts"]
        if not isinstance(counts, dict):
            raise ProbeError(f"maps.{map_name}.counts must be an object")
        for digest, count in counts.items():
            _require_sha256(digest, f"maps.{map_name}.counts key")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ProbeError(f"maps.{map_name}.counts values must be non-negative integers")
        expected_hashes = {digest for _, digest in expected_identities}
        if set(counts) != expected_hashes:
            raise ProbeError(f"maps.{map_name} count map does not match eligible prompt identities")

    selected = map_values[selected_names[0]]
    selected_counts = dict(selected["counts"])

    def count(prompt: str) -> int:
        if not isinstance(prompt, str):
            raise ContextBudgetError("tokenizer prompt must be text")
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if digest not in selected_counts:
            raise ContextBudgetError(f"missing measured tokenizer count for {digest}")
        return selected_counts[digest]

    return count


def load_recipe_set_tokenizer_counts(
    artifact_path: Path,
    *,
    recipes: Mapping[str, inference.InferenceRecipe],
    payloads: Iterable[PromptPayload],
) -> Mapping[str, Callable[[str], int]]:
    """Load every exact v2 recipe map from an immutable tokenizer artifact."""

    _validate_recipe_set_recipes(recipes)
    artifact = _read_strict_json(artifact_path)
    top = _require_exact_object_keys(
        artifact,
        {"schema_version", "created_utc", "endpoint_identity", "tokenizer", "maps"},
        "recipe-set tokenizer artifact",
    )
    if top["schema_version"] != 2 or isinstance(top["schema_version"], bool):
        raise ProbeError("recipe-set tokenizer artifact schema_version must be 2")
    if not isinstance(top["created_utc"], str) or not top["created_utc"]:
        raise ProbeError("recipe-set tokenizer artifact created_utc is required")

    endpoint = _require_exact_object_keys(
        top["endpoint_identity"],
        {"model_repository", "model_revision", "served_model_alias", "vllm_version", "vllm_commit"},
        "endpoint_identity",
    )
    if endpoint != {
        "model_repository": EXPECTED_MODEL_REPOSITORY,
        "model_revision": EXPECTED_MODEL_REVISION,
        "served_model_alias": EXPECTED_SERVED_MODEL_ALIAS,
        "vllm_version": EXPECTED_VLLM_VERSION,
        "vllm_commit": EXPECTED_VLLM_COMMIT,
    }:
        raise ProbeError("endpoint identity does not match the pinned Qwen endpoint")

    tokenizer_identity = _require_exact_object_keys(
        top["tokenizer"],
        {"repository", "revision", "sha256"},
        "tokenizer",
    )
    if tokenizer_identity["repository"] != EXPECTED_MODEL_REPOSITORY:
        raise ProbeError("tokenizer repository identity does not match the pinned model")
    if tokenizer_identity["revision"] != EXPECTED_MODEL_REVISION:
        raise ProbeError("tokenizer revision identity does not match the pinned model")
    _require_sha256(tokenizer_identity["sha256"], "tokenizer.sha256")

    raw_maps = top["maps"]
    if not isinstance(raw_maps, dict):
        raise ProbeError("maps must be an object")
    actual_map_keys = set(raw_maps)
    unknown_profiles = sorted(actual_map_keys - set(RECIPE_SET_PROFILE_ORDER))
    missing_profiles = sorted(set(RECIPE_SET_PROFILE_ORDER) - actual_map_keys)
    if unknown_profiles:
        raise ProbeError(f"maps has unknown profile IDs: {unknown_profiles}")
    if missing_profiles:
        raise ProbeError(f"maps has a non-exact recipe set; missing {missing_profiles}")
    maps = _require_exact_object_keys(
        raw_maps,
        set(RECIPE_SET_PROFILE_ORDER),
        "maps",
    )
    if tuple(maps) != RECIPE_SET_PROFILE_ORDER:
        raise ProbeError("recipe-set artifact profile order is not exact")

    raw_map_hashes: set[str] = set()
    for profile_id in RECIPE_SET_PROFILE_ORDER:
        raw_map = maps[profile_id]
        if not isinstance(raw_map, dict) or "recipe_canonical_sha256" not in raw_map:
            continue
        raw_hash = _require_sha256(
            raw_map["recipe_canonical_sha256"],
            f"maps.{profile_id}.recipe_canonical_sha256",
        )
        if raw_hash in raw_map_hashes:
            raise ProbeError("recipe set maps must contain unique recipe hashes")
        raw_map_hashes.add(raw_hash)

    _unique_payloads, expected_identities = _artifact_payload_identities(payloads)
    expected_hashes = {prompt_sha256 for _, prompt_sha256 in expected_identities}
    seen_hashes: set[str] = set()
    counters: dict[str, Callable[[str], int]] = {}
    for profile_id in RECIPE_SET_PROFILE_ORDER:
        recipe = recipes.get(profile_id)
        if recipe is None:
            raise ProbeError(f"recipe set is missing recipe map {profile_id}")
        current = _require_exact_object_keys(
            maps[profile_id],
            {
                "recipe_canonical_sha256",
                "message_template",
                "chat_template_kwargs",
                "reasoning_effort",
                "eligible_prompt_identities",
                "counts",
            },
            f"maps.{profile_id}",
        )
        current_hash = _require_sha256(
            current["recipe_canonical_sha256"],
            f"maps.{profile_id}.recipe_canonical_sha256",
        )
        if current_hash != recipe.recipe_hash:
            raise ProbeError(f"maps.{profile_id} recipe hash does not match loaded recipe")
        if current_hash in seen_hashes:
            raise ProbeError("recipe set maps must contain unique recipe hashes")
        seen_hashes.add(current_hash)

        expected_messages = qwen.recipe_messages(recipe, "prompt")
        message_template = _require_exact_object_keys(
            current["message_template"],
            {"roles", "system_instruction_sha256", "user_content_identity"},
            f"maps.{profile_id}.message_template",
        )
        if message_template["roles"] != [message["role"] for message in expected_messages]:
            raise ProbeError(f"maps.{profile_id} message roles do not match the recipe")
        expected_system_hash = qwen.recipe_message_provenance(recipe, "prompt")[
            "system_instruction_sha256"
        ]
        if message_template["system_instruction_sha256"] != expected_system_hash:
            raise ProbeError(f"maps.{profile_id} system instruction hash does not match the recipe")
        if message_template["user_content_identity"] != "prompt_sha256":
            raise ProbeError(f"maps.{profile_id} user content identity is not prompt_sha256")

        kwargs = _require_exact_object_keys(
            current["chat_template_kwargs"],
            {"enable_thinking", "preserve_thinking"},
            f"maps.{profile_id}.chat_template_kwargs",
        )
        if any(type(kwargs[key]) is not bool for key in ("enable_thinking", "preserve_thinking")):
            raise ProbeError(f"maps.{profile_id} chat-template kwargs must be booleans")
        if kwargs != {
            "enable_thinking": recipe.sampling["enable_thinking"],
            "preserve_thinking": recipe.prompt["preserve_thinking"],
        }:
            raise ProbeError(f"maps.{profile_id} chat-template kwargs do not match the recipe")
        if current["reasoning_effort"] != recipe.sampling["reasoning_effort"]:
            raise ProbeError(f"maps.{profile_id} reasoning_effort does not match the recipe")

        actual_identities = _artifact_identity_rows(
            current["eligible_prompt_identities"],
            f"maps.{profile_id}.eligible_prompt_identities",
        )
        if actual_identities != expected_identities:
            actual_set = set(actual_identities)
            if actual_set != set(expected_identities):
                raise ProbeError(f"maps.{profile_id} eligible prompt identities do not match supplied payloads")
            raise ProbeError(f"maps.{profile_id} eligible prompt identities are not canonically ordered")

        counts = current["counts"]
        if not isinstance(counts, dict):
            raise ProbeError(f"maps.{profile_id}.counts must be an object")
        for digest, count in counts.items():
            _require_sha256(digest, f"maps.{profile_id}.counts key")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ProbeError(f"maps.{profile_id}.counts values must be non-negative integers")
            if count > DEFAULT_MAX_INPUT_TOKENS:
                raise ContextBudgetError(
                    "context budget exceeded for %s: %d input tokens + %d output tokens > %d model tokens"
                    % (digest, count, DEFAULT_MAX_OUTPUT_TOKENS, DEFAULT_MAX_MODEL_LENGTH)
                )
        if set(counts) != expected_hashes:
            raise ProbeError(f"maps.{profile_id} count map does not match eligible prompt identities")
        selected_counts = dict(counts)

        def count(prompt: str, *, _counts=selected_counts) -> int:
            if not isinstance(prompt, str):
                raise ContextBudgetError("tokenizer prompt must be text")
            digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            if digest not in _counts:
                raise ContextBudgetError(f"missing measured tokenizer count for {digest}")
            return _counts[digest]

        counters[profile_id] = count

    expected_tokenizer_sha = _recipe_set_tokenizer_sha256(recipes)
    if tokenizer_identity["sha256"] != expected_tokenizer_sha:
        raise ProbeError("tokenizer.sha256 does not match the exact recipe-set identity digest")
    return counters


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
    probe_kind: str,
    provider: Any = None,
    base_url: str | None = None,
    clock: Callable[[], Any] | None = None,
) -> ProbeStore:
    if probe_kind not in {"longest", "concurrency"}:
        raise ProbeError("probe_kind must be exactly 'longest' or 'concurrency'")
    experiment.validate_experiment_id(experiment_id)
    base = Path(output_root) if output_root is not None else experiment.DEFAULT_OUTPUT_ROOT
    root = base / experiment_id
    run_id = experiment.new_run_id()
    run_dir = root / "runs" / run_id
    probe_dir = root / "probes" / f"{probe_kind}-{run_id}"
    raw_dir = run_dir / "raw"
    for directory in (run_dir, raw_dir, probe_dir):
        directory.mkdir(parents=True, exist_ok=False)
    run_json = run_dir / "run.json"
    server = {"endpoint": getattr(provider, "endpoint", None)}
    if base_url is not None:
        server["base_url"] = base_url
    record = {
        "schema_version": 1,
        "experiment_id": experiment_id,
        "run_id": run_id,
        "probe": probe_kind,
        "started_at": _utc_value(clock),
        "ended_at": None,
        "requested_jobs": None,
        "instance_price_usd_per_hour": None,
        "command_args": [],
        "server": server,
    }
    record = experiment._redact_value(record)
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


def _longest_result_value(result: Any, name: str) -> Any:
    value = _value(result, name)
    if value is not None:
        return value
    for attempt in reversed(_result_attempts(result)):
        attempt_value = attempt.get(name)
        if attempt_value is not None:
            return attempt_value
    return None


def _status_or_unknown(value: Any) -> str:
    return value if isinstance(value, str) and value else "unknown"


def _longest_stop(result: Any, job: ProbeJob) -> dict[str, Any] | None:
    reason = _stop_reason(result)
    finish_reason = _longest_result_value(result, "finish_reason")
    failure = _longest_result_value(result, "failure")
    validation_ok = _longest_result_value(result, "validation_ok")
    if reason is None:
        if finish_reason != "stop":
            reason = "finish_reason_not_stop"
        elif failure in {"invalid", "apparatus"}:
            reason = failure
        elif validation_ok is False:
            reason = "validation_failed"
    if reason is None:
        return None
    return {
        "sequence": job.sequence,
        "family": job.family,
        "request_id": job.request_id,
        "reason": reason,
        "outcome": _status_or_unknown(_longest_result_value(result, "outcome")),
        "failure": _status_or_unknown(failure),
        "finish_reason": _status_or_unknown(finish_reason),
    }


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
    base_url: str | None = None,
) -> dict[str, Any]:
    levels = validate_levels(levels)
    panel = build_fixed_panel(payloads)
    counts = enforce_context_budget(
        (item.payload for item in panel),
        tokenizer=tokenizer,
        max_output_tokens=max_output_tokens,
        server_max_model_length=max_model_length,
    )
    store = _make_probe_store(
        experiment_id,
        output_root,
        probe_kind="concurrency",
        provider=provider,
        base_url=base_url,
        clock=clock,
    )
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


def longest_payloads_by_family(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
) -> tuple[PromptPayload, ...]:
    """Select one deterministic longest eligible payload in family order."""

    normalized = ensure_pilot_payloads(payloads)
    unique, _, _ = _unique_payloads(normalized)
    selected: list[PromptPayload] = []
    for family in FAMILIES:
        family_payloads = [payload for payload in unique if payload.family == family]
        if not family_payloads:
            raise ProbeError(f"longest smoke is missing eligible family: {family}")
        selected.append(
            max(
                family_payloads,
                key=lambda item: (
                    item.utf8_byte_length,
                    item.prompt_sha256,
                    _canonical_tie_key(item),
                ),
            )
        )
    return tuple(selected)


def run_longest(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
    *,
    provider: Any,
    tokenizer: Any,
    max_model_length: int = DEFAULT_MAX_MODEL_LENGTH,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    experiment_id: str = "qwen-longest",
    output_root: Path | str | None = None,
    clock: Callable[[], Any] | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    normalized = ensure_pilot_payloads(payloads)
    counts = enforce_all_context_budgets(
        normalized,
        tokenizer=tokenizer,
        max_output_tokens=max_output_tokens,
        server_max_model_length=max_model_length,
    )
    payloads_by_family = longest_payloads_by_family(normalized)
    store = _make_probe_store(
        experiment_id,
        output_root,
        probe_kind="longest",
        provider=provider,
        base_url=base_url,
        clock=clock,
    )
    items = tuple(PanelItem(payload, "longest", 1) for payload in payloads_by_family)
    selected_path = persist_panel(store.probe_dir / "selected.json", items)
    recipe_hash = getattr(getattr(provider, "recipe", None), "recipe_hash", "0" * 64)
    results: list[Any] = []
    stop = None
    for sequence, item in enumerate(items):
        job = ProbeJob(item, 1, sequence, experiment.new_request_id())
        result = _invoke_provider(provider, job, recipe_hash)
        results.append(result)
        rows = _normalise_attempt_rows(
            store,
            job,
            result,
            inference.canonical_sha256(validate_response.json_schema_for(item.family)),
            recipe_hash,
            clock=clock,
        )
        experiment.append_attempts(store.calls_jsonl, rows)
        stop = _longest_stop(result, job)
        if stop is not None:
            break
    outcomes = [
        _status_or_unknown(_longest_result_value(result, "outcome"))
        for result in results
    ]
    failures = [
        _longest_result_value(result, "failure")
        for result in results
    ]
    output = {
        "schema_version": 1,
        "experiment_id": experiment_id,
        "run_id": store.run_id,
        "selected_panel": selected_path.as_posix(),
        "selected_payload_sha256": [payload.prompt_sha256 for payload in payloads_by_family],
        "selected_families": [payload.family for payload in payloads_by_family],
        "context_tokens": counts,
        "outcomes": outcomes,
        "failures": failures,
        "outcome": outcomes[-1] if outcomes and len(set(outcomes)) == 1 else "mixed",
        "failure": failures[0] if failures and all(value == failures[0] for value in failures) else "mixed",
        "stop": stop,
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


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, Mapping):
        return {str(key): _json_safe(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(child) for child in value]
    return value


def _pilot_payloads(path: Path, alternate_specs: Path | None) -> tuple[PromptPayload, ...]:
    if alternate_specs is None:
        raise ProbeError("current frozen alternate source is required for the full concurrency panel")
    try:
        from . import qwen_tokenizer_counts
    except ImportError:  # pragma: no cover - script-style execution path
        import qwen_tokenizer_counts  # type: ignore
    return qwen_tokenizer_counts.derive_eligible_payloads(path, alternate_specs)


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
        command.add_argument("--output-root", default=None)
        command.set_defaults(command_handler=name)
    concurrency = subparsers.choices["concurrency"]
    concurrency.add_argument("--levels", nargs="+", type=int, default=list(APPROVED_LEVELS))

    tripwire = subparsers.add_parser("tripwire", help="run exactly one corrected-serving thinking tripwire")
    tripwire.add_argument("--recipe", required=True)
    tripwire.add_argument("--experiment-id", required=True)
    tripwire.add_argument("--capsules", required=True)
    tripwire.add_argument("--alternate-specs", required=True)
    tripwire.add_argument("--tokenizer-counts", required=True)
    tripwire.add_argument("--output-root", required=True)
    tripwire.set_defaults(command_handler="tripwire")

    diagnostic = subparsers.add_parser("diagnostic", help="run the four-profile twelve-call diagnostic")
    diagnostic.add_argument("--recipe-set", required=True)
    diagnostic.add_argument("--experiment-prefix", required=True)
    diagnostic.add_argument("--capsules", required=True)
    diagnostic.add_argument("--alternate-specs", required=True)
    diagnostic.add_argument("--tokenizer-counts", required=True)
    diagnostic.add_argument("--output-root", required=True)
    diagnostic.set_defaults(command_handler="diagnostic")

    select = subparsers.add_parser("select", help="freeze one eligible diagnostic profile")
    select.add_argument("--diagnostic", required=True)
    select.add_argument("--profile-id", required=True)
    select.add_argument("--recipe", required=True)
    select.add_argument("--selection-experiment-id", required=True)
    select.add_argument("--selection-output-root", required=True)
    select.set_defaults(command_handler="select")

    paired = subparsers.add_parser("paired", help="run the serial nine-prompt paired smoke")
    paired.add_argument("--thinking-recipe", required=True)
    paired.add_argument("--nonthinking-recipe", required=True)
    paired.add_argument("--selection", required=True)
    paired.add_argument("--experiment-prefix", required=True)
    paired.add_argument("--capsules", required=True)
    paired.add_argument("--alternate-specs", required=True)
    paired.add_argument("--tokenizer-counts", required=True)
    paired.add_argument("--output-root", required=True)
    paired.set_defaults(command_handler="paired")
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
    client = qwen.QwenClient(recipe, base_url=endpoint)
    client._benchme_raw_base_url = endpoint
    return client


def _load_recipe_set_manifest(path: Path | str) -> tuple[dict[str, Any], dict[str, Path]]:
    manifest_path = Path(path)
    try:
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ProbeError(f"cannot read recipe-set manifest: {manifest_path}: {exc}") from exc
    if not isinstance(document, dict) or document.get("schema_version") != 2:
        raise ProbeError("recipe-set manifest schema_version must be 2")
    profiles = document.get("profiles")
    control = document.get("nonthinking_control")
    if not isinstance(profiles, list) or not isinstance(control, dict):
        raise ProbeError("recipe-set manifest must contain profiles and nonthinking_control")
    entries = profiles + [control]
    if [entry.get("profile_id") for entry in profiles] != list(RECIPE_SET_PROFILE_ORDER[:4]):
        raise ProbeError("recipe-set manifest profile order is not exact")
    recipes: dict[str, Any] = {}
    paths: dict[str, Path] = {}
    root = Path(__file__).resolve().parents[1]
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"profile_id", "recipe_path", "recipe_canonical_sha256"}:
            raise ProbeError("recipe-set manifest entry schema is not exact")
        profile_id = entry["profile_id"]
        if profile_id in recipes or profile_id not in RECIPE_SET_PROFILE_ORDER:
            raise ProbeError("recipe-set manifest contains an unknown or duplicate profile")
        recipe_path = Path(entry["recipe_path"])
        if not recipe_path.is_absolute():
            recipe_path = root / recipe_path
        recipe = inference.load_recipe(recipe_path)
        if recipe.recipe_hash != entry["recipe_canonical_sha256"]:
            raise ProbeError(f"recipe-set manifest hash mismatch for {profile_id}")
        recipes[profile_id] = recipe
        paths[profile_id] = recipe_path
    _validate_recipe_set_recipes(recipes)
    return recipes, paths


def _load_recipe_tokenizer(
    artifact_path: Path | str,
    *,
    recipe: Any,
    payloads: Iterable[PromptPayload],
) -> Callable[[str], int]:
    artifact = _read_strict_json(artifact_path)
    if isinstance(artifact, dict) and artifact.get("schema_version") == 2:
        root = Path(__file__).resolve().parents[1]
        recipes: dict[str, Any] = {}
        for profile_id in RECIPE_SET_PROFILE_ORDER:
            recipe_file = {
                "thinking-xhigh-baseline-v2": "qwen3.8-27b-bf16-thinking-xhigh-v2.json",
                "thinking-xhigh-selfcheck-v2": "qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json",
                "thinking-medium-baseline-v2": "qwen3.8-27b-bf16-thinking-medium-v2.json",
                "thinking-medium-selfcheck-v2": "qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json",
                "nonthinking-v2": "qwen3.8-27b-bf16-nonthinking-v2.json",
            }[profile_id]
            recipes[profile_id] = inference.load_recipe(root / "recipes" / recipe_file)
        counters = load_recipe_set_tokenizer_counts(Path(artifact_path), recipes=recipes, payloads=payloads)
        for profile_id, loaded_recipe in recipes.items():
            if loaded_recipe.recipe_hash == recipe.recipe_hash:
                return counters[profile_id]
        raise ProbeError("tokenizer recipe-set artifact does not contain the requested recipe")
    return load_tokenizer_counts(Path(artifact_path), recipe=recipe, payloads=payloads)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "synthetic":
        _print_utf8(json.dumps({"schema_version": 1, "round_trips": synthetic_round_trips()}, ensure_ascii=False, sort_keys=True) + "\n")
        return 0
    if args.command == "select":
        try:
            from . import qwen_thinking_probe
        except ImportError:  # pragma: no cover
            import qwen_thinking_probe  # type: ignore
        path = qwen_thinking_probe.freeze_selection(
            args.diagnostic,
            args.profile_id,
            recipe_path=args.recipe,
            selection_experiment_id=args.selection_experiment_id,
            selection_output_root=args.selection_output_root,
        )
        _print_utf8(json.dumps({"selection": str(path)}, sort_keys=True) + "\n")
        return 0

    try:
        from . import qwen_thinking_probe
    except ImportError:  # pragma: no cover
        import qwen_thinking_probe  # type: ignore

    if args.command == "tripwire":
        payloads = _pilot_payloads(Path(args.capsules), Path(args.alternate_specs))
        recipe = inference.load_recipe(args.recipe)
        tokenizer = _load_recipe_tokenizer(args.tokenizer_counts, recipe=recipe, payloads=payloads)
        enforce_all_context_budgets(
            payloads,
            tokenizer=tokenizer,
            max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            server_max_model_length=DEFAULT_MAX_MODEL_LENGTH,
        )
        result = qwen_thinking_probe.run_tripwire(
            payloads,
            recipe=recipe,
            provider_factory=lambda: _runtime_provider(args.recipe),
            tokenizer=tokenizer,
            experiment_id=args.experiment_id,
            output_root=args.output_root,
            recipe_path=args.recipe,
        )
        _print_utf8(json.dumps(_json_safe(result), ensure_ascii=False, sort_keys=True) + "\n")
        return 0 if result["eligible"] else 1

    if args.command == "diagnostic":
        payloads = _pilot_payloads(Path(args.capsules), Path(args.alternate_specs))
        all_recipes, recipe_paths = _load_recipe_set_manifest(args.recipe_set)
        recipes = {profile: all_recipes[profile] for profile in qwen_thinking_probe.DIAGNOSTIC_PROFILE_ORDER}
        counters = load_recipe_set_tokenizer_counts(Path(args.tokenizer_counts), recipes=all_recipes, payloads=payloads)
        panel = qwen_thinking_probe.select_diagnostic_panel(payloads)
        for profile in qwen_thinking_probe.DIAGNOSTIC_PROFILE_ORDER:
            enforce_context_budget(
                panel,
                tokenizer=counters[profile],
                max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
                server_max_model_length=DEFAULT_MAX_MODEL_LENGTH,
            )
        quality_inputs = (
            qwen_thinking_probe.generate.load_pilot_capsules(args.capsules),
            qwen_thinking_probe.generate.record.read_all(qwen_thinking_probe.generate.record.VALIDATED),
            qwen_thinking_probe.generate._load_frozen_alternate_source(args.alternate_specs),
        )
        result = qwen_thinking_probe.run_diagnostic(
            payloads,
            recipes=recipes,
            provider_factories={
                profile: (lambda profile=profile: _runtime_provider(str(recipe_paths[profile])))
                for profile in recipes
            },
            tokenizer_counts={profile: counters[profile] for profile in recipes},
            experiment_prefix=args.experiment_prefix,
            output_root=args.output_root,
            recipe_paths={profile: recipe_paths[profile] for profile in recipes},
            quality_inputs=quality_inputs,
            quality_source_paths={
                "capsules": args.capsules,
                "validated": qwen_thinking_probe.generate.record.VALIDATED,
                "alternate": args.alternate_specs,
            },
        )
        _print_utf8(json.dumps(_json_safe(result), ensure_ascii=False, sort_keys=True) + "\n")
        return 0 if result["eligible_profiles"] else 1

    if args.command == "paired":
        payloads = _pilot_payloads(Path(args.capsules), Path(args.alternate_specs))
        thinking_recipe = inference.load_recipe(args.thinking_recipe)
        nonthinking_recipe = inference.load_recipe(args.nonthinking_recipe)
        qwen_thinking_probe._validate_paired_selection(
            args.selection,
            thinking_recipe=thinking_recipe,
            nonthinking_recipe=nonthinking_recipe,
        )
        manifest_path = Path(__file__).resolve().parents[1] / "docs" / "miner" / "2026-08-20-qwen-thinking-recipe-set.json"
        all_recipes, _recipe_paths = _load_recipe_set_manifest(manifest_path)
        counters = load_recipe_set_tokenizer_counts(Path(args.tokenizer_counts), recipes=all_recipes, payloads=payloads)
        selection = _read_strict_json(args.selection)
        profile = selection["profile_id"]
        panel = qwen_thinking_probe.select_paired_panel(payloads)
        enforce_context_budget(panel, tokenizer=counters[profile], max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS, server_max_model_length=DEFAULT_MAX_MODEL_LENGTH)
        enforce_context_budget(panel, tokenizer=counters["nonthinking-v2"], max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS, server_max_model_length=DEFAULT_MAX_MODEL_LENGTH)
        quality_inputs = (
            qwen_thinking_probe.generate.load_pilot_capsules(args.capsules),
            qwen_thinking_probe.generate.record.read_all(qwen_thinking_probe.generate.record.VALIDATED),
            qwen_thinking_probe.generate._load_frozen_alternate_source(args.alternate_specs),
        )
        quality_contexts = qwen_thinking_probe.prepare_quality_contexts(*quality_inputs)
        result = qwen_thinking_probe.run_paired_smoke(
            panel,
            thinking_recipe=thinking_recipe,
            nonthinking_recipe=nonthinking_recipe,
            provider_factories={
                "thinking": lambda: _runtime_provider(args.thinking_recipe),
                "nonthinking": lambda: _runtime_provider(args.nonthinking_recipe),
            },
            selection_path=args.selection,
            experiment_prefix=args.experiment_prefix,
            output_root=args.output_root,
            recipe_paths={"thinking": args.thinking_recipe, "nonthinking": args.nonthinking_recipe},
            tokenizer_counts={"thinking": counters[profile], "nonthinking": counters["nonthinking-v2"]},
            quality_contexts=quality_contexts,
        )
        _print_utf8(json.dumps(_json_safe(result), ensure_ascii=False, sort_keys=True) + "\n")
        return 0 if all(arm["eligible"] for arm in result["arms"].values()) else 1

    payloads = _pilot_payloads(Path(args.capsules), Path(args.alternate_specs))
    if args.command in {"longest", "concurrency"}:
        recipe = inference.load_recipe(args.recipe)
        tokenizer = (
            _load_recipe_tokenizer(args.tokenizer_counts, recipe=recipe, payloads=payloads)
            if args.command == "tripwire"
            else load_tokenizer_counts(Path(args.tokenizer_counts), recipe=recipe, payloads=payloads)
        )
        enforce_all_context_budgets(
            payloads,
            tokenizer=tokenizer,
            max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            server_max_model_length=DEFAULT_MAX_MODEL_LENGTH,
        )
        provider = _runtime_provider(args.recipe)
        base_url = getattr(provider, "_benchme_raw_base_url", None)
    else:
        try:
            from . import qwen_thinking_probe
        except ImportError:  # pragma: no cover
            import qwen_thinking_probe  # type: ignore

        if args.command == "diagnostic":
            all_recipes, recipe_paths = _load_recipe_set_manifest(args.recipe_set)
            recipes = {profile: all_recipes[profile] for profile in qwen_thinking_probe.DIAGNOSTIC_PROFILE_ORDER}
            counters = load_recipe_set_tokenizer_counts(Path(args.tokenizer_counts), recipes=all_recipes, payloads=payloads)
            for profile in qwen_thinking_probe.DIAGNOSTIC_PROFILE_ORDER:
                enforce_context_budget(
                    qwen_thinking_probe.select_diagnostic_panel(payloads),
                    tokenizer=counters[profile],
                    max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
                    server_max_model_length=DEFAULT_MAX_MODEL_LENGTH,
                )
            providers = {profile: _runtime_provider(str(recipe_paths[profile])) for profile in recipes}
            quality_inputs = (
                qwen_thinking_probe.generate.load_pilot_capsules(args.capsules),
                qwen_thinking_probe.generate.record.read_all(qwen_thinking_probe.generate.record.VALIDATED),
                qwen_thinking_probe.generate._load_frozen_alternate_source(args.alternate_specs),
            )
            result = qwen_thinking_probe.run_diagnostic(
                payloads,
                recipes=recipes,
                providers=providers,
                tokenizer_counts={profile: counters[profile] for profile in recipes},
                experiment_prefix=args.experiment_prefix,
                output_root=args.output_root,
                recipe_paths={profile: recipe_paths[profile] for profile in recipes},
                quality_inputs=quality_inputs,
                quality_source_paths={
                    "capsules": args.capsules,
                    "validated": qwen_thinking_probe.generate.record.VALIDATED,
                    "alternate": args.alternate_specs,
                },
            )
            _print_utf8(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            return 0 if result["eligible_profiles"] else 1

        if args.command == "paired":
            thinking_recipe = inference.load_recipe(args.thinking_recipe)
            nonthinking_recipe = inference.load_recipe(args.nonthinking_recipe)
            selection = _read_strict_json(args.selection)
            if selection.get("recipe_sha256") != thinking_recipe.recipe_hash:
                raise ProbeError("selection recipe hash does not match paired thinking recipe")
            all_recipes, _recipe_paths = _load_recipe_set_manifest(
                Path(__file__).resolve().parents[1] / "docs" / "miner" / "2026-08-20-qwen-thinking-recipe-set.json"
            )
            counters = load_recipe_set_tokenizer_counts(Path(args.tokenizer_counts), recipes=all_recipes, payloads=payloads)
            panel = qwen_thinking_probe.select_paired_panel(payloads)
            enforce_context_budget(panel, tokenizer=counters[selection["profile_id"]], max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS, server_max_model_length=DEFAULT_MAX_MODEL_LENGTH)
            enforce_context_budget(panel, tokenizer=counters["nonthinking-v2"], max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS, server_max_model_length=DEFAULT_MAX_MODEL_LENGTH)
            thinking_provider = _runtime_provider(args.thinking_recipe)
            nonthinking_provider = _runtime_provider(args.nonthinking_recipe)
            quality_inputs = (
                qwen_thinking_probe.generate.load_pilot_capsules(args.capsules),
                qwen_thinking_probe.generate.record.read_all(qwen_thinking_probe.generate.record.VALIDATED),
                qwen_thinking_probe.generate._load_frozen_alternate_source(args.alternate_specs),
            )
            result = qwen_thinking_probe.run_paired_smoke(
                panel,
                thinking_recipe=thinking_recipe,
                nonthinking_recipe=nonthinking_recipe,
                thinking_provider=thinking_provider,
                nonthinking_provider=nonthinking_provider,
                experiment_prefix=args.experiment_prefix,
                output_root=args.output_root,
                recipe_paths={"thinking": args.thinking_recipe, "nonthinking": args.nonthinking_recipe},
                selection_path=args.selection,
                tokenizer_counts={"thinking": counters[selection["profile_id"]], "nonthinking": counters["nonthinking-v2"]},
                quality_inputs=quality_inputs,
            )
            _print_utf8(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            return 0 if all(arm["eligible"] for arm in result["arms"].values()) else 1

        raise ProbeError(f"unsupported Qwen thinking command: {args.command}")

    base_url = getattr(provider, "_benchme_raw_base_url", None)
    if args.command == "tripwire":
        try:
            from . import qwen_thinking_probe
        except ImportError:  # pragma: no cover
            import qwen_thinking_probe  # type: ignore
        result = qwen_thinking_probe.run_tripwire(
            payloads,
            recipe=recipe,
            provider=provider,
            tokenizer=tokenizer,
            experiment_id=args.experiment_id,
            output_root=args.output_root,
            recipe_path=args.recipe,
        )
        _print_utf8(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
        return 0 if result["eligible"] else 1
    if args.command == "longest":
        result = run_longest(
            payloads,
            provider=provider,
            tokenizer=tokenizer,
            max_model_length=DEFAULT_MAX_MODEL_LENGTH,
            max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            experiment_id=args.experiment_id,
            output_root=args.output_root,
            base_url=base_url,
        )
    else:
        result = run_concurrency(
            payloads,
            levels=args.levels,
            provider=provider,
            tokenizer=tokenizer,
            max_model_length=DEFAULT_MAX_MODEL_LENGTH,
            max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            experiment_id=args.experiment_id,
            output_root=args.output_root,
            base_url=base_url,
        )
    _print_utf8(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
    if args.command == "longest" and _value(result, "stop") is not None:
        return 1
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
    "enforce_all_context_budgets",
    "ensure_pilot_payloads",
    "load_tokenizer_counts",
    "longest_payload",
    "longest_payloads_by_family",
    "load_recipe_set_tokenizer_counts",
    "main",
    "persist_panel",
    "run_concurrency",
    "run_longest",
    "select_extremes",
    "synthetic_round_trips",
    "validate_levels",
]
