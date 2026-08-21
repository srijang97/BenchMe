from datetime import datetime, timezone
import builtins
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import inference
import qwen
import qwen_probe


MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
SERVED_MODEL_ALIAS = "benchme-qwen3.8-27b-bf16"
VLLM_VERSION = "0.27.1"
VLLM_COMMIT = "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
BASE_URL = "http://127.0.0.1:18000/v1"
FIXED_CLOCK = datetime(2026, 8, 20, tzinfo=timezone.utc)
V2_PROFILE_ORDER = (
    "thinking-xhigh-baseline-v2",
    "thinking-xhigh-selfcheck-v2",
    "thinking-medium-baseline-v2",
    "thinking-medium-selfcheck-v2",
    "nonthinking-v2",
)
V2_RECIPE_FILES = (
    "qwen3.8-27b-bf16-thinking-xhigh-v2.json",
    "qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json",
    "qwen3.8-27b-bf16-thinking-medium-v2.json",
    "qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json",
    "qwen3.8-27b-bf16-nonthinking-v2.json",
)
SELF_CHECK_INSTRUCTION = (
    "Use the private reasoning channel to solve and verify the task. Before emitting final JSON, "
    "check that every required field is non-empty and substantive; any returned code contains no "
    "line-number gutters, diff or change markers, or Markdown fences unless explicitly requested; "
    "file and region headers exactly follow the user's contract; and the final response contains "
    "only the schema-constrained JSON."
)


class FakeHTTPResponse:
    """Complete urllib-compatible response shape for controller tests."""

    def __init__(self, body, *, status=200, headers=None):
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.status = status
        self.headers = {} if headers is None else dict(headers)

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FakeOpener:
    def __init__(self, *, malformed=None, token_count=3, version_body=None, models_body=None):
        self.calls = []
        self.malformed = malformed
        self.token_count = token_count
        self.version_body = version_body
        self.models_body = models_body
        self._seen_prompts = set()

    def __call__(self, request, timeout=None):
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        call = {
            "url": request.full_url,
            "method": request.get_method(),
            "body": body,
            "timeout": timeout,
        }
        self.calls.append(call)

        if request.full_url.endswith("/version"):
            if self.malformed == "duplicate_json_key":
                return FakeHTTPResponse(b'{"version":"0.27.1","version":"0.27.1"}')
            version = "0.27.0" if self.malformed == "wrong_version" else VLLM_VERSION
            return FakeHTTPResponse(self.version_body if self.version_body is not None else {"version": version})

        if request.full_url.endswith("/v1/models"):
            model = {
                "id": "wrong-alias" if self.malformed == "wrong_model_alias" else SERVED_MODEL_ALIAS,
                "root": MODEL_REPOSITORY,
                "max_model_len": 131_071 if self.malformed == "wrong_model_length" else 131_072,
            }
            if self.malformed == "wrong_model_repository":
                model["root"] = "wrong/repository"
            cards = [model]
            if self.malformed == "duplicate_model":
                cards.append(dict(model))
            return FakeHTTPResponse(self.models_body if self.models_body is not None else {"object": "list", "data": cards})

        assert request.full_url.endswith("/tokenize")
        assert request.get_method() == "POST"
        assert set(body) == {
            "model",
            "messages",
            "add_generation_prompt",
            "add_special_tokens",
            "chat_template_kwargs",
        }
        assert body["model"] == SERVED_MODEL_ALIAS
        assert body["messages"] and body["messages"][0]["role"] == "user"
        assert isinstance(body["messages"][0]["content"], str)
        assert body["add_generation_prompt"] is True
        assert body["add_special_tokens"] is False
        assert set(body["chat_template_kwargs"]) == {"enable_thinking"}
        assert isinstance(body["chat_template_kwargs"]["enable_thinking"], bool)

        count = self.token_count
        tokens = list(range(max(count, 0)))
        if self.malformed == "negative_count":
            count = -1
            tokens = []
        elif self.malformed == "boolean_count":
            count = True
        elif self.malformed == "token_count_mismatch":
            count += 1
        elif self.malformed == "negative_token":
            tokens = [-1] + tokens[1:]
        elif self.malformed == "boolean_token":
            tokens = [True] + tokens[1:]
        elif self.malformed == "malformed_tokens":
            tokens = "not-a-list"
        elif self.malformed == "conflicting_count":
            prompt = body["messages"][0]["content"]
            if prompt in self._seen_prompts:
                count += 1
            self._seen_prompts.add(prompt)
            tokens = list(range(count))
        return FakeHTTPResponse({"count": count, "tokens": tokens})


def _production_module():
    if importlib.util.find_spec("qwen_tokenizer_counts") is None:
        pytest.fail(
            "production interface qwen_tokenizer_counts.create_artifact is absent",
            pytrace=False,
        )
    return importlib.import_module("qwen_tokenizer_counts")


def _recipe(filename):
    return inference.load_recipe(
        Path(__file__).resolve().parents[1] / "recipes" / filename
    )


def _recipes():
    nonthinking = _recipe("qwen3.8-27b-bf16-nonthinking.json")
    thinking = _recipe("qwen3.8-27b-bf16-thinking.json")
    assert nonthinking.recipe_hash == (
        "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80"
    )
    assert thinking.recipe_hash == (
        "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff"
    )
    return nonthinking, thinking


def _payload(family, capsule, prompt, *, sample_index=1):
    return qwen_probe.PromptPayload(
        family=family,
        capsule_sha=capsule,
        prompt=prompt,
        sample_index=sample_index,
    )


def _fixture_payloads():
    shared = "shared exact prompt"
    return (
        _payload("spec", "a" * 40, shared, sample_index=2),
        _payload("spec", "b" * 40, shared, sample_index=1),
        _payload("spec", "c" * 40, "spec-only prompt"),
        _payload("semantic", "d" * 40, shared),
        _payload("semantic", "e" * 40, "semantic-only prompt"),
        _payload("alternate", "f" * 40, "alternate-only prompt"),
    )


def _v2_recipes():
    return dict(zip(V2_PROFILE_ORDER, (_recipe(filename) for filename in V2_RECIPE_FILES)))


class FakeV2Opener:
    def __init__(self, *, malformed=None, token_count=3):
        self.calls = []
        self.malformed = malformed
        self.token_count = token_count

    def __call__(self, request, timeout=None):
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        call = {
            "url": request.full_url,
            "method": request.get_method(),
            "body": body,
            "timeout": timeout,
        }
        self.calls.append(call)
        if request.full_url.endswith("/version"):
            return FakeHTTPResponse({"version": VLLM_VERSION})
        if request.full_url.endswith("/v1/models"):
            return FakeHTTPResponse(
                {
                    "object": "list",
                    "data": [
                        {
                            "id": SERVED_MODEL_ALIAS,
                            "root": MODEL_REPOSITORY,
                            "max_model_len": 131_072,
                        }
                    ],
                }
            )

        assert request.full_url.endswith("/tokenize")
        assert set(body) == {
            "model",
            "messages",
            "add_generation_prompt",
            "add_special_tokens",
            "chat_template_kwargs",
        } | ({"reasoning_effort"} if body["chat_template_kwargs"]["enable_thinking"] else set())
        assert body["model"] == SERVED_MODEL_ALIAS
        assert body["add_generation_prompt"] is True
        assert body["add_special_tokens"] is False
        assert body["messages"][-1]["role"] == "user"
        assert body["chat_template_kwargs"]["enable_thinking"] in (False, True)
        assert set(body["chat_template_kwargs"]) == {
            "enable_thinking",
            "preserve_thinking",
        }
        if body["chat_template_kwargs"]["enable_thinking"]:
            assert body["chat_template_kwargs"]["preserve_thinking"] is True
            if body["messages"][0]["role"] == "system":
                assert body["messages"][0]["content"] == SELF_CHECK_INSTRUCTION
        else:
            assert body["chat_template_kwargs"]["preserve_thinking"] is False
            assert body["messages"] == [body["messages"][-1]]
            assert "reasoning_effort" not in body
        if "reasoning_effort" in body:
            assert body["reasoning_effort"] in {"xhigh", "medium"}

        count = self.token_count
        tokens = list(range(count))
        if self.malformed == "token_count_mismatch" and len(
            [call for call in self.calls if call["url"].endswith("/tokenize")]
        ) == 2:
            count += 1
        return FakeHTTPResponse({"count": count, "tokens": tokens})


def _create_artifact(output, opener, *, identity_callback=None):
    module = _production_module()
    create_artifact = getattr(module, "create_artifact", None)
    if create_artifact is None:
        pytest.fail(
            "production interface qwen_tokenizer_counts.create_artifact is absent",
            pytrace=False,
        )
    return create_artifact(
        payloads=_fixture_payloads(),
        nonthinking_recipe=_recipes()[0],
        thinking_recipe=_recipes()[1],
        base_url=BASE_URL,
        engine_commit=VLLM_COMMIT,
        output_path=output,
        clock=lambda: FIXED_CLOCK,
        opener=opener,
        identity_callback=identity_callback,
    )


def test_artifact_serialization_uses_exact_schema_hash_and_fixed_clock(tmp_path):
    """Catches missing deterministic artifact bytes and the wrong tokenizer hash inputs."""
    first_path = tmp_path / "counts-1.json"
    second_path = tmp_path / "counts-2.json"
    first_opener = FakeOpener()
    second_opener = FakeOpener()

    first_bytes = _create_artifact(first_path, first_opener)
    second_bytes = _create_artifact(second_path, second_opener)

    assert first_bytes == second_bytes
    assert first_path.read_bytes() == first_bytes
    assert second_path.read_bytes() == second_bytes
    artifact = json.loads(first_bytes.decode("utf-8"))
    assert set(artifact) == {
        "schema_version",
        "created_utc",
        "endpoint_identity",
        "tokenizer",
        "maps",
    }
    assert artifact["schema_version"] == 1
    assert artifact["created_utc"] == "2026-08-20T00:00:00Z"
    assert artifact["endpoint_identity"] == {
        "model_repository": MODEL_REPOSITORY,
        "model_revision": MODEL_REVISION,
        "served_model_alias": SERVED_MODEL_ALIAS,
        "vllm_version": VLLM_VERSION,
        "vllm_commit": VLLM_COMMIT,
    }
    assert set(artifact["tokenizer"]) == {"repository", "revision", "sha256"}
    assert artifact["tokenizer"]["repository"] == MODEL_REPOSITORY
    assert artifact["tokenizer"]["revision"] == MODEL_REVISION
    assert "127.0.0.1" not in first_bytes.decode("utf-8")
    expected_bytes = (
        json.dumps(
            artifact,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    assert first_bytes == expected_bytes

    nonthinking, thinking = _recipes()
    tokenizer_identity = {
        "model_repository": MODEL_REPOSITORY,
        "model_revision": MODEL_REVISION,
        "served_model_alias": SERVED_MODEL_ALIAS,
        "engine_name": "vLLM",
        "engine_version": VLLM_VERSION,
        "engine_commit": VLLM_COMMIT,
        "tokenize_endpoint": "/tokenize",
        "recipe_canonical_sha256_nonthinking": nonthinking.recipe_hash,
        "recipe_canonical_sha256_thinking": thinking.recipe_hash,
        "add_special_tokens": False,
        "chat_template_applied": True,
    }
    expected_tokenizer_sha = hashlib.sha256(
        json.dumps(
            tokenizer_identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert artifact["tokenizer"]["sha256"] == expected_tokenizer_sha
    assert set(artifact["maps"]) == {"nonthinking", "thinking"}
    assert artifact["maps"]["nonthinking"]["chat_template"] == {
        "enable_thinking": False,
        "add_generation_prompt": True,
    }
    assert artifact["maps"]["thinking"]["chat_template"] == {
        "enable_thinking": True,
        "add_generation_prompt": True,
    }
    assert artifact["maps"]["nonthinking"]["recipe_canonical_sha256"] == nonthinking.recipe_hash
    assert artifact["maps"]["thinking"]["recipe_canonical_sha256"] == thinking.recipe_hash
    expected_identities = sorted(
        {
            (payload.family, payload.prompt_sha256)
            for payload in _fixture_payloads()
        },
        key=lambda identity: (qwen_probe.FAMILIES.index(identity[0]), identity[1]),
    )
    expected_identity_records = [
        {"family": family, "prompt_sha256": prompt_sha256}
        for family, prompt_sha256 in expected_identities
    ]
    expected_hashes = {prompt_sha256 for _, prompt_sha256 in expected_identities}
    for name in ("nonthinking", "thinking"):
        assert set(artifact["maps"][name]) == {
            "recipe_canonical_sha256",
            "chat_template",
            "eligible_prompt_identities",
            "counts",
        }
        assert artifact["maps"][name]["eligible_prompt_identities"] == expected_identity_records
        assert set(artifact["maps"][name]["counts"]) == expected_hashes


def test_artifact_creation_uses_one_version_model_and_tokenize_request_per_identity(tmp_path):
    """Catches extra calls, incomplete coverage, and accidental completion requests."""
    opener = FakeOpener()
    _create_artifact(tmp_path / "counts.json", opener)

    urls = [call["url"] for call in opener.calls]
    assert urls.count("http://127.0.0.1:18000/version") == 1
    assert urls.count("http://127.0.0.1:18000/v1/models") == 1
    assert urls.count("http://127.0.0.1:18000/tokenize") == 10
    assert not any(url.endswith("/v1/chat/completions") for url in urls)
    tokenize_calls = [call for call in opener.calls if call["url"].endswith("/tokenize")]
    assert {call["body"]["chat_template_kwargs"]["enable_thinking"] for call in tokenize_calls} == {
        False,
        True,
    }


def test_identity_response_bytes_round_trip_in_gate_order_after_exclusive_creation(tmp_path):
    version_body = b'{ "version": "0.27.1", "note": "caf\xc3\xa9" }\n'
    models_body = (
        b'{\n  "object": "list",\n  "data": [{"id": "benchme-qwen3.8-27b-bf16", '
        b'"root": "Qwen/Qwen3.8-27B", "max_model_len": 131072}],\n  "note": "\xe2\x98\x83"\r\n}\r\n'
    )
    output = tmp_path / "counts.json"
    opener = FakeOpener(version_body=version_body, models_body=models_body)
    callbacks = []

    encoded = _create_artifact(
        output,
        opener,
        identity_callback=lambda endpoint, body: callbacks.append(
            (endpoint, body, output.exists())
        ),
    )

    assert encoded == output.read_bytes()
    assert callbacks == [
        ("/version", version_body, True),
        ("/v1/models", models_body, True),
    ]
    assert [call["url"] for call in opener.calls[:2]] == [
        "http://127.0.0.1:18000/version",
        "http://127.0.0.1:18000/v1/models",
    ]
    assert not any(call["url"].endswith("/v1/chat/completions") for call in opener.calls)


def test_cli_emits_gated_identity_bodies_only_after_success(tmp_path, monkeypatch, capsys):
    module = _production_module()
    version_body = b'{ "version": "0.27.1", "note": "caf\xc3\xa9" }\n'
    models_body = (
        b'{\n  "object": "list",\n  "data": [{"id": "benchme-qwen3.8-27b-bf16", '
        b'"root": "Qwen/Qwen3.8-27B", "max_model_len": 131072}],\n  "note": "\xe2\x98\x83"\r\n}\r\n'
    )
    opener = FakeOpener(version_body=version_body, models_body=models_body)
    recipes_root = Path(__file__).resolve().parents[1] / "recipes"
    output = tmp_path / "counts.json"

    monkeypatch.setattr(module, "derive_eligible_payloads", lambda *_args: _fixture_payloads())
    monkeypatch.setattr(module.urllib.request, "urlopen", opener)
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", BASE_URL)

    assert module.main(
        [
            "--capsules",
            str(module.DEFAULT_PILOT_PATH),
            "--alternate-specs",
            str(module.DEFAULT_ALTERNATE_PATH),
            "--nonthinking-recipe",
            str(recipes_root / "qwen3.8-27b-bf16-nonthinking.json"),
            "--thinking-recipe",
            str(recipes_root / "qwen3.8-27b-bf16-thinking.json"),
            "--engine-commit",
            VLLM_COMMIT,
            "--output",
            str(output),
        ]
    ) == 0

    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event["event"] for event in events] == [
        "artifact_created",
        "identity_response",
        "identity_response",
    ]
    assert [(event["endpoint"], event["body_utf8"]) for event in events[1:]] == [
        ("/version", version_body.decode("utf-8")),
        ("/v1/models", models_body.decode("utf-8")),
    ]
    assert [event["sha256"] for event in events[1:]] == [
        hashlib.sha256(version_body).hexdigest(),
        hashlib.sha256(models_body).hexdigest(),
    ]
    assert not any(call["url"].endswith("/v1/chat/completions") for call in opener.calls)


def test_cli_creates_recipe_set_artifact_from_exact_manifest(tmp_path, monkeypatch, capsys):
    module = _production_module()
    opener = FakeV2Opener()
    root = Path(__file__).resolve().parents[2]
    manifest = root / "docs" / "miner" / "2026-08-20-qwen-thinking-recipe-set.json"
    output = tmp_path / "counts-v2.json"

    monkeypatch.setattr(module, "derive_eligible_payloads", lambda *_args: _fixture_payloads())
    monkeypatch.setattr(module.urllib.request, "urlopen", opener)
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", BASE_URL)

    assert module.main(
        [
            "--capsules", str(module.DEFAULT_PILOT_PATH),
            "--alternate-specs", str(module.DEFAULT_ALTERNATE_PATH),
            "--recipe-set", str(manifest),
            "--engine-commit", VLLM_COMMIT,
            "--output", str(output),
        ]
    ) == 0

    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["schema_version"] == 2
    assert list(artifact["maps"]) == list(V2_PROFILE_ORDER)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert events == [{"event": "artifact_created", "bytes": output.stat().st_size}]
    assert [call["url"] for call in opener.calls].count("http://127.0.0.1:18000/version") == 1
    assert [call["url"] for call in opener.calls].count("http://127.0.0.1:18000/v1/models") == 1
    assert not any(call["url"].endswith("/v1/chat/completions") for call in opener.calls)


def test_cli_recipe_set_mode_rejects_mixed_or_missing_recipe_options(tmp_path, monkeypatch, capsys):
    module = _production_module()
    root = Path(__file__).resolve().parents[2]
    manifest = root / "docs" / "miner" / "2026-08-20-qwen-thinking-recipe-set.json"
    recipes_root = Path(module.__file__).resolve().parent / "recipes"
    common = [
        "--capsules", str(module.DEFAULT_PILOT_PATH),
        "--alternate-specs", str(module.DEFAULT_ALTERNATE_PATH),
        "--engine-commit", VLLM_COMMIT,
        "--output", str(tmp_path / "counts-v2.json"),
    ]
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", BASE_URL)

    with pytest.raises(SystemExit):
        module.main(common)
    assert "provide either --recipe-set or both" in capsys.readouterr().err

    with pytest.raises(SystemExit):
        module.main(
            common
            + [
                "--recipe-set", str(manifest),
                "--nonthinking-recipe", str(recipes_root / "qwen3.8-27b-bf16-nonthinking.json"),
                "--thinking-recipe", str(recipes_root / "qwen3.8-27b-bf16-thinking.json"),
            ]
        )
    assert "--recipe-set cannot be combined" in capsys.readouterr().err


def test_existing_output_is_refused_before_network(tmp_path):
    """Catches overwrite-capable artifact creation before its first identity request."""
    output = tmp_path / "counts.json"
    output.write_bytes(b"founder bytes\n")
    opener = FakeOpener()

    with pytest.raises(qwen_probe.ImmutablePanelError, match="overwrite"):
        _create_artifact(output, opener)

    assert output.read_bytes() == b"founder bytes\n"
    assert opener.calls == []


@pytest.mark.parametrize(
    ("malformed", "message"),
    [
        pytest.param("duplicate_json_key", "duplicate", id="duplicate-json-key"),
        pytest.param("wrong_version", "version", id="wrong-version"),
        pytest.param("duplicate_model", "exactly one", id="duplicate-model"),
        pytest.param("wrong_model_alias", "model", id="wrong-model-alias"),
        pytest.param("wrong_model_repository", "root", id="wrong-model-root"),
        pytest.param("wrong_model_length", "131072", id="wrong-model-length"),
    ],
)
def test_identity_responses_are_rejected_fail_closed(tmp_path, malformed, message):
    """Catches acceptance of duplicate or non-pinned vLLM identity responses."""
    output = tmp_path / f"{malformed}.json"
    with pytest.raises(qwen_probe.ProbeError, match=message):
        _create_artifact(output, FakeOpener(malformed=malformed))
    assert not output.exists()


@pytest.mark.parametrize(
    ("malformed", "message"),
    [
        pytest.param("negative_count", "non-negative", id="negative-count"),
        pytest.param("boolean_count", "non-negative", id="boolean-count"),
        pytest.param("token_count_mismatch", "match", id="count-token-mismatch"),
        pytest.param("negative_token", "token", id="negative-token"),
        pytest.param("boolean_token", "token", id="boolean-token"),
        pytest.param("malformed_tokens", "list", id="malformed-token-list"),
        pytest.param("conflicting_count", "conflicting", id="conflicting-duplicate-tokenization"),
    ],
)
def test_tokenize_responses_are_rejected_without_partial_artifact(tmp_path, malformed, message):
    """Catches malformed token counts and partial writes after measurement failure."""
    output = tmp_path / f"{malformed}.json"
    with pytest.raises(qwen_probe.ProbeError, match=message):
        _create_artifact(output, FakeOpener(malformed=malformed))
    assert not output.exists()


def _create_recipe_set_artifact(output, opener, *, payloads=None):
    module = _production_module()
    creator = getattr(module, "create_recipe_set_artifact", None)
    if creator is None:
        pytest.fail(
            "production interface qwen_tokenizer_counts.create_recipe_set_artifact is absent",
            pytrace=False,
        )
    return creator(
        payloads=_fixture_payloads() if payloads is None else payloads,
        recipes=_v2_recipes(),
        base_url=BASE_URL,
        engine_commit=VLLM_COMMIT,
        output_path=output,
        clock=lambda: FIXED_CLOCK,
        opener=opener,
    )


def test_v2_recipe_set_uses_exact_messages_profiles_and_one_request_per_recipe_prompt_pair(tmp_path):
    opener = FakeV2Opener()
    encoded = _create_recipe_set_artifact(tmp_path / "counts-v2.json", opener)
    artifact = json.loads(encoded.decode("utf-8"))
    recipes = _v2_recipes()

    assert artifact["schema_version"] == 2
    assert list(artifact["maps"]) == list(V2_PROFILE_ORDER)
    expected_identities = [
        {"family": family, "prompt_sha256": prompt_sha256}
        for family, prompt_sha256 in sorted(
            {
                (payload.family, payload.prompt_sha256)
                for payload in _fixture_payloads()
            },
            key=lambda identity: (qwen_probe.FAMILIES.index(identity[0]), identity[1]),
        )
    ]
    expected_system_sha = hashlib.sha256(SELF_CHECK_INSTRUCTION.encode("utf-8")).hexdigest()
    unique_prompt_hashes = {payload.prompt_sha256 for payload in _fixture_payloads()}
    assert [call["url"] for call in opener.calls].count(
        "http://127.0.0.1:18000/version"
    ) == 1
    assert [call["url"] for call in opener.calls].count(
        "http://127.0.0.1:18000/v1/models"
    ) == 1
    assert len([call for call in opener.calls if call["url"].endswith("/tokenize")]) == (
        len(V2_PROFILE_ORDER) * len(unique_prompt_hashes)
    )
    assert not any(call["url"].endswith("/chat/completions") for call in opener.calls)

    for profile_id in V2_PROFILE_ORDER:
        recipe = recipes[profile_id]
        profile = artifact["maps"][profile_id]
        assert set(profile) == {
            "recipe_canonical_sha256",
            "message_template",
            "chat_template_kwargs",
            "reasoning_effort",
            "eligible_prompt_identities",
            "counts",
        }
        assert profile["recipe_canonical_sha256"] == recipe.recipe_hash
        assert profile["eligible_prompt_identities"] == expected_identities
        assert set(profile["counts"]) == unique_prompt_hashes
        expected_messages = qwen.recipe_messages(recipe, "prompt")
        assert profile["message_template"] == {
            "roles": [message["role"] for message in expected_messages],
            "system_instruction_sha256": (
                expected_system_sha if recipe.prompt["system_instruction"] else None
            ),
            "user_content_identity": "prompt_sha256",
        }
        assert profile["chat_template_kwargs"] == {
            "enable_thinking": recipe.sampling["enable_thinking"],
            "preserve_thinking": recipe.prompt["preserve_thinking"],
        }
        assert profile["reasoning_effort"] == recipe.sampling["reasoning_effort"]


def test_v2_recipe_set_refuses_existing_output_before_identity_audit(tmp_path):
    output = tmp_path / "counts-v2.json"
    output.write_bytes(b"founder bytes\n")
    opener = FakeV2Opener()

    with pytest.raises(qwen_probe.ImmutablePanelError, match="overwrite"):
        _create_recipe_set_artifact(output, opener)

    assert output.read_bytes() == b"founder bytes\n"
    assert opener.calls == []


def test_v2_recipe_set_refuses_true_toctou_competitor_without_overwrite(tmp_path, monkeypatch):
    module = _production_module()
    output = tmp_path / "counts-v2.json"
    competitor_bytes = b"competitor bytes\n"
    opener = FakeV2Opener()
    real_open = builtins.open
    race = {"attempts": 0}

    def race_open(path, mode, *args, **kwargs):
        if Path(path) == output and mode == "xb":
            race["attempts"] += 1
            assert not output.exists()
            assert any(call["url"].endswith("/version") for call in opener.calls)
            assert any(call["url"].endswith("/v1/models") for call in opener.calls)
            assert len([call for call in opener.calls if call["url"].endswith("/tokenize")]) == (
                len(V2_PROFILE_ORDER)
                * len({payload.prompt_sha256 for payload in _fixture_payloads()})
            )
            output.write_bytes(competitor_bytes)
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(module, "open", race_open, raising=False)
    with pytest.raises(qwen_probe.ImmutablePanelError, match="overwrite"):
        _create_recipe_set_artifact(output, opener)

    assert race["attempts"] == 1
    assert output.read_bytes() == competitor_bytes


def test_v2_recipe_set_has_no_partial_artifact_after_malformed_tokenize_response(tmp_path):
    output = tmp_path / "counts-v2.json"

    with pytest.raises(qwen_probe.ProbeError, match="match"):
        _create_recipe_set_artifact(output, FakeV2Opener(malformed="token_count_mismatch"))

    assert not output.exists()
