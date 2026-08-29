"""Small, hermetic-friendly OpenAI-compatible Qwen streaming client.

The client owns only the HTTP/SSE boundary and in-memory attempt evidence.
Controller code is responsible for persisting attempts and raw output.  No
SDK, filesystem, model-specific tool surface, or implicit serving default is
used here.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import codecs
import hashlib
import json
import socket
import time
import uuid
from typing import Any, Callable, Iterable, Mapping, Optional
import urllib.error
import urllib.parse
import urllib.request

try:
    from .inference import (
        InferenceProvenance,
        InferenceRecipe,
        LLMResult,
        TimingMetrics,
        TokenUsage,
        canonical_json_bytes,
    )
    from .validate_response import validate
except ImportError:  # pragma: no cover - supports miner/ script-style imports
    from inference import (  # type: ignore
        InferenceProvenance,
        InferenceRecipe,
        LLMResult,
        TimingMetrics,
        TokenUsage,
        canonical_json_bytes,
    )
    from validate_response import validate  # type: ignore


RETRIABLE_HTTP_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
RETRY_DELAYS_SECONDS = (0.5, 1.0)
MAX_TOTAL_ATTEMPTS = 3


def normalize_qwen_api_base(base_url: str) -> str:
    """Return the canonical OpenAI-compatible Qwen API root."""
    if not isinstance(base_url, str) or not base_url:
        raise ValueError("Qwen API base URL is required")
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Qwen API base URL must be an HTTP(S) URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Qwen API base URL must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("Qwen API base URL must not contain query or fragment")
    if parsed.path.rstrip("/") != "/v1":
        raise ValueError("Qwen API base URL must have the exact /v1 root")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/v1", "", ""))


def qwen_chat_completions_endpoint(base_url: str) -> str:
    """Derive the chat-completions endpoint from the canonical API root."""
    return f"{normalize_qwen_api_base(base_url)}/chat/completions"


def qwen_models_endpoint(base_url: str) -> str:
    """Derive the read-only model identity endpoint from the canonical root."""
    return f"{normalize_qwen_api_base(base_url)}/models"


def preflight_qwen_models(
    base_url: str,
    *,
    model_repository: str,
    model_revision: str,
    served_model_alias: str,
    opener: Optional[Callable[..., Any]] = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """GET and verify the exact served Qwen model identity before a provider."""
    normalized = normalize_qwen_api_base(base_url)
    models_endpoint = qwen_models_endpoint(normalized)
    request = urllib.request.Request(models_endpoint, method="GET")
    transport = opener or urllib.request.urlopen
    try:
        with transport(request, timeout=timeout) as response:
            raw = response.read()
            status = getattr(response, "status", 200)
    except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        raise ValueError(f"Qwen /v1/models preflight failed: {exc}") from exc
    if status != 200:
        raise ValueError(f"Qwen /v1/models preflight returned HTTP {status}")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Qwen /v1/models preflight returned invalid JSON") from exc
    cards = payload.get("data") if isinstance(payload, Mapping) else None
    if not isinstance(cards, list) or len(cards) != 1 or not isinstance(cards[0], Mapping):
        raise ValueError("Qwen /v1/models preflight must return exactly one model card")
    card = cards[0]
    if card.get("id") != served_model_alias:
        raise ValueError("Qwen /v1/models served model alias mismatch")
    if card.get("root") != model_repository:
        raise ValueError("Qwen /v1/models model repository mismatch")
    revision = card.get("revision", card.get("model_revision"))
    if revision != model_revision:
        raise ValueError("Qwen /v1/models model revision mismatch")
    return {
        "base_url": normalized,
        "endpoint": qwen_chat_completions_endpoint(normalized),
        "models_endpoint": models_endpoint,
        "model_repository": model_repository,
        "model_revision": model_revision,
        "served_model_alias": served_model_alias,
        "response_sha256": hashlib.sha256(raw).hexdigest(),
        "response_bytes": len(raw),
    }


class SSEError(ValueError):
    """A response violated the deliberately small SSE contract."""

    def __init__(self, reason: str, message: str = ""):
        super().__init__(message or reason)
        self.reason = reason


@dataclass
class _StreamState:
    text_parts: list[str] = field(default_factory=list)
    reasoning_parts: list[str] = field(default_factory=list)
    reasoning_content_parts: list[str] = field(default_factory=list)
    reasoning_token_ids: list[int] = field(default_factory=list)
    content_token_ids: list[int] = field(default_factory=list)
    unassigned_token_ids: list[int] = field(default_factory=list)
    saw_token_ids: bool = False
    missing_token_ids: bool = False
    empty_token_ids_for_text: bool = False
    finish_reason: Optional[str] = None
    saw_finish_field: bool = False
    done: bool = False
    client_ttft_ms: Optional[float] = None
    usage: Optional[Mapping[str, Any]] = None
    metrics: Optional[Mapping[str, Any]] = None

    @property
    def text(self) -> str:
        return "".join(self.text_parts)

    @property
    def reasoning_text(self) -> str:
        return "".join(self.reasoning_parts)

    @property
    def reasoning_content(self) -> Optional[str]:
        if not self.reasoning_content_parts:
            return None
        return "".join(self.reasoning_content_parts)

    @property
    def all_reasoning_text(self) -> str:
        return self.reasoning_text + (self.reasoning_content or "")


class _StreamFailure(SSEError):
    def __init__(self, reason: str, state: _StreamState, message: str = ""):
        super().__init__(reason, message)
        self.state = state


class _StreamTransportFailure(Exception):
    def __init__(self, state: _StreamState, error: Exception):
        super().__init__(str(error))
        self.state = state
        self.error = error


def recipe_messages(recipe: InferenceRecipe, prompt: str) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    if recipe.schema_version == 2:
        instruction = recipe.prompt["system_instruction"]
        if instruction is not None:
            messages.append({"role": "system", "content": instruction})
    messages.append({"role": "user", "content": prompt})
    return messages


def recipe_message_provenance(
    recipe: InferenceRecipe, prompt: Optional[str] = None
) -> dict[str, Any]:
    v2 = recipe.schema_version == 2
    instruction = recipe.prompt["system_instruction"] if v2 else None
    messages = recipe_messages(recipe, prompt) if prompt is not None else None
    return {
        "recipe_schema_version": recipe.schema_version,
        "system_instruction_sha256": (
            hashlib.sha256(instruction.encode("utf-8")).hexdigest()
            if instruction is not None
            else None
        ),
        "message_stack_sha256": (
            hashlib.sha256(canonical_json_bytes(messages)).hexdigest()
            if messages is not None
            else None
        ),
        "structured_outputs_enable_in_reasoning": (
            recipe.server["structured_outputs_enable_in_reasoning"] if v2 else None
        ),
        "preserve_thinking": recipe.prompt["preserve_thinking"] if v2 else None,
        "return_token_ids": recipe.server["return_token_ids"] if v2 else None,
    }


def _iter_response_chunks(response: Any, chunk_size: int = 8192) -> Iterable[bytes]:
    while True:
        chunk = response.read(chunk_size)
        if chunk in (b"", ""):
            return
        if not isinstance(chunk, bytes):
            raise SSEError("malformed_utf8", "transport returned a non-byte chunk")
        yield chunk


def _line_from_buffer(buffer: str, *, final: bool) -> tuple[Optional[str], str]:
    for index, char in enumerate(buffer):
        if char == "\n":
            return buffer[:index], buffer[index + 1:]
        if char == "\r":
            if index + 1 == len(buffer) and not final:
                return None, buffer
            end = index + 2 if index + 1 < len(buffer) and buffer[index + 1] == "\n" else index + 1
            return buffer[:index], buffer[end:]
    return None, buffer


def iter_sse_events(chunks: Iterable[bytes]) -> Iterable[str]:
    """Yield complete SSE ``data`` payloads from arbitrarily split UTF-8 bytes."""

    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    buffer = ""
    data_lines: list[str] = []

    def consume_line(line: str) -> Optional[str]:
        if line == "":
            if not data_lines:
                return None
            payload = "\n".join(data_lines)
            data_lines.clear()
            return payload
        if line.startswith(":"):
            return None
        if line.startswith("data:"):
            value = line[5:]
            if value.startswith(" "):
                value = value[1:]
            data_lines.append(value)
            return None
        if line.startswith(("event:", "id:", "retry:")):
            return None
        raise SSEError("malformed_sse", f"unsupported SSE field: {line[:80]}")

    for chunk in chunks:
        try:
            buffer += decoder.decode(chunk, final=False)
        except UnicodeDecodeError as exc:
            raise SSEError("malformed_utf8", str(exc)) from exc
        while True:
            line, remainder = _line_from_buffer(buffer, final=False)
            if line is None:
                break
            buffer = remainder
            payload = consume_line(line)
            if payload is not None:
                yield payload

    try:
        buffer += decoder.decode(b"", final=True)
    except UnicodeDecodeError as exc:
        raise SSEError("malformed_utf8", str(exc)) from exc
    while True:
        line, remainder = _line_from_buffer(buffer, final=True)
        if line is None:
            break
        buffer = remainder
        payload = consume_line(line)
        if payload is not None:
            yield payload
    if buffer:
        payload = consume_line(buffer)
        if payload is not None:
            yield payload
    if data_lines:
        payload = "\n".join(data_lines)
        data_lines.clear()
        yield payload


def _header_value(headers: Any, name: str) -> Optional[str]:
    if headers is None:
        return None
    getter = getattr(headers, "get", None)
    if getter is not None:
        value = getter(name)
        if value is None:
            value = getter(name.lower())
        if value is not None:
            return str(value)
    items = getattr(headers, "items", None)
    if items is not None:
        for key, value in items():
            if str(key).lower() == name.lower():
                return str(value)
    return None


def _response_status(response: Any) -> Optional[int]:
    value = getattr(response, "status", None)
    if value is None:
        value = getattr(response, "code", None)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _error_body(error: BaseException) -> str:
    reader = getattr(error, "read", None)
    if reader is not None:
        try:
            body = reader()
            if isinstance(body, bytes):
                return body.decode("utf-8", errors="replace")
            if body is not None:
                return str(body)
        except Exception:
            pass
    return str(error)


def _is_retryable_transport_error(error: BaseException) -> tuple[bool, str]:
    if isinstance(error, (socket.timeout, TimeoutError)):
        return True, "timeout"
    if isinstance(error, (ConnectionError, ConnectionResetError, BrokenPipeError)):
        return True, "connection_reset"
    if isinstance(error, urllib.error.URLError):
        reason = getattr(error, "reason", None)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return True, "timeout"
        if isinstance(reason, (OSError, ConnectionError)):
            return True, "connection_reset"
        text = str(reason or error).lower()
        if "timed out" in text or "timeout" in text:
            return True, "timeout"
        if any(token in text for token in ("reset", "refused", "broken pipe", "unreachable")):
            return True, "connection_reset"
    return False, "transport_error"


def _metric(metrics: Optional[Mapping[str, Any]], *names: str) -> Optional[float]:
    if not metrics:
        return None
    for name in names:
        value = metrics.get(name)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None
    return None


def _count(usage: Optional[Mapping[str, Any]], name: str) -> Optional[int]:
    if not usage:
        return None
    value = usage.get(name)
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _validate_token_ids(value: Any) -> list[int]:
    if not isinstance(value, list):
        raise ValueError("choice.token_ids must be a list of non-boolean non-negative integers")
    if any(isinstance(token_id, bool) or not isinstance(token_id, int) or token_id < 0 for token_id in value):
        raise ValueError("choice.token_ids must be a list of non-boolean non-negative integers")
    return list(value)


def _channel_classification(state: _StreamState) -> str:
    has_reasoning = bool(state.all_reasoning_text)
    has_content = bool(state.text)
    if has_reasoning and has_content:
        return "reasoning_and_content"
    if has_reasoning:
        return "reasoning_only"
    if has_content:
        return "content_only"
    return "empty"


def _token_accounting(
    state: _StreamState, server_completion_tokens: Optional[int]
) -> tuple[Optional[int], Optional[int], Optional[int], str]:
    returned_token_count = (
        len(state.reasoning_token_ids)
        + len(state.content_token_ids)
        + len(state.unassigned_token_ids)
    )
    explicit_unassigned = len(state.unassigned_token_ids)
    server_mismatch = (
        server_completion_tokens is not None
        and server_completion_tokens != returned_token_count
    )
    if (
        not state.saw_token_ids
        or state.missing_token_ids
        or state.empty_token_ids_for_text
    ):
        return None, None, None, "unavailable"
    if state.unassigned_token_ids:
        missing_from_returned_ids = (
            max(server_completion_tokens - returned_token_count, 0)
            if server_completion_tokens is not None
            else 0
        )
        return None, None, explicit_unassigned + missing_from_returned_ids, "ambiguous"
    if server_mismatch:
        missing_from_returned_ids = (
            max(server_completion_tokens - returned_token_count, 0)
            if server_completion_tokens is not None
            else 0
        )
        return None, None, missing_from_returned_ids, "ambiguous"
    return (
        len(state.reasoning_token_ids),
        len(state.content_token_ids),
        0,
        "exact",
    )


class QwenClient:
    """OpenAI-compatible streaming client with bounded transport retries."""

    def __init__(
        self,
        recipe: InferenceRecipe,
        endpoint: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        opener: Optional[Callable[..., Any]] = None,
        monotonic: Optional[Callable[[], float]] = None,
        utc_now: Optional[Callable[[], str]] = None,
        sleeper: Optional[Callable[[float], None]] = None,
        http_request_id_factory: Optional[Callable[[], str]] = None,
    ):
        if endpoint is not None and base_url is not None:
            raise ValueError("endpoint and base_url are mutually exclusive")
        if endpoint is None:
            if not isinstance(base_url, str) or not base_url:
                raise ValueError("endpoint or base_url is required")
            endpoint = qwen_chat_completions_endpoint(base_url)
        if not isinstance(endpoint, str) or not endpoint:
            raise ValueError("endpoint is required")
        self.recipe = recipe
        self.endpoint = endpoint
        self.opener = opener or urllib.request.urlopen
        self.monotonic = monotonic or time.monotonic
        self.utc_now = utc_now or (lambda: datetime.now(timezone.utc).isoformat())
        self.sleeper = sleeper or time.sleep
        self.http_request_id_factory = http_request_id_factory or (lambda: str(uuid.uuid4()))

    def _messages(self, prompt: str) -> list[dict[str, str]]:
        return recipe_messages(self.recipe, prompt)

    def _message_provenance(self, prompt: str) -> dict[str, Any]:
        provenance = recipe_message_provenance(self.recipe, prompt)
        return {
            "system_instruction_sha256": provenance["system_instruction_sha256"],
            "message_stack_sha256": provenance["message_stack_sha256"],
        }

    def _request_body(self, prompt: str, schema: Mapping[str, Any], seed: int) -> bytes:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError("seed must be an explicit integer")
        sampling = self.recipe.sampling
        body: dict[str, Any] = {
            "model": self.recipe.identity["served_model_alias"],
            "messages": self._messages(prompt),
            "n": 1,
            "stream": True,
            "stream_options": {"include_usage": True},
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "benchme_family_schema",
                    "schema": schema,
                },
            },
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
        if self.recipe.schema_version == 2:
            body["chat_template_kwargs"]["preserve_thinking"] = self.recipe.prompt[
                "preserve_thinking"
            ]
            body["return_token_ids"] = self.recipe.server["return_token_ids"]
        if sampling["reasoning_effort"] is not None:
            body["reasoning_effort"] = sampling["reasoning_effort"]
        return json.dumps(
            body,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

    def _new_attempt(
        self,
        *,
        prompt: str,
        schema: Mapping[str, Any],
        seed: int,
        family: Optional[str],
        experiment_id: Optional[str],
        run_id: Optional[str],
        request_id: str,
        prompt_sha256: str,
        schema_sha256: str,
        capsule_sha: Optional[str],
        angle: Optional[str],
        requested_concurrency: Optional[int],
        attempt_number: int,
        http_request_id: str,
    ) -> dict[str, Any]:
        sampling = self.recipe.sampling
        identity = self.recipe.identity
        engine = self.recipe.engine
        server = self.recipe.server
        message_fields = self._message_provenance(prompt)
        v2 = self.recipe.schema_version == 2
        return {
            "schema_version": 1,
            "experiment_id": experiment_id,
            "run_id": run_id,
            "request_id": request_id,
            "attempt": attempt_number,
            "retry_count": attempt_number - 1,
            "timestamp": self.utc_now(),
            "prompt_sha256": prompt_sha256,
            "schema_sha256": schema_sha256,
            "recipe_hash": self.recipe.recipe_hash,
            "recipe_schema_version": self.recipe.schema_version,
            "capsule_sha": capsule_sha,
            "family": family,
            "angle": angle,
            "model_repository": identity["model_repository"],
            "model_revision": identity["model_revision"],
            "served_model_alias": identity["served_model_alias"],
            "precision": identity["precision"],
            "quantization": identity["quantization"],
            "tensor_parallel_size": None,
            "engine": engine["name"],
            "engine_version": engine["version"],
            "server_version": None,
            "cuda_version": None,
            "driver_version": None,
            "thinking_mode": sampling["enable_thinking"],
            "structured_output_mode": server["structured_output"],
            "requested_concurrency": requested_concurrency,
            "server_batch_size": None,
            "temperature": sampling["temperature"],
            "top_p": sampling["top_p"],
            "top_k": sampling["top_k"],
            "min_p": sampling["min_p"],
            "presence_penalty": sampling["presence_penalty"],
            "repetition_penalty": sampling["repetition_penalty"],
            "max_tokens": sampling["max_tokens"],
            "reasoning_effort": sampling["reasoning_effort"],
            "system_instruction_sha256": message_fields["system_instruction_sha256"],
            "message_stack_sha256": message_fields["message_stack_sha256"],
            "structured_outputs_enable_in_reasoning": (
                server["structured_outputs_enable_in_reasoning"] if v2 else None
            ),
            "preserve_thinking": self.recipe.prompt["preserve_thinking"] if v2 else None,
            "return_token_ids": server["return_token_ids"] if v2 else None,
            "seed": seed,
            "prompt_tokens": None,
            "reasoning_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "content_tokens": None,
            "unassigned_tokens": None,
            "token_accounting_status": None,
            "client_request_started_at": None,
            "queue_ms": None,
            "client_ttft_ms": None,
            "server_ttft_ms": None,
            "decode_ms": None,
            "mean_itl_ms": None,
            "elapsed_ms": None,
            "tokens_per_second": None,
            "finish_reason": None,
            "http_status": None,
            "server_request_id": None,
            "http_request_id": http_request_id,
            "failure": None,
            "inference_reason": None,
            "validation_ok": None,
            "validation_reason": None,
            "raw_response_sha256": None,
            "raw_response_text": "",
            "raw_path": None,
            "downstream_manifest_path": None,
            "downstream_manifest_key": None,
            "reasoning_content_compatibility": False,
            "reasoning_content": None,
            "reasoning_text": "",
            "reasoning_chars": None,
            "reasoning_bytes": None,
            "content_chars": None,
            "content_bytes": None,
            "channel_classification": None,
            "final_content_empty": None,
            "reasoning_token_ids": [],
            "content_token_ids": [],
            "unassigned_token_ids": [],
            "outcome": "in_progress",
            "error_type": None,
            "error_text": None,
        }

    def _consume_chunk(self, chunk: Mapping[str, Any], state: _StreamState, started: float) -> None:
        if not isinstance(chunk, dict):
            raise _StreamFailure("malformed_json", state, "SSE JSON object required")
        if "usage" in chunk or "metrics" in chunk:
            if "usage" in chunk:
                usage = chunk.get("usage")
            else:
                usage = state.usage
            if "metrics" in chunk:
                metrics = chunk.get("metrics")
            else:
                metrics = state.metrics
            if "usage" in chunk and usage is not None and not isinstance(usage, dict):
                raise _StreamFailure("malformed_json", state, "usage must be an object")
            if "metrics" in chunk and metrics is not None and not isinstance(metrics, dict):
                raise _StreamFailure("malformed_json", state, "metrics must be an object")
            if "usage" in chunk:
                state.usage = usage
            if "metrics" in chunk:
                state.metrics = metrics
        choices = chunk.get("choices", [])
        if not isinstance(choices, list):
            raise _StreamFailure("malformed_json", state, "choices must be an array")
        if not choices:
            return
        choice = choices[0]
        if not isinstance(choice, dict):
            raise _StreamFailure("malformed_json", state, "choice must be an object")
        if "finish_reason" in choice:
            state.saw_finish_field = True
            state.finish_reason = choice.get("finish_reason")
        token_ids_present = "token_ids" in choice
        if token_ids_present:
            try:
                token_ids = _validate_token_ids(choice["token_ids"])
            except ValueError as error:
                raise _StreamFailure("malformed_json", state, str(error)) from error
        else:
            token_ids = []
        if token_ids_present:
            state.saw_token_ids = True
        delta = choice.get("delta", {})
        if delta is None:
            delta = {}
        if not isinstance(delta, dict):
            raise _StreamFailure("malformed_json", state, "delta must be an object")
        content = delta.get("content")
        if content is not None:
            if not isinstance(content, str):
                raise _StreamFailure("malformed_json", state, "delta.content must be a string")
            if content:
                state.text_parts.append(content)
                if state.client_ttft_ms is None:
                    state.client_ttft_ms = (self.monotonic() - started) * 1000.0
        reasoning = delta.get("reasoning")
        if reasoning is not None:
            if not isinstance(reasoning, str):
                raise _StreamFailure("malformed_json", state, "delta.reasoning must be a string")
            if reasoning:
                state.reasoning_parts.append(reasoning)
                if state.client_ttft_ms is None:
                    state.client_ttft_ms = (self.monotonic() - started) * 1000.0
        compatibility = delta.get("reasoning_content")
        if compatibility is not None:
            if not isinstance(compatibility, str):
                raise _StreamFailure("malformed_json", state, "delta.reasoning_content must be a string")
            if compatibility:
                state.reasoning_content_parts.append(compatibility)
                if state.client_ttft_ms is None:
                    state.client_ttft_ms = (self.monotonic() - started) * 1000.0
        nonempty_channels = []
        if reasoning:
            nonempty_channels.append("reasoning")
        if compatibility:
            nonempty_channels.append("reasoning_content")
        if content:
            nonempty_channels.append("content")
        if nonempty_channels and not token_ids_present:
            state.missing_token_ids = True
        if nonempty_channels and token_ids_present and not token_ids:
            state.empty_token_ids_for_text = True
        if token_ids_present:
            if len(nonempty_channels) == 1:
                if nonempty_channels[0] in {"reasoning", "reasoning_content"}:
                    state.reasoning_token_ids.extend(token_ids)
                else:
                    state.content_token_ids.extend(token_ids)
            else:
                state.unassigned_token_ids.extend(token_ids)

    def _stream(self, response: Any, started: float) -> tuple[_StreamState, float, int]:
        state = _StreamState()
        status = _response_status(response)
        try:
            for payload in iter_sse_events(_iter_response_chunks(response)):
                if payload == "[DONE]":
                    state.done = True
                    finished = self.monotonic()
                    return state, (finished - started) * 1000.0, status or 200
                if not payload:
                    raise _StreamFailure("malformed_data", state, "empty SSE data payload")
                try:
                    chunk = json.loads(payload)
                except (TypeError, ValueError) as exc:
                    reason = "malformed_json" if payload.lstrip().startswith(("{", "[")) else "malformed_data"
                    raise _StreamFailure(reason, state, str(exc)) from exc
                self._consume_chunk(chunk, state, started)
        except _StreamFailure:
            raise
        except SSEError as error:
            raise _StreamFailure(error.reason, state, str(error)) from error
        except Exception as error:
            raise _StreamTransportFailure(state, error) from error
        raise _StreamFailure("malformed_sse", state, "stream ended before [DONE]")

    def _apply_stream_evidence(
        self,
        attempt: dict[str, Any],
        state: _StreamState,
        elapsed_ms: float,
        status: int,
        server_request_id: Optional[str],
    ) -> None:
        text = state.text
        usage = state.usage
        metrics = state.metrics
        reasoning_text = state.all_reasoning_text
        if self.recipe.schema_version == 2:
            reasoning_tokens, content_tokens, unassigned_tokens, accounting_status = _token_accounting(
                state, _count(usage, "completion_tokens")
            )
        else:
            reasoning_tokens = _count(usage, "reasoning_tokens")
            content_tokens = None
            unassigned_tokens = None
            accounting_status = None
        attempt.update(
            {
                "http_status": status,
                "server_request_id": server_request_id,
                "prompt_tokens": _count(usage, "prompt_tokens"),
                "reasoning_tokens": reasoning_tokens,
                "completion_tokens": _count(usage, "completion_tokens"),
                "total_tokens": _count(usage, "total_tokens"),
                "content_tokens": content_tokens,
                "unassigned_tokens": unassigned_tokens,
                "token_accounting_status": accounting_status,
                "client_ttft_ms": state.client_ttft_ms,
                "queue_ms": _metric(metrics, "queue_time_ms", "queue_ms"),
                "server_ttft_ms": _metric(metrics, "server_ttft_ms", "ttft_ms"),
                "decode_ms": _metric(metrics, "generation_time_ms", "decode_ms"),
                "mean_itl_ms": _metric(metrics, "inter_token_latency_ms", "mean_itl_ms"),
                "tokens_per_second": _metric(metrics, "tokens_per_second"),
                "server_batch_size": (
                    _count(metrics, "server_batch_size")
                    if metrics and metrics.get("server_batch_size") is not None
                    else _count(metrics, "batch_size")
                ),
                "elapsed_ms": elapsed_ms,
                "finish_reason": state.finish_reason,
                "raw_response_text": text,
                "raw_response_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "reasoning_content_compatibility": state.reasoning_content is not None,
                "reasoning_content": state.reasoning_content,
                "reasoning_text": state.reasoning_text,
                "reasoning_chars": len(reasoning_text),
                "reasoning_bytes": len(reasoning_text.encode("utf-8")),
                "content_chars": len(text),
                "content_bytes": len(text.encode("utf-8")),
                "channel_classification": _channel_classification(state),
                "final_content_empty": text == "",
                "reasoning_token_ids": list(state.reasoning_token_ids),
                "content_token_ids": list(state.content_token_ids),
                "unassigned_token_ids": list(state.unassigned_token_ids),
            }
        )

    def _classify_content(self, text: str, family: Optional[str]) -> tuple[bool, Optional[str], Any]:
        if family is not None:
            validation = validate(text, family)
            if validation.ok:
                return True, None, validation.data
            return False, validation.reason, None
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return False, "unparseable", None
        return True, None, parsed

    def _result(
        self,
        *,
        attempt: dict[str, Any],
        attempts: list[dict[str, Any]],
        state: Optional[_StreamState],
        failure: Optional[str],
        reason: Optional[str],
        parsed_json: Any,
        provenance: InferenceProvenance,
    ) -> LLMResult:
        text = attempt["raw_response_text"]
        if state is None:
            reasoning_text = ""
        else:
            reasoning_text = state.reasoning_text
        usage = TokenUsage(
            prompt_tokens=attempt["prompt_tokens"],
            reasoning_tokens=attempt["reasoning_tokens"],
            completion_tokens=attempt["completion_tokens"],
            total_tokens=attempt["total_tokens"],
            content_tokens=attempt["content_tokens"],
            unassigned_tokens=attempt["unassigned_tokens"],
            accounting_status=attempt["token_accounting_status"],
        )
        timing = TimingMetrics(
            attempt["queue_ms"],
            attempt["server_ttft_ms"],
            attempt["client_ttft_ms"],
            attempt["decode_ms"],
            attempt["mean_itl_ms"],
            attempt["tokens_per_second"],
        )
        return LLMResult(
            text=text,
            tool_events=0,
            cost_usd=0.0,
            elapsed_ms=attempt["elapsed_ms"] or 0.0,
            num_turns=1,
            rc=0,
            ok=failure is None,
            failure=failure,
            reason=reason,
            parsed_json=parsed_json,
            finish_reason=attempt["finish_reason"],
            reasoning_text=reasoning_text,
            usage=usage,
            timing=timing,
            provenance=provenance,
            attempts=tuple(attempts),
        )

    def complete(
        self,
        prompt: str,
        schema: Mapping[str, Any],
        seed: int,
        *,
        family: Optional[str] = None,
        experiment_id: Optional[str] = None,
        run_id: Optional[str] = None,
        request_id: Optional[str] = None,
        prompt_sha256: Optional[str] = None,
        schema_sha256: Optional[str] = None,
        capsule_sha: Optional[str] = None,
        angle: Optional[str] = None,
        requested_concurrency: Optional[int] = None,
        attempt_callback: Optional[Callable[[Mapping[str, Any]], None]] = None,
    ) -> LLMResult:
        request_id = request_id or str(uuid.uuid4())
        prompt_sha256 = prompt_sha256 or hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        schema_sha256 = schema_sha256 or hashlib.sha256(canonical_json_bytes(schema)).hexdigest()
        body = self._request_body(prompt, schema, seed)
        attempts: list[dict[str, Any]] = []
        max_attempts = min(
            MAX_TOTAL_ATTEMPTS,
            max(1, int(self.recipe.retry.get("max_attempts", MAX_TOTAL_ATTEMPTS))),
        )
        provenance = InferenceProvenance(
            provider=self.recipe.identity["provider"],
            served_model_alias=self.recipe.identity["served_model_alias"],
            model_repository=self.recipe.identity["model_repository"],
            model_revision=self.recipe.identity["model_revision"],
            experiment_id=experiment_id,
            run_id=run_id,
            request_id=request_id,
            recipe_hash=self.recipe.recipe_hash,
        )

        for attempt_number in range(1, max_attempts + 1):
            http_request_id = self.http_request_id_factory()
            attempt = self._new_attempt(
                prompt=prompt,
                schema=schema,
                seed=seed,
                family=family,
                experiment_id=experiment_id,
                run_id=run_id,
                request_id=request_id,
                prompt_sha256=prompt_sha256,
                schema_sha256=schema_sha256,
                capsule_sha=capsule_sha,
                angle=angle,
                requested_concurrency=requested_concurrency,
                attempt_number=attempt_number,
                http_request_id=http_request_id,
            )
            started = self.monotonic()
            attempt["client_request_started_at"] = attempt["timestamp"]
            server_request_id = None
            request = urllib.request.Request(
                self.endpoint,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                    "X-Request-ID": http_request_id,
                },
                method="POST",
            )
            response = None
            terminal = False
            result_failure: Optional[str] = None
            result_reason: Optional[str] = None
            result_state: Optional[_StreamState] = None
            parsed_json: Optional[Mapping[str, Any]] = None
            retry_delay: Optional[float] = None
            try:
                with self.opener(
                    request,
                    timeout=int(self.recipe.retry["read_timeout_seconds"]),
                ) as response:
                    status = _response_status(response) or 200
                    server_request_id = _header_value(getattr(response, "headers", None), "X-Request-ID")
                    if status >= 400:
                        raise urllib.error.HTTPError(
                            self.endpoint,
                            status,
                            f"HTTP {status}",
                            getattr(response, "headers", None),
                            response,
                        )
                    state, elapsed_ms, status = self._stream(response, started)
                self._apply_stream_evidence(attempt, state, elapsed_ms, status, server_request_id)
                text = state.text
                if state.finish_reason == "length":
                    attempt.update({"failure": "apparatus", "inference_reason": "output_limit", "outcome": "apparatus"})
                    terminal = True
                    result_failure = "apparatus"
                    result_reason = "output_limit"
                    result_state = state
                elif state.finish_reason != "stop":
                    attempt.update({"failure": "apparatus", "inference_reason": "unknown_finish_reason", "outcome": "apparatus"})
                    terminal = True
                    result_failure = "apparatus"
                    result_reason = "unknown_finish_reason"
                    result_state = state
                else:
                    valid, validation_reason, parsed = self._classify_content(text, family)
                    attempt["validation_ok"] = valid
                    attempt["validation_reason"] = validation_reason
                    if not valid:
                        reason = validation_reason or "unparseable"
                        attempt.update({"failure": "invalid", "inference_reason": reason, "outcome": "invalid"})
                        terminal = True
                        result_failure = "invalid"
                        result_reason = reason
                        result_state = state
                    else:
                        attempt.update({"outcome": "completed"})
                        terminal = True
                        result_state = state
                        parsed_json = parsed
            except _StreamFailure as error:
                state = error.state
                elapsed_ms = (self.monotonic() - started) * 1000.0
                self._apply_stream_evidence(
                    attempt,
                    state,
                    elapsed_ms,
                    _response_status(response) or 200,
                    server_request_id,
                )
                attempt.update({
                    "failure": "apparatus",
                    "inference_reason": error.reason,
                    "error_type": type(error).__name__,
                    "error_text": str(error),
                    "outcome": "apparatus",
                })
                terminal = True
                result_failure = "apparatus"
                result_reason = error.reason
                result_state = state
            except _StreamTransportFailure as error:
                state = error.state
                transport_error = error.error
                elapsed_ms = (self.monotonic() - started) * 1000.0
                self._apply_stream_evidence(
                    attempt,
                    state,
                    elapsed_ms,
                    _response_status(response) or 200,
                    server_request_id,
                )
                retryable, transport_reason = _is_retryable_transport_error(transport_error)
                attempt.update({
                    "failure": "error" if retryable else "apparatus",
                    "inference_reason": transport_reason,
                    "error_type": type(transport_error).__name__,
                    "error_text": str(transport_error),
                    "outcome": "error" if retryable else "apparatus",
                })
                if not retryable or attempt_number >= max_attempts:
                    terminal = True
                    result_failure = "error" if retryable else "apparatus"
                    result_reason = transport_reason
                    result_state = state
                else:
                    retry_delay = RETRY_DELAYS_SECONDS[attempt_number - 1]
            except urllib.error.HTTPError as error:
                status = int(error.code)
                server_request_id = _header_value(getattr(error, "headers", None), "X-Request-ID")
                error_text = _error_body(error)
                retryable = status in RETRIABLE_HTTP_STATUS
                attempt.update(
                    {
                        "http_status": status,
                        "server_request_id": server_request_id,
                        "elapsed_ms": (self.monotonic() - started) * 1000.0,
                        "failure": "error" if retryable else "apparatus",
                        "inference_reason": f"http_{status}",
                        "error_type": type(error).__name__,
                        "error_text": error_text,
                        "outcome": "error" if retryable else "apparatus",
                    }
                )
                if not retryable:
                    terminal = True
                    result_failure = "apparatus"
                    result_reason = f"http_{status}"
                elif attempt_number >= max_attempts:
                    terminal = True
                    result_failure = "error"
                    result_reason = f"http_{status}"
                else:
                    retry_delay = RETRY_DELAYS_SECONDS[attempt_number - 1]
            except Exception as error:
                retryable, transport_reason = _is_retryable_transport_error(error)
                attempt.update(
                    {
                        "elapsed_ms": (self.monotonic() - started) * 1000.0,
                        "failure": "error" if retryable else "apparatus",
                        "inference_reason": transport_reason,
                        "error_type": type(error).__name__,
                        "error_text": str(error),
                        "outcome": "error" if retryable else "apparatus",
                    }
                )
                if not retryable or attempt_number >= max_attempts:
                    terminal = True
                    result_failure = "error" if retryable else "apparatus"
                    result_reason = transport_reason
                else:
                    retry_delay = RETRY_DELAYS_SECONDS[attempt_number - 1]
            finally:
                # Phase 1 is complete only after this immutable attempt has
                # entered the in-memory ledger.  No controller callback runs
                # from this transport/classification block.
                attempts.append(dict(attempt))

            # Phase 2: controller persistence is outside every transport
            # handler. Callback failures are never transport outcomes.
            if attempt_callback is not None:
                attempt_callback(dict(attempt))
            if terminal:
                return self._result(
                    attempt=attempt,
                    attempts=attempts,
                    state=result_state,
                    failure=result_failure,
                    reason=result_reason,
                    parsed_json=parsed_json,
                    provenance=provenance,
                )
            if retry_delay is not None:
                self.sleeper(retry_delay)

        raise AssertionError("bounded retry loop did not return")


Client = QwenClient


__all__ = [
    "Client",
    "MAX_TOTAL_ATTEMPTS",
    "QwenClient",
    "RETRIABLE_HTTP_STATUS",
    "RETRY_DELAYS_SECONDS",
    "SSEError",
    "iter_sse_events",
]
