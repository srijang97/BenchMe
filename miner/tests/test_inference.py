from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import inference  # noqa: E402


def test_provider_neutral_contract_has_safe_defaults():
    usage = inference.TokenUsage()
    timing = inference.TimingMetrics()
    result = inference.LLMResult(
        text="{}",
        tool_events=0,
        cost_usd=0.0,
        elapsed_ms=1.0,
        num_turns=1,
        rc=0,
        ok=True,
        failure=None,
    )

    assert usage == inference.TokenUsage(None, None, None, None)
    assert timing == inference.TimingMetrics(None, None, None, None, None, None)
    assert result.reason is None
    assert result.parsed_json is None
    assert result.finish_reason is None
    assert result.reasoning_text is None
    assert result.usage == usage
    assert result.timing == timing
    assert result.provenance is None
    assert result.attempts == ()

    with pytest.raises(FrozenInstanceError):
        usage.prompt_tokens = 1


def test_canonical_json_hash_ignores_whitespace_and_key_order():
    first = json.loads('{"b": 2, "a": [1, true]}')
    second = json.loads('{\n  "a": [1, true],\n  "b": 2\n}')

    assert inference.canonical_json_bytes(first) == inference.canonical_json_bytes(second)
    assert inference.canonical_sha256(first) == inference.canonical_sha256(second)


def _valid_recipe_payload():
    return {
        'identity': {
            'provider': 'qwen',
            'model_repository': 'Qwen/Qwen3.8-27B',
            'model_revision': '1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0',
            'served_model_alias': 'benchme-qwen3.8-27b-bf16',
            'precision': 'BF16',
            'quantization': None,
        },
        'engine': {
            'name': 'vLLM',
            'version': '0.27.1',
        },
        'server': {
            'base_url_env': 'BENCHME_QWEN_BASE_URL',
            'api': 'openai-compatible',
            'structured_output': 'json_schema',
        },
        'sampling': {
            'temperature': 0.7,
            'top_p': 0.8,
            'top_k': 20,
            'min_p': 0.0,
            'presence_penalty': 1.5,
            'repetition_penalty': 1.0,
            'enable_thinking': False,
            'reasoning_effort': None,
            'max_tokens': 65536,
        },
        'retry': {
            'max_attempts': 3,
            'connect_timeout_seconds': 10,
            'read_timeout_seconds': 900,
        },
        'cost': {
            'lambda_usd_per_hour': 2.29,
        },
    }


def test_load_recipe_returns_a_frozen_recipe_with_canonical_hash(tmp_path):
    payload = _valid_recipe_payload()
    path = tmp_path / 'recipe.json'
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')

    recipe = inference.load_recipe(path)

    assert isinstance(recipe, inference.InferenceRecipe)
    assert recipe.identity['model_repository'] == 'Qwen/Qwen3.8-27B'
    assert recipe.sampling['temperature'] == 0.7
    assert recipe.recipe_hash == inference.canonical_sha256(payload)

    with pytest.raises(FrozenInstanceError):
        recipe.sampling = {}
    with pytest.raises(TypeError):
        recipe.sampling['temperature'] = 0.1


def test_load_recipe_rejects_sampling_probabilities_outside_unit_interval(tmp_path):
    payload = _valid_recipe_payload()
    payload['sampling']['top_p'] = 1.1
    path = tmp_path / 'invalid-recipe.json'
    path.write_text(json.dumps(payload), encoding='utf-8')

    with pytest.raises(ValueError):
        inference.load_recipe(path)


def test_paired_qwen_recipes_differ_only_in_approved_sampling_fields():
    recipe_dir = Path(__file__).resolve().parents[1] / 'recipes'
    nonthinking_path = recipe_dir / 'qwen3.8-27b-bf16-nonthinking.json'
    thinking_path = recipe_dir / 'qwen3.8-27b-bf16-thinking.json'
    nonthinking = json.loads(nonthinking_path.read_text(encoding='utf-8'))
    thinking = json.loads(thinking_path.read_text(encoding='utf-8'))

    assert nonthinking['identity'] == {
        'provider': 'qwen',
        'model_repository': 'Qwen/Qwen3.8-27B',
        'model_revision': '1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0',
        'served_model_alias': 'benchme-qwen3.8-27b-bf16',
        'precision': 'BF16',
        'quantization': None,
    }
    assert nonthinking['engine'] == {'name': 'vLLM', 'version': '0.27.1'}
    assert nonthinking['server'] == {
        'base_url_env': 'BENCHME_QWEN_BASE_URL',
        'api': 'openai-compatible',
        'structured_output': 'json_schema',
    }
    assert nonthinking['retry'] == {
        'max_attempts': 3,
        'connect_timeout_seconds': 10,
        'read_timeout_seconds': 900,
    }
    assert nonthinking['cost'] == {'lambda_usd_per_hour': 2.29}
    assert nonthinking['sampling'] == {
        'temperature': 0.7,
        'top_p': 0.8,
        'top_k': 20,
        'min_p': 0.0,
        'presence_penalty': 1.5,
        'repetition_penalty': 1.0,
        'enable_thinking': False,
        'reasoning_effort': None,
        'max_tokens': 65536,
    }
    assert thinking['sampling'] == {
        'temperature': 1.0,
        'top_p': 0.95,
        'top_k': 20,
        'min_p': 0.0,
        'presence_penalty': 0.0,
        'repetition_penalty': 1.0,
        'enable_thinking': True,
        'reasoning_effort': 'xhigh',
        'max_tokens': 65536,
    }

    differences = {
        key
        for key in nonthinking['sampling']
        if nonthinking['sampling'][key] != thinking['sampling'][key]
    }
    assert differences == {
        'temperature',
        'top_p',
        'presence_penalty',
        'enable_thinking',
        'reasoning_effort',
    }
    assert nonthinking['identity'] == thinking['identity']
    assert nonthinking['engine'] == thinking['engine']
    assert nonthinking['server'] == thinking['server']
    assert nonthinking['retry'] == thinking['retry']
    assert nonthinking['cost'] == thinking['cost']

    assert inference.load_recipe(nonthinking_path).recipe_hash != inference.load_recipe(thinking_path).recipe_hash


def test_load_recipe_rejects_zero_lambda_price(tmp_path):
    payload = _valid_recipe_payload()
    payload['cost']['lambda_usd_per_hour'] = 0.0
    path = tmp_path / 'zero-price-recipe.json'
    path.write_text(json.dumps(payload), encoding='utf-8')

    with pytest.raises(ValueError):
        inference.load_recipe(path)


def test_load_recipe_rejects_duplicate_json_object_keys(tmp_path):
    payload = json.dumps(_valid_recipe_payload())
    duplicate = payload.replace('"temperature": 0.7,', '"temperature": 0.7, "temperature": 0.9,', 1)
    path = tmp_path / 'duplicate-key-recipe.json'
    path.write_text(duplicate, encoding='utf-8')

    with pytest.raises(ValueError, match='duplicate'):
        inference.load_recipe(path)


def test_canonical_json_rejects_non_string_mapping_keys_in_nested_values():
    with pytest.raises((TypeError, ValueError)):
        inference.canonical_json_bytes({1: 'top-level'})

    nested = {'items': [{'valid': 'value'}, ({True: 'nested'},)]}
    with pytest.raises((TypeError, ValueError)):
        inference.canonical_json_bytes(nested)


def test_recipe_unknown_item_raises_key_error():
    recipe = inference.Recipe({}, {}, {}, {}, {}, {}, 'hash')

    with pytest.raises(KeyError):
        recipe['non_existent']
