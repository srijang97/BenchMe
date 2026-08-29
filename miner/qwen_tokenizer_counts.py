"""Create the provider-neutral Qwen tokenizer-count artifact.

This module is deliberately narrower than :mod:`qwen_probe`: it derives the
frozen prompt population, audits the running vLLM identity, measures the two
chat-template modes through ``/tokenize``, and writes one exclusive artifact.
It never calls a generation endpoint.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import urllib.request
from typing import Any, Callable, Iterable, Mapping

try:
    from . import generate, inference, prompts, qwen, qwen_probe, record
except ImportError:  # pragma: no cover - supports ``python miner/qwen_tokenizer_counts.py``
    import generate  # type: ignore
    import inference  # type: ignore
    import prompts  # type: ignore
    import qwen  # type: ignore
    import qwen_probe  # type: ignore
    import record  # type: ignore


MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
SERVED_MODEL_ALIAS = "benchme-qwen3.8-27b-bf16"
VLLM_VERSION = "0.27.1"
VLLM_COMMIT = "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
NONTHINKING_RECIPE_HASH = "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80"
THINKING_RECIPE_HASH = "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff"
EXPECTED_PILOT_COUNT = 30
EXPECTED_SPEC_COUNT = 30
EXPECTED_SEMANTIC_COUNT = 120
EXPECTED_ALTERNATE_COUNT = 36
EXPECTED_MODEL_LENGTH = 131_072
REQUEST_TIMEOUT_SECONDS = 900

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CAPSULE_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_EXPECTED_TOKENIZER_IDENTITY_KEYS = {
    "model_repository",
    "model_revision",
    "served_model_alias",
    "engine_name",
    "engine_version",
    "engine_commit",
    "tokenize_endpoint",
    "recipe_canonical_sha256_nonthinking",
    "recipe_canonical_sha256_thinking",
    "add_special_tokens",
    "chat_template_applied",
}

ROOT = Path(__file__).resolve().parent
BENCH_ROOT = ROOT.parent
DEFAULT_PILOT_PATH = BENCH_ROOT / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
DEFAULT_ALTERNATE_PATH = BENCH_ROOT / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json"
DEFAULT_OUTPUT_PATH = BENCH_ROOT / "docs" / "miner" / "2026-08-20-qwen-tokenizer-counts.json"


@dataclass(frozen=True)
class PromptIdentity:
    """The family-aware identity stored in each artifact map."""

    family: str
    prompt_sha256: str

    def __post_init__(self) -> None:
        if self.family not in qwen_probe.FAMILIES:
            raise qwen_probe.ProbeError(f"unknown payload family: {self.family}")
        if not _SHA256_RE.fullmatch(self.prompt_sha256):
            raise qwen_probe.ProbeError("prompt identity has a malformed SHA-256 key")


def _probe_error(message: str, cause: BaseException | None = None) -> None:
    error = qwen_probe.ProbeError(message)
    if cause is None:
        raise error
    raise error from cause


def _reject_duplicate_keys(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_nonfinite(value: str) -> Any:
    raise ValueError(f"non-finite JSON value is not allowed: {value}")


def _strict_json(raw: bytes, label: str) -> Any:
    if not isinstance(raw, (bytes, bytearray)):
        _probe_error(f"{label} response body must be UTF-8 bytes")
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError as exc:
        _probe_error(f"{label} response is not valid UTF-8", exc)
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite,
        )
    except (TypeError, ValueError, UnicodeError) as exc:
        _probe_error(f"invalid {label} JSON: {exc}", exc)


def _response_status(response: Any) -> int | None:
    status = getattr(response, "status", None)
    if status is None and hasattr(response, "getcode"):
        status = response.getcode()
    return status


def _request_json(opener: Callable[..., Any], request: urllib.request.Request, label: str) -> tuple[Any, bytes]:
    try:
        with opener(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            status = _response_status(response)
            raw = response.read()
    except qwen_probe.ProbeError:
        raise
    except Exception as exc:
        _probe_error(f"{label} request failed: {exc}", exc)
    if status not in (None, 200):
        _probe_error(f"{label} request returned HTTP {status}")
    parsed = _strict_json(raw, label)
    if not isinstance(parsed, dict):
        _probe_error(f"{label} response must be a JSON object")
    return parsed, bytes(raw)


def _endpoint_root(base_url: str) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        _probe_error("base_url must be a non-empty string")
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3].rstrip("/")
    if not root:
        _probe_error("base_url must contain an endpoint root")
    return root


def _route(root: str, suffix: str) -> str:
    return root + suffix


def _normalise_utc(clock: Callable[[], datetime]) -> str:
    value = clock()
    if not isinstance(value, datetime):
        _probe_error("clock must return a datetime")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _mapping_value(section: Any, key: str, label: str) -> Any:
    if not isinstance(section, Mapping):
        _probe_error(f"{label} must be an object")
    if key not in section:
        _probe_error(f"{label} is missing {key}")
    return section[key]


def _validate_recipe(recipe: Any, *, expected_hash: str, enable_thinking: bool, label: str) -> None:
    actual_hash = getattr(recipe, "recipe_hash", None)
    if actual_hash != expected_hash:
        _probe_error(f"{label} is not the committed Qwen recipe")
    identity = getattr(recipe, "identity", None)
    expected_identity = {
        "provider": "qwen",
        "model_repository": MODEL_REPOSITORY,
        "model_revision": MODEL_REVISION,
        "served_model_alias": SERVED_MODEL_ALIAS,
        "precision": "BF16",
        "quantization": None,
    }
    if identity != expected_identity:
        _probe_error(f"{label} has the wrong model identity")
    engine = getattr(recipe, "engine", None)
    if engine != {"name": "vLLM", "version": VLLM_VERSION}:
        _probe_error(f"{label} has the wrong engine identity")
    server = getattr(recipe, "server", None)
    if server != {
        "base_url_env": "BENCHME_QWEN_BASE_URL",
        "api": "openai-compatible",
        "structured_output": "json_schema",
    }:
        _probe_error(f"{label} has the wrong server identity")
    sampling = getattr(recipe, "sampling", None)
    if _mapping_value(sampling, "enable_thinking", f"{label}.sampling") is not enable_thinking:
        _probe_error(f"{label} has the wrong chat-template mode")
    if _mapping_value(sampling, "max_tokens", f"{label}.sampling") != 65_536:
        _probe_error(f"{label} has the wrong max_tokens")


def _validate_recipe_pair(nonthinking_recipe: Any, thinking_recipe: Any, engine_commit: str) -> None:
    if engine_commit != VLLM_COMMIT:
        _probe_error("engine commit is not the pinned vLLM commit")
    _validate_recipe(
        nonthinking_recipe,
        expected_hash=NONTHINKING_RECIPE_HASH,
        enable_thinking=False,
        label="nonthinking recipe",
    )
    _validate_recipe(
        thinking_recipe,
        expected_hash=THINKING_RECIPE_HASH,
        enable_thinking=True,
        label="thinking recipe",
    )
    if nonthinking_recipe.recipe_hash == thinking_recipe.recipe_hash:
        _probe_error("tokenizer recipes must have distinct canonical hashes")


def _canonical_provenance(payload: Any) -> str:
    try:
        return json.dumps(
            payload.provenance or {},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        _probe_error("payload provenance is not canonical JSON", exc)


def _normalise_payloads(payloads: Iterable[Any]) -> tuple[qwen_probe.PromptPayload, ...]:
    try:
        normalized = tuple(
            item if isinstance(item, qwen_probe.PromptPayload) else qwen_probe._payload_from(item)
            for item in payloads
        )
    except (TypeError, ValueError, qwen_probe.ProbeError):
        raise
    if not normalized:
        _probe_error("eligible payload set is empty")
    qwen_probe.ensure_pilot_payloads(normalized)
    for payload in normalized:
        if not _CAPSULE_SHA_RE.fullmatch(payload.capsule_sha):
            _probe_error("payload has a malformed capsule SHA key")
        if not _SHA256_RE.fullmatch(payload.prompt_sha256):
            _probe_error("payload has a malformed prompt SHA key")
    return normalized


def _group_representatives(payloads: Iterable[Any]) -> tuple[qwen_probe.PromptPayload, ...]:
    normalized = _normalise_payloads(payloads)
    grouped: dict[tuple[str, str], list[qwen_probe.PromptPayload]] = {}
    for payload in normalized:
        grouped.setdefault((payload.family, payload.prompt_sha256), []).append(payload)

    representatives: list[qwen_probe.PromptPayload] = []
    for (family, prompt_sha256), values in grouped.items():
        first_prompt = values[0].prompt
        if any(value.prompt != first_prompt for value in values):
            _probe_error(f"duplicate prompt hash has conflicting prompt bytes: {prompt_sha256}")
        representatives.append(
            min(
                values,
                key=lambda value: (
                    value.capsule_sha,
                    value.sample_index,
                    _canonical_provenance(value),
                ),
            )
        )
    return tuple(
        sorted(
            representatives,
            key=lambda value: (
                qwen_probe.FAMILIES.index(value.family),
                value.prompt_sha256,
                value.capsule_sha,
                value.sample_index,
                _canonical_provenance(value),
            ),
        )
    )


def unique_prompt_identities(payloads: Iterable[Any]) -> tuple[PromptIdentity, ...]:
    """Return deterministic family/hash coverage after prompt deduplication."""

    return tuple(
        PromptIdentity(payload.family, payload.prompt_sha256)
        for payload in _group_representatives(payloads)
    )


def _payload(
    family: str,
    context: Any,
    prompt: str,
    sample_index: int,
    provenance: Mapping[str, Any],
) -> qwen_probe.PromptPayload:
    return qwen_probe.PromptPayload(
        family=family,
        capsule_sha=context.sha,
        prompt=prompt,
        source=qwen_probe.PILOT_SOURCE_LABEL,
        sample_index=sample_index,
        provenance=dict(provenance),
    )


def _require_exact_path(path: Path | str, expected: Path, label: str) -> Path:
    actual = Path(path)
    try:
        if actual.resolve() != expected.resolve():
            _probe_error(f"{label} must be the committed frozen path: {expected}")
    except OSError as exc:
        _probe_error(f"cannot resolve {label}: {exc}", exc)
    return actual


def derive_eligible_payloads(
    capsules_path: Path | str,
    alternate_specs_path: Path | str,
) -> tuple[qwen_probe.PromptPayload, ...]:
    """Derive all logical prompts from the exact frozen pilot inputs."""

    pilot_path = _require_exact_path(capsules_path, DEFAULT_PILOT_PATH, "pilot capsules")
    alternate_path = _require_exact_path(alternate_specs_path, DEFAULT_ALTERNATE_PATH, "alternate specs")
    try:
        capsules = generate.load_pilot_capsules(pilot_path)
    except Exception as exc:
        _probe_error(f"cannot load pilot capsules: {exc}", exc)
    if not isinstance(capsules, list) or len(capsules) != EXPECTED_PILOT_COUNT:
        _probe_error("the approved pilot must contain exactly 30 capsules")
    capsule_shas = [capsule.get("sha") if isinstance(capsule, Mapping) else None for capsule in capsules]
    if any(not isinstance(sha, str) or not _CAPSULE_SHA_RE.fullmatch(sha) for sha in capsule_shas):
        _probe_error("pilot contains a malformed capsule SHA")
    if len(set(capsule_shas)) != EXPECTED_PILOT_COUNT:
        _probe_error("pilot capsule SHAs must be unique")

    try:
        frozen_source = generate._load_frozen_alternate_source(alternate_path)
    except Exception as exc:
        _probe_error(f"cannot load frozen alternate specs: {exc}", exc)
    if frozen_source.error:
        _probe_error(frozen_source.error)
    try:
        validated_records = record.read_all(record.VALIDATED)
    except Exception as exc:
        _probe_error(f"cannot load validated records: {exc}", exc)
    missing = [sha for sha in capsule_shas if sha not in validated_records]
    if missing:
        _probe_error(f"pilot capsules are missing validated records: {missing[0]}")
    try:
        contexts = generate._prepare_qwen_contexts(
            capsules,
            validated_records,
            frozen_source,
            None,
        )
    except Exception as exc:
        _probe_error(f"cannot prepare frozen Qwen contexts: {exc}", exc)
    if len(contexts) != EXPECTED_PILOT_COUNT:
        _probe_error("Qwen context preparation did not return 30 pilot contexts")

    spec_payloads: list[qwen_probe.PromptPayload] = []
    semantic_payloads: list[qwen_probe.PromptPayload] = []
    alternate_payloads: list[qwen_probe.PromptPayload] = []
    for context in contexts:
        spec_prompt = prompts.build_spec_prompt(
            context.subject,
            context.spec_ref_diff,
            context.spec_regions_text,
        )
        spec_payloads.append(
            _payload(
                "spec",
                context,
                spec_prompt,
                1,
                {"builder": "build_spec_prompt", "family": "spec", "sample_index": 1},
            )
        )

        if not context.mutable_paths:
            _probe_error(f"pilot context {context.sha} has no semantic mutable paths")
        for sample_index, angle in enumerate(prompts.ANGLES, 1):
            semantic_prompt = prompts.build_mutant_prompt(
                context.subject,
                context.semantic_regions_text,
                context.semantic_ref_diff,
                angle,
                ", ".join(context.mutable_paths),
            )
            semantic_payloads.append(
                _payload(
                    "semantic",
                    context,
                    semantic_prompt,
                    sample_index,
                    {
                        "angle": angle,
                        "builder": "build_mutant_prompt",
                        "family": "semantic",
                        "sample_index": sample_index,
                    },
                )
            )

        if len(context.code_paths) == 1 and context.frozen_spec_text is not None:
            path = context.code_paths[0]
            source = context.sources_parent.get(path)
            if not isinstance(source, str):
                _probe_error(f"alternate source is missing for pilot context {context.sha}")
            for sample_index in (1, 2):
                alternate_prompt = prompts.build_alternate_prompt(
                    context.subject,
                    context.frozen_spec_text,
                    source,
                    path,
                )
                alternate_payloads.append(
                    _payload(
                        "alternate",
                        context,
                        alternate_prompt,
                        sample_index,
                        {
                            "builder": "build_alternate_prompt",
                            "family": "alternate",
                            "sample_index": sample_index,
                        },
                    )
                )

    if len(spec_payloads) != EXPECTED_SPEC_COUNT:
        _probe_error(f"expected 30 spec payloads, got {len(spec_payloads)}")
    if len(semantic_payloads) != EXPECTED_SEMANTIC_COUNT:
        _probe_error(f"expected 120 semantic payloads, got {len(semantic_payloads)}")
    if len(alternate_payloads) != EXPECTED_ALTERNATE_COUNT:
        _probe_error(f"expected 36 alternate payloads, got {len(alternate_payloads)}")
    return tuple(spec_payloads + semantic_payloads + alternate_payloads)


def _audit_endpoint(opener: Callable[..., Any], root: str) -> tuple[dict[str, Any], bytes, bytes]:
    version_request = urllib.request.Request(_route(root, "/version"), method="GET")
    version, version_raw = _request_json(opener, version_request, "version")
    if version.get("version") != VLLM_VERSION:
        _probe_error(f"vLLM version must be {VLLM_VERSION}")

    models_request = urllib.request.Request(_route(root, "/v1/models"), method="GET")
    models, models_raw = _request_json(opener, models_request, "models")
    cards = models.get("data")
    if not isinstance(cards, list) or len(cards) != 1:
        _probe_error("models response must contain exactly one model")
    model = cards[0]
    if not isinstance(model, Mapping):
        _probe_error("model record must be an object")
    if model.get("id") != SERVED_MODEL_ALIAS:
        _probe_error("model alias does not match the pinned served model")
    if model.get("root") != MODEL_REPOSITORY:
        _probe_error("model root does not match the pinned repository")
    max_model_len = model.get("max_model_len")
    if isinstance(max_model_len, bool) or not isinstance(max_model_len, int) or max_model_len != EXPECTED_MODEL_LENGTH:
        _probe_error(f"model max_model_len must be {EXPECTED_MODEL_LENGTH}")
    identity = {
        "model_repository": MODEL_REPOSITORY,
        "model_revision": MODEL_REVISION,
        "served_model_alias": SERVED_MODEL_ALIAS,
        "vllm_version": VLLM_VERSION,
        "vllm_commit": VLLM_COMMIT,
    }
    return identity, version_raw, models_raw


def _tokenize(
    opener: Callable[..., Any],
    root: str,
    payload: qwen_probe.PromptPayload,
    enable_thinking: bool,
) -> int:
    request_body = {
        "model": SERVED_MODEL_ALIAS,
        "messages": [{"role": "user", "content": payload.prompt}],
        "add_generation_prompt": True,
        "add_special_tokens": False,
        "chat_template_kwargs": {"enable_thinking": enable_thinking},
    }
    request_data = json.dumps(
        request_body,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        _route(root, "/tokenize"),
        data=request_data,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    response, _raw = _request_json(opener, request, "tokenize")
    count = response.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        _probe_error("tokenize count must be a non-negative integer")
    tokens = response.get("tokens")
    if not isinstance(tokens, list):
        _probe_error("tokenize tokens must be a list")
    for token in tokens:
        if isinstance(token, bool) or not isinstance(token, int) or token < 0:
            _probe_error("tokenize token IDs must be non-negative integers")
    if len(tokens) != count:
        _probe_error("tokenize count must match the token list length")
    return count


def _tokenize_recipe(
    opener: Callable[..., Any],
    root: str,
    payload: qwen_probe.PromptPayload,
    recipe: inference.InferenceRecipe,
) -> int:
    """Measure one v2 recipe/prompt pair using QwenClient's prompt semantics."""

    messages = qwen.recipe_messages(recipe, payload.prompt)
    request_body: dict[str, Any] = {
        "model": recipe.identity["served_model_alias"],
        "messages": messages,
        "add_generation_prompt": True,
        "add_special_tokens": False,
        "chat_template_kwargs": {
            "enable_thinking": recipe.sampling["enable_thinking"],
            "preserve_thinking": recipe.prompt["preserve_thinking"],
        },
    }
    if recipe.sampling["reasoning_effort"] is not None:
        request_body["reasoning_effort"] = recipe.sampling["reasoning_effort"]
    request_data = json.dumps(
        request_body,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        _route(root, "/tokenize"),
        data=request_data,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    response, _raw = _request_json(opener, request, "tokenize")
    count = response.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        _probe_error("tokenize count must be a non-negative integer")
    tokens = response.get("tokens")
    if not isinstance(tokens, list):
        _probe_error("tokenize tokens must be a list")
    for token in tokens:
        if isinstance(token, bool) or not isinstance(token, int) or token < 0:
            _probe_error("tokenize token IDs must be non-negative integers")
    if len(tokens) != count:
        _probe_error("tokenize count must match the token list length")
    return count


def _tokenizer_hash(nonthinking_recipe: Any, thinking_recipe: Any, engine_commit: str) -> str:
    tokenizer_identity = {
        "model_repository": MODEL_REPOSITORY,
        "model_revision": MODEL_REVISION,
        "served_model_alias": SERVED_MODEL_ALIAS,
        "engine_name": "vLLM",
        "engine_version": VLLM_VERSION,
        "engine_commit": engine_commit,
        "tokenize_endpoint": "/tokenize",
        "recipe_canonical_sha256_nonthinking": nonthinking_recipe.recipe_hash,
        "recipe_canonical_sha256_thinking": thinking_recipe.recipe_hash,
        "add_special_tokens": False,
        "chat_template_applied": True,
    }
    if set(tokenizer_identity) != _EXPECTED_TOKENIZER_IDENTITY_KEYS:
        _probe_error("tokenizer identity key set is not exact")
    return hashlib.sha256(
        json.dumps(
            tokenizer_identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def create_artifact(
    *,
    payloads: Iterable[qwen_probe.PromptPayload],
    nonthinking_recipe: inference.InferenceRecipe,
    thinking_recipe: inference.InferenceRecipe,
    base_url: str,
    engine_commit: str,
    output_path: Path,
    clock: Callable[[], datetime],
    opener: Callable[..., Any],
    identity_callback: Callable[[str, bytes], None] | None = None,
) -> bytes:
    """Measure both tokenizer modes and exclusively create the artifact."""

    output_path = Path(output_path)
    if output_path.exists():
        raise qwen_probe.ImmutablePanelError(
            f"refusing to overwrite existing tokenizer artifact: {output_path}"
        )
    _validate_recipe_pair(nonthinking_recipe, thinking_recipe, engine_commit)
    created_utc = _normalise_utc(clock)
    representatives = _group_representatives(payloads)
    identities = [
        {"family": payload.family, "prompt_sha256": payload.prompt_sha256}
        for payload in representatives
    ]
    root = _endpoint_root(base_url)
    endpoint_identity, version_raw, models_raw = _audit_endpoint(opener, root)
    tokenizer_sha256 = _tokenizer_hash(nonthinking_recipe, thinking_recipe, engine_commit)

    maps: dict[str, dict[str, Any]] = {}
    for map_name, recipe, enable_thinking in (
        ("nonthinking", nonthinking_recipe, False),
        ("thinking", thinking_recipe, True),
    ):
        counts_by_hash: dict[str, int] = {}
        for payload in representatives:
            count = _tokenize(opener, root, payload, enable_thinking)
            if payload.prompt_sha256 in counts_by_hash and counts_by_hash[payload.prompt_sha256] != count:
                _probe_error(
                    "conflicting tokenization count for duplicate prompt hash: "
                    + payload.prompt_sha256
                )
            counts_by_hash[payload.prompt_sha256] = count
        maps[map_name] = {
            "recipe_canonical_sha256": recipe.recipe_hash,
            "chat_template": {
                "enable_thinking": enable_thinking,
                "add_generation_prompt": True,
            },
            "eligible_prompt_identities": identities,
            "counts": {
                prompt_sha256: counts_by_hash[prompt_sha256]
                for prompt_sha256 in sorted(counts_by_hash)
            },
        }

    artifact = {
        "schema_version": 1,
        "created_utc": created_utc,
        "endpoint_identity": endpoint_identity,
        "tokenizer": {
            "repository": MODEL_REPOSITORY,
            "revision": MODEL_REVISION,
            "sha256": tokenizer_sha256,
        },
        "maps": maps,
    }
    try:
        encoded = (
            json.dumps(
                artifact,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        _probe_error(f"cannot serialize tokenizer artifact: {exc}", exc)

    try:
        with open(output_path, "xb") as handle:
            handle.write(encoded)
            handle.flush()
    except FileExistsError as exc:
        raise qwen_probe.ImmutablePanelError(
            f"refusing to overwrite existing tokenizer artifact: {output_path}"
        ) from exc
    if identity_callback is not None:
        identity_callback("/version", version_raw)
        identity_callback("/v1/models", models_raw)
    return encoded


def create_recipe_set_artifact(
    *,
    payloads: Iterable[qwen_probe.PromptPayload],
    recipes: Mapping[str, inference.InferenceRecipe],
    base_url: str,
    engine_commit: str,
    output_path: Path,
    clock: Callable[[], datetime],
    opener: Callable[..., Any],
) -> bytes:
    """Create the exact five-profile v2 tokenizer artifact exclusively."""

    output_path = Path(output_path)
    if output_path.exists():
        raise qwen_probe.ImmutablePanelError(
            f"refusing to overwrite existing tokenizer artifact: {output_path}"
        )
    if engine_commit != VLLM_COMMIT:
        _probe_error("engine commit is not the pinned vLLM commit")
    qwen_probe._validate_recipe_set_recipes(recipes)
    created_utc = _normalise_utc(clock)
    representatives = _group_representatives(payloads)
    identities = [
        {"family": payload.family, "prompt_sha256": payload.prompt_sha256}
        for payload in representatives
    ]
    root = _endpoint_root(base_url)
    endpoint_identity, _version_raw, _models_raw = _audit_endpoint(opener, root)

    unique_prompts: dict[str, qwen_probe.PromptPayload] = {}
    for payload in representatives:
        previous = unique_prompts.get(payload.prompt_sha256)
        if previous is not None and previous.prompt != payload.prompt:
            _probe_error(
                "conflicting tokenization prompt bytes for duplicate prompt hash: "
                + payload.prompt_sha256
            )
        unique_prompts.setdefault(payload.prompt_sha256, payload)

    maps: dict[str, dict[str, Any]] = {}
    for profile_id in qwen_probe.RECIPE_SET_PROFILE_ORDER:
        recipe = recipes[profile_id]
        counts_by_hash: dict[str, int] = {}
        for prompt_sha256, payload in unique_prompts.items():
            counts_by_hash[prompt_sha256] = _tokenize_recipe(opener, root, payload, recipe)
        provenance = qwen.recipe_message_provenance(recipe, "prompt")
        maps[profile_id] = {
            "recipe_canonical_sha256": recipe.recipe_hash,
            "message_template": {
                "roles": [
                    message["role"]
                    for message in qwen.recipe_messages(recipe, "prompt")
                ],
                "system_instruction_sha256": provenance["system_instruction_sha256"],
                "user_content_identity": "prompt_sha256",
            },
            "chat_template_kwargs": {
                "enable_thinking": recipe.sampling["enable_thinking"],
                "preserve_thinking": recipe.prompt["preserve_thinking"],
            },
            "reasoning_effort": recipe.sampling["reasoning_effort"],
            "eligible_prompt_identities": identities,
            "counts": {
                prompt_sha256: counts_by_hash[prompt_sha256]
                for prompt_sha256 in sorted(counts_by_hash)
            },
        }

    artifact = {
        "schema_version": 2,
        "created_utc": created_utc,
        "endpoint_identity": endpoint_identity,
        "tokenizer": {
            "repository": MODEL_REPOSITORY,
            "revision": MODEL_REVISION,
            "sha256": qwen_probe._recipe_set_tokenizer_sha256(recipes, engine_commit),
        },
        "maps": maps,
    }
    try:
        encoded = (
            json.dumps(
                artifact,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=False,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        _probe_error(f"cannot serialize recipe-set tokenizer artifact: {exc}", exc)

    try:
        with open(output_path, "xb") as handle:
            handle.write(encoded)
            handle.flush()
    except FileExistsError as exc:
        raise qwen_probe.ImmutablePanelError(
            f"refusing to overwrite existing tokenizer artifact: {output_path}"
        ) from exc
    return encoded


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Measure the two frozen Qwen tokenizer maps.")
    parser.add_argument("--capsules", required=True, type=Path)
    parser.add_argument("--alternate-specs", required=True, type=Path)
    parser.add_argument("--nonthinking-recipe", type=Path)
    parser.add_argument("--thinking-recipe", type=Path)
    parser.add_argument("--recipe-set", type=Path)
    parser.add_argument("--engine-commit", required=True)
    parser.add_argument("--output", required=True, type=Path)
    return parser


def _print_utf8(text: str) -> None:
    stream = getattr(sys.stdout, "buffer", None)
    encoding = (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "")
    if stream is not None and encoding not in {"utf8", "utf16", "utf32"}:
        stream.write(text.encode("utf-8"))
        stream.flush()
        return
    sys.stdout.write(text)


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    has_nonthinking_recipe = args.nonthinking_recipe is not None
    has_thinking_recipe = args.thinking_recipe is not None
    if args.recipe_set is not None and (has_nonthinking_recipe or has_thinking_recipe):
        parser.error("--recipe-set cannot be combined with --nonthinking-recipe or --thinking-recipe")
    if args.recipe_set is None and not (has_nonthinking_recipe and has_thinking_recipe):
        parser.error("provide either --recipe-set or both --nonthinking-recipe and --thinking-recipe")
    base_url = os.environ.get("BENCHME_QWEN_BASE_URL")
    if not base_url:
        parser.error("BENCHME_QWEN_BASE_URL is required at invocation")
    payloads = derive_eligible_payloads(args.capsules, args.alternate_specs)
    if args.recipe_set is not None:
        recipes, _recipe_paths = qwen_probe._load_recipe_set_manifest(args.recipe_set)
        encoded = create_recipe_set_artifact(
            payloads=payloads,
            recipes=recipes,
            base_url=base_url,
            engine_commit=args.engine_commit,
            output_path=args.output,
            clock=lambda: datetime.now(timezone.utc),
            opener=urllib.request.urlopen,
        )
        _print_utf8(json.dumps({"event": "artifact_created", "bytes": len(encoded)}, sort_keys=True) + "\n")
        return 0
    nonthinking_recipe = inference.load_recipe(args.nonthinking_recipe)
    thinking_recipe = inference.load_recipe(args.thinking_recipe)
    identity_responses: list[tuple[str, bytes]] = []
    encoded = create_artifact(
        payloads=payloads,
        nonthinking_recipe=nonthinking_recipe,
        thinking_recipe=thinking_recipe,
        base_url=base_url,
        engine_commit=args.engine_commit,
        output_path=args.output,
        clock=lambda: datetime.now(timezone.utc),
        opener=urllib.request.urlopen,
        identity_callback=lambda endpoint, body: identity_responses.append((endpoint, body)),
    )
    events = [
        {"event": "artifact_created", "bytes": len(encoded)},
        *[
            {
                "event": "identity_response",
                "endpoint": endpoint,
                "body_utf8": body.decode("utf-8"),
                "sha256": hashlib.sha256(body).hexdigest(),
            }
            for endpoint, body in identity_responses
        ],
    ]
    _print_utf8("".join(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n" for event in events))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised by the CLI
    raise SystemExit(main())
