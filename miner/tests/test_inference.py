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


def _valid_v2_recipe_payload(*, thinking=True, system_instruction=None):
    payload = _valid_recipe_payload()
    payload['schema_version'] = 2
    payload['server'] = {
        **payload['server'],
        'structured_outputs_enable_in_reasoning': False,
        'return_token_ids': True,
    }
    payload['prompt'] = {
        'preserve_thinking': thinking,
        'system_instruction': system_instruction,
    }
    payload['sampling']['enable_thinking'] = thinking
    payload['sampling']['reasoning_effort'] = 'xhigh' if thinking else None
    if thinking:
        payload['sampling'].update({
            'temperature': 1.0,
            'top_p': 0.95,
            'presence_penalty': 0.0,
        })
    return payload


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


def test_legacy_recipe_version_and_hash_are_preserved():
    path = Path(__file__).resolve().parents[1] / 'recipes' / 'qwen3.8-27b-bf16-nonthinking.json'

    recipe = inference.load_recipe(path)

    assert recipe.schema_version == 1
    assert recipe.recipe_hash == '5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80'


def test_v2_recipe_loads_explicit_prompt_and_server_contract(tmp_path):
    payload = _valid_v2_recipe_payload()
    path = tmp_path / 'recipe-v2.json'
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')

    recipe = inference.load_recipe(path)

    assert recipe.schema_version == 2
    assert recipe.server['structured_outputs_enable_in_reasoning'] is False
    assert recipe.prompt['preserve_thinking'] is True
    assert recipe.prompt['system_instruction'] is None
    assert recipe.server['return_token_ids'] is True
    assert recipe.recipe_hash == inference.canonical_sha256(payload)


@pytest.mark.parametrize(
    ('change', 'message'),
    [
        (lambda payload: payload.update(schema_version=1), 'schema_version'),
        (lambda payload: payload['server'].update(structured_outputs_enable_in_reasoning=True), 'structured'),
        (lambda payload: payload['sampling'].update(reasoning_effort='high'), 'reasoning_effort'),
        (lambda payload: payload['sampling'].update(reasoning_effort=None), 'reasoning_effort'),
        (lambda payload: payload['sampling'].update(enable_thinking=False, reasoning_effort='xhigh'), 'reasoning_effort'),
        (lambda payload: payload['prompt'].update(system_instruction='   '), 'system_instruction'),
        (lambda payload: payload['sampling'].update(thinking_token_budget=1), 'thinking_token_budget'),
    ],
)
def test_v2_recipe_rejects_unsafe_or_invalid_contracts(tmp_path, change, message):
    payload = _valid_v2_recipe_payload()
    change(payload)
    path = tmp_path / 'invalid-v2.json'
    path.write_text(json.dumps(payload), encoding='utf-8')

    with pytest.raises(ValueError, match=message):
        inference.load_recipe(path)


def test_v2_recipe_set_has_exact_order_paths_and_canonical_hashes():
    root = Path(__file__).resolve().parents[2]
    artifact = json.loads(
        (root / 'docs' / 'miner' / '2026-08-20-qwen-thinking-recipe-set.json').read_text(
            encoding='utf-8'
        )
    )
    expected = [
        ('thinking-xhigh-baseline-v2', 'qwen3.8-27b-bf16-thinking-xhigh-v2.json',
         'aabb84ed3992ee5fcc2effb230c18efa846ad8856cdb56fc0771925182f77697'),
        ('thinking-xhigh-selfcheck-v2', 'qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json',
         '2c06520759445bfd6b2409474dbb47735197b51cd7cda45aec4c544d7255b599'),
        ('thinking-medium-baseline-v2', 'qwen3.8-27b-bf16-thinking-medium-v2.json',
         '05614edff0e9e76ed8e8a664463d51473c43e686071e4a78354bb7dbfdca0152'),
        ('thinking-medium-selfcheck-v2', 'qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json',
         '7aee35bf38512277435504d28f78b52e78e7bdab83266155dadca96f1ee0a972'),
    ]

    assert artifact['schema_version'] == 2
    assert [item['profile_id'] for item in artifact['profiles']] == [item[0] for item in expected]
    for item, (_profile_id, filename, recipe_hash) in zip(artifact['profiles'], expected):
        assert item['recipe_path'] == f'miner/recipes/{filename}'
        assert item['recipe_canonical_sha256'] == recipe_hash
        assert inference.load_recipe(root / item['recipe_path']).recipe_hash == recipe_hash

    control = artifact['nonthinking_control']
    assert control == {
        'profile_id': 'nonthinking-v2',
        'recipe_path': 'miner/recipes/qwen3.8-27b-bf16-nonthinking-v2.json',
        'recipe_canonical_sha256': '09140fe22a70161f95d17a32d732c9024e0796ab3a9832cbc18ba59d6c3933ed',
    }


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


def _recursive_differences(left, right, path=()):
    if isinstance(left, dict) and isinstance(right, dict):
        differences = []
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                differences.append(path + (key,))
            else:
                differences.extend(_recursive_differences(left[key], right[key], path + (key,)))
        return differences
    if left != right:
        return [path]
    return []


def test_single_attempt_nonthinking_recipe_changes_only_retry_limit_from_v2():
    recipe_dir = Path(__file__).resolve().parents[1] / 'recipes'
    v2_path = recipe_dir / 'qwen3.8-27b-bf16-nonthinking-v2.json'
    v3_path = recipe_dir / 'qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json'
    v2 = json.loads(v2_path.read_text(encoding='utf-8'))
    v3 = json.loads(v3_path.read_text(encoding='utf-8'))

    assert _recursive_differences(v2, v3) == [('retry', 'max_attempts')]
    assert v2['retry']['max_attempts'] == 3
    assert v3['retry']['max_attempts'] == 1
    assert inference.load_recipe(v2_path).recipe_hash != inference.load_recipe(v3_path).recipe_hash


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
