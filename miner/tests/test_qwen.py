"""Hermetic contract tests for the Qwen/vLLM streaming client.

These tests deliberately replace every external boundary: transport, response
stream, monotonic clock, UTC timestamp source, request-id source, and sleeper.
No model, endpoint, network, filesystem, Lambda, Docker, or wall-clock call is
allowed here.
"""

from collections import deque
import hashlib
import json
import socket
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import inference  # noqa: E402
import qwen  # noqa: E402


PROMPT = "the unchanged BenchMe prompt"
EXPERIMENT_ID = "qwen-test"
RUN_ID = "00000000-0000-4000-8000-000000000001"
REQUEST_ID = "00000000-0000-4000-8000-000000000002"
PROMPT_SHA = "0" * 64
SCHEMA_SHA = "1" * 64
RECIPE_SHA = "2" * 64
HTTP_REQUEST_IDS = iter(("http-request-1", "http-request-2", "http-request-3"))

SPEC_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["spec", "unclear"],
    "properties": {
        "spec": {"type": "string"},
        "unclear": {"type": "boolean"},
    },
}


def _recipe(*, thinking=False):
    return inference.InferenceRecipe(
        identity={
            "provider": "qwen",
            "model_repository": "Qwen/Qwen3.8-27B",
            "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
            "served_model_alias": "benchme-qwen3.8-27b-bf16",
            "precision": "BF16",
            "quantization": None,
        },
        engine={"name": "vLLM", "version": "0.27.1"},
        server={
            "base_url_env": "BENCHME_QWEN_BASE_URL",
            "api": "openai-compatible",
            "structured_output": "json_schema",
        },
        sampling={
            "temperature": 1.0 if thinking else 0.7,
            "top_p": 0.95 if thinking else 0.8,
            "top_k": 20,
            "min_p": 0.0,
            "presence_penalty": 0.0 if thinking else 1.5,
            "repetition_penalty": 1.0,
            "enable_thinking": thinking,
            "reasoning_effort": "xhigh" if thinking else None,
            "max_tokens": 65536,
        },
        retry={
            "max_attempts": 3,
            "connect_timeout_seconds": 10,
            "read_timeout_seconds": 900,
        },
        cost={"lambda_usd_per_hour": 2.29},
        recipe_hash=RECIPE_SHA,
    )


def _v2_recipe(*, thinking=True, system_instruction=None, reasoning_effort=None):
    base = _recipe(thinking=thinking)
    return inference.InferenceRecipe(
        identity=base.identity,
        engine=base.engine,
        server={
            **base.server,
            "structured_outputs_enable_in_reasoning": False,
            "return_token_ids": True,
        },
        prompt={
            "preserve_thinking": thinking,
            "system_instruction": system_instruction,
        },
        sampling={
            **base.sampling,
            "reasoning_effort": reasoning_effort if thinking else None,
        },
        retry=base.retry,
        cost=base.cost,
        recipe_hash=RECIPE_SHA,
        schema_version=2,
    )


class FakeClock:
    def __init__(self, *values):
        self.values = deque(values)
        self.last = values[-1] if values else 0.0
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.values:
            self.last = self.values.popleft()
        return self.last


class FakeResponse:
    def __init__(self, body=b"", *, chunks=None, status=200, headers=None):
        self.status = status
        self.code = status
        self.headers = headers or {}
        self._chunks = deque(chunks if chunks is not None else [body])
        self.closed = False

    def read(self, _size=-1):
        if not self._chunks:
            return b""
        chunk = self._chunks.popleft()
        if isinstance(chunk, BaseException):
            raise chunk
        return chunk

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


class FakeOpener:
    def __init__(self, outcomes):
        self.outcomes = deque(outcomes)
        self.calls = []

    def __call__(self, request, timeout):
        self.calls.append((request, timeout))
        outcome = self.outcomes.popleft()
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _sse_event(payload, *, ending="\n"):
    if payload == "[DONE]":
        data = payload
    else:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"data: {data}{ending}{ending}".encode("utf-8")


def _chunk(*, content=None, reasoning=None, reasoning_content=None, token_ids=None, finish_reason=None):
    delta = {}
    if content is not None:
        delta["content"] = content
    if reasoning is not None:
        delta["reasoning"] = reasoning
    if reasoning_content is not None:
        delta["reasoning_content"] = reasoning_content
    choice = {"index": 0, "delta": delta, "finish_reason": finish_reason}
    if token_ids is not None:
        choice["token_ids"] = token_ids
    return {
        "id": "completion-1",
        "choices": [choice],
    }


def _terminal(*, finish_reason="stop"):
    return {
        "id": "completion-1",
        "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}],
    }


def _usage_metrics(*, completion_tokens=7, total_tokens=18):
    return {
        "id": "completion-1",
        "choices": [],
        "usage": {
            "prompt_tokens": 11,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "reasoning_tokens": None,
        },
        "metrics": {
            "queue_time_ms": 4.5,
            "server_ttft_ms": 8.25,
            "generation_time_ms": 19.75,
            "inter_token_latency_ms": 2.5,
            "tokens_per_second": 42.0,
            "server_batch_size": 3,
        },
    }


def _response(events, *, chunks=None, headers=None):
    body = b"".join(events)
    return FakeResponse(body, chunks=chunks, headers=headers or {"X-Request-ID": "server-request-1"})


def _client(
    events,
    *,
    thinking=False,
    v2=False,
    clock=None,
    opener=None,
    sleeper=None,
    http_ids=None,
):
    if opener is None:
        opener = FakeOpener([_response(events)])
    if clock is None:
        clock = FakeClock(10.0, 10.25, 11.5)
    if sleeper is None:
        sleeper = lambda _seconds: None
    if http_ids is None:
        http_ids = iter(("http-request-1", "http-request-2", "http-request-3"))
    recipe = (
        _v2_recipe(thinking=thinking, reasoning_effort="xhigh" if thinking else None)
        if v2
        else _recipe(thinking=thinking)
    )
    return qwen.QwenClient(
        recipe=recipe,
        endpoint="https://qwen.test/v1/chat/completions",
        opener=opener,
        monotonic=clock,
        utc_now=lambda: "2026-08-20T12:00:01+00:00",
        sleeper=sleeper,
        http_request_id_factory=lambda: next(http_ids),
    )


@pytest.mark.parametrize(
    ("base_url", "expected_endpoint"),
    [
        (
            "https://qwen.test/v1",
            "https://qwen.test/v1/chat/completions",
        ),
        (
            "https://qwen.test/v1/",
            "https://qwen.test/v1/chat/completions",
        ),
    ],
)
def test_base_url_derives_chat_completions_endpoint(base_url, expected_endpoint):
    client = qwen.QwenClient(recipe=_recipe(), base_url=base_url)

    assert client.endpoint == expected_endpoint


@pytest.mark.parametrize(
    "base_url",
    [
        "http://127.0.0.1:18000",
        "http://127.0.0.1:18000/",
        "http://127.0.0.1:18000/",
        "http://127.0.0.1:18000/chat/completions",
        "http://127.0.0.1:18000/v1/chat/completions",
        "http://127.0.0.1:18000/v2",
    ],
)
def test_qwen_api_base_requires_exact_v1_root(base_url):
    with pytest.raises(ValueError, match="/v1|API base|chat/completions"):
        qwen.normalize_qwen_api_base(base_url)


def test_qwen_api_base_and_routes_are_canonical():
    base = qwen.normalize_qwen_api_base("http://127.0.0.1:18000/v1/")

    assert base == "http://127.0.0.1:18000/v1"
    assert qwen.qwen_chat_completions_endpoint(base) == (
        "http://127.0.0.1:18000/v1/chat/completions"
    )
    assert qwen.qwen_models_endpoint(base) == "http://127.0.0.1:18000/v1/models"


class _ModelsResponse:
    status = 200

    def __init__(self, payload):
        self._payload = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_qwen_models_preflight_verifies_alias_repository_and_revision():
    calls = []

    def opener(request, timeout=None):
        calls.append((request.full_url, request.get_method(), timeout))
        return _ModelsResponse(
            {
                "data": [
                    {
                        "id": "benchme-qwen3.8-27b-bf16",
                        "root": "Qwen/Qwen3.8-27B",
                        "revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
                    }
                ]
            }
        )

    result = qwen.preflight_qwen_models(
        "http://127.0.0.1:18000/v1/",
        model_repository="Qwen/Qwen3.8-27B",
        model_revision="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
        served_model_alias="benchme-qwen3.8-27b-bf16",
        opener=opener,
    )

    assert calls == [("http://127.0.0.1:18000/v1/models", "GET", 10.0)]
    assert result["base_url"] == "http://127.0.0.1:18000/v1"
    assert result["endpoint"] == "http://127.0.0.1:18000/v1/chat/completions"
    assert result["models_endpoint"] == "http://127.0.0.1:18000/v1/models"
    assert result["model_revision"] == "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"


@pytest.mark.parametrize("field", ["id", "root", "revision"])
def test_qwen_models_preflight_rejects_identity_mismatch(field):
    values = {
        "id": "benchme-qwen3.8-27b-bf16",
        "root": "Qwen/Qwen3.8-27B",
        "revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
    }
    values[field] = "wrong"

    with pytest.raises(ValueError, match="model|identity|revision|alias|repository"):
        qwen.preflight_qwen_models(
            "http://127.0.0.1:18000/v1",
            model_repository="Qwen/Qwen3.8-27B",
            model_revision="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
            served_model_alias="benchme-qwen3.8-27b-bf16",
            opener=lambda _request, timeout=None: _ModelsResponse({"data": [values]}),
        )


def test_base_url_wire_request_uses_derived_chat_completions_endpoint():
    payload = '{"spec":"ok","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(content=payload)),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    client = qwen.QwenClient(
        recipe=_recipe(),
        base_url="https://qwen.test/v1",
        opener=opener,
        monotonic=FakeClock(10.0, 10.25, 11.5),
        utc_now=lambda: "2026-08-20T12:00:01+00:00",
        sleeper=lambda _seconds: None,
        http_request_id_factory=lambda: "http-request-1",
    )

    result = _complete(client)

    assert result.ok is True
    assert opener.calls[0][0].full_url == "https://qwen.test/v1/chat/completions"


def test_base_url_rejects_a_complete_chat_completions_endpoint():
    with pytest.raises(ValueError, match="/v1|chat/completions"):
        qwen.QwenClient(
            recipe=_recipe(),
            base_url="https://qwen.test/v1/chat/completions",
        )


def test_explicit_endpoint_remains_verbatim():
    endpoint = "https://qwen.test/custom/chat/completions?stream=true"

    client = qwen.QwenClient(recipe=_recipe(), endpoint=endpoint)

    assert client.endpoint == endpoint


def test_endpoint_and_base_url_cannot_be_passed_together():
    with pytest.raises(ValueError, match="endpoint and base_url are mutually exclusive"):
        qwen.QwenClient(
            recipe=_recipe(),
            endpoint="https://qwen.test/v1/chat/completions",
            base_url="https://qwen.test/v1",
        )


def _complete(client, **overrides):
    arguments = {
        "prompt": PROMPT,
        "schema": SPEC_SCHEMA,
        "seed": 123456,
        "family": "spec",
        "experiment_id": EXPERIMENT_ID,
        "run_id": RUN_ID,
        "request_id": REQUEST_ID,
        "prompt_sha256": PROMPT_SHA,
        "schema_sha256": SCHEMA_SHA,
        "capsule_sha": "capsule-sha",
        "angle": None,
        "requested_concurrency": 1,
    }
    arguments.update(overrides)
    return client.complete(**arguments)


def _expected_body(*, thinking=False):
    body = {
        "model": "benchme-qwen3.8-27b-bf16",
        "messages": [{"role": "user", "content": PROMPT}],
        "n": 1,
        "stream": True,
        "stream_options": {"include_usage": True},
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "benchme_family_schema",
                "schema": SPEC_SCHEMA,
            },
        },
        "seed": 123456,
        "temperature": 1.0 if thinking else 0.7,
        "top_p": 0.95 if thinking else 0.8,
        "top_k": 20,
        "min_p": 0.0,
        "presence_penalty": 0.0 if thinking else 1.5,
        "repetition_penalty": 1.0,
        "max_tokens": 65536,
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
    if thinking:
        body["reasoning_effort"] = "xhigh"
    return body


def _assert_attempt_has_design_fields(attempt):
    expected = {
        "schema_version", "experiment_id", "run_id", "request_id", "attempt",
        "retry_count", "timestamp", "prompt_sha256", "schema_sha256", "recipe_hash",
        "capsule_sha", "family", "angle", "model_repository", "model_revision",
        "served_model_alias", "precision", "quantization", "tensor_parallel_size",
        "engine", "engine_version", "server_version", "cuda_version", "driver_version",
        "thinking_mode", "structured_output_mode", "requested_concurrency", "server_batch_size",
        "temperature", "top_p", "top_k", "min_p", "presence_penalty", "repetition_penalty",
        "max_tokens", "reasoning_effort", "seed", "prompt_tokens", "reasoning_tokens",
        "completion_tokens", "total_tokens", "content_tokens", "unassigned_tokens",
        "token_accounting_status", "client_request_started_at", "queue_ms",
        "client_ttft_ms", "server_ttft_ms", "decode_ms", "mean_itl_ms", "elapsed_ms", "tokens_per_second",
        "finish_reason", "http_status", "server_request_id", "http_request_id", "failure",
        "inference_reason", "validation_ok", "validation_reason", "raw_response_sha256",
        "raw_response_text", "raw_path", "downstream_manifest_path", "downstream_manifest_key",
        "reasoning_content_compatibility", "reasoning_content",
        "recipe_schema_version", "system_instruction_sha256", "message_stack_sha256",
        "structured_outputs_enable_in_reasoning", "preserve_thinking",
        "reasoning_chars", "reasoning_bytes", "content_chars", "content_bytes",
        "channel_classification", "final_content_empty", "reasoning_token_ids",
        "content_token_ids", "unassigned_token_ids",
    }
    assert expected <= set(attempt)


def test_exact_request_body_headers_no_tools_and_normal_stop():
    payload = json.dumps({"spec": "ok", "unclear": False}, separators=(",", ":"))
    opener = FakeOpener([_response([
        _sse_event(_chunk(content=payload[:7])),
        _sse_event(_chunk(content=payload[7:])),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics()),
        _sse_event("[DONE]"),
    ])])
    client = _client([], opener=opener)

    result = _complete(client)

    assert result.ok is True
    assert result.failure is None
    assert result.reason is None
    assert result.text == payload
    assert result.parsed_json == {"spec": "ok", "unclear": False}
    assert result.finish_reason == "stop"
    assert result.reasoning_text == ""
    assert result.tool_events == 0

    request, timeout = opener.calls[0]
    assert request.full_url == "https://qwen.test/v1/chat/completions"
    assert request.data == json.dumps(
        _expected_body(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    headers = {key.lower(): value for key, value in request.header_items()}
    assert headers["content-type"] == "application/json"
    assert headers["accept"] == "text/event-stream"
    assert headers["x-request-id"] == "http-request-1"
    assert "authorization" not in headers
    assert timeout == 900
    body = json.loads(request.data)
    assert all(key not in body for key in ("tools", "functions", "tool_choice"))

    attempt = result.attempts[0]
    _assert_attempt_has_design_fields(attempt)
    assert attempt["request_id"] == REQUEST_ID
    assert attempt["http_request_id"] == "http-request-1"
    assert attempt["server_request_id"] == "server-request-1"
    assert attempt["finish_reason"] == "stop"
    assert attempt["failure"] is None
    assert attempt["inference_reason"] is None
    assert attempt["validation_ok"] is True
    assert attempt["raw_response_text"] == payload
    assert attempt["raw_response_sha256"] == hashlib.sha256(payload.encode()).hexdigest()


def test_thinking_reasoning_is_separate_from_content_and_compatibility_is_recorded():
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(reasoning="think ")),
        _sse_event(_chunk(reasoning="more")),
        _sse_event(_chunk(reasoning_content="legacy reasoning")),
        _sse_event(_chunk(content=content)),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics()),
        _sse_event("[DONE]"),
    ], headers={"X-Request-ID": "server-thinking"})])
    client = _client([], thinking=True, opener=opener)

    result = _complete(client)

    assert result.text == content
    assert result.reasoning_text == "think more"
    assert "think" not in result.text
    assert result.attempts[0]["reasoning_content_compatibility"] is True
    assert result.attempts[0]["reasoning_content"] == "legacy reasoning"
    assert result.attempts[0]["thinking_mode"] is True
    assert result.attempts[0]["reasoning_effort"] == "xhigh"

    request = opener.calls[0][0]
    assert request.data == json.dumps(
        _expected_body(thinking=True), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def test_v2_token_ids_produce_exact_reasoning_content_split_and_byte_telemetry():
    reasoning = "reasoning é"
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(reasoning=reasoning, token_ids=[1, 2, 3])),
        _sse_event(_chunk(content=content, token_ids=[4, 5])),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=5, total_tokens=5)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is True
    assert attempt["reasoning_tokens"] == 3
    assert attempt["content_tokens"] == 2
    assert attempt["unassigned_tokens"] == 0
    assert attempt["token_accounting_status"] == "exact"
    assert attempt["reasoning_chars"] == len(reasoning)
    assert attempt["reasoning_bytes"] == len(reasoning.encode("utf-8"))
    assert attempt["content_chars"] == len(content)
    assert attempt["content_bytes"] == len(content.encode("utf-8"))
    assert attempt["channel_classification"] == "reasoning_and_content"
    assert attempt["final_content_empty"] is False
    assert attempt["reasoning_token_ids"] == [1, 2, 3]
    assert attempt["content_token_ids"] == [4, 5]
    assert attempt["unassigned_token_ids"] == []
    assert result.usage.content_tokens == 2
    assert result.usage.unassigned_tokens == 0
    assert result.usage.accounting_status == "exact"


def test_legacy_reasoning_content_token_ids_count_as_reasoning_tokens():
    reasoning = "legacy reasoning"
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(reasoning_content=reasoning, token_ids=[6, 7])),
        _sse_event(_chunk(content=content, token_ids=[8])),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=3, total_tokens=3)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is True
    assert attempt["reasoning_content_compatibility"] is True
    assert attempt["reasoning_tokens"] == 2
    assert attempt["content_tokens"] == 1
    assert attempt["token_accounting_status"] == "exact"
    assert attempt["channel_classification"] == "reasoning_and_content"


def test_mixed_reasoning_and_content_chunk_is_ambiguous_but_response_remains_valid():
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(reasoning="think", content=content, token_ids=[9, 10])),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=2, total_tokens=2)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is True
    assert result.failure is None
    assert attempt["reasoning_tokens"] is None
    assert attempt["content_tokens"] is None
    assert attempt["unassigned_tokens"] == 2
    assert attempt["unassigned_token_ids"] == [9, 10]
    assert attempt["token_accounting_status"] == "ambiguous"
    assert attempt["channel_classification"] == "reasoning_and_content"
    assert result.usage.completion_tokens == 2


@pytest.mark.parametrize("later_token_ids", [None, []], ids=["missing", "empty"])
def test_missing_or_empty_later_ids_take_precedence_over_partial_ambiguous_accounting(
    later_token_ids,
):
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(
            reasoning="think",
            content=content[:12],
            token_ids=[19, 20],
        )),
        _sse_event(_chunk(content=content[12:], token_ids=later_token_ids)),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=2, total_tokens=2)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is True
    assert attempt["channel_classification"] == "reasoning_and_content"
    assert attempt["token_accounting_status"] == "unavailable"
    assert attempt["reasoning_tokens"] is None
    assert attempt["content_tokens"] is None
    assert attempt["unassigned_tokens"] is None
    assert attempt["unassigned_token_ids"] == [19, 20]


def test_channel_less_token_ids_are_unassigned_without_invalidating_valid_content():
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(token_ids=[11, 12])),
        _sse_event(_chunk(content=content, token_ids=[13])),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=3, total_tokens=3)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is True
    assert attempt["reasoning_tokens"] is None
    assert attempt["content_tokens"] is None
    assert attempt["unassigned_tokens"] == 2
    assert attempt["unassigned_token_ids"] == [11, 12]
    assert attempt["token_accounting_status"] == "ambiguous"
    assert attempt["channel_classification"] == "content_only"


def test_server_completion_total_mismatch_invalidates_split_but_stays_authoritative():
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(reasoning="think", token_ids=[14, 15])),
        _sse_event(_chunk(content=content, token_ids=[16])),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=4, total_tokens=4)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is True
    assert attempt["completion_tokens"] == 4
    assert attempt["reasoning_tokens"] is None
    assert attempt["content_tokens"] is None
    assert attempt["unassigned_tokens"] == 1
    assert attempt["token_accounting_status"] == "ambiguous"
    assert result.usage.completion_tokens == 4


def test_missing_token_ids_are_unavailable_not_estimated():
    content = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(content=content)),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=1, total_tokens=1)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is True
    assert attempt["reasoning_tokens"] is None
    assert attempt["content_tokens"] is None
    assert attempt["unassigned_tokens"] is None
    assert attempt["token_accounting_status"] == "unavailable"


def test_reasoning_only_persists_empty_final_content_truthfully():
    opener = FakeOpener([_response([
        _sse_event(_chunk(reasoning="only reasoning", token_ids=[17, 18])),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics(completion_tokens=2, total_tokens=2)),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)
    attempt = result.attempts[0]

    assert result.ok is False
    assert result.failure == "invalid"
    assert attempt["channel_classification"] == "reasoning_only"
    assert attempt["final_content_empty"] is True
    assert attempt["token_accounting_status"] == "exact"


@pytest.mark.parametrize("token_ids", [[True], [-1], [1.5], "not-a-list"])
def test_token_ids_are_strictly_validated(token_ids):
    opener = FakeOpener([_response([
        _sse_event(_chunk(content='{"spec":"ok","unclear":false}', token_ids=token_ids)),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    client = _client([], thinking=True, v2=True, opener=opener)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "apparatus"
    assert result.reason == "malformed_json"
    assert "token_ids" in result.attempts[0]["error_text"]


def test_v2_request_body_has_explicit_thinking_prompt_stack_options():
    client = qwen.QwenClient(
        recipe=_v2_recipe(thinking=True, reasoning_effort="xhigh"),
        endpoint="https://qwen.test/v1/chat/completions",
    )

    body = json.loads(client._request_body(PROMPT, SPEC_SCHEMA, 123456))

    assert body["messages"] == [{"role": "user", "content": PROMPT}]
    assert body["chat_template_kwargs"] == {
        "enable_thinking": True,
        "preserve_thinking": True,
    }
    assert body["reasoning_effort"] == "xhigh"
    assert body["return_token_ids"] is True


def test_v2_self_check_is_a_hashed_system_message_without_changing_user_prompt():
    instruction = (
        "Use the private reasoning channel to solve and verify the task. Before emitting final JSON, "
        "check that every required field is non-empty and substantive; any returned code contains no "
        "line-number gutters, diff or change markers, or Markdown fences unless explicitly requested; "
        "file and region headers exactly follow the user's contract; and the final response contains only "
        "the schema-constrained JSON."
    )
    payload = '{"spec":"answer","unclear":false}'
    opener = FakeOpener([_response([
        _sse_event(_chunk(content=payload)),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    client = qwen.QwenClient(
        recipe=_v2_recipe(thinking=True, system_instruction=instruction, reasoning_effort="xhigh"),
        endpoint="https://qwen.test/v1/chat/completions",
        opener=opener,
        monotonic=FakeClock(10.0, 10.25, 11.5),
        utc_now=lambda: "2026-08-20T12:00:01+00:00",
        sleeper=lambda _seconds: None,
        http_request_id_factory=lambda: "http-request-1",
    )

    result = _complete(client, prompt_sha256=None)
    body = json.loads(opener.calls[0][0].data)
    messages = body["messages"]

    assert messages == [
        {"role": "system", "content": instruction},
        {"role": "user", "content": PROMPT},
    ]
    assert body["chat_template_kwargs"] == {
        "enable_thinking": True,
        "preserve_thinking": True,
    }
    assert body["reasoning_effort"] == "xhigh"
    assert body["return_token_ids"] is True
    assert result.attempts[0]["prompt_sha256"] == hashlib.sha256(PROMPT.encode("utf-8")).hexdigest()
    assert result.attempts[0]["system_instruction_sha256"] == hashlib.sha256(
        instruction.encode("utf-8")
    ).hexdigest()
    assert result.attempts[0]["message_stack_sha256"] == hashlib.sha256(
        inference.canonical_json_bytes(messages)
    ).hexdigest()


def test_fragmented_sse_handles_crlf_lf_unicode_quotes_backslashes_and_triple_backticks():
    raw_json = {
        "spec": "line \"quoted\" \\ path é ```python\nvalue = \\\"é\\\"```",
        "unclear": False,
    }
    encoded = json.dumps(raw_json, ensure_ascii=False, separators=(",", ":"))
    events = [
        _sse_event(_chunk(content=encoded[:5]), ending="\r\n"),
        _sse_event(_chunk(content=encoded[5:19]), ending="\n"),
        _sse_event(_chunk(content=encoded[19:]), ending="\r\n"),
        _sse_event(_terminal(), ending="\n"),
        _sse_event(_usage_metrics(), ending="\r\n"),
        _sse_event("[DONE]", ending="\n"),
    ]
    stream_bytes = b"".join(events)
    chunks = [stream_bytes[index:index + 1] for index in range(len(stream_bytes))]
    opener = FakeOpener([_response([], chunks=chunks)])
    client = _client([], opener=opener)

    result = _complete(client)

    assert result.ok is True
    assert result.text == encoded
    assert result.parsed_json == raw_json
    assert result.attempts[0]["raw_response_text"] == encoded


def test_standard_sse_metadata_fields_comments_and_multiline_data_are_ignored_safely():
    first_payload = json.dumps(
        _chunk(content='{"spec":"ok",'), ensure_ascii=False, separators=(",", ":")
    )
    first_line, second_line = first_payload.split(",", 1)
    metadata_event = (
        b": keep this comment\r\n"
        b"event: message\r\n"
        b"id: event-1\r\n"
        b"retry: 1000\r\n"
        + f"data: {first_line},\r\n".encode("utf-8")
        + f"data: {second_line}\r\n\r\n".encode("utf-8")
    )
    opener = FakeOpener([_response([
        metadata_event,
        _sse_event(_chunk(content='"unclear":false}')),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    client = _client([], opener=opener)

    result = _complete(client)

    assert result.ok is True
    assert result.parsed_json == {"spec": "ok", "unclear": False}


def test_unknown_sse_field_still_fails_closed():
    opener = FakeOpener([FakeResponse(
        b"event: message\n"
        b"unknown-field: reject-me\n\n"
    )])
    client = _client([], opener=opener)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "apparatus"
    assert result.reason == "malformed_sse"
    assert result.attempts[0]["inference_reason"] == "malformed_sse"


def test_reasoning_content_compatibility_delta_starts_ttft_without_leaking_into_content():
    clock = FakeClock(50.0, 50.1, 50.8)
    opener = FakeOpener([_response([
        _sse_event(_chunk(reasoning_content="legacy-first")),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    client = _client([], clock=clock, opener=opener)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "invalid"
    assert result.reason == "unparseable"
    assert result.text == ""
    assert result.reasoning_text == ""
    assert "legacy-first" not in result.text
    assert result.timing.client_ttft_ms == pytest.approx(100.0)
    assert result.attempts[0]["client_ttft_ms"] == pytest.approx(100.0)
    assert result.attempts[0]["reasoning_content"] == "legacy-first"


def test_final_usage_and_metrics_only_supply_server_measurements_and_done_ends_latency():
    payload = '{"spec":"ok","unclear":false}'
    clock = FakeClock(100.0, 100.2, 101.75)
    earlier = {
        "id": "completion-1",
        "choices": [],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        "metrics": {"queue_time_ms": 999.0, "server_ttft_ms": 999.0},
    }
    opener = FakeOpener([_response([
        _sse_event(earlier),
        _sse_event(_chunk(reasoning="r")),
        _sse_event(_chunk(content=payload)),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics()),
        _sse_event("[DONE]"),
    ])])
    client = _client([], clock=clock, opener=opener)

    result = _complete(client)

    assert result.usage == inference.TokenUsage(11, None, 7, 18)
    assert result.timing.queue_ms == 4.5
    assert result.timing.server_ttft_ms == 8.25
    assert result.timing.client_ttft_ms == pytest.approx(0.2 * 1000)
    assert result.timing.decode_ms == 19.75
    assert result.timing.mean_itl_ms == 2.5
    assert result.timing.tokens_per_second == 42.0
    assert result.elapsed_ms == pytest.approx(1.75 * 1000)
    assert result.attempts[0]["prompt_tokens"] == 11
    assert result.attempts[0]["reasoning_tokens"] is None
    assert result.attempts[0]["queue_ms"] == 4.5
    assert result.attempts[0]["server_ttft_ms"] == 8.25
    assert result.attempts[0]["client_ttft_ms"] == pytest.approx(200.0)
    assert result.attempts[0]["server_batch_size"] == 3
    assert result.attempts[0]["elapsed_ms"] == pytest.approx(1750.0)


@pytest.mark.parametrize(
    "finish_reason,expected_failure,expected_reason",
    [
        ("length", "apparatus", "output_limit"),
        (None, "apparatus", "unknown_finish_reason"),
        ("made_up", "apparatus", "unknown_finish_reason"),
    ],
)
def test_finish_reason_is_classified_before_downstream_validation(
    finish_reason, expected_failure, expected_reason
):
    payload = '{"spec":"valid","unclear":false}'
    terminal = _terminal(finish_reason=finish_reason) if finish_reason is not None else _chunk(content=payload)
    events = [_sse_event(_chunk(content=payload)), _sse_event(terminal), _sse_event("[DONE]")]
    opener = FakeOpener([_response(events)])
    client = _client([], opener=opener)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == expected_failure
    assert result.reason == expected_reason
    assert result.attempts[0]["finish_reason"] == finish_reason
    assert result.attempts[0]["validation_ok"] is None
    assert len(opener.calls) == 1


def test_unparseable_final_content_is_invalid_and_not_retried():
    opener = FakeOpener([_response([
        _sse_event(_chunk(content="not json")),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    client = _client([], opener=opener)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "invalid"
    assert result.reason == "unparseable"
    assert result.attempts[0]["validation_ok"] is False
    assert result.attempts[0]["validation_reason"] == "unparseable"
    assert len(opener.calls) == 1


def test_blank_required_content_is_invalid_and_not_retried():
    opener = FakeOpener([_response([
        _sse_event(_chunk(content='{"spec":"","unclear":false}')),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    client = _client([], opener=opener)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "invalid"
    assert result.reason == "empty_field"
    assert result.parsed_json is None
    assert result.attempts[0]["validation_ok"] is False
    assert result.attempts[0]["validation_reason"] == "empty_field"
    assert len(opener.calls) == 1


@pytest.mark.parametrize("status", [408, 425, 429, 500, 502, 503, 504])
def test_retriable_http_status_retries_with_bounded_fixed_delays_and_retains_attempts(status):
    errors = [
        HTTPError(
            "https://qwen.test/v1/chat/completions",
            status,
            "temporary",
            {"X-Request-ID": f"server-error-{status}"},
            FakeResponse(b'{"error":"temporary"}', status=status),
        ),
        _response([
            _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
            _sse_event(_terminal()),
            _sse_event("[DONE]"),
        ]),
    ]
    opener = FakeOpener(errors)
    delays = []
    client = _client([], opener=opener, sleeper=delays.append)

    result = _complete(client)

    assert result.ok is True
    assert delays == [0.5]
    assert len(opener.calls) == 2
    assert len(result.attempts) == 2
    assert result.attempts[0]["http_status"] == status
    assert result.attempts[0]["failure"] == "error"
    assert result.attempts[0]["inference_reason"] == f"http_{status}"
    assert result.attempts[0]["retry_count"] == 0
    assert result.attempts[1]["retry_count"] == 1
    assert result.attempts[0]["request_id"] == result.attempts[1]["request_id"] == REQUEST_ID
    assert result.attempts[0]["http_request_id"] != result.attempts[1]["http_request_id"]


@pytest.mark.parametrize("status", [400, 401, 404, 422])
def test_non_retriable_http_4xx_is_apparatus_and_makes_one_attempt(status):
    opener = FakeOpener([HTTPError(
        "https://qwen.test/v1/chat/completions",
        status,
        "deterministic",
        {"X-Request-ID": f"server-{status}"},
        FakeResponse(b'{"error":"bad request"}', status=status),
    )])
    delays = []
    client = _client([], opener=opener, sleeper=delays.append)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "apparatus"
    assert result.reason == f"http_{status}"
    assert delays == []
    assert len(opener.calls) == 1
    assert len(result.attempts) == 1
    assert result.attempts[0]["http_status"] == status
    assert result.attempts[0]["server_request_id"] == f"server-{status}"
    assert "bad request" in result.attempts[0]["error_text"]


@pytest.mark.parametrize("transport_error", [
    URLError(ConnectionResetError("peer reset")),
    socket.timeout("read timed out"),
    TimeoutError("bounded timeout"),
])
def test_connection_reset_and_bounded_timeouts_retry_only_at_transport_layer(transport_error):
    opener = FakeOpener([
        transport_error,
        _response([
            _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
            _sse_event(_terminal()),
            _sse_event("[DONE]"),
        ]),
    ])
    delays = []
    client = _client([], opener=opener, sleeper=delays.append)

    result = _complete(client)

    assert result.ok is True
    assert delays == [0.5]
    assert result.attempts[0]["failure"] == "error"
    assert result.attempts[0]["inference_reason"] in {"connection_reset", "timeout"}
    assert result.attempts[0]["error_type"]
    assert result.attempts[0]["http_status"] is None
    assert result.attempts[1]["failure"] is None


def test_stream_timeout_after_content_preserves_partial_raw_text_on_retry():
    partial = '{"spec":"partial"'
    first_response = FakeResponse(chunks=[
        _sse_event(_chunk(content=partial)),
        socket.timeout("mid-stream timeout"),
    ])
    second_response = _response([
        _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])
    opener = FakeOpener([first_response, second_response])
    delays = []
    client = _client([], opener=opener, sleeper=delays.append)

    result = _complete(client)

    assert result.ok is True
    assert delays == [0.5]
    assert len(result.attempts) == 2
    assert result.attempts[0]["failure"] == "error"
    assert result.attempts[0]["inference_reason"] == "timeout"
    assert result.attempts[0]["http_status"] == 200
    assert result.attempts[0]["raw_response_text"] == partial
    assert result.attempts[0]["raw_response_sha256"] == hashlib.sha256(partial.encode()).hexdigest()


def test_retry_exhaustion_is_non_terminal_error_with_exact_delays_and_complete_history():
    opener = FakeOpener([
        HTTPError("https://qwen.test", 500, "one", {}, FakeResponse(b"one", status=500)),
        URLError(ConnectionResetError("two")),
        socket.timeout("three"),
    ])
    delays = []
    client = _client([], opener=opener, sleeper=delays.append)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "error"
    assert result.reason in {"http_500", "connection_reset", "timeout"}
    assert delays == [0.5, 1.0]
    assert len(opener.calls) == 3
    assert len(result.attempts) == 3
    assert [row["attempt"] for row in result.attempts] == [1, 2, 3]
    assert [row["retry_count"] for row in result.attempts] == [0, 1, 2]
    assert all(row["failure"] == "error" for row in result.attempts)


def test_attempt_callback_persists_before_retry_and_interruption_leaves_attempt():
    opener = FakeOpener([
        HTTPError("https://qwen.test", 500, "one", {"X-Request-ID": "server-1"}, FakeResponse(b"one", status=500)),
        _response([
            _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
            _sse_event(_terminal()),
            _sse_event("[DONE]"),
        ], headers={"X-Request-ID": "server-2"}),
    ])
    persisted = []
    sleeper_observations = []

    def callback(attempt):
        persisted.append(dict(attempt))
        if len(persisted) == 1:
            raise RuntimeError("interrupt after attempt one")

    client = _client([], opener=opener, sleeper=lambda seconds: sleeper_observations.append((seconds, len(persisted))))
    with pytest.raises(RuntimeError, match="interrupt after attempt one"):
        _complete(client, attempt_callback=callback)

    assert len(opener.calls) == 1
    assert len(persisted) == 1
    assert persisted[0]["attempt"] == 1
    assert persisted[0]["retry_count"] == 0
    assert persisted[0]["http_status"] == 500
    assert persisted[0]["server_request_id"] == "server-1"
    assert sleeper_observations == []


def test_attempt_callback_receives_each_attempt_with_own_retry_provenance_before_backoff():
    opener = FakeOpener([
        HTTPError("https://qwen.test", 500, "one", {"X-Request-ID": "server-1"}, FakeResponse(b"one", status=500)),
        _response([
            _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
            _sse_event(_terminal()),
            _sse_event("[DONE]"),
        ], headers={"X-Request-ID": "server-2"}),
    ])
    persisted = []
    sleeper_observations = []
    client = _client(
        [],
        opener=opener,
        sleeper=lambda seconds: sleeper_observations.append((seconds, len(persisted))),
    )
    result = _complete(client, attempt_callback=lambda attempt: persisted.append(dict(attempt)))

    assert result.ok is True
    assert [row["attempt"] for row in persisted] == [1, 2]
    assert [row["retry_count"] for row in persisted] == [0, 1]
    assert [row["server_request_id"] for row in persisted] == ["server-1", "server-2"]
    assert sleeper_observations == [(0.5, 1)]


def test_success_callback_exception_escapes_once_without_transport_reclassification_or_retry():
    opener = FakeOpener([_response([
        _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    callback_rows = []
    delays = []

    def callback(attempt):
        callback_rows.append(dict(attempt))
        raise RuntimeError("persist-success-interruption")

    client = _client([], opener=opener, sleeper=delays.append)
    with pytest.raises(RuntimeError, match="persist-success-interruption"):
        _complete(client, attempt_callback=callback)

    assert len(opener.calls) == 1
    assert len(callback_rows) == 1
    assert callback_rows[0]["attempt"] == 1
    assert callback_rows[0]["outcome"] == "completed"
    assert callback_rows[0]["failure"] is None
    assert delays == []


def test_success_callback_typed_exception_is_untouched_and_attempt_is_finalized_once():
    class ImmutableCallbackError(RuntimeError):
        def __setattr__(self, name, value):
            raise AssertionError("callback exception was mutated")

    opener = FakeOpener([_response([
        _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ])])
    callback_rows = []
    error = ImmutableCallbackError("typed-persistence-failure")

    def callback(attempt):
        callback_rows.append(dict(attempt))
        raise error

    client = _client([], opener=opener, sleeper=lambda seconds: pytest.fail("backoff must not run"))
    with pytest.raises(ImmutableCallbackError) as caught:
        _complete(client, attempt_callback=callback)

    assert caught.value is error
    assert len(opener.calls) == 1
    assert len(callback_rows) == 1
    assert callback_rows[0]["attempt"] == 1
    assert callback_rows[0]["outcome"] == "completed"
    assert callback_rows[0]["failure"] is None


def test_retryable_callback_exception_stops_before_backoff_without_retry():
    opener = FakeOpener([
        HTTPError("https://qwen.test", 500, "one", {"X-Request-ID": "server-1"}, FakeResponse(b"one", status=500)),
        _response([
            _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
            _sse_event(_terminal()),
            _sse_event("[DONE]"),
        ]),
    ])
    callback_rows = []
    delays = []

    def callback(attempt):
        callback_rows.append(dict(attempt))
        raise ValueError("retry-persistence-failure")

    client = _client([], opener=opener, sleeper=delays.append)
    with pytest.raises(ValueError, match="retry-persistence-failure"):
        _complete(client, attempt_callback=callback)

    assert len(opener.calls) == 1
    assert len(callback_rows) == 1
    assert callback_rows[0]["attempt"] == 1
    assert callback_rows[0]["failure"] == "error"
    assert delays == []


def test_none_callback_preserves_legacy_result_body_exactly():
    events = [
        _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
        _sse_event(_terminal()),
        _sse_event(_usage_metrics()),
        _sse_event("[DONE]"),
    ]
    first = _complete(_client([], opener=FakeOpener([_response(events)])))
    second = _complete(_client([], opener=FakeOpener([_response(events)])))
    assert first == second
    assert first.attempts == second.attempts


def test_callback_receives_each_finalized_retry_attempt_once_before_backoff():
    opener = FakeOpener([
        HTTPError("https://qwen.test", 500, "one", {"X-Request-ID": "server-1"}, FakeResponse(b"one", status=500)),
        _response([
            _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
            _sse_event(_terminal()),
            _sse_event("[DONE]"),
        ], headers={"X-Request-ID": "server-2"}),
    ])
    callback_rows = []
    observations = []
    client = _client(
        [],
        opener=opener,
        sleeper=lambda seconds: observations.append((seconds, len(callback_rows))),
    )
    result = _complete(client, attempt_callback=lambda attempt: callback_rows.append(dict(attempt)))
    assert result.ok is True
    assert [row["attempt"] for row in callback_rows] == [1, 2]
    assert [row["retry_count"] for row in callback_rows] == [0, 1]
    assert observations == [(0.5, 1)]


@pytest.mark.parametrize(
    "bad_stream,expected_reason",
    [
        (b"event: message\n\n", "malformed_sse"),
        (b"data: {not-json}\n\n", "malformed_json"),
        (b"data: nope\n\n", "malformed_data"),
    ],
)
def test_malformed_sse_json_and_data_fail_closed_without_losing_attempt(bad_stream, expected_reason):
    opener = FakeOpener([FakeResponse(bad_stream)])
    client = _client([] , opener=opener)

    result = _complete(client)

    assert result.ok is False
    assert result.failure == "apparatus"
    assert result.reason == expected_reason
    assert len(result.attempts) == 1
    assert result.attempts[0]["failure"] == "apparatus"
    assert result.attempts[0]["inference_reason"] == expected_reason
    assert result.attempts[0]["raw_response_text"] == ""


def test_http_response_request_ids_are_distinct_from_local_request_id_and_all_missing_metrics_are_null():
    opener = FakeOpener([_response([
        _sse_event(_chunk(content='{"spec":"ok","unclear":false}')),
        _sse_event(_terminal()),
        _sse_event("[DONE]"),
    ], headers={"X-Request-ID": "server-response-id"})])
    client = _client([], opener=opener, http_ids=iter(("http-request-id",)))

    result = _complete(client)
    attempt = result.attempts[0]

    assert attempt["request_id"] == REQUEST_ID
    assert attempt["http_request_id"] == "http-request-id"
    assert attempt["server_request_id"] == "server-response-id"
    for field in (
        "prompt_tokens", "reasoning_tokens", "completion_tokens", "total_tokens",
        "queue_ms", "server_ttft_ms", "decode_ms", "mean_itl_ms", "tokens_per_second",
        "server_batch_size",
    ):
        assert attempt[field] is None
    assert attempt["client_ttft_ms"] == pytest.approx(250.0)
